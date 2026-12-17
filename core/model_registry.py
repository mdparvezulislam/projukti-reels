"""Centralized model alias registry for Gemini + Ollama.

Every model identifier in the studio resolves through this registry, so an
upstream model rename / SDK drift is a single-line change here (or a settings /
.env override) instead of a hunt across modules.

Each role maps to an ordered *fallback chain*: index 0 is the primary
(configured) model, later entries are tolerated legacy/newer aliases.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from core.config import settings
from core.db import sqlite_store


@dataclass(frozen=True)
class ModelSpec:
    """Resolved model + alternative aliases that may still work upstream."""

    primary: str
    aliases: tuple[str, ...] = field(default_factory=tuple)

    @property
    def chain(self) -> tuple[str, ...]:
        out: list[str] = []
        for name in (self.primary, *self.aliases):
            if name and name not in out:
                out.append(name)
        return tuple(out)


def _resolve_setting(key: str, default: str) -> str:
    db_val = sqlite_store.get_setting(key, "")
    if db_val != "":
        return db_val
    env_val = getattr(settings, key.lower(), None)
    if env_val is not None and str(env_val) != "":
        return str(env_val)
    return default


# Role -> (SQLite/.env key, settings fallback attr, alias names)
_MODEL_ROLE_MAP: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "script": ("GEMINI_SCRIPT_MODEL", settings.gemini_script_model, ("gemini-3.5-flash",)),
    "fast": ("GEMINI_FAST_MODEL", settings.gemini_fast_model, ("gemini-3.5-flash",)),
    "vision": ("GEMINI_VISION_MODEL", settings.gemini_vision_model, ("gemini-4-flash",)),
    "decision": ("GEMINI_DECISION_MODEL", settings.gemini_decision_model, ("gemini-2.5-pro",)),
    "transcribe": ("GEMINI_TRANSCRIBE_MODEL", settings.gemini_transcribe_model, ("gemini-2.5-flash",)),
    "tts": ("GEMINI_TTS_MODEL", settings.gemini_tts_model, ("gemini-3.8-flash-lite-tts",)),
    "tts31": ("GEMINI_TTS31_MODEL", settings.gemini_tts31_model, ("gemini-3.1-flash-tts-preview",)),
    "tts_live": ("GEMINI_TTS_LIVE_MODEL", settings.gemini_tts_live_model, ("gemini-4-live",)),
    "image": ("GEMINI_IMAGE_MODEL", settings.gemini_image_model, ("imagen-3.5",)),
    "video": ("GEMINI_VIDEO_MODEL", settings.gemini_video_model, ("gemini-omni-1.5-flash",)),
    "music": ("GEMINI_MUSIC_MODEL", settings.gemini_music_model, ("lyria-3.5",)),
    "ollama": ("OLLAMA_MODEL", settings.ollama_model, ()),
}


def get_model_spec(role: str) -> ModelSpec:
    """Return the primary + alias chain for a logical role."""
    key, default, aliases = _MODEL_ROLE_MAP[role]
    primary = _resolve_setting(key, default)
    return ModelSpec(primary=primary, aliases=aliases)


def get_model(role: str) -> str:
    """Active (configured) model name for a role."""
    return get_model_spec(role).primary


def get_model_chain(role: str) -> tuple[str, ...]:
    """Ordered candidate models for a role (primary first) for cascading fallback."""
    return get_model_spec(role).chain


def ollama_base_url() -> str:
    return _resolve_setting("OLLAMA_BASE_URL", settings.ollama_base_url)