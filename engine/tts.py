"""Human-like TTS audio synthesis: Gemini 3.8 Flash TTS + Bangla-phonetic Edge-TTS + ffprobe."""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Literal

import edge_tts

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import sqlite_store

# Exact Bangla phonetic mapping for English tech acronyms/terms so Edge-TTS bn-BD never reads "AI" as "aee".
BN_TECH_PHONETICS: dict[str, str] = {
    "AI": "এ আই",
    "API": "এ পি আই",
    "UI": "ইউ আই",
    "UX": "ইউ এক্স",
    "HTML": "এইচ টি এম এল",
    "CSS": "সি এস এস",
    "JS": "জে এস",
    "TS": "টি এস",
    "MP4": "এম পি ফোর",
    "MP3": "এম পি থ্রি",
    "GPU": "জি পি ইউ",
    "CPU": "সি পি ইউ",
    "RAM": "র‍্যাম",
    "SSD": "এস এস ডি",
    "LLM": "এল এল এম",
    "TTS": "টি টি এস",
    "STT": "এস টি টি",
    "CLI": "সি এল আই",
    "SDK": "এস ডি কে",
    "SQL": "এস কিউ এল",
    "URL": "ইউ আর এল",
    "PDF": "পি ডি এফ",
    "QC": "কিউ সি",
    "RGB": "আর জি বি",
    "FPS": "এফ পি এস",
    "M1": "এম ওয়ান",
    "M2": "এম টু",
    "M3": "এম থ্রি",
    "M4": "এম ফোর",
    "Open-Source": "ওপেন সোর্স",
    "Open Source": "ওপেন সোর্স",
    "TypeScript": "টাইপস্ক্রিপ্ট",
    "JavaScript": "জাভাস্ক্রিপ্ট",
    "Python": "পাইথন",
    "React": "রিঅ্যাক্ট",
    "Next.js": "নেক্সট জে এস",
    "Node.js": "নোড জে এস",
    "GitHub": "গিটহাব",
    "Claude Code": "ক্লড কোড",
    "Claude": "ক্লড",
    "Gemini": "জেমিনি",
    "FFmpeg": "এফ এফ এম পেগ",
    "VideoToolbox": "ভিডিও টুলবক্স",
    "Mac Mini": "ম্যাক মিনি",
    "Apple Silicon": "অ্যাপল সিলিকন",
    "DuckDB": "ডাক ডি বি",
    "FastAPI": "ফাস্ট এ পি আই",
    "HeyGen": "হেইজেন",
    "Projukti Reels": "প্রযুক্তি রিলস",
    "YouTube": "ইউটিউব",
    "Shorts": "শর্টস",
    "Reels": "রিলস",
    "Video": "ভিডিও",
    "Code": "কোড",
    "Coding": "কোডিং",
    "Developer": "ডেভেলপার",
    "Server": "সার্ভার",
    "Local": "লোকাল",
    "Cloud": "ক্লাউড",
    "Render": "রেন্ডার",
    "Mac": "ম্যাক",
}

BN_LETTER_SOUNDS: dict[str, str] = {
    "A": "এ", "B": "বি", "C": "সি", "D": "ডি", "E": "ই", "F": "এফ", "G": "জি",
    "H": "এইচ", "I": "আই", "J": "জে", "K": "কে", "L": "এল", "M": "এম", "N": "এন",
    "O": "ও", "P": "পি", "Q": "কিউ", "R": "আর", "S": "এস", "T": "টি", "U": "ইউ",
    "V": "ভি", "W": "ডব্লিউ", "X": "এক্স", "Y": "ওয়াই", "Z": "জেড",
}


def transliterate_bn_for_edge_tts(text: str) -> str:
    """Convert English tech terms & acronyms to crisp Bengali phonetics for Edge-TTS bn-BD."""
    out = re.sub(r"\s+", " ", text).strip()
    out = out.replace("—", ", ").replace(" - ", ", ")

    # Apply longest-first dictionary substitutions (case-insensitive for multi-char words)
    for eng in sorted(BN_TECH_PHONETICS.keys(), key=len, reverse=True):
        bn = BN_TECH_PHONETICS[eng]
        pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(eng)}(?![A-Za-z0-9])", re.IGNORECASE)
        out = pattern.sub(bn, out)

    # Convert any remaining uppercase 2-5 letter acronyms (e.g. "AWS", "RTX") into spelled Bengali letters
    def _spell_acronym(match: re.Match[str]) -> str:
        letters = [BN_LETTER_SOUNDS.get(ch, ch) for ch in match.group(0)]
        return " ".join(letters)

    out = re.sub(r"\b[A-Z]{2,5}\b", _spell_acronym, out)
    return out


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


def _humanize_gemini_text(text: str, language: Literal["bn", "en"] = "bn") -> str:
    """Normalize punctuation and acronyms + insert subtle Gemini 3.8 TTS <short pause> cues."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if language == "bn":
        # Expand purely uppercase acronyms (AI, UI, API, GPU, URL, MP4) cleanly while leaving natural Bangla/Banglish fluent
        for acr in ("AI", "API", "UI", "UX", "HTML", "CSS", "MP4", "MP3", "GPU", "CPU", "LLM", "TTS", "URL", "CLI", "SDK", "QC", "M1", "M2", "M3", "M4"):
            bn = BN_TECH_PHONETICS[acr]
            cleaned = re.sub(rf"(?<![A-Za-z0-9]){re.escape(acr)}(?![A-Za-z0-9])", bn, cleaned)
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
        text=text,
        voice=voice,
        rate=rate,
        pitch=pitch,
        boundary="WordBoundary",
    )
    words: list[dict[str, Any]] = []

    tmp_audio = out_audio.with_suffix(f"{out_audio.suffix}.tmp")
    with tmp_audio.open("wb") as audio_file:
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

    if not tmp_audio.exists() or tmp_audio.stat().st_size < 1000:
        tmp_audio.unlink(missing_ok=True)
        raise RuntimeError(f"Edge-TTS produced empty audio for voice={voice}")
    os.replace(tmp_audio, out_audio)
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
    spoken_text: str,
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
        (voice, "+4%", "+0Hz"),
        (voice, "+0%", "+0Hz"),
        (alt_voice, "+2%", "+0Hz"),
    ]
    last_exc: Exception | None = None
    for idx, (v, r, p) in enumerate(attempts):
        try:
            return _run_async(
                lambda v=v, r=r, p=p: _synthesize_edge_once(
                    spoken_text, v, r, p, out_audio, out_words_json
                )
            )
        except Exception as exc:
            last_exc = exc
            time.sleep(0.8 * (idx + 1))
    raise RuntimeError(f"Edge-TTS failed after {len(attempts)} attempts: {last_exc}")


def _synthesize_edge_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    voice_override: str | None,
    words_json: Path,
) -> Path:
    """Synthesize a single scene using Bangla-phonetic Edge-TTS with retries."""
    out_mp3 = scene_dir / f"scene_{order_no:02d}.mp3"
    default_voice = (
        get_runtime_setting("DEFAULT_VOICE_BN", settings.default_voice_bn)
        if language == "bn"
        else get_runtime_setting("DEFAULT_VOICE_EN", settings.default_voice_en)
    )
    voice = voice_override or default_voice
    spoken = transliterate_bn_for_edge_tts(narration) if language == "bn" else narration
    _synthesize_edge_with_retries(spoken, voice, language, out_mp3, words_json)
    stale_wav = scene_dir / f"scene_{order_no:02d}.wav"
    stale_wav.unlink(missing_ok=True)
    return out_mp3


def _synthesize_gemini_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    voice_override: str | None,
    words_json: Path,
) -> Path:
    """Synthesize expressive Gemini 3.8 TTS audio with retries + consistent voice anchoring."""
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    runtime_voice = get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
    primary_voice = (voice_override or runtime_voice or "bn-in-podcaster-1").strip()
    safe_default = "bn-in-podcaster-1" if language == "bn" else "Kore"
    candidates = [primary_voice] + ([safe_default] if primary_voice != safe_default else [])

    spoken = _humanize_gemini_text(narration, language=language)
    last_exc: Exception | None = None
    for idx, voice in enumerate(candidates):
        # Official Gemini guide: omit style meta-instructions for designed/replicated voice_ IDs to lock vocal timbre
        is_custom_voice = voice.startswith("voice_") or voice.startswith("voicekey_")
        style = "" if is_custom_voice else (
            "lively, warm, conversational" if language == "bn" else "warm, clear, engaging"
        )
        try:
            ai_router.gemini_tts(text=spoken, out_wav=out_wav, voice=voice, style=style)
            stale_mp3 = scene_dir / f"scene_{order_no:02d}.mp3"
            stale_mp3.unlink(missing_ok=True)
            if words_json.exists():
                words_json.unlink()
            return out_wav
        except Exception as exc:
            last_exc = exc
            time.sleep(0.8 * (idx + 1))
    raise RuntimeError(f"Gemini TTS failed after retries: {last_exc}")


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
        try:
            audio_path = _synthesize_gemini_scene(
                scene_dir, order_no, narration, language, voice_override, words_json
            )
        except Exception:
            # Never leave trailing scenes silent when Gemini hits RPM rate limits
            audio_path = _synthesize_edge_scene(
                scene_dir, order_no, narration, language, None, words_json
            )
    else:
        try:
            audio_path = _synthesize_edge_scene(
                scene_dir, order_no, narration, language, voice_override, words_json
            )
        except Exception:
            if ai_router.has_gemini():
                audio_path = _synthesize_gemini_scene(
                    scene_dir, order_no, narration, language, None, words_json
                )
            else:
                raise

    raw_duration = probe_duration_sec(audio_path)
    scene_duration = round(max(2.2, raw_duration + 0.25), 2)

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
    only_missing: bool = False,
) -> list[dict[str, Any]]:
    """Synthesize TTS for all (or only missing) scenes of a script."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    language: Literal["bn", "en"] = "en" if script["language"] == "en" else "bn"
    results: list[dict[str, Any]] = []
    for idx, s in enumerate(scenes):
        existing = Path(s["audio_path"]) if s.get("audio_path") else None
        if only_missing and existing and existing.exists() and existing.stat().st_size >= 1000:
            results.append(
                {
                    "scene_id": int(s["id"]),
                    "order_no": int(s["order_no"]),
                    "audio_path": str(existing),
                    "skipped": True,
                }
            )
            continue
        if idx > 0:
            time.sleep(0.35)
        results.append(
            synthesize_scene_audio(script_id, s, language, tts_provider, voice_override)
        )
    return results
