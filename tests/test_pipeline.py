"""Core unit & integration tests for Projukti Reels backend, DB split, pHash guard, and API."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from agent.publisher import publish_render
from agent.qc_agent import compute_phash_signature
from agent.scraper import extract_word_candidates
from agent.script_gen import _enforce_safety_constraints
from api.main import app
from core.db import DuckDBAnalytics, SQLiteStore, utcnow_iso
from core.models import GeneratedScript, SceneDraft


def test_sqlite_wal_and_duckdb_analytics(tmp_path: Path) -> None:
    sql_db = SQLiteStore(tmp_path / "test.db")
    duck_db = DuckDBAnalytics(tmp_path / "test.duckdb")

    tid = sql_db.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES (?, ?, ?, ?, 'new', ?)",
        ("hackernews", "Apple M1 FFmpeg Speed", "https://example.com/m1", "Hardware accelerated video encoding", utcnow_iso()),
    )
    assert tid > 0

    sub_id = duck_db.insert_subtitle("vid123", "Projukti", "M1 Tech", "en", "local AI automation on Apple M1 GPU")
    words = extract_word_candidates("local AI automation Apple M1 GPU benchmark", topic_id=tid, source_subtitle_id=sub_id)
    inserted = duck_db.insert_word_candidates(words)
    assert inserted > 0

    top = duck_db.top_hook_candidates(limit=5)
    assert len(top) > 0
    assert "phrase" in top[0]


def test_script_safety_enforces_70_30_and_duration_cap() -> None:
    scenes = [
        SceneDraft(
            order_no=i,
            duration_sec=14.0,
            narration_text="Testing long scene duration and broll ratio limits.",
            on_screen_headline=f"Scene {i}",
            template_type="news_headline_card",
            visual_prompt="dark minimalist server room",
            use_broll=True,
        )
        for i in range(1, 7)
    ]
    script = GeneratedScript(
        title="Long Test Reel",
        language="en",
        hook="Watch this tech breakdown",
        seo_description="Demo reel description",
        hashtags=["#Shorts", "#Tech", "#AI"],
        scenes=scenes,
    )
    enforced = _enforce_safety_constraints(script)
    broll_count = sum(1 for s in enforced.scenes if s.use_broll)
    total_dur = sum(s.duration_sec for s in enforced.scenes)
    assert enforced.scenes[0].use_broll is False
    assert broll_count <= 2
    assert total_dur <= 58.5
    assert "#Shorts" in enforced.seo_description


def test_phash_duplicate_guard(tmp_path: Path) -> None:
    p1 = tmp_path / "f1.png"
    p2 = tmp_path / "f2.png"
    img = Image.new("RGB", (200, 200), (15, 23, 42))
    d = ImageDraw.Draw(img)
    d.rectangle([30, 40, 170, 140], fill=(6, 182, 212))
    img.save(p1)
    img.save(p2)

    sig1 = compute_phash_signature([p1])
    sig2 = compute_phash_signature([p2])
    assert sig1 == sig2
    assert len(sig1) > 4


def test_fastapi_health_and_settings_masking() -> None:
    with TestClient(app) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert "counts" in body

        put_res = client.put("/api/settings", json={"updates": {"GEMINI_API_KEY": "sk-test-1234567890"}})
        assert put_res.status_code == 200
        masked = put_res.json()["GEMINI_API_KEY"]["value"]
        assert "1234567890" not in masked
        assert "..." in masked

        # Restore empty key if none was set in env
        if not os.environ.get("GEMINI_API_KEY"):
            client.put("/api/settings", json={"updates": {"GEMINI_API_KEY": ""}})


def test_sandbox_publish_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:

    test_store = SQLiteStore(tmp_path / "pub.db")
    monkeypatch.setattr("agent.publisher.sqlite_store", test_store)

    mp4 = tmp_path / "demo.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    sid = test_store.execute(
        """
        INSERT INTO scripts (title, language, hook, seo_description, hashtags_json, body_json, scene_count, status, created_at, updated_at)
        VALUES ('Demo', 'bn', 'Hook', 'Desc #Shorts', '["#Shorts"]', '{}', 4, 'rendered', ?, ?)
        """,
        (utcnow_iso(), utcnow_iso()),
    )
    rid = test_store.execute(
        """
        INSERT INTO renders (script_id, final_mp4, duration_sec, resolution, qc_score, qc_passed, status, created_at)
        VALUES (?, ?, 42.0, '1080x1920', 92.0, 1, 'qc_passed', ?)
        """,
        (sid, str(mp4), utcnow_iso()),
    )
    pubs = publish_render(render_id=rid, platforms=["youtube", "facebook"], mode="sandbox")
    assert len(pubs) == 2
    assert all(p["status"] == "published_sandbox" for p in pubs)
