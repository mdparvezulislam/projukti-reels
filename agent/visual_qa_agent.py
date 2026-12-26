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


def chroma_green_ratio(img_path: Path) -> float:
    """Return fraction (0..1) of bright neon chroma-key green pixels in a frame."""
    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB").resize((64, 64))
            px = list(rgb.getdata())
            hits = sum(1 for r, g, b in px if g > 145 and g > r * 1.45 and g > b * 1.45)
            return hits / max(1, len(px))
    except Exception:
        return 0.0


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

        if not vis_path or not vis_path.exists() or vis_path.stat().st_size < 512:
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
            g_ratio = chroma_green_ratio(probe_a)
            if g_ratio > 0.22:
                score -= 48.0
                issues.append(f"Chroma-key/neon-green background detected ({g_ratio * 100:.0f}% green).")
                hints.append("Reject green-screen stock clip and fetch natural cinema footage.")

            if is_vid:
                probe_b = _extract_probe_frame(vis_path, pct=0.80)
                if probe_b and probe_b != vis_path:
                    temp_frames.append(probe_b)
                if probe_b and probe_b.exists():
                    motion = _frame_diff_score(probe_a, probe_b)
                    if motion < 0.8:
                        score -= 32.0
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


_BRIGHT_FALLBACK_QUERIES: tuple[str, ...] = (
    "modern technology workspace laptop bright lighting",
    "futuristic digital network glowing blue cyan motion",
    "software developer coding computer screen closeup",
    "artificial intelligence abstract glowing data particles",
    "modern office tech desk minimal clean bright",
)


def _build_repair_query(scene: dict[str, Any], attempt: int) -> str:
    """Create a fresh brighter, stock-friendly visual query when a clip fails VQA."""
    base = str(scene.get("visual_prompt") or "").strip()
    if attempt <= 1 and len(base.split()) >= 2:
        # Keep core topic keywords while nudging away from dark/abstract/static clips
        cleaned = " ".join(w for w in base.split() if len(w) > 2)[:48]
        return f"{cleaned} bright lighting motion"
    ord_no = int(scene.get("order_no") or 1)
    return _BRIGHT_FALLBACK_QUERIES[(ord_no + attempt) % len(_BRIGHT_FALLBACK_QUERIES)]


def repair_failing_scene_visual(
    script_id: int,
    scene: dict[str, Any],
    *,
    exclude_paths: set[str] | None = None,
    attempt: int = 1,
) -> dict[str, Any] | None:
    """Re-fetch a single brighter, moving HD stock clip for a failing scene."""
    from engine.stock import fetch_scene_broll_pack

    old_path = str(scene.get("visual_path") or "").strip()
    old_name = Path(old_path).name if old_path else ""
    excluded: set[str] = set(exclude_paths or set())
    if old_path:
        excluded.add(old_path)
    if old_name:
        excluded.add(old_name)
    # Also exclude matching source URLs from the assets table for this scene
    try:
        rows = sqlite_store.query_all(
            "SELECT source_url, path FROM assets WHERE scene_id = ?", (int(scene["id"]),)
        )
        for r in rows:
            if r.get("source_url"):
                excluded.add(str(r["source_url"]))
            if r.get("path"):
                excluded.add(str(r["path"]))
    except Exception:
        pass

    repair_query = _build_repair_query(scene, attempt=attempt)
    candidate_scene = {**scene, "visual_prompt": repair_query, "script_id": script_id}
    try:
        pack = fetch_scene_broll_pack(
            candidate_scene,
            count=2,
            exclude_urls=excluded,
            allow_omni=False,
            realism_tier="stock_free",
        )
    except Exception as exc:
        logger.warning("Visual repair fetch failed for script #%s scene %s: %s", script_id, scene.get("order_no"), exc)
        return None

    for item in pack:
        new_path = str(item.get("path") or "").strip()
        if not new_path or new_path == old_path or not Path(new_path).exists():
            continue
        sqlite_store.execute(
            "UPDATE scenes SET visual_path = ?, visual_prompt = ? WHERE id = ?",
            (new_path, repair_query, int(scene["id"])),
        )
        # Keep the asset ledger clean & copyright-safe
        try:
            sqlite_store.execute(
                """
                INSERT INTO assets (scene_id, asset_type, path, license_type, source_url, copyright_safe, created_at)
                VALUES (?, ?, ?, ?, ?, 1, datetime('now'))
                """,
                (
                    int(scene["id"]),
                    str(item.get("asset_type") or "video"),
                    new_path,
                    str(item.get("license_type") or "stock_free"),
                    str(item.get("source_url") or ""),
                ),
            )
        except Exception:
            pass
        return {**scene, "visual_path": new_path, "visual_prompt": repair_query}
    return None


def verify_and_repair_script_visuals(
    script_id: int,
    *,
    job_id: int | None = None,
    max_retries: int = 2,
    only_scene_orders: set[int] | None = None,
) -> list[AgentVerdict]:
    """Run Visual & Stock VQA across scenes and auto-replace dark/static/off-topic clips."""
    mode = get_verification_mode()
    if mode == "off":
        return []
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no", (script_id,)
    )
    if not scenes:
        return []

    script_row = sqlite_store.query_one("SELECT visual_style FROM scripts WHERE id = ?", (script_id,))
    is_bespoke_map = bool(
        script_row and str(script_row.get("visual_style") or "") in {"threejs_3d", "vox_editorial", "geo_map_story", "protocol_blueprint", "tier_compare"}
    )

    total = len(scenes)
    verdicts: list[AgentVerdict] = []
    for sc in scenes:
        ord_no = int(sc["order_no"])
        if only_scene_orders is not None and ord_no not in only_scene_orders:
            continue
        use_vision = mode == "strict" and (ord_no == 1 or ord_no == max(1, total // 2) or ord_no == total)
        v = verify_scene_visual(sc, use_vision=use_vision, attempt=1)
        excluded_paths: set[str] = {str(sc.get("visual_path") or "")}
        retries_done = 0
        best_v = v
        cur_sc = sc
        # Never overwrite bespoke animated map scenes with random stock B-roll clips
        while not is_bespoke_map and not best_v.passed and retries_done < max_retries:
            retries_done += 1
            repaired_sc = repair_failing_scene_visual(
                script_id, cur_sc, exclude_paths=excluded_paths, attempt=retries_done
            )
            if not repaired_sc:
                break
            excluded_paths.add(str(repaired_sc.get("visual_path") or ""))
            cand_v = verify_scene_visual(
                repaired_sc,
                use_vision=use_vision,
                attempt=retries_done + 1,
            )
            cand_v.repaired = True
            cur_sc = repaired_sc
            if cand_v.score >= best_v.score or cand_v.passed:
                best_v = cand_v
        record_agent_verdict(best_v, script_id=script_id, scene_order=ord_no, job_id=job_id)
        verdicts.append(best_v)
    return verdicts


def verify_script_visuals(
    script_id: int,
    *,
    job_id: int | None = None,
) -> list[AgentVerdict]:
    """Backward-compatible wrapper running Visual & Stock VQA with auto-repair."""
    return verify_and_repair_script_visuals(script_id, job_id=job_id, max_retries=2)
