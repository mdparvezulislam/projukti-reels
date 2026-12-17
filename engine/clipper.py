"""FFmpeg Pro Video Editor: silence-trim jump cuts, studio voice mastering, auto 9:16 fill, and quality grading."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from core.models import FramingMode


def probe_video_info(video_path: Path) -> dict[str, float | int | bool]:
    """Probe width, height, duration, and audio presence via ffprobe."""
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height:format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    try:
        data = json.loads(res.stdout or "{}")
    except Exception:
        data = {}
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    return {
        "width": int(v_stream.get("width") or 1080),
        "height": int(v_stream.get("height") or 1920),
        "duration": round(dur, 2),
        "has_audio": has_audio,
    }


def build_reframe_vf(
    framing_mode: FramingMode,
    focus_x_pct: float = 50.0,
    src_width: int = 1920,
    src_height: int = 1080,
    enhance_quality: bool = True,
) -> str:
    """Build FFmpeg filtergraph converting any source aspect ratio cleanly to 1080x1920 @ 30fps."""
    pct = max(15.0, min(85.0, float(focus_x_pct))) / 100.0
    grade = (
        ",hqdn3d=1.2:1.2:4:4,unsharp=5:5:0.40:5:5:0.0,eq=contrast=1.05:saturation=1.08:brightness=0.01"
        if enhance_quality
        else ""
    )

    # auto_fill: full-screen edge-to-edge 1080x1920 if source is vertical; blur_pad if landscape
    effective_mode = framing_mode
    if framing_mode == "auto_fill":
        effective_mode = "full_vertical" if src_height >= src_width else "blur_pad"  # type: ignore[assignment]

    if effective_mode == "full_vertical":
        return (
            f"scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,fps=30{grade},format=yuv420p"
        )
    if effective_mode == "smart_crop":
        return (
            f"scale=-2:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920:max(0\\,min(iw-1080\\,(iw-1080)*{pct:.2f})):max(0\\,(ih-1920)/2),"
            f"fps=30{grade},format=yuv420p"
        )
    if effective_mode == "split_stack":
        return (
            "split[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            "boxblur=28:4,eq=brightness=-0.26:saturation=0.85[base];"
            "[fg]scale=1080:1114:force_original_aspect_ratio=decrease,"
            "pad=1080:1114:(ow-iw)/2:(oh-ih)/2:color=#090D16[bot];"
            f"[base][bot]overlay=0:806,fps=30{grade},format=yuv420p"
        )
    return (
        "split[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        "boxblur=24:4,eq=brightness=-0.20:saturation=0.90[base];"
        "[fg]scale=1080:1180:force_original_aspect_ratio=decrease[mid];"
        f"[base][mid]overlay=(W-w)/2:(H-h)/2-40,fps=30{grade},format=yuv420p"
    )


def detect_active_intervals(
    source_video: Path,
    start_sec: float,
    end_sec: float,
    noise_db: str = "-32dB",
    min_silence_sec: float = 0.48,
) -> list[tuple[float, float]]:
    """Use FFmpeg silencedetect to trim dead pauses while keeping natural 0.08s breathing room."""
    dur = max(0.5, float(end_sec) - float(start_sec))
    res = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-ss",
            f"{max(0.0, start_sec):.3f}",
            "-t",
            f"{dur:.3f}",
            "-i",
            str(source_video),
            "-af",
            f"silencedetect=noise={noise_db}:d={min_silence_sec}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in (res.stderr or "").splitlines():
        if "silence_start:" in line:
            m = re.search(r"silence_start:\s*([0-9.]+)", line)
            if m:
                cur_start = float(m.group(1))
        elif "silence_end:" in line and cur_start is not None:
            m = re.search(r"silence_end:\s*([0-9.]+)", line)
            if m:
                silences.append((cur_start, float(m.group(1))))
                cur_start = None
    if cur_start is not None:
        silences.append((cur_start, dur))

    if not silences:
        return [(round(start_sec, 3), round(end_sec, 3))]

    active: list[tuple[float, float]] = []
    cursor = 0.0
    pad = 0.08
    for s_st, s_en in silences:
        seg_start = max(0.0, cursor - pad)
        seg_end = min(dur, s_st + pad)
        if seg_end - seg_start >= 0.45:
            active.append((round(start_sec + seg_start, 3), round(start_sec + seg_end, 3)))
        cursor = s_en

    if dur - cursor >= 0.45:
        active.append((round(start_sec + max(0.0, cursor - pad), 3), round(end_sec, 3)))

    # Merge intervals separated by < 0.25s so cuts never feel jittery
    merged: list[tuple[float, float]] = []
    for st, en in active:
        if merged and (st - merged[-1][1]) < 0.25:
            merged[-1] = (merged[-1][0], max(merged[-1][1], en))
        else:
            merged.append((st, en))

    return merged or [(round(start_sec, 3), round(end_sec, 3))]


def extract_reframed_clip(
    source_video: Path,
    start_sec: float,
    end_sec: float,
    out_mp4: Path,
    framing_mode: FramingMode = "auto_fill",
    focus_x_pct: float = 50.0,
    keep_audio: bool = True,
    trim_silence: bool = False,
    enhance_quality: bool = True,
    pace_speed: float = 1.0,
    master_voice: bool = True,
) -> tuple[Path, Path | None]:
    """Cut, silence-trim, pace-adjust, reframe to 1080x1920, and master voice audio."""
    if not source_video.exists() or not source_video.is_file():
        raise FileNotFoundError(f"Source video missing: {source_video}")

    info = probe_video_info(source_video)
    src_w = int(info["width"])
    src_h = int(info["height"])
    has_audio = bool(info["has_audio"])

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    vf_base = build_reframe_vf(
        framing_mode,
        focus_x_pct=focus_x_pct,
        src_width=src_w,
        src_height=src_h,
        enhance_quality=enhance_quality,
    )
    speed = max(0.9, min(1.25, float(pace_speed)))

    intervals = (
        detect_active_intervals(source_video, start_sec, end_sec)
        if (trim_silence and has_audio)
        else [(round(max(0.0, start_sec), 3), round(max(start_sec + 0.8, end_sec), 3))]
    )

    if len(intervals) == 1:
        s_t, e_t = intervals[0]
        dur = max(0.8, e_t - s_t)
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{s_t:.3f}",
            "-t",
            f"{dur:.3f}",
            "-i",
            str(source_video),
        ]
        if "[" in vf_base:
            speed_chain = f",setpts=PTS/{speed:.3f}" if abs(speed - 1.0) > 0.01 else ""
            cmd.extend(["-filter_complex", f"[0:v]{vf_base}{speed_chain}[vout]", "-map", "[vout]"])
        else:
            speed_chain = f",setpts=PTS/{speed:.3f}" if abs(speed - 1.0) > 0.01 else ""
            cmd.extend(["-vf", f"{vf_base}{speed_chain}", "-map", "0:v:0"])
        cmd.extend(["-an", "-c:v", "h264_videotoolbox", "-b:v", "10M", "-pix_fmt", "yuv420p", str(out_mp4)])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Clip extraction failed:\n{res.stderr[-1000:]}")
    else:
        # Multi-cut silence-trimmed jump-cut assembly
        seg_files: list[Path] = []
        seg_wavs: list[Path] = []
        tmp_dir = out_mp4.parent / f"_segs_{out_mp4.stem}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            for idx, (s_t, e_t) in enumerate(intervals[:12]):
                seg_mp4 = tmp_dir / f"seg_{idx:02d}.mp4"
                dur = max(0.45, e_t - s_t)
                cmd = ["ffmpeg", "-y", "-ss", f"{s_t:.3f}", "-t", f"{dur:.3f}", "-i", str(source_video)]
                speed_chain = f",setpts=PTS/{speed:.3f}" if abs(speed - 1.0) > 0.01 else ""
                if "[" in vf_base:
                    cmd.extend(["-filter_complex", f"[0:v]{vf_base}{speed_chain}[vout]", "-map", "[vout]"])
                else:
                    cmd.extend(["-vf", f"{vf_base}{speed_chain}", "-map", "0:v:0"])
                cmd.extend(["-an", "-c:v", "h264_videotoolbox", "-b:v", "10M", "-pix_fmt", "yuv420p", str(seg_mp4)])
                subprocess.run(cmd, capture_output=True, check=True)
                seg_files.append(seg_mp4)

                if keep_audio and has_audio:
                    seg_wav = tmp_dir / f"seg_{idx:02d}.wav"
                    a_flt = f"atempo={speed:.3f}," if abs(speed - 1.0) > 0.01 else ""
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-ss", f"{s_t:.3f}", "-t", f"{dur:.3f}", "-i", str(source_video),
                            "-vn", "-af", f"{a_flt}aresample=44100", "-ac", "2", "-c:a", "pcm_s16le", str(seg_wav),
                        ],
                        capture_output=True,
                        check=True,
                    )
                    seg_wavs.append(seg_wav)

            v_list = tmp_dir / "v_list.txt"
            v_list.write_text("\n".join(f"file '{p.resolve()}'" for p in seg_files), encoding="utf-8")
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(out_mp4)],
                capture_output=True,
                check=True,
            )

            audio_wav: Path | None = None
            if keep_audio and has_audio and seg_wavs:
                audio_wav = out_mp4.with_suffix(".wav")
                a_list = tmp_dir / "a_list.txt"
                a_list.write_text("\n".join(f"file '{p.resolve()}'" for p in seg_wavs), encoding="utf-8")
                master_af = (
                    "highpass=f=85,afftdn=nf=-22,equalizer=f=200:t=q:w=1.2:g=2.4,"
                    "equalizer=f=3200:t=q:w=1.5:g=2.0,acompressor=threshold=-18dB:ratio=2.6:attack=10:release=120,aresample=44100"
                    if master_voice
                    else "aresample=44100"
                )
                subprocess.run(
                    ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(a_list), "-af", master_af, "-c:a", "pcm_s16le", str(audio_wav)],
                    capture_output=True,
                    check=True,
                )
            return out_mp4, audio_wav
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    audio_wav = None
    if keep_audio and has_audio:
        audio_wav = out_mp4.with_suffix(".wav")
        s_t, e_t = intervals[0]
        dur = max(0.8, e_t - s_t)
        a_parts: list[str] = []
        if abs(speed - 1.0) > 0.01:
            a_parts.append(f"atempo={speed:.3f}")
        if master_voice:
            a_parts.extend([
                "highpass=f=85",
                "afftdn=nf=-22",
                "equalizer=f=200:t=q:w=1.2:g=2.4",
                "equalizer=f=3200:t=q:w=1.5:g=2.0",
                "acompressor=threshold=-18dB:ratio=2.6:attack=10:release=120",
            ])
        a_parts.append("aresample=44100")
        a_res = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{s_t:.3f}",
                "-t",
                f"{dur:.3f}",
                "-i",
                str(source_video),
                "-vn",
                "-af",
                ",".join(a_parts),
                "-ac",
                "2",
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
