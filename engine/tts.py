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
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import edge_tts
import httpx

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import sqlite_store
from engine.voice_clone import clone_scenes_with_seed_vc, is_seed_vc_ready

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
    out = re.sub(r"<[^>]{1,24}>", " ", text)
    out = re.sub(r"\s+", " ", out).strip()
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
    emotion: str = "neutral",
) -> Path:
    """Fast local Apple Silicon neural synthesis via Piper VITS (0.2s/scene, 0 rate limits)."""
    if language != "bn":
        raise RuntimeError("Local Piper bn_BD model supports Bengali scripts; falling back for English.")
    model_path = settings.assets_dir / "voices" / "piper" / "bn_BD-google-medium.onnx"
    if not model_path.exists():
        raise FileNotFoundError(f"Piper model missing at {model_path}")

    # Parse optional speaker index like "piper:bn_BD:9" (9=140Hz Male, 12=275Hz Female)
    speaker_id = 9
    target_voice = voice_override or get_runtime_setting("DEFAULT_PIPER_SPEAKER", "9")
    if target_voice.startswith("piper:") and target_voice.split(":")[-1].isdigit():
        speaker_id = int(target_voice.split(":")[-1])
    elif target_voice.isdigit():
        speaker_id = int(target_voice)
    elif target_voice in {"Kore", "bn-in-assistant-1"}:
        speaker_id = 12

    from piper_tts.voice import SynthesisConfig

    spoken = transliterate_bn_for_edge_tts(narration)
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    tmp_wav = out_wav.with_suffix(".wav.tmp")
    voice = _get_piper_voice(model_path)
    profile = EMOTION_PROFILES.get(emotion, EMOTION_PROFILES["neutral"])
    cfg = SynthesisConfig(
        speaker_id=speaker_id,
        length_scale=float(profile["piper_len"]),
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


EMOTION_PROFILES: dict[str, dict[str, Any]] = {
    "neutral": {
        "gemini_style": "calm, warm, steady and authoritative explainer",
        "edge_rate": "-4%",
        "edge_pitch": "-2Hz",
        "piper_len": 1.04,
        "ff_af": "highpass=f=70,equalizer=f=185:t=q:w=1.2:g=2.4,equalizer=f=3000:t=q:w=1.4:g=1.2,volume=1.04",
    },
    "excited": {
        "gemini_style": "very excited, high energy and enthusiastic",
        "edge_rate": "+9%",
        "edge_pitch": "+3Hz",
        "piper_len": 0.88,
        "ff_af": "atempo=1.06,highpass=f=80,equalizer=f=3200:t=q:w=1.4:g=2.8,acompressor=threshold=-18dB:ratio=3:attack=10:release=120,volume=1.18",
    },
    "warm": {
        "gemini_style": "deeply warm, calm, wise and reassuring storytelling",
        "edge_rate": "-5%",
        "edge_pitch": "-2Hz",
        "piper_len": 1.06,
        "ff_af": "highpass=f=70,equalizer=f=185:t=q:w=1.2:g=2.8,equalizer=f=2800:t=q:w=1.4:g=1.4,volume=1.05",
    },
    "sad": {
        "gemini_style": "deeply sad, gentle and melancholic",
        "edge_rate": "-10%",
        "edge_pitch": "-4Hz",
        "piper_len": 1.10,
        "ff_af": "atempo=0.92,lowpass=f=6800,equalizer=f=180:t=q:w=1.2:g=2.6,volume=0.92",
    },
    "angry": {
        "gemini_style": "angry, intense and sharp tone",
        "edge_rate": "+8%",
        "edge_pitch": "+4Hz",
        "piper_len": 0.89,
        "ff_af": "atempo=1.06,highpass=f=90,equalizer=f=2600:t=q:w=1.2:g=3.6,acompressor=threshold=-20dB:ratio=4:attack=7:release=90,volume=1.28",
    },
    "loud": {
        "gemini_style": "shouting loudly with urgent impact",
        "edge_rate": "+6%",
        "edge_pitch": "+5Hz",
        "piper_len": 0.90,
        "ff_af": "atempo=1.04,highpass=f=95,equalizer=f=2900:t=q:w=1.3:g=4.2,acompressor=threshold=-22dB:ratio=4.5:attack=6:release=85,volume=1.38",
    },
    "suspense": {
        "gemini_style": "dramatic, slow and suspenseful tension",
        "edge_rate": "-7%",
        "edge_pitch": "-2Hz",
        "piper_len": 1.06,
        "ff_af": "atempo=0.94,equalizer=f=160:t=q:w=1.2:g=2.8,equalizer=f=3000:t=q:w=1.5:g=1.5,volume=1.02",
    },
}


def _apply_emotion_dsp(audio_path: Path, emotion: str) -> None:
    """Apply subtle FFmpeg tempo/EQ vocal dynamics matching scene emotion."""
    profile = EMOTION_PROFILES.get(emotion, EMOTION_PROFILES["neutral"])
    af = str(profile.get("ff_af") or "")
    if not af or not audio_path.exists():
        return
    tmp_out = audio_path.with_suffix(f".emo{audio_path.suffix}")
    codec_args = ["-c:a", "pcm_s16le"] if audio_path.suffix.lower() == ".wav" else ["-c:a", "libmp3lame", "-q:a", "3"]
    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(audio_path), "-af", af, *codec_args, str(tmp_out)],
        capture_output=True,
        text=True,
    )
    if res.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 1000:
        os.replace(tmp_out, audio_path)
    else:
        tmp_out.unlink(missing_ok=True)


def _humanize_gemini_text(
    text: str, language: Literal["bn", "en"] = "bn", emotion: str = "neutral"
) -> str:
    """Normalize punctuation/acronyms and inject human breath/pause/vocal tags for Gemini 3.8 TTS."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if language == "bn":
        for acr in ("AI", "API", "UI", "UX", "HTML", "CSS", "MP4", "MP3", "GPU", "CPU", "LLM", "TTS", "URL", "CLI", "SDK", "QC", "M1", "M2", "M3", "M4"):
            bn = BN_TECH_PHONETICS[acr]
            cleaned = re.sub(rf"(?<![A-Za-z0-9]){re.escape(acr)}(?![A-Za-z0-9])", bn, cleaned)
        cleaned = cleaned.replace("—", "... <short pause> ")

    # Conversational micro-breaths and realistic human cadence breaks
    if emotion == "sad":
        if "<sigh>" not in cleaned:
            cleaned = f"<sigh> {cleaned}"
        cleaned = cleaned.replace("। ", "... <short pause> ", 1)
    elif emotion == "suspense":
        if "<breath>" not in cleaned:
            cleaned = f"<breath> {cleaned}"
        cleaned = cleaned.replace("—", "... <short pause> ")
        if "!" in cleaned:
            cleaned = cleaned.replace("!", "! <short pause>", 1)
        elif "," in cleaned:
            cleaned = cleaned.replace(",", "... <short pause>", 1)
    elif emotion in {"angry", "loud"}:
        if "<breath>" not in cleaned:
            cleaned = f"<breath> {cleaned}"
        if "!" in cleaned:
            cleaned = cleaned.replace("!", "! <short pause>", 1)
    elif emotion in {"warm", "excited"}:
        if "<breath>" not in cleaned and len(cleaned) > 65:
            cleaned = f"<breath> {cleaned}"
        if "!" in cleaned:
            cleaned = cleaned.replace("!", "! <short pause>", 1)
        elif "?" in cleaned:
            cleaned = cleaned.replace("?", "? <short pause>", 1)
        elif ", " in cleaned and len(cleaned) > 70:
            cleaned = cleaned.replace(", ", ", <short pause> ", 1)
    else:
        if "!" in cleaned:
            cleaned = cleaned.replace("!", "! <short pause>", 1)
        elif "?" in cleaned:
            cleaned = cleaned.replace("?", "? <short pause>", 1)
        elif ", " in cleaned and len(cleaned) > 70:
            cleaned = cleaned.replace(", ", ", <short pause> ", 1)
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
    emotion: str = "neutral",
    rate_override: str | None = None,
    pitch_override: str | None = None,
) -> list[dict[str, Any]]:
    alt_voice = (
        "bn-BD-PradeepNeural"
        if language == "bn" and voice != "bn-BD-PradeepNeural"
        else ("bn-BD-NabanitaNeural" if language == "bn" else "en-US-AriaNeural")
    )
    prof = EMOTION_PROFILES.get(emotion, EMOTION_PROFILES["neutral"])
    er = rate_override or str(prof["edge_rate"])
    ep = pitch_override or str(prof["edge_pitch"])
    attempts = [
        (voice, er, ep),
        (alt_voice, er, ep),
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
    emotion: str = "neutral",
    rate_override: str | None = None,
    pitch_override: str | None = None,
) -> Path:
    """Synthesize a single scene using Bangla-phonetic Edge-TTS with emotion rate/pitch."""
    out_mp3 = scene_dir / f"scene_{order_no:02d}.mp3"
    default_voice = (
        get_runtime_setting("DEFAULT_VOICE_BN", settings.default_voice_bn)
        if language == "bn"
        else get_runtime_setting("DEFAULT_VOICE_EN", settings.default_voice_en)
    )
    voice = voice_override or default_voice
    spoken = transliterate_bn_for_edge_tts(narration) if language == "bn" else narration
    _synthesize_edge_with_retries(
        spoken,
        voice,
        language,
        out_mp3,
        words_json,
        emotion=emotion,
        rate_override=rate_override,
        pitch_override=pitch_override,
    )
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
    emotion: str = "neutral",
) -> Path:
    """Synthesize expressive Gemini 3.8 TTS audio with emotion + consistent voice anchoring."""
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    runtime_voice = get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
    primary_voice = (voice_override or runtime_voice or "bn-in-podcaster-1").strip()
    safe_default = "bn-in-podcaster-1" if language == "bn" else "Kore"
    candidates = [primary_voice] + ([safe_default] if primary_voice != safe_default else [])

    spoken = _humanize_gemini_text(narration, language=language, emotion=emotion)
    prof = EMOTION_PROFILES.get(emotion, EMOTION_PROFILES["neutral"])
    last_exc: Exception | None = None
    for idx, voice in enumerate(candidates):
        if ai_router.is_tts_rate_limited():
            raise RuntimeError("Gemini TTS quota cooldown active")
        style = str(prof["gemini_style"])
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


_LIVE_EMOTION_BN: dict[str, str] = {
    "neutral": "স্বাভাবিক ও প্রাণবন্ত বাংলাদেশি ক্রিয়েটর",
    "excited": "অত্যন্ত উত্তেজিত, এনার্জেটিক ও উৎসাহী",
    "warm": "আন্তরিক, উষ্ণ ও বন্ধুত্বপূর্ণ গল্পবলার",
    "sad": "গভীর দুঃখিত, নরম ও আবেগঘন",
    "angry": "রাগান্বিত, তীব্র ও দৃঢ় প্রতিবাদী",
    "loud": "উচ্চস্বরে, জোরালো ও নাটকীয়",
    "suspense": "রহস্যময়, ধীর ও টানটান উত্তেজনাময়",
}

_LIVE_EMOTION_EN: dict[str, str] = {
    "neutral": "lively conversational creator",
    "excited": "highly excited and energetic creator",
    "warm": "warm empathetic storyteller",
    "sad": "deeply sad and gentle",
    "angry": "intense angry and sharp",
    "loud": "loud shouting with high urgency",
    "suspense": "dramatic slow suspenseful",
}


_FEMALE_LIVE_VOICES = {"Kore", "Zephyr", "Aoede", "Leda", "bn-in-assistant-1", "bn-BD-NabanitaNeural"}


def _infer_voice_gender(voice_override: str | None, live_voice: str) -> Literal["male", "female"]:
    """Determine accurate speaker gender from voice ID or saved voice_profiles row."""
    raw = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    if raw in _FEMALE_LIVE_VOICES or live_voice in _FEMALE_LIVE_VOICES or raw in {"piper:bn_BD:12", "piper:bn_BD:15", "12", "15"}:
        return "female"
    if raw.startswith("voice_"):
        row = sqlite_store.query_one("SELECT gender FROM voice_profiles WHERE voice_id = ?", (raw,))
        if row and str(row.get("gender") or "").lower() == "female":
            return "female"
    return "male"


def _resolve_live_voice(voice_override: str | None) -> str:
    """Resolve user-selected voice (or saved profile gender) to a verified Gemini 4 Live voice."""
    v = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    if v in {"Puck", "Kore", "Charon", "Fenrir", "Orus", "Zephyr", "Aoede", "Leda", "bn-in-podcaster-1"}:
        return v
    if v in {"bn-in-assistant-1", "piper:bn_BD:12", "piper:bn_BD:15", "bn-BD-NabanitaNeural"}:
        return "Kore"
    if v.startswith("voice_"):
        row = sqlite_store.query_one("SELECT gender FROM voice_profiles WHERE voice_id = ?", (v,))
        if row and str(row.get("gender") or "").lower() == "female":
            return "Kore"
    return "Puck"


def _resolve_studio_tts31_voice(voice_override: str | None) -> str:
    """Resolve user/profile voice to a verified expressive prebuilt voice for Gemini 3.1 Flash TTS."""
    v = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    if v in {"Puck", "Kore", "Charon", "Fenrir", "Orus", "Zephyr", "Aoede", "Leda"}:
        return v
    if v == "bn-in-podcaster-1":
        return "Charon"
    if _infer_voice_gender(voice_override, v) == "female":
        return "Kore"
    return "Puck"


def _synthesize_gemini_31_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    voice_override: str | None,
    words_json: Path,
    emotion: str = "neutral",
) -> Path:
    """High-emotion expressive studio acting via gemini-3.1-flash-tts-preview (Male/Female + Emotion)."""
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    voice = _resolve_studio_tts31_voice(voice_override)
    gender = _infer_voice_gender(voice_override, voice)
    spoken = transliterate_bn_for_edge_tts(narration) if language == "bn" else narration
    prof = EMOTION_PROFILES.get(emotion, EMOTION_PROFILES["neutral"])
    style = str(prof["gemini_style"])
    ai_router.gemini_tts_31(
        text=spoken,
        out_wav=out_wav,
        voice=voice,
        style=style,
        gender=gender,
        language=language,
    )
    scene_dir.joinpath(f"scene_{order_no:02d}.mp3").unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    return out_wav


def _synthesize_gemini_live_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    voice_override: str | None,
    words_json: Path,
    emotion: str = "neutral",
) -> Path:
    """Real-time 24kHz studio human voice (Male/Female + Emotion) via Gemini 4 Live API."""
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    live_voice = _resolve_live_voice(voice_override)
    gender = _infer_voice_gender(voice_override, live_voice)
    spoken = transliterate_bn_for_edge_tts(narration) if language == "bn" else narration
    if language == "bn":
        mood = _LIVE_EMOTION_BN.get(emotion, _LIVE_EMOTION_BN["neutral"])
        role_bn = "নারী (মিষ্টি ও স্পষ্ট মেয়েলি কণ্ঠ)" if gender == "female" else "পুরুষ (স্পষ্ট ও ভরাট পুরুষালি কণ্ঠ)"
        sys_inst = (
            f"তুমি একজন পেশাদার বাংলাদেশি বাংলা {role_bn} ভয়েস আর্টিস্ট। "
            f"ব্যবহারকারীর দেওয়া বাংলা বাক্যটি হুবহু একবার {mood} আবেগ, স্বাভাবিক শ্বাস-বিরতি ও মানবিক উচ্চারণে বলবে। "
            "কোনো অনুবাদ, ভূমিকা বা অতিরিক্ত শব্দ যোগ করবে না।"
        )
    else:
        mood = _LIVE_EMOTION_EN.get(emotion, _LIVE_EMOTION_EN["neutral"])
        role_en = "female" if gender == "female" else "male"
        sys_inst = (
            f"You are a professional {role_en} voiceover actor. Speak ONLY the exact text provided by the user ONCE word-for-word in a genuine {mood} human delivery, then stop completely."
        )

    ai_router.gemini_live_tts(
        text=spoken,
        out_wav=out_wav,
        voice_name=live_voice,
        system_instruction=sys_inst,
    )
    scene_dir.joinpath(f"scene_{order_no:02d}.mp3").unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    return out_wav


def _synthesize_fast_fallback(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    voice_override: str | None,
    words_json: Path,
    emotion: str = "neutral",
) -> tuple[Path, str]:
    """Natural-first fast cascade: Google Neural HTTP -> Edge-TTS -> Local M1 Piper offline."""
    try:
        return (
            _synthesize_google_http_scene(scene_dir, order_no, narration, language, words_json),
            "google_tts",
        )
    except Exception:
        pass
    try:
        edge_voice = voice_override if (voice_override and voice_override.endswith("Neural")) else None
        return (
            _synthesize_edge_scene(
                scene_dir, order_no, narration, language, edge_voice, words_json, emotion=emotion
            ),
            "edge_fallback",
        )
    except Exception:
        return (
            _synthesize_piper_scene(
                scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
            ),
            "piper_local",
        )


def _seed_vc_ref_wav() -> Path:
    return settings.assets_dir / "voices" / "ref_clone_clean.wav"


def _should_use_seed_vc(provider: str, voice_override: str | None) -> bool:
    raw_voice = (
        voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
    ).strip()
    if provider == "seed_vc" or raw_voice == "seed_vc_ref_clone":
        return is_seed_vc_ready(_seed_vc_ref_wav())
    return False


def synthesize_scene_audio(
    script_id: int,
    scene: dict[str, Any],
    language: Literal["bn", "en"],
    tts_provider: Literal["auto", "seed_vc", "edge", "gemini", "piper"] | None = None,
    voice_override: str | None = None,
    _defer_clone: bool = False,
) -> dict[str, Any]:
    """Generate emotion-aware natural audio for one scene, apply DSP/VC if needed, and update SQLite."""
    provider = tts_provider or get_runtime_setting(
        "DEFAULT_TTS_PROVIDER", settings.default_tts_provider
    )
    order_no = int(scene["order_no"])
    emotion = str(scene.get("emotion") or "neutral")
    scene_dir = settings.out_dir / "audio" / f"script_{script_id}"
    scene_dir.mkdir(parents=True, exist_ok=True)

    words_json = scene_dir / f"scene_{order_no:02d}_words.json"
    narration = str(scene["narration_text"]).strip()
    use_seed_vc = _should_use_seed_vc(str(provider), voice_override)

    if use_seed_vc:
        backbone_voice = "bn-BD-PradeepNeural" if language == "bn" else "en-US-AndrewNeural"
        vc_rate_map = {
            "warm": "-3%",
            "excited": "+2%",
            "suspense": "-6%",
            "sad": "-7%",
            "angry": "+3%",
            "loud": "+2%",
        }
        vc_pitch_map = {
            "warm": "+5Hz",
            "excited": "+8Hz",
            "suspense": "+2Hz",
            "sad": "+1Hz",
            "angry": "+7Hz",
            "loud": "+8Hz",
        }
        spoken_vc = narration.replace("—", "... ")
        try:
            src_audio = _synthesize_edge_scene(
                scene_dir,
                order_no,
                spoken_vc,
                language,
                backbone_voice,
                words_json,
                emotion=emotion,
                rate_override=vc_rate_map.get(emotion, "-2%"),
                pitch_override=vc_pitch_map.get(emotion, "+6Hz"),
            )
        except Exception:
            src_audio = _synthesize_piper_scene(
                scene_dir, order_no, narration, language, None, words_json, emotion=emotion
            )
        target_wav = scene_dir / f"scene_{order_no:02d}.wav"
        if _defer_clone:
            audio_path = src_audio
            provider_used = "seed_vc_pending"
        else:
            ok = clone_scenes_with_seed_vc(
                [{"source_wav": str(src_audio), "out_wav": str(target_wav)}],
                target_wav=_seed_vc_ref_wav(),
            )
            if ok and target_wav.exists():
                if src_audio != target_wav:
                    src_audio.unlink(missing_ok=True)
                audio_path = target_wav
                provider_used = "seed_vc_clone"
            else:
                audio_path = src_audio
                provider_used = "edge"
    elif provider == "piper" or (voice_override and voice_override.startswith("piper:")):
        audio_path = _synthesize_piper_scene(
            scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
        )
        provider_used = "piper_local"
    elif provider == "edge":
        try:
            edge_voice = voice_override if (voice_override and voice_override.endswith("Neural")) else None
            audio_path = _synthesize_edge_scene(
                scene_dir, order_no, narration, language, edge_voice, words_json, emotion=emotion
            )
            provider_used = "edge"
        except Exception:
            audio_path, provider_used = _synthesize_fast_fallback(
                scene_dir, order_no, narration, language, None, words_json, emotion=emotion
            )
    else:
        raw_voice = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
        is_custom_voice = raw_voice.startswith("voice_") or raw_voice.startswith("voicekey_")

        # Always try flagship Gemini 3.8 Flash TTS first (supports cloned voice_ IDs, audio tags & acting style)
        if ai_router.has_gemini() and not ai_router.is_tts_rate_limited():
            try:
                audio_path = _synthesize_gemini_scene(
                    scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                )
                provider_used = "gemini"
            except Exception:
                audio_path = None  # type: ignore[assignment]
        else:
            audio_path = None  # type: ignore[assignment]

        if audio_path is None and not is_custom_voice and ai_router.has_gemini() and not ai_router.is_tts31_rate_limited():
            try:
                audio_path = _synthesize_gemini_31_scene(
                    scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                )
                provider_used = "gemini_31"
            except Exception:
                audio_path = None  # type: ignore[assignment]

        if audio_path is None:
            if ai_router.has_gemini():
                try:
                    audio_path = _synthesize_gemini_live_scene(
                        scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                    )
                    provider_used = "gemini_live"
                except Exception:
                    if not ai_router.is_tts31_rate_limited():
                        try:
                            audio_path = _synthesize_gemini_31_scene(
                                scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                            )
                            provider_used = "gemini_31"
                        except Exception:
                            audio_path, provider_used = _synthesize_fast_fallback(
                                scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                            )
                    else:
                        audio_path, provider_used = _synthesize_fast_fallback(
                            scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                        )
            else:
                audio_path, provider_used = _synthesize_fast_fallback(
                    scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                )

    # Only apply FFmpeg tempo/pitch DSP on synthetic fallback engines; keep Gemini native acting untouched
    if emotion != "neutral" and provider_used in {"edge", "edge_fallback", "google_tts", "piper_local"}:
        _apply_emotion_dsp(audio_path, emotion)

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
    tts_provider: Literal["auto", "seed_vc", "edge", "gemini", "piper"] | None = None,
    voice_override: str | None = None,
    only_missing: bool = False,
    progress_cb: Callable[[int, int, str], None] | None = None,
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
        src_clip = Path(str(s["source_clip_path"])) if s.get("source_clip_path") else None
        src_wav = src_clip.with_suffix(".wav") if src_clip else None
        if (
            s.get("audio_mix_mode") == "source_original"
            and src_wav is not None
            and src_wav.exists()
            and src_wav.stat().st_size >= 1000
        ):
            results_by_order[order_no] = {
                "scene_id": int(s["id"]),
                "order_no": order_no,
                "audio_path": str(src_wav),
                "provider_used": "source_original",
                "skipped": True,
            }
            continue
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

    total_scenes = len(scenes)
    completed_count = len(results_by_order)
    if pending:
        resolved_prov = tts_provider or get_runtime_setting(
            "DEFAULT_TTS_PROVIDER", settings.default_tts_provider
        )
        defer_vc = _should_use_seed_vc(str(resolved_prov), voice_override)
        # Run first scene as probe/backbone
        first = pending[0]
        results_by_order[int(first["order_no"])] = synthesize_scene_audio(
            script_id, first, language, tts_provider, voice_override, _defer_clone=defer_vc
        )
        completed_count += 1
        if progress_cb:
            progress_cb(
                completed_count,
                total_scenes,
                f"Voice {completed_count}/{total_scenes} ({results_by_order[int(first['order_no'])].get('provider_used', 'tts')})",
            )
        rest = pending[1:]
        if rest:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futs = {
                    pool.submit(
                        synthesize_scene_audio,
                        script_id,
                        s,
                        language,
                        tts_provider,
                        voice_override,
                        defer_vc,
                    ): int(s["order_no"])
                    for s in rest
                }
                for fut in concurrent.futures.as_completed(futs):
                    ord_no = futs[fut]
                    results_by_order[ord_no] = fut.result()
                    completed_count += 1
                    if progress_cb:
                        progress_cb(
                            completed_count,
                            total_scenes,
                            f"Voice {completed_count}/{total_scenes} ({results_by_order[ord_no].get('provider_used', 'tts')})",
                        )

        # Single batch Seed-VC neural voice cloning pass across all deferred scenes (1 model load!)
        if defer_vc:
            vc_pending = [
                results_by_order[int(s["order_no"])]
                for s in pending
                if results_by_order.get(int(s["order_no"]), {}).get("provider_used") == "seed_vc_pending"
            ]
            if vc_pending:
                if progress_cb:
                    progress_cb(total_scenes, total_scenes, "Cloning reference voice (M1 Seed-VC)…")
                vc_items = []
                for r in vc_pending:
                    src_p = Path(str(r["audio_path"]))
                    dst_p = src_p.with_suffix(".wav")
                    vc_items.append({"source_wav": str(src_p), "out_wav": str(dst_p), "_res": r})
                ok = clone_scenes_with_seed_vc(
                    [{"source_wav": it["source_wav"], "out_wav": it["out_wav"]} for it in vc_items],
                    target_wav=_seed_vc_ref_wav(),
                )
                for it in vc_items:
                    r = it["_res"]
                    src_p = Path(it["source_wav"])
                    dst_p = Path(it["out_wav"])
                    if ok and dst_p.exists() and dst_p.stat().st_size > 2000:
                        if src_p != dst_p:
                            src_p.unlink(missing_ok=True)
                        new_dur = round(max(2.2, probe_duration_sec(dst_p) + 0.25), 2)
                        sqlite_store.execute(
                            "UPDATE scenes SET duration_sec = ?, audio_path = ? WHERE id = ?",
                            (new_dur, str(dst_p), int(r["scene_id"])),
                        )
                        r["audio_path"] = str(dst_p)
                        r["duration_sec"] = new_dur
                        r["provider_used"] = "seed_vc_clone"
                    else:
                        r["provider_used"] = "edge"

    return [results_by_order[int(s["order_no"])] for s in scenes]
