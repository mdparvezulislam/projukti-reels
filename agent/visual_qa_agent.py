"""Visual, Stock & VFX QA Agent: luminance/motion/leak checks + Gemini Vision VQA per scene."""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat
from pydantic import BaseModel, Field

from core.agent_contracts import (
    AgentVerdict,
    get_verification_mode,
    record_agent_verdict,
    timed_call,
)
from core.ai_router import ai_router
from core.db import sqlite_store
from core.model_registry import get_model

logger = logging.getLogger(__name__)

_INTERNAL_LEAK_TOKENS: tuple[str, ...] = (
    "hook_title_card",
    "news_headline_card",
    "metric_counter_card",
    "comparison_split_card",
    "cta_outro_card",
    "explainer_stage",
    "deep_dive_stage",
    "TODO",
    "PLACEHOLDER",
)


class _VisualVQAScore(BaseModel):
    relevance_score: float = Field(ge=0.0, le=100.0)
    watermark_detected: bool = False
    text_clipped: bool = False
    empty_or_broken: bool = False
    issue_summary: str = Field(default="", max_length=220)


def _extract_probe_frame(media_path: Path, pct: float = 0.45) -> Path | None:
    """Extract a single JPEG probe frame from an MP4/WebM clip for brightness/VQA checks."""
    if media_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        return media_path
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
        out_jpg = Path(tf.name)
    try:
        pr = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(media_path),
            ],
            capture_output=True, text=True, timeout=8, check=False,
        )
        dur = float((pr.stdout or "2.0").strip() or 2.0)
        ts = max(0.2, min(dur - 0.1, dur * pct))
        subprocess.run(
            [
                "ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(media_path),
                "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "5", str(out_jpg),
            ],
            capture_output=True, timeout=12, check=True,
        )
        if out_jpg.exists() and out_jpg.stat().st_size > 1000:
            return out_jpg
    except Exception:
        pass
    out_jpg.unlink(missing_ok=True)
    return None


def _frame_luminance_and_contrast(img_path: Path) -> tuple[float, float]:
    """Return (mean_luminance, stddev_contrast) on 0..255 scale."""
    with Image.open(img_path) as im:
        gray = im.convert("L")
        stat = ImageStat.Stat(gray)
        return float(stat.mean[0]), float(stat.stddev[0])


def _frame_diff_score(fp_a: Path, fp_b: Path) -> float:
    """Return average absolute pixel diff (0..255) to detect frozen/static clips."""
    with Image.open(fp_a) as ia, Image.open(fp_b) as ib:
        ga = ia.convert("L").resize((64, 64))
        gb = ib.convert("L").resize((64, 64))
        pa = list(ga.getdata())
        pb = list(gb.getdata())
        return sum(abs(x - y) for x, y in zip(pa, pb, strict=True)) / max(1, len(pa))


def verify_scene_visual(
    scene: dict[str, Any],
    *,
    use_vision: bool = False,
    attempt: int = 1,
) -> AgentVerdict:
    """Verify a scene's rendered visual/stock asset before expensive FFmpeg assembly."""
    ord_no = int(scene.get("order_no") or 1)
    vis_str = str(scene.get("visual_path") or "").strip()
    vis_path = Path(vis_str) if vis_str else None
    headline = str(scene.get("on_screen_headline") or "")
    subtext = str(scene.get("on_screen_subtext") or "")
    narration = str(scene.get("narration_text") or "")

    def _check() -> tuple[float, list[str], str, str, str]:
        issues: list[str] = []
        hints: list[str] = []
        score = 100.0
        model_used = "pil_ffmpeg_gate"
        cost_tier = "free_local"

        # Text hygiene gate
        blob = f"{headline} {subtext}"
        for tok in _INTERNAL_LEAK_TOKENS:
            if tok in blob:
                score -= 35.0
                issues.append(f"Internal token leak in card text: {tok}")
                hints.append("Sanitize card headline/subtext.")
        if "\u25cc" in blob:
            score -= 22.0
            issues.append("Broken dotted-circle conjunct glyph (◌) detected.")
            hints.append("Fix hyphenated English-Bangla suffix rendering.")

        if not vis_path or not vis_path.exists() or vis_path.stat().st_size < 4096:
            return 0.0, [*issues, "Missing or tiny visual asset file."], "Re-render scene visual.", model_used, cost_tier

        temp_frames: list[Path] = []
        try:
            is_vid = vis_path.suffix.lower() in {".mp4", ".mov", ".webm"}
            probe_a = _extract_probe_frame(vis_path, pct=0.35)
            if probe_a and probe_a != vis_path:
                temp_frames.append(probe_a)
            if not probe_a or not probe_a.exists():
                return 30.0, [*issues, "Could not decode visual frame."], "Re-render scene visual.", model_used, cost_tier

            mean_lum, contrast = _frame_luminance_and_contrast(probe_a)
            if mean_lum < 14.0:
                score -= 38.0
                issues.append(f"Scene too dark/empty (luminance={mean_lum:.1f}).")
                hints.append("Fetch brighter HD stock or lift scrim brightness.")
            elif mean_lum > 246.0:
                score -= 28.0
                issues.append(f"Scene washed out (luminance={mean_lum:.1f}).")
                hints.append("Darken scrim for text contrast.")
            if contrast < 9.0:
                score -= 30.0
                issues.append(f"Low visual contrast/flat frame (stddev={contrast:.1f}).")
                hints.append("Ensure rich background media + layered HUD.")

            if is_vid:
                probe_b = _extract_probe_frame(vis_path, pct=0.80)
                if probe_b and probe_b != vis_path:
                    temp_frames.append(probe_b)
                if probe_b and probe_b.exists():
                    motion = _frame_diff_score(probe_a, probe_b)
                    if motion < 0.8:
                        score -= 15.0
                        issues.append(f"Video clip appears static/frozen (motion={motion:.2f}).")
                        hints.append("Replace with moving HD stock video.")

            # Tier 2: Gemini Vision VQA check (for hook/key scenes or suspect frames)
            if use_vision and ai_router.has_gemini():
                try:
                    res = ai_router.gemini_multimodal_structured(
                        prompt=(
                            "Evaluate this vertical 9:16 Reel scene visual against its spoken narration.\n"
                            f"Narration: {narration[:220]}\n"
                            f"Headline: {headline[:100]}\n"
                            "Check: (1) relevance_score 0-100, (2) third-party watermark/TV logo, "
                            "(3) clipped/unreadable text, (4) empty/black/broken visual."
                        ),
                        image_paths=[probe_a],
                        schema_cls=_VisualVQAScore,
                        model=get_model("fast"),
                    )
                    model_used = f"pil+{get_model('fast')}"
                    cost_tier = "vision"
                    if res.watermark_detected:
                        score -= 35.0
                        issues.append("Vision VQA flagged possible watermark/logo.")
                        hints.append("Refetch clean stock clip without logos.")
                    if res.text_clipped:
                        score -= 22.0
                        issues.append("Vision VQA flagged clipped/overlapping text.")
                        hints.append("Reduce headline length or font scale.")
                    if res.empty_or_broken:
                        score -= 32.0
                        issues.append(f"Vision VQA flagged empty/broken frame: {res.issue_summary}")
                        hints.append("Re-render scene with stronger background.")
                    if res.relevance_score < 50.0:
                        score -= 20.0
                        issues.append(f"Low visual-to-narration relevance ({res.relevance_score:.0f}/100).")
                        hints.append("Refine stock visual_query to match spoken topic.")
                except Exception as exc:
                    logger.debug("Visual VQA skipped for scene %s: %s", ord_no, exc)
        finally:
            for tf in temp_frames:
                tf.unlink(missing_ok=True)

        return max(0.0, min(100.0, round(score, 1))), issues, " | ".join(hints), model_used, cost_tier

    (score, issues, repair_hint, model_used, cost_tier), elapsed_ms = timed_call(_check)
    passed = score >= 70.0 and not any(
        k in " ".join(issues).lower() for k in ("missing", "watermark", "token leak", "dotted-circle")
    )
    return AgentVerdict(
        stage="visual_stock",
        agent_name="Visual & Stock VQA Agent",
        target_id=f"scene_{ord_no:02d}",
        score=score,
        passed=passed,
        issues=issues,
        repair_hint=repair_hint,
        attempt=attempt,
        latency_ms=elapsed_ms,
        model_used=model_used,
        cost_tier=cost_tier,  # type: ignore[arg-type]
    )


def verify_script_visuals(
    script_id: int,
    *,
    job_id: int | None = None,
) -> list[AgentVerdict]:
    """Run Visual & Stock VQA across all rendered scenes of a script and log verdicts."""
    mode = get_verification_mode()
    if mode == "off":
        return []
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no", (script_id,)
    )
    if not scenes:
        return []

    total = len(scenes)
    verdicts: list[AgentVerdict] = []
    for sc in scenes:
        ord_no = int(sc["order_no"])
        # Sample Vision VQA on opening hook, midpoint, and closing scene in strict mode to stay fast & low-cost
        use_vision = mode == "strict" and (ord_no == 1 or ord_no == max(1, total // 2) or ord_no == total)
        v = verify_scene_visual(sc, use_vision=use_vision, attempt=1)
        record_agent_verdict(v, script_id=script_id, scene_order=ord_no, job_id=job_id)
        verdicts.append(v)
    return verdicts
