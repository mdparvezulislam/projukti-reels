#!/usr/bin/env python3
"""Offline real-video end-to-end smoke test for the Projukti Reels render pipeline.

This CLI builds a throw-away workspace (SQLite DB, out/, assets/), seeds one script
with generated narration WAVs and PIL visual cards, then calls the REAL
``engine.render.render_script_video`` code path. It never calls TTS, AI or stock
APIs and never reads/writes production ``db/``, ``out/`` or production assets.

Run::

    uv run --no-sync python scripts/smoke_e2e.py

Use ``--keep`` to keep the isolated workspace for inspection. The command prints a
JSON summary on stdout and exits non-zero when any verification check fails.
See docs/SMOKE_E2E.md for the full stage coverage and prerequisites.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

TARGET_WIDTH = 1080
TARGET_HEIGHT = 1920
DEFAULT_SCENE_COUNT = 2
DEFAULT_SCENE_DURATION_SEC = 2.4
DEFAULT_DURATION_TOLERANCE_SEC = 0.4
MIN_SCENE_DURATION_SEC = 1.0
MAX_SCENES = 6
VIDEOTOOLBOX_ENCODER = "h264_videotoolbox"

SMOKE_NARRATIONS = (
    "Local AI reels render fast offline.",
    "No cloud keys or network needed.",
    "Every caption, clip and audio track is real.",
    "The smoke test leaves production untouched.",
    "Video and audio stay perfectly in sync.",
    "Final scene exits cleanly with zero errors.",
)

SCRIPT_TITLE = "Offline E2E Smoke Reel"

# Sensitive/dynamic keys loaded from the repo .env must be neutralised BEFORE
# core.config is imported. Empty env values override pydantic-settings dotenv values.
ENV_OVERRIDES: dict[str, str] = {
    "GEMINI_API_KEY": "",
    "PEXELS_API_KEY": "",
    "PIXABAY_API_KEY": "",
    "FISH_API_KEY": "",
    "CARTESIA_API_KEY": "",
    "SARVAM_API_KEY": "",
    "ELEVENLABS_API_KEY": "",
    "YOUTUBE_REFRESH_TOKEN": "",
    "META_PAGE_ACCESS_TOKEN": "",
    "META_APP_SECRET": "",
    "ENABLE_LYRIA_BGM": "false",
    "ENABLE_GEMINI_IMAGE": "false",
    "ENABLE_GEMINI_OMNI": "false",
    "DEFAULT_VISUAL_STYLE": "cinematic_cards",
    "DEFAULT_LANGUAGE": "en",
    "DEFAULT_TTS_PROVIDER": "edge",
    "VIDEO_REALISM_TIER": "stock_free",
    "PUBLISH_MODE": "sandbox",
}


class PrerequisiteError(RuntimeError):
    """Raised when the host cannot run the real macOS VideoToolbox smoke path."""


def _log(message: str) -> None:
    print(f"[smoke_e2e] {message}", file=sys.stderr, flush=True)


def _check(ok: bool, detail: str) -> dict[str, Any]:
    return {"ok": bool(ok), "detail": detail}


def _to_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _run_command(
    cmd: list[str], *, timeout: float = 120.0, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a child process, converting missing tools / timeouts into clear errors."""
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise PrerequisiteError(f"Required executable not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"Command timed out after {timeout:.0f}s: {' '.join(cmd[:5])}..."
        ) from exc


def detect_prerequisites() -> dict[str, Any]:
    """Detect host tools needed by the real render path (safe to call without env setup)."""
    info: dict[str, Any] = {
        "python": platform.python_version(),
        "platform": f"{platform.system().lower()}-{platform.machine().lower()}",
        "ffmpeg": shutil.which("ffmpeg") or "",
        "ffprobe": shutil.which("ffprobe") or "",
        "pillow": importlib.util.find_spec("PIL") is not None,
        "h264_videotoolbox": False,
        "playwright": importlib.util.find_spec("playwright") is not None,
        "chromium": False,
        "chromium_path": "",
    }
    if info["ffmpeg"]:
        try:
            enc = subprocess.run(
                [str(info["ffmpeg"]), "-hide_banner", "-encoders"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            info["h264_videotoolbox"] = enc.returncode == 0 and VIDEOTOOLBOX_ENCODER in enc.stdout
        except Exception:
            info["h264_videotoolbox"] = False
    if info["playwright"]:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as pw:
                executable = pw.chromium.executable_path
            info["chromium_path"] = executable or ""
            info["chromium"] = bool(executable and Path(executable).is_file())
        except Exception as exc:  # pragma: no cover - depends on host browser install
            info["playwright_error"] = f"{type(exc).__name__}: {exc}"
    info["render_ready"] = all(
        [
            info["ffmpeg"],
            info["ffprobe"],
            info["pillow"],
            info["h264_videotoolbox"],
        ]
    )
    info["captions_ready"] = bool(info["render_ready"] and info["playwright"] and info["chromium"])
    return info


def _wrap_text(text: str, max_chars: int = 16) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > max_chars:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [text.strip() or "SMOKE"]


def _load_pil_font(font_path: Path | None, size: int) -> Any:
    from PIL import ImageFont

    if font_path is not None and Path(font_path).is_file():
        try:
            return ImageFont.truetype(str(font_path), size=size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def generate_visual_png(
    path: Path,
    *,
    scene_index: int,
    headline: str | None = None,
    subtext: str = "",
    font_path: Path | None = None,
) -> Path:
    """Create a deterministic 1080x1920 RGB PNG scene visual with Pillow."""
    from PIL import Image, ImageDraw

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    width, height = TARGET_WIDTH, TARGET_HEIGHT
    top = (8, 15, 28)
    bottom = (14, 44, 66)
    gradient = Image.new("RGB", (1, height))
    for y in range(height):
        t = y / max(1, height - 1)
        gradient.putpixel(
            (0, y),
            tuple(round(top[c] + (bottom[c] - top[c]) * t) for c in range(3)),
        )
    image = gradient.resize((width, height), Image.Resampling.BILINEAR).convert("RGB")
    draw = ImageDraw.Draw(image)

    palettes = (
        (34, 211, 238),
        (246, 200, 81),
        (52, 211, 153),
        (244, 114, 182),
        (167, 139, 250),
        (251, 146, 60),
    )
    accent = palettes[(max(1, scene_index) - 1) % len(palettes)]
    for x in range(0, width, 90):
        draw.line([(x, 0), (x, height)], fill=(20, 38, 56), width=2)
    for y in range(0, height, 90):
        draw.line([(0, y), (width, y)], fill=(20, 38, 56), width=2)
    draw.rectangle([0, 0, 18, height], fill=accent)
    draw.rectangle([18, 0, 28, height], fill=(248, 250, 252))

    # Decorative ring + corner ticks (deterministic geometry).
    cx = 810 if scene_index % 2 == 0 else 270
    cy = 320
    for radius, stroke in ((250, 10), (190, 4), (130, 2)):
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=accent,
            width=stroke,
        )
    draw.rectangle([80, 140, 100, 220], fill=accent)
    draw.rectangle([80, 232, 180, 246], fill=(148, 163, 184))

    label_font = _load_pil_font(font_path, 42)
    huge_font = _load_pil_font(font_path, 190)
    head_font = _load_pil_font(font_path, 104)
    body_font = _load_pil_font(font_path, 62)
    tiny_font = _load_pil_font(font_path, 38)

    def _centered(text: str, y: int, font: Any, fill: tuple[int, int, int]) -> None:
        box = draw.textbbox((0, 0), text, font=font)
        text_width = box[2] - box[0]
        draw.text(((width - text_width) / 2, y), text, font=font, fill=fill)

    draw.text((120, 148), "PROJUKTI REELS  /  SMOKE E2E", font=label_font, fill=(226, 232, 240))
    _centered(f"SCENE {scene_index:02d}", 520, huge_font, accent)
    draw.line([(170, 790), (910, 790)], fill=(71, 85, 105), width=4)
    head_lines = _wrap_text((headline or "OFFLINE RENDER CHECK").upper(), 16)
    y_cursor = 850
    for line in head_lines[:2]:
        _centered(line, y_cursor, head_font, (248, 250, 252))
        y_cursor += 128
    if subtext:
        _centered(subtext[:44], min(y_cursor + 30, 1180), body_font, (148, 163, 184))

    draw.rectangle([80, 1560, width - 80, 1572], fill=(30, 58, 78))
    draw.text(
        (110, 1620),
        "1080x1920  /  H.264  /  AAC  /  30 FPS",
        font=tiny_font,
        fill=(203, 213, 225),
    )
    draw.text(
        (110, 1690),
        "GENERATED LOCALLY - NO AI KEYS - NO NETWORK",
        font=tiny_font,
        fill=accent,
    )
    draw.text((110, 1790), "PROJUKTI REELS", font=label_font, fill=(100, 116, 139))

    image.save(path, format="PNG")
    if not path.is_file() or path.stat().st_size < 5000:
        raise RuntimeError(f"Generated visual is missing or too small: {path}")
    return path


def generate_scene_audio(path: Path, *, duration_sec: float, frequency_hz: float = 220.0) -> Path:
    """Create a deterministic stereo 44.1 kHz PCM WAV narration stand-in via FFmpeg."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    fade_out_start = max(0.0, float(duration_sec) - 0.12)
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={frequency_hz}:sample_rate=44100:duration={duration_sec:.3f}",
        "-af",
        f"volume=0.9,afade=t=in:st=0:d=0.04,afade=t=out:st={fade_out_start:.3f}:d=0.10",
        "-ac",
        "2",
        "-ar",
        "44100",
        "-c:a",
        "pcm_s16le",
        str(path),
    ]
    res = _run_command(cmd, timeout=60)
    if res.returncode != 0 or not path.is_file() or path.stat().st_size < 1000:
        raise RuntimeError(
            f"FFmpeg audio generation failed ({res.returncode}): {res.stderr[-800:]}"
        )
    return path


def probe_media(path: Path) -> dict[str, Any]:
    """Run ffprobe JSON inspection on a media file."""
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    res = _run_command(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(path),
        ],
        timeout=60,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed ({res.returncode}): {res.stderr[-800:]}")
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("ffprobe returned an unexpected payload")
    return data


def _parse_fps(raw: Any) -> float | None:
    text = str(raw or "")
    if "/" in text:
        num, _, den = text.partition("/")
        n, d = _to_float(num), _to_float(den)
        if n is not None and d:
            return n / d
        return None
    return _to_float(text)


def evaluate_media_checks(
    probe: dict[str, Any],
    *,
    expected_duration: float,
    duration_tolerance: float = DEFAULT_DURATION_TOLERANCE_SEC,
) -> dict[str, Any]:
    """Turn an ffprobe payload into explicit pass/fail checks + normalised streams."""
    streams = probe.get("streams") or []
    fmt = probe.get("format") or {}
    videos = [s for s in streams if str(s.get("codec_type") or "") == "video"]
    audios = [s for s in streams if str(s.get("codec_type") or "") == "audio"]
    video = videos[0] if videos else {}
    audio = audios[0] if audios else {}

    fmt_name = str(fmt.get("format_name") or "")
    duration = _to_float(fmt.get("duration"))
    if duration is None:
        duration = _to_float(video.get("duration"))
    size_bytes = _to_float(fmt.get("size"))
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    fps = _parse_fps(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    video_duration = _to_float(video.get("duration"))
    audio_duration = _to_float(audio.get("duration"))

    checks: dict[str, dict[str, Any]] = {}
    checks["video_stream_present"] = _check(
        bool(video), "video stream present" if video else "no video stream in ffprobe output"
    )
    checks["video_codec_h264"] = _check(
        str(video.get("codec_name") or "") == "h264",
        f"codec_name={video.get('codec_name')}",
    )
    checks["video_resolution_1080x1920"] = _check(
        (width, height) == (TARGET_WIDTH, TARGET_HEIGHT), f"{width}x{height}"
    )
    checks["video_pix_fmt_yuv420p"] = _check(
        str(video.get("pix_fmt") or "") == "yuv420p", f"pix_fmt={video.get('pix_fmt')}"
    )
    checks["video_fps_30"] = _check(
        fps is not None and abs(fps - 30.0) <= 0.05,
        f"avg_frame_rate={video.get('avg_frame_rate')} ({fps:.3f} fps)"
        if fps is not None
        else f"avg_frame_rate={video.get('avg_frame_rate')}",
    )
    checks["audio_stream_present"] = _check(
        bool(audio), "audio stream present" if audio else "no audio stream in ffprobe output"
    )
    checks["audio_codec_aac"] = _check(
        str(audio.get("codec_name") or "") == "aac", f"codec_name={audio.get('codec_name')}"
    )
    checks["audio_channels_stereo"] = _check(
        int(audio.get("channels") or 0) == 2, f"channels={audio.get('channels')}"
    )
    checks["audio_sample_rate_44100"] = _check(
        str(audio.get("sample_rate") or "") == "44100",
        f"sample_rate={audio.get('sample_rate')}",
    )
    checks["container_mp4"] = _check("mp4" in fmt_name.split(","), f"format_name={fmt_name}")
    duration_detail = (
        f"duration={duration:.3f}s expected={expected_duration:.3f}s "
        f"(delta={duration - expected_duration:+.3f}s, tolerance=+/-{duration_tolerance:.3f}s)"
        if duration is not None
        else "container duration missing from ffprobe output"
    )
    checks["duration_within_tolerance"] = _check(
        duration is not None and abs(duration - expected_duration) <= duration_tolerance,
        duration_detail,
    )
    if audio_duration is not None:
        checks["audio_duration_within_tolerance"] = _check(
            abs(audio_duration - expected_duration) <= duration_tolerance,
            f"audio_duration={audio_duration:.3f}s expected={expected_duration:.3f}s",
        )
    checks["file_non_empty"] = _check(
        size_bytes is not None and size_bytes > 100_000,
        f"size={int(size_bytes) if size_bytes is not None else 'unknown'} bytes",
    )

    return {
        "ok": all(item["ok"] for item in checks.values()),
        "checks": checks,
        "video": {
            "codec_name": video.get("codec_name"),
            "width": width,
            "height": height,
            "pix_fmt": video.get("pix_fmt"),
            "avg_frame_rate": video.get("avg_frame_rate"),
            "fps": round(fps, 3) if fps is not None else None,
            "duration_sec": video_duration,
            "codec_tag_string": video.get("codec_tag_string"),
        },
        "audio": {
            "codec_name": audio.get("codec_name"),
            "sample_rate": audio.get("sample_rate"),
            "channels": audio.get("channels"),
            "duration_sec": audio_duration,
            "bit_rate": audio.get("bit_rate"),
        },
        "container": {
            "format_name": fmt_name,
            "duration_sec": duration,
            "size_bytes": int(size_bytes) if size_bytes is not None else None,
            "bit_rate": fmt.get("bit_rate"),
        },
    }


def verify_decodable(path: Path) -> dict[str, Any]:
    """Fully decode video+audio with ffmpeg (errors are fatal) to prove playability."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    res = _run_command(
        [
            ffmpeg,
            "-v",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-f",
            "null",
            "-",
        ],
        timeout=120,
    )
    stderr = res.stderr.strip()
    return {
        "ok": res.returncode == 0 and not stderr,
        "returncode": res.returncode,
        "stderr": stderr[-800:],
    }


def prepare_workspace(requested: str | None) -> Path:
    """Create/validate an isolated disposable workspace directory."""
    repo_resolved = REPO_ROOT.resolve()
    if requested:
        path = Path(requested).expanduser()
        resolved = path.resolve()
        unsafe = {Path("/"), Path.home().resolve(), repo_resolved}
        if resolved in unsafe or resolved in repo_resolved.parents:
            raise ValueError(f"Refusing to use unsafe --work-dir: {resolved}")
        if path.exists():
            if not path.is_dir():
                raise ValueError(f"--work-dir exists and is not a directory: {path}")
            if any(path.iterdir()):
                raise ValueError(f"--work-dir must be empty or absent: {path}")
        else:
            path.mkdir(parents=True, exist_ok=True)
        return path.resolve()
    return Path(tempfile.mkdtemp(prefix="projukti_smoke_e2e_")).resolve()


def _copy_fonts(workspace: Path) -> list[str]:
    source = REPO_ROOT / "assets" / "fonts"
    if not source.is_dir():
        raise PrerequisiteError(f"Repository fonts directory missing: {source}")
    target = workspace / "assets" / "fonts"
    target.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for font in sorted(source.glob("*.ttf")):
        shutil.copy2(font, target / font.name)
        copied.append(font.name)
    if not copied:
        raise PrerequisiteError(f"No .ttf fonts found in {source}")
    return copied


def configure_environment(workspace: Path) -> dict[str, str]:
    """Point every app path at the temp workspace and neutralise external API keys."""
    workspace = workspace.resolve()
    overrides = dict(ENV_OVERRIDES)
    overrides.update(
        {
            "ROOT_DIR": str(workspace),
            "DB_PATH": str(workspace / "db" / "smoke.sqlite"),
            "DUCKDB_PATH": str(workspace / "db" / "smoke.duckdb"),
            "OUT_DIR": str(workspace / "out"),
            "ASSETS_DIR": str(workspace / "assets"),
        }
    )
    os.environ.update(overrides)
    return overrides


def _assert_isolated(settings: Any, workspace: Path) -> dict[str, str]:
    """Fail fast if any settings path points outside the temp workspace."""
    workspace = workspace.resolve()
    paths = {
        "root_dir": Path(settings.root_dir).resolve(),
        "db_path": Path(settings.db_path).resolve(),
        "duckdb_path": Path(settings.duckdb_path).resolve(),
        "out_dir": Path(settings.out_dir).resolve(),
        "assets_dir": Path(settings.assets_dir).resolve(),
    }
    outside = {
        name: str(path)
        for name, path in paths.items()
        if path != workspace and workspace not in path.parents
    }
    if outside:
        raise RuntimeError(f"Settings escaped the isolated workspace: {outside}")
    if str(getattr(settings, "gemini_api_key", "")).strip():
        raise RuntimeError("GEMINI_API_KEY is set; the smoke test must stay offline")
    return {name: str(path) for name, path in paths.items()}


def _build_narrations(scene_count: int) -> list[str]:
    narrations = list(SMOKE_NARRATIONS[:scene_count])
    while len(narrations) < scene_count:
        narrations.append(f"Smoke scene {len(narrations) + 1} verifies the real render path.")
    return narrations


def run_smoke(
    workspace: Path,
    *,
    scene_count: int,
    scene_duration: float,
    captions_mode: str,
    tolerance: float,
    prereq: dict[str, Any],
    summary: dict[str, Any],
) -> None:
    """Seed, render and verify inside the isolated workspace. Raises on failure."""
    workspace = workspace.resolve()
    captions_enabled = False
    if captions_mode == "on":
        if not prereq["captions_ready"]:
            raise PrerequisiteError(
                "--captions on requires Playwright Chromium; run: playwright install chromium"
            )
        captions_enabled = True
    elif captions_mode == "auto":
        captions_enabled = bool(prereq["captions_ready"])
        if not captions_enabled:
            summary["warnings"].append(
                "Playwright Chromium unavailable: captions disabled in auto mode."
            )
    summary["captions"] = {"mode": captions_mode, "enabled": captions_enabled}

    fonts = _copy_fonts(workspace)
    configure_environment(workspace)
    summary["environment"] = {**prereq, "fonts_copied": fonts}

    # Import only AFTER env overrides so core.config/settings and core.db read the temp paths.
    import engine.render as render_module
    from core.config import settings
    from core.db import sqlite_store, utcnow_iso

    isolated_paths = _assert_isolated(settings, workspace)
    summary["isolation"] = {"paths": isolated_paths, "gemini_api_key_empty": True}

    # ---- Seed one script + scenes with real generated media -------------------------
    narrations = _build_narrations(scene_count)
    now = utcnow_iso()
    body_json = json.dumps(
        {
            "smoke_test": True,
            "hook": narrations[0],
            "scenes": [{"narration": text} for text in narrations],
        },
        ensure_ascii=False,
    )
    script_id = sqlite_store.execute(
        """
        INSERT INTO scripts (
            title, language, genre, hook, seo_description, hashtags_json, body_json,
            scene_count, status, created_at, updated_at, source_mode, burn_captions,
            visual_style
        ) VALUES (?, 'en', 'tech', ?, ?, '[]', ?, ?, 'draft', ?, ?, 'ai_original', ?, ?)
        """,
        (
            SCRIPT_TITLE,
            narrations[0],
            "Deterministic offline smoke test for the real FFmpeg render path.",
            body_json,
            scene_count,
            now,
            now,
            1 if captions_enabled else 0,
            "cinematic_cards",
        ),
    )
    if script_id <= 0:
        raise RuntimeError("Failed to seed the scripts row")

    audio_dir = workspace / "out" / "audio" / f"script_{script_id}"
    seed_dir = workspace / "seed_assets" / f"script_{script_id}"
    font_path = workspace / "assets" / "fonts" / "Inter-Variable.ttf"
    scene_ids: list[int] = []
    scene_visuals: list[str] = []
    scene_audios: list[str] = []
    for index in range(1, scene_count + 1):
        audio_path = audio_dir / f"scene_{index:02d}.wav"
        visual_path = seed_dir / f"scene_{index:02d}.png"
        generate_visual_png(
            visual_path,
            scene_index=index,
            headline="LOCAL AI REELS" if index == 1 else "NO CLOUD KEYS",
            subtext=f"Generated PIL card for smoke scene {index}",
            font_path=font_path,
        )
        generate_scene_audio(
            audio_path,
            duration_sec=scene_duration,
            frequency_hz=220.0 + 40.0 * index,
        )
        scene_id = sqlite_store.execute(
            """
            INSERT INTO scenes (
                script_id, order_no, narration_text, on_screen_headline,
                on_screen_subtext, visual_prompt, template_type, motion, emotion,
                use_broll, duration_sec, audio_path, visual_path, stage_data_json,
                audio_mix_mode
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'neutral', 0, ?, ?, ?, '{}', 'tts_only')
            """,
            (
                script_id,
                index,
                narrations[index - 1],
                "LOCAL AI REELS" if index == 1 else "NO CLOUD KEYS",
                f"Generated PIL card for smoke scene {index}",
                "PIL-generated 1080x1920 gradient card",
                "hook_title_card" if index == 1 else "news_headline_card",
                "zoom_in_slow" if index % 2 == 1 else "pan_up",
                scene_duration,
                str(audio_path),
                str(visual_path),
            ),
        )
        scene_ids.append(scene_id)
        scene_visuals.append(str(visual_path))
        scene_audios.append(str(audio_path))

    expected_duration = round(scene_count * scene_duration, 3)
    summary["seed"] = {
        "script_id": script_id,
        "scene_ids": scene_ids,
        "scene_count": scene_count,
        "scene_duration_sec": scene_duration,
        "expected_duration_sec": expected_duration,
        "duration_tolerance_sec": tolerance,
        "visual_assets": scene_visuals,
        "audio_assets": scene_audios,
        "visual_generator": "Pillow PNG (1080x1920 RGB, deterministic)",
        "audio_generator": "FFmpeg lavfi sine PCM WAV (44.1kHz stereo)",
    }
    stages = summary["stages_exercised"]
    for stage in (
        "seed.sqlite:scripts+scenes",
        "generate.visual.pillow_png",
        "generate.audio.ffmpeg_sine_wav",
    ):
        stages.append(stage)

    # ---- Instrument the real caption builders (delegate to real implementations) ----
    capture: dict[str, Any] = {
        "ass_builder_called": False,
        "overlay_builder_called": False,
        "overlay_frames": 0,
        "overlay_concat_existed": False,
    }
    original_ass = getattr(render_module, "build_ass_subtitles", None)
    original_overlay = getattr(render_module, "build_caption_overlay_concat", None)

    def _wrapped_ass(*args: Any, **kwargs: Any) -> Any:
        capture["ass_builder_called"] = True
        out = original_ass(*args, **kwargs)
        out_path = Path(out)
        capture["ass_path"] = str(out_path)
        capture["ass_existed"] = out_path.is_file()
        capture["ass_bytes"] = out_path.stat().st_size if out_path.is_file() else 0
        return out

    def _wrapped_overlay(*args: Any, **kwargs: Any) -> Any:
        capture["overlay_builder_called"] = True
        out = original_overlay(*args, **kwargs)
        out_path = Path(out)
        capture["overlay_concat_existed"] = out_path.is_file()
        if out_path.is_file():
            text = out_path.read_text(encoding="utf-8", errors="replace")
            capture["overlay_frames"] = sum(
                1 for line in text.splitlines() if line.startswith("duration ")
            )
        return out

    if original_ass is not None:
        render_module.build_ass_subtitles = _wrapped_ass
    if original_overlay is not None:
        render_module.build_caption_overlay_concat = _wrapped_overlay

    progress_events: list[dict[str, Any]] = []

    def _progress(pct: int, label: str) -> None:
        event = {"pct": int(pct), "label": str(label)}
        if not progress_events or progress_events[-1] != event:
            progress_events.append(event)

    _log(f"seeded script {script_id} with {scene_count} scene(s); expected ~{expected_duration}s")
    render_started = time.monotonic()
    try:
        render_result = render_module.render_script_video(
            script_id,
            font_scale=1.0,
            margin_v=380,
            use_mlx_whisper=False,
            quality="high",
            burn_captions=captions_enabled,
            progress_cb=_progress,
        )
    finally:
        if original_ass is not None:
            render_module.build_ass_subtitles = original_ass
        if original_overlay is not None:
            render_module.build_caption_overlay_concat = original_overlay
    render_elapsed = round(time.monotonic() - render_started, 2)
    summary["render"] = {
        "render_id": render_result.get("render_id"),
        "script_id": render_result.get("script_id"),
        "final_mp4": render_result.get("final_mp4"),
        "thumbnail_path": render_result.get("thumbnail_path"),
        "captions_ass_path": render_result.get("captions_ass_path"),
        "duration_sec": render_result.get("duration_sec"),
        "resolution": render_result.get("resolution"),
        "elapsed_sec": render_elapsed,
        "progress_events": progress_events,
    }
    _log(f"render_script_video finished in {render_elapsed}s")

    # ---- Verification ---------------------------------------------------------------
    checks: dict[str, dict[str, Any]] = summary["checks"]
    stages.extend(
        [
            "render.zoompan_scene_clips(h264_videotoolbox)",
            "render.xfade_concat",
            "render.audio_mix(voice+synth_bgm+whoosh+loudnorm)",
            "render.final_encode(h264_videotoolbox+aac)",
            "render.thumbnail_jpg",
            "render.prune_and_cleanup",
        ]
    )
    if captions_enabled and capture["ass_builder_called"]:
        stages.append("captions.build_ass_subtitles")
    if captions_enabled and capture["overlay_builder_called"]:
        stages.append("captions.playwright_overlay_frames")

    final_mp4 = Path(str(render_result.get("final_mp4") or ""))
    thumb_path = Path(str(render_result.get("thumbnail_path") or ""))
    ass_path = Path(str(render_result.get("captions_ass_path") or ""))
    checks["render_returned_final_mp4"] = _check(
        bool(render_result.get("final_mp4"))
        and final_mp4.is_file()
        and final_mp4.stat().st_size > 0,
        f"final_mp4={final_mp4} exists={final_mp4.is_file()}",
    )
    checks["thumbnail_created"] = _check(
        bool(render_result.get("thumbnail_path"))
        and thumb_path.is_file()
        and thumb_path.stat().st_size > 0,
        f"thumbnail={thumb_path} size={thumb_path.stat().st_size if thumb_path.is_file() else 0}",
    )

    if final_mp4.is_file():
        probe = probe_media(final_mp4)
        evaluation = evaluate_media_checks(
            probe, expected_duration=expected_duration, duration_tolerance=tolerance
        )
        summary["ffprobe"] = {
            "video": evaluation["video"],
            "audio": evaluation["audio"],
            "container": evaluation["container"],
        }
        for name, item in evaluation["checks"].items():
            checks[f"media_{name}"] = item
        stages.append("verify.ffprobe")

        decode = verify_decodable(final_mp4)
        checks["decode_clean"] = _check(
            decode["ok"],
            f"ffmpeg decode rc={decode['returncode']} stderr={decode['stderr'] or '<empty'}",
        )
        summary["decode"] = decode
        if decode["ok"]:
            stages.append("verify.ffmpeg_decode")
    else:
        checks["media_verification"] = _check(False, "final MP4 missing; cannot ffprobe")

    if captions_enabled:
        ass_exists = ass_path.is_file() and ass_path.stat().st_size > 0
        dialogue_count = 0
        if ass_exists:
            ass_text = ass_path.read_text(encoding="utf-8", errors="replace")
            dialogue_count = sum(
                1 for line in ass_text.splitlines() if line.startswith("Dialogue:")
            )
        checks["captions_ass_created"] = _check(
            ass_exists and dialogue_count > 0,
            f"ass={ass_path} exists={ass_exists} dialogues={dialogue_count}",
        )
        summary["captions"]["ass_dialogues"] = dialogue_count
        summary["captions"]["overlay_frames"] = capture["overlay_frames"]
        summary["captions"]["ass_builder_called"] = capture["ass_builder_called"]
        summary["captions"]["overlay_builder_called"] = capture["overlay_builder_called"]
        checks["captions_playwright_overlay_rendered"] = _check(
            capture["overlay_builder_called"]
            and capture["overlay_concat_existed"]
            and capture["overlay_frames"] > 0,
            f"overlay_called={capture['overlay_builder_called']} "
            f"concat_existed={capture['overlay_concat_existed']} "
            f"frames={capture['overlay_frames']}",
        )
        if ass_exists:
            stages.append("verify.captions_ass")
    else:
        summary["warnings"].append(
            "Captions disabled: ASS subtitle + Playwright overlay stages were not exercised."
        )

    render_row = sqlite_store.query_one(
        "SELECT * FROM renders WHERE id = ?", (int(render_result.get("render_id") or 0),)
    )
    row_duration = _to_float(render_row.get("duration_sec")) if render_row else None
    checks["renders_row_recorded"] = _check(
        bool(render_row)
        and render_row.get("status") == "rendered"
        and render_row.get("resolution") == "1080x1920"
        and str(render_row.get("final_mp4") or "") == str(render_result.get("final_mp4") or "")
        and row_duration is not None
        and abs(row_duration - expected_duration) <= tolerance,
        f"row={dict(render_row) if render_row else None}",
    )
    script_row = sqlite_store.query_one(
        "SELECT status, scene_count FROM scripts WHERE id = ?", (script_id,)
    )
    checks["scripts_row_rendered"] = _check(
        bool(script_row)
        and script_row.get("status") == "rendered"
        and int(script_row.get("scene_count") or 0) == scene_count,
        f"row={dict(script_row) if script_row else None}",
    )

    checks["workspace_isolated"] = _check(
        all(path == str(workspace) or str(workspace) in path for path in isolated_paths.values())
        and str(settings.db_path).startswith(str(workspace)),
        f"db={settings.db_path} out={settings.out_dir} assets={settings.assets_dir}",
    )
    stages.append("verify.sqlite_render_rows")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="smoke_e2e.py",
        description=(
            "Offline real-video E2E smoke test for the Projukti Reels render path "
            "(isolated temp DB/out/assets, PIL visuals, FFmpeg sine audio, real H.264/AAC)."
        ),
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="Keep the isolated workspace (DB, out/, seed media) after the run.",
    )
    parser.add_argument(
        "--work-dir",
        default=None,
        help="Use an explicit empty/absent directory as the workspace instead of a fresh temp dir.",
    )
    parser.add_argument(
        "--captions",
        choices=("auto", "on", "off"),
        default="auto",
        help="Burn captions via Playwright when available (auto), require them (on), or skip (off).",
    )
    parser.add_argument(
        "--scenes",
        type=int,
        default=DEFAULT_SCENE_COUNT,
        help=f"Number of scenes to seed/render (1-{MAX_SCENES}, default {DEFAULT_SCENE_COUNT}).",
    )
    parser.add_argument(
        "--scene-duration",
        type=float,
        default=DEFAULT_SCENE_DURATION_SEC,
        help=f"Seconds per scene (>= {MIN_SCENE_DURATION_SEC}, default {DEFAULT_SCENE_DURATION_SEC}).",
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=DEFAULT_DURATION_TOLERANCE_SEC,
        help=f"Allowed duration drift in seconds (default {DEFAULT_DURATION_TOLERANCE_SEC}).",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.scenes <= MAX_SCENES:
        parser.error(f"--scenes must be between 1 and {MAX_SCENES}")
    if args.scene_duration < MIN_SCENE_DURATION_SEC:
        parser.error(f"--scene-duration must be >= {MIN_SCENE_DURATION_SEC}")
    if args.tolerance <= 0:
        parser.error("--tolerance must be > 0")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    started = time.monotonic()
    summary: dict[str, Any] = {
        "ok": False,
        "status": "failed",
        "command": "scripts/smoke_e2e.py",
        "checks": {},
        "stages_exercised": [],
        "warnings": [],
    }
    workspace: Path | None = None
    exit_code = 1
    try:
        _log("detecting host prerequisites (ffmpeg, VideoToolbox, Pillow, Playwright)")
        prereq = detect_prerequisites()
        summary["prerequisites"] = prereq
        if not prereq["render_ready"]:
            missing = [
                name
                for name, ok in (
                    ("ffmpeg", prereq["ffmpeg"]),
                    ("ffprobe", prereq["ffprobe"]),
                    ("Pillow", prereq["pillow"]),
                    ("h264_videotoolbox", prereq["h264_videotoolbox"]),
                )
                if not ok
            ]
            raise PrerequisiteError(
                "Smoke test requires macOS VideoToolbox + ffmpeg/ffprobe + Pillow; missing: "
                + ", ".join(missing)
            )
        if args.captions == "on" and not prereq["captions_ready"]:
            raise PrerequisiteError(
                "--captions on requires Playwright Chromium; missing: "
                + ", ".join(
                    name
                    for name, ok in (
                        ("playwright", prereq["playwright"]),
                        ("chromium", prereq["chromium"]),
                    )
                    if not ok
                )
            )
        workspace = prepare_workspace(args.work_dir)
        summary["workspace"] = str(workspace)
        _log(f"workspace: {workspace}")
        run_smoke(
            workspace,
            scene_count=args.scenes,
            scene_duration=args.scene_duration,
            captions_mode=args.captions,
            tolerance=args.tolerance,
            prereq=prereq,
            summary=summary,
        )
        checks = summary.get("checks") or {}
        failed = [name for name, item in checks.items() if not item.get("ok")]
        if not checks or failed:
            summary["ok"] = False
            summary["status"] = "failed"
            summary["failed_checks"] = failed
            exit_code = 1
        else:
            summary["ok"] = True
            summary["status"] = "passed"
            exit_code = 0
    except PrerequisiteError as exc:
        summary["ok"] = False
        summary["status"] = "prerequisite_missing"
        summary["error"] = str(exc)
        exit_code = 2
        _log(f"PREREQUISITE MISSING: {exc}")
    except Exception as exc:
        summary["ok"] = False
        summary["status"] = "failed"
        summary["error"] = f"{type(exc).__name__}: {exc}"
        summary["traceback"] = traceback.format_exc()
        exit_code = 1
        _log(f"FAILED: {type(exc).__name__}: {exc}")
        traceback.print_exc(file=sys.stderr)
    finally:
        summary["elapsed_sec"] = round(time.monotonic() - started, 2)
        if workspace is not None:
            if args.keep:
                summary["workspace_kept"] = True
                summary["workspace_removed"] = False
            else:
                shutil.rmtree(workspace, ignore_errors=True)
                summary["workspace_kept"] = False
                summary["workspace_removed"] = not workspace.exists()
        else:
            summary["workspace_kept"] = False
            summary["workspace_removed"] = False
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
