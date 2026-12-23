"""Regression tests for multi-page publish cleanup, empty MP4 guard, and retry HTTP 409."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent import publisher
from api.main import app
from core.config import settings
from core.db import sqlite_store


def _setup_publish_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, int, Path]:
    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "pub_fix.db")
    monkeypatch.setattr(settings, "out_dir", tmp_path / "out")
    monkeypatch.setattr(settings, "publish_mode", "live")
    monkeypatch.setattr(settings, "auto_cleanup_after_publish", True)
    sqlite_store.init_schema()

    render_dir = tmp_path / "out" / "renders" / "script_1"
    render_dir.mkdir(parents=True, exist_ok=True)
    mp4 = render_dir / "reel.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42test")

    tid = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) "
        "VALUES ('rss', 'AI Test', 'https://ex.com/ai', 'body', 'ranked', '2026-01-01')"
    )
    sid = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, created_at, updated_at) "
        "VALUES (?, 'AI Command Guide', 'bn', 'hook', '{}', 'desc', '[]', 'tutorial', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    rid = sqlite_store.execute(
        "INSERT INTO renders (script_id, final_mp4, thumbnail_path, duration_sec, resolution, qc_score, qc_passed, status, created_at) "
        "VALUES (?, ?, '', 50.0, '1080x1920', 96.0, 1, 'qc_passed', '2026-01-01')",
        (sid, str(mp4)),
    )
    return sid, rid, mp4


def test_publish_rejects_cleaned_empty_final_mp4(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _sid, rid, _mp4 = _setup_publish_db(tmp_path, monkeypatch)
    sqlite_store.execute("UPDATE renders SET final_mp4 = '', status = 'published_cleaned' WHERE id = ?", (rid,))

    with pytest.raises(FileNotFoundError, match="cleaned up"):
        publisher.publish_render(render_id=rid, platforms=["facebook"], mode="live")

    pub_id = sqlite_store.execute(
        "INSERT INTO publications (render_id, platform, mode, status, error_message) VALUES (?, 'facebook', 'live', 'failed', 'old')",
        (rid,),
    )
    client = TestClient(app)
    resp = client.post(f"/api/publish/{pub_id}/retry?background=true")
    assert resp.status_code == 409
    assert "cleaned up" in resp.json()["detail"].lower()

    resp_pub = client.post("/api/publish", json={"render_id": rid, "platforms": ["facebook"], "background": True})
    assert resp_pub.status_code == 409


def test_autopilot_publishes_all_destinations_before_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _sid, rid, mp4 = _setup_publish_db(tmp_path, monkeypatch)
    sqlite_store.set_setting("AUTO_CLEANUP_AFTER_PUBLISH", "true", is_secret=False)
    sqlite_store.set_setting("PUBLISH_MODE", "live", is_secret=False)

    d_ids: list[int] = []
    for name in ("Page One", "Page Two", "Page Three"):
        did = sqlite_store.execute(
            "INSERT INTO destinations (name, dest_type, external_id, access_token, daily_limit, enabled, created_at) "
            "VALUES (?, 'facebook_page', ?, 'tok_test', 10, 1, '2026-01-01')",
            (name, f"pg_{name.replace(' ', '_')}"),
        )
        d_ids.append(did)
    sqlite_store.set_setting("DEFAULT_PUBLISH_DEST_IDS", json.dumps(d_ids), is_secret=False)

    rule_id = sqlite_store.execute(
        "INSERT INTO autopilot_rules (name, enabled, language, destination_ids_json, cooldown_days, auto_first_comment, created_at) "
        "VALUES ('Daily Multi-Page', 1, 'any', ?, 3, 0, '2026-01-01')",
        (json.dumps(d_ids),),
    )

    uploaded_sizes: list[int] = []

    def fake_fb_live(mp4_path: Path, description: str, page_id=None, access_token=None, thumb_path=None, progress_cb=None):
        uploaded_sizes.append(len(mp4_path.read_bytes()))
        return f"vid_{page_id}", f"https://www.facebook.com/reel/vid_{page_id}"

    monkeypatch.setattr(publisher, "_publish_facebook_live", fake_fb_live)

    out = publisher.run_autopilot_rule(rule_id)
    assert out["published"] == 3
    assert all(r["status"] == "published" for r in out["results"])
    assert len(uploaded_sizes) == 3
    # Cleanup only ran AFTER all 3 succeeded
    assert not mp4.exists()
    row = sqlite_store.query_one("SELECT status, final_mp4 FROM renders WHERE id = ?", (rid,))
    assert row["status"] == "published_cleaned"
    assert row["final_mp4"] == ""


def test_first_comment_includes_verified_tool_link_and_skips_rss_redirects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "cmt_fix.db")
    sqlite_store.init_schema()
    monkeypatch.setattr(publisher.ai_router, "has_gemini", lambda: False)

    t_gh = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) "
        "VALUES ('github_trending', 'debpalash/VoiceStudio (Python): Local voice studio', 'https://github.com/debpalash/VoiceStudio', 'voice cloning', 'ranked', '2026-01-01')"
    )
    s_gh = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, created_at, updated_at) "
        "VALUES (?, 'VoiceStudio Local AI Voice', 'bn', 'Free local ElevenLabs', '{}', 'desc', '[]', 'tutorial', '2026-01-01', '2026-01-01')",
        (t_gh,),
    )
    cmt_gh = publisher._build_default_first_comment(
        sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (s_gh,))
    )
    assert "debpalash/VoiceStudio" in cmt_gh
    assert "https://github.com/debpalash/VoiceStudio" in cmt_gh
    assert "uniquestorebd" not in cmt_gh.lower()

    t_rss = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) "
        "VALUES ('gnews_ai', 'OpenAI New Update - The Verge', 'https://news.google.com/rss/articles/CBMi123456', 'news', 'ranked', '2026-01-01')"
    )
    s_rss = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, created_at, updated_at) "
        "VALUES (?, 'OpenAI New Update', 'bn', 'Update', '{}', 'desc', '[]', 'news', '2026-01-01', '2026-01-01')",
        (t_rss,),
    )
    cmt_rss = publisher._build_default_first_comment(
        sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (s_rss,))
    )
    assert "news.google.com/rss" not in cmt_rss
    assert "OpenAI New Update" in cmt_rss
