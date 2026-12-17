"""Initialize SQLite WAL and DuckDB schemas + default studio settings."""

from core.config import settings
from core.db import analytics_db, sqlite_store

DEFAULT_SETTINGS = [
    ("PUBLISH_MODE", settings.publish_mode, False),
    ("DEFAULT_LANGUAGE", settings.default_language, False),
    ("DEFAULT_TTS_PROVIDER", settings.default_tts_provider, False),
    ("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice, False),
    ("DEFAULT_VOICE_BN", settings.default_voice_bn, False),
    ("DEFAULT_VOICE_EN", settings.default_voice_en, False),
    ("OLLAMA_BASE_URL", settings.ollama_base_url, False),
    ("OLLAMA_MODEL", settings.ollama_model, False),
    ("SCHEDULE_HOURS", settings.schedule_hours, False),
    ("TIMEZONE", settings.timezone, False),
    ("STUDIO_NAME", settings.studio_name, False),
    ("SHOP_NAME", settings.shop_name, False),
    ("SHOP_URL", settings.shop_url, False),
    ("DEFAULT_CTA_KEYWORD", settings.default_cta_keyword, False),
    ("DEFAULT_HASHTAGS", settings.default_hashtags, False),
]


def main() -> None:
    sqlite_store.init_schema()
    analytics_db.init_schema()
    for key, val, is_secret in DEFAULT_SETTINGS:
        if sqlite_store.get_setting(key, "") == "":
            sqlite_store.set_setting(key, val, is_secret=is_secret)
    print(f"SQLite ready: {sqlite_store.db_path}")
    print(f"DuckDB ready: {analytics_db.db_path}")


if __name__ == "__main__":
    main()
