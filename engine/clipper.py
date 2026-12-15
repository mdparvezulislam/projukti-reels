"""FFmpeg 9:16 Smart Vertical Clipper & Reframer (smart_crop, blur_pad, split_stack) for extracted video moments."""

from __future__ import annotations

import subprocess
from pathlib import Path

from core.models import FramingMode


def build_reframe_vf(framing_mode: FramingMode, focus_x_pct: float = 50.0) -> str:
    """Build deterministic FFmpeg filtergraph converting any source aspect ratio to 1080x1920 @ 30fps."""
    pct = max(15.0, min(85.0, float(focus_x_pct))) / 100.0
    if framing_mode == "smart_crop":
        # Center crop horizontally around focus_x_pct using ih*9/16 aspect window
        return (
            f"scale=-2:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920:max(0\\,min(iw-1080\\,(iw-1080)*{pct:.2f})):max(0\\,(ih-1920)/2),"
            f"fps=30,format=yuv420p"
        )
    if framing_mode == "split_stack":
        # Bottom 58% (1080x1114) plays source video; top 42% (1080x806) dark studio backdrop for HUD/Hook
        return (
            "split[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            "boxblur=28:4,eq=brightness=-0.26:saturation=0.85[base];"
            "[fg]scale=1080:1114:force_original_aspect_ratio=decrease,"
            "pad=1080:1114:(ow-iw)/2:(oh-ih)/2:color=#090D16[bot];"
            "[base][bot]overlay=0:806,fps=30,format=yuv420p"
        )
    # Default: blur_pad — sharp foreground centered at 1080px width over dark blurred fill (protects wide demos)
    return (
        "split[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "boxblur=24:4,eq=brightness=-0.20:saturation=0.90[base];"
        "[fg]scale=1080:1180:force_original_aspect_ratio=decrease[mid];"
        "[base][mid]overlay=(W-w)/2:(H-h)/2-40,fps=30,format=yuv420p"
    )


def extract_reframed_clip(
    source_video: Path,
    start_sec: float,
    end_sec: float,
    out_mp4: Path,
    framing_mode: FramingMode = "blur_pad",
    focus_x_pct: float = 50.0,
    keep_audio: bool = True,
) -> tuple[Path, Path | None]:
    """Cut [start_sec, end_sec] from source_video, reframe to 1080x1920, and optionally save WAV audio."""
    if not source_video.exists():
        raise FileNotFoundError(f"Source video missing: {source_video}")

    dur = max(2.5, float(end_sec) - float(start_sec))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    vf = build_reframe_vf(framing_mode, focus_x_pct=focus_x_pct)

    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-t",
        f"{dur:.3f}",
        "-i",
        str(source_video),
    ]
    if "[" in vf:
        cmd.extend(["-filter_complex", f"[0:v]{vf}[vout]", "-map", "[vout]"])
    else:
        cmd.extend(["-vf", vf, "-map", "0:v:0"])

    cmd.extend(
        [
            "-an",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "8M",
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ]
    )
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Clip extraction failed:\n{res.stderr[-1000:]}")

    audio_wav: Path | None = None
    if keep_audio:
        audio_wav = out_mp4.with_suffix(".wav")
        a_res = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{max(0.0, start_sec):.3f}",
                "-t",
                f"{dur:.3f}",
                "-i",
                str(source_video),
                "-vn",
                "-ac",
                "2",
                "-ar",
                "44100",
                "-c:a",
                "pcm_s16le",
                str(audio_wav),
            ],
            capture_output=True,
            text=True,
        )
        if a_res.returncode != 0 or not audio_wav.exists():
            audio_wav = None

    return out_mp4, audio_wav
