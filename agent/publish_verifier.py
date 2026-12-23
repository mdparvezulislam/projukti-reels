"""Publish Copy & Link Verifier Agent: checks titles, hashtags, and live verified resource URLs."""

from __future__ import annotations

import re

import httpx

from core.agent_contracts import (
    AgentVerdict,
    get_verification_mode,
    record_agent_verdict,
    timed_call,
)

_URL_RE = re.compile(r"https?://[^\s)\]>]+")
_BLOCKED_DOMAINS: tuple[str, ...] = (
    "news.google.com/rss",
    "custom://",
    "uniquestorebd.top",
    "localhost",
    "127.0.0.1",
)


def _check_url_live(url: str) -> bool:
    try:
        with httpx.Client(timeout=5.0, follow_redirects=True) as client:
            resp = client.head(url)
            if resp.status_code in {405, 403}:
                resp = client.get(url, headers={"Range": "bytes=0-100"})
            return 200 <= resp.status_code < 400
    except Exception:
        return False


def verify_and_clean_publish_payload(
    *,
    title: str,
    caption: str,
    first_comment: str = "",
    render_id: int | None = None,
    script_id: int | None = None,
    check_live_urls: bool = True,
) -> tuple[str, AgentVerdict]:
    """Audit title, caption, hashtags, and first_comment URLs before live social publishing."""
    mode = get_verification_mode()
    if mode == "off":
        return first_comment, AgentVerdict(
            stage="publish",
            agent_name="Publish Copy & Link Verifier",
            target_id=f"render_{render_id or 0}",
            score=100.0,
            passed=True,
            model_used="bypassed",
        )

    def _audit() -> tuple[str, float, list[str], str, bool]:
        issues: list[str] = []
        hints: list[str] = []
        score = 100.0
        clean_comment = str(first_comment or "").strip()
        repaired = False

        if len((title or "").strip()) < 6:
            score -= 22.0
            issues.append("Post title is empty or too short.")
            hints.append("Generate a concise hook title.")
        if len((caption or "").strip()) < 10:
            score -= 18.0
            issues.append("Caption is empty or too short.")

        hashtags = re.findall(r"#[\w\u0980-\u09FF]+", caption or "")
        if len(hashtags) > 10:
            score -= 10.0
            issues.append(f"Too many hashtags ({len(hashtags)}; keep <= 8-10).")

        urls = _URL_RE.findall(clean_comment)
        for url in urls:
            low = url.lower()
            if any(bad in low for bad in _BLOCKED_DOMAINS):
                score -= 25.0
                issues.append(f"Blocked/redirect URL stripped from comment: {url[:60]}")
                clean_comment = clean_comment.replace(url, "").strip()
                repaired = True
                continue
            if check_live_urls and not _check_url_live(url):
                score -= 18.0
                issues.append(f"Unreachable URL stripped from comment: {url[:60]}")
                clean_comment = clean_comment.replace(url, "").strip()
                repaired = True

        # Clean dangling separator spaces left after stripping a URL
        clean_comment = re.sub(r"\s{2,}", " ", clean_comment).strip(" |—-")
        return clean_comment, max(0.0, min(100.0, round(score, 1))), issues, " | ".join(hints), repaired

    (cleaned_comment, score, issues, hint, repaired), elapsed_ms = timed_call(_audit)
    verdict = AgentVerdict(
        stage="publish",
        agent_name="Publish Copy & Link Verifier",
        target_id=f"render_{render_id or 0}",
        score=score,
        passed=score >= 65.0,
        issues=issues,
        repair_hint=hint,
        repaired=repaired,
        latency_ms=elapsed_ms,
        model_used="http_head+copy_gate",
        cost_tier="free_local",
    )
    record_agent_verdict(verdict, script_id=script_id, render_id=render_id)
    return cleaned_comment, verdict
