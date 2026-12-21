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
            hook_variant="৯০% মানুষ এটা জানত না! মাত্র ৮৯০ টাকায়",
            ingest_group=sid,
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
        assert any(v["ingest_group"] == sid for v in analytics["reach"]["by_variant"])
        assert analytics["reach"]["by_hour"][0]["hour"] == 21


def test_pro_editor_silence_trim_upload_storage_cleanup_and_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    test_store = SQLiteStore(tmp_path / "pro.db")
    monkeypatch.setattr("api.main.sqlite_store", test_store)
    monkeypatch.setattr("api.worker.sqlite_store", test_store)
    monkeypatch.setattr("agent.script_gen.sqlite_store", test_store)
    monkeypatch.setattr("agent.hook_extractor.sqlite_store", test_store)
    monkeypatch.setattr("agent.video_ingestor.sqlite_store", test_store)
    monkeypatch.setattr("api.main.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("api.main.settings.assets_dir", tmp_path / "assets")
    monkeypatch.setattr("agent.script_gen.settings.out_dir", tmp_path / "out")
    monkeypatch.setattr("api.main.ai_router.has_gemini", lambda: False)
    monkeypatch.setattr("agent.script_gen.ai_router.has_gemini", lambda: False)

    # 1. Create a vertical 720x1280 video with speech-tone + 1.2s middle silence + speech-tone
    src_mp4 = tmp_path / "sample_pro.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#06B6D4:s=720x1280:d=5.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.8",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo:d=1.4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=520:duration=1.8",
            "-filter_complex",
            "[1:a][2:a][3:a]concat=n=3:v=0:a=1[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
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

    from engine.clipper import build_reframe_vf, detect_active_intervals, extract_reframed_clip

    # Vertical source with auto_fill should NOT shrink into blur_pad box
    vf_vert = build_reframe_vf("auto_fill", src_width=720, src_height=1280)
    assert "boxblur" not in vf_vert
    assert "crop=1080:1920" in vf_vert

    intervals = detect_active_intervals(src_mp4, 0.0, 5.0)
    assert len(intervals) >= 2  # Silence in middle split cleanly

    trimmed_clip = tmp_path / "trimmed_pro.mp4"
    out_mp4, out_wav = extract_reframed_clip(
        src_mp4,
        start_sec=0.0,
        end_sec=5.0,
        out_mp4=trimmed_clip,
        framing_mode="auto_fill",
        trim_silence=True,
        enhance_quality=True,
        pace_speed=1.05,
        master_voice=True,
    )
    assert out_mp4.exists()
    assert out_wav is not None and out_wav.exists()
    assert not (tmp_path / "_segs_trimmed_pro").exists()

    with TestClient(app) as client:
        # 2. Configure shop settings generically (brand-agnostic) & set up defaults
        set_res = client.put(
            "/api/settings",
            json={
                "updates": {
                    "SHOP_NAME": "Unique Store BD",
                    "SHOP_URL": "https://uniquestorebd.top/",
                    "DEFAULT_HASHTAGS": "#UniqueStoreBD #Bangladesh #Reels #SmartGadgets #Viral",
                }
            },
        )
        assert set_res.status_code == 200
        st_res = client.post("/api/commerce/setup-shop")
        assert st_res.status_code == 200
        assert st_res.json()["shop_url"] == "https://uniquestorebd.top/"

        # 3. Upload local video file synchronously via API
        up_res = client.post(
            "/api/ingest/upload-video",
            data={"title": "Demo Pro Upload", "use_mlx_whisper": "false", "sync": "true"},
            files={"file": ("demo.mp4", src_mp4.read_bytes(), "video/mp4")},
        )
        assert up_res.status_code == 200
        ingest_id = up_res.json()["ingest"]["id"]
        # Simulate Whisper speech detection so pro_video_edit preserves original voice
        meta = json.loads(
            test_store.query_one("SELECT analysis_json FROM source_ingests WHERE id = ?", (ingest_id,))[
                "analysis_json"
            ]
        )
        meta["has_voice"] = True
        test_store.execute(
            "UPDATE source_ingests SET transcript_text = 'Great product demo', analysis_json = ? WHERE id = ?",
            (json.dumps(meta), ingest_id),
        )

        # 4. Generate pro_video_edit script keeping original voice & minimal hook pill
        gen_res = client.post(
            f"/api/ingest/{ingest_id}/generate-reels",
            json={
                "mode": "pro_video_edit",
                "framing_mode": "auto_fill",
                "audio_mix_mode": "source_original",
                "auto_render": False,
                "trim_silence": True,
            },
        )
        assert gen_res.status_code == 200
        sid = gen_res.json()["scripts"][0]["script_id"]
        script_data = client.get(f"/api/scripts/{sid}").json()
        assert script_data["source_mode"] == "pro_video_edit"
        assert script_data["scenes"][0]["template_type"] == "viral_hook_pill"
        assert script_data["scenes"][0]["audio_mix_mode"] == "source_original"

        # 4b. Verify auto-skip captions when source video already has burned-in subtitles
        meta["has_burned_captions"] = True
        test_store.execute(
            "UPDATE source_ingests SET analysis_json = ? WHERE id = ?",
            (json.dumps(meta), ingest_id),
        )
        gen_nocap = client.post(
            f"/api/ingest/{ingest_id}/generate-reels",
            json={
                "mode": "pro_video_edit",
                "framing_mode": "auto_fill",
                "audio_mix_mode": "source_original",
                "auto_render": False,
                "trim_silence": True,
                "burn_captions": None,
            },
        )
        assert gen_nocap.status_code == 200
        sid_nocap = gen_nocap.json()["scripts"][0]["script_id"]
        script_nocap = client.get(f"/api/scripts/{sid_nocap}").json()
        assert script_nocap["burn_captions"] == 0

        # Force burn_captions=True explicitly overrides auto-skip
        gen_forcecap = client.post(
            f"/api/ingest/{ingest_id}/generate-reels",
            json={
                "mode": "pro_video_edit",
                "auto_render": False,
                "burn_captions": True,
            },
        )
        assert gen_forcecap.status_code == 200
        sid_forcecap = gen_forcecap.json()["scripts"][0]["script_id"]
        assert client.get(f"/api/scripts/{sid_forcecap}").json()["burn_captions"] == 1

        # 5. Generate viral post copy
        copy_res = client.post(
            "/api/publish/generate-copy",
            json={"script_id": sid, "target_platform": "facebook_page", "language": "bn"},
        )
        assert copy_res.status_code == 200
        copy_body = copy_res.json()
        assert len(copy_body["title_options"]) == 3
        assert "https://uniquestorebd.top/" not in copy_body["first_comment_cta"]
        assert len(copy_body["first_comment_cta"]) >= 10

        # 6. Storage stats & cleanup keeping final MP4s intact
        rdir = tmp_path / "out" / "renders" / f"script_{sid}"
        (rdir / "clips").mkdir(parents=True, exist_ok=True)
        (rdir / "clips" / "tmp_clip.mp4").write_bytes(b"1" * 2048)
        final_mp4 = rdir / f"projukti_reel_{sid}_abc123.mp4"
        final_mp4.write_bytes(b"2" * 4096)

        stats_before = client.get("/api/storage/stats").json()
        assert stats_before["total_bytes"] > 0

        clean_res = client.post("/api/storage/cleanup", json={"scope": "temp_caches"}).json()
        assert clean_res["deleted_files"] >= 1
        assert final_mp4.exists()
        assert not (rdir / "clips").exists()
