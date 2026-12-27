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
        httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        httpd.daemon_threads = True
        httpd.allow_reuse_address = True
        self._httpd = httpd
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


def premiere_grade_filter(world_key: str, *, scene_idx: int = 0, duration_sec: float = 6.0) -> str:
    """Adobe Premiere Pro-style subtle cinema LUT grade, adaptive sharpening, film grain & smooth motion."""
    dur = max(2.0, float(duration_sec))
    # Alternate subtle push-in vs pull-back camera movement across consecutive scenes
    if scene_idx % 2 == 0:
        cam = (
            f"scale=w='1080+76*min(1\\,t/{dur:.2f})':h='1920+136*min(1\\,t/{dur:.2f})':eval=frame,"
            "crop=1080:1920:(iw-1080)/2:(ih-1920)/2"
        )
    else:
        cam = (
            f"scale=w='1080+76*(1-min(1\\,t/{dur:.2f}))':h='1920+136*(1-min(1\\,t/{dur:.2f}))':eval=frame,"
            "crop=1080:1920:(iw-1080)/2:(ih-1920)/2"
        )

    luts: dict[str, str] = {
        "science_space": "eq=contrast=1.10:brightness=-0.04:saturation=1.16,colorbalance=bs=0.06:rm=0.03:bm=0.05",
        "cyber_security": "eq=contrast=1.12:brightness=-0.05:saturation=1.08,colorbalance=rs=0.06:gs=-0.02:bm=0.02",
        "ai_tech": "eq=contrast=1.09:brightness=-0.03:saturation=1.12,colorbalance=bs=0.06:gs=0.02:rm=-0.02",
        "coding_diy": "eq=contrast=1.08:brightness=-0.03:saturation=1.10,colorbalance=gs=0.04:rs=0.02:bm=0.02",
        "health_facts": "eq=contrast=1.05:brightness=0.02:saturation=1.08,colorbalance=rs=0.03:gs=0.02:bs=-0.02",
        "sports_viral": "eq=contrast=1.11:brightness=-0.02:saturation=1.18,colorbalance=rs=0.03:gs=0.04:bm=-0.02",
        "editorial_news": "eq=contrast=1.06:brightness=-0.01:saturation=0.92,colorbalance=rs=0.04:gs=0.02:bs=-0.03",
        "geo_map_whatif": "eq=contrast=1.09:brightness=-0.03:saturation=1.12,colorbalance=bs=0.06:gs=0.03",
        "protocol_discipline": "eq=contrast=1.12:brightness=-0.05:saturation=0.88,colorbalance=rs=0.03:bs=0.02",
    }
    grade = luts.get(world_key, luts["ai_tech"])
    return f"{cam},{grade},cas=0.22,noise=alls=3:allf=t+u,vignette=PI/6.4"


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
    bg_video_path: Path | None = None,
    world_key: str = "ai_tech",
    scene_idx: int = 0,
    visual_mode: str = "threejs_hero_world",
) -> dict[str, Any]:
    """Deterministically render one dynamic cinema/3D/SVG scene to 1080x1920 H.264 MP4 via FFmpeg pipe."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    out_preview_png.parent.mkdir(parents=True, exist_ok=True)
    total_frames = max(30, int(round(max(1.5, duration_sec) * fps)))
    preview_frame = max(1, min(total_frames - 1, int(round(total_frames * 0.62))))
    use_live_bg = bool(bg_video_path and Path(bg_video_path).exists() and Path(bg_video_path).stat().st_size > 20_000)

    rel_html = html_path.resolve().relative_to(serve_root.resolve()).as_posix()

    def _run_with_browser(b: Browser) -> dict[str, Any]:
        with _LocalAssetServer(serve_root) as srv:
            url = f"http://127.0.0.1:{srv.port}/{rel_html}"
            page = b.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            try:
                page.goto(url, wait_until="load", timeout=45_000)
                page.wait_for_function("() => window.__ready3D === true", timeout=45_000)

                renderer_info = page.evaluate(
                    """() => {
                        const c = document.getElementById('webgl-canvas');
                        const gl = c && (c.getContext('webgl2') || c.getContext('webgl'));
                        if (!gl) return 'HTML5_SVG_CINEMA';
                        const d = gl.getExtension('WEBGL_debug_renderer_info');
                        return d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
                    }"""
                )

                if use_live_bg and bg_video_path is not None:
                    grade_vf = premiere_grade_filter(world_key, scene_idx=scene_idx, duration_sec=duration_sec)
                    blur_fx = ",gblur=sigma=8" if visual_mode == "doc_vector_stage" else (",gblur=sigma=4" if visual_mode == "kinetic_quote" else "")
                    # Sample transparent HTML5/SVG overlay at 15fps (butter smooth UI/SVG) over full 30fps live video!
                    ov_fps = 15
                    ov_frames = max(15, int(round(max(1.5, duration_sec) * ov_fps)))
                    ff_cmd = [
                        "ffmpeg", "-y", "-loglevel", "error",
                        "-stream_loop", "-1", "-i", str(bg_video_path),
                        "-f", "image2pipe", "-vcodec", "png", "-framerate", str(ov_fps), "-i", "-",
                        "-filter_complex",
                        (
                            f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
                            f"fps={fps},{grade_vf}{blur_fx}[bg];"
                            f"[1:v]fps={fps},format=rgba[ov];"
                            f"[bg][ov]overlay=0:0:shortest=1,format=yuv420p[vout]"
                        ),
                        "-map", "[vout]",
                        "-t", f"{duration_sec:.3f}",
                        "-an",
                        "-c:v", "h264_videotoolbox",
                        "-b:v", bitrate,
                        "-pix_fmt", "yuv420p",
                        "-g", "30",
                        str(out_mp4),
                    ]
                    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
                    assert proc.stdin is not None
                    try:
                        for frame_i in range(ov_frames):
                            t_sec = frame_i / ov_fps
                            page.evaluate(f"window.__seek3D({t_sec:.4f})")
                            buf = page.screenshot(type="png", full_page=False, omit_background=True)
                            proc.stdin.write(buf)
                    finally:
                        proc.stdin.close()
                        stderr_bytes = proc.stderr.read() if proc.stderr else b""
                        rc = proc.wait(timeout=90)
                        if rc != 0:
                            raise RuntimeError(
                                f"Live-video cinema composite failed ({rc}): {stderr_bytes.decode('utf-8', 'ignore')[-800:]}"
                            )
                    # Extract crisp preview frame straight from final composited MP4 (includes real video background!)
                    prev_t = max(0.3, min(duration_sec - 0.3, duration_sec * 0.62))
                    subprocess.run(
                        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{prev_t:.2f}", "-i", str(out_mp4), "-frames:v", "1", str(out_preview_png)],
                        check=False,
                    )
                    return {
                        "mp4_path": str(out_mp4),
                        "preview_png": str(out_preview_png),
                        "frames": total_frames,
                        "fps": fps,
                        "webgl_renderer": f"LIVE_VIDEO+{renderer_info}",
                    }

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
