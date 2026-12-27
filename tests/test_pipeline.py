"""Core unit & integration tests for Projukti Reels backend, DB split, pHash guard, and API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from agent.publisher import publish_render
from agent.qc_agent import check_phash_duplicate, compute_phash_signature
from agent.scraper import extract_word_candidates
from agent.script_gen import _enforce_safety_constraints
from api.main import app
from core.db import DuckDBAnalytics, SQLiteStore, utcnow_iso
from core.models import GeneratedScript, SceneDraft
from engine.tts import transliterate_bn_for_edge_tts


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
            duration_sec=16.0,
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
    assert 60.0 <= total_dur <= 78.5
    assert "#Shorts" in enforced.seo_description


def test_phash_duplicate_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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

    test_store = SQLiteStore(tmp_path / "phash.db")
    monkeypatch.setattr("agent.qc_agent.sqlite_store", test_store)
    sid1 = test_store.execute(
        """
        INSERT INTO scripts (title, language, hook, seo_description, hashtags_json, body_json, scene_count, status, created_at, updated_at)
        VALUES ('Ep 1', 'bn', 'Hook', 'Desc #Shorts', '["#Shorts"]', '{}', 6, 'rendered', ?, ?)
        """,
        (utcnow_iso(), utcnow_iso()),
    )
    sid2 = test_store.execute(
        """
        INSERT INTO scripts (title, language, hook, seo_description, hashtags_json, body_json, scene_count, status, created_at, updated_at)
        VALUES ('Ep 2', 'bn', 'Hook 2', 'Desc 2 #Shorts', '["#Shorts"]', '{}', 6, 'rendered', ?, ?)
        """,
        (utcnow_iso(), utcnow_iso()),
    )
    test_store.execute(
        """
        INSERT INTO renders (script_id, final_mp4, duration_sec, resolution, phash_signature, qc_score, qc_passed, status, created_at)
        VALUES (?, '/tmp/ep1.mp4', 33.0, '1080x1920', ?, 92.0, 1, 'qc_passed', ?)
        """,
        (sid1, sig1, utcnow_iso()),
    )

    # Hamming distance = 5 (common across explainer_clone episodes sharing the obsidian HUD stage):
    # blocked under strict distance 6, allowed when explainer_clone uses max_distance=3.
    sig_dist5 = sig1[:-2] + f"{(int(sig1[-2:], 16) ^ 0x1F):02x}"
    is_dup_strict, dist5_strict = check_phash_duplicate(sig_dist5, render_id=999, script_id=sid2, max_distance=6)
    assert is_dup_strict is True
    assert dist5_strict == 5

    is_dup_stage, dist5_stage = check_phash_duplicate(sig_dist5, render_id=999, script_id=sid2, max_distance=3)
    assert is_dup_stage is False
    assert dist5_stage == 5

    # True near-duplicate (Hamming distance = 2) remains blocked even at max_distance=3.
    sig_dist2 = sig1[:-2] + f"{(int(sig1[-2:], 16) ^ 0x03):02x}"
    is_dup_close, dist2 = check_phash_duplicate(sig_dist2, render_id=999, script_id=sid2, max_distance=3)
    assert is_dup_close is True
    assert dist2 == 2


def test_fastapi_health_and_settings_masking(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_store = SQLiteStore(tmp_path / "health.db")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)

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


def test_bangla_tts_acronym_transliteration() -> None:
    spoken = transliterate_bn_for_edge_tts("AI দিয়ে HTML এবং MP4 ভিডিও বানান Mac M1 এ!")
    assert "এ আই" in spoken
    assert "এইচ টি এম এল" in spoken
    assert "এম পি ফোর" in spoken
    assert "ম্যাক" in spoken
    assert "এম ওয়ান" in spoken
    assert "AI" not in spoken

    bn_jargon = transliterate_bn_for_edge_tts("এআই পেন্টেসার ও এপিআই ভালনারেবিলিটি")
    assert "এ আই" in bn_jargon
    assert "এ পি আই" in bn_jargon
    assert "সিকিউরিটি দুর্বলতা" in bn_jargon


def test_permanent_delete_render_and_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_store = SQLiteStore(tmp_path / "del.db")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("api.main.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("api.main.settings.assets_dir", tmp_path / "assets")

    out_renders = tmp_path / "out" / "renders" / "script_1"
    out_renders.mkdir(parents=True, exist_ok=True)
    mp4 = out_renders / "projukti_reel_1.mp4"
    thumb = out_renders / "thumb_1.jpg"
    mp4.write_bytes(b"mp4data")
    thumb.write_bytes(b"jpgdata")

    sid = test_store.execute(
        """
        INSERT INTO scripts (title, language, hook, seo_description, hashtags_json, body_json, scene_count, status, created_at, updated_at)
        VALUES ('DelTest', 'bn', 'Hook', 'Desc', '[]', '{}', 1, 'rendered', ?, ?)
        """,
        (utcnow_iso(), utcnow_iso()),
    )
    rid = test_store.execute(
        """
        INSERT INTO renders (script_id, final_mp4, thumbnail_path, duration_sec, resolution, qc_score, qc_passed, status, created_at)
        VALUES (?, ?, ?, 10.0, '1080x1920', 90.0, 1, 'qc_passed', ?)
        """,
        (sid, str(mp4), str(thumb), utcnow_iso()),
    )

    with TestClient(app) as client:
        res = client.delete(f"/api/renders/{rid}")
        assert res.status_code == 200
        assert res.json()["deleted"] is True
        assert not mp4.exists()
        assert not thumb.exists()
        assert test_store.query_one("SELECT id FROM renders WHERE id = ?", (rid,)) is None

        s_res = client.delete(f"/api/scripts/{sid}")
        assert s_res.status_code == 200
        assert test_store.query_one("SELECT id FROM scripts WHERE id = ?", (sid,)) is None

        # Idempotent delete for already-removed render never returns scary 404
        missing_res = client.delete(f"/api/renders/{rid}")
        assert missing_res.status_code == 200
        assert missing_res.json()["deleted"] is True


def test_custom_story_script_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_store = SQLiteStore(tmp_path / "custom.db")
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", lambda *a, **kw: None)

    with TestClient(app) as client:
        res = client.post(
            "/api/scripts/custom",
            json={
                "title": "Raisa and the Fox Story",
                "details": "Raisa walks through a quiet forest. A clever fox blocks the path. Raisa outsmarts the fox with kindness and wisdom.",
                "genre": "story",
                "language": "bn",
                "scene_count": 5,
                "auto_render": False,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["genre"] == "story"
        assert body["scene_count"] == 5
        row = test_store.query_one("SELECT genre, scene_count FROM scripts WHERE id = ?", (body["script_id"],))
        assert row is not None and row["genre"] == "story"


def test_expand_brief_and_custom_empty_details(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_store = SQLiteStore(tmp_path / "expand.db")
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", lambda *a, **kw: None)

    with TestClient(app) as client:
        exp_res = client.post(
            "/api/scripts/expand-brief",
            json={"title": "Raisa and the Clever Fox", "genre": "story", "language": "bn"},
        )
        assert exp_res.status_code == 200
        exp_body = exp_res.json()
        assert len(exp_body["details"]) > 20
        assert exp_body["provider"]

        custom_res = client.post(
            "/api/scripts/custom",
            json={
                "title": "Raisa and the Clever Fox",
                "details": "",
                "genre": "story",
                "language": "bn",
                "scene_count": 5,
                "auto_render": False,
            },
        )
        assert custom_res.status_code == 200
        c_body = custom_res.json()
        assert c_body["scene_count"] == 5
        assert c_body["genre"] == "story"


def test_shared_render_file_reference_and_job_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_store = SQLiteStore(tmp_path / "recovery.db")
    out_renders = tmp_path / "out" / "renders" / "script_1"
    out_renders.mkdir(parents=True, exist_ok=True)
    shared_mp4 = out_renders / "projukti_reel_1_shared.mp4"
    shared_mp4.write_bytes(b"mp4data")

    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("api.main.settings.out_dir", tmp_path / "out")

    sid = test_store.execute(
        """
        INSERT INTO scripts (title, language, hook, seo_description, hashtags_json, body_json, scene_count, status, created_at, updated_at)
        VALUES ('SharedRef', 'bn', 'Hook', 'Desc', '[]', '{}', 1, 'rendered', ?, ?)
        """,
        (utcnow_iso(), utcnow_iso()),
    )
    rid1 = test_store.execute(
        "INSERT INTO renders (script_id, final_mp4, thumbnail_path, duration_sec, resolution, qc_score, qc_passed, status, created_at) VALUES (?, ?, '', 10.0, '1080x1920', 90.0, 1, 'qc_passed', ?)",
        (sid, str(shared_mp4), utcnow_iso()),
    )
    rid2 = test_store.execute(
        "INSERT INTO renders (script_id, final_mp4, thumbnail_path, duration_sec, resolution, qc_score, qc_passed, status, created_at) VALUES (?, ?, '', 10.0, '1080x1920', 92.0, 1, 'qc_passed', ?)",
        (sid, str(shared_mp4), utcnow_iso()),
    )

    # Seed an orphaned 'running' job and a 'queued' job before lifespan starts
    orphaned_job_id = test_store.create_job("render_script", {"script_id": sid})
    test_store.execute(
        "UPDATE jobs SET status = 'running', logs = 'Started prior run' WHERE id = ?",
        (orphaned_job_id,),
    )
    queued_job_id = test_store.create_job("render_script", {"script_id": sid})

    # Prevent background worker loop from spawning real FFmpeg/Playwright during unit test
    async def _noop_loop(self) -> None:
        return None

    monkeypatch.setattr("api.worker.PipelineWorker._loop", _noop_loop)

    with TestClient(app) as client:
        # Orphaned 'running' job should have been marked failed on worker start
        j_res = client.get(f"/api/jobs/{orphaned_job_id}")
        assert j_res.status_code == 200
        assert j_res.json()["status"] == "failed"
        assert "Interrupted by server restart" in j_res.json()["logs"]

        # Deleting first sibling render keeps shared_mp4 intact
        d1 = client.delete(f"/api/renders/{rid1}")
        assert d1.status_code == 200
        assert shared_mp4.exists()

        # Deleting last render removes shared_mp4
        d2 = client.delete(f"/api/renders/{rid2}")
        assert d2.status_code == 200
        assert not shared_mp4.exists()

        # Clear all jobs clears both failed and queued jobs
        clr = client.post("/api/jobs/clear?include_queued=true")
        assert clr.status_code == 200
        assert client.get(f"/api/jobs/{orphaned_job_id}").status_code == 404
        assert client.get(f"/api/jobs/{queued_job_id}").status_code == 404


def test_scene_crud_ai_rewrite_and_tts_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from engine.tts import synthesize_scene_audio

    test_store = SQLiteStore(tmp_path / "studio.db")
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", lambda *a, **kw: None)

    async def _noop_loop(self) -> None:
        return None

    monkeypatch.setattr("api.worker.PipelineWorker._loop", _noop_loop)

    with TestClient(app) as client:
        c_res = client.post(
            "/api/scripts/custom",
            json={
                "title": "Raisa Story Test",
                "details": "Raisa finds a clever fox in the woods.",
                "genre": "story",
                "language": "bn",
                "scene_count": 4,
                "auto_render": False,
            },
        )
        assert c_res.status_code == 200
        sid = c_res.json()["script_id"]

        # Add a 5th scene
        add_res = client.post(f"/api/scripts/{sid}/scenes", json={"instruction": "Happy ending"})
        assert add_res.status_code == 200
        new_scene_id = add_res.json()["scene"]["id"]

        # Move 5th scene up to position 4
        mv_res = client.post(
            f"/api/scripts/{sid}/scenes/{new_scene_id}/move",
            json={"direction": "up"},
        )
        assert mv_res.status_code == 200
        moved = [s for s in mv_res.json()["scenes"] if s["id"] == new_scene_id][0]
        assert moved["order_no"] == 4

        # AI rewrite single scene offline fallback without touching external media
        rw_res = client.post(
            f"/api/scenes/{new_scene_id}/ai-rewrite",
            json={"instruction": "Make punchy finale", "regenerate_media": False},
        )
        assert rw_res.status_code == 200
        assert "Make punchy finale" in rw_res.json()["scene"]["on_screen_subtext"]

        # Delete scene cleanly and renumber back to 4 scenes
        del_res = client.delete(f"/api/scripts/{sid}/scenes/{new_scene_id}")
        assert del_res.status_code == 200
        assert len(del_res.json()["scenes"]) == 4

        # Queue quality-upgraded render
        ren_res = client.post(
            f"/api/renders/start/{sid}",
            json={"quality": "ultra", "tts_provider": "edge"},
        )
        assert ren_res.status_code == 200
        assert ren_res.json()["quality"] == "ultra"

        # Test Gemini TTS -> 3-tier fallback cascade (Piper -> Google HTTP -> Edge-TTS)
        monkeypatch.setattr("engine.tts.ai_router.has_gemini", lambda: True)
        monkeypatch.setattr("engine.tts.settings.assets_dir", tmp_path / "assets")
        monkeypatch.setattr(
            "engine.tts._synthesize_gemini_scene",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("429 RESOURCE_EXHAUSTED")),
        )
        monkeypatch.setattr(
            "engine.tts._synthesize_gemini_31_scene",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline test")),
        )
        monkeypatch.setattr(
            "engine.tts._synthesize_gemini_live_scene",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline test")),
        )
        monkeypatch.setattr(
            "engine.tts._synthesize_google_http_scene",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline test")),
        )

        def _fake_edge(scene_dir, order_no, *args, **kwargs):
            p = scene_dir / f"scene_{order_no:02d}.mp3"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"ID3fake" * 300)
            return p

        monkeypatch.setattr("engine.tts._synthesize_edge_scene", _fake_edge)
        monkeypatch.setattr("engine.tts.probe_duration_sec", lambda p: 4.5)

        sc = test_store.query_one("SELECT * FROM scenes WHERE script_id = ? LIMIT 1", (sid,))
        assert sc is not None
        tts_out = synthesize_scene_audio(sid, sc, "bn", tts_provider="gemini")
        assert tts_out["audio_duration"] == 4.5
        assert tts_out["audio_path"].endswith(".mp3")


def test_voice_persona_management_and_consent_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent.voice_stylist import register_existing_voice

    test_store = SQLiteStore(tmp_path / "voices.db")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.voice_stylist.sqlite_store", test_store)
    monkeypatch.setattr("core.runtime.sqlite_store", test_store)
    monkeypatch.setattr("agent.voice_stylist.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("agent.voice_stylist.ai_router.has_gemini", lambda: False)

    async def _noop_loop(self) -> None:
        return None

    monkeypatch.setattr("api.worker.PipelineWorker._loop", _noop_loop)

    prof = register_existing_voice(
        voice_id="voice_test_bd_style",
        display_name="BD Creator Test",
        style_prompt="Warm energetic Dhaka cadence",
        set_active=True,
    )
    assert prof["voice_id"] == "voice_test_bd_style"

    with TestClient(app) as client:
        res = client.get("/api/voices")
        assert res.status_code == 200
        body = res.json()
        assert body["active_voice"] == "voice_test_bd_style"
        assert any(v["voice_id"] == "voice_test_bd_style" and v["is_active"] for v in body["profiles"])

        act = client.post("/api/voices/bn-in-podcaster-1/activate")
        assert act.status_code == 200
        assert client.get("/api/voices").json()["active_voice"] == "bn-in-podcaster-1"

        # Personal voice replication without both sample + consent returns clean 400/422 validation error
        bad_rep = client.post(
            "/api/voices/replicate",
            json={"display_name": "Bad", "source_audio_b64": "", "consent_audio_b64": ""},
        )
        assert bad_rep.status_code in {400, 422}

        del_res = client.delete("/api/voices/voice_test_bd_style")
        assert del_res.status_code == 200
        assert not any(v["voice_id"] == "voice_test_bd_style" for v in client.get("/api/voices").json()["profiles"])


def test_tts_429_fail_fast_and_parallel_script_synthesis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.ai_router import ai_router
    from engine.tts import synthesize_script_audio

    test_store = SQLiteStore(tmp_path / "fast_tts.db")
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.sqlite_store", test_store)
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("engine.tts.settings.assets_dir", tmp_path / "assets")

    ai_router.clear_tts_cooldown()
    monkeypatch.setattr("core.ai_router.AIRouter.gemini_api_key", lambda self: "test-key")

    class _FakeResp:
        status_code = 429
        text = '{"error":"Rate limit exceeded"}'

    gemini_calls = 0

    def _fake_post(*args, **kwargs):
        nonlocal gemini_calls
        gemini_calls += 1
        return _FakeResp()

    monkeypatch.setattr("core.ai_router.httpx.post", _fake_post)
    monkeypatch.setattr(
        "engine.tts._synthesize_gemini_31_scene",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline test")),
    )
    monkeypatch.setattr(
        "engine.tts._synthesize_gemini_live_scene",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline test")),
    )
    monkeypatch.setattr(
        "engine.tts._synthesize_google_http_scene",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("offline test")),
    )

    def _fake_edge(scene_dir, order_no, *args, **kwargs):
        p = scene_dir / f"scene_{order_no:02d}.mp3"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"ID3fake" * 300)
        return p

    monkeypatch.setattr("engine.tts._synthesize_edge_scene", _fake_edge)
    monkeypatch.setattr("engine.tts.probe_duration_sec", lambda p: 3.5)

    from agent.script_gen import _fallback_story_script, _persist_script

    draft = _fallback_story_script("Fast Test", "Quick fox story", "bn", 4)
    persisted = _persist_script(None, draft, "story", "fallback")
    sid = int(persisted["script_id"])

    out = synthesize_script_audio(sid, tts_provider="auto", voice_override="voice_demo_style")
    assert len(out) == 4
    # Fail-fast circuit breaker probes Gemini 3.8 Flash + Flash-Lite ONCE on Scene 1 (0.0s overhead on scenes 2-4!)
    assert gemini_calls == 2
    assert ai_router.is_tts_rate_limited()
    assert all(r["provider_used"] == "edge_fallback" for r in out)
    ai_router.clear_tts_cooldown()


def test_scene_emotion_persistence_and_profiles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from engine.tts import EMOTION_PROFILES, _humanize_gemini_text, _resolve_live_voice

    test_store = SQLiteStore(tmp_path / "emo.db")
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", lambda *a, **kw: None)

    assert _resolve_live_voice("bn-in-assistant-1") == "Kore"
    assert _resolve_live_voice("Kore") == "Kore"
    assert _resolve_live_voice("Puck") == "Puck"
    assert _resolve_live_voice("bn-in-podcaster-1") == "bn-in-podcaster-1"

    async def _noop_loop(self) -> None:
        return None

    monkeypatch.setattr("api.worker.PipelineWorker._loop", _noop_loop)

    for mood in ("neutral", "excited", "warm", "sad", "angry", "loud", "suspense"):
        assert mood in EMOTION_PROFILES
    assert _humanize_gemini_text("খুব কষ্টের দিন ছিল...", language="bn", emotion="sad") == "খুব কষ্টের দিন ছিল,"

    with TestClient(app) as client:
        res = client.post(
            "/api/scripts/custom",
            json={
                "title": "Emotion Story",
                "details": "Happy start, angry conflict, sad ending.",
                "genre": "story",
                "language": "bn",
                "scene_count": 4,
                "auto_render": False,
            },
        )
        assert res.status_code == 200
        sid = res.json()["script_id"]
        scenes = client.get(f"/api/scripts/{sid}").json()["scenes"]
        first_id = scenes[0]["id"]

        for mood in ("angry", "sad", "loud"):
            patch = client.patch(f"/api/scenes/{first_id}", json={"emotion": mood})
            assert patch.status_code == 200
            assert patch.json()["emotion"] == mood


def test_gender_inference_pure_gemini_live_and_voice_propagation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.ai_router import ai_router
    from engine.tts import _infer_voice_gender, synthesize_scene_audio

    test_store = SQLiteStore(tmp_path / "voice_prop.db")
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", lambda *a, **kw: None)
    monkeypatch.setattr("core.ai_router.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("engine.tts.settings.out_dir", tmp_path / "out")

    assert _infer_voice_gender("Kore", "Kore") == "female"
    assert _infer_voice_gender("Zephyr", "Zephyr") == "female"
    assert _infer_voice_gender("bn-BD-NabanitaNeural", "Kore") == "female"
    assert _infer_voice_gender("Puck", "Puck") == "male"
    assert _infer_voice_gender("Charon", "Charon") == "male"

    seen: dict[str, str] = {}
    dsp_calls = 0

    def _fake_live_tts(text: str, out_wav: Path, voice_name: str = "Puck", system_instruction: str = "") -> Path:
        seen["voice_name"] = voice_name
        seen["sys"] = system_instruction
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        out_wav.write_bytes(b"RIFF" + b"\x00" * 4000)
        return out_wav

    def _track_dsp(*args, **kwargs) -> None:
        nonlocal dsp_calls
        dsp_calls += 1

    from io import BytesIO

    from PIL import Image

    from engine.stock import _crop_to_portrait_png, _extract_stock_query

    q = _extract_stock_query("Cinematic dark 9:16 vertical forest fox glowing lantern")
    assert "forest" in q and "fox" in q

    buf = BytesIO()
    Image.new("RGB", (800, 600), (18, 45, 72)).save(buf, format="PNG")
    cropped = tmp_path / "cropped.png"
    assert _crop_to_portrait_png(buf.getvalue(), cropped)
    with Image.open(cropped) as out_im:
        assert out_im.size == (1080, 1920)

    seen_31: dict[str, str] = {}

    def _fake_31_tts(
        text: str, out_wav: Path, voice: str = "Puck", style: str = "", gender: str = "male", language: str = "bn"
    ) -> Path:
        seen_31["voice"] = voice
        seen_31["gender"] = gender
        seen_31["style"] = style
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        out_wav.write_bytes(b"RIFF" + b"\x00" * 4000)
        return out_wav

    ai_router._tts_cooldown_until = 9e12
    ai_router._tts31_cooldown_until = 0.0
    monkeypatch.setattr("engine.tts.ai_router.has_gemini", lambda: True)
    monkeypatch.setattr("engine.tts.ai_router.gemini_tts_31", _fake_31_tts)
    monkeypatch.setattr("engine.tts.ai_router.gemini_live_tts", _fake_live_tts)
    monkeypatch.setattr("engine.tts._apply_emotion_dsp", _track_dsp)
    monkeypatch.setattr("engine.tts.probe_duration_sec", lambda p: 4.2)

    from agent.script_gen import _fallback_story_script, _persist_script

    persisted = _persist_script(None, _fallback_story_script("Voice Check", "Plot details", "bn", 4), "story", "fallback")
    sid = int(persisted["script_id"])
    scene = test_store.query_one("SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC LIMIT 1", (sid,))
    assert scene is not None
    scene["emotion"] = "angry"

    res31 = synthesize_scene_audio(sid, scene, "bn", tts_provider="auto", voice_override="Charon")
    assert res31["provider_used"] == "gemini_31"
    assert seen_31["voice"] == "Charon"
    assert seen_31["gender"] == "male"
    assert "angry" in seen_31["style"]
    assert dsp_calls == 0

    # Verify fallback to Gemini 4 Live preserves gender cue & skips DSP too
    ai_router._tts31_cooldown_until = 9e12
    scene["emotion"] = "sad"
    res = synthesize_scene_audio(sid, scene, "bn", tts_provider="auto", voice_override="Kore")
    assert res["provider_used"] == "gemini_live"
    assert seen["voice_name"] == "Kore"
    assert "নারী" in seen["sys"]
    assert dsp_calls == 0  # Native human Gemini audio is never stretched with FFmpeg atempo
    ai_router.clear_tts_cooldown()


def test_scene_director_bespoke_palettes_and_motifs(monkeypatch: pytest.MonkeyPatch) -> None:
    from agent.scene_director import direct_script_scenes

    monkeypatch.setattr("agent.scene_director.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.scene_director.ai_router.ollama_generate_json", lambda *a, **kw: None)

    scenes = [
        {"order_no": 1, "on_screen_headline": "AI Hacking Threat", "visual_prompt": "cyber security warning dark", "emotion": "angry"},
        {"order_no": 2, "on_screen_headline": "3D Neural Video", "visual_prompt": "3d wireframe model futuristic", "emotion": "excited"},
        {"order_no": 3, "on_screen_headline": "Fast Code Pipeline", "visual_prompt": "python terminal api code", "emotion": "neutral"},
        {"order_no": 4, "on_screen_headline": "Raisa Forest Story", "visual_prompt": "twilight forest lantern", "emotion": "sad"},
    ]
    plan = direct_script_scenes(scenes, "Tech & Story Mix", genre="tech")
    assert len(plan) == 4
    assert plan[1]["motif_name"] == "cyber_shield"
    assert plan[2]["motif_name"] == "wireframe_3d"
    assert plan[3]["motif_name"] == "code_stream"
    assert plan[4]["motif_name"] == "forest_lantern"
    for i in range(1, 4):
        assert plan[i]["palette_name"] != plan[i + 1]["palette_name"]
        assert plan[i]["layout"] != plan[i + 1]["layout"]
        assert "<svg" in plan[i]["motif_svg"]


def test_non_commerce_cta_guard_and_job_progress(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from agent.script_gen import _enforce_safety_constraints, _infer_genre
    from api.main import app
    from core.db import SQLiteStore
    from core.models import GeneratedScript, SceneDraft

    assert _infer_genre("রাইসা ও চালাক শিয়ালের গল্প", "Moral story", "tech") == "story"
    assert _infer_genre("Perplexity Nvidia $35B", "Tech funding", "tech") == "tech"

    dirty = GeneratedScript(
        title="Raisa Fox Story",
        language="bn",
        hook="গল্পের শুরুটা দারুণ ছিল!",
        seo_description="Moral story about Raisa and the clever fox",
        hashtags=["#Shorts", "#BanglaStory", "#Moral"],
        scenes=[
            SceneDraft(order_no=1, duration_sec=4.0, narration_text="নদীর তীরে সুন্দর গ্রামে থাকত রাইসা!", on_screen_headline="শুরু", on_screen_subtext="সাব", template_type="product_showcase_card", visual_prompt="forest fox lantern", motion="zoom_in_fast"),
            SceneDraft(order_no=2, duration_sec=4.0, narration_text="হঠাৎ বনের ভেতর চালাক শিয়াল এলো!", on_screen_headline="শুরু", on_screen_subtext="নতুন মোড়", template_type="news_headline_card", visual_prompt="forest fox glow", motion="pan_up"),
            SceneDraft(order_no=3, duration_sec=4.0, narration_text="বুদ্ধির জোরে রাইসা শিয়ালকে হারিয়ে দিল!", on_screen_headline="চূড়ান্ত মোড়", on_screen_subtext="বুদ্ধির জয়", template_type="news_headline_card", visual_prompt="village night lantern", motion="slide_left"),
            SceneDraft(order_no=4, duration_sec=4.0, narration_text="অর্ডার করতে ইনবক্স করুন বা মেসেজ দিন!", on_screen_headline="এখনই অর্ডার করুন!", on_screen_subtext="দাম জানতে কমেন্ট করুন", template_type="cta_outro_card", visual_prompt="outro sunset glow", motion="static_clean"),
        ],
    )
    clean = _enforce_safety_constraints(dirty, has_product=False)
    assert clean.scenes[0].template_type != "product_showcase_card"
    assert clean.scenes[0].on_screen_headline != clean.scenes[1].on_screen_headline
    assert clean.scenes[1].template_type != clean.scenes[2].template_type
    assert "অর্ডার" not in clean.scenes[3].on_screen_headline
    assert "অর্ডার" not in clean.scenes[3].narration_text

    test_store = SQLiteStore(tmp_path / "jobs.db")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    jid = test_store.create_job("render_script", {"script_id": 1})
    test_store.set_job_progress(jid, 55, "Visuals 3/5", "Halfway rendered")
    j_row = test_store.query_one("SELECT * FROM jobs WHERE id = ?", (jid,))
    assert j_row is not None
    assert j_row["progress_pct"] == 55
    assert j_row["stage_label"] == "Visuals 3/5"

    test_store.execute("UPDATE jobs SET status = 'failed' WHERE id = ?", (jid,))
    with TestClient(app) as client:
        r = client.post(f"/api/jobs/{jid}/retry")
        assert r.status_code == 200
        assert r.json()["retried"] is True
        new_j = client.get(f"/api/jobs/{r.json()['job_id']}").json()
        assert new_j["status"] == "queued"
        assert new_j["progress_pct"] == 0


def test_custom_full_script_and_local_ollama_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent.script_gen import generate_custom_script
    from core.db import SQLiteStore

    test_store = SQLiteStore(tmp_path / "ollama_custom.db")
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)

    seen_ollama: dict[str, str] = {}

    def _fake_ollama(prompt: str, system: str = "", **_kwargs: object) -> dict[str, object]:
        seen_ollama["prompt"] = prompt
        return {
            "title": "Raisa Full Script Local #Shorts",
            "language": "bn",
            "hook": "শুনুন দারুণ গল্প!",
            "seo_description": "Full script local test",
            "hashtags": ["#Shorts", "#BanglaStory", "#Ollama"],
            "scenes": [
                {
                    "order_no": 1,
                    "duration_sec": 4.2,
                    "narration_text": "বিকেলের মিষ্টি রোদে রাইসা বনে গেল!",
                    "on_screen_headline": "গল্পের শুরু",
                    "on_screen_subtext": "রাইসার যাত্রা",
                    "template_type": "hook_title_card",
                    "visual_prompt": "sunlit village forest path girl",
                    "use_broll": False,
                    "motion": "zoom_in_fast",
                    "emotion": "excited",
                },
                {
                    "order_no": 2,
                    "duration_sec": 4.4,
                    "narration_text": "হঠাৎ এক চালাক শিয়াল পথ আটকে দাঁড়াল!",
                    "on_screen_headline": "শিয়ালের ফাঁদ",
                    "on_screen_subtext": "রহস্যময় দেখা",
                    "template_type": "news_headline_card",
                    "visual_prompt": "orange fox peeking behind forest bushes",
                    "use_broll": True,
                    "motion": "zoom_in_slow",
                    "emotion": "suspense",
                },
                {
                    "order_no": 3,
                    "duration_sec": 4.5,
                    "narration_text": "কিন্তু রাইসা বুদ্ধি দিয়ে শিয়ালের চালাকি ধরে ফেলল!",
                    "on_screen_headline": "বুদ্ধির জয়",
                    "on_screen_subtext": "সততার শক্তি",
                    "template_type": "comparison_split_card",
                    "visual_prompt": "sunbeams glowing over woodland trail",
                    "use_broll": True,
                    "motion": "pan_up",
                    "emotion": "warm",
                },
                {
                    "order_no": 4,
                    "duration_sec": 4.0,
                    "narration_text": "গল্পটি ভালো লাগলে চ্যানেলটি ফলো করে কমেন্টে জানান!",
                    "on_screen_headline": "ফলো ও সাবস্ক্রাইব!",
                    "on_screen_subtext": "কমেন্টে আপনার মতামত দিন",
                    "template_type": "cta_outro_card",
                    "visual_prompt": "cozy village twilight glow",
                    "use_broll": False,
                    "motion": "static_clean",
                    "emotion": "excited",
                },
            ],
        }

    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", _fake_ollama)

    res = generate_custom_script(
        title="রাইসা ও চালাক শিয়াল",
        details="Scene 1: রাইসা বনে যায়। Scene 2: শিয়াল আসে। Scene 3: বুদ্ধির জয়। Scene 4: ফলো করুন।",
        genre="story",
        language="bn",
        scene_count=4,
        input_mode="full_script",
        ai_engine="ollama",
    )
    assert res["provider"].startswith("ollama/")
    assert "FULL SCRIPT PRESERVATION" in seen_ollama["prompt"]
    assert res["scene_count"] == 4


def test_dynamic_runtime_settings_health_and_ai_perfect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent.scraper import _get_rss_feeds

    test_store = SQLiteStore(tmp_path / "dyn.db")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.main.analytics_db.db_path", tmp_path / "analytics.duckdb")
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("core.runtime.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", lambda *a, **kw: None)

    async def _noop_loop(self) -> None:
        return None

    monkeypatch.setattr("api.worker.PipelineWorker._loop", _noop_loop)

    with TestClient(app) as client:
        # 1. GET /api/settings returns complete schema with source metadata even before DB writes
        s_init = client.get("/api/settings").json()
        assert "STUDIO_NAME" in s_init
        assert "GEMINI_SCRIPT_MODEL" in s_init
        assert "RSS_FEEDS_JSON" in s_init
        assert s_init["STUDIO_NAME"]["source"] in {"env", "default"}

        # 2. Update dynamic studio, language, TTS, and scraper settings live
        upd = client.put(
            "/api/settings",
            json={
                "updates": {
                    "STUDIO_NAME": "Dynamic Tech Lab",
                    "DEFAULT_LANGUAGE": "en",
                    "DEFAULT_TTS_PROVIDER": "edge",
                    "RSS_FEEDS_JSON": '[["custom_ai", "https://example.com/rss.xml"]]',
                }
            },
        )
        assert upd.status_code == 200
        assert upd.json()["STUDIO_NAME"]["value"] == "Dynamic Tech Lab"
        assert upd.json()["STUDIO_NAME"]["source"] == "db"

        # 3. /api/health dynamically reflects updated defaults & models
        h = client.get("/api/health").json()
        assert h["studio_name"] == "Dynamic Tech Lab"
        assert h["defaults"]["studio_name"] == "Dynamic Tech Lab"
        assert h["defaults"]["language"] == "en"
        assert h["defaults"]["tts_provider"] == "edge"
        assert "script" in h["models"] and "ollama" in h["models"]

        # 4. Dynamic RSS feed override resolves immediately
        assert _get_rss_feeds() == [("custom_ai", "https://example.com/rss.xml")]

        # 5. DELETE /api/settings/{key} reverts override cleanly back to default
        rev = client.delete("/api/settings/STUDIO_NAME")
        assert rev.status_code == 200
        assert rev.json()["STUDIO_NAME"]["source"] != "db"

        # 6. AutoPerfectRequest with auto_render=False works cleanly without missing field errors
        c_res = client.post(
            "/api/scripts/custom",
            json={
                "title": "Dynamic Perfect Test",
                "details": "Scene 1 intro. Scene 2 twist. Scene 3 resolution. Scene 4 outro.",
                "genre": "story",
                "language": "en",
                "scene_count": 4,
                "auto_render": False,
            },
        )
        assert c_res.status_code == 200
        sid = c_res.json()["script_id"]
        ap = client.post(
            f"/api/scripts/{sid}/ai-perfect",
            json={"auto_render": False, "regenerate_voices": False},
        )
        assert ap.status_code == 200
        assert ap.json()["status"] == "completed"


def test_explainer_clone_director_captions_and_template(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import math
    import struct
    import wave

    from agent.scene_director import direct_explainer_clone_scenes, format_locale_digits
    from core.config import settings
    from engine.captions import (
        _align_words_energy_aware,
        _build_caption_chunks,
        collect_timeline_words,
    )

    assert settings.default_gemini_voice == "voice_s96wfse3hn7k"
    assert settings.default_visual_style == "threejs_3d"
    assert format_locale_digits(100, "bn") == "১০০"

    test_store = SQLiteStore(tmp_path / "exp_clone.db")
    monkeypatch.setattr("core.runtime.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("agent.scene_director.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.scene_director.ai_router.ollama_generate_json", lambda *a, **kw: None)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.ollama_generate_json", lambda *a, **kw: None)

    from agent.script_gen import generate_custom_script

    created = generate_custom_script(
        title="এআই এজেন্ট দিয়ে কাজ সহজ করার ৪টি ধাপ",
        details="প্রথমে গোল ঠিক করুন। দ্বিতীয়ত টুল যুক্ত করুন। তৃতীয়ত টেস্ট করুন। শেষে অটোমেশন চালু করুন।",
        genre="tutorial",
        language="bn",
        scene_count=4,
        ai_engine="auto",
    )
    assert created["visual_style"] == "threejs_3d"
    sid = int(created["script_id"])
    script_row = test_store.query_one("SELECT * FROM scripts WHERE id = ?", (sid,))
    assert script_row is not None
    assert script_row["visual_style"] == "threejs_3d"

    scenes = test_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (sid,)
    )
    plan = direct_explainer_clone_scenes(scenes, script_row["title"], genre="tutorial", language="bn")
    assert len(plan) == len(scenes)
    pcts = [plan[int(s["order_no"])]["progress_pct"] for s in scenes]
    assert pcts[0] == 0
    assert pcts[-1] == 100
    assert pcts == sorted(pcts)
    assert plan[int(scenes[0]["order_no"])]["stage_mode"] == "hook_question"
    assert "<svg" in plan[int(scenes[0]["order_no"])]["emblem_svg"]

    # Verify RMS pause-aware word alignment on synthetic 2-burst WAV + top-caption chunking
    wav_path = tmp_path / "speech.wav"
    sr = 16000
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(int(sr * 2.2)):
            t = i / sr
            amp = 0.4 if (0.15 <= t <= 0.85 or 1.25 <= t <= 2.05) else 0.0
            val = int(amp * math.sin(2 * math.pi * 170 * t) * 32767)
            frames.extend(struct.pack("<h", val))
        wf.writeframes(frames)

    aligned = _align_words_energy_aware("প্রথম কথা হলো, কাজটি খুব সহজ।", wav_path, 2.2)
    assert len(aligned) == 6
    assert aligned[0]["start"] < aligned[-1]["start"]

    monkeypatch.setattr("engine.captions.sqlite_store", test_store)
    monkeypatch.setattr("engine.captions.settings.out_dir", tmp_path / "out")
    words, lang = collect_timeline_words(sid, use_mlx_whisper=False)
    assert lang == "bn"
    chunks = _build_caption_chunks(words, style_mode="explainer_top")
    assert chunks[0]["start"] == 0.0
    assert all(1 <= len(c["tokens"]) <= 7 for c in chunks)

    # Verify speech lip-sync RMS mouth frames + Cyrillic typo sanitization + morph cues
    from agent.scene_director import (
        _clean_stage_text,
        build_explainer_cue_timeline,
        extract_speech_mouth_frames,
    )

    mouth = extract_speech_mouth_frames(wav_path, 2.2, fps=12)
    assert len(mouth) == 26
    assert max(mouth) >= 80 and min(mouth) <= 10
    assert _clean_stage_text("ориজিনাল চার্জার", 30, "bn") == "জিনাল চার্জার"
    long_cues = build_explainer_cue_timeline(
        scene_dur=7.5,
        narration_text="এটি একটি দীর্ঘ ব্যাখ্যা",
        stage_payload={"stage_mode": "character_compare", "prev_progress_pct": 0, "progress_pct": 50, "pills": ["ক", "খ"]},
        language="bn",
        word_events=aligned,
    )
    assert any(c.get("morph_emblem") for c in long_cues)
    assert any(c.get("sfx") in {"chime", "woosh", "pop"} for c in long_cues)

    # Verify hyphenated Bangla preservation and mixed EN-BN badge extraction in offline fallback
    hyphen_plan = direct_explainer_clone_scenes(
        scenes[:2], "পকেট সাইজের ই-ইঙ্ক কালার ফটো ফ্রেম", genre="tech", language="bn"
    )
    assert "ই-ইঙ্ক" in hyphen_plan[1]["topic_badge"]
    mixed_plan = direct_explainer_clone_scenes(
        scenes[:2], "Researchers derailed AI — নতুন টেক আপডেট! #Shorts", genre="tech", language="bn"
    )
    assert "নতুন টেক আপডেট" in mixed_plan[1]["topic_badge"]

    # Verify curated 2-voice list, natural Bangla speech normalization, and dynamic per-scene stage layouts
    from agent.voice_stylist import BUILTIN_GEMINI_VOICES

    assert [v["voice_id"] for v in BUILTIN_GEMINI_VOICES] == ["voice_s96wfse3hn7k", "voice_78doznkty8sp"]
    from engine.tts import _humanize_gemini_text

    assert _humanize_gemini_text("AI আর API দিয়ে সহজেই কাজ করুন", language="bn", emotion="neutral") == "AI আর API দিয়ে সহজেই কাজ করুন"
    spoken_num = _humanize_gemini_text("১০০% ফ্রি এবং 2.4x দ্রুত", language="bn", emotion="neutral")
    assert ("একশো শতাংশ" in spoken_num or "১০০ পার্সেন্ট" in spoken_num) and "2 দশমিক 4 গুণ" in spoken_num

    stage_tpl = (Path(__file__).resolve().parent.parent / "engine" / "templates" / "explainer_stage.html").read_text(encoding="utf-8")
    assert "tracker-card" not in stage_tpl
    assert "milestone-grid" not in stage_tpl
    assert "pure-90-stage" in stage_tpl and "pure-90-micro-label" in stage_tpl

    themes_seq = [plan[int(s["order_no"])]["theme_key"] for s in scenes]
    modes_seq = [plan[int(s["order_no"])]["stage_mode"] for s in scenes]
    assert all(themes_seq[i] != themes_seq[i + 1] for i in range(len(themes_seq) - 1))
    assert all(modes_seq[i] != modes_seq[i + 1] for i in range(len(modes_seq) - 1))
    assert not any(m["label"] in {"শুরু", "মূল নিয়ম", "ধাপসমূহ"} for m in plan[1]["milestones"])

    # Verify per-model Gemini TTS cooldown cascades to gemini-3.8-flash-lite-tts on flash-tts 429
    from core.ai_router import AIRouter

    router_probe = AIRouter()
    router_probe._tts_model_cooldowns["gemini-3.8-flash-tts"] = 9e18
    assert router_probe.is_tts_rate_limited() is False
    router_probe._tts_model_cooldowns["gemini-3.8-flash-lite-tts"] = 9e18
    assert router_probe.is_tts_rate_limited() is True


def test_viral_gadget_ranker_enrichment_and_40_80s_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent.ranker import _heuristic_score
    from agent.scraper import DEFAULT_RSS_FEEDS, enrich_topic_with_article

    assert len(DEFAULT_RSS_FEEDS) >= 4
    assert all(src not in {"gsmarena", "9to5mac", "androidauthority"} for src, _ in DEFAULT_RSS_FEEDS)
    feed_names = {name for name, _ in DEFAULT_RSS_FEEDS}
    assert {"theverge", "techcrunch", "arstechnica", "hackernews"} <= feed_names

    gadget_score, _, _ = _heuristic_score(
        {
            "source": "gnews_ai",
            "title": "OpenAI launches autonomous AI coding agent with open-source security scanner",
            "raw_text": "Major AI release, vulnerability patch, free update on GitHub",
        },
        {"ai", "openai", "security"},
    )
    boring_score, _, _ = _heuristic_score(
        {"source": "hackernews", "title": "Skydive", "raw_text": "Quarterly enterprise board member"},
        {"ai", "battery", "snapdragon"},
    )
    assert gadget_score > boring_score + 20.0

    test_store = SQLiteStore(tmp_path / "enrich.db")
    monkeypatch.setattr("agent.scraper.sqlite_store", test_store)
    monkeypatch.setattr("agent.scraper.analytics_db", DuckDBAnalytics(tmp_path / "enrich.duckdb"))

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "text/html; charset=utf-8"}
        text = (
            "<html><head><meta name='description' content='Flagship phone specs summary with 10000mAh cell.'></head>"
            "<body><nav>Menu</nav><article>"
            "<p>OnePlus unveiled the Turbo 7 featuring a massive 10,000mAh silicon-carbon battery and 100W fast charging.</p>"
            "<p>Pricing starts around $449 with Snapdragon 8 series performance, 144Hz OLED display, and dual 50MP cameras.</p>"
            "</article></body></html>"
        )

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url: str):
            return _FakeResp()

    monkeypatch.setattr("agent.scraper.httpx.Client", _FakeClient)
    tid = test_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES (?, ?, ?, ?, 'new', ?)",
        ("gsmarena", "OnePlus Turbo 7", "https://example.com/oneplus-7", "Short teaser", utcnow_iso()),
    )
    enriched = enrich_topic_with_article(tid, min_chars=700)
    assert enriched["enriched"] is True
    assert "10,000mAh silicon-carbon battery" in enriched["raw_text"]
    assert "$449" in enriched["raw_text"]
    assert "Menu" not in enriched["raw_text"]

    # Verify stage metric capture (0°C instead of bare 0) and conversational filler exclusion
    from agent.scene_director import direct_explainer_clone_scenes
    from core.ai_router import ai_router

    monkeypatch.setattr(ai_router, "has_gemini", lambda: False)
    monkeypatch.setattr(ai_router, "ollama_generate_json", lambda *a, **kw: None)
    metric_scenes = [
        {
            "order_no": 1,
            "narration_text": "আচ্ছা দেখেন, নাম্বারস যদি দেখেন এই মেটেরিয়াল 0°C তাপমাত্রায় কাজ করে",
            "on_screen_headline": "0°C সুপারকন্ডাক্টর!",
            "on_screen_subtext": "১০০% লস-ফ্রি পাওয়ার, ম্যাস প্রোডাকশন চ্যালেঞ্জ",
            "visual_prompt": "laboratory close-up macro superconductor sensor",
        },
        {
            "order_no": 2,
            "narration_text": "কিন্তু এখানে একটা টুইস্ট আছে ভাই, কুলিং খরচ ০ টাকা",
            "on_screen_headline": "জিরো কুলিং খরচ",
            "on_screen_subtext": "তরল নাইট্রোজেন লাগে না, সাধারণ রুমেই চলে",
            "visual_prompt": "clean electronics chip board close-up",
        },
    ]
    refined_plan = direct_explainer_clone_scenes(
        metric_scenes, "সুপারকন্ডাক্টর ব্রেকথ্রু 0°C", genre="tech", language="bn"
    )
    assert refined_plan[1]["metric_value"] == "0°C"
    for sc_plan in refined_plan.values():
        joined_pills = " ".join(sc_plan["pills"])
        assert "আচ্ছা দেখেন" not in joined_pills
        assert "নাম্বারস যদি দেখেন" not in joined_pills
        assert "কিন্তু এখানে একটা টুইস্ট" not in joined_pills
        assert sc_plan["stage_title"] not in sc_plan["pills"]

    # Verify Phase 10 Story Arc + Visual-Pack topic diversity + zero fake 2.4x metric + anti-stretch TTS normalization
    from agent.scene_director import _select_visual_pack
    from agent.script_gen import _select_story_arc
    from engine.tts import _humanize_gemini_text

    hw_arc, _ = _select_story_arc("Honor Magic9 Pro Max review", "120Hz OLED 5000mAh smartphone camera", "tech")
    inc_arc, _ = _select_story_arc("Google Suspended GCP Startup", "Project blocked and outage across Firestore", "tech")
    sci_arc, _ = _select_story_arc("0°C Superconductor Breakthrough", "Scientists discovered physics material", "tech")
    assert {hw_arc, inc_arc, sci_arc} == {"flagship_hardware", "incident_drama", "science_breakthrough"}

    pack_hw = _select_visual_pack("Honor Magic9 Pro Max Review", "120Hz OLED battery camera", "tech")
    pack_inc = _select_visual_pack("Google Suspended Entire GCP Startup", "outage server blocked warning", "tech")
    pack_sci = _select_visual_pack("Room Temp Superconductivity at 0°C", "physics scientist material", "tech")
    pack_story = _select_visual_pack("চাষী ও সোনার ডিমের গল্প", "অর্থলোভী মানুষের শিক্ষণীয় গল্প", "story")
    assert len({pack_hw, pack_inc, pack_sci, pack_story}) == 4

    no_stat_scenes = [
        {
            "order_no": 1,
            "narration_text": "গুগল ক্লাউডের হঠাৎ সিদ্ধান্তে ছোট্ট স্টার্টআপ বিপদে পড়ে।",
            "on_screen_headline": "হঠাৎ প্রজেক্ট সাসপেন্ড!",
            "on_screen_subtext": "কোনো ওয়ার্নিং ছাড়াই সার্ভার বন্ধ",
            "visual_prompt": "server datacenter alert dark",
        },
        {
            "order_no": 2,
            "narration_text": "তাৎক্ষণিকভাবে তারা ব্যাকআপ সার্ভারে ট্রাফিক সরিয়ে নেয়।",
            "on_screen_headline": "দ্রুত ব্যাকআপ ব্যবস্থা",
            "on_screen_subtext": "ক্লাউড রিকভারি ও সিস্টেম সুরক্ষা",
            "visual_prompt": "software engineer working dark desk",
        },
    ]
    inc_plan = direct_explainer_clone_scenes(no_stat_scenes, "Google Suspended GCP Startup", genre="tech", language="bn")
    assert inc_plan[1]["visual_pack"] == "breaking_incident"
    assert inc_plan[1]["metric_value"] != "২.৪x"
    assert "BEFORE VS AFTER" not in inc_plan[1]["kicker_label"]

    tight_spoken = _humanize_gemini_text("আচ্ছা দেখেন... এখন 120Hz ডিসপ্লে ও 0°C পাওয়া যাচ্ছে!", language="bn", emotion="sad")
    assert "..." not in tight_spoken and "<sigh>" not in tight_spoken
    assert "120 হার্জ" in tight_spoken and "0 ডিগ্রি সেলসিয়াস" in tight_spoken
    assert _humanize_gemini_text("120Hz OLED ডিসপ্লে", language="bn", emotion="neutral") == "120 হার্জ OLED ডিসপ্লে"
    hw_plan = direct_explainer_clone_scenes(
        [{"order_no": 1, "narration_text": "নতুন ফ্ল্যাগশিপ চিপ", "on_screen_headline": "Snapdragon 8 Elite", "on_screen_subtext": "5.01GHz প্রসেসর", "visual_prompt": "phone chip"}],
        "Honor Magic9 Pro Max smartphone review",
        genre="tech",
        language="bn",
    )
    assert hw_plan[1]["terminal_title"] == "hardware_specs.log"


def test_blueprint_workbench_director_and_template(monkeypatch):
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    from agent.scene_director import direct_blueprint_workbench_scenes
    from core.ai_router import ai_router
    from engine.visuals import TEMPLATES_DIR

    monkeypatch.setattr(ai_router, "has_gemini", lambda: False)
    scenes = [
        {
            "order_no": 1,
            "duration_sec": 5.0,
            "on_screen_headline": "ESP32 PIN",
            "on_screen_subtext": "40 mA MAX vs ~1 A",
            "narration_text": "একটা ESP32 দিয়ে কিভাবে ড্রোন বানানো যায়? কিন্তু ESP32 পিনে 40 mA MAX কারেন্ট দেয় আর মোটরের লাগে ~1 A।",
        },
        {
            "order_no": 2,
            "duration_sec": 5.0,
            "on_screen_headline": "MPU6050",
            "on_screen_subtext": "GYRO + ACCEL",
            "narration_text": "এজন্য ব্যবহার করব MPU6050 সেন্সর, যা ড্রোনকে বাতাসে ব্যালেন্স করবে।",
        },
    ]
    plan = direct_blueprint_workbench_scenes(scenes, "ESP32 Drone Build", genre="tech", language="bn")
    assert len(plan) == 2
    assert plan[1]["step_badge"] == "01"
    assert plan[2]["step_badge"] == "02"
    assert plan[1]["stage_mode"] != plan[2]["stage_mode"]
    assert plan[1]["metric_left_val"] == "40 mA"
    assert plan[1]["metric_right_val"] == "~1 A"
    assert len(plan[1]["sub_cues"]) >= 2

    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    html = env.get_template("blueprint_stage.html").render(
        language="bn",
        fonts={"display": "", "bengali": "", "inter": "", "mono": ""},
        studio_name="Projukti Reels",
        stage=plan[1],
    )
    assert "blueprint-canvas" in html
    assert "hud-callout" in html
    assert "ESP32 PIN" in html


def test_setup_daily_5_automation_endpoint(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from api.main import app
    from core.db import sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_auto5.db")
    sqlite_store.init_schema()
    sqlite_store.execute(
        """
        INSERT INTO destinations (name, dest_type, external_id, access_token, niche, language, daily_limit, default_cta, enabled, created_at)
        VALUES ('My FB Page', 'facebook_page', '12345', 'tok', 'tech', 'bn', 5, '', 1, '2026-01-01T00:00:00Z'),
               ('My YT Channel', 'youtube_channel', 'UC123', '', 'tech', 'bn', 5, '', 1, '2026-01-01T00:00:00Z')
        """
    )

    client = TestClient(app)
    resp = client.post("/api/automation/setup-daily-5", json={"daily_target": 5})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["daily_target"] == 5
    assert len(data["destination_ids"]) == 2
    slots = [s.strip() for s in data["rule"]["slots_csv"].split(",") if s.strip()]
    assert len(slots) >= 10
    assert all(len(s) == 5 and s[2] == ":" for s in slots)

    custom_resp = client.post(
        "/api/automation/setup-daily-5",
        json={"daily_target": 5, "slots_csv": "09:30,13:00,16:30,19:30,22:00"},
    )
    assert custom_resp.status_code == 200
    assert custom_resp.json()["rule"]["slots_csv"] == "09:30,13:00,16:30,19:30,22:00"


def test_dynamic_content_wise_caption_themes(tmp_path, monkeypatch):
    from core.db import sqlite_store
    from engine.captions import _select_caption_theme

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_cap_themes.db")
    sqlite_store.init_schema()
    tid = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES ('rss', 'Demo', 'https://ex.com', 'txt', 'ranked', '2026-01-01')"
    )
    s_ai = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, visual_style, created_at, updated_at) VALUES (?, 'OpenAI GPT-5 Code API', 'bn', 'h', '{}', 'd', '[]', 'tech', 'explainer_clone', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    s_sec = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, visual_style, created_at, updated_at) VALUES (?, 'Major Linux Security Breach', 'bn', 'h', '{}', 'd', '[]', 'tech', 'explainer_clone', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    s_bp = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, visual_style, created_at, updated_at) VALUES (?, 'ESP32 Drone Build', 'bn', 'h', '{}', 'd', '[]', 'tech', 'blueprint_workbench', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    assert _select_caption_theme(s_ai)["active"] == "#22D3EE"
    assert _select_caption_theme(s_sec)["active"] == "#FB7185"
    assert _select_caption_theme(s_bp)["active"] == "#FF5722"


def test_tts_locks_single_consistent_voice_on_drift(tmp_path, monkeypatch):
    from core.db import sqlite_store
    from engine import tts

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_tts_lock.db")
    monkeypatch.setattr(tts.settings, "out_dir", tmp_path / "out")
    sqlite_store.init_schema()
    tid = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES ('rss', 'Demo', 'https://ex.com', 'txt', 'ranked', '2026-01-01')"
    )
    sid = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, visual_style, created_at, updated_at) VALUES (?, 'Demo', 'bn', 'h', '{}', 'd', '[]', 'tech', 'explainer_clone', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    for idx in (1, 2, 3):
        sqlite_store.execute(
            "INSERT INTO scenes (script_id, order_no, duration_sec, narration_text, on_screen_headline, on_screen_subtext, template_type, visual_prompt, use_broll, motion) VALUES (?, ?, 4.0, 'টেস্ট ভয়েস সিন', 'H', 'S', 'hook_title_card', 'p', 0, 'zoom_in_slow')",
            (sid, idx),
        )

    calls = []

    def fake_synth(script_id, scene, language, tts_provider=None, voice_override=None, locked_provider=None):
        ord_no = int(scene["order_no"])
        calls.append((ord_no, tts_provider, locked_provider))
        if tts_provider == "edge":
            prov = "edge"
        else:
            prov = "gemini" if ord_no == 1 else "edge_fallback"
        return {"scene_id": int(scene["id"]), "order_no": ord_no, "audio_path": "", "provider_used": prov}

    monkeypatch.setattr(tts, "synthesize_scene_audio", fake_synth)
    monkeypatch.setattr(tts.ai_router, "has_gemini", lambda: False)
    monkeypatch.setattr("engine.local_bangla_cloner.is_banglabox_available", lambda: False)
    res = tts.synthesize_script_audio(sid, tts_provider="auto")
    assert all(r["provider_used"] == "edge" for r in res)
    assert any(c[1] == "edge" for c in calls)


def test_youtube_oauth_auto_discovery_and_scope_relaxation(tmp_path, monkeypatch):
    import json as _json

    from fastapi.testclient import TestClient

    from api.main import app
    from core import runtime
    from core.config import settings
    from core.db import sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_yt_oauth.db")
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    monkeypatch.setattr(settings, "youtube_client_secrets_path", "")
    sqlite_store.init_schema()

    sec_file = tmp_path / "client_secret.json"
    sec_file.write_text(
        _json.dumps(
            {
                "web": {
                    "client_id": "test-client-id.apps.googleusercontent.com",
                    "project_id": "test-proj",
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "client_secret": "test-secret",
                    "redirect_uris": ["http://127.0.0.1:8000/api/auth/youtube/callback"],
                }
            }
        ),
        encoding="utf-8",
    )
    assert runtime.resolve_youtube_secrets_path() == str(sec_file.resolve())

    client = TestClient(app)
    r_start = client.get("/api/auth/youtube/start")
    assert r_start.status_code == 200
    assert r_start.json()["auth_url"].startswith("https://accounts.google.com/")
    assert sqlite_store.get_setting("YT_OAUTH_CODE_VERIFIER", "") != ""

    import google_auth_oauthlib.flow as g_flow

    def fake_fetch_token(self, **kwargs):
        import os

        assert self.code_verifier
        assert os.environ.get("OAUTHLIB_RELAX_TOKEN_SCOPE") == "1"
        self.oauth2session.token = {
            "access_token": "ya29.fake",
            "refresh_token": "1//fake-refresh",
            "token_type": "Bearer",
            "expires_in": 3600,
            "expires_at": 1999999999,
        }

    monkeypatch.setattr(g_flow.Flow, "fetch_token", fake_fetch_token)
    r_cb = client.get("/api/auth/youtube/callback?code=fake_code&state=abc", follow_redirects=False)
    assert r_cb.status_code == 307
    assert "yt_connected=1" in r_cb.headers["location"]
    assert sqlite_store.get_setting("YOUTUBE_REFRESH_TOKEN", "") == "1//fake-refresh"


def test_trends_categories_and_auto_sync(tmp_path, monkeypatch):
    from datetime import UTC, datetime

    from fastapi.testclient import TestClient

    from agent import script_gen
    from api.main import app
    from api.worker import PipelineWorker
    from core.categories import classify_topic_category
    from core.db import sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_trends.db")
    sqlite_store.init_schema()

    assert classify_topic_category("Critical Chrome Zero-Day Security Breach Alert", source="gnews_security") == "cyber_security"
    assert classify_topic_category("ESP32 MOSFET Drone Controller with Python SDK", source="github_trending") == "coding_diy"
    assert classify_topic_category("NASA SpaceX Mars Rocket Quantum Discovery", source="gnews_sci_us") == "science_space"
    assert classify_topic_category("OpenAI Gemini 4 Agent Release", source="gnews_ai") == "ai_tech"

    fresh_ts = datetime.now(UTC).isoformat()
    sqlite_store.execute(
        """
        INSERT INTO topics (source, title, url, raw_text, category, viral_score, copyright_risk, recommended_angle, status, created_at)
        VALUES
          ('github_trending', 'ESP32 AI Drone Firmware', 'https://ex.com/d1', 'Open source ESP32 drone controller', 'coding_diy', 88.0, 5.0, 'Build DIY drone', 'ranked', ?),
          ('gnews_ai', 'Gemini 4 Flash Agent Launch', 'https://ex.com/a1', 'Fast AI coding agent release', 'ai_tech', 94.0, 5.0, 'Try AI agent', 'ranked', ?),
          ('gsmarena', 'Old Mobile Phone Review', 'https://ex.com/m1', 'Smartphone camera battery review', 'gadgets_mobile', 99.0, 2.0, 'Skip me', 'ranked', '2025-01-01')
        """,
        (fresh_ts, fresh_ts),
    )

    client = TestClient(app)
    r_cat = client.post("/api/trends/category", json={"category": "coding_diy"})
    assert r_cat.status_code == 200
    assert r_cat.json()["active_category"] == "coding_diy"

    r_sum = client.get("/api/trends/summary?category=coding_diy")
    assert r_sum.status_code == 200
    sum_data = r_sum.json()
    assert sum_data["active_category"] == "coding_diy"
    assert len(sum_data["topics"]) == 1
    assert sum_data["topics"][0]["title"] == "ESP32 AI Drone Firmware"
    assert all(c["key"] != "gadgets_mobile" for c in sum_data["categories"])

    # Auto topic selection prioritizes chosen category over higher raw global score in other categories & skips removed mobile category
    monkeypatch.setattr(script_gen.ai_router, "has_gemini", lambda: False)
    monkeypatch.setattr(script_gen.ai_router, "ollama_generate_json", lambda *a, **kw: None)
    monkeypatch.setattr(script_gen, "enrich_topic_with_article", lambda tid, **kw: sqlite_store.query_one("SELECT * FROM topics WHERE id = ?", (tid,)))
    gen_res = script_gen.generate_script_for_topic(topic_id=None, language="bn", genre="tech")
    chosen_topic = sqlite_store.query_one("SELECT title, category FROM topics WHERE id = ?", (gen_res["topic_id"],))
    assert chosen_topic is not None
    assert chosen_topic["category"] == "coding_diy"

    # Startup / periodic trend sync enqueues once when TRENDS_LAST_SYNC_AT is missing & DELETE closes job cleanly
    w = PipelineWorker()
    w._maybe_enqueue_trends_sync()
    queued = sqlite_store.query_all("SELECT id FROM jobs WHERE job_type = 'scrape_and_rank'")
    assert len(queued) == 1
    w._maybe_enqueue_trends_sync()
    assert len(sqlite_store.query_all("SELECT id FROM jobs WHERE job_type = 'scrape_and_rank'")) == 1

    del_resp = client.delete(f"/api/jobs/{queued[0]['id']}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert sqlite_store.query_one("SELECT id FROM jobs WHERE id = ?", (queued[0]["id"],)) is None


def test_background_publish_job_and_auto_defaults(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from api.main import app
    from api.worker import PipelineWorker
    from core.db import sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_bg_pub.db")
    sqlite_store.init_schema()

    mp4 = tmp_path / "reel.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    tid = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES ('rss', 'Demo', 'https://ex.com/p', 'txt', 'ranked', '2026-01-01')"
    )
    sid = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, created_at, updated_at) VALUES (?, 'Demo Reel', 'bn', 'h', '{}', 'desc', '[]', 'tech', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    rid = sqlite_store.execute(
        "INSERT INTO renders (script_id, final_mp4, duration_sec, resolution, qc_score, qc_passed, status, created_at) VALUES (?, ?, 32.0, '1080x1920', 95.0, 1, 'qc_passed', '2026-01-01')",
        (sid, str(mp4)),
    )

    client = TestClient(app)
    d1 = client.post(
        "/api/destinations",
        json={"dest_type": "facebook_page", "name": "Page One", "external_id": "111", "access_token": "tok"},
    ).json()
    d2 = client.post(
        "/api/destinations",
        json={"dest_type": "youtube_channel", "name": "YT Main", "external_id": "UC_1", "access_token": ""},
    ).json()

    # Creating new destinations auto-adds them to defaults
    defs = client.get("/api/publish/defaults").json()
    assert d1["id"] in defs["destination_ids"]
    assert d2["id"] in defs["destination_ids"]

    # Toggling defaults + auto_publish_after_qc persists cleanly
    put_defs = client.put(
        "/api/publish/defaults",
        json={"destination_ids": [d2["id"]], "auto_publish_after_qc": True, "sync_autopilot": True},
    )
    assert put_defs.status_code == 200
    assert put_defs.json()["destination_ids"] == [d2["id"]]
    assert put_defs.json()["auto_publish_after_qc"] is True

    # Background publish queues publish_reel job and worker executes with sandbox upload
    pub_resp = client.post(
        "/api/publish",
        json={"render_id": rid, "destination_ids": [d1["id"], d2["id"]], "mode": "sandbox", "background": True},
    )
    assert pub_resp.status_code == 200
    job_id = pub_resp.json()["job_id"]
    job_row = sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
    assert job_row is not None
    assert job_row["job_type"] == "publish_reel"

    w = PipelineWorker()
    w._execute_job(job_row)
    done_job = sqlite_store.query_one("SELECT status, progress_pct FROM jobs WHERE id = ?", (job_id,))
    assert done_job["status"] == "completed"
    assert done_job["progress_pct"] == 100
    pubs = client.get("/api/publish").json()
    assert len(pubs) == 2
    assert all(p["status"] == "published_sandbox" for p in pubs)


def test_hybrid_cinema_omni_and_pixabay_fallback(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from api.main import app
    from core.config import settings
    from core.db import sqlite_store
    from core.runtime import SETTINGS_SCHEMA
    from engine import stock

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_hybrid_omni.db")
    monkeypatch.setattr(settings, "assets_dir", tmp_path / "assets")
    monkeypatch.setattr(settings, "pexels_api_key", "")
    monkeypatch.setattr(settings, "pixabay_api_key", "pix-test-key")
    sqlite_store.init_schema()

    schema_keys = {s.key for s in SETTINGS_SCHEMA}
    assert "VIDEO_REALISM_TIER" in schema_keys
    assert "PIXABAY_API_KEY" in schema_keys
    assert "OMNI_VIDEO_RESOLUTION" in schema_keys

    client = TestClient(app)
    h = client.get("/api/health").json()
    assert h["defaults"]["video_realism_tier"] in {"hybrid_cinema_hook", "stock_free", "full_omni_ai"}
    assert h["defaults"]["pixabay_configured"] is True

    tid = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES ('rss', 'AI Hardware', 'https://ex.com/h', 'chip', 'ranked', '2026-01-01')"
    )
    sid = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, created_at, updated_at) VALUES (?, 'Hybrid Reel', 'bn', 'h', '{}', 'desc', '[]', 'tech', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    sc_id = sqlite_store.execute(
        "INSERT INTO scenes (script_id, order_no, narration_text, on_screen_headline, on_screen_subtext, visual_prompt, template_type, motion, use_broll, duration_sec) VALUES (?, 1, 'Hello world', 'Hook', 'Sub', 'Futuristic chip macro shot', 'explainer_stage', 'zoom_in_slow', 1, 5.0)",
        (sid,),
    )
    scene_row = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (sc_id,))

    sqlite_store.set_setting("ENABLE_GEMINI_OMNI", "true", is_secret=False)
    monkeypatch.setattr(stock.ai_router, "has_gemini", lambda: True)

    omni_calls: list[dict[str, object]] = []

    def fake_omni(prompt, out_mp4, duration_sec=5, aspect_ratio="9:16", resolution="720p", first_frame_path=None):
        omni_calls.append({"prompt": prompt, "dur": duration_sec, "ar": aspect_ratio, "res": resolution})
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42omni")
        return out_mp4

    monkeypatch.setattr(stock.ai_router, "gemini_generate_video_clip", fake_omni)
    pack = stock.fetch_scene_broll_pack(scene_row, allow_omni=True, realism_tier="hybrid_cinema_hook")
    assert len(omni_calls) == 1
    assert pack[0]["kind"] == "video"
    assert pack[0]["license"] == "gemini_omni_generated"

    # Now simulate Gemini Omni failure -> seamless Pixabay free HD fallback
    def failing_omni(*args, **kwargs):
        raise RuntimeError("Quota exceeded")

    monkeypatch.setattr(stock.ai_router, "gemini_generate_video_clip", failing_omni)
    sc_id2 = sqlite_store.execute(
        "INSERT INTO scenes (script_id, order_no, narration_text, on_screen_headline, on_screen_subtext, visual_prompt, template_type, motion, use_broll, duration_sec) VALUES (?, 2, 'Body text', 'Spec', 'Sub', 'Robotics circuit close up', 'explainer_stage', 'zoom_in_slow', 1, 5.0)",
        (sid,),
    )
    scene_row2 = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (sc_id2,))

    class FakeResp:
        def __init__(self, payload: dict | None = None, content: bytes = b""):
            self._payload = payload or {}
            self.content = content

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None):
            if "pixabay.com/api/videos" in url:
                return FakeResp(
                    {
                        "hits": [
                            {
                                "id": 99123,
                                "pageURL": "https://pixabay.com/videos/id-99123/",
                                "videos": {"large": {"url": "https://cdn.pixabay.com/vid_99123.mp4"}},
                            },
                            {
                                "id": 99124,
                                "pageURL": "https://pixabay.com/videos/id-99124/",
                                "videos": {"large": {"url": "https://cdn.pixabay.com/vid_99124.mp4"}},
                            },
                        ]
                    }
                )
            return FakeResp(content=b"\x00\x00\x00\x18ftypmp42pix")

    monkeypatch.setattr(stock.httpx, "Client", FakeHttpxClient)
    pack2 = stock.fetch_scene_broll_pack(scene_row2, allow_omni=True, realism_tier="hybrid_cinema_hook")
    assert pack2[0]["kind"] == "video"
    assert pack2[0]["license"] == "pixabay_free_license"

    # stock_free skips Omni even if allow_omni=True
    stock_omni_called = False

    def spy_omni(*args, **kwargs):
        nonlocal stock_omni_called
        stock_omni_called = True
        return None

    monkeypatch.setattr(stock, "_fetch_gemini_omni_clip", spy_omni)
    pack3 = stock.fetch_scene_broll_pack(scene_row2, allow_omni=True, realism_tier="stock_free")
    assert stock_omni_called is False
    assert pack3[0]["kind"] == "video"


def test_hybrid_voice_studio_v2_batch_remix_and_tiers(tmp_path, monkeypatch):
    import base64
    import subprocess
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from agent import voice_stylist
    from api.main import app
    from core.config import settings
    from core.db import sqlite_store
    from core.runtime import SETTINGS_SCHEMA
    from engine import tts

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_voice_v2.db")
    monkeypatch.setattr(settings, "out_dir", tmp_path / "out")
    sqlite_store.init_schema()

    schema_keys = {s.key for s in SETTINGS_SCHEMA}
    for k in ("VOICE_REALISM_TIER", "VOICE_CONTINUITY_MODE", "SARVAM_API_KEY", "SARVAM_SPEAKER", "ELEVENLABS_MODEL_ID"):
        assert k in schema_keys

    # Verify Banglish technical normalization keeps <breath> & <short pause> intact
    clean_bn = tts._humanize_gemini_text(
        "<breath> নতুন ফোনে 5000mAh ব্যাটারি আর 120Hz ডিসপ্লে <short pause> এবং iOS সাপোর্ট!",
        language="bn",
    )
    assert "<breath>" in clean_bn
    assert "<short pause>" in clean_bn
    assert "মিলি-অ্যাম্পিয়ার" in clean_bn
    assert "হার্জ" in clean_bn
    assert "আই ও এস" in clean_bn

    # Create a real 4.8s 44.1kHz WAV with silent breaks via FFmpeg to test genuine split + SM7B EQ mastering
    master_sample = tmp_path / "sample_master.wav"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "sine=frequency=220:duration=1.4",
            "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono:d=0.55",
            "-f", "lavfi", "-i", "sine=frequency=330:duration=1.4",
            "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono:d=0.55",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1.4",
            "-filter_complex", "[0:a][1:a][2:a][3:a][4:a]concat=n=5:v=0:a=1[a]",
            "-map", "[a]", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
            str(master_sample),
        ],
        check=True,
        capture_output=True,
    )

    tid = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES ('rss', 'Voice Tech', 'https://ex.com/v', 'txt', 'ranked', '2026-01-01')"
    )
    sid = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, created_at, updated_at) VALUES (?, 'Voice Batch Reel', 'bn', 'h', '{}', 'desc', '[]', 'tech', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    for idx, txt in enumerate(
        (
            "প্রথম অংশে থাকছে 5000mAh ব্যাটারির আসল পরীক্ষা।",
            "দ্বিতীয় অংশে দেখুন 120Hz ডিসপ্লের স্মুথনেস ও পারফরম্যান্স।",
            "সবশেষে সাবস্ক্রাইব করে সাথেই থাকুন।",
        ),
        start=1,
    ):
        sqlite_store.execute(
            "INSERT INTO scenes (script_id, order_no, narration_text, on_screen_headline, on_screen_subtext, visual_prompt, template_type, motion, emotion, duration_sec) VALUES (?, ?, ?, 'H', 'S', 'chip', 'explainer_stage', 'zoom_in_slow', 'neutral', 5.0)",
            (sid, idx, txt),
        )

    batch_calls: list[list[tuple[str, str]]] = []

    def fake_batch_tts(segments, out_wav, voice="voice_s96wfse3hn7k"):
        batch_calls.append(list(segments))
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        out_wav.write_bytes(master_sample.read_bytes())
        return out_wav

    monkeypatch.setattr(tts.ai_router, "has_gemini", lambda: True)
    monkeypatch.setattr(tts.ai_router, "is_tts_rate_limited", lambda: False)
    monkeypatch.setattr(tts.ai_router, "gemini_tts_segments", fake_batch_tts)

    res_batch = tts.synthesize_script_audio(sid, tts_provider="auto", voice_realism_tier="gemini_studio_v2")
    assert len(batch_calls) == 1
    assert len(batch_calls[0]) == 3
    assert len(res_batch) == 3
    assert all(r["provider_used"] == "gemini_batch" for r in res_batch)
    assert all(tts.probe_duration_sec(__import__("pathlib").Path(r["audio_path"])) >= 1.1 for r in res_batch)

    # Verify Voice Remixing & Audition endpoints
    client = TestClient(app)
    health_data = client.get("/api/health").json()
    assert health_data["defaults"]["voice_realism_tier"] == "gemini_studio_v2"
    assert health_data["defaults"]["voice_continuity_mode"] == "batch_unified"

    sample_b64 = base64.b64encode(master_sample.read_bytes()[:4096]).decode("utf-8")

    class FakeVoicesAPI:
        def create(self, **kwargs):
            assert kwargs["voice"]["prompted"]["base_voice"] == "voice_s96wfse3hn7k"
            return SimpleNamespace(
                id="voice_remixed_test123",
                sample_audio=SimpleNamespace(data=sample_b64),
            )

    monkeypatch.setattr(voice_stylist, "_voices_client", lambda: SimpleNamespace(voices=FakeVoicesAPI()))
    monkeypatch.setattr(tts.ai_router, "gemini_tts", lambda **kw: (kw["out_wav"].write_bytes(master_sample.read_bytes()) or kw["out_wav"]))

    rmx = client.post(
        "/api/voices/remix",
        json={
            "base_voice_id": "voice_s96wfse3hn7k",
            "display_name": "Remixed Crisp Studio",
            "instructions": "Slightly deeper and faster Dhaka conversational tone.",
            "gender": "male",
            "language_code": "bn-BD",
            "set_active": True,
        },
    )
    assert rmx.status_code == 200
    assert rmx.json()["profile"]["voice_id"] == "voice_remixed_test123"

    aud = client.post(
        "/api/voices/audition",
        json={"text": "নতুন ভয়েস কোয়ালিটি টেস্ট!", "language": "bn", "voice_realism_tier": "gemini_studio_v2"},
    )
    assert aud.status_code == 200
    assert aud.json()["provider_used"] == "gemini_3.8"
    assert aud.json()["duration_sec"] > 2.0


def test_local_banglabox_fish_and_cartesia_cloners(tmp_path, monkeypatch):
    from pathlib import Path

    from fastapi.testclient import TestClient

    from api.main import app
    from core.config import settings
    from core.db import sqlite_store
    from core.runtime import SETTINGS_SCHEMA
    from engine import local_bangla_cloner, tts

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "test_cloners.db")
    monkeypatch.setattr(settings, "out_dir", tmp_path / "out")
    sqlite_store.init_schema()

    keys = {s.key for s in SETTINGS_SCHEMA}
    for k in ("FISH_API_KEY", "CARTESIA_API_KEY", "BANGLABOX_REFERENCE_WAV", "BANGLABOX_EXAGGERATION"):
        assert k in keys

    # Verify Bangla technical text preparation for pure-Bangla local cloner
    prep = local_bangla_cloner._prepare_bangla_cloner_text("নতুন smartphone এ 5000mAh আর UV light রয়েছে")
    assert "স্মার্টফোন" in prep
    assert "মিলি-অ্যাম্পিয়ার" in prep
    assert "ইউ ভি" in prep

    # Upload a reference speech sample via API
    dummy_wav = b"RIFF" + b"\x00" * 5000
    client = TestClient(app)
    up_resp = client.post(
        "/api/voices/reference-sample",
        files={"file": ("my_voice.wav", dummy_wav, "audio/wav")},
    )
    assert up_resp.status_code == 200
    assert Path(up_resp.json()["reference_wav"]).exists()
    assert sqlite_store.get_setting("BANGLABOX_REFERENCE_WAV", "") != ""

    # Test banglabox_local batch path in synthesize_script_audio when Gemini is cooled down
    tid = sqlite_store.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES ('rss', 'Demo', 'https://ex.com/b', 'txt', 'ranked', '2026-01-01')"
    )
    sid = sqlite_store.execute(
        "INSERT INTO scripts (topic_id, title, language, hook, body_json, seo_description, hashtags_json, genre, created_at, updated_at) VALUES (?, 'Clone Reel', 'bn', 'h', '{}', 'desc', '[]', 'tech', '2026-01-01', '2026-01-01')",
        (tid,),
    )
    for idx in (1, 2):
        sqlite_store.execute(
            "INSERT INTO scenes (script_id, order_no, narration_text, on_screen_headline, on_screen_subtext, visual_prompt, template_type, motion, emotion, duration_sec) VALUES (?, ?, 'এটা বাংলা টেস্ট লাইন।', 'H', 'S', 'chip', 'explainer_stage', 'zoom_in_slow', 'neutral', 4.0)",
            (sid, idx),
        )

    monkeypatch.setattr(local_bangla_cloner, "is_banglabox_available", lambda: True)
    monkeypatch.setattr(tts.ai_router, "has_gemini", lambda: False)
    monkeypatch.setattr(tts, "probe_duration_sec", lambda p: 3.8)
    monkeypatch.setattr(tts, "_apply_condenser_mic_polish", lambda *a, **kw: None)

    def fake_banglabox_batch(items, work_dir, voice_override=None, exaggeration=None):
        outs = []
        for it in items:
            p = Path(it["out_wav"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(dummy_wav)
            outs.append(p)
        return outs

    monkeypatch.setattr(local_bangla_cloner, "synthesize_banglabox_batch", fake_banglabox_batch)
    res_clone = tts.synthesize_script_audio(sid, voice_realism_tier="gemini_studio_v2")
    assert len(res_clone) == 2
    assert all(r["provider_used"] == "banglabox_local" for r in res_clone)



