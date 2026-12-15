"""Core unit & integration tests for Projukti Reels backend, DB split, pHash guard, and API."""

from __future__ import annotations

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


def test_fastapi_health_and_settings_masking(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_store = SQLiteStore(tmp_path / "health.db")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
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
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)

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
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)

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
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)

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
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.voice_stylist.sqlite_store", test_store)
    monkeypatch.setattr("core.ai_router.sqlite_store", test_store)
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
    # Fail-fast circuit breaker guarantees Gemini is probed ONCE (0.0s overhead on scenes 2-4!)
    assert gemini_calls == 1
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
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)

    assert _resolve_live_voice("bn-in-assistant-1") == "Kore"
    assert _resolve_live_voice("Kore") == "Kore"
    assert _resolve_live_voice("Puck") == "Puck"
    assert _resolve_live_voice("bn-in-podcaster-1") == "bn-in-podcaster-1"

    async def _noop_loop(self) -> None:
        return None

    monkeypatch.setattr("api.worker.PipelineWorker._loop", _noop_loop)

    for mood in ("neutral", "excited", "warm", "sad", "angry", "loud", "suspense"):
        assert mood in EMOTION_PROFILES
    assert _humanize_gemini_text("খুব কষ্টের দিন ছিল", language="bn", emotion="sad").startswith("<sigh>")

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
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("engine.tts.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("core.ai_router.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("engine.tts.settings.out_dir", tmp_path / "out")

    assert _infer_voice_gender("Kore", "Kore") == "female"
    assert _infer_voice_gender("Zephyr", "Zephyr") == "female"
    assert _infer_voice_gender("piper:bn_BD:12", "Kore") == "female"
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

