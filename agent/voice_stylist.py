"""Voice Style & Persona Agent: Gemini 3.8 Voice Design (style-matched) & consent-verified Voice Replication."""

from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from typing import Any, Literal

from google import genai

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from core.model_registry import get_model

BUILTIN_GEMINI_VOICES: list[dict[str, str]] = [
    {
        "voice_id": "seed_vc_ref_clone",
        "display_name": "Reference Reel Neural Clone (Local M1 Seed-VC)",
        "profile_type": "seed_vc_clone",
        "language_code": "bn-BD",
        "gender": "male",
        "style_prompt": "Zero-shot Apple M1 Seed-VC clone seeded with denoised reference reel vocals over native Bangladeshi Dhaka speech.",
    },
    {
        "voice_id": "Puck",
        "display_name": "Bangla Male Energetic Creator (Human Studio)",
        "profile_type": "prebuilt",
        "language_code": "bn-BD",
        "gender": "male",
        "style_prompt": "Lively young Bangladeshi male creator voice (works on both Gemini 4 Live & 3.8 TTS).",
    },
    {
        "voice_id": "Kore",
        "display_name": "Bangla Female Studio Presenter (Human Studio)",
        "profile_type": "prebuilt",
        "language_code": "bn-BD",
        "gender": "female",
        "style_prompt": "Clear expressive female human voice for Bengali & English reels.",
    },
    {
        "voice_id": "bn-in-podcaster-1",
        "display_name": "Bengali Male Podcaster (Deep Calm)",
        "profile_type": "prebuilt",
        "language_code": "bn-IN",
        "gender": "male",
        "style_prompt": "Native Bengali podcast narrator with natural rhythm and clarity.",
    },
    {
        "voice_id": "Charon",
        "display_name": "Deep Male Documentary Voice (Human Studio)",
        "profile_type": "prebuilt",
        "language_code": "bn-BD",
        "gender": "male",
        "style_prompt": "Authoritative deep male voice ideal for suspense & dramatic storytelling.",
    },
    {
        "voice_id": "bn-in-assistant-1",
        "display_name": "Bengali Female Presenter (Gemini 3.8 TTS)",
        "profile_type": "prebuilt",
        "language_code": "bn-IN",
        "gender": "female",
        "style_prompt": "Warm Bengali female presenter (auto-maps to Kore Female in Live fallback).",
    },
    {
        "voice_id": "piper:bn_BD:9",
        "display_name": "Bangla Male Offline Backup (Piper 140Hz)",
        "profile_type": "local_m1",
        "language_code": "bn-BD",
        "gender": "male",
        "style_prompt": "Zero-internet local M1 Bangladeshi male voice (140Hz).",
    },
    {
        "voice_id": "piper:bn_BD:12",
        "display_name": "Bangla Female Offline Backup (Piper 275Hz)",
        "profile_type": "local_m1",
        "language_code": "bn-BD",
        "gender": "female",
        "style_prompt": "Zero-internet local M1 Bangladeshi female voice (275Hz).",
    },
]


def _voices_client() -> genai.Client:
    key = ai_router.gemini_api_key().strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is required for Voice Design & Voice Studio.")
    return genai.Client(api_key=key, http_options={"api_version": "v1beta", "timeout": 45_000})


def _render_bangla_preview(voice_id: str, out_wav: Path, language_code: str = "bn-IN") -> Path:
    """Synthesize a crisp preview line using the target Gemini voice ID (with Live fallback)."""
    sample_text = (
        "হ্যালো বন্ধুরা! আজকের ভিডিওতে থাকছে একদম নতুন চমক, শেষ পর্যন্ত সাথেই থাকুন!"
        if language_code.startswith("bn")
        else "Hey everyone! Today's story has an unforgettable twist — stay tuned till the end!"
    )
    if not ai_router.is_tts_rate_limited():
        try:
            return ai_router.gemini_tts(text=sample_text, out_wav=out_wav, voice=voice_id, style="")
        except Exception:
            pass
    from engine.tts import _infer_voice_gender, _resolve_live_voice

    live_voice = _resolve_live_voice(voice_id)
    gender = _infer_voice_gender(voice_id, live_voice)
    sys_inst = (
        f"তুমি একজন পেশাদার বাংলাদেশি বাংলা {'নারী' if gender == 'female' else 'পুরুষ'} ভয়েস আর্টিস্ট। "
        "ব্যবহারকারীর বাক্যটি হুবহু একবার প্রাণবন্ত আবেগে পড়বে।"
        if language_code.startswith("bn")
        else f"You are a professional {gender} voiceover actor. Speak the exact user line once naturally."
    )
    return ai_router.gemini_live_tts(
        text=sample_text, out_wav=out_wav, voice_name=live_voice, system_instruction=sys_inst
    )


def analyze_video_delivery_style(source_url: str) -> str:
    """Download a 25s speech snippet via yt-dlp (YouTube or Facebook Reel), extract style traits, and purge temp files."""
    voice_dir = settings.out_dir / "voices"
    voice_dir.mkdir(parents=True, exist_ok=True)
    tmp_raw = voice_dir / "_tmp_style_probe_raw.mp3"
    tmp_mp3 = voice_dir / "_tmp_style_probe.mp3"
    tmp_raw.unlink(missing_ok=True)
    tmp_mp3.unlink(missing_ok=True)

    try:
        attempts = [
            ["yt-dlp", "--no-playlist", "--download-sections", "*0:05-0:28", "-x", "--audio-format", "mp3", "--audio-quality", "5", "-o", str(tmp_mp3), source_url],
            ["yt-dlp", "--no-playlist", "-x", "--audio-format", "mp3", "--audio-quality", "5", "-o", str(tmp_raw), source_url],
            ["yt-dlp", "--no-playlist", "--cookies-from-browser", "chrome", "-x", "--audio-format", "mp3", "--audio-quality", "5", "-o", str(tmp_raw), source_url],
        ]
        for cmd in attempts:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=75)
            if res.returncode == 0 and (tmp_mp3.exists() or tmp_raw.exists()):
                break
        if tmp_raw.exists() and not tmp_mp3.exists():
            subprocess.run(
                ["ffmpeg", "-y", "-ss", "2", "-t", "24", "-i", str(tmp_raw), "-c:a", "libmp3lame", "-q:a", "5", str(tmp_mp3)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        if not tmp_mp3.exists() or tmp_mp3.stat().st_size < 5000:
            raise RuntimeError("Could not extract speech audio clip from reference URL.")

        client = _voices_client()
        audio_b64 = base64.b64encode(tmp_mp3.read_bytes()).decode("utf-8")
        resp = client.interactions.create(
            model=get_model("fast"),
            input=[
                {
                    "type": "audio",
                    "data": audio_b64,
                    "mime_type": "audio/mp3",
                },
                {
                    "type": "text",
                    "text": (
                        "Analyze ONLY the speaking style and acoustic delivery of this audio clip: "
                        "apparent age range, gender, pitch register, energy level, regional cadence "
                        "(e.g., energetic Bangladeshi Dhaka-Bengali storytelling cadence), pause suspense rhythm, "
                        "emotional warmth, and how English terms blend naturally into Bengali speech. "
                        "Write a concise 2-sentence Voice Design persona prompt for creating an original fictional "
                        "content-creator voice in that exact delivery style. Do NOT mention any real person or channel."
                    ),
                },
            ],
            store=False,
        )
        extracted = (resp.output_text or "").strip()
        if len(extracted) < 20:
            raise RuntimeError("Style analysis returned empty description.")
        return extracted[:450]
    finally:
        tmp_mp3.unlink(missing_ok=True)
        tmp_raw.unlink(missing_ok=True)


def list_voice_profiles() -> dict[str, Any]:
    """List saved designed/replicated voices plus native Gemini built-ins with active marker."""
    active_voice = get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
    custom = sqlite_store.query_all("SELECT * FROM voice_profiles ORDER BY id DESC")
    profiles: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for row in custom:
        vid = str(row["voice_id"])
        seen_ids.add(vid)
        profiles.append({**row, "is_active": vid == active_voice})

    for b in BUILTIN_GEMINI_VOICES:
        if b["voice_id"] not in seen_ids:
            profiles.append(
                {
                    "id": 0,
                    **b,
                    "source_url": "",
                    "sample_audio_path": "",
                    "created_at": "",
                    "is_active": b["voice_id"] == active_voice,
                }
            )

    return {"active_voice": active_voice, "profiles": profiles}


def register_existing_voice(
    voice_id: str,
    display_name: str,
    style_prompt: str = "",
    source_url: str = "",
    language_code: str = "bn-IN",
    gender: str = "male",
    set_active: bool = True,
) -> dict[str, Any]:
    """Save an already-created Gemini voice_id into SQLite voice_profiles and optionally activate it."""
    voices_dir = settings.out_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    preview_path = voices_dir / f"{voice_id}_preview.wav"
    if not preview_path.exists() and ai_router.has_gemini():
        try:
            _render_bangla_preview(voice_id, preview_path, language_code=language_code)
        except Exception:
            pass

    now = utcnow_iso()
    sqlite_store.execute(
        """
        INSERT INTO voice_profiles (
            voice_id, display_name, profile_type, language_code, gender,
            source_url, style_prompt, sample_audio_path, created_at
        ) VALUES (?, ?, 'prompted', ?, ?, ?, ?, ?, ?)
        ON CONFLICT(voice_id) DO UPDATE SET
            display_name = excluded.display_name,
            style_prompt = excluded.style_prompt,
            sample_audio_path = CASE WHEN excluded.sample_audio_path != '' THEN excluded.sample_audio_path ELSE voice_profiles.sample_audio_path END
        """,
        (
            voice_id,
            display_name,
            language_code,
            gender,
            source_url,
            style_prompt,
            str(preview_path) if preview_path.exists() else "",
            now,
        ),
    )
    if set_active:
        activate_voice_profile(voice_id)
    return sqlite_store.query_one("SELECT * FROM voice_profiles WHERE voice_id = ?", (voice_id,)) or {}


def design_voice_from_style(
    display_name: str,
    style_description: str = "",
    source_url: str = "",
    gender: Literal["male", "female", "neutral"] = "male",
    language_code: str = "bn-IN",
    set_active: bool = True,
) -> dict[str, Any]:
    """Create a copyright-safe Gemini 3.8 Voice Design persona matched to a reference URL or style prompt."""
    prompt_text = style_description.strip()
    if source_url.strip():
        analyzed = analyze_video_delivery_style(source_url.strip())
        prompt_text = f"{analyzed} {prompt_text}".strip()[:480]

    if len(prompt_text) < 15:
        prompt_text = (
            "An energetic, warm Bangladeshi male creator in his 20s with lively Dhaka-Bengali cadence, "
            "bright punchy hooks, friendly conversational warmth, and natural English tech pronunciation."
        )

    client = _voices_client()
    created = client.voices.create(
        store=True,
        voice={
            "type": "prompted",
            "display_name": display_name[:64],
            "gender": gender,
            "language_code": language_code,
            "prompted": {"input": prompt_text},
        },
    )
    voice_id = str(created.id)

    voices_dir = settings.out_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    preview_path = voices_dir / f"{voice_id}_preview.wav"
    try:
        # Synthesize a crisp Bangla sample line so user auditions the exact Bangla reel tone immediately
        _render_bangla_preview(voice_id, preview_path, language_code=language_code)
    except Exception:
        if created.sample_audio and created.sample_audio.data:
            preview_path.write_bytes(base64.b64decode(created.sample_audio.data))

    return register_existing_voice(
        voice_id=voice_id,
        display_name=display_name,
        style_prompt=prompt_text,
        source_url=source_url.strip(),
        language_code=language_code,
        gender=gender,
        set_active=set_active,
    )


def replicate_own_voice(
    display_name: str,
    source_audio_b64: str,
    source_mime: str,
    consent_audio_b64: str,
    consent_mime: str,
    language_code: str = "bn-IN",
    set_active: bool = True,
) -> dict[str, Any]:
    """Create a Gemini 3.8 Voice Replication profile from the user's OWN voice + spoken consent recording."""
    if not source_audio_b64.strip() or not consent_audio_b64.strip():
        raise ValueError("Both source_audio and spoken consent_audio from the speaker are required.")

    client = _voices_client()
    replicated = client.voices.create(
        store=True,
        voice={
            "model": get_model("tts"),
            "type": "replicated",
            "display_name": display_name[:64],
            "replicated": {
                "source_audio": {"mime_type": source_mime, "data": source_audio_b64},
                "consent_audio": {"mime_type": consent_mime, "data": consent_audio_b64},
            },
        },
    )
    voice_id = str(replicated.id)
    voices_dir = settings.out_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    preview_path = voices_dir / f"{voice_id}_preview.wav"
    try:
        _render_bangla_preview(voice_id, preview_path, language_code=language_code)
    except Exception:
        pass

    now = utcnow_iso()
    sqlite_store.execute(
        """
        INSERT INTO voice_profiles (
            voice_id, display_name, profile_type, language_code, gender,
            source_url, style_prompt, sample_audio_path, created_at
        ) VALUES (?, ?, 'replicated', ?, 'neutral', '', 'Verified speaker replication', ?, ?)
        """,
        (
            voice_id,
            display_name,
            language_code,
            str(preview_path) if preview_path.exists() else "",
            now,
        ),
    )
    if set_active:
        activate_voice_profile(voice_id)
    return sqlite_store.query_one("SELECT * FROM voice_profiles WHERE voice_id = ?", (voice_id,)) or {}


def activate_voice_profile(voice_id: str) -> dict[str, Any]:
    """Set active Gemini voice across Studio & auto-pipeline runs."""
    sqlite_store.set_setting("DEFAULT_GEMINI_VOICE", voice_id, is_secret=False)
    sqlite_store.set_setting("DEFAULT_TTS_PROVIDER", "auto", is_secret=False)
    return {"active_voice": voice_id}


def delete_voice_profile(voice_id: str) -> dict[str, Any]:
    """Delete a saved custom voice profile locally and from Gemini Voices API if stored remotely."""
    row = sqlite_store.query_one("SELECT * FROM voice_profiles WHERE voice_id = ?", (voice_id,))
    if row and row.get("sample_audio_path"):
        Path(str(row["sample_audio_path"])).unlink(missing_ok=True)
    sqlite_store.execute("DELETE FROM voice_profiles WHERE voice_id = ?", (voice_id,))

    if ai_router.has_gemini() and voice_id.startswith("voice_"):
        try:
            _voices_client().voices.delete(id=voice_id)
        except Exception:
            pass

    active = get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)
    if active == voice_id:
        sqlite_store.set_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice, is_secret=False)
    return {"deleted": True, "voice_id": voice_id}
