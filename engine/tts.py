"""Human-like TTS audio synthesis: Gemini 3.8 Flash TTS + Bangla-phonetic Edge-TTS + ffprobe."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import re
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Any, Literal

import edge_tts
import httpx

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
    "এআই": "এ আই",
    "এপিআই": "এ পি আই",
    "ইউআই": "ইউ আই",
    "ইউএক্স": "ইউ এক্স",
    "এইচটিএমএল": "এইচ টি এম এল",
    "সিএসএস": "সি এস এস",
    "জিপিইউ": "জি পি ইউ",
    "সিপিইউ": "সি পি ইউ",
    "পেন্টেসার": "সিকিউরিটি টেস্টার",
    "পেনিট্রেশন": "সিকিউরিটি",
    "ভালনারেবিলিটি": "সিকিউরিটি দুর্বলতা",
    "এনালাইজ": "বিশ্লেষণ",
}

BN_LETTER_SOUNDS: dict[str, str] = {
    "A": "এ", "B": "বি", "C": "সি", "D": "ডি", "E": "ই", "F": "এফ", "G": "জি",
    "H": "এইচ", "I": "আই", "J": "জে", "K": "কে", "L": "এল", "M": "এম", "N": "এন",
    "O": "ও", "P": "পি", "Q": "কিউ", "R": "আর", "S": "এস", "T": "টি", "U": "ইউ",
    "V": "ভি", "W": "ডব্লিউ", "X": "এক্স", "Y": "ওয়াই", "Z": "জেড",
}


def transliterate_bn_for_edge_tts(text: str) -> str:
    """Convert English tech terms & joined Bengali acronyms to crisp phonetics."""
    out = re.sub(r"\s+", " ", text).strip()
    out = out.replace("—", ", ").replace(" - ", ", ")

    # Apply longest-first dictionary substitutions (Unicode-safe boundaries so বাংলা ও English both match)
    for eng in sorted(BN_TECH_PHONETICS.keys(), key=len, reverse=True):
        bn = BN_TECH_PHONETICS[eng]
        if eng.isascii():
            pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(eng)}(?![A-Za-z0-9])", re.IGNORECASE)
        else:
            pattern = re.compile(rf"(?<![\u0980-\u09FFA-Za-z0-9]){re.escape(eng)}(?![\u0980-\u09FFA-Za-z0-9])")
        out = pattern.sub(bn, out)

    # Convert any remaining uppercase 2-5 letter acronyms (e.g. "AWS", "RTX") into spelled Bengali letters
    def _spell_acronym(match: re.Match[str]) -> str:
        letters = [BN_LETTER_SOUNDS.get(ch, ch) for ch in match.group(0)]
        return " ".join(letters)

    out = re.sub(r"\b[A-Z]{2,5}\b", _spell_acronym, out)
    return out


_PIPER_LOCK = threading.Lock()
_PIPER_CACHE: dict[str, Any] = {}


def _get_piper_voice(model_path: Path) -> Any:
    key = str(model_path)
    with _PIPER_LOCK:
        if key not in _PIPER_CACHE:
            from piper_tts.voice import PiperVoice

            _PIPER_CACHE[key] = PiperVoice.load(key)
        return _PIPER_CACHE[key]


def _synthesize_piper_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    voice_override: str | None,
    words_json: Path,
) -> Path:
    """Fast local Apple Silicon neural synthesis via Piper VITS (0.2s/scene, 0 rate limits)."""
    if language != "bn":
        raise RuntimeError("Local Piper bn_BD model supports Bengali scripts; falling back for English.")
    model_path = settings.assets_dir / "voices" / "piper" / "bn_BD-google-medium.onnx"
    if not model_path.exists():
        raise FileNotFoundError(f"Piper model missing at {model_path}")

    # Parse optional speaker index like "piper:bn_BD:6" (speaker 6 = warm Bangladeshi narrator)
    speaker_id = 6
    target_voice = voice_override or get_runtime_setting("DEFAULT_PIPER_SPEAKER", "6")
    if target_voice.startswith("piper:") and target_voice.split(":")[-1].isdigit():
        speaker_id = int(target_voice.split(":")[-1])
    elif target_voice.isdigit():
        speaker_id = int(target_voice)

    from piper_tts.voice import SynthesisConfig

    spoken = transliterate_bn_for_edge_tts(narration)
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    tmp_wav = out_wav.with_suffix(".wav.tmp")
    voice = _get_piper_voice(model_path)
    cfg = SynthesisConfig(
        speaker_id=speaker_id,
        length_scale=0.95,
        noise_scale=0.5,
        noise_w_scale=0.333,
        normalize_audio=True,
    )
    try:
        with wave.open(str(tmp_wav), "wb") as wf:
            voice.synthesize_wav(spoken, wf, syn_config=cfg)
        if not tmp_wav.exists() or tmp_wav.stat().st_size < 1000:
            raise RuntimeError("Piper produced empty audio")
        os.replace(tmp_wav, out_wav)
    except BaseException:
        tmp_wav.unlink(missing_ok=True)
        raise

    scene_dir.joinpath(f"scene_{order_no:02d}.mp3").unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    return out_wav


def _synthesize_google_http_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    words_json: Path,
) -> Path:
    """Sub-second backup neural HTTP TTS (chunked safely for long narrations)."""
    spoken = transliterate_bn_for_edge_tts(narration) if language == "bn" else narration
    # Split long sentences <= 180 chars cleanly at punctuation/words
    chunks: list[str] = []
    cur = ""
    for word in spoken.split():
        if len(cur) + len(word) + 1 <= 175:
            cur = f"{cur} {word}".strip()
        else:
            if cur:
                chunks.append(cur)
            cur = word
    if cur:
        chunks.append(cur)

    out_mp3 = scene_dir / f"scene_{order_no:02d}.mp3"
    tmp_mp3 = out_mp3.with_suffix(".mp3.tmp")
    try:
        with tmp_mp3.open("wb") as f:
            for chunk in chunks:
                resp = httpx.get(
                    "https://translate.google.com/translate_tts",
                    params={"ie": "UTF-8", "client": "tw-ob", "tl": language, "q": chunk},
                    timeout=8.0,
                )
                resp.raise_for_status()
                f.write(resp.content)
        if tmp_mp3.stat().st_size < 1000:
            raise RuntimeError("Google HTTP TTS produced empty audio")
        os.replace(tmp_mp3, out_mp3)
    except BaseException:
        tmp_mp3.unlink(missing_ok=True)
        raise

    scene_dir.joinpath(f"scene_{order_no:02d}.wav").unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    return out_mp3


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
        connect_timeout=5,
        receive_timeout=7,
        max_retries=0,
    )
    words: list[dict[str, Any]] = []

    tmp_audio = out_audio.with_suffix(f"{out_audio.suffix}.tmp")
    try:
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
            raise RuntimeError(f"Edge-TTS produced empty audio for voice={voice}")
        os.replace(tmp_audio, out_audio)
    except BaseException:
        tmp_audio.unlink(missing_ok=True)
        raise
    out_words_json.write_text(json.dumps(words, ensure_ascii=False, indent=2), encoding="utf-8")
    return words


def _run_async(coro_fn) -> Any:
    try:
        asyncio.get_running_loop()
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
        (voice, "+2%", "+0Hz"),
        (alt_voice, "+2%", "+0Hz"),
    ]
    last_exc: Exception | None = None
    for v, r, p in attempts:
        try:
            return _run_async(
                lambda v=v, r=r, p=p: asyncio.wait_for(
                    _synthesize_edge_once(spoken_text, v, r, p, out_audio, out_words_json),
                    timeout=9.0,
                )
            )
        except Exception as exc:
            last_exc = exc
            if "1006" in str(exc) or "rate limit" in str(exc).lower():
                break
            time.sleep(0.2)
    raise RuntimeError(f"Edge-TTS failed: {last_exc}")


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
        if ai_router.is_tts_rate_limited():
            raise RuntimeError("Gemini TTS quota cooldown active")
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
            if "429" in str(exc) or "rate" in str(exc).lower() or "quota" in str(exc).lower():
                break
            time.sleep(0.4 * (idx + 1))
    raise RuntimeError(f"Gemini TTS failed after retries: {last_exc}")


def _synthesize_fast_fallback(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    voice_override: str | None,
    words_json: Path,
) -> tuple[Path, str]:
    """Sub-second cascade: Local M1 Piper (bn) -> Google HTTP TTS -> Edge-TTS."""
    try:
        return (
            _synthesize_piper_scene(
                scene_dir, order_no, narration, language, voice_override, words_json
            ),
            "piper_local",
        )
    except Exception:
        pass
    try:
        return (
            _synthesize_google_http_scene(scene_dir, order_no, narration, language, words_json),
            "google_tts",
        )
    except Exception:
        edge_voice = voice_override if (voice_override and voice_override.endswith("Neural")) else None
        return (
            _synthesize_edge_scene(scene_dir, order_no, narration, language, edge_voice, words_json),
            "edge_fallback",
        )


def synthesize_scene_audio(
    script_id: int,
    scene: dict[str, Any],
    language: Literal["bn", "en"],
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None,
    voice_override: str | None = None,
) -> dict[str, Any]:
    """Generate natural human-like audio fast for one scene, measure duration, and update SQLite."""
    provider = tts_provider or get_runtime_setting(
        "DEFAULT_TTS_PROVIDER", settings.default_tts_provider
    )
    order_no = int(scene["order_no"])
    scene_dir = settings.out_dir / "audio" / f"script_{script_id}"
    scene_dir.mkdir(parents=True, exist_ok=True)

    words_json = scene_dir / f"scene_{order_no:02d}_words.json"
    narration = str(scene["narration_text"]).strip()

    if provider == "piper" or (voice_override and voice_override.startswith("piper:")):
        audio_path, provider_used = _synthesize_fast_fallback(
            scene_dir, order_no, narration, language, voice_override, words_json
        )
    elif provider == "edge":
        try:
            edge_voice = voice_override if (voice_override and voice_override.endswith("Neural")) else None
            audio_path = _synthesize_edge_scene(
                scene_dir, order_no, narration, language, edge_voice, words_json
            )
            provider_used = "edge"
        except Exception:
            audio_path, provider_used = _synthesize_fast_fallback(
                scene_dir, order_no, narration, language, None, words_json
            )
    else:
        use_gemini = ai_router.has_gemini() and not ai_router.is_tts_rate_limited()
        if use_gemini:
            try:
                audio_path = _synthesize_gemini_scene(
                    scene_dir, order_no, narration, language, voice_override, words_json
                )
                provider_used = "gemini"
            except Exception:
                audio_path, provider_used = _synthesize_fast_fallback(
                    scene_dir, order_no, narration, language, voice_override, words_json
                )
        else:
            audio_path, provider_used = _synthesize_fast_fallback(
                scene_dir, order_no, narration, language, voice_override, words_json
            )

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
        "provider_used": provider_used,
        "words_json": str(words_json) if words_json.exists() else "",
    }


def synthesize_script_audio(
    script_id: int,
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None,
    voice_override: str | None = None,
    only_missing: bool = False,
) -> list[dict[str, Any]]:
    """Synthesize TTS for all (or only missing) scenes fast via 2-way parallel workers."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    language: Literal["bn", "en"] = "en" if script["language"] == "en" else "bn"

    results_by_order: dict[int, dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    for s in scenes:
        order_no = int(s["order_no"])
        existing = Path(s["audio_path"]) if s.get("audio_path") else None
        if only_missing and existing and existing.exists() and existing.stat().st_size >= 1000:
            results_by_order[order_no] = {
                "scene_id": int(s["id"]),
                "order_no": order_no,
                "audio_path": str(existing),
                "skipped": True,
            }
        else:
            pending.append(s)

    if pending:
        # Run first scene as quota probe so if Gemini hits 429, remaining scenes skip straight to parallel Edge-TTS
        first = pending[0]
        results_by_order[int(first["order_no"])] = synthesize_scene_audio(
            script_id, first, language, tts_provider, voice_override
        )
        rest = pending[1:]
        if rest:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futs = {
                    pool.submit(
                        synthesize_scene_audio, script_id, s, language, tts_provider, voice_override
                    ): int(s["order_no"])
                    for s in rest
                }
                for fut in concurrent.futures.as_completed(futs):
                    results_by_order[futs[fut]] = fut.result()

    return [results_by_order[int(s["order_no"])] for s in scenes]
