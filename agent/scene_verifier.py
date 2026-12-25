"""Scene Direction & Brand Sync Verifier Agent: ensures visual_query, emojis & brand icons match narration."""

from __future__ import annotations

from typing import Any

from core.agent_contracts import (
    AgentVerdict,
    get_verification_mode,
    record_agent_verdict,
    timed_call,
)
from engine.brand_icons import detect_scene_brands
from engine.fluent_3d_icons import ensure_scene_3d_icons

_INTERNAL_LEAKS: tuple[str, ...] = (
    "hook_title_card",
    "news_headline_card",
    "metric_counter_card",
    "comparison_split_card",
    "cta_outro_card",
    "explainer_stage",
    "deep_dive_stage",
)


def verify_and_repair_scene_directions(
    scenes: list[dict[str, Any]],
    stages: list[dict[str, Any]],
    *,
    script_id: int | None = None,
    job_id: int | None = None,
) -> tuple[list[dict[str, Any]], AgentVerdict]:
    """Audit directed scene metadata against narration and auto-repair missing brand icons/leaks."""
    mode = get_verification_mode()
    if mode == "off" or not scenes or not stages:
        v = AgentVerdict(
            stage="scene_sync",
            agent_name="Scene Sync Verifier",
            target_id=f"script_{script_id or 0}",
            score=100.0,
            passed=True,
            model_used="bypassed",
        )
        return stages, v

    def _audit_and_fix() -> tuple[float, list[str], list[str], bool]:
        issues: list[str] = []
        hints: list[str] = []
        score = 100.0
        repaired = False
        seen_emojis: set[str] = set()
        prev_mode = ""

        for idx, (sc, st) in enumerate(zip(scenes, stages, strict=False), start=1):
            narr = str(sc.get("narration_text") or "")
            head = str(sc.get("on_screen_headline") or "")
            sub = str(sc.get("on_screen_subtext") or "")
            blob = f"{narr} {head} {sub}"

            # 1. Verify official brand icons match mentioned tools/platforms (auto-inject missing)
            expected_brands = detect_scene_brands(blob, max_icons=3)
            cur_brands = list(st.get("brand_icons") or [])
            cur_slugs = {str(b.get("slug") or "") for b in cur_brands if isinstance(b, dict)}
            missing = [b for b in expected_brands if str(b.get("slug") or "") not in cur_slugs]
            if missing:
                merged = [*cur_brands, *missing][:3]
                st["brand_icons"] = merged
                repaired = True
                hints.append(f"Auto-injected {len(missing)} missing brand icon(s) in scene {idx}.")

            # 1b. Guarantee every single scene has at least 1 giant animated 3D concept icon
            cur_3d = list(st.get("icons_3d") or [])
            if not cur_3d:
                st["icons_3d"] = ensure_scene_3d_icons(
                    blob,
                    stage_mode=str(st.get("stage_mode") or ""),
                    scene_index=idx,
                    max_icons=2,
                )
                repaired = True
                hints.append(f"Auto-injected giant 3D animated icon in scene {idx}.")

            # 1c. Enforce minimal visual-first headlines (avoid walls of text)
            hl_txt = str(st.get("stage_title") or st.get("headline") or head).strip()
            if len(hl_txt.split()) > 7:
                score -= 4.0
                issues.append(f"Scene {idx} headline is wordy ({len(hl_txt.split())} words); keep <= 4-5 words.")
            vq = str(st.get("visual_query") or sc.get("visual_prompt") or "").strip()
            if len(vq) < 5:
                score -= 10.0
                issues.append(f"Scene {idx} has missing/short visual_query.")
                st["visual_query"] = head or narr[:48] or "modern technology workspace"
                repaired = True

            # 3. Duplicate emoji detection
            em = str(st.get("hero_emoji") or "").strip()
            if em:
                if em in seen_emojis:
                    score -= 6.0
                    issues.append(f"Duplicate hero_emoji '{em}' on scene {idx}.")
                seen_emojis.add(em)

            # 4. Consecutive identical stage_mode detection
            sm = str(st.get("stage_mode") or "").strip()
            if sm and sm == prev_mode:
                score -= 5.0
                issues.append(f"Repeated stage_mode '{sm}' on consecutive scenes {idx - 1}-{idx}.")
            prev_mode = sm

            # 5. Internal template name leak guard
            for field_name in ("headline", "subtext", "badge", "secret_chip"):
                val = str(st.get(field_name) or "")
                for leak in _INTERNAL_LEAKS:
                    if leak in val:
                        score -= 12.0
                        issues.append(f"Internal template leak '{leak}' in scene {idx}.{field_name}.")
                        st[field_name] = val.replace(leak, "").strip()
                        repaired = True

        return max(0.0, min(100.0, round(score, 1))), issues, hints, repaired

    (score, issues, hints, repaired), elapsed_ms = timed_call(_audit_and_fix)
    verdict = AgentVerdict(
        stage="scene_sync",
        agent_name="Scene Sync Verifier",
        target_id=f"script_{script_id or 0}",
        score=score,
        passed=score >= 70.0,
        issues=issues[:8],
        repair_hint=" | ".join(hints[:4]),
        repaired=repaired,
        latency_ms=elapsed_ms,
        model_used="brand_sync+structure_gate",
        cost_tier="free_local",
    )
    record_agent_verdict(verdict, script_id=script_id, job_id=job_id)
    return stages, verdict
