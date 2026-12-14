"""TTS Audio synthesis (Edge-TTS with WordBoundary + optional Gemini 3.8 Flash TTS) & ffprobe."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any, Literal, Optional

import edge_tts

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import sqlite_store


def probe_duration_sec(media_path: Path) -> float:
    """Measure exact media duration in seconds using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return round(float(res.stdout.strip()), 3)


async def _synthesize_edge_async(
    text: str, voice: str, out_audio: Path, out_words_json: Path
) -> list[dict[str, Any]]:
    out_audio.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+6%", boundary="WordBoundary")
    words: list[dict[str, Any]] = []

    with out_audio.open("wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                # edge-tts offsets/durations are in 100-nanosecond ticks (1e7 ticks = 1 sec)
                offset_sec = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_sec = float(chunk.get("duration", 0)) / 10_000_000.0
                words.append(
                    {
                        "word": str(chunk.get("text", "")),
                        "start": round(offset_sec, 3),
                        "end": round(offset_sec + max(0.08, dur_sec), 3),
                    }
                )

    out_words_json.write_text(json.dumps(words, ensure_ascii=False, indent=2), encoding="utf-8")
    return words


def synthesize_scene_audio(
    script_id: int,
    scene: dict[str, Any],
    language: Literal["bn", "en"],
    tts_provider: Optional[Literal["edge", "gemini"]] = None,
    voice_override: Optional[str] = None,
) -> dict[str, Any]:
    """Generate audio for one scene, measure exact duration with ffprobe, and update SQLite."""
    provider = tts_provider or get_runtime_setting(
        "DEFAULT_TTS_PROVIDER", settings.default_tts_provider
    )
    order_no = int(scene["order_no"])
    scene_dir = settings.out_dir / "audio" / f"script_{script_id}"
    scene_dir.mkdir(parents=True, exist_ok=True)

    words_json = scene_dir / f"scene_{order_no:02d}_words.json"
    narration = str(scene["narration_text"]).strip()

    if provider == "gemini" and ai_router.has_gemini():
        out_wav = scene_dir / f"scene_{order_no:02d}.wav"
        voice = voice_override or settings.default_gemini_voice
        ai_router.gemini_tts(
            text=narration,
            out_wav=out_wav,
            voice=voice,
            style="energetic, crisp tech creator narration",
        )
        audio_path = out_wav
        if words_json.exists():
            words_json.unlink()
    else:
        out_mp3 = scene_dir / f"scene_{order_no:02d}.mp3"
        default_voice = (
            get_runtime_setting("DEFAULT_VOICE_BN", settings.default_voice_bn)
            if language == "bn"
            else get_runtime_setting("DEFAULT_VOICE_EN", settings.default_voice_en)
        )
        voice = voice_override or default_voice
        try:
            asyncio.get_running_loop()
            # Run in dedicated thread if already inside an event loop
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(
                    lambda: asyncio.run(
                        _synthesize_edge_async(narration, voice, out_mp3, words_json)
                    )
                ).result()
        except RuntimeError:
            asyncio.run(_synthesize_edge_async(narration, voice, out_mp3, words_json))
        audio_path = out_mp3

    raw_duration = probe_duration_sec(audio_path)
    scene_duration = round(max(2.0, raw_duration + 0.28), 2)

    sqlite_store.execute(
        "UPDATE scenes SET duration_sec = ?, audio_path = ? WHERE id = ?",
        (scene_duration, str(audio_path), int(scene["id"])),
    )
    return {
        "scene_id": int(scene["id"]),
        "order_no": order_no,
        "audio_path": str(audio_path),
        "audio_duration": raw_duration,
        "scene_duration": scene_duration,
        "words_json": str(words_json) if words_json.exists() else "",
    }


def synthesize_script_audio(
    script_id: int,
    tts_provider: Optional[Literal["edge", "gemini"]] = None,
    voice_override: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Synthesize TTS for all scenes of a script."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    language: Literal["bn", "en"] = "en" if script["language"] == "en" else "bn"
    return [
        synthesize_scene_audio(script_id, s, language, tts_provider, voice_override)
        for s in scenes
    ]
