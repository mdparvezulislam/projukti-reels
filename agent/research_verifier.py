"""Research & Fact Verifier Agent: validates topic factual density before script generation."""

from __future__ import annotations

import re
from typing import Any

from core.agent_contracts import (
    AgentVerdict,
    get_verification_mode,
    record_agent_verdict,
    timed_call,
)

_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?(?:\s*(?:%|GB|TB|MB|Hz|mAh|W|ms|nm|B|M|K|fps|x))?\b", re.IGNORECASE)
_PROPER_RE = re.compile(r"\b[A-Z][a-zA-Z0-9+.#-]{2,20}\b")
_BAD_CLICKBAIT_RE = re.compile(r"\b(you won't believe|shocking secret|doctors hate)\b", re.IGNORECASE)


def verify_topic_facts(
    topic: dict[str, Any],
    *,
    job_id: int | None = None,
) -> AgentVerdict:
    """Verify a candidate topic has real factual substance before invoking Script Writer."""
    mode = get_verification_mode()
    tid = int(topic.get("id") or 0)
    title = str(topic.get("title") or "").strip()
    raw_text = str(topic.get("raw_text") or "").strip()
    url = str(topic.get("url") or "").strip()

    if mode == "off":
        return AgentVerdict(
            stage="research",
            agent_name="Research & Fact Verifier",
            target_id=f"topic_{tid}",
            score=100.0,
            passed=True,
            model_used="bypassed",
        )

    def _audit() -> tuple[float, list[str], str]:
        issues: list[str] = []
        hints: list[str] = []
        score = 100.0
        blob = f"{title} {raw_text}"

        if len(title.split()) < 3:
            score -= 28.0
            issues.append("Headline too short/vague.")
            hints.append("Skip or enrich headline.")
        if len(raw_text) < 120:
            score -= 26.0
            issues.append(f"Thin article body ({len(raw_text)} chars).")
            hints.append("Run enrich_topic_with_article() before scripting.")
        if not url or url.startswith("custom://"):
            if not raw_text or len(raw_text) < 80:
                score -= 20.0
                issues.append("No verifiable source URL or sufficient brief.")
        elif "news.google.com/rss" in url:
            score -= 8.0
            issues.append("RSS redirect URL; canonical link not yet resolved.")

        num_hits = _NUMBER_RE.findall(blob)
        proper_hits = {w for w in _PROPER_RE.findall(blob) if w.lower() not in {"the", "and", "for", "with", "new"}}
        if not num_hits and len(proper_hits) < 3:
            score -= 22.0
            issues.append("Few concrete fact anchors (numbers/specs/named entities).")
            hints.append("Fetch fuller source details to avoid generic AI script.")

        if _BAD_CLICKBAIT_RE.search(title):
            score -= 18.0
            issues.append("Low-trust clickbait phrasing detected.")

        return max(0.0, min(100.0, round(score, 1))), issues, " | ".join(hints)

    (score, issues, hint), elapsed_ms = timed_call(_audit)
    verdict = AgentVerdict(
        stage="research",
        agent_name="Research & Fact Verifier",
        target_id=f"topic_{tid}",
        score=score,
        passed=score >= 60.0,
        issues=issues,
        repair_hint=hint,
        latency_ms=elapsed_ms,
        model_used="deterministic_fact_gate",
        cost_tier="free_local",
    )
    record_agent_verdict(verdict, topic_id=tid or None, job_id=job_id)
    return verdict
