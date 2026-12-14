"""Human-like TTS audio synthesis (Edge-TTS + retries + Gemini 3.8 Flash TTS) & ffprobe."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Literal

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


def _humanize_edge_text(text: str) -> str:
    """Ensure natural breathing pauses around clauses for conversational Edge-TTS delivery."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    cleaned = cleaned.replace("—", ", ").replace(" - ", ", ")
    return cleaned


def _humanize_gemini_text(text: str) -> str:
    """Insert subtle Gemini 3.8 TTS <short pause> cues after strong lead-ins."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if "!" in cleaned and "<short pause>" not in cleaned:
        cleaned = cleaned.replace("!", "! <short pause>", 1)
    elif "?" in cleaned and "<short pause>" not in cleaned:
        cleaned = cleaned.replace("?", "? <short pause>", 1)
    return cleaned


async def _synthesize_edge_once(
    text: str, voice: str, rate: str, pitch: str, out_audio: Path, out_words_json: Path
) -> list[dict[str, Any]]:
    out_audio.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(
        text=_humanize_edge_text(text),
        voice=voice,
        rate=rate,
        pitch=pitch,
        boundary="WordBoundary",
    )
    words: list[dict[str, Any]] = []

    with out_audio.open("wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                offset_sec = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_sec = float(chunk.get("duration", 0)) / 10_000_000.0
                words.append(
                    {
                        "word": str(chunk.get("text", "")),
                        "start": round(offset_sec, 3),
                        "end": round(offset_sec + max(0.08, dur_sec), 3),
                    }
                )

    if not out_audio.exists() or out_audio.stat().st_size < 1000:
        raise RuntimeError(f"Edge-TTS produced empty audio for voice={voice}")
    out_words_json.write_text(json.dumps(words, ensure_ascii=False, indent=2), encoding="utf-8")
    return words


def _run_async(coro_fn) -> Any:
    try:
        asyncio.get_running_loop()
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(coro_fn())).result()
    except RuntimeError:
        return asyncio.run(coro_fn())


def _synthesize_edge_with_retries(
    text: str,
    voice: str,
    language: Literal["bn", "en"],
    out_audio: Path,
    out_words_json: Path,
) -> list[dict[str, Any]]:
    alt_voice = (
        "bn-BD-PradeepNeural"
        if language == "bn" and voice != "bn-BD-PradeepNeural"
        else ("bn-BD-NabanitaNeural" if language == "bn" else "en-US-AriaNeural")
    )
    attempts = [
        (voice, "+2%", "-1Hz"),
        (voice, "+0%", "+0Hz"),
        (alt_voice, "+0%", "+0Hz"),
    ]
    last_exc: Exception | None = None
    for idx, (v, r, p) in enumerate(attempts):
        try:
            return _run_async(
                lambda v=v, r=r, p=p: _synthesize_edge_once(text, v, r, p, out_audio, out_words_json)
            )
        except Exception as exc:
            last_exc = exc
            time.sleep(0.8 * (idx + 1))
    raise RuntimeError(f"Edge-TTS failed after {len(attempts)} attempts: {last_exc}")


def synthesize_scene_audio(
    script_id: int,
    scene: dict[str, Any],
    language: Literal["bn", "en"],
    tts_provider: Literal["auto", "edge", "gemini"] | None = None,
    voice_override: str | None = None,
) -> dict[str, Any]:
    """Generate natural human-like audio for one scene, measure duration, and update SQLite."""
    provider = tts_provider or get_runtime_setting(
        "DEFAULT_TTS_PROVIDER", settings.default_tts_provider
    )
    order_no = int(scene["order_no"])
    scene_dir = settings.out_dir / "audio" / f"script_{script_id}"
    scene_dir.mkdir(parents=True, exist_ok=True)

    words_json = scene_dir / f"scene_{order_no:02d}_words.json"
    narration = str(scene["narration_text"]).strip()

    use_gemini = (provider in {"gemini", "auto"}) and ai_router.has_gemini()
    if provider == "edge":
        use_gemini = False

    if use_gemini:
        out_wav = scene_dir / f"scene_{order_no:02d}.wav"
        voice = voice_override or settings.default_gemini_voice
        style = (
            "Warm, confident Bangladeshi tech creator speaking naturally to a friend, "
            "conversational rhythm, expressive emphasis, natural pauses"
            if language == "bn"
            else "Warm, engaging tech creator speaking naturally, conversational rhythm, clear articulation"
        )
        ai_router.gemini_tts(
            text=_humanize_gemini_text(narration),
            out_wav=out_wav,
            voice=voice,
            style=style,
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
            _synthesize_edge_with_retries(narration, voice, language, out_mp3, words_json)
            audio_path = out_mp3
        except Exception:
            if ai_router.has_gemini():
                out_wav = scene_dir / f"scene_{order_no:02d}.wav"
                ai_router.gemini_tts(
                    text=_humanize_gemini_text(narration),
                    out_wav=out_wav,
                    voice=settings.default_gemini_voice,
                    style="Warm, conversational tech creator narration",
                )
                audio_path = out_wav
                if words_json.exists():
                    words_json.unlink()
            else:
                raise

    raw_duration = probe_duration_sec(audio_path)
    scene_duration = round(max(2.2, raw_duration + 0.30), 2)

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
    tts_provider: Literal["auto", "edge", "gemini"] | None = None,
    voice_override: str | None = None,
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
