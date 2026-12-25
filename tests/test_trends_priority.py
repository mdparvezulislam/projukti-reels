"""Unit tests for Trending feed hygiene, HTML unescaping, deduplication, and BD priority sorting."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agent.scraper import _strip_html
from api.main import _dedupe_topic_rows, _topic_priority_score


def test_strip_html_cleans_double_escaped_entities() -> None:
    raw = "ভূমিকম্প অনুভূত হয়েছে।&amp;nbsp; বিস্তারিত আসছে &amp; সতর্ক থাকুন"
    cleaned = _strip_html(raw)
    assert "&nbsp;" not in cleaned
    assert "&amp;" not in cleaned
    assert "বিস্তারিত আসছে & সতর্ক থাকুন" in cleaned


def test_dedupe_topic_rows_collapses_cross_language_earthquake() -> None:
    rows = [
        {"id": 1, "title": "5.1 magnitude earthquake strikes Bangladesh", "priority_score": 100.0},
        {"id": 2, "title": "রাজধানীসহ দেশের বিভিন্ন স্থানে ভূমিকম্প অনুভূত", "priority_score": 98.0},
        {"id": 3, "title": "OpenAI releases new autonomous coding agent", "priority_score": 95.0},
    ]
    out = _dedupe_topic_rows(rows, limit=10)
    assert len(out) == 2
    assert out[0]["id"] == 1
    assert out[1]["id"] == 3


def test_topic_priority_score_boosts_fresh_bd_trends() -> None:
    now = datetime.now(UTC)
    fresh_bd = {
        "source": "gtrends_bd",
        "title": "বাংলাদেশে নতুন AI টুল ভাইরাল",
        "viral_score": 82.0,
        "copyright_risk": 5.0,
        "created_at": (now - timedelta(hours=2)).isoformat(),
    }
    old_global = {
        "source": "techcrunch",
        "title": "Enterprise cloud update",
        "viral_score": 82.0,
        "copyright_risk": 5.0,
        "created_at": (now - timedelta(hours=30)).isoformat(),
    }
    assert _topic_priority_score(fresh_bd, now) > _topic_priority_score(old_global, now) + 20.0
