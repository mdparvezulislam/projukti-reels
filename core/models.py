"""Pydantic schemas for Gemini structured outputs, pipeline entities, and API DTOs."""

from typing import Literal

from pydantic import BaseModel, Field

TemplateType = Literal[
    "explainer_stage",
    "hook_title_card",
    "news_headline_card",
    "code_diff_card",
    "metric_counter_card",
    "comparison_split_card",
    "cta_outro_card",
    "geo_map_stage",
    "protocol_stage",
    "tier_compare_stage",
    "vox_editorial_stage",
    "threejs_stage",
    "viral_hook_banner",
    "viral_hook_pill",
    "product_showcase_card",
    "split_reaction_hook",
]

VisualStyle = Literal["threejs_3d", "vox_editorial", "explainer_clone", "blueprint_workbench", "deep_dive_long", "geo_map_story", "protocol_blueprint", "tier_compare", "cinematic_cards"]
VideoRealismTier = Literal["stock_free", "hybrid_cinema_hook", "full_omni_ai"]
VoiceRealismTier = Literal[
    "banglabox_local",
    "gemini_studio_v2",
    "fast_edge",
    "fish_audio_s3",
    "cartesia_sonic",
    "hybrid_elevenlabs_hook",
    "full_elevenlabs_v3",
    "sarvam_bulbul",
]

ContentCategory = Literal[
    "all",
    "ai_tech",
    "science_space",
    "cyber_security",
    "coding_diy",
    "global_viral",
    "geo_map_whatif",
    "protocol_discipline",
    "health_facts",
    "sports_viral",
]

TopicCategory = Literal[
    "ai_tech",
    "science_space",
    "cyber_security",
    "coding_diy",
    "global_viral",
    "geo_map_whatif",
    "protocol_discipline",
    "health_facts",
    "sports_viral",
]

FramingMode = Literal["auto_fill", "smart_crop", "blur_pad", "split_stack"]
AudioMixMode = Literal["tts_only", "source_original", "voiceover_over_ducked_source"]
HookFramework = Literal[
    "auto",
    "problem_agitate_solve",
    "curiosity_secret",
    "price_offer_shock",
    "before_after",
    "social_proof_viral",
    "mistake_warning",
]
RemixMode = Literal["pro_video_edit", "hybrid_hook_clip", "best_part_remix", "ai_original"]

MotionType = Literal[
    "zoom_in_fast",
    "zoom_in_slow",
    "pan_up",
    "slide_left",
    "pulse_glow",
    "static_clean",
]

EmotionType = Literal[
    "neutral",
    "excited",
    "warm",
    "sad",
    "angry",
    "loud",
    "suspense",
]


class SceneDraft(BaseModel):
    """Structured scene returned by Gemini script generator."""

    order_no: int = Field(ge=1, le=16, description="1-based scene sequence index.")
    duration_sec: float = Field(ge=1.5, le=25.0, description="Estimated scene duration in seconds.")
    narration_text: str = Field(min_length=5, description="Natural spoken voiceover line.")
    on_screen_headline: str = Field(
        min_length=2, max_length=90, description="Short punchy display headline for template card."
    )
    on_screen_subtext: str = Field(
        default="", max_length=240, description="Supporting metric, code snippet, specs, or bullet details."
    )
    template_type: TemplateType = Field(description="Visual template layout for this scene.")
    visual_prompt: str = Field(
        min_length=5, description="English visual description for stock/AI B-roll if used."
    )
    use_broll: bool = Field(
        default=False,
        description="True for <=30% of scenes to blend licensed Pexels/AI B-roll behind/beside card.",
    )
    motion: MotionType = Field(default="zoom_in_slow")
    emotion: EmotionType = Field(
        default="neutral",
        description="Vocal delivery mood for this scene: excited, warm, sad, angry, loud, suspense, or neutral.",
    )


class GeneratedScript(BaseModel):
    """Strict JSON schema for Gemini 4 Hydrogen storyboard generation."""

    title: str = Field(min_length=5, max_length=95, description="SEO title under 100 chars.")
    language: Literal["bn", "en"]
    hook: str = Field(min_length=5, max_length=180, description="Opening 3-second attention hook.")
    seo_description: str = Field(
        min_length=10, max_length=1000, description="Short description with #Shorts and hashtags."
    )
    hashtags: list[str] = Field(min_length=3, max_length=8)
    scenes: list[SceneDraft] = Field(min_length=2, max_length=10)


class TopicScore(BaseModel):
    """Structured ranking output for candidate tech topics."""

    topic_id: int
    viral_score: float = Field(ge=0.0, le=100.0)
    copyright_risk: float = Field(ge=0.0, le=100.0, description="0=safe original angle, 100=high risk")
    recommended_angle: str = Field(max_length=200)
    category: TopicCategory | None = None
    should_produce: bool


class TopicRankingBatch(BaseModel):
    """Batch ranking response."""

    rankings: list[TopicScore]


class QCVisualInspection(BaseModel):
    """Multimodal frame + transcript QC evaluation."""

    sync_score: float = Field(ge=0.0, le=100.0)
    readability_score: float = Field(ge=0.0, le=100.0)
    copyright_safety_score: float = Field(ge=0.0, le=100.0)
    text_clipped: bool
    watermark_detected: bool
    passed: bool
    fix_notes: str
    suggested_font_scale: float = Field(default=1.0, ge=0.75, le=1.2)
    suggested_margin_v: int = Field(default=380, ge=280, le=500)


class GeneratePipelineRequest(BaseModel):
    """API request to trigger pipeline or script generation."""

    topic_id: int | None = None
    language: Literal["bn", "en"] = "bn"
    genre: Literal["tech", "story", "news", "tutorial"] = "tech"
    scene_count: int | None = Field(default=None, ge=4, le=14)
    visual_style: VisualStyle | None = None
    video_realism_tier: VideoRealismTier | None = None
    voice_realism_tier: VoiceRealismTier | None = None
    quality: Literal["standard", "high", "ultra"] = "high"
    category: ContentCategory | None = None
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None
    auto_render: bool = True
    auto_scrape: bool | None = None


class CustomScriptRequest(BaseModel):
    """API request to generate a custom story or full pasted-script reel."""

    title: str = Field(min_length=2, max_length=120)
    details: str = Field(default="", max_length=12000)
    genre: Literal["tech", "story", "news", "tutorial"] = "story"
    language: Literal["bn", "en"] = "bn"
    scene_count: int | None = Field(default=None, ge=4, le=10)
    visual_style: VisualStyle | None = None
    video_realism_tier: VideoRealismTier | None = None
    voice_realism_tier: VoiceRealismTier | None = None
    input_mode: Literal["brief", "full_script"] = "brief"
    ai_engine: Literal["auto", "ollama", "gemini"] = "auto"
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None
    quality: Literal["standard", "high", "ultra"] = "high"
    auto_render: bool = True


class ExpandBriefRequest(BaseModel):
    """API request to expand a short title into a detailed story/script brief."""

    title: str = Field(min_length=2, max_length=150)
    genre: Literal["tech", "story", "news", "tutorial"] = "story"
    language: Literal["bn", "en"] = "bn"


class SceneUpdateRequest(BaseModel):
    """Studio editor patch request for an individual scene."""

    narration_text: str | None = None
    visual_prompt: str | None = None
    template_type: TemplateType | None = None
    motion: MotionType | None = None
    emotion: EmotionType | None = None
    duration_sec: float | None = Field(default=None, ge=1.5, le=20.0)
    on_screen_headline: str | None = None
    on_screen_subtext: str | None = None
    use_broll: bool | None = None


class PublishTriggerRequest(BaseModel):
    """Publish or schedule request for a rendered MP4."""

    render_id: int
    platforms: list[Literal["youtube", "facebook"]] = Field(default_factory=lambda: ["facebook"])
    destination_ids: list[int] = Field(default_factory=list)
    mode: Literal["sandbox", "live"] | None = None
    scheduled_for: str | None = None
    title_override: str | None = None
    description_override: str | None = None
    first_comment: str | None = None
    spin_captions: bool = True
    create_group_shares: bool = True
    background: bool = False


class ViralMomentCandidate(BaseModel):
    """A high-retention hook/highlight segment extracted from a YouTube or Facebook video."""

    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.5)
    viral_score: float = Field(ge=0.0, le=100.0)
    hook_type: str = Field(max_length=80)
    focus_x_pct: float = Field(default=50.0, ge=10.0, le=90.0)
    why_it_hooks: str = Field(max_length=260)
    suggested_hook_bn: str = Field(default="", max_length=180)
    suggested_hook_en: str = Field(default="", max_length=180)


class ViralIngestAnalysis(BaseModel):
    """Structured multimodal analysis of a YouTube or Facebook video."""

    summary: str = Field(max_length=1200)
    product_or_topic: str = Field(max_length=240)
    key_details: list[str] = Field(default_factory=list, max_length=8)
    emotional_tone: str = Field(default="excited", max_length=80)
    has_burned_captions: bool = Field(
        default=False,
        description="True if the source video frames already show burned-in subtitles/captions.",
    )
    recommended_framework: HookFramework = "curiosity_secret"
    viral_moments: list[ViralMomentCandidate] = Field(min_length=1, max_length=4)


class VideoLinkIngestRequest(BaseModel):
    """Ingest a YouTube or Facebook video URL for hook mining and remixing."""

    url: str = Field(min_length=8, max_length=600)
    sync: bool = False
    use_mlx_whisper: bool = False
    product_id: int | None = None


class GenerateFromIngestRequest(BaseModel):
    """Generate 1 to 3 viral hook Reels from an ingested YouTube/Facebook video or local upload."""

    mode: RemixMode = "pro_video_edit"
    hook_framework: HookFramework = "auto"
    framing_mode: FramingMode = "auto_fill"
    audio_mix_mode: AudioMixMode = "source_original"
    product_id: int | None = None
    language: Literal["bn", "en"] = "bn"
    generate_ab_variants: int = Field(default=1, ge=1, le=3)
    moment_index: int = Field(default=0, ge=0, le=3)
    scene_count: int = Field(default=4, ge=2, le=8)
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None
    auto_render: bool = True
    use_gemini_omni: bool = False
    trim_silence: bool = True
    enhance_quality: bool = True
    pace_speed: float = Field(default=1.04, ge=0.9, le=1.25)
    include_cta_outro: bool = True
    burn_captions: bool | None = None


class GenerateCopyRequest(BaseModel):
    """Generate viral Facebook Page, Group, and Shorts titles, captions, and hashtags."""

    render_id: int | None = None
    script_id: int | None = None
    product_id: int | None = None
    target_platform: Literal["facebook_page", "facebook_group", "youtube_shorts"] = "facebook_page"
    language: Literal["bn", "en"] = "bn"


class GeneratedSocialCopy(BaseModel):
    """Structured social media titles, captions, first-comment CTA, and hashtags."""

    title_options: list[str] = Field(min_length=2, max_length=4)
    page_caption: str = Field(min_length=15, max_length=1400)
    group_caption: str = Field(min_length=15, max_length=1400)
    first_comment_cta: str = Field(max_length=600)
    hashtags: list[str] = Field(min_length=3, max_length=10)


class StorageCleanupRequest(BaseModel):
    """Selective cleanup target to reclaim disk & memory on Mac Mini."""

    scope: Literal["temp_caches", "old_ingests", "failed_renders", "all_safe"] = "temp_caches"


class ProductCreateRequest(BaseModel):
    """Create or update an e-commerce product card for Reels CTA & overlays."""

    name: str = Field(min_length=2, max_length=140)
    category: str = Field(default="Tech & Gadgets", max_length=80)
    regular_price: str = Field(default="", max_length=40)
    offer_price: str = Field(default="", max_length=40)
    currency: str = Field(default="BDT", max_length=12)
    benefits: list[str] = Field(default_factory=list, max_length=5)
    cta_keyword: str = Field(default="DAM", max_length=40)
    order_url: str = Field(default="", max_length=400)
    brand_name: str = Field(default="", max_length=80)
    image_path: str = Field(default="", max_length=400)


class DestinationCreateRequest(BaseModel):
    """Register a Facebook Page, Facebook Group (Share Kit), or YouTube channel."""

    dest_type: Literal["facebook_page", "facebook_group", "youtube_channel"]
    name: str = Field(min_length=2, max_length=120)
    external_id: str = Field(default="", max_length=120)
    url: str = Field(default="", max_length=400)
    access_token: str = Field(default="", max_length=1000)
    niche: str = Field(default="ecommerce", max_length=80)
    language: Literal["bn", "en"] = "bn"
    daily_limit: int = Field(default=5, ge=1, le=30)
    default_hashtags: str = Field(default="#Reels #Bangladesh #Viral #Offer", max_length=300)
    default_cta: str = Field(default="", max_length=240)
    enabled: bool = True


class AutopilotRuleRequest(BaseModel):
    """Configure daily multi-slot Facebook Page Auto-Pilot + Group Share Kit generation."""

    name: str = Field(min_length=2, max_length=120)
    destination_ids: list[int] = Field(min_length=1)
    slots_csv: str = Field(default="09:30,13:00,18:30,21:30", max_length=120)
    jitter_minutes: int = Field(default=10, ge=0, le=45)
    cooldown_days: int = Field(default=3, ge=0, le=30)
    language: Literal["bn", "en", "any"] = "any"
    auto_first_comment: bool = True
    enabled: bool = True


class GroupShareUpdateRequest(BaseModel):
    """Mark a Group Share Kit task as shared or skipped."""

    status: Literal["pending", "shared", "skipped"]


class SettingsUpdateRequest(BaseModel):
    """Settings update map from dashboard."""

    updates: dict[str, str]


RenderQuality = Literal["standard", "high", "ultra"]


class RenderStartRequest(BaseModel):
    """Options for queuing a fresh render in Studio or Renders & QC."""

    quality: RenderQuality = "high"
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None
    voice_realism_tier: VoiceRealismTier | None = None
    regenerate_voices: bool = False
    regenerate_visuals: bool = False
    use_mlx_whisper: bool = False
    burn_captions: bool | None = None


class BatchRenderRequest(BaseModel):
    """Queue renders for many scripts at once (per-script options optional)."""

    script_ids: list[int] = Field(min_length=1, max_length=20)
    quality: RenderQuality = "high"
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None
    voice_realism_tier: VoiceRealismTier | None = None
    regenerate_voices: bool = False
    regenerate_visuals: bool = False
    use_mlx_whisper: bool = False
    burn_captions: bool | None = None


class SceneRewriteRequest(BaseModel):
    """AI rewrite / upgrade request for a single scene."""

    instruction: str = Field(default="", max_length=600)
    regenerate_media: bool = True
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None


class MoveSceneRequest(BaseModel):
    """Reorder a scene up or down inside a script."""

    direction: Literal["up", "down"]


class AddSceneRequest(BaseModel):
    """Insert a new scene at the end or after an order index."""

    after_order_no: int | None = None
    instruction: str = Field(default="", max_length=400)


class SynthesizeVoicesRequest(BaseModel):
    """Synthesize missing or all scene audios for a script."""

    only_missing: bool = False
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None


class AutoPerfectRequest(BaseModel):
    """AI polish entire script (hooks, templates, Bangla voice pacing) and optionally render."""

    auto_render: bool = True
    regenerate_voices: bool = True
    quality: RenderQuality = "ultra"
    tts_provider: Literal["auto", "edge", "gemini"] | None = None
    voice: str | None = None


class DesignVoiceRequest(BaseModel):
    """Create a copyright-safe Gemini 3.8 Voice Design persona matched to a style or YouTube URL."""

    display_name: str = Field(min_length=2, max_length=64)
    style_description: str = Field(default="", max_length=500)
    source_url: str = Field(default="", max_length=400)
    gender: Literal["male", "female", "neutral"] = "male"
    language_code: str = Field(default="bn-IN", max_length=12)
    set_active: bool = True


class ReplicateVoiceRequest(BaseModel):
    """Consent-verified personal voice replication request."""

    display_name: str = Field(min_length=2, max_length=64)
    source_audio_b64: str = Field(min_length=10)
    source_mime: str = "audio/wav"
    consent_audio_b64: str = Field(min_length=10)
    consent_mime: str = "audio/wav"
    language_code: str = "bn-IN"
    set_active: bool = True


class RemixVoiceRequest(BaseModel):
    """Refine an existing voice with natural-language acoustic adjustments via Gemini Voice Remixing."""

    base_voice_id: str = Field(min_length=2, max_length=120)
    display_name: str = Field(min_length=2, max_length=64)
    instructions: str = Field(min_length=8, max_length=450)
    gender: Literal["male", "female", "neutral"] = "male"
    language_code: str = Field(default="bn-BD", max_length=12)
    set_active: bool = True


class VoiceAuditionRequest(BaseModel):
    """Synthesize a crisp audition sample for before/after studio comparison."""

    text: str = Field(min_length=4, max_length=360)
    voice_id: str | None = None
    voice_realism_tier: VoiceRealismTier | None = None
    language: Literal["bn", "en"] = "bn"
    emotion: EmotionType = "neutral"
