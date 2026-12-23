"""Central facade for the 8-Agent Producer-Verifier Council across the entire Reel pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.mix_verifier import verify_mix_and_captions
from agent.publish_verifier import verify_and_clean_publish_payload
from agent.research_verifier import verify_topic_facts
from agent.scene_verifier import verify_and_repair_scene_directions
from agent.visual_qa_agent import verify_script_visuals
from agent.voice_qa_agent import verify_and_repair_script_audio
from core.agent_contracts import (
    AgentVerdict,
    get_verification_mode,
    record_agent_verdict,
    summarize_agent_reports,
)

__all__ = [
    "get_verification_mode",
    "record_agent_verdict",
    "summarize_agent_reports",
    "verify_topic_facts",
    "verify_and_repair_script_audio",
    "verify_and_repair_scene_directions",
    "verify_script_visuals",
    "verify_mix_and_captions",
    "verify_and_clean_publish_payload",
]


def record_script_doctor_verdict(
    *,
    script_id: int,
    score_out_of_50: float,
    issues: list[str],
    model_used: str = "script_doctor_v2",
    repaired: bool = False,
    attempt: int = 1,
    job_id: int | None = None,
) -> AgentVerdict:
    """Normalize Script Doctor's 0-50 score into the unified 0-100 agent_reports ledger."""
    pct_score = round(max(0.0, min(100.0, score_out_of_50 * 2.0)), 1)
    verdict = AgentVerdict(
        stage="script",
        agent_name="Script Doctor & Fact Auditor",
        target_id=f"script_{script_id}",
        score=pct_score,
        passed=score_out_of_50 >= 32.0 and not any("hallucinat" in i.lower() or "boilerplate" in i.lower() for i in issues),
        issues=issues[:8],
        repaired=repaired,
        attempt=attempt,
        model_used=model_used,
        cost_tier="flash",
    )
    record_agent_verdict(verdict, script_id=script_id, job_id=job_id)
    return verdict


def record_executive_qc_verdict(
    *,
    render_id: int,
    script_id: int,
    qc_res: dict[str, Any],
    job_id: int | None = None,
) -> AgentVerdict:
    """Persist final Executive Producer QC verdict into the unified agent_reports ledger."""
    notes = str(qc_res.get("notes") or "")
    issues = [n.strip() for n in notes.split("|") if n.strip() and "all qc checks passed" not in n.lower()]
    verdict = AgentVerdict(
        stage="executive_qc",
        agent_name="Executive Producer QC",
        target_id=f"render_{render_id}",
        score=float(qc_res.get("qc_score") or 0.0),
        passed=bool(qc_res.get("qc_passed")),
        issues=issues[:8],
        repair_hint=str(qc_res.get("fix_script_path") or ""),
        model_used="ffprobe+phash+gemini_qc",
        cost_tier="vision",
    )
    record_agent_verdict(verdict, script_id=script_id, render_id=render_id, job_id=job_id)
    return verdict


def verify_render_mix(
    mp4_path: Path,
    captions_path: Path | None,
    *,
    script_id: int,
    render_id: int,
    job_id: int | None = None,
) -> AgentVerdict:
    return verify_mix_and_captions(
        mp4_path, captions_path, script_id=script_id, render_id=render_id, job_id=job_id
    )
