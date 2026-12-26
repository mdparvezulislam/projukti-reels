"""Deterministic Apple M1 Metal WebGL2 Three.js -> FFmpeg stdin pipe renderer.

Serves Three.js ES modules + local fonts from an ephemeral 127.0.0.1 HTTP server
(avoiding file:// CORS module restrictions), drives `window.__seek3D(t)` at exact
30fps, and pipes crisp JPEG frame buffers straight into `h264_videotoolbox` MP4
with ZERO intermediate temp PNG files written to disk!
"""

from __future__ import annotations

import functools
import http.server
import socketserver
import subprocess
import threading
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, sync_playwright

VENDOR_THREE_DIR = Path(__file__).resolve().parent / "vendor" / "three"

M1_METAL_ARGS = [
    "--enable-gpu",
    "--use-angle=metal",
    "--ignore-gpu-blocklist",
    "--force-device-scale-factor=1",
    "--hide-scrollbars",
    "--mute-audio",
]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _LocalAssetServer:
    """Ephemeral localhost HTTP server so Three.js ES modules & fonts load with zero CORS issues."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self._httpd: socketserver.TCPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    def __enter__(self) -> _LocalAssetServer:
        handler = functools.partial(_QuietHandler, directory=str(self.root_dir))
        self._httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()


def launch_metal_browser(playwright_obj: Any) -> Browser:
    """Launch headless Chromium using Apple M1 Metal WebGL2 hardware acceleration."""
    try:
        return playwright_obj.chromium.launch(headless=True, args=M1_METAL_ARGS)
    except Exception:
        return playwright_obj.chromium.launch(
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--force-device-scale-factor=1"],
        )


def render_three_scene_to_mp4(
    html_path: Path,
    out_mp4: Path,
    out_preview_png: Path,
    duration_sec: float,
    *,
    serve_root: Path,
    fps: int = 30,
    bitrate: str = "7M",
    browser: Browser | None = None,
) -> dict[str, Any]:
    """Deterministically render one Three.js HTML5 scene to 1080x1920 H.264 MP4 via FFmpeg pipe."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    out_preview_png.parent.mkdir(parents=True, exist_ok=True)
    total_frames = max(30, int(round(max(1.5, duration_sec) * fps)))
    preview_frame = max(1, min(total_frames - 1, int(round(total_frames * 0.62))))

    rel_html = html_path.resolve().relative_to(serve_root.resolve()).as_posix()

    def _run_with_browser(b: Browser) -> dict[str, Any]:
        with _LocalAssetServer(serve_root) as srv:
            url = f"http://127.0.0.1:{srv.port}/{rel_html}"
            page = b.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            try:
                page.goto(url, wait_until="load", timeout=20_000)
                page.wait_for_function("() => window.__ready3D === true", timeout=20_000)

                renderer_info = page.evaluate(
                    """() => {
                        const c = document.getElementById('webgl-canvas');
                        const gl = c && (c.getContext('webgl2') || c.getContext('webgl'));
                        if (!gl) return 'NO_WEBGL';
                        const d = gl.getExtension('WEBGL_debug_renderer_info');
                        return d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
                    }"""
                )

                ff_cmd = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-f", "image2pipe",
                    "-vcodec", "mjpeg",
                    "-framerate", str(fps),
                    "-i", "-",
                    "-an",
                    "-c:v", "h264_videotoolbox",
                    "-b:v", bitrate,
                    "-pix_fmt", "yuv420p",
                    "-g", "30",
                    "-movflags", "+faststart",
                    str(out_mp4),
                ]
                proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
                assert proc.stdin is not None
                try:
                    for frame_i in range(total_frames):
                        t_sec = frame_i / fps
                        page.evaluate(f"window.__seek3D({t_sec:.4f})")
                        buf = page.screenshot(type="jpeg", quality=92, full_page=False)
                        proc.stdin.write(buf)
                        if frame_i == preview_frame:
                            page.screenshot(path=str(out_preview_png), type="png", full_page=False)
                finally:
                    proc.stdin.close()
                    stderr_bytes = proc.stderr.read() if proc.stderr else b""
                    rc = proc.wait(timeout=60)
                    if rc != 0:
                        raise RuntimeError(
                            f"Three.js FFmpeg pipe failed ({rc}): {stderr_bytes.decode('utf-8', 'ignore')[-800:]}"
                        )
                return {
                    "mp4_path": str(out_mp4),
                    "preview_png": str(out_preview_png),
                    "frames": total_frames,
                    "fps": fps,
                    "webgl_renderer": str(renderer_info),
                }
            finally:
                page.close()

    if browser is not None:
        return _run_with_browser(browser)
    with sync_playwright() as p:
        b = launch_metal_browser(p)
        try:
            return _run_with_browser(b)
        finally:
            b.close()
