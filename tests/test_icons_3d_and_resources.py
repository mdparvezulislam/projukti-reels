"""Unit tests for dynamic 3D icons, bottom captions placement, and Daily Resource Bank harvester."""

from __future__ import annotations

from pathlib import Path

from agent.resource_harvester import harvest_resources_from_script
from core.db import SQLiteStore
from engine.fluent_3d_icons import detect_3d_concepts, resolve_3d_icon_asset


def test_detect_3d_concepts_discipline_and_workout_offline(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("engine.fluent_3d_icons.ICONS_3D_DIR", tmp_path / "3d")
    monkeypatch.setattr(
        "engine.fluent_3d_icons.resolve_3d_icon_asset",
        lambda key, allow_download=False: {"key": key, "path": str(tmp_path / f"{key}.svg"), "color": "#fff", "is_3d_png": False},
    )
    hits_en = detect_3d_concepts("Strong discipline and daily workout routine", max_icons=2)
    keys_en = [h["key"] for h in hits_en]
    assert "discipline" in keys_en
    assert "workout" in keys_en

    hits_bn = detect_3d_concepts("প্রতিদিন ডিসিপ্লিন আর ওয়ার্কআউট করলে জীবন বদলে যাবে", max_icons=2)
    keys_bn = [h["key"] for h in hits_bn]
    assert "discipline" in keys_bn
    assert "workout" in keys_bn


def test_resolve_3d_icon_procedural_svg_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("engine.fluent_3d_icons.ICONS_3D_DIR", tmp_path / "3d")
    ic = resolve_3d_icon_asset("discipline", allow_download=False)
    assert Path(ic["path"]).exists()
    assert Path(ic["path"]).read_text(encoding="utf-8").startswith("<svg")


def test_bottom_caption_placement_and_cleanup_wired() -> None:
    render_src = Path("engine/render.py").read_text(encoding="utf-8")
    assert "1480 if is_explainer" in render_src
    assert "cleanup_script_temp_assets(" in render_src
    assert "112 if is_explainer" not in render_src
    tpl_src = Path("engine/templates/explainer_stage.html").read_text(encoding="utf-8")
    assert "pure-90-stage" in tpl_src
    assert "pure-90-micro-label" in tpl_src
    dd_src = Path("engine/templates/deep_dive_stage.html").read_text(encoding="utf-8")
    assert "dd-3d-hero-stage" in dd_src
    assert "dd-90-label" in dd_src


def test_ensure_scene_3d_icons_guarantees_non_empty(tmp_path: Path, monkeypatch) -> None:
    from engine.fluent_3d_icons import ensure_scene_3d_icons

    monkeypatch.setattr("engine.fluent_3d_icons.ICONS_3D_DIR", tmp_path / "3d")
    monkeypatch.setattr(
        "engine.fluent_3d_icons.resolve_3d_icon_asset",
        lambda key, allow_download=True: {"key": key, "path": str(tmp_path / f"{key}.png"), "color": "#fff", "is_3d_png": True},
    )
    icons = ensure_scene_3d_icons("কিছু অজানা সাধারণ বাক্য", stage_mode="follow_cta", scene_index=5)
    assert len(icons) == 1
    assert icons[0]["key"] in {"trophy", "bookmark"}


def test_bangla_word_boundary_prevents_orbit_music_false_positive(tmp_path: Path, monkeypatch) -> None:
    from engine.fluent_3d_icons import build_icon_timeline

    monkeypatch.setattr("engine.fluent_3d_icons.ICONS_3D_DIR", tmp_path / "3d")
    monkeypatch.setattr(
        "engine.fluent_3d_icons.resolve_3d_icon_asset",
        lambda key, allow_download=True: {"key": key, "path": str(tmp_path / f"{key}.png"), "color": "#fff", "is_3d_png": True},
    )
    tl = build_icon_timeline("লো আর্থ অরবিট সার্ভার ও স্যাটেলাইট ডেটা সেন্টার", duration_sec=8.0, max_icons=4)
    keys = [item["key"] for item in tl]
    assert "music" not in keys
    assert "satellite" in keys
    assert "cloud" in keys
    for i in range(1, len(tl)):
        assert tl[i]["at_sec"] >= tl[i - 1]["at_sec"] + 1.0


def test_cleanup_stale_media_cache_respects_ttl(tmp_path: Path, monkeypatch) -> None:
    import os
    import time

    from engine.vfx_assets import cleanup_stale_media_cache

    monkeypatch.setattr("engine.vfx_assets.settings.assets_dir", tmp_path)
    old_stock = tmp_path / "stock" / "script_999"
    old_stock.mkdir(parents=True)
    old_file = old_stock / "clip.mp4"
    old_file.write_bytes(b"x" * 2048)
    old_ts = time.time() - 10 * 86400
    os.utime(old_stock, (old_ts, old_ts))
    os.utime(old_file, (old_ts, old_ts))

    proc_dir = tmp_path / "vfx" / "3d_icons"
    proc_dir.mkdir(parents=True)
    proc_svg = proc_dir / "proc_temp_1234.svg"
    proc_svg.write_text("<svg/>", encoding="utf-8")
    old_svg_ts = time.time() - 20 * 86400
    os.utime(proc_svg, (old_svg_ts, old_svg_ts))

    res = cleanup_stale_media_cache(stock_max_days=7, proc_svg_max_days=14)
    assert res["dirs_removed"] >= 1
    assert res["files_removed"] >= 1
    assert not old_stock.exists()
    assert not proc_svg.exists()


def test_daily_resource_bank_harvester(tmp_path: Path, monkeypatch) -> None:
    db = SQLiteStore(tmp_path / "res.db")
    tid = db.execute(
        "INSERT INTO topics (source, title, url, raw_text, status, created_at) VALUES ('github', 'VoiceStudio', 'https://github.com/debpalash/VoiceStudio', 'Open source TTS', 'scripted', '2026-12-25T00:00:00+00:00')"
    )
    sid = db.execute(
        "INSERT INTO scripts (topic_id, title, language, genre, hook, seo_description, body_json, scene_count, status, created_at, updated_at) VALUES (?, 'VoiceStudio Demo', 'bn', 'tech', 'ফ্রি ভয়েস ক্লোনিং টুল!', 'Repo: https://github.com/debpalash/VoiceStudio', '{}', 1, 'rendered', '2026-12-25T00:00:00+00:00', '2026-12-25T00:00:00+00:00')",
        (tid,),
    )
    db.execute(
        "INSERT INTO scenes (script_id, order_no, narration_text, on_screen_headline, visual_prompt, template_type, duration_sec) VALUES (?, 1, 'অজানা নতুন বিষয়', 'কাস্টমশব্দ', 'neon abstract', 'hook_title_card', 4.0)",
        (sid,),
    )
    monkeypatch.setattr("agent.resource_harvester.sqlite_store", db)
    bank = tmp_path / "DAILY_RESOURCE_BANK.md"
    res = harvest_resources_from_script(sid, bank_path=bank)
    assert res["added"] >= 2
    txt = bank.read_text(encoding="utf-8")
    assert "https://github.com/debpalash/VoiceStudio" in txt
    assert "ফ্রি ভয়েস ক্লোনিং টুল!" in txt
    # Running again deduplicates cleanly
    res2 = harvest_resources_from_script(sid, bank_path=bank)
    assert res2["added"] == 0
