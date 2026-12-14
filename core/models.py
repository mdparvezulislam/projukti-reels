"""Pydantic schemas for Gemini structured outputs, pipeline entities, and API DTOs."""

from typing import Literal

from pydantic import BaseModel, Field

TemplateType = Literal[
    "hook_title_card",
    "news_headline_card",
    "code_diff_card",
    "metric_counter_card",
    "comparison_split_card",
    "cta_outro_card",
]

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

    order_no: int = Field(ge=1, le=12, description="1-based scene sequence index.")
    duration_sec: float = Field(ge=2.0, le=15.0, description="Estimated scene duration in seconds.")
    narration_text: str = Field(min_length=5, description="Natural spoken voiceover line.")
    on_screen_headline: str = Field(
        min_length=2, max_length=90, description="Short punchy display headline for template card."
    )
    on_screen_subtext: str = Field(
        default="", max_length=180, description="Supporting metric, code snippet, or bullet."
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
    scenes: list[SceneDraft] = Field(min_length=4, max_length=8)


class TopicScore(BaseModel):
    """Structured ranking output for candidate tech topics."""

    topic_id: int
    viral_score: float = Field(ge=0.0, le=100.0)
    copyright_risk: float = Field(ge=0.0, le=100.0, description="0=safe original angle, 100=high risk")
    recommended_angle: str = Field(max_length=200)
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
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None
    voice: str | None = None
    auto_render: bool = True


class CustomScriptRequest(BaseModel):
    """API request to generate a custom story or custom-topic reel."""

    title: str = Field(min_length=2, max_length=120)
    details: str = Field(default="", max_length=4000)
    genre: Literal["tech", "story", "news", "tutorial"] = "story"
    language: Literal["bn", "en"] = "bn"
    scene_count: int = Field(default=6, ge=4, le=8)
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None
    voice: str | None = None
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
    platforms: list[Literal["youtube", "facebook"]]
    mode: Literal["sandbox", "live"] | None = None
    scheduled_for: str | None = None
    title_override: str | None = None
    description_override: str | None = None


class SettingsUpdateRequest(BaseModel):
    """Settings update map from dashboard."""

    updates: dict[str, str]


RenderQuality = Literal["standard", "high", "ultra"]


class RenderStartRequest(BaseModel):
    """Options for queuing a fresh render in Studio or Renders & QC."""

    quality: RenderQuality = "high"
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None
    voice: str | None = None
    regenerate_voices: bool = False
    regenerate_visuals: bool = False
    use_mlx_whisper: bool = False


class SceneRewriteRequest(BaseModel):
    """AI rewrite / upgrade request for a single scene."""

    instruction: str = Field(default="", max_length=600)
    regenerate_media: bool = True
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None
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
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None
    voice: str | None = None


class AutoPerfectRequest(BaseModel):
    """AI polish entire script (hooks, templates, Bangla voice pacing) and optionally render."""

    auto_render: bool = True
    quality: RenderQuality = "ultra"
    tts_provider: Literal["auto", "edge", "gemini", "piper"] | None = None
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
