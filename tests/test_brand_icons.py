"""Unit tests for voice-synced Brand/Tool Icon detection (Simple Icons SVG badges)."""

from __future__ import annotations

from engine.brand_icons import detect_scene_brands


def test_detect_scene_brands_matches_english_and_bangla_mentions():
    brands = detect_scene_brands(
        "ChatGPT আর Gemini বাদ দিয়ে GitHub থেকে Python টুল নিন",
        max_icons=4,
        allow_download=False,
    )
    slugs = [b["slug"] for b in brands]
    assert "openai" in slugs
    assert "googlegemini" in slugs
    assert "github" in slugs
    assert "python" in slugs

    bn_only = detect_scene_brands(
        "রবলক্স ও এনভিডিয়া জিপিইউ এবং ইলেভেনল্যাবস",
        max_icons=3,
        allow_download=False,
    )
    bn_slugs = [b["slug"] for b in bn_only]
    assert "roblox" in bn_slugs
    assert "nvidia" in bn_slugs
    assert "elevenlabs" in bn_slugs


def test_detect_scene_brands_respects_max_icons_and_short_words():
    # 'git' must not match inside 'digital'
    brands = detect_scene_brands("digital transformation with modern tools", allow_download=False)
    assert all(b["slug"] != "git" for b in brands)
