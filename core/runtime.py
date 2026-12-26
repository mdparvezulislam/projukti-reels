"""Unified dynamic runtime configuration resolver & studio settings schema.

Every configuration value resolves dynamically at call time in priority order:
  1. SQLite `settings` table override (editable live in Dashboard Settings)
  2. `.env` / environment variable (`core.config.settings`)
  3. Built-in default
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from core.config import settings
from core.db import sqlite_store


@dataclass(frozen=True)
class SettingFieldSpec:
    """Declarative metadata for a runtime-configurable studio setting."""

    key: str
    label: str
    group: str  # ai | voice | publish | models | sources
    secret: bool = False
    placeholder: str = ""
    options: tuple[str, ...] = ()
    multiline: bool = False


SETTINGS_SCHEMA: tuple[SettingFieldSpec, ...] = (
    # AI & Pipeline Controls
    SettingFieldSpec("GEMINI_API_KEY", "Gemini API Key", "ai", secret=True, placeholder="AIza..."),
    SettingFieldSpec("OLLAMA_BASE_URL", "Ollama Base URL", "ai", placeholder="http://127.0.0.1:11434"),
    SettingFieldSpec("OLLAMA_MODEL", "Local Ollama Model (8GB M1)", "ai", placeholder="qwen3.5:4b"),
    SettingFieldSpec("PEXELS_API_KEY", "Pexels API Key (Free HD B-Roll)", "ai", secret=True),
    SettingFieldSpec("PIXABAY_API_KEY", "Pixabay API Key (Free HD B-Roll)", "ai", secret=True),
    SettingFieldSpec(
        "VIDEO_REALISM_TIER",
        "Video Realism Engine",
        "ai",
        options=("hybrid_cinema_hook", "stock_free", "full_omni_ai"),
    ),
    SettingFieldSpec(
        "OMNI_VIDEO_RESOLUTION",
        "Gemini Omni Clip Resolution",
        "ai",
        options=("720p", "1080p", "360p"),
    ),
    SettingFieldSpec("ENABLE_GEMINI_IMAGE", "Enable Gemini Nano Banana Images", "ai", options=("false", "true")),
    SettingFieldSpec("ENABLE_GEMINI_OMNI", "Enable Gemini Omni Video Hook", "ai", options=("false", "true")),
    SettingFieldSpec("ENABLE_LYRIA_BGM", "Enable Lyria Custom BGM", "ai", options=("false", "true")),
    SettingFieldSpec("MAX_REEL_SECONDS", "Max Reel Duration (Seconds)", "ai", placeholder="78"),
    SettingFieldSpec("AUTO_PRODUCE_INTERVAL_HOURS", "Auto-Produce News Interval Hours (0=Manual)", "ai", placeholder="0"),
    SettingFieldSpec("AUTO_LONG_DAILY_TARGET", "Auto Daily Long Deep-Dive Videos (1-2)", "ai", options=("0", "1", "2")),
    SettingFieldSpec("AUTO_LONG_INTERVAL_HOURS", "Long Deep-Dive Interval Hours", "ai", placeholder="12"),
    SettingFieldSpec("PHASH_MAX_DISTANCE", "pHash Duplicate Guard Threshold", "ai", placeholder="6"),
    # Voice & Language
    SettingFieldSpec("DEFAULT_LANGUAGE", "Default Language", "voice", options=("bn", "en")),
    SettingFieldSpec("DEFAULT_TTS_PROVIDER", "Default TTS Provider", "voice", options=("auto", "gemini", "elevenlabs", "edge")),
    SettingFieldSpec(
        "VOICE_REALISM_TIER",
        "Voice Realism Engine",
        "voice",
        options=(
            "banglabox_local",
            "gemini_studio_v2",
            "fast_edge",
            "fish_audio_s3",
            "cartesia_sonic",
            "hybrid_elevenlabs_hook",
            "full_elevenlabs_v3",
            "sarvam_bulbul",
        ),
    ),
    SettingFieldSpec(
        "VOICE_CONTINUITY_MODE",
        "Narration Continuity Mode",
        "voice",
        options=("batch_unified", "per_scene"),
    ),
    SettingFieldSpec("DEFAULT_GEMINI_VOICE", "Active Voice ID", "voice", placeholder="voice_s96wfse3hn7k"),
    SettingFieldSpec("BANGLABOX_REFERENCE_WAV", "Local Cloner Reference WAV (Optional)", "voice", placeholder="/path/to/clean_bangla_voice.wav"),
    SettingFieldSpec("BANGLABOX_EXAGGERATION", "Local Cloner Expressiveness (0.3-0.9)", "voice", options=("0.50", "0.62", "0.70", "0.78")),
    SettingFieldSpec("FISH_API_KEY", "Fish Audio API Key (Optional S3-Pro Clone)", "voice", secret=True, placeholder="..."),
    SettingFieldSpec("FISH_REFERENCE_ID", "Fish Audio Model / Voice Reference ID", "voice", placeholder="..."),
    SettingFieldSpec("CARTESIA_API_KEY", "Cartesia Sonic API Key (Optional 20k/mo Free)", "voice", secret=True, placeholder="sk_car_..."),
    SettingFieldSpec("CARTESIA_VOICE_ID", "Cartesia Voice ID", "voice", placeholder="db6b0ed5-d5d3-463d-ae85-518a07d3c2b4"),
    SettingFieldSpec("ELEVENLABS_API_KEY", "ElevenLabs API Key (Optional Studio Bangla)", "voice", secret=True, placeholder="sk_..."),
    SettingFieldSpec(
        "ELEVENLABS_MODEL_ID",
        "ElevenLabs Engine Model",
        "voice",
        options=("eleven_v3", "eleven_multilingual_v2", "eleven_flash_v2_5"),
    ),
    SettingFieldSpec("ELEVENLABS_VOICE_ID", "ElevenLabs Voice ID", "voice", placeholder="pNInz6obpgDQGcFmaJgB"),
    SettingFieldSpec("SARVAM_API_KEY", "Sarvam AI API Key (Optional Benglish Bulbul)", "voice", secret=True, placeholder="sk_..."),
    SettingFieldSpec(
        "SARVAM_SPEAKER",
        "Sarvam Bulbul v3 Speaker",
        "voice",
        options=("shubh", "aditya", "rahul", "rohan", "ritu", "priya", "neha", "pooja"),
    ),
    SettingFieldSpec("DEFAULT_VISUAL_STYLE", "Default Reel Visual Style", "voice", options=("threejs_3d", "vox_editorial", "explainer_clone", "blueprint_workbench", "deep_dive_long", "geo_map_story", "protocol_blueprint", "tier_compare", "cinematic_cards")),
    SettingFieldSpec("THREE_DIRECTOR_MODE", "Three.js Dynamic 3D Icon & Scene AI Mode", "ai", options=("auto", "ollama", "gemini", "off")),
    SettingFieldSpec(
        "DEFAULT_CONTENT_CATEGORY",
        "Auto-Reel Priority Category",
        "ai",
        options=("all", "ai_tech", "science_space", "cyber_security", "coding_diy", "global_viral", "geo_map_whatif", "protocol_discipline", "health_facts", "sports_viral"),
    ),
    SettingFieldSpec("TRENDS_AUTO_REFRESH_HOURS", "Google Trends Auto-Refresh Interval (Hours)", "ai", placeholder="3"),
    SettingFieldSpec("DEFAULT_VOICE_BN", "Bangla Edge-TTS Fallback Voice", "voice", placeholder="bn-BD-PradeepNeural"),
    SettingFieldSpec("DEFAULT_VOICE_EN", "English Edge-TTS Fallback Voice", "voice", placeholder="en-US-GuyNeural"),
    # Brand, Shop & Publishing
    SettingFieldSpec("STUDIO_NAME", "Studio Brand Name", "publish", placeholder="Projukti Reels"),
    SettingFieldSpec("SHOP_NAME", "Store / Brand Name", "publish", placeholder="My Shop"),
    SettingFieldSpec("SHOP_URL", "Store / Website Domain", "publish", placeholder="https://yourstore.example/"),
    SettingFieldSpec("DEFAULT_CTA_KEYWORD", "Default Order Comment Keyword", "publish", placeholder="DAM"),
    SettingFieldSpec("DEFAULT_HASHTAGS", "Default Brand Hashtags", "publish", placeholder="#Reels #Bangladesh #Viral"),
    SettingFieldSpec("PUBLISH_MODE", "Publish Mode", "publish", options=("sandbox", "live")),
    SettingFieldSpec("AUTO_PUBLISH_AFTER_QC", "Auto-Publish Passed Reels to Default Pages & YT", "publish", options=("false", "true")),
    SettingFieldSpec("AUTO_CLEANUP_AFTER_PUBLISH", "Auto-Delete Video & Temp Files After Live Publish", "publish", options=("true", "false")),
    SettingFieldSpec("AGENT_VERIFICATION_MODE", "AI Agent Verifier Council Mode", "ai", options=("strict", "balanced", "off")),
    SettingFieldSpec("TIMEZONE", "Studio Timezone", "publish", placeholder="Asia/Dhaka"),
    SettingFieldSpec("AUTO_PRODUCE_INTERVAL_HOURS", "Auto-Produce Interval (Hours, 0=Off)", "publish", placeholder="1.6"),
    SettingFieldSpec("AUTO_PRODUCE_DAILY_TARGET", "Daily Auto-Generate Cap", "publish", placeholder="10"),
    SettingFieldSpec("AUTO_SCHEDULE_SMART_SLOTS", "Auto-Schedule QC Reels at BD Peak Times", "publish", options=("true", "false")),
    SettingFieldSpec("SCHEDULE_HOURS", "Daily Schedule Slots (HH:MM)", "publish", placeholder="07:45,09:15,11:15,12:45,14:15,16:00,17:45,19:15,20:45,22:15"),
    SettingFieldSpec("FACEBOOK_COOKIES_PATH", "Facebook Cookies File Path", "publish"),
    SettingFieldSpec("META_PAGE_ID", "Facebook Page ID", "publish"),
    SettingFieldSpec("META_PAGE_ACCESS_TOKEN", "Facebook Page Access Token", "publish", secret=True),
    SettingFieldSpec("META_GRAPH_VERSION", "Meta Graph API Version", "publish", placeholder="v27.0"),
    SettingFieldSpec("YOUTUBE_CLIENT_SECRETS_PATH", "YouTube client_secret.json Path", "publish"),
    SettingFieldSpec("YOUTUBE_REFRESH_TOKEN", "YouTube OAuth Refresh Token", "publish", secret=True),
    # Model Overrides (Dynamic Registry)
    SettingFieldSpec("GEMINI_SCRIPT_MODEL", "Script Storyboard Model", "models", placeholder="gemini-3.5-flash-lite"),
    SettingFieldSpec("GEMINI_FAST_MODEL", "Fast Ranker & Copy Model", "models", placeholder="gemini-3.5-flash-lite"),
    SettingFieldSpec("GEMINI_VISION_MODEL", "Multimodal Vision / Hook Model", "models", placeholder="gemini-4-hydrogen"),
    SettingFieldSpec("GEMINI_DECISION_MODEL", "Calibrated QC Decision Model", "models", placeholder="gemini-decision-1"),
    SettingFieldSpec("GEMINI_TRANSCRIBE_MODEL", "Audio Transcription Model", "models", placeholder="gemini-3.5-transcribe"),
    SettingFieldSpec("GEMINI_TTS_MODEL", "Expressive TTS Model", "models", placeholder="gemini-3.8-flash-tts"),
    SettingFieldSpec("GEMINI_TTS31_MODEL", "Studio Acting TTS Model", "models", placeholder="gemini-3.1-flash-tts-preview"),
    SettingFieldSpec("GEMINI_TTS_LIVE_MODEL", "Realtime Live Audio Model", "models", placeholder="gemini-4-live"),
    SettingFieldSpec("GEMINI_IMAGE_MODEL", "Image Generation Model", "models", placeholder="gemini-nano-banana-2.1"),
    SettingFieldSpec("GEMINI_VIDEO_MODEL", "Video Clip Generation Model", "models", placeholder="gemini-omni-1.2-flash"),
    SettingFieldSpec("GEMINI_MUSIC_MODEL", "BGM Generation Model", "models", placeholder="lyria-3.5"),
    # Sources & Network
    SettingFieldSpec("YOUTUBE_SCRAPE_QUERY", "YouTube Subtitle Mining Query", "sources", placeholder="latest ai tech gadgets review update shorts"),
    SettingFieldSpec(
        "RSS_FEEDS_JSON",
        "Custom RSS Feeds JSON ([[\"name\",\"url\"],...])",
        "sources",
        placeholder='[["theverge","https://www.theverge.com/rss/index.xml"]]',
        multiline=True,
    ),
    SettingFieldSpec("CORS_ORIGINS", "Extra Allowed CORS Origins (comma-separated)", "sources", placeholder="http://127.0.0.1:3000"),
)

SECRET_KEYS: set[str] = {s.key for s in SETTINGS_SCHEMA if s.secret}


def _stringify_env_val(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "true" if val else "false"
    return str(val)


def get_runtime_setting(key: str, default: str = "") -> str:
    """Resolve setting from SQLite overrides first, then environment settings."""
    db_val = sqlite_store.get_setting(key, "")
    if db_val != "":
        return db_val
    env_val = getattr(settings, key.lower(), None)
    if env_val is not None:
        s_val = _stringify_env_val(env_val)
        if s_val != "":
            return s_val
    return default


def get_runtime_bool(key: str, default: bool = False) -> bool:
    raw = get_runtime_setting(key, "true" if default else "false").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def get_runtime_int(key: str, default: int = 0) -> int:
    raw = get_runtime_setting(key, str(default)).strip()
    try:
        return int(raw)
    except ValueError:
        return default


def resolve_youtube_secrets_path() -> str:
    """Resolve YouTube client_secret.json from settings/env or project root auto-discovery."""
    raw = get_runtime_setting("YOUTUBE_CLIENT_SECRETS_PATH", settings.youtube_client_secrets_path).strip()
    candidates: list[Path] = []
    if raw:
        p = Path(raw).expanduser()
        candidates.append(p if p.is_absolute() else (settings.root_dir / p))
    candidates.append(settings.root_dir / "client_secret.json")
    for cand in candidates:
        if cand.is_file():
            return str(cand.resolve())
    return raw


def mask_secret(val: str) -> str:
    if not val:
        return ""
    return f"{val[:4]}...{val[-4:]}" if len(val) > 8 else "••••••••"


def get_effective_settings(mask_secrets: bool = True, store: Any | None = None) -> dict[str, Any]:
    """Merge SQLite overrides with .env/Settings defaults and declarative UI schema."""
    active_store = store or sqlite_store
    db_map = active_store.get_all_settings(mask_secrets=False)
    result: dict[str, Any] = {}

    for spec in SETTINGS_SCHEMA:
        db_entry = db_map.get(spec.key)
        if db_entry and db_entry.get("value", "") != "":
            raw_val = str(db_entry["value"])
            source = "db"
            updated_at = str(db_entry.get("updated_at") or "")
        else:
            env_attr = getattr(settings, spec.key.lower(), None)
            raw_val = _stringify_env_val(env_attr)
            if spec.key == "YOUTUBE_CLIENT_SECRETS_PATH" and raw_val == "":
                auto_cs = settings.root_dir / "client_secret.json"
                if auto_cs.is_file():
                    raw_val = str(auto_cs.resolve())
                    source = "auto"
                else:
                    source = "default"
            else:
                source = "env" if raw_val != "" else "default"
            updated_at = ""

        display_val = mask_secret(raw_val) if (mask_secrets and spec.secret and raw_val) else raw_val
        spec_dict = asdict(spec)
        spec_dict["options"] = list(spec.options)
        result[spec.key] = {
            "value": display_val,
            "is_secret": spec.secret,
            "updated_at": updated_at,
            "source": source,
            **spec_dict,
        }

    # Include any custom DB settings not in schema (excluding internal autopilot markers)
    for k, row in db_map.items():
        if k in result or k.startswith("AUTOPILOT_FIRED_"):
            continue
        is_sec = bool(row.get("is_secret")) or k in SECRET_KEYS
        raw_val = str(row.get("value") or "")
        result[k] = {
            "value": mask_secret(raw_val) if (mask_secrets and is_sec and raw_val) else raw_val,
            "is_secret": is_sec,
            "updated_at": str(row.get("updated_at") or ""),
            "source": "db",
            "key": k,
            "label": k,
            "group": "sources",
            "secret": is_sec,
            "placeholder": "",
            "options": [],
            "multiline": False,
        }

    return result
