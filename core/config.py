"""Application configuration backed by .env and overridable SQLite settings."""

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Paths
    root_dir: Path = ROOT_DIR
    db_path: Path = Field(default=ROOT_DIR / "db" / "projukti.db")
    duckdb_path: Path = Field(default=ROOT_DIR / "db" / "analytics.duckdb")
    assets_dir: Path = Field(default=ROOT_DIR / "assets")
    out_dir: Path = Field(default=ROOT_DIR / "out")

    # Gemini API
    gemini_api_key: str = ""
    gemini_script_model: str = "gemini-3.5-flash-lite"
    gemini_director_model: str = "gemini-3.5-flash-lite"
    gemini_vision_model: str = "gemini-4-hydrogen"
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    gemini_decision_model: str = "gemini-decision-1"
    gemini_transcribe_model: str = "gemini-3.5-transcribe"
    gemini_tts_model: str = "gemini-3.8-flash-tts"
    gemini_tts31_model: str = "gemini-3.1-flash-tts-preview"
    gemini_tts_live_model: str = "gemini-4-live"
    gemini_image_model: str = "gemini-nano-banana-2.1"
    gemini_video_model: str = "gemini-omni-1.2-flash"
    gemini_music_model: str = "lyria-3.5"
    enable_gemini_image: bool = False
    enable_gemini_omni: bool = False
    enable_lyria_bgm: bool = False
    video_realism_tier: Literal["stock_free", "hybrid_cinema_hook", "full_omni_ai"] = "hybrid_cinema_hook"
    omni_video_resolution: Literal["360p", "720p", "1080p"] = "720p"

    # Link Ingestion (YouTube / Facebook)
    facebook_cookies_path: str = ""

    # Local Ollama (8GB M1 optimized)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:4b"

    # Stock API
    pexels_api_key: str = ""
    pixabay_api_key: str = ""

    # Publishing
    publish_mode: Literal["sandbox", "live"] = "sandbox"
    youtube_client_secrets_path: str = ""
    youtube_refresh_token: str = ""
    meta_page_id: str = ""
    meta_page_access_token: str = ""
    meta_graph_version: str = "v27.0"
    schedule_hours: str = "11:00,21:00"
    timezone: str = "Asia/Dhaka"

    # E-Commerce / Shop & Studio Branding (generalized; overridable via SQLite settings)
    studio_name: str = "Projukti Reels"
    shop_name: str = "My Shop"
    shop_url: str = ""
    default_cta_keyword: str = ""
    default_hashtags: str = "#Reels #Bangladesh #Viral #Offer"

    # Scraping & Feed Discovery (overridable via SQLite settings)
    youtube_scrape_query: str = "latest ai tech gadgets review update shorts"
    rss_feeds_json: str = ""
    default_content_category: str = "all"
    trends_auto_refresh_hours: str = "3"

    # Defaults
    default_language: Literal["bn", "en"] = "bn"
    default_tts_provider: Literal["auto", "edge", "gemini"] = "auto"
    default_voice_bn: str = "bn-BD-NabanitaNeural"
    default_voice_en: str = "en-US-GuyNeural"
    default_gemini_voice: str = "voice_s96wfse3hn7k"
    voice_realism_tier: Literal[
        "banglabox_local",
        "gemini_studio_v2",
        "fast_edge",
        "hybrid_elevenlabs_hook",
        "full_elevenlabs_v3",
        "fish_audio_s3",
        "cartesia_sonic",
        "sarvam_bulbul",
    ] = "gemini_studio_v2"
    voice_continuity_mode: Literal["batch_unified", "per_scene"] = "batch_unified"
    elevenlabs_model_id: str = "eleven_v3"
    fish_api_key: str = ""
    fish_reference_id: str = ""
    cartesia_api_key: str = ""
    cartesia_voice_id: str = "db6b0ed5-d5d3-463d-ae85-518a07d3c2b4"
    banglabox_reference_wav: str = ""
    banglabox_exaggeration: str = "0.62"
    sarvam_api_key: str = ""
    sarvam_speaker: str = "shubh"
    default_visual_style: Literal["threejs_3d", "vox_editorial", "explainer_clone", "blueprint_workbench", "deep_dive_long", "geo_map_story", "protocol_blueprint", "tier_compare", "cinematic_cards"] = "threejs_3d"
    auto_long_daily_target: str = "1"
    auto_long_interval_hours: str = "12"
    auto_cleanup_after_publish: bool = True
    agent_verification_mode: Literal["strict", "balanced", "off"] = "strict"
    max_reel_seconds: int = 78
    phash_max_distance: int = 6

    # Server & CORS
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = ""


settings = Settings()
