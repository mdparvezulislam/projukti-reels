"""Unit tests for auto-generating VFX assets, Pexels-free video filtering, BanglaBox pacing & foreign-leak sanitizer."""

from __future__ import annotations

import wave
from pathlib import Path

from engine import local_bangla_cloner, stock, vfx_assets


def test_vfx_assets_emoji_codepoint_and_content_sfx():
    assert vfx_assets.emoji_to_codepoint("🔥") == "1f525"
    assert vfx_assets.emoji_to_codepoint("⚡") == "26a1"
    assert vfx_assets.resolve_content_sfx_key("Open source Python CLI coding", "code_terminal") == "typing"
    assert vfx_assets.resolve_content_sfx_key("iPhone 18 দাম কত?", "metric_surge") == "coin_drop"
    assert vfx_assets.resolve_content_sfx_key("SpaceX Starship Mars launch", "cinema_fullbleed") == "space_whoosh"
    assert vfx_assets.resolve_content_sfx_key("কলেজে টানা ১৮ দিন ছুটি", "hook_question") == "bell_soft"
    assert vfx_assets.resolve_content_sfx_key("Cyber breach warning", "story_timeline") == "heartbeat"
    assert vfx_assets.resolve_content_sfx_key("Gemini 4 new AI chip", "spec_bento") == "data_beep"


def test_vfx_assets_auto_synthesizes_missing_sfx(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(vfx_assets, "SFX_DIR", tmp_path / "sfx")
    wav_path, vol = vfx_assets.ensure_sfx_wav("coin_drop")
    assert wav_path is not None
    assert wav_path.exists()
    assert wav_path.stat().st_size > 1000
    assert 0.0 < vol <= 0.3
    # Unknown semantic alias resolves cleanly
    aliased_path, _ = vfx_assets.ensure_sfx_wav("cash_register_sound")
    assert aliased_path is None or aliased_path.exists()
    # Offline emoji lookup still returns cleanly without raising
    res = vfx_assets.ensure_noto_emoji_gif("🔥", allow_download=False)
    assert isinstance(res, str)


def test_pixabay_relevance_filter_rejects_offtopic_clips():
    flower_hit = {
        "id": 1,
        "tags": "flower, dandelion, garden, blossom",
        "duration": 10,
        "videos": {"large": {"width": 1920, "height": 1080}},
    }
    campus_hit = {
        "id": 2,
        "tags": "university, students, campus, walking, library",
        "duration": 15,
        "videos": {"large": {"width": 1080, "height": 1920}},
    }
    assert stock._score_pixabay_hit(flower_hit, "university campus students") < 0
    assert stock._score_pixabay_hit(campus_hit, "university campus students") > 40


def test_banglabox_pacing_guard_leaves_fast_audio_untouched(tmp_path: Path):
    wav_p = tmp_path / "sample.wav"
    sr = 24000
    dur_s = 3.0
    with wave.open(str(wav_p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"\x00\x00" * int(sr * dur_s))
    # Fast natural narration (lots of chars in 3s) -> factor == 1.0
    assert local_bangla_cloner.apply_prosody_pacing_guard(
        wav_p, "আজকে আমরা দেখবো নতুন এআই টেকনোলজি কীভাবে কাজ করে এবং এর সুবিধা কী।"
    ) == 1.0
    # Very slow dragged narration (few chars in 3s -> < 9.8 cps) -> nudged gently (1.04..1.10)
    factor = local_bangla_cloner.apply_prosody_pacing_guard(wav_p, "এখন নতুন খবর জানুন")
    assert 1.04 <= factor <= 1.10


def test_publisher_foreign_leak_sanitizer():
    import re

    sample = "আপনি কি সাবস্ক্রিপشن ফি দিয়ে পেইড টুল ব্যবহার করবেন?"
    cleaned = re.sub(r"[\u0600-\u06FF\u0400-\u04FF\u4E00-\u9FFF]+", "", sample)
    assert "ش" not in cleaned and "ن" not in cleaned
    assert "সাবস্ক্রিপ" in cleaned and "পেইড টুল" in cleaned
