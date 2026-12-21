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
        "voice_id": "voice_s96wfse3hn7k",
        "display_name": "YT Tech Creator (MOpqSI81al8 Primary)",
        "profile_type": "prompted",
        "language_code": "bn-BD",
        "gender": "male",
        "source_url": "https://www.youtube.com/watch?v=MOpqSI81al8",
        "style_prompt": (
            "Bangladeshi mid-20s male YouTube tech creator speaking fluent Dhaka Bengali at a brisk, crisp ~4.7 syllables/sec pace. "
            "Warm-crisp medium baritone around 152 Hz with light relaxed vocal fry, close condenser studio microphone clarity, "
            "clean sentence endings, smooth English tech word blending, and tight clause transitions—never stretch final vowels or drag syllables."
        ),
    },
    {
        "voice_id": "voice_78doznkty8sp",
        "display_name": "BD Calm Explainer (Reel Clone Default)",
        "profile_type": "prompted",
        "language_code": "bn-BD",
        "gender": "male",
        "source_url": "https://www.facebook.com/reel/1145687561671370",
        "style_prompt": (
            "A young Bangladeshi male educator in his late 20s with a clear, warm, expressive mid-tenor voice. "
            "Smooth, reassuring Dhaka-Bengali accent, calm confident authority, gentle rising inflection on questions, "
            "rich close-mic warmth, and deliberate breathing pauses between clauses."
        ),
    },
]


def _voices_client() -> genai.Client:
    key = ai_router.gemini_api_key().strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is required for Voice Design & Voice Studio.")
    return genai.Client(api_key=key, http_options={"api_version": "v1beta", "timeout": 45_000})


def _render_bangla_preview(voice_id: str, out_wav: Path, language_code: str = "bn-IN") -> Path:
    """Synthesize a crisp preview line matching the target studio voice persona."""
    sample_text = (
        "হ্যালো বন্ধুরা, আজকের ভিডিওতে থাকছে একদম নতুন চমক, শেষ পর্যন্ত সাথেই থাকুন!"
        if language_code.startswith("bn")
        else "Hey everyone! Today's story has an unforgettable twist — stay tuned till the end!"
    )
    from engine.tts import (
        _apply_condenser_mic_polish,
        _infer_voice_gender,
        _resolve_live_voice,
        _resolve_studio_tts31_voice,
    )

    def _finish(p: Path) -> Path:
        if voice_id == "voice_s96wfse3hn7k":
            _apply_condenser_mic_polish(p)
        return p

    if not ai_router.is_tts_rate_limited():
        try:
            return _finish(ai_router.gemini_tts(text=sample_text, out_wav=out_wav, voice=voice_id, style=""))
        except Exception:
            pass
    if not ai_router.is_tts31_rate_limited():
        try:
            v31 = _resolve_studio_tts31_voice(voice_id)
            g = _infer_voice_gender(voice_id, v31)
            return _finish(
                ai_router.gemini_tts_31(
                    text=sample_text,
                    out_wav=out_wav,
                    voice=v31,
                    style="steady crisp Bangladeshi YouTube tech explainer cadence",
                    gender=g,
                    language="bn" if language_code.startswith("bn") else "en",
                )
            )
        except Exception:
            pass

    live_voice = _resolve_live_voice(voice_id)
    gender = _infer_voice_gender(voice_id, live_voice)
    sys_inst = (
        f"তুমি একজন পেশাদার বাংলাদেশি বাংলা {'নারী' if gender == 'female' else 'পুরুষ'} ভয়েস আর্টিস্ট। "
        "ব্যবহারকারীর বাক্যটি হুবহু একবার সাবলীল ও স্বাভাবিক গতিতে পড়বে।"
        if language_code.startswith("bn")
        else f"You are a professional {gender} voiceover actor. Speak the exact user line once naturally."
    )
    return _finish(
        ai_router.gemini_live_tts(
            text=sample_text, out_wav=out_wav, voice_name=live_voice, system_instruction=sys_inst
        )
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
        if vid == "seed_vc_ref_clone" or vid.startswith("piper:"):
            continue
        seen_ids.add(vid)
        profiles.append({**row, "is_active": vid == active_voice})

    for b in BUILTIN_GEMINI_VOICES:
        if b["voice_id"] not in seen_ids:
            profiles.append(
                {
                    "id": 0,
                    **b,
                    "source_url": b.get("source_url", ""),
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


def remix_existing_voice(
    base_voice_id: str,
    display_name: str,
    instructions: str,
    gender: Literal["male", "female", "neutral"] = "male",
    language_code: str = "bn-BD",
    set_active: bool = True,
) -> dict[str, Any]:
    """Refine an existing prebuilt or custom voice via Gemini 3.8 Voice Remixing (base_voice + edits)."""
    base = base_voice_id.strip()
    if not base:
        raise ValueError("base_voice_id is required for remixing.")
    client = _voices_client()
    remixed = client.voices.create(
        store=True,
        voice={
            "model": get_model("tts"),
            "type": "prompted",
            "display_name": display_name[:64],
            "gender": gender,
            "language_code": language_code,
            "prompted": {
                "base_voice": base,
                "input": instructions.strip()[:450],
            },
        },
    )
    voice_id = str(remixed.id)
    voices_dir = settings.out_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    preview_path = voices_dir / f"{voice_id}_preview.wav"
    try:
        _render_bangla_preview(voice_id, preview_path, language_code=language_code)
    except Exception:
        if remixed.sample_audio and remixed.sample_audio.data:
            preview_path.write_bytes(base64.b64decode(remixed.sample_audio.data))

    return register_existing_voice(
        voice_id=voice_id,
        display_name=display_name,
        style_prompt=f"Remixed from {base}: {instructions.strip()[:360]}",
        source_url="",
        language_code=language_code,
        gender=gender,
        set_active=set_active,
    )


def audition_voice_sample(
    text: str,
    voice_id: str | None = None,
    voice_realism_tier: str | None = None,
    language: Literal["bn", "en"] = "bn",
    emotion: str = "neutral",
) -> dict[str, Any]:
    """Synthesize a mastered studio preview line for dashboard A/B voice comparison."""
    from engine.local_bangla_cloner import is_banglabox_available
    from engine.tts import (
        _apply_condenser_mic_polish,
        _humanize_gemini_text,
        _synthesize_banglabox_scene,
        _synthesize_cartesia_scene,
        _synthesize_elevenlabs_scene,
        _synthesize_fast_fallback,
        _synthesize_fish_audio_scene,
        _synthesize_gemini_31_scene,
        _synthesize_sarvam_scene,
        probe_duration_sec,
    )

    voices_dir = settings.out_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    tier = (
        voice_realism_tier
        or get_runtime_setting("VOICE_REALISM_TIER", settings.voice_realism_tier)
        or "gemini_studio_v2"
    ).strip()
    active_voice = (voice_id or get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice)).strip()
    out_wav = voices_dir / "audition_latest.wav"
    words_tmp = voices_dir / "audition_words.json"

    provider_used = "gemini"
    final_path: Path | None = None
    spoken = _humanize_gemini_text(text, language=language, emotion=emotion)
    if tier in {"full_elevenlabs_v3", "hybrid_elevenlabs_hook"} and get_runtime_setting("ELEVENLABS_API_KEY", "").strip():
        try:
            final_path = _synthesize_elevenlabs_scene(voices_dir, 99, text, words_tmp)
            provider_used = "elevenlabs_v3"
        except Exception:
            final_path = None
    elif tier == "fish_audio_s3" and get_runtime_setting("FISH_API_KEY", settings.fish_api_key).strip():
        try:
            final_path = _synthesize_fish_audio_scene(voices_dir, 99, text, words_tmp)
            provider_used = "fish_audio_s3"
        except Exception:
            final_path = None
    elif tier == "cartesia_sonic" and get_runtime_setting("CARTESIA_API_KEY", settings.cartesia_api_key).strip():
        try:
            final_path = _synthesize_cartesia_scene(voices_dir, 99, text, language, words_tmp)
            provider_used = "cartesia_sonic"
        except Exception:
            final_path = None
    elif tier == "sarvam_bulbul" and get_runtime_setting("SARVAM_API_KEY", settings.sarvam_api_key).strip():
        try:
            final_path = _synthesize_sarvam_scene(voices_dir, 99, text, language, words_tmp)
            provider_used = "sarvam_bulbul"
        except Exception:
            final_path = None
    elif tier == "banglabox_local" and language == "bn" and is_banglabox_available():
        try:
            final_path = _synthesize_banglabox_scene(voices_dir, 99, text, active_voice, words_tmp)
            provider_used = "banglabox_local"
        except Exception:
            final_path = None

    if final_path is None:
        try:
            ai_router.gemini_tts(text=spoken, out_wav=out_wav, voice=active_voice, style="warm and natural storyteller")
            _apply_condenser_mic_polish(out_wav)
            final_path = out_wav
            provider_used = "gemini_3.8"
        except Exception:
            try:
                final_path = _synthesize_gemini_31_scene(voices_dir, 99, text, language, active_voice, words_tmp, emotion=emotion)
                provider_used = "gemini_3.1"
            except Exception:
                if language == "bn" and is_banglabox_available():
                    try:
                        final_path = _synthesize_banglabox_scene(voices_dir, 99, text, active_voice, words_tmp)
                        provider_used = "banglabox_local"
                    except Exception:
                        final_path, provider_used = _synthesize_fast_fallback(voices_dir, 99, text, language, active_voice, words_tmp, emotion=emotion)
                else:
                    final_path, provider_used = _synthesize_fast_fallback(voices_dir, 99, text, language, active_voice, words_tmp, emotion=emotion)

    target_final = voices_dir / "audition_latest.wav" if final_path.suffix == ".wav" else voices_dir / "audition_latest.mp3"
    if final_path != target_final and final_path.exists():
        final_path.replace(target_final)
        final_path = target_final

    return {
        "audio_path": str(final_path),
        "provider_used": provider_used,
        "duration_sec": probe_duration_sec(final_path),
        "voice_id": active_voice,
    }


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
