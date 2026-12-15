"""Tests for YouTube/FB link ingestion, viral hook extraction, 9:16 reframing, e-commerce catalog, multi-page publish, and autopilot."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.hook_extractor import analyze_ingest_for_viral_hooks
from agent.publisher import compute_slot_with_jitter, run_autopilot_rule
from agent.script_gen import generate_scripts_from_ingest
from agent.video_ingestor import _parse_json3_segments, detect_video_platform
from api.main import app
from core.db import DuckDBAnalytics, SQLiteStore, utcnow_iso
from engine.clipper import build_reframe_vf, extract_reframed_clip


def test_video_platform_detection_and_json3_parser() -> None:
    assert detect_video_platform("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "youtube"
    assert detect_video_platform("https://youtu.be/abc123") == "youtube"
    assert detect_video_platform("https://www.facebook.com/reel/123456789") == "facebook"
    assert detect_video_platform("https://fb.watch/xyz999/") == "facebook"

    with pytest.raises(ValueError):
        detect_video_platform("https://example.com/not-supported")

    raw = json.dumps(
        {
            "events": [
                {"tStartMs": 1000, "dDurationMs": 2200, "segs": [{"utf8": "Watch this secret"}]},
                {"tStartMs": 3500, "dDurationMs": 2500, "segs": [{"utf8": "product hack"}]},
            ]
        }
    )
    txt, segs = _parse_json3_segments(raw)
    assert "Watch this secret product hack" == txt
    assert len(segs) == 2
    assert segs[0]["start"] == 1.0


def test_reframe_filter_and_ffmpeg_clip_extract(tmp_path: Path) -> None:
    assert "crop=1080:1920" in build_reframe_vf("smart_crop", 30.0)
    assert "boxblur=24:4" in build_reframe_vf("blur_pad", 50.0)
    assert "overlay=0:806" in build_reframe_vf("split_stack", 50.0)

    src_mp4 = tmp_path / "landscape_src.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#06B6D4:s=1280x720:d=3.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3.0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(src_mp4),
        ],
        check=True,
        capture_output=True,
    )

    out_clip = tmp_path / "reframed.mp4"
    clip_path, wav_path = extract_reframed_clip(
        src_mp4, start_sec=0.2, end_sec=2.8, out_mp4=out_clip, framing_mode="blur_pad"
    )
    assert clip_path.exists()
    assert wav_path is not None and wav_path.exists()

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "json",
            str(clip_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream["width"] == 1080
    assert stream["height"] == 1920


def test_ingest_hook_analysis_and_ab_variant_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    test_store = SQLiteStore(tmp_path / "viral.db")
    monkeypatch.setattr("agent.hook_extractor.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("agent.hook_extractor.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.settings.out_dir", tmp_path / "out")

    # Create tiny synthetic ingested video
    src_mp4 = tmp_path / "fb_reel.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#101624:s=720x1280:d=7.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=520:duration=7.0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(src_mp4),
        ],
        check=True,
        capture_output=True,
    )

    prod_id = test_store.execute(
        """
        INSERT INTO products (name, category, regular_price, offer_price, currency, benefits_json, cta_keyword, order_url, brand_name, created_at, updated_at)
        VALUES ('Portable Blender Pro', 'Kitchen Tech', '1490', '890', 'BDT', '["USB-C", "6 Blades"]', 'DAM', 'https://m.me/demo', 'Projukti Mart', ?, ?)
        """,
        (utcnow_iso(), utcnow_iso()),
    )

    ingest_id = test_store.execute(
        """
        INSERT INTO source_ingests (
            source_url, platform, video_id, title, author, duration_sec,
            local_video_path, transcript_text, analysis_json, status, created_at
        ) VALUES (?, 'facebook', 'fb123', 'Mini Blender Demo', 'Gadget Page', 7.0, ?, ?, ?, 'ingested', ?)
        """,
        (
            "https://www.facebook.com/reel/123",
            str(src_mp4),
            "This mini portable blender crushes ice in 10 seconds.",
            json.dumps({"audio_peaks": [{"start_sec": 0.5, "end_sec": 6.5, "lufs": -14.0}]}),
            utcnow_iso(),
        ),
    )

    analyzed = analyze_ingest_for_viral_hooks(ingest_id, product_id=prod_id)
    assert analyzed["status"] == "analyzed"
    moments = json.loads(analyzed["viral_moments_json"])
    assert len(moments) >= 1

    variants = generate_scripts_from_ingest(
        ingest_id=ingest_id,
        mode="hybrid_hook_clip",
        hook_framework="curiosity_secret",
        framing_mode="blur_pad",
        audio_mix_mode="voiceover_over_ducked_source",
        product_id=prod_id,
        language="bn",
        generate_ab_variants=2,
        moment_index=0,
    )
    assert len(variants) == 2
    assert variants[0]["hook_framework"] != variants[1]["hook_framework"]

    scenes = test_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC",
        (variants[0]["script_id"],),
    )
    assert any(s["source_clip_path"] for s in scenes)
    assert any(s["audio_mix_mode"] == "voiceover_over_ducked_source" for s in scenes)


def test_silent_no_voice_video_ingest_forces_tts_and_uses_scene_cuts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent.video_ingestor import _has_audio_stream

    test_store = SQLiteStore(tmp_path / "silent.db")
    monkeypatch.setattr("agent.hook_extractor.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("agent.hook_extractor.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.settings.out_dir", tmp_path / "out")

    # Create a completely silent (no audio stream) product demo video with a scene transition
    silent_mp4 = tmp_path / "silent_product.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#06B6D4:s=720x1280:d=3.0",
            "-f",
            "lavfi",
            "-i",
            "color=c=#F59E0B:s=720x1280:d=3.0",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(silent_mp4),
        ],
        check=True,
        capture_output=True,
    )
    assert _has_audio_stream(silent_mp4) is False

    ingest_id = test_store.execute(
        """
        INSERT INTO source_ingests (
            source_url, platform, video_id, title, author, duration_sec,
            local_video_path, transcript_text, analysis_json, status, created_at
        ) VALUES (?, 'youtube', 'silent1', 'Silent Gadget Showcase', 'Store', 6.0, ?, '', ?, 'ingested', ?)
        """,
        (
            "https://www.youtube.com/shorts/silent1",
            str(silent_mp4),
            json.dumps({"has_audio_stream": False, "has_voice": False, "audio_peaks": [], "scene_cuts": [3.0]}),
            utcnow_iso(),
        ),
    )

    analyzed = analyze_ingest_for_viral_hooks(ingest_id)
    moments = json.loads(analyzed["viral_moments_json"])
    assert moments[0]["hook_type"] == "Visual Scene Transition"

    scripts = generate_scripts_from_ingest(
        ingest_id=ingest_id,
        mode="hybrid_hook_clip",
        audio_mix_mode="source_original",
        language="bn",
    )
    scenes = test_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC",
        (scripts[0]["script_id"],),
    )
    assert all(s["audio_mix_mode"] == "tts_only" for s in scenes)


def test_ecommerce_multipage_publish_autopilot_and_group_share(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    test_store = SQLiteStore(tmp_path / "commerce.db")
    test_duck = DuckDBAnalytics(tmp_path / "commerce.duckdb")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.publisher.sqlite_store", test_store)
    monkeypatch.setattr("agent.publisher.analytics_db", test_duck)
    monkeypatch.setattr("api.main.analytics_db", test_duck)
    monkeypatch.setattr("agent.publisher.ai_router.has_gemini", lambda: False)

    mp4 = tmp_path / "reel.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    with TestClient(app) as client:
        # 1. Create Product & Destinations (2 Pages + 1 Group)
        p_res = client.post(
            "/api/products",
            json={
                "name": "Smart Watch X9",
                "regular_price": "2500",
                "offer_price": "1590",
                "benefits": ["AMOLED Display", "7-Day Battery"],
                "cta_keyword": "WATCH",
                "order_url": "https://m.me/smartwatch",
            },
        )
        assert p_res.status_code == 200
        pid = p_res.json()["id"]

        d1 = client.post(
            "/api/destinations",
            json={
                "dest_type": "facebook_page",
                "name": "Main Gadget Page",
                "external_id": "111222",
                "access_token": "EAAG_SECRET_TOKEN_123456",
                "daily_limit": 2,
            },
        )
        assert d1.status_code == 200
        assert "123456" not in d1.json()["access_token"]
        page1_id = d1.json()["id"]

        d2 = client.post(
            "/api/destinations",
            json={
                "dest_type": "facebook_page",
                "name": "BD Deals Page",
                "external_id": "333444",
                "access_token": "EAAG_SECOND_TOKEN_999999",
                "daily_limit": 2,
            },
        )
        page2_id = d2.json()["id"]

        g1 = client.post(
            "/api/destinations",
            json={
                "dest_type": "facebook_group",
                "name": "Dhaka Gadgets Buyers Group",
                "url": "https://www.facebook.com/groups/dhakagadgets",
            },
        )
        assert g1.status_code == 200

        # 2. Seed script + QC-passed render
        sid = test_store.execute(
            """
            INSERT INTO scripts (title, language, hook, seo_description, hashtags_json, body_json, scene_count, status, product_id, hook_framework, source_mode, created_at, updated_at)
            VALUES ('Smart Watch X9 Review', 'bn', 'Hook', 'Great watch #Reels', '["#Reels"]', '{}', 4, 'rendered', ?, 'price_offer_shock', 'hybrid_hook_clip', ?, ?)
            """,
            (pid, utcnow_iso(), utcnow_iso()),
        )
        rid = test_store.execute(
            """
            INSERT INTO renders (script_id, final_mp4, duration_sec, resolution, qc_score, qc_passed, status, created_at)
            VALUES (?, ?, 36.0, '1080x1920', 94.0, 1, 'qc_passed', ?)
            """,
            (sid, str(mp4), utcnow_iso()),
        )

        # 3. Publish across both pages in sandbox -> generates first comments + Group Share Kit
        pub_res = client.post(
            "/api/publish",
            json={
                "render_id": rid,
                "destination_ids": [page1_id, page2_id],
                "mode": "sandbox",
                "spin_captions": True,
                "create_group_shares": True,
            },
        )
        assert pub_res.status_code == 200
        results = pub_res.json()["results"]
        assert len(results) == 2
        assert all(r["status"] == "published_sandbox" for r in results)
        assert all(r["first_comment_status"] == "posted_sandbox" for r in results)

        shares = client.get("/api/group-shares").json()
        assert len(shares) == 1
        assert shares[0]["status"] == "pending"

        mark = client.patch(f"/api/group-shares/{shares[0]['id']}", json={"status": "shared"})
        assert mark.status_code == 200
        assert mark.json()["status"] == "shared"

        # 4. Autopilot rule + slot jitter + cooldown verification
        rule_res = client.post(
            "/api/autopilot",
            json={
                "name": "Daily Peak",
                "destination_ids": [page1_id],
                "slots_csv": "09:30,21:30",
                "jitter_minutes": 10,
                "cooldown_days": 5,
            },
        )
        assert rule_res.status_code == 200
        rule_id = rule_res.json()["id"]

        # Because render rid was just posted to page1_id within cooldown_days=5, autopilot skips repeat
        run_res = run_autopilot_rule(rule_id)
        assert run_res["published"] == 0

        # Deterministic jitter check
        s1 = compute_slot_with_jitter(rule_id, "09:30", "2026-12-15", 10)
        s2 = compute_slot_with_jitter(rule_id, "09:30", "2026-12-15", 10)
        assert s1 == s2

        # DuckDB reach analytics check
        test_duck.record_reach_metric(
            publication_id=1,
            render_id=rid,
            hook_framework="price_offer_shock",
            source_mode="hybrid_hook_clip",
            language="bn",
            post_hour_local=21,
            plays=5400,
            reach=4800,
            likes=320,
            comments=85,
            shares=44,
        )
        analytics = client.get("/api/analytics").json()
        assert analytics["reach"]["by_hook"][0]["hook_framework"] == "price_offer_shock"
        assert analytics["reach"]["by_hour"][0]["hour"] == 21
