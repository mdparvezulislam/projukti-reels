"""Shared typed contracts and SQLite persistence helpers for the 8-Agent Verifier Council."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field

from core.config import settings
from core.db import sqlite_store, utcnow_iso
from core.runtime import get_runtime_setting

T = TypeVar("T")

VerificationMode = Literal["strict", "balanced", "off"]

StageKey = Literal[
    "research",
    "script",
    "voice",
    "scene_sync",
    "visual_stock",
    "mix_caption",
    "executive_qc",
    "publish",
]

ALL_STAGE_KEYS: tuple[StageKey, ...] = (
    "research",
    "script",
    "voice",
    "scene_sync",
    "visual_stock",
    "mix_caption",
    "executive_qc",
    "publish",
)


class AgentVerdict(BaseModel):
    """Structured outcome emitted by every Producer/Verifier Agent pair."""

    stage: StageKey
    agent_name: str = Field(min_length=2, max_length=80)
    target_id: str = Field(default="", max_length=80)
    score: float = Field(ge=0.0, le=100.0)
    passed: bool
    issues: list[str] = Field(default_factory=list)
    repair_hint: str = Field(default="", max_length=600)
    repaired: bool = False
    attempt: int = Field(default=1, ge=1, le=5)
    latency_ms: int = Field(default=0, ge=0)
    model_used: str = Field(default="deterministic", max_length=80)
    cost_tier: Literal["free_local", "flash_lite", "flash", "vision"] = "free_local"


class PipelineCouncilSummary(BaseModel):
    """Aggregated scorecard across all 8 specialist stages for a script/render."""

    script_id: int | None = None
    render_id: int | None = None
    mode: VerificationMode = "strict"
    stages_reported: int = 0
    stages_passed: int = 0
    overall_score: float = 0.0
    all_passed: bool = False
    verdicts: list[AgentVerdict] = Field(default_factory=list)


def get_verification_mode() -> VerificationMode:
    """Resolve active verification mode from SQLite settings or .env."""
    raw = str(
        get_runtime_setting("AGENT_VERIFICATION_MODE", settings.agent_verification_mode)
        or "strict"
    ).strip().lower()
    if raw in {"strict", "balanced", "off"}:
        return raw  # type: ignore[return-value]
    return "strict"


def timed_call(fn: Callable[[], T]) -> tuple[T, int]:
    """Run fn and return (result, elapsed_ms)."""
    t0 = time.monotonic()
    res = fn()
    return res, max(0, int(round((time.monotonic() - t0) * 1000)))


def record_agent_verdict(
    verdict: AgentVerdict,
    *,
    topic_id: int | None = None,
    script_id: int | None = None,
    scene_order: int | None = None,
    render_id: int | None = None,
    job_id: int | None = None,
) -> int:
    """Persist an AgentVerdict row to SQLite `agent_reports`."""
    try:
        return sqlite_store.execute(
            """
            INSERT INTO agent_reports (
                stage, agent_name, topic_id, script_id, scene_order, render_id, job_id,
                target_id, score, passed, issues_json, repair_hint, repaired,
                attempt, latency_ms, model_used, cost_tier, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                verdict.stage,
                verdict.agent_name,
                topic_id,
                script_id,
                scene_order,
                render_id,
                job_id,
                verdict.target_id,
                round(float(verdict.score), 1),
                1 if verdict.passed else 0,
                json.dumps(verdict.issues, ensure_ascii=False),
                verdict.repair_hint[:600],
                1 if verdict.repaired else 0,
                int(verdict.attempt),
                int(verdict.latency_ms),
                verdict.model_used[:80],
                verdict.cost_tier,
                utcnow_iso(),
            ),
        )
    except Exception:
        return 0


def _row_to_dict(row: dict[str, Any]) -> dict[str, Any]:
    try:
        issues = json.loads(row.get("issues_json") or "[]")
        if not isinstance(issues, list):
            issues = []
    except Exception:
        issues = []
    return {
        "id": row.get("id"),
        "stage": row.get("stage", ""),
        "agent_name": row.get("agent_name", ""),
        "topic_id": row.get("topic_id"),
        "script_id": row.get("script_id"),
        "scene_order": row.get("scene_order"),
        "render_id": row.get("render_id"),
        "job_id": row.get("job_id"),
        "target_id": row.get("target_id", ""),
        "score": float(row.get("score") or 0.0),
        "passed": bool(row.get("passed")),
        "issues": issues,
        "repair_hint": row.get("repair_hint", ""),
        "repaired": bool(row.get("repaired")),
        "attempt": int(row.get("attempt") or 1),
        "latency_ms": int(row.get("latency_ms") or 0),
        "model_used": row.get("model_used", ""),
        "cost_tier": row.get("cost_tier", "free_local"),
        "created_at": row.get("created_at", ""),
    }


def fetch_agent_reports(
    *,
    script_id: int | None = None,
    render_id: int | None = None,
    limit: int = 120,
) -> list[dict[str, Any]]:
    """Fetch persisted agent verdicts for a script and/or render."""
    if render_id is not None and script_id is None:
        r_row = sqlite_store.query_one("SELECT script_id FROM renders WHERE id = ?", (render_id,))
        if r_row:
            script_id = int(r_row["script_id"])
    clauses: list[str] = []
    params: list[Any] = []
    if render_id is not None and script_id is not None:
        clauses.append("(render_id = ? OR (script_id = ? AND render_id IS NULL))")
        params.extend([render_id, script_id])
    elif render_id is not None:
        clauses.append("render_id = ?")
        params.append(render_id)
    elif script_id is not None:
        clauses.append("script_id = ?")
        params.append(script_id)
    else:
        return []
    where_sql = " AND ".join(clauses)
    rows = sqlite_store.query_all(
        f"SELECT * FROM agent_reports WHERE {where_sql} ORDER BY id DESC LIMIT ?",
        tuple([*params, limit]),
    )
    return [_row_to_dict(r) for r in rows]


def summarize_agent_reports(
    *,
    script_id: int | None = None,
    render_id: int | None = None,
) -> dict[str, Any]:
    """Summarize latest verdict per stage across the 8-agent council."""
    rows = fetch_agent_reports(script_id=script_id, render_id=render_id, limit=200)
    # Latest verdict per (stage, scene_order) so multi-scene stages aggregate fairly
    latest_scene_map: dict[tuple[str, int], dict[str, Any]] = {}
    for r in rows:
        key = (str(r["stage"]), int(r["scene_order"] or 0))
        if key not in latest_scene_map:
            latest_scene_map[key] = r

    by_stage: dict[str, dict[str, Any]] = {}
    for stage in ALL_STAGE_KEYS:
        items = [v for (st, _), v in latest_scene_map.items() if st == stage]
        if not items:
            continue
        avg_score = round(sum(float(i["score"]) for i in items) / len(items), 1)
        all_ok = all(bool(i["passed"]) for i in items)
        repairs = sum(1 for i in items if i["repaired"])
        issues: list[str] = []
        for i in items:
            for iss in i["issues"]:
                if iss and iss not in issues:
                    issues.append(iss)
        by_stage[stage] = {
            "stage": stage,
            "agent_name": items[0]["agent_name"],
            "score": avg_score,
            "passed": all_ok,
            "checks": len(items),
            "repairs": repairs,
            "issues": issues[:6],
            "model_used": items[0]["model_used"],
            "updated_at": items[0]["created_at"],
        }

    reported_list = list(by_stage.values())
    stages_passed = sum(1 for s in reported_list if s["passed"])
    overall = (
        round(sum(float(s["score"]) for s in reported_list) / len(reported_list), 1)
        if reported_list
        else 0.0
    )
    return {
        "script_id": script_id,
        "render_id": render_id,
        "mode": get_verification_mode(),
        "total_stages": len(ALL_STAGE_KEYS),
        "stages_reported": len(reported_list),
        "stages_passed": stages_passed,
        "overall_score": overall,
        "all_passed": len(reported_list) > 0 and stages_passed == len(reported_list),
        "total_repairs": sum(int(s["repairs"]) for s in reported_list),
        "stages": reported_list,
        "reports": rows[:60],
    }
