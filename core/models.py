"""Pydantic schemas for Gemini structured outputs, pipeline entities, and API DTOs."""

from typing import Literal, Optional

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

    topic_id: Optional[int] = None
    language: Literal["bn", "en"] = "bn"
    tts_provider: Optional[Literal["edge", "gemini"]] = None
    voice: Optional[str] = None
    auto_render: bool = True


class SceneUpdateRequest(BaseModel):
    """Studio editor patch request for an individual scene."""

    narration_text: Optional[str] = None
    visual_prompt: Optional[str] = None
    template_type: Optional[TemplateType] = None
    motion: Optional[MotionType] = None
    duration_sec: Optional[float] = Field(default=None, ge=1.5, le=20.0)
    on_screen_headline: Optional[str] = None
    on_screen_subtext: Optional[str] = None
    use_broll: Optional[bool] = None


class PublishTriggerRequest(BaseModel):
    """Publish or schedule request for a rendered MP4."""

    render_id: int
    platforms: list[Literal["youtube", "facebook"]]
    mode: Optional[Literal["sandbox", "live"]] = None
    scheduled_for: Optional[str] = None
    title_override: Optional[str] = None
    description_override: Optional[str] = None


class SettingsUpdateRequest(BaseModel):
    """Settings update map from dashboard."""

    updates: dict[str, str]
