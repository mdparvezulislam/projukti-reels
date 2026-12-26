"""Content-based auto-generating VFX asset engine: Noto Animated Emoji GIFs, 28+ Studio SFX WAVs & Mood BGM.

Ensures a fresh GitHub clone (with heavy GIF/WAV binaries excluded by .gitignore) stays
100% functional by auto-fetching animated emojis and synthesizing crisp stereo studio SFX
on demand, caching every asset locally for zero-latency reuse across future Reels.
"""

from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path
from typing import Any

import httpx

from core.config import settings

EMOJI_DIR = settings.assets_dir / "vfx" / "emoji"
SFX_DIR = settings.assets_dir / "sfx"
BGM_DIR = settings.assets_dir / "bgm"
_MISS_CACHE_PATH = EMOJI_DIR / "_missing.json"
_LOCK = threading.Lock()
_MISS_SET: set[str] | None = None

# Known Unicode codepoints mapped cleanly for fast lookup (any unknown emoji still resolves via ord())
EMOJI_CODEPOINTS: dict[str, str] = {
    "🔥": "1f525", "😱": "1f631", "🚀": "1f680", "⚡": "26a1", "🤯": "1f92f",
    "💡": "1f4a1", "⚠️": "26a0", "✅": "2705", "📈": "1f4c8", "📊": "1f4ca",
    "📉": "1f4c9", "🧠": "1f9e0", "🤖": "1f916", "🌍": "1f30d", "🌌": "1f6f8",
    "👶": "1f476", "✍️": "270d", "🔍": "1f50d", "🔑": "1f511", "📝": "1f4dd",
    "📚": "1f4da", "📌": "1f4cc", "🛑": "1f6d1", "❓": "2753", "💪": "1f4aa",
    "🎬": "1f3ac", "🔔": "1f514", "🔗": "1f517",
    "🛸": "1f6f8", "💬": "1f4ac", "🎉": "1f389", "🥳": "1f973", "⏳": "23f3",
    "⏰": "23f0", "👀": "1f440", "🎯": "1f3af", "✨": "2728", "🌟": "1f31f",
    "⭐": "2b50", "🌕": "1f31f", "💻": "1f4bb", "🛡️": "1f512", "🔒": "1f512",
    "🧪": "1f4a1", "📱": "1f525", "🔋": "1f50b", "🔌": "1f50c", "⚖️": "1f914",
    "🤔": "1f914", "🧩": "2699", "⚙️": "2699", "🛠️": "1f6e0", "💎": "1f48e",
    "🧭": "1f3af", "⚔️": "1f4a5", "💥": "1f4a5", "💣": "1f4a3", "🔄": "2699",
    "💰": "1f4b8", "💸": "1f4b8", "🚨": "1f6a8", "❌": "274c", "🏆": "1f3c6",
    "😎": "1f60e", "😲": "1f632", "🤩": "1f929", "🙌": "1f64c", "👏": "1f44f",
    "👍": "1f44d", "👎": "1f44e", "🌩️": "1f329", "🌊": "1f30a", "🎓": "1f393",
}

# 28 crisp copyright-free stereo 44.1kHz studio SFX recipes synthesized via FFmpeg lavfi
SFX_SPECS: dict[str, tuple[str, float, list[str]]] = {
    # cue_key: (filename, default_volume, ffmpeg_input_and_filter_args)
    "pop": ("pop_reveal.wav", 0.08, ["-f", "lavfi", "-i", "sine=frequency=520:duration=0.11", "-af", "asetrate=44100*1.15,aresample=44100,afade=t=in:st=0:d=0.005,afade=t=out:st=0.03:d=0.06,volume=0.55"]),
    "tick": ("pulse_tick.wav", 0.08, ["-f", "lavfi", "-i", "sine=frequency=880:duration=0.06", "-af", "afade=t=in:st=0:d=0.002,afade=t=out:st=0.015:d=0.045,volume=0.35"]),
    "chime": ("chime_milestone.wav", 0.14, ["-f", "lavfi", "-i", "sine=frequency=880:duration=0.45", "-f", "lavfi", "-i", "sine=frequency=1318.5:duration=0.45", "-filter_complex", "[0:a]afade=t=out:st=0.06:d=0.39[a0];[1:a]adelay=70|70,afade=t=out:st=0.08:d=0.37[a1];[a0][a1]amix=inputs=2:normalize=0,volume=0.34"]),
    "woosh": ("woosh_soft.wav", 0.11, ["-f", "lavfi", "-i", "anoisesrc=color=pink:duration=0.38:amplitude=0.4", "-af", "bandpass=f=900:width_type=h:w=1100,afade=t=in:st=0:d=0.10,afade=t=out:st=0.16:d=0.22,volume=0.52"]),
    "whoosh": ("whoosh_transition.wav", 0.14, ["-f", "lavfi", "-i", "anoisesrc=color=pink:duration=0.34:amplitude=0.45", "-af", "bandpass=f=1200:width_type=h:w=1400,afade=t=in:st=0:d=0.07,afade=t=out:st=0.12:d=0.22,volume=0.60"]),
    "boom": ("boom_impact.wav", 0.16, ["-f", "lavfi", "-i", "sine=frequency=110:duration=0.45", "-af", "asetrate=44100*0.65,aresample=44100,afade=t=in:st=0:d=0.008,afade=t=out:st=0.14:d=0.52,volume=0.85,bass=g=8:f=60"]),
    "riser": ("riser_sweep.wav", 0.09, ["-f", "lavfi", "-i", "anoisesrc=color=pink:duration=0.95:amplitude=0.4", "-af", "bandpass=f=600:width_type=h:w=900,highpass=f=220,afade=t=in:st=0:d=0.80:curve=exp,afade=t=out:st=0.85:d=0.10,volume=0.65"]),
    "glitch": ("glitch_zap.wav", 0.10, ["-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.18:amplitude=0.45", "-af", "acrusher=bits=4:mix=0.75,highpass=f=900,lowpass=f=5200,afade=t=in:st=0:d=0.005,afade=t=out:st=0.09:d=0.09,volume=0.55"]),
    "shutter": ("shutter_click.wav", 0.09, ["-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.075:amplitude=0.55", "-af", "bandpass=f=2600:width_type=h:w=1800,afade=t=in:st=0:d=0.002,afade=t=out:st=0.025:d=0.05,volume=0.65"]),
    "ding": ("ding_notify.wav", 0.11, ["-f", "lavfi", "-i", "sine=frequency=1318.5:duration=0.38", "-af", "afade=t=in:st=0:d=0.005,afade=t=out:st=0.05:d=0.33,volume=0.42"]),
    "sparkle": ("sparkle_chime.wav", 0.13, ["-f", "lavfi", "-i", "sine=frequency=1046.5:duration=0.50", "-f", "lavfi", "-i", "sine=frequency=1567.98:duration=0.50", "-f", "lavfi", "-i", "sine=frequency=2093:duration=0.50", "-filter_complex", "[0:a]adelay=0|0,afade=t=out:st=0.08:d=0.42[a0];[1:a]adelay=60|60,afade=t=out:st=0.10:d=0.40[a1];[2:a]adelay=120|120,afade=t=out:st=0.12:d=0.38[a2];[a0][a1][a2]amix=inputs=3:normalize=0,volume=0.30"]),
    "drop": ("bass_drop.wav", 0.15, ["-f", "lavfi", "-i", "sine=frequency=160:duration=0.65", "-af", "asetrate=44100*0.42,aresample=44100,afade=t=in:st=0:d=0.01,afade=t=out:st=0.18:d=1.2,bass=g=10:f=55,volume=0.78"]),
    "thump": ("sub_thump.wav", 0.14, ["-f", "lavfi", "-i", "anoisesrc=color=brown:duration=0.45:amplitude=0.5", "-af", "lowpass=f=380,afade=t=in:st=0:d=0.05,afade=t=out:st=0.22:d=0.23,volume=0.80"]),
    "ping": ("alert_ping.wav", 0.10, ["-f", "lavfi", "-i", "sine=frequency=523.25:duration=0.22", "-f", "lavfi", "-i", "sine=frequency=783.99:duration=0.28", "-filter_complex", "[0:a]afade=t=out:st=0.05:d=0.17[a0];[1:a]adelay=90|90,afade=t=out:st=0.06:d=0.22[a1];[a0][a1]amix=inputs=2:normalize=0,volume=0.35"]),
    "level_up": ("level_up.wav", 0.12, ["-f", "lavfi", "-i", "sine=frequency=659.25:duration=0.18", "-f", "lavfi", "-i", "sine=frequency=987.77:duration=0.24", "-f", "lavfi", "-i", "sine=frequency=1318.5:duration=0.34", "-filter_complex", "[0:a]afade=t=out:st=0.04:d=0.14[a0];[1:a]adelay=65|65,afade=t=out:st=0.05:d=0.19[a1];[2:a]adelay=130|130,afade=t=out:st=0.06:d=0.28[a2];[a0][a1][a2]amix=inputs=3:normalize=0,volume=0.30"]),
    "whip": ("whip_fast.wav", 0.11, ["-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.28:amplitude=0.45", "-af", "bandpass=f=1800:width_type=h:w=1400,afade=t=in:st=0:d=0.02,afade=t=out:st=0.10:d=0.18,volume=0.55"]),
    "error": ("error_buzz.wav", 0.09, ["-f", "lavfi", "-i", "sine=frequency=240:duration=0.22", "-af", "asetrate=44100*0.55,aresample=44100,afade=t=in:st=0:d=0.005,afade=t=out:st=0.08:d=0.30,volume=0.55"]),
    "click": ("ui_click.wav", 0.08, ["-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.045:amplitude=0.60", "-af", "highpass=f=2200,lowpass=f=6800,afade=t=out:st=0.015:d=0.03,volume=0.48"]),
    # 10 NEW Content-Based Auto-Generated Studio SFX
    "typing": ("key_typing.wav", 0.09, ["-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.032:amplitude=0.55", "-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.032:amplitude=0.55", "-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.032:amplitude=0.55", "-filter_complex", "[0:a]highpass=f=1800,adelay=0|0[a0];[1:a]highpass=f=2200,adelay=95|95[a1];[2:a]highpass=f=2000,adelay=185|185[a2];[a0][a1][a2]amix=inputs=3:normalize=0,volume=0.45"]),
    "coin_drop": ("coin_drop.wav", 0.11, ["-f", "lavfi", "-i", "sine=frequency=1975.5:duration=0.16", "-f", "lavfi", "-i", "sine=frequency=2637.0:duration=0.28", "-filter_complex", "[0:a]afade=t=out:st=0.03:d=0.13[a0];[1:a]adelay=75|75,afade=t=out:st=0.05:d=0.23[a1];[a0][a1]amix=inputs=2:normalize=0,volume=0.32"]),
    "space_whoosh": ("space_whoosh.wav", 0.12, ["-f", "lavfi", "-i", "anoisesrc=color=brown:duration=0.72:amplitude=0.5", "-af", "bandpass=f=420:width_type=h:w=520,afade=t=in:st=0:d=0.26,afade=t=out:st=0.35:d=0.37,volume=0.58"]),
    "data_beep": ("data_beep.wav", 0.08, ["-f", "lavfi", "-i", "sine=frequency=1480:duration=0.055", "-f", "lavfi", "-i", "sine=frequency=1864:duration=0.055", "-filter_complex", "[0:a]afade=t=out:st=0.02:d=0.035[a0];[1:a]adelay=65|65,afade=t=out:st=0.02:d=0.035[a1];[a0][a1]amix=inputs=2:normalize=0,volume=0.32"]),
    "heartbeat": ("heartbeat_pulse.wav", 0.13, ["-f", "lavfi", "-i", "sine=frequency=72:duration=0.14", "-f", "lavfi", "-i", "sine=frequency=62:duration=0.16", "-filter_complex", "[0:a]afade=t=out:st=0.04:d=0.10[a0];[1:a]adelay=210|210,afade=t=out:st=0.04:d=0.12[a1];[a0][a1]amix=inputs=2:normalize=0,bass=g=8:f=60,volume=0.82"]),
    "electric_spark": ("electric_spark.wav", 0.10, ["-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.14:amplitude=0.5", "-af", "acrusher=bits=3:mix=0.85,highpass=f=2400,afade=t=out:st=0.04:d=0.10,volume=0.42"]),
    "bell_soft": ("bell_soft.wav", 0.11, ["-f", "lavfi", "-i", "sine=frequency=783.99:duration=0.65", "-f", "lavfi", "-i", "sine=frequency=1567.98:duration=0.45", "-filter_complex", "[0:a]afade=t=out:st=0.08:d=0.57[a0];[1:a]afade=t=out:st=0.05:d=0.40,volume=0.35[a1];[a0][a1]amix=inputs=2:normalize=0,volume=0.34"]),
    "camera_flash": ("camera_flash.wav", 0.10, ["-f", "lavfi", "-i", "anoisesrc=color=white:duration=0.22:amplitude=0.5", "-af", "bandpass=f=3200:width_type=h:w=2200,afade=t=in:st=0:d=0.004,afade=t=out:st=0.04:d=0.18,volume=0.52"]),
    "page_flip": ("page_flip.wav", 0.09, ["-f", "lavfi", "-i", "anoisesrc=color=pink:duration=0.19:amplitude=0.42", "-af", "highpass=f=1100,lowpass=f=4800,afade=t=in:st=0:d=0.03,afade=t=out:st=0.07:d=0.12,volume=0.48"]),
    "crowd_cheer": ("soft_swell.wav", 0.09, ["-f", "lavfi", "-i", "anoisesrc=color=pink:duration=0.65:amplitude=0.35", "-af", "bandpass=f=1050:width_type=h:w=900,afade=t=in:st=0:d=0.22,afade=t=out:st=0.32:d=0.33,volume=0.42"]),
}

_SEMANTIC_SFX_ALIASES: dict[str, str] = {
    "keyboard": "typing",
    "code": "typing",
    "cash": "coin_drop",
    "money": "coin_drop",
    "price": "coin_drop",
    "rocket": "space_whoosh",
    "space": "space_whoosh",
    "moon": "space_whoosh",
    "ai": "data_beep",
    "tech": "data_beep",
    "scan": "data_beep",
    "tension": "heartbeat",
    "warning": "heartbeat",
    "shock": "boom",
    "zap": "electric_spark",
    "energy": "electric_spark",
    "school": "bell_soft",
    "holiday": "bell_soft",
    "photo": "camera_flash",
    "news": "page_flip",
    "celebrate": "crowd_cheer",
    "explosion": "boom",
    "missile": "space_whoosh",
    "siren": "heartbeat",
    "radar": "data_beep",
    "map_zoom": "whoosh",
    "flag_pop": "pop",
}


def _load_miss_cache() -> set[str]:
    global _MISS_SET
    if _MISS_SET is not None:
        return _MISS_SET
    try:
        if _MISS_CACHE_PATH.exists():
            data = json.loads(_MISS_CACHE_PATH.read_text(encoding="utf-8"))
            _MISS_SET = set(str(x) for x in data if x)
            return _MISS_SET
    except Exception:
        pass
    _MISS_SET = set()
    return _MISS_SET


def _save_miss_cache(misses: set[str]) -> None:
    try:
        EMOJI_DIR.mkdir(parents=True, exist_ok=True)
        _MISS_CACHE_PATH.write_text(json.dumps(sorted(misses)), encoding="utf-8")
    except Exception:
        pass


def emoji_to_codepoint(em: str) -> str:
    """Convert any emoji glyph to a normalized Noto hex codepoint slug (e.g. '🔥' -> '1f525')."""
    s = (em or "").strip()
    if s in EMOJI_CODEPOINTS:
        return EMOJI_CODEPOINTS[s]
    cps = [f"{ord(ch):x}" for ch in s if ord(ch) not in (0xFE0F, 0xFE0E, 0x200D)]
    return "_".join(cps[:2]) if cps else "1f525"


def ensure_noto_emoji_gif(
    emoji_char: str,
    fallback_cp: str = "1f525",
    allow_download: bool = True,
) -> str:
    """Return local path to a cached Google Noto Animated Emoji GIF, auto-downloading on demand."""
    EMOJI_DIR.mkdir(parents=True, exist_ok=True)
    cp = emoji_to_codepoint(emoji_char)
    cand = EMOJI_DIR / f"{cp}.gif"
    if cand.exists() and cand.stat().st_size > 2000:
        return str(cand)

    if allow_download and cp and cp != fallback_cp:
        with _LOCK:
            misses = _load_miss_cache()
            if cp not in misses:
                url = f"https://fonts.gstatic.com/s/e/notoemoji/latest/{cp}/512.gif"
                try:
                    with httpx.Client(timeout=6.0, follow_redirects=True) as client:
                        resp = client.get(url, headers={"User-Agent": "ProjuktiReels/1.0"})
                    if resp.status_code == 200 and len(resp.content) > 2000 and resp.content[:3] == b"GIF":
                        cand.write_bytes(resp.content)
                        return str(cand)
                    misses.add(cp)
                    _save_miss_cache(misses)
                except Exception:
                    pass

    fb = EMOJI_DIR / f"{fallback_cp}.gif"
    if fb.exists() and fb.stat().st_size > 2000:
        return str(fb)
    any_cached = sorted(p for p in EMOJI_DIR.glob("*.gif") if p.stat().st_size > 2000)
    return str(any_cached[0]) if any_cached else ""


def resolve_content_sfx_key(topic_text: str, mode: str, fallback: str = "pop") -> str:
    """Pick a topic- & mode-matched SFX cue key from the 28-cue auto-synthesized library."""
    low = (topic_text or "").lower()
    if any(k in low for k in ("code", "coding", "cli", "terminal", "git", "python", "api", "কোড", "প্রোগ্রাম")):
        return "typing"
    if any(k in low for k in ("$", "৳", "price", "money", "funding", "salary", "দাম", "টাকা", "কোটি", "ফান্ড")):
        return "coin_drop"
    if any(k in low for k in ("rocket", "starship", "spacex", "nasa", "moon", "supermoon", "mars", "মহাকাশ", "চাঁদ", "রকেট")):
        return "space_whoosh"
    if any(k in low for k in ("ai", "gemini", "gpt", "claude", "llm", "robot", "chip", "এআই", "রোবট", "চিপ")):
        return "data_beep"
    if any(k in low for k in ("hack", "breach", "danger", "warning", "suspend", "ban", "হ্যাক", "ঝুঁকি", "সতর্ক")):
        return "heartbeat"
    if any(k in low for k in ("electric", "battery", "volt", "charge", "spark", "ব্যাটারি", "চার্জ")):
        return "electric_spark"
    if any(k in low for k in ("school", "college", "holiday", "notice", "স্কুল", "কলেজ", "ছুটি", "মাদ্রাসা")):
        return "bell_soft"
    if mode == "cinema_fullbleed":
        return "camera_flash"
    if mode == "story_timeline":
        return "page_flip"
    if mode == "follow_cta":
        return "crowd_cheer"
    return fallback


def ensure_sfx_wav(cue_key: str) -> tuple[Path | None, float]:
    """Return (wav_path, default_volume) for any cue key, auto-synthesizing via FFmpeg if missing."""
    norm = (cue_key or "").strip().lower()
    if norm not in SFX_SPECS:
        norm = _SEMANTIC_SFX_ALIASES.get(norm, "pop")
    filename, vol, ff_args = SFX_SPECS[norm]
    out_wav = SFX_DIR / filename
    if out_wav.exists() and out_wav.stat().st_size > 1000:
        return out_wav, vol
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        if out_wav.exists() and out_wav.stat().st_size > 1000:
            return out_wav, vol
        cmd = ["ffmpeg", "-y", "-loglevel", "error", *ff_args, "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=15)
            if res.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 1000:
                return out_wav, vol
        except Exception:
            pass
    return None, vol


def get_sfx_bank_dict() -> dict[str, tuple[Path, str]]:
    """Return materialized SFX bank mapping cue -> (path, vol_str) for FFmpeg assembly."""
    out: dict[str, tuple[Path, str]] = {}
    for key in SFX_SPECS:
        p, vol = ensure_sfx_wav(key)
        if p is not None:
            out[key] = (p, f"{vol:.2f}")
    return out


def ensure_mood_bgm_wav(visual_pack: str = "dev_blueprint", visual_style: str = "explainer_clone") -> Path | None:
    """Choose a mood-matched local BGM bed, auto-synthesizing a clean ambient pad if repo clone has none."""
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    pack_to_file = {
        "breaking_incident": "cyber_focus_124.wav",
        "dev_blueprint": "tech_pulse_118.wav",
        "science_magazine": "ambient_horizon_96.wav",
        "cinema_story": "ambient_horizon_96.wav",
        "keynote_editorial": "explainer_calm_ambient.wav",
    }
    if visual_style == "blueprint_workbench":
        preferred = "tech_pulse_118.wav"
    elif visual_style == "deep_dive_long":
        preferred = "cyber_focus_124.wav"
    elif visual_style in {"tier_compare", "vox_editorial"}:
        preferred = "explainer_calm_ambient.wav"
    elif visual_style == "threejs_3d":
        preferred = pack_to_file.get(visual_pack, "tech_pulse_118.wav")
    else:
        preferred = pack_to_file.get(visual_pack, "explainer_calm_ambient.wav")
    cand = BGM_DIR / preferred
    if cand.exists() and cand.stat().st_size > 10_000:
        return cand
    any_bgm = sorted(BGM_DIR.glob("*.wav")) + sorted(BGM_DIR.glob("*.mp3"))
    if any_bgm:
        return any_bgm[0]

    # Fresh clone fallback: synthesize a warm loopable 16s ambient pad WAV via FFmpeg
    synth_bgm = BGM_DIR / "ambient_horizon_96.wav"
    with _LOCK:
        if synth_bgm.exists() and synth_bgm.stat().st_size > 10_000:
            return synth_bgm
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=110:duration=16",
            "-f", "lavfi", "-i", "sine=frequency=164.81:duration=16",
            "-f", "lavfi", "-i", "sine=frequency=220:duration=16",
            "-filter_complex",
            "[0:a]volume=0.18[a0];[1:a]volume=0.12[a1];[2:a]volume=0.08[a2];"
            "[a0][a1][a2]amix=inputs=3:normalize=0,lowpass=f=650,afade=t=in:st=0:d=1.5,afade=t=out:st=14.5:d=1.5",
            "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le",
            str(synth_bgm),
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=20)
            if res.returncode == 0 and synth_bgm.exists() and synth_bgm.stat().st_size > 10_000:
                return synth_bgm
        except Exception:
            pass
    return None


def asset_bank_stats() -> dict[str, Any]:
    """Return live counts of cached emojis, studio SFX, and BGM tracks."""
    emoji_cnt = len([p for p in EMOJI_DIR.glob("*.gif") if p.stat().st_size > 2000]) if EMOJI_DIR.exists() else 0
    sfx_cnt = len([p for p in SFX_DIR.glob("*.wav") if p.stat().st_size > 1000]) if SFX_DIR.exists() else 0
    bgm_cnt = len(list(BGM_DIR.glob("*.wav"))) + len(list(BGM_DIR.glob("*.mp3"))) if BGM_DIR.exists() else 0
    return {
        "animated_emoji_count": emoji_cnt,
        "sfx_count": sfx_cnt,
        "sfx_catalog_size": len(SFX_SPECS),
        "bgm_count": bgm_cnt,
        "auto_generate_enabled": True,
    }


def cleanup_script_temp_assets(script_id: int, *, remove_html: bool = True, remove_previews: bool = True) -> dict[str, int]:
    """Safely purge intermediate HTML/PNG preview dumps after a Reel renders to keep M1 storage lean.

    Never touches final rendered MP4 files, published database records, or cached reusable assets.
    """
    vis_dir = settings.out_dir / "visuals" / f"script_{int(script_id)}"
    removed = 0
    freed_bytes = 0
    if vis_dir.exists():
        patterns: list[str] = []
        if remove_html:
            patterns.append("scene_*.html")
        if remove_previews:
            patterns.append("scene_*.png")
        for pat in patterns:
            for p in vis_dir.glob(pat):
                try:
                    sz = p.stat().st_size
                    p.unlink(missing_ok=True)
                    removed += 1
                    freed_bytes += sz
                except OSError:
                    pass
    return {"script_id": int(script_id), "files_removed": removed, "freed_bytes": freed_bytes}


def cleanup_stale_media_cache(
    *,
    stock_max_days: int = 7,
    proc_svg_max_days: int = 14,
) -> dict[str, int]:
    """Automatically prune expired stock clip caches and stale procedural SVGs.

    Keeps reusable Fluent 3D PNG library icons intact so rendering stays instant,
    while deleting old per-script stock directories (> stock_max_days) and
    temporary procedural `proc_*.svg` icons (> proc_svg_max_days).
    """
    import shutil
    import time

    now = time.time()
    stock_cutoff = now - max(1, int(stock_max_days)) * 86400
    svg_cutoff = now - max(1, int(proc_svg_max_days)) * 86400
    dirs_removed = 0
    files_removed = 0
    freed_bytes = 0

    stock_root = settings.assets_dir / "stock"
    if stock_root.exists():
        for d in stock_root.glob("script_*"):
            if not d.is_dir():
                continue
            try:
                if d.stat().st_mtime < stock_cutoff:
                    sz = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
                    shutil.rmtree(d, ignore_errors=True)
                    dirs_removed += 1
                    freed_bytes += sz
            except OSError:
                pass

    icons_dir = settings.assets_dir / "vfx" / "3d_icons"
    if icons_dir.exists():
        for p in icons_dir.glob("proc_*.svg"):
            try:
                if p.stat().st_mtime < svg_cutoff:
                    sz = p.stat().st_size
                    p.unlink(missing_ok=True)
                    files_removed += 1
                    freed_bytes += sz
            except OSError:
                pass

    return {
        "dirs_removed": dirs_removed,
        "files_removed": files_removed,
        "freed_bytes": freed_bytes,
    }
