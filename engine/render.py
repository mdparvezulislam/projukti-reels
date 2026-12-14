"""FFmpeg M1 VideoToolbox video assembly, Ken Burns motion, sidechain BGM ducking, and caption overlay."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from core.ai_router import heavy_stage_lock
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from engine.captions import build_ass_subtitles, build_caption_overlay_concat
from engine.tts import probe_duration_sec


def _zoompan_filter(motion: str, frames: int) -> str:
    """Return smooth 30fps 1080x1920 zoompan filter on upscaled 2160x3840 canvas."""
    if motion == "zoom_in_fast":
        expr = "min(zoom+0.0018,1.12)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "pan_up":
        expr = "1.12"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = f"max(0,(ih-ih/zoom)*(1-on/{max(1, frames)}))"
    elif motion == "slide_left":
        expr = "1.10"
        x_expr = f"max(0,(iw-iw/zoom)*(1-on/{max(1, frames)}))"
        y_expr = "ih/2-(ih/zoom/2)"
    elif motion == "static_clean":
        expr = "1.0"
        x_expr = "0"
        y_expr = "0"
    else:  # zoom_in_slow / pulse_glow
        expr = "min(zoom+0.0012,1.12)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    return (
        f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
        f"zoompan=z='{expr}':x='{x_expr}':y='{y_expr}':d={frames}:s=1080x1920:fps=30,"
        f"format=yuv420p"
    )


def _select_bgm_track() -> Path | None:
    bgm_dir = settings.assets_dir / "bgm"
    manifest = bgm_dir / "manifest.json"
    if manifest.exists():
        try:
            items = json.loads(manifest.read_text(encoding="utf-8"))
            for item in items:
                p = Path(item["path"])
                if p.exists():
                    return p
        except Exception:
            pass
    wavs = sorted(bgm_dir.glob("*.wav")) + sorted(bgm_dir.glob("*.mp3"))
    return wavs[0] if wavs else None


def _run_ffmpeg(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({res.returncode}):\n{res.stderr[-1500:]}")


def render_script_video(
    script_id: int,
    font_scale: float = 1.0,
    margin_v: int = 380,
    use_mlx_whisper: bool = False,
) -> dict[str, Any]:
    """Assemble scenes, TTS audio, sidechain-ducked BGM, and Bangla/EN captions via VideoToolbox."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")

    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    if not scenes:
        raise ValueError(f"No scenes found for script {script_id}")

    work_dir = settings.out_dir / "renders" / f"script_{script_id}"
    clips_dir = work_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    ass_path = build_ass_subtitles(
        script_id=script_id,
        out_ass=work_dir / "captions.ass",
        font_scale=font_scale,
        margin_v=margin_v,
        use_mlx_whisper=use_mlx_whisper,
    )

    scene_clips: list[Path] = []
    voice_clips: list[Path] = []
    total_duration = 0.0

    with heavy_stage_lock:
        for scene in scenes:
            order_no = int(scene["order_no"])
            dur = float(scene["duration_sec"])
            total_duration += dur
            frames = max(30, int(round(dur * 30)))

            visual_src = Path(scene["visual_path"]) if scene.get("visual_path") else None
            png_fallback = settings.out_dir / "visuals" / f"script_{script_id}" / f"scene_{order_no:02d}.png"
            if not visual_src or not visual_src.exists():
                visual_src = png_fallback
            if not visual_src.exists():
                raise FileNotFoundError(f"Visual missing for scene {order_no}: {visual_src}")

            clip_mp4 = clips_dir / f"scene_{order_no:02d}.mp4"
            if visual_src.suffix.lower() in {".mp4", ".mov", ".webm"}:
                _run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(visual_src),
                        "-t", f"{dur:.3f}",
                        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p",
                        "-an", "-c:v", "h264_videotoolbox", "-b:v", "6M",
                        str(clip_mp4),
                    ]
                )
            else:
                vf = _zoompan_filter(str(scene.get("motion") or "zoom_in_slow"), frames)
                _run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-loop", "1", "-i", str(visual_src),
                        "-t", f"{dur:.3f}",
                        "-vf", vf,
                        "-an", "-c:v", "h264_videotoolbox", "-b:v", "6M",
                        str(clip_mp4),
                    ]
                )
            scene_clips.append(clip_mp4)

            audio_src = Path(scene["audio_path"]) if scene.get("audio_path") else None
            voice_wav = clips_dir / f"voice_{order_no:02d}.wav"
            if audio_src and audio_src.exists():
                _run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-i", str(audio_src),
                        "-af", f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},aresample=44100",
                        "-ac", "2", "-c:a", "pcm_s16le",
                        str(voice_wav),
                    ]
                )
            else:
                _run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                        "-t", f"{dur:.3f}", "-c:a", "pcm_s16le",
                        str(voice_wav),
                    ]
                )
            voice_clips.append(voice_wav)

        # Concat video clips
        v_list = work_dir / "video_concat.txt"
        v_list.write_text("\n".join(f"file '{c.resolve()}'" for c in scene_clips), encoding="utf-8")
        raw_video = work_dir / "video_raw.mp4"
        _run_ffmpeg(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(raw_video)]
        )

        # Concat voice clips
        a_list = work_dir / "voice_concat.txt"
        a_list.write_text("\n".join(f"file '{a.resolve()}'" for a in voice_clips), encoding="utf-8")
        voice_mix = work_dir / "voice_full.wav"
        _run_ffmpeg(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(a_list), "-c", "copy", str(voice_mix)]
        )

        # Mix voice + sidechain-ducked BGM + loudnorm
        bgm_track = _select_bgm_track()
        mixed_audio = work_dir / "audio_master.wav"
        if bgm_track and bgm_track.exists():
            _run_ffmpeg(
                [
                    "ffmpeg", "-y",
                    "-i", str(voice_mix),
                    "-stream_loop", "-1", "-i", str(bgm_track),
                    "-t", f"{total_duration:.3f}",
                    "-filter_complex",
                    (
                        "[0:a]aresample=44100,asplit=2[v1][v2];"
                        "[1:a]aresample=44100,volume=0.28[bgm];"
                        "[bgm][v2]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=350[ducked];"
                        "[v1][ducked]amix=inputs=2:duration=first:dropout_transition=2,"
                        "loudnorm=I=-14:LRA=11:TP=-1.5,aresample=44100[outa]"
                    ),
                    "-map", "[outa]", "-c:a", "pcm_s16le",
                    str(mixed_audio),
                ]
            )
        else:
            _run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", str(voice_mix),
                    "-af", "loudnorm=I=-14:LRA=11:TP=-1.5,aresample=44100",
                    "-c:a", "pcm_s16le",
                    str(mixed_audio),
                ]
            )

        # Build Chromium-shaped RGBA PNG caption overlay track (works without libass!)
        cap_concat = build_caption_overlay_concat(
            script_id=script_id,
            out_dir=work_dir,
            total_duration=total_duration,
            font_scale=font_scale,
            use_mlx_whisper=use_mlx_whisper,
        )
        overlay_y = max(1220, 1920 - margin_v - 260)

        # Overlay captions + mux with VideoToolbox
        final_mp4 = work_dir / f"projukti_reel_{script_id}.mp4"
        _run_ffmpeg(
            [
                "ffmpeg", "-y",
                "-i", str(raw_video),
                "-f", "concat", "-safe", "0", "-i", str(cap_concat),
                "-i", str(mixed_audio),
                "-filter_complex",
                f"[1:v]fps=30,format=rgba[cap];[0:v][cap]overlay=0:{overlay_y}:eof_action=pass,format=yuv420p[vout]",
                "-map", "[vout]", "-map", "2:a:0",
                "-c:v", "h264_videotoolbox", "-b:v", "8M", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                "-shortest",
                str(final_mp4),
            ]
        )

        # Thumbnail at 1.0s
        thumb_jpg = work_dir / f"thumb_{script_id}.jpg"
        _run_ffmpeg(
            [
                "ffmpeg", "-y", "-ss", "1.0", "-i", str(final_mp4),
                "-frames:v", "1", "-q:v", "2",
                str(thumb_jpg),
            ]
        )

    final_dur = probe_duration_sec(final_mp4)
    render_id = sqlite_store.execute(
        """
        INSERT INTO renders (
            script_id, final_mp4, thumbnail_path, captions_ass_path,
            duration_sec, resolution, status, created_at
        ) VALUES (?, ?, ?, ?, ?, '1080x1920', 'rendered', ?)
        """,
        (script_id, str(final_mp4), str(thumb_jpg), str(ass_path), final_dur, utcnow_iso()),
    )
    sqlite_store.execute(
        "UPDATE scripts SET status = 'rendered', updated_at = ? WHERE id = ?",
        (utcnow_iso(), script_id),
    )

    return {
        "render_id": render_id,
        "script_id": script_id,
        "final_mp4": str(final_mp4),
        "thumbnail_path": str(thumb_jpg),
        "captions_ass_path": str(ass_path),
        "duration_sec": final_dur,
        "resolution": "1080x1920",
    }
