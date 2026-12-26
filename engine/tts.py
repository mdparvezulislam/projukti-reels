"""Human-like TTS audio synthesis: Gemini 3.8 / 3.1 / 4 Live studio voices + fast Edge backup."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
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
    "UV": "ইউ ভি",
    "PFAS": "পি এফ এ এস",
    "PFOA": "পি এফ ও এ",
    "Catalyst": "ক্যাটালিস্ট",
    "Forever": "ফরেভার",
    "Chemicals": "কেমিক্যালস",
    "Chemical": "কেমিক্যাল",
    "Scientists": "সাইন্টিস্টরা",
    "Filter": "ফিল্টার",
    "Filters": "ফিল্টার",
    "Water": "ওয়াটার",
    "Quantum": "কোয়ান্টাম",
    "Solar": "সোলার",
    "Battery": "ব্যাটারি",
    "Research": "রিসার্চ",
    "Light": "লাইট",
    "Science": "সায়েন্স",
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


def _lookup_voice_profile(voice_override: str | None) -> dict[str, Any]:
    """Fetch voice persona metadata from SQLite or curated built-ins."""
    raw = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    if raw:
        row = sqlite_store.query_one("SELECT * FROM voice_profiles WHERE voice_id = ?", (raw,))
        if row:
            return dict(row)
        from agent.voice_stylist import BUILTIN_GEMINI_VOICES

        for b in BUILTIN_GEMINI_VOICES:
            if b["voice_id"] == raw:
                return dict(b)
    return {"voice_id": raw or settings.default_gemini_voice, "gender": "male", "style_prompt": ""}


def has_hf_chirp_artifact(wav_path: Path) -> bool:
    """Detect Gemini TTS ultrasonic screech / chir-chir / crackling spikes via FFT + sample-jump check."""
    if not wav_path.exists() or wav_path.suffix.lower() != ".wav":
        return False
    try:
        import wave

        import numpy as np

        with wave.open(str(wav_path), "rb") as wf:
            if wf.getsampwidth() != 2 or wf.getnframes() < 4000:
                return False
            sr = wf.getframerate()
            arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        if len(arr) < sr // 2:
            return False
        big_jumps = int(np.sum(np.abs(np.diff(arr)) > 0.25))
        if big_jumps > max(4500, int(len(arr) * 0.04)):
            return True
        seg = arr[: min(len(arr), sr * 2)]
        spec = np.abs(np.fft.rfft(seg))
        freqs = np.fft.rfftfreq(len(seg), 1.0 / sr)
        ultra = spec[(freqs >= 9500) & (freqs <= 21000)]
        if ultra.size > 0 and float(np.max(ultra)) > 260.0:
            return True
    except Exception:
        return False
    return False


# Natural Dhaka pronunciation bridge for Bengali-transliterated English loanwords (spoken audio ONLY; captions stay pure Bangla!)
BN_TTS_LOANWORD_FIXES: dict[str, str] = {
    "সাইবার": "cyber",
    "সিকিউরিটি": "security",
    "সফটওয়্যার": "software",
    "সফটওয়্যার": "software",
    "হার্ডওয়্যার": "hardware",
    "হার্ডওয়্যার": "hardware",
    "ম্যালওয়্যার": "malware",
    "ম্যালওয়্যার": "malware",
    "র‍্যানসমওয়্যার": "ransomware",
    "র‍্যানসমওয়্যার": "ransomware",
    "ফায়ারওয়াল": "firewall",
    "ফায়ারওয়াল": "firewall",
    "ফিশিং": "phishing",
    "স্ক্যাম": "scam",
    "ব্রাউজার": "browser",
    "সার্ভার": "server",
    "ডাউনলোড": "download",
    "আপলোড": "upload",
    "পাসওয়ার্ড": "password",
    "পাসওয়ার্ড": "password",
    "স্মার্টফোন": "smartphone",
    "ব্লকচেইন": "blockchain",
    "ফিনটেক": "fintech",
    "হ্যাকার": "hacker",
    "ডাটাবেস": "database",
    "ডেটাবেস": "database",
    "ইন্টারফেস": "interface",
    "অ্যালগরিদম": "algorithm",
    "অটোমেশন": "automation",
    "প্রোটোকল": "protocol",
    "ইনফ্রারেড": "infrared",
    "স্যাটেলাইট": "satellite",
    "কোয়ান্টাম": "quantum",
    "কোয়ান্টাম": "quantum",
    "নিউরাল": "neural",
    "সিস্টেম": "system",
    "প্রম্পট": "prompt",
    "নেটওয়ার্ক": "network",
    "নেটওয়ার্ক": "network",
    "প্ল্যাটফর্ম": "platform",
    "অ্যাকাউন্ট": "account",
    "ডিভাইস": "device",
    "ডিজিটাল": "digital",
    "ভার্চুয়াল": "virtual",
    "ভার্চুয়াল": "virtual",
    "ক্লাউড": "cloud",
    "ডিসিপ্লিন": "discipline",
    "প্রোডাক্টিভিটি": "productivity",
    "ডোপামিন": "dopamine",
    "ভিটামিন": "vitamin",
    "প্রোটিন": "protein",
    "ক্যালসিয়াম": "calcium",
    "ক্যালসিয়াম": "calcium",
    "ম্যাগনেসিয়াম": "magnesium",
    "ম্যাগনেসিয়াম": "magnesium",
    "ফোলেট": "folate",
    "মিউজিক্যাল": "musical",
    "মিউজিক": "music",
    "ট্র্যাক": "track",
    "জেনারেট": "generate",
    "প্রসেস": "process",
    "কন্টেন্ট": "content",
    "চ্যানেল": "channel",
    "টিপস": "tips",
    "স্ক্রিপ্ট": "script",
    "কোয়ালিটি": "quality",
    "কোয়ালিটি": "quality",
    "প্রোফেশনাল": "professional",
    "ক্যামেরা": "camera",
    "ব্র্যান্ড": "brand",
    "বাজেট": "budget",
    "চ্যালেঞ্জ": "challenge",
    "রেজাল্ট": "result",
    "রিসার্চ": "research",
    "ইনফরমেশন": "information",
}


def apply_bn_loanword_pronunciation(text: str) -> str:
    """Replace robotic-sounding Bangla transliterations of English tech words ONLY for TTS audio."""
    out = str(text or "")
    for bn_word in sorted(BN_TTS_LOANWORD_FIXES.keys(), key=len, reverse=True):
        if bn_word in out:
            eng = BN_TTS_LOANWORD_FIXES[bn_word]
            out = re.sub(
                rf"(?<![\u0980-\u09FF]){re.escape(bn_word)}(?![\u0980-\u09FF])",
                eng,
                out,
            )
    return out


def _apply_condenser_mic_polish(
    wav_path: Path,
    trim_long_gaps: bool = True,
    vocal_mode: Literal["bold_anchor", "strong_mystery"] = "bold_anchor",
) -> None:
    """Broadcast Shure SM7B chain with ultrasonic anti-chirp ceiling (kills 10-16kHz TTS screech!)."""
    if not wav_path.exists():
        return
    chirp_bad = has_hf_chirp_artifact(wav_path)
    tmp = wav_path.with_suffix(".mic.wav")
    sil_filter = (
        "silenceremove=start_periods=1:start_duration=0:start_threshold=-46dB:"
        "stop_periods=-1:stop_duration=0.40:stop_threshold=-45dB,"
        if trim_long_gaps
        else ""
    )
    # Surgical double notch kills Gemini's exact 12 kHz (24kHz Nyquist) ringing spike by >100 dB,
    # paired with steep 4-stage lowpass so human speech (0-7.8 kHz) stays crystal clear.
    notch_12k = "bandreject=f=12000:t=h:w=1400,bandreject=f=12000:t=h:w=1400,"
    ceiling = (
        f"{notch_12k}lowpass=f=8000,lowpass=f=8000,lowpass=f=7400,lowpass=f=7400,"
        if chirp_bad
        else f"{notch_12k}lowpass=f=8600,lowpass=f=8600,lowpass=f=8000,lowpass=f=8000,"
    )
    if vocal_mode == "strong_mystery":
        mastering = (
            f"{sil_filter}"
            f"atempo=0.95,highpass=f=74,{ceiling}"
            "equalizer=f=125:t=q:w=1.05:g=2.4,"
            "equalizer=f=290:t=q:w=1.0:g=-2.2,"
            "equalizer=f=3200:t=q:w=1.2:g=2.2,"
            "equalizer=f=6600:t=q:w=1.6:g=-3.0,"
            "acompressor=threshold=-16dB:ratio=3.0:attack=10:release=140,"
            "loudnorm=I=-12.8:LRA=5.5:TP=-1.0,aresample=44100"
        )
    else:
        mastering = (
            f"{sil_filter}"
            f"atempo=0.96,highpass=f=76,{ceiling}"
            "equalizer=f=135:t=q:w=1.0:g=2.2,"
            "equalizer=f=300:t=q:w=1.0:g=-2.2,"
            "equalizer=f=3100:t=q:w=1.2:g=2.4,"
            "equalizer=f=6500:t=q:w=1.6:g=-3.0,"
            "acompressor=threshold=-15.5dB:ratio=3.1:attack=9:release=135,"
            "loudnorm=I=-12.6:LRA=5:TP=-1.0,aresample=44100"
        )
    res = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(wav_path),
            "-af",
            mastering,
            "-c:a",
            "pcm_s16le",
            str(tmp),
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1000:
        os.replace(tmp, wav_path)
    else:
        tmp.unlink(missing_ok=True)


def _tighten_sluggish_speech(audio_path: Path, word_count: int) -> float:
    """Only recover severely stretched fallback speech (<1.80 wps) without warping normal Gemini phrasing."""
    dur = probe_duration_sec(audio_path)
    if word_count < 6 or dur <= 1.8:
        return dur
    # Preserve natural Gemini breath cadence; only fix extreme sluggish stalls (<1.80 wps)
    target_max = max(4.2, word_count * 0.55)
    if dur <= target_max or dur > word_count * 0.85:
        return dur
    max_boost = 1.12 if audio_path.suffix.lower() == ".mp3" else 1.08
    tempo = min(max_boost, max(1.03, round(dur / target_max, 2)))
    tmp_out = audio_path.with_suffix(f".fast{audio_path.suffix}")
    codec_args = ["-c:a", "pcm_s16le"] if audio_path.suffix.lower() == ".wav" else ["-c:a", "libmp3lame", "-q:a", "3"]
    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(audio_path), "-af", f"atempo={tempo:.2f}", *codec_args, str(tmp_out)],
        capture_output=True,
        text=True,
    )
    if res.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 1000:
        os.replace(tmp_out, audio_path)
        return probe_duration_sec(audio_path)
    tmp_out.unlink(missing_ok=True)
    return dur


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
        "gemini_style": "warm, conversational and engaging Dhaka creator storytelling",
        "edge_rate": "-1%",
        "edge_pitch": "-2Hz",
        "ff_af": "highpass=f=75,equalizer=f=2400:t=q:w=1.2:g=1.8,volume=1.04",
    },
    "excited": {
        "gemini_style": "bright, curious and genuinely energetic creator delivery",
        "edge_rate": "+7%",
        "edge_pitch": "+3Hz",
        "ff_af": "atempo=1.04,highpass=f=80,equalizer=f=3000:t=q:w=1.4:g=2.4,acompressor=threshold=-18dB:ratio=2.8:attack=10:release=120,volume=1.14",
    },
    "warm": {
        "gemini_style": "warm, sincere and friendly human storytelling",
        "edge_rate": "-2%",
        "edge_pitch": "-2Hz",
        "ff_af": "highpass=f=75,equalizer=f=2100:t=q:w=1.3:g=1.8,volume=1.04",
    },
    "sad": {
        "gemini_style": "gentle, empathetic and calm reflective storytelling",
        "edge_rate": "-7%",
        "edge_pitch": "-4Hz",
        "ff_af": "atempo=0.95,lowpass=f=6800,equalizer=f=180:t=q:w=1.2:g=2.4,volume=0.95",
    },
    "angry": {
        "gemini_style": "angry, firm and urgent human emphasis",
        "edge_rate": "+6%",
        "edge_pitch": "+3Hz",
        "ff_af": "atempo=1.04,highpass=f=90,equalizer=f=2600:t=q:w=1.2:g=3.0,acompressor=threshold=-19dB:ratio=3.2:attack=8:release=100,volume=1.20",
    },
    "loud": {
        "gemini_style": "bold, confident and punchy studio host delivery",
        "edge_rate": "+5%",
        "edge_pitch": "+4Hz",
        "ff_af": "atempo=1.03,highpass=f=90,equalizer=f=2800:t=q:w=1.3:g=3.2,acompressor=threshold=-19dB:ratio=3.4:attack=7:release=95,volume=1.24",
    },
    "suspense": {
        "gemini_style": "intrigued, focused storytelling tone with natural intrigue",
        "edge_rate": "-4%",
        "edge_pitch": "-2Hz",
        "ff_af": "atempo=0.97,equalizer=f=170:t=q:w=1.2:g=2.2,equalizer=f=2800:t=q:w=1.5:g=1.6,volume=1.02",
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


_SAFE_VOCAL_TAGS = ("<breath>", "<short pause>", "<medium pause>", "<long pause>", "<sigh>")


def _humanize_gemini_text(
    text: str, language: Literal["bn", "en"] = "bn", emotion: str = "neutral"
) -> str:
    """Normalize Benglish units & preserve official Gemini 3.8 inline vocal tags (<breath>, <short pause>)."""
    # Preserve valid Gemini 3.8 vocal tags while stripping stray markup
    tokens: dict[str, str] = {}
    cleaned = text
    for i, tag in enumerate(_SAFE_VOCAL_TAGS):
        placeholder = f" __VTAG{i}__ "
        if tag in cleaned:
            tokens[placeholder.strip()] = tag
            cleaned = cleaned.replace(tag, placeholder)

    cleaned = re.sub(r"<[^>]{1,24}>", " ", cleaned)
    cleaned = re.sub(r"#\S+", "", cleaned)
    cleaned = re.sub(r"[\U00010000-\U0010ffff]", "", cleaned)
    cleaned = re.sub(r"\.{2,}|…+", ", ", cleaned)
    cleaned = cleaned.replace("•", ", ").replace("—", ", ").replace(" - ", ", ").replace(" & ", " আর " if language == "bn" else " and ")
    cleaned = re.sub(r",\s*,+", ", ", cleaned)
    if language == "bn":
        # Convert common Bangla/ASCII percentages (0-100) into exact spoken Bangla words so TTS never mangles e.g. 98 -> "আটানবেই"
        _BN_NUM_MAP = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
        _BN_WORDS_0_99 = {
            0: "শূন্য", 1: "এক", 2: "দুই", 3: "তিন", 4: "চার", 5: "পাঁচ", 6: "ছয়", 7: "সাত", 8: "আট", 9: "নয়",
            10: "দশ", 11: "এগারো", 12: "বারো", 13: "তেরো", 14: "চৌদ্দ", 15: "পনেরো", 16: "ষোলো", 17: "সতেরো", 18: "আঠারো", 19: "উনিশ",
            20: "বিশ", 21: "একুশ", 22: "বাইশ", 23: "তেইশ", 24: "চব্বিশ", 25: "পঁচিশ", 26: "ছাব্বিশ", 27: "সাতাশ", 28: "আটাশ", 29: "ঊনত্রিশ",
            30: "ত্রিশ", 31: "একত্রিশ", 32: "বত্রিশ", 33: "তেত্রিশ", 34: "চৌত্রিশ", 35: "পঁয়ত্রিশ", 36: "ছত্রিশ", 37: "সাঁইত্রিশ", 38: "আটত্রিশ", 39: "ঊনচল্লিশ",
            40: "চল্লিশ", 41: "একচল্লিশ", 42: "বিয়াল্লিশ", 43: "তেতাল্লিশ", 44: "চুয়াল্লিশ", 45: "পঁয়তাল্লিশ", 46: "ছেচল্লিশ", 47: "সাতচল্লিশ", 48: "আটচল্লিশ", 49: "ঊনপঞ্চাশ",
            50: "পঞ্চাশ", 51: "একান্ন", 52: "বায়ান্ন", 53: "তিপ্পান্ন", 54: "চুয়ান্ন", 55: "পঞ্চান্ন", 56: "ছাপ্পান্ন", 57: "সাতান্ন", 58: "আটান্ন", 59: "ঊনষাট",
            60: "ষাট", 61: "একষট্টি", 62: "বাষট্টি", 63: "তেষট্টি", 64: "চৌষট্টি", 65: "পঁয়ষট্টি", 66: "ছেষট্টি", 67: "সাতষট্টি", 68: "আটষট্টি", 69: "ঊনসত্তর",
            70: "সত্তর", 71: "একাত্তর", 72: "বাহাত্তর", 73: "তিয়াত্তর", 74: "চুয়াত্তর", 75: "পঁচাত্তর", 76: "ছিয়াত্তর", 77: "সাতাত্তর", 78: "আটাত্তর", 79: "ঊনআশি",
            80: "আশি", 81: "একাশি", 82: "বিরাশি", 83: "তিরাশি", 84: "চুরাশি", 85: "পঁচাশি", 86: "ছিয়াশি", 87: "সাতাশি", 88: "আটাশি", 89: "ঊননব্বই",
            90: "নব্বই", 91: "একানব্বই", 92: "বিরানব্বই", 93: "তিরানব্বই", 94: "চুরানব্বই", 95: "পঁচানব্বই", 96: "ছিয়ানব্বই", 97: "সাতানব্বই", 98: "আটানব্বই", 99: "নিরানব্বই",
            100: "একশো",
        }

        def _pct_to_bn(m: re.Match[str]) -> str:
            raw = m.group(1).translate(_BN_NUM_MAP)
            if raw.isdigit():
                val = int(raw)
                if val in _BN_WORDS_0_99:
                    return f"{_BN_WORDS_0_99[val]} শতাংশ"
            return f"{m.group(1)} পার্সেন্ট"

        cleaned = re.sub(r"\$\s*([\d০-৯]+(?:\.[\d০-৯]+)?)", r"\1 ডলার", cleaned)
        cleaned = re.sub(r"([\d০-৯]+)\.([\d০-৯]+)\s*[xX×]", r"\1 দশমিক \2 গুণ", cleaned)
        cleaned = re.sub(r"([\d০-৯]+)\s*[xX×](?![a-zA-Z])", r"\1 গুণ", cleaned)
        cleaned = re.sub(r"([\d০-৯]+(?:\.[\d০-৯]+)?)\s*%", _pct_to_bn, cleaned)
        cleaned = re.sub(r"([\d০-৯]+)\s*Hz\b", r"\1 হার্জ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([\d০-৯]+(?:\.[\d০-৯]+)?)\s*GHz\b", r"\1 গিগাহার্জ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([\d০-৯]+)\s*mAh\b", r"\1 মিলি-অ্যাম্পিয়ার", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([\d০-৯]+)\s*nits\b", r"\1 নিটস", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([\d০-৯]+)\s*MP\b", r"\1 মেগাপিক্সেল", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([\d০-৯]+)\s*TB\b", r"\1 টেরাবাইট", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([\d০-৯]+)\s*GB\b", r"\1 জিবি", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bWi-Fi\b", "ওয়াই-ফাই", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\biOS\b", "আই ও এস", cleaned)
        cleaned = re.sub(r"\bmacOS\b", "ম্যাক ও এস", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bVRAM\b", "ভি-র‍্যাম", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bCUDA\b", "কুডা", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bMCP\b", "এম সি পি", cleaned)
        cleaned = re.sub(r"\bCLI\b", "সি এল আই", cleaned)
        cleaned = re.sub(r"\bUSB-C\b", "ইউ এস বি সি", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"([\d০-৯]+(?:\.[\d০-৯]+)?)\s*°\s*C\b", r"\1 ডিগ্রি সেলসিয়াস", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bবারো\s*হাজ্জ্ব\b|\bবারো\s*হাজার্জ্ব\b", "১২০ হার্জ", cleaned)
        cleaned = re.sub(r"(?:Projukti\s*Reels|প্রো?জুক্তি\s*রিভ?লস|প্রজেক্টি\s*রিলস|টেকটিউব(?:\s*বাংলা)?)", "প্রযুক্তি রিলস", cleaned, flags=re.IGNORECASE)
        # Pronounce leading `/command` tokens naturally as 'slash ...' (NEVER turn `/truth` into 'বা truth'!)
        cleaned = re.sub(r"(?<!\w)/eli10\b", "স্ল্যাশ ই-এল-আই টেন", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"(?<!\w)/redteam\b", "স্ল্যাশ রেড টিম", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"(?<!\w)/futureyou\b", "স্ল্যাশ ফিউচার ইউ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"(?<!\w)/truth\b", "স্ল্যাশ ট্রুথ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"(?<!\w)/human\b", "স্ল্যাশ হিউম্যান", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"(?<!\w)/([a-zA-Z][a-zA-Z0-9_-]{1,20})\b", r"slash \1", cleaned)
        # Only convert inline 'optionA/optionB' slashes into 'বা'
        cleaned = re.sub(r"(?<=\S)\s*/\s*(?=\S)", " বা ", cleaned)
        # Fix stiff AI/bookish Bangla & English loanwords ONLY for spoken audio (captions stay pure Bangla!)
        from agent.script_doctor import naturalize_bangla_script_text

        cleaned = naturalize_bangla_script_text(cleaned)
        cleaned = apply_bn_loanword_pronunciation(cleaned)

    for key, tag in tokens.items():
        cleaned = cleaned.replace(key, tag)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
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
        (voice, er, ep),
        (alt_voice, er, ep),
    ]
    last_exc: Exception | None = None
    for idx_att, (v, r, p) in enumerate(attempts):
        try:
            return _run_async(
                lambda v=v, r=r, p=p: asyncio.wait_for(
                    _synthesize_edge_once(spoken_text, v, r, p, out_audio, out_words_json),
                    timeout=14.0,
                )
            )
        except Exception as exc:
            last_exc = exc
            if "1006" in str(exc) or "rate limit" in str(exc).lower():
                break
            time.sleep(0.45 * (idx_att + 1))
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
    profile = _lookup_voice_profile(voice_override)
    gender = str(profile.get("gender") or "male").lower()
    if language == "bn":
        cfg_bn = get_runtime_setting("DEFAULT_VOICE_BN", settings.default_voice_bn)
        if cfg_bn == "bn-BD-NabanitaNeural" and gender == "male":
            default_voice = "bn-BD-PradeepNeural"
        else:
            default_voice = cfg_bn
    else:
        default_voice = get_runtime_setting("DEFAULT_VOICE_EN", settings.default_voice_en)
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
    """Synthesize expressive Gemini 3.8 TTS audio with YouTube/reel voice persona anchoring."""
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    runtime_voice = get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
    primary_voice = (voice_override or runtime_voice or "voice_s96wfse3hn7k").strip()
    safe_default = "voice_s96wfse3hn7k" if language == "bn" else "Kore"
    candidates = [primary_voice] + ([safe_default] if primary_voice != safe_default else [])

    spoken = _humanize_gemini_text(narration, language=language, emotion=emotion)
    last_exc: Exception | None = None
    for voice in candidates:
        for transient_try in range(2):
            if ai_router.is_tts_rate_limited():
                raise RuntimeError("Gemini TTS quota cooldown active")
            # 90% Bold High-Energy Creator Anchor + 10% Strong Mystery Hook Master
            use_mystery = order_no == 1 or emotion == "suspense"
            if use_mystery:
                style = (
                    "Bangladeshi mid-20s male tech creator delivering an intensely intriguing, suspenseful hook in Dhaka Bengali. "
                    "Halka slow, controlled, gripping pace leaning right into the microphone so listeners cannot scroll away. "
                    "Strong, loud, confident projection with subtle dramatic pauses before the big reveal. "
                    "Pronounce English tech words like cyber, security, digital, fintech, software, server crisply and naturally (never 'shaibar' or doubled syllables)."
                )
                vocal_mode: Literal["bold_anchor", "strong_mystery"] = "strong_mystery"
            else:
                style = (
                    "Bangladeshi male prime-time YouTube anchor speaking fluent Dhaka Bengali with commanding, exciting authority. "
                    "Slightly measured, super clear, strong loud energetic voice full of curiosity and warmth, "
                    "studio Shure SM7B broadcast richness, bold emphasis on key words. "
                    "Pronounce English tech words like cyber, security, digital, fintech, software, server crisply and naturally (never 'shaibar' or doubled syllables)."
                )
                vocal_mode = "bold_anchor"
            try:
                ai_router.gemini_tts(text=spoken, out_wav=out_wav, voice=voice, style=style)
                if has_hf_chirp_artifact(out_wav) and transient_try == 0:
                    # Gemini TTS occasionally hallucinates ultrasonic chirp noise — auto-retry cleanly once!
                    continue
                if voice.startswith("voice_"):
                    _apply_condenser_mic_polish(out_wav, vocal_mode=vocal_mode)
                stale_mp3 = scene_dir / f"scene_{order_no:02d}.mp3"
                stale_mp3.unlink(missing_ok=True)
                if words_json.exists():
                    words_json.unlink()
                return out_wav
            except Exception as exc:
                last_exc = exc
                if "429" in str(exc) or "rate" in str(exc).lower() or "quota" in str(exc).lower():
                    break
                time.sleep(0.8 * (transient_try + 1))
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
    if raw in _FEMALE_LIVE_VOICES or live_voice in _FEMALE_LIVE_VOICES:
        return "female"
    if raw.startswith("voice_"):
        row = sqlite_store.query_one("SELECT gender FROM voice_profiles WHERE voice_id = ?", (raw,))
        if row and str(row.get("gender") or "").lower() == "female":
            return "female"
    return "male"


def _resolve_live_voice(voice_override: str | None) -> str:
    """Resolve user-selected voice (or saved profile gender) to a verified Gemini 4 Live / 3.1 voice."""
    v = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    if v in {"Puck", "Kore", "Charon", "Fenrir", "Orus", "Zephyr", "Aoede", "Leda", "bn-in-podcaster-1"}:
        return v
    if v in {"bn-in-assistant-1", "bn-BD-NabanitaNeural"}:
        return "Kore"
    if v == "voice_78doznkty8sp":
        return "Charon"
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
    if v in {"bn-in-podcaster-1", "voice_78doznkty8sp"}:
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
    """High-emotion studio voice via gemini-3.1-flash-tts-preview matching active persona tone."""
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    raw_voice = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    voice = _resolve_studio_tts31_voice(voice_override)
    gender = _infer_voice_gender(voice_override, voice)
    spoken = _humanize_gemini_text(narration, language=language, emotion=emotion)
    prof = EMOTION_PROFILES.get(emotion, EMOTION_PROFILES["neutral"])
    vp = _lookup_voice_profile(voice_override)
    persona_hint = str(vp.get("style_prompt") or "").strip()
    style = ". ".join(part for part in (str(prof.get("gemini_style") or "").strip(), persona_hint) if part)[:260]
    ai_router.gemini_tts_31(
        text=spoken,
        out_wav=out_wav,
        voice=voice,
        style=style,
        gender=gender,
        language=language,
    )
    if raw_voice.startswith("voice_"):
        _apply_condenser_mic_polish(out_wav)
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
    """Real-time 24kHz studio human voice matching active YouTube/Reel persona via Gemini 4 Live API."""
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    raw_voice = (voice_override or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    live_voice = _resolve_live_voice(voice_override)
    gender = _infer_voice_gender(voice_override, live_voice)
    spoken = _humanize_gemini_text(narration, language=language, emotion=emotion)
    vp = _lookup_voice_profile(voice_override)
    persona_hint = str(vp.get("style_prompt") or "").strip()
    if language == "bn":
        mood = _LIVE_EMOTION_BN.get(emotion, _LIVE_EMOTION_BN["neutral"])
        role_bn = "নারী" if gender == "female" else "পুরুষ"
        role_en = "female" if gender == "female" else "male"
        pace_en = f" Style: {persona_hint[:140]}." if persona_hint else ""
        sys_inst = (
            f"You are a strict Bangla TTS reader ({role_en} / {role_bn} voice). "
            f"Mood: {mood}. Read ONLY the exact user text verbatim ONCE at natural brisk Dhaka Bangla pace. "
            f"Do NOT repeat sentences, do NOT add greetings, and NEVER read instructions aloud.{pace_en}"
        )
    else:
        mood = _LIVE_EMOTION_EN.get(emotion, _LIVE_EMOTION_EN["neutral"])
        role_en = "female" if gender == "female" else "male"
        sys_inst = (
            f"You are a professional {role_en} voiceover actor. {persona_hint[:160]} "
            f"Speak ONLY the exact text provided by the user ONCE word-for-word in a genuine {mood} human delivery, then stop completely."
        )

    ai_router.gemini_live_tts(
        text=spoken,
        out_wav=out_wav,
        voice_name=live_voice,
        system_instruction=sys_inst,
    )
    if raw_voice.startswith("voice_"):
        _apply_condenser_mic_polish(out_wav)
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
    """Deterministic studio-grade fallback cascade: Edge Neural (with SM7B mastering & WordBoundary) -> Google HTTP."""
    try:
        edge_voice = voice_override if (voice_override and voice_override.endswith("Neural")) else None
        edge_mp3 = _synthesize_edge_scene(
            scene_dir, order_no, narration, language, edge_voice, words_json, emotion=emotion
        )
        # Convert to 44.1kHz WAV and polish with SM7B Broadcast EQ while keeping WordBoundary timestamps
        out_wav = scene_dir / f"scene_{order_no:02d}.wav"
        dec = subprocess.run(
            ["ffmpeg", "-y", "-i", str(edge_mp3), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav)],
            capture_output=True,
        )
        if dec.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 2000:
            edge_mp3.unlink(missing_ok=True)
            _apply_condenser_mic_polish(out_wav, trim_long_gaps=False)
            return out_wav, "edge_fallback"
        return edge_mp3, "edge_fallback"
    except Exception:
        return (
            _synthesize_google_http_scene(scene_dir, order_no, narration, language, words_json),
            "google_tts",
        )


def _synthesize_elevenlabs_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    words_json: Path,
) -> Path:
    """Ultra-realistic ElevenLabs v3 (with Multilingual v2 fallback) synthesis when ELEVENLABS_API_KEY is set."""
    api_key = get_runtime_setting("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY not configured")
    voice_id = get_runtime_setting("ELEVENLABS_VOICE_ID", "").strip() or "pNInz6obpgDQGcFmaJgB"
    pref_model = get_runtime_setting("ELEVENLABS_MODEL_ID", settings.elevenlabs_model_id).strip() or "eleven_v3"
    models_to_try = [pref_model] + (["eleven_multilingual_v2"] if pref_model != "eleven_multilingual_v2" else [])
    out_mp3 = scene_dir / f"scene_{order_no:02d}.mp3"
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"

    last_exc: Exception | None = None
    with httpx.Client(timeout=35.0) as client:
        for model_id in models_to_try:
            try:
                resp = client.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                    headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                    json={
                        "text": narration,
                        "model_id": model_id,
                        "voice_settings": {"stability": 0.45, "similarity_boost": 0.78, "style": 0.35},
                    },
                )
                resp.raise_for_status()
                out_mp3.write_bytes(resp.content)
                break
            except Exception as exc:
                last_exc = exc
        else:
            raise RuntimeError(f"ElevenLabs failed across models: {last_exc}")

    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(out_mp3), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav)],
        capture_output=True,
    )
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError("Failed to decode ElevenLabs MP3 to WAV")
    out_mp3.unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    _apply_condenser_mic_polish(out_wav, trim_long_gaps=True)
    return out_wav


def _synthesize_sarvam_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    words_json: Path,
) -> Path:
    """South-Asian Benglish Bulbul v3 synthesis via Sarvam AI when SARVAM_API_KEY is configured."""
    import base64

    api_key = get_runtime_setting("SARVAM_API_KEY", settings.sarvam_api_key).strip()
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY not configured")
    speaker = get_runtime_setting("SARVAM_SPEAKER", settings.sarvam_speaker).strip() or "shubh"
    raw_wav = scene_dir / f"scene_{order_no:02d}_sarvam.wav"
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            "https://api.sarvam.ai/text-to-speech",
            headers={"api-subscription-key": api_key, "Content-Type": "application/json"},
            json={
                "text": narration[:2400],
                "language_code": "bn-IN" if language == "bn" else "en-IN",
                "model": "bulbul:v3",
                "speaker": speaker,
                "pace": 1.0,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        audios = data.get("audios") or []
        if not audios:
            raise RuntimeError("Sarvam Bulbul returned empty audios list")
        raw_wav.write_bytes(base64.b64decode(audios[0]))

    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_wav), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav)],
        capture_output=True,
    )
    raw_wav.unlink(missing_ok=True)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError("Failed to normalize Sarvam WAV audio")
    scene_dir.joinpath(f"scene_{order_no:02d}.mp3").unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    _apply_condenser_mic_polish(out_wav, trim_long_gaps=True)
    return out_wav


def _synthesize_fish_audio_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    words_json: Path,
) -> Path:
    """Fish Audio S3-Pro instant multilingual Bangla cloning/TTS via api.fish.audio/v1/tts."""
    api_key = get_runtime_setting("FISH_API_KEY", settings.fish_api_key).strip()
    if not api_key:
        raise RuntimeError("FISH_API_KEY not configured")
    ref_id = get_runtime_setting("FISH_REFERENCE_ID", settings.fish_reference_id).strip()
    raw_mp3 = scene_dir / f"scene_{order_no:02d}_fish.mp3"
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"

    payload: dict[str, Any] = {"text": narration[:2400], "format": "mp3"}
    if ref_id:
        payload["reference_id"] = ref_id

    with httpx.Client(timeout=35.0) as client:
        resp = client.post(
            "https://api.fish.audio/v1/tts",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "model": "s3-pro",
            },
            json=payload,
        )
        resp.raise_for_status()
        raw_mp3.write_bytes(resp.content)

    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_mp3), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav)],
        capture_output=True,
    )
    raw_mp3.unlink(missing_ok=True)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError("Failed to normalize Fish Audio MP3")
    if words_json.exists():
        words_json.unlink()
    _apply_condenser_mic_polish(out_wav, trim_long_gaps=True)
    return out_wav


def _synthesize_cartesia_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    language: Literal["bn", "en"],
    words_json: Path,
) -> Path:
    """Cartesia Sonic ultra-fast natural Bengali/English synthesis (api.cartesia.ai/tts/bytes)."""
    api_key = get_runtime_setting("CARTESIA_API_KEY", settings.cartesia_api_key).strip()
    if not api_key:
        raise RuntimeError("CARTESIA_API_KEY not configured")
    voice_id = get_runtime_setting("CARTESIA_VOICE_ID", settings.cartesia_voice_id).strip() or "db6b0ed5-d5d3-463d-ae85-518a07d3c2b4"
    raw_wav = scene_dir / f"scene_{order_no:02d}_cartesia.wav"
    out_wav = scene_dir / f"scene_{order_no:02d}.wav"

    with httpx.Client(timeout=30.0) as client:
        for model_id in ("sonic-3.6", "sonic-2"):
            resp = client.post(
                "https://api.cartesia.ai/tts/bytes",
                headers={
                    "Cartesia-Version": "2026-08-14",
                    "X-API-Key": api_key,
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model_id": model_id,
                    "transcript": narration[:2400],
                    "voice": {"mode": "id", "id": voice_id},
                    "language": language,
                    "output_format": {
                        "container": "wav",
                        "encoding": "pcm_s16le",
                        "sample_rate": 44100,
                    },
                },
            )
            if resp.status_code < 400 and len(resp.content) > 2000:
                raw_wav.write_bytes(resp.content)
                break
        else:
            resp.raise_for_status()

    res = subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_wav), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(out_wav)],
        capture_output=True,
    )
    raw_wav.unlink(missing_ok=True)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError("Failed to normalize Cartesia WAV audio")
    scene_dir.joinpath(f"scene_{order_no:02d}.mp3").unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    _apply_condenser_mic_polish(out_wav, trim_long_gaps=True)
    return out_wav


def _synthesize_banglabox_scene(
    scene_dir: Path,
    order_no: int,
    narration: str,
    voice_override: str | None,
    words_json: Path,
) -> Path:
    """Single-scene local Bangladeshi Dhaka zero-shot cloning via Banglabox Chatterbox-Bangla."""
    from engine.local_bangla_cloner import synthesize_banglabox_batch

    out_wav = scene_dir / f"scene_{order_no:02d}.wav"
    synthesize_banglabox_batch(
        [{"id": order_no, "text": narration, "out_wav": str(out_wav)}],
        work_dir=scene_dir,
        voice_override=voice_override,
    )
    scene_dir.joinpath(f"scene_{order_no:02d}.mp3").unlink(missing_ok=True)
    if words_json.exists():
        words_json.unlink()
    _apply_condenser_mic_polish(out_wav, trim_long_gaps=False)
    return out_wav


def _split_master_wav_by_pauses(
    master_wav: Path,
    scenes: list[dict[str, Any]],
    scene_dir: Path,
) -> list[Path]:
    """Split a single continuous batch WAV into per-scene mastered WAVs aligned on natural <long pause> gaps."""
    total_dur = probe_duration_sec(master_wav)
    if len(scenes) == 1:
        out_wav = scene_dir / f"scene_{int(scenes[0]['order_no']):02d}.wav"
        shutil.copy2(master_wav, out_wav)
        _apply_condenser_mic_polish(out_wav, trim_long_gaps=True)
        return [out_wav]

    # Detect silence intervals inside master WAV
    det = subprocess.run(
        ["ffmpeg", "-i", str(master_wav), "-af", "silencedetect=noise=-42dB:d=0.35", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", det.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", det.stderr)]
    sil_mids: list[float] = []
    for idx, st in enumerate(starts):
        en = ends[idx] if idx < len(ends) else total_dur
        if 0.6 <= st < total_dur - 0.6:
            sil_mids.append(round((st + min(en, total_dur)) / 2.0, 3))

    weights = [max(4.0, float(len(re.sub(r"\s+", "", str(s["narration_text"]))))) for s in scenes]
    total_w = sum(weights)
    split_points: list[float] = [0.0]
    cum_w = 0.0
    for _sc, w in zip(scenes[:-1], weights[:-1], strict=False):
        cum_w += w
        target_t = (cum_w / total_w) * total_dur
        min_allowed = split_points[-1] + 1.4
        max_allowed = total_dur - 1.4
        best_mid = None
        best_dist = 999.0
        for mid in sil_mids:
            if min_allowed <= mid <= max_allowed:
                d = abs(mid - target_t)
                if d < best_dist and d <= max(1.6, total_dur / max(2, len(scenes)) * 0.55):
                    best_dist = d
                    best_mid = mid
        chosen = best_mid if best_mid is not None else min(max_allowed, max(min_allowed, target_t))
        split_points.append(round(chosen, 3))
    split_points.append(total_dur)

    out_paths: list[Path] = []
    for i, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        out_wav = scene_dir / f"scene_{order_no:02d}.wav"
        st_t = split_points[i]
        seg_dur = max(1.2, round(split_points[i + 1] - st_t, 3))
        res = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{st_t:.3f}",
                "-t",
                f"{seg_dur:.3f}",
                "-i",
                str(master_wav),
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ],
            capture_output=True,
        )
        if res.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size < 1000:
            raise RuntimeError(f"Failed splitting batch WAV at scene {order_no}")
        _apply_condenser_mic_polish(out_wav, trim_long_gaps=True)
        scene_dir.joinpath(f"scene_{order_no:02d}.mp3").unlink(missing_ok=True)
        words_json = scene_dir / f"scene_{order_no:02d}_words.json"
        if words_json.exists():
            words_json.unlink()
        out_paths.append(out_wav)
    return out_paths


def synthesize_scene_audio(
    script_id: int,
    scene: dict[str, Any],
    language: Literal["bn", "en"],
    tts_provider: Literal["auto", "edge", "gemini", "elevenlabs"] | None = None,
    voice_override: str | None = None,
    locked_provider: str | None = None,
    voice_realism_tier: str | None = None,
) -> dict[str, Any]:
    """Generate emotion-aware fluent human audio for one scene and update SQLite."""
    provider = tts_provider or get_runtime_setting(
        "DEFAULT_TTS_PROVIDER", settings.default_tts_provider
    )
    realism_tier = (
        voice_realism_tier
        or get_runtime_setting("VOICE_REALISM_TIER", settings.voice_realism_tier)
        or "gemini_studio_v2"
    ).strip()
    order_no = int(scene["order_no"])
    emotion = str(scene.get("emotion") or "neutral")
    scene_dir = settings.out_dir / "audio" / f"script_{script_id}"
    scene_dir.mkdir(parents=True, exist_ok=True)

    words_json = scene_dir / f"scene_{order_no:02d}_words.json"
    narration = str(scene["narration_text"]).strip()
    has_el = bool(get_runtime_setting("ELEVENLABS_API_KEY", "").strip())
    has_sarvam = bool(get_runtime_setting("SARVAM_API_KEY", settings.sarvam_api_key).strip())
    has_fish = bool(get_runtime_setting("FISH_API_KEY", settings.fish_api_key).strip())
    has_cartesia = bool(get_runtime_setting("CARTESIA_API_KEY", settings.cartesia_api_key).strip())

    if locked_provider in {"edge", "edge_fallback"} or realism_tier == "fast_edge":
        provider = "edge"

    from engine.local_bangla_cloner import is_banglabox_available

    wants_elevenlabs = (
        provider == "elevenlabs"
        or (provider == "auto" and has_el and realism_tier == "full_elevenlabs_v3" and locked_provider in (None, "elevenlabs"))
        or (provider == "auto" and has_el and realism_tier == "hybrid_elevenlabs_hook" and order_no == 1 and locked_provider in (None, "elevenlabs"))
    )
    wants_fish = (
        provider == "auto"
        and has_fish
        and realism_tier == "fish_audio_s3"
        and locked_provider in (None, "fish")
    )
    wants_cartesia = (
        provider == "auto"
        and has_cartesia
        and realism_tier == "cartesia_sonic"
        and locked_provider in (None, "cartesia")
    )
    wants_sarvam = (
        provider == "auto"
        and has_sarvam
        and realism_tier == "sarvam_bulbul"
        and locked_provider in (None, "sarvam")
    )
    wants_banglabox = (
        provider in {"auto", "gemini"}
        and language == "bn"
        and realism_tier == "banglabox_local"
        and is_banglabox_available()
        and locked_provider in (None, "banglabox_local")
    )

    if wants_elevenlabs:
        try:
            audio_path = _synthesize_elevenlabs_scene(scene_dir, order_no, narration, words_json)
            provider_used = "elevenlabs"
        except Exception:
            audio_path = None  # type: ignore[assignment]
            provider_used = ""
    elif wants_fish:
        try:
            audio_path = _synthesize_fish_audio_scene(scene_dir, order_no, narration, words_json)
            provider_used = "fish"
        except Exception:
            audio_path = None  # type: ignore[assignment]
            provider_used = ""
    elif wants_cartesia:
        try:
            audio_path = _synthesize_cartesia_scene(scene_dir, order_no, narration, language, words_json)
            provider_used = "cartesia"
        except Exception:
            audio_path = None  # type: ignore[assignment]
            provider_used = ""
    elif wants_sarvam:
        try:
            audio_path = _synthesize_sarvam_scene(scene_dir, order_no, narration, language, words_json)
            provider_used = "sarvam"
        except Exception:
            audio_path = None  # type: ignore[assignment]
            provider_used = ""
    elif wants_banglabox:
        try:
            audio_path = _synthesize_banglabox_scene(scene_dir, order_no, narration, voice_override, words_json)
            provider_used = "banglabox_local"
        except Exception:
            audio_path = None  # type: ignore[assignment]
            provider_used = ""
    else:
        audio_path = None  # type: ignore[assignment]
        provider_used = ""

    if audio_path is not None:
        pass
    elif provider == "edge":
        try:
            edge_voice = voice_override if (voice_override and voice_override.endswith("Neural")) else None
            audio_path = _synthesize_edge_scene(
                scene_dir, order_no, narration, language, edge_voice, words_json, emotion=emotion
            )
            provider_used = "edge_fallback" if locked_provider == "edge_fallback" else "edge"
        except Exception:
            audio_path, provider_used = _synthesize_fast_fallback(
                scene_dir, order_no, narration, language, None, words_json, emotion=emotion
            )
    else:
        # Lock to the probed provider when specified, otherwise cascade cleanly
        try_g38 = (locked_provider in (None, "gemini")) and ai_router.has_gemini() and not ai_router.is_tts_rate_limited()
        if try_g38:
            try:
                audio_path = _synthesize_gemini_scene(
                    scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                )
                provider_used = "gemini"
            except Exception:
                audio_path = None  # type: ignore[assignment]

        try_g31 = (locked_provider in (None, "gemini_31")) and audio_path is None and ai_router.has_gemini() and not ai_router.is_tts31_rate_limited()
        if try_g31:
            try:
                audio_path = _synthesize_gemini_31_scene(
                    scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                )
                provider_used = "gemini_31"
            except Exception:
                audio_path = None  # type: ignore[assignment]

        if audio_path is None:
            if (locked_provider in (None, "gemini_live")) and ai_router.has_gemini():
                try:
                    audio_path = _synthesize_gemini_live_scene(
                        scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                    )
                    provider_used = "gemini_live"
                except Exception:
                    audio_path, provider_used = _synthesize_fast_fallback(
                        scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                    )
            else:
                audio_path, provider_used = _synthesize_fast_fallback(
                    scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
                )

    # Only apply FFmpeg tempo/pitch DSP on synthetic fallback engines; keep Gemini native acting untouched
    if emotion != "neutral" and provider_used in {"edge", "edge_fallback", "google_tts"}:
        _apply_emotion_dsp(audio_path, emotion)

    raw_duration = probe_duration_sec(audio_path)
    # Guard against Gemini TTS duplicate-take, prompt-echo or hallucination bloat
    word_count = max(4, len(re.findall(r"\S+", narration)))
    max_expected_dur = max(6.8, word_count * 0.48)
    if provider_used == "gemini" and raw_duration > max_expected_dur:
        best_wav = audio_path.with_suffix(".best.wav")
        shutil.copy2(audio_path, best_wav)
        best_dur = raw_duration
        for _retry_round in range(2):
            try:
                if ai_router.has_gemini() and not ai_router.is_tts_rate_limited():
                    retry_path = _synthesize_gemini_scene(
                        scene_dir, order_no, narration, language, voice_override, words_json, emotion="neutral"
                    )
                    if retry_path.exists():
                        retry_dur = probe_duration_sec(retry_path)
                        if 1.8 <= retry_dur < best_dur:
                            shutil.copy2(retry_path, best_wav)
                            best_dur = retry_dur
                            if best_dur <= max_expected_dur:
                                break
            except Exception:
                break
        if best_wav.exists():
            os.replace(best_wav, audio_path)
            raw_duration = best_dur
    elif provider_used in {"gemini_31", "gemini_live"} and raw_duration > max(7.2, word_count * 0.52):
        # Retry once cleanly; if Live/3.1 still echoes or duplicates audio, fall back to deterministic Edge-TTS
        backup_wav = audio_path.with_suffix(".once.wav")
        shutil.copy2(audio_path, backup_wav)
        retry_ok = False
        try:
            if provider_used == "gemini_31" and not ai_router.is_tts31_rate_limited():
                retry_path = _synthesize_gemini_31_scene(
                    scene_dir, order_no, narration, language, voice_override, words_json, emotion="neutral"
                )
                if retry_path.exists() and 1.8 <= probe_duration_sec(retry_path) <= max(7.2, word_count * 0.52):
                    audio_path = retry_path
                    raw_duration = probe_duration_sec(retry_path)
                    retry_ok = True
        except Exception:
            retry_ok = False
        if not retry_ok:
            backup_wav.unlink(missing_ok=True)
            audio_path, provider_used = _synthesize_fast_fallback(
                scene_dir, order_no, narration, language, voice_override, words_json, emotion=emotion
            )
            if emotion != "neutral":
                _apply_emotion_dsp(audio_path, emotion)
            raw_duration = probe_duration_sec(audio_path)
        else:
            backup_wav.unlink(missing_ok=True)

    # Apply SM7B mastering on Edge/Google fallback MP3 converted to crisp WAV too
    if audio_path.suffix.lower() == ".wav":
        _apply_condenser_mic_polish(audio_path, trim_long_gaps=False)
        raw_duration = probe_duration_sec(audio_path)

    # Gently tighten sluggish syllables (<2.35 wps single takes) with pitch-preserving tempo normalization
    raw_duration = _tighten_sluggish_speech(audio_path, word_count)

    scene_duration = round(max(2.2, raw_duration + 0.18), 2)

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
    tts_provider: Literal["auto", "edge", "gemini"] | None = None,
    voice_override: str | None = None,
    only_missing: bool = False,
    progress_cb: Callable[[int, int, str], None] | None = None,
    voice_realism_tier: str | None = None,
) -> list[dict[str, Any]]:
    """Synthesize TTS for all scenes (1-call unified batch Gemini studio session when active, 7x fewer API calls)."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    language: Literal["bn", "en"] = "en" if script["language"] == "en" else "bn"
    eff_provider = tts_provider or get_runtime_setting("DEFAULT_TTS_PROVIDER", settings.default_tts_provider)
    realism_tier = (
        voice_realism_tier
        or get_runtime_setting("VOICE_REALISM_TIER", settings.voice_realism_tier)
        or "gemini_studio_v2"
    ).strip()
    continuity_mode = (
        get_runtime_setting("VOICE_CONTINUITY_MODE", settings.voice_continuity_mode) or "batch_unified"
    ).strip()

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

    # In hybrid_elevenlabs_hook with ELEVENLABS_API_KEY, synthesize Scene 1 hook individually, then batch-unify body scenes
    batch_candidates = list(pending)
    if (
        realism_tier == "hybrid_elevenlabs_hook"
        and get_runtime_setting("ELEVENLABS_API_KEY", "").strip()
        and pending
        and int(pending[0]["order_no"]) == 1
    ):
        hook_res = synthesize_scene_audio(
            script_id,
            pending[0],
            language,
            eff_provider,
            voice_override,
            voice_realism_tier=realism_tier,
        )
        results_by_order[1] = hook_res
        completed_count += 1
        if progress_cb:
            progress_cb(
                completed_count,
                total_scenes,
                f"Voice {completed_count}/{total_scenes} ({hook_res.get('provider_used', 'tts')})",
            )
        batch_candidates = pending[1:]

    # 1-Call Batch Unified Gemini 3.8 Studio Narration (7x quota efficiency + zero inter-scene voice shift)
    used_batch = False
    if (
        continuity_mode == "batch_unified"
        and realism_tier in {"gemini_studio_v2", "hybrid_elevenlabs_hook"}
        and eff_provider in {"auto", "gemini"}
        and len(batch_candidates) >= 2
        and ai_router.has_gemini()
        and not ai_router.is_tts_rate_limited()
    ):
        scene_dir = settings.out_dir / "audio" / f"script_{script_id}"
        scene_dir.mkdir(parents=True, exist_ok=True)
        master_wav = scene_dir / "_batch_master.wav"
        runtime_voice = get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
        active_voice = (voice_override or runtime_voice or "voice_s96wfse3hn7k").strip()
        segs: list[tuple[str, str]] = []
        for sc in batch_candidates:
            emo = str(sc.get("emotion") or "neutral")
            prof = EMOTION_PROFILES.get(emo, EMOTION_PROFILES["neutral"])
            spoken = _humanize_gemini_text(str(sc["narration_text"]).strip(), language=language, emotion=emo)
            segs.append((spoken, str(prof["gemini_style"])))
        try:
            ai_router.gemini_tts_segments(segs, master_wav, voice=active_voice)
            if has_hf_chirp_artifact(master_wav):
                # Re-try once cleanly if Gemini batch TTS emitted ultrasonic chirp noise
                ai_router.gemini_tts_segments(segs, master_wav, voice=active_voice)
            split_wavs = _split_master_wav_by_pauses(master_wav, batch_candidates, scene_dir)
            for sc, sp_wav in zip(batch_candidates, split_wavs, strict=True):
                if active_voice.startswith("voice_"):
                    _apply_condenser_mic_polish(sp_wav, vocal_mode="bold_anchor")
                raw_dur = probe_duration_sec(sp_wav)
                sc_dur = round(max(2.2, raw_dur + 0.18), 2)
                sqlite_store.execute(
                    "UPDATE scenes SET duration_sec = ?, audio_path = ? WHERE id = ?",
                    (sc_dur, str(sp_wav), int(sc["id"])),
                )
                ord_no = int(sc["order_no"])
                results_by_order[ord_no] = {
                    "scene_id": int(sc["id"]),
                    "order_no": ord_no,
                    "audio_path": str(sp_wav),
                    "audio_duration": raw_dur,
                    "scene_duration": sc_dur,
                    "provider_used": "gemini_batch",
                    "words_json": "",
                }
                completed_count += 1
            master_wav.unlink(missing_ok=True)
            if progress_cb:
                progress_cb(completed_count, total_scenes, f"Voice {completed_count}/{total_scenes} (gemini_batch)")
            used_batch = True
        except Exception:
            master_wav.unlink(missing_ok=True)

    # Local Banglabox Chatterbox-Bangla Batch Cloning (Desi Bangladeshi zero-shot cloning — $0 & never sounds robotic)
    from engine.local_bangla_cloner import is_banglabox_available, synthesize_banglabox_batch

    wants_local_clone_batch = (
        not used_batch
        and len(batch_candidates) >= 1
        and language == "bn"
        and eff_provider in {"auto", "gemini"}
        and is_banglabox_available()
        and (
            realism_tier == "banglabox_local"
            or (
                realism_tier in {"gemini_studio_v2", "hybrid_elevenlabs_hook"}
                and (not ai_router.has_gemini() or ai_router.is_tts_rate_limited())
            )
        )
    )
    if wants_local_clone_batch:
        scene_dir = settings.out_dir / "audio" / f"script_{script_id}"
        scene_dir.mkdir(parents=True, exist_ok=True)
        batch_spec = []
        for sc in batch_candidates:
            ord_no = int(sc["order_no"])
            batch_spec.append(
                {
                    "id": int(sc["id"]),
                    "text": _humanize_gemini_text(str(sc["narration_text"]).strip(), language=language),
                    "out_wav": str(scene_dir / f"scene_{ord_no:02d}.wav"),
                }
            )
        try:
            def _bb_progress(done_n: int, tot_n: int, lbl: str) -> None:
                if progress_cb:
                    scaled = int(round((done_n / max(1, tot_n)) * len(batch_spec)))
                    progress_cb(min(total_scenes, completed_count + scaled), total_scenes, lbl)

            try:
                out_wavs = synthesize_banglabox_batch(
                    batch_spec,
                    work_dir=scene_dir,
                    voice_override=voice_override,
                    progress_cb=_bb_progress,
                )
            except TypeError:
                out_wavs = synthesize_banglabox_batch(
                    batch_spec,
                    work_dir=scene_dir,
                    voice_override=voice_override,
                )
            for sc, sp_wav in zip(batch_candidates, out_wavs, strict=True):
                _apply_condenser_mic_polish(sp_wav, trim_long_gaps=False)
                raw_dur = probe_duration_sec(sp_wav)
                sc_dur = round(max(2.2, raw_dur + 0.18), 2)
                sqlite_store.execute(
                    "UPDATE scenes SET duration_sec = ?, audio_path = ? WHERE id = ?",
                    (sc_dur, str(sp_wav), int(sc["id"])),
                )
                ord_no = int(sc["order_no"])
                scene_dir.joinpath(f"scene_{ord_no:02d}.mp3").unlink(missing_ok=True)
                wj = scene_dir / f"scene_{ord_no:02d}_words.json"
                if wj.exists():
                    wj.unlink()
                results_by_order[ord_no] = {
                    "scene_id": int(sc["id"]),
                    "order_no": ord_no,
                    "audio_path": str(sp_wav),
                    "audio_duration": raw_dur,
                    "scene_duration": sc_dur,
                    "provider_used": "banglabox_local",
                    "words_json": "",
                }
                completed_count += 1
            if progress_cb:
                progress_cb(completed_count, total_scenes, f"Voice {completed_count}/{total_scenes} (banglabox_local)")
            used_batch = True
        except Exception:
            pass

    if not used_batch and batch_candidates:
        first = batch_candidates[0]
        extra_tier_kw = {"voice_realism_tier": voice_realism_tier} if voice_realism_tier is not None else {}
        first_res = synthesize_scene_audio(
            script_id, first, language, tts_provider, voice_override, **extra_tier_kw
        )
        results_by_order[int(first["order_no"])] = first_res
        locked_prov = str(first_res.get("provider_used") or "")
        completed_count += 1
        if progress_cb:
            progress_cb(
                completed_count,
                total_scenes,
                f"Voice {completed_count}/{total_scenes} ({locked_prov or 'tts'})",
            )
        rest = batch_candidates[1:]
        drift_detected = False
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
                        locked_prov or None,
                        **extra_tier_kw,
                    ): int(s["order_no"])
                    for s in rest
                }
                for fut in concurrent.futures.as_completed(futs):
                    ord_no = futs[fut]
                    r_item = fut.result()
                    results_by_order[ord_no] = r_item
                    if locked_prov and r_item.get("provider_used") != locked_prov:
                        drift_detected = True
                    completed_count += 1
                    if progress_cb:
                        progress_cb(
                            completed_count,
                            total_scenes,
                            f"Voice {completed_count}/{total_scenes} ({r_item.get('provider_used', 'tts')})",
                        )
        # If Gemini rate-limited mid-video, unify all scenes onto Edge-TTS so voice NEVER changes mid-Reel
        if drift_detected and tts_provider != "edge":
            for s in batch_candidates:
                ord_no = int(s["order_no"])
                results_by_order[ord_no] = synthesize_scene_audio(
                    script_id, s, language, "edge", voice_override, "edge", **extra_tier_kw
                )

    return [results_by_order[int(s["order_no"])] for s in scenes]
