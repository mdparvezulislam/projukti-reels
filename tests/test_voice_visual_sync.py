"""Tests guaranteeing 1:1 voice-to-visual timestamp sync across all Reel styles."""

from __future__ import annotations

from pathlib import Path

from engine.sync_timeline import (
    align_tier_item_cues,
    find_phrase_spoken_time,
    resync_icon_timeline_with_audio,
)


def test_find_phrase_spoken_time_matches_exact_bangla_onset() -> None:
    words = [
        {"word": "প্রোটিনের", "start": 0.1, "end": 0.9},
        {"word": "জন্য", "start": 0.9, "end": 1.3},
        {"word": "মসুর", "start": 1.35, "end": 1.8},
        {"word": "ডাল", "start": 1.8, "end": 2.2},
        {"word": "ভালো।", "start": 2.2, "end": 2.8},
        {"word": "তার", "start": 3.2, "end": 3.5},
        {"word": "চেয়ে", "start": 3.5, "end": 3.9},
        {"word": "ডিম", "start": 4.1, "end": 4.6},
        {"word": "আরও", "start": 4.6, "end": 5.0},
        {"word": "ভালো।", "start": 5.0, "end": 5.5},
        {"word": "কিন্তু", "start": 6.1, "end": 6.6},
        {"word": "মুরগির", "start": 6.7, "end": 7.3},
        {"word": "ব্রেস্ট", "start": 7.3, "end": 7.9},
        {"word": "সেরা!", "start": 7.9, "end": 8.6},
    ]
    t1 = find_phrase_spoken_time(words, ["মসুর ডাল (রান্না)"], min_sec=0.25, fallback_sec=2.0, duration_sec=9.0)
    t2 = find_phrase_spoken_time(words, ["ডিম (সেদ্ধ)"], min_sec=t1 + 0.5, fallback_sec=4.0, duration_sec=9.0)
    t3 = find_phrase_spoken_time(words, ["মুরগির ব্রেস্ট"], min_sec=t2 + 0.5, fallback_sec=6.0, duration_sec=9.0)
    assert abs(t1 - 1.35) < 0.05
    assert abs(t2 - 4.10) < 0.05
    assert abs(t3 - 6.70) < 0.05


def test_align_tier_item_cues_never_checks_before_speech() -> None:
    items = [
        {"name_bn": "মসুর ডাল (রান্না)", "name_en": "Lentils", "value_label_bn": "৯ গ্রাম"},
        {"name_bn": "ডিম (সেদ্ধ)", "name_en": "Egg", "value_label_bn": "১২.৬ গ্রাম"},
        {"name_bn": "মুরগির ব্রেস্ট", "name_en": "Chicken", "value_label_bn": "৩১ গ্রাম"},
    ]
    narr = "প্রোটিনের জন্য মসুর ডাল ভালো। তার চেয়ে ডিম আরও ভালো। কিন্তু মুরগির ব্রেস্ট সবচেয়ে সেরা!"
    cues = align_tier_item_cues(narr, None, 10.0, items, title="প্রোটিন", language="bn")
    assert len(cues) == 3
    assert 0.25 < cues[0]["t"] < cues[1]["t"] < cues[2]["t"] < 9.8
    for c in cues:
        assert c["check_t"] > c["t"]


def test_resync_icon_timeline_keeps_chronological_spacing() -> None:
    tl = [
        {"key": "satellite", "word": "স্যাটেলাইট", "at_sec": 0.0},
        {"key": "cloud", "word": "সার্ভার", "at_sec": 3.0},
        {"key": "warning", "word": "সমস্যা", "at_sec": 6.5},
    ]
    narr = "স্পেসএক্স স্যাটেলাইট পাঠাবে। সেখানে থাকবে বিশাল সার্ভার। কিন্তু সবচেয়ে বড় সমস্যা হলো কুলিং!"
    synced = resync_icon_timeline_with_audio(tl, narr, None, 10.0)
    assert len(synced) == 3
    assert synced[0]["at_sec"] == 0.0
    assert synced[1]["at_sec"] >= synced[0]["at_sec"] + 2.4
    assert synced[2]["at_sec"] >= synced[1]["at_sec"] + 2.4


def test_render_keeps_all_stage_webms_1to1_without_seek_jump() -> None:
    src = Path("engine/render.py").read_text(encoding="utf-8")
    assert "(is_vox_editorial or is_explainer or is_blueprint or is_deepdive or is_tier_compare or is_geomap or is_protocol) and is_webm" in src
    assert '"-ss", "0.04"' in src
    tpl = Path("engine/templates/tier_compare_stage.html").read_text(encoding="utf-8")
    assert "intro-hero" in tpl
    assert "mini-3d-badge" in tpl
    assert "window.__startStageClock" in tpl


def test_script_doctor_catches_duplicates_cliches_and_cluttered_text() -> None:
    from agent.script_doctor import find_ai_cliches, find_duplicate_phrases, find_long_screen_text
    from core.models import GeneratedScript

    bad_script = GeneratedScript.model_validate(
        {
            "title": "মহাকাশের ক্রিসমাস ট্রি",
            "language": "bn",
            "hook": "মহাকাশ থেকেও এল ক্রিসমাস ট্রি!",
            "seo_description": "NASA cluster details #Shorts",
            "hashtags": ["#NASA", "#Space", "#Shorts"],
            "scenes": [
                {
                    "order_no": 1,
                    "duration_sec": 6.0,
                    "narration_text": "সমস্যাটা হলো, মহাকাশের এত জটিল ছবি দেখলে সাধারণ মানুষ ও শিক্ষার্থীরা কনফিউজড হয়ে যান।",
                    "on_screen_headline": "এক দুই তিন চার পাঁচ ছয় সাত",
                    "on_screen_subtext": "এটা অনেক লম্বা সাবটেক্সট যা স্ক্রিনে বেশি জায়গা নেয় এবং পড়তে কষ্ট হয়",
                    "template_type": "hook_title_card",
                    "visual_prompt": "space stars nebula",
                },
                {
                    "order_no": 2,
                    "duration_sec": 6.0,
                    "narration_text": "সমস্যাটা হলো, মহাকাশের এত জটিল ছবি দেখলে আসল ঝামেলা হলো খালি চোখে দেখা যায় না।",
                    "on_screen_headline": "কারা দেখবেন?",
                    "on_screen_subtext": "উদাসীনরা এটি স্কিপ",
                    "template_type": "cta_outro_card",
                    "visual_prompt": "telescope night sky",
                },
            ],
        }
    )
    cliches = find_ai_cliches(bad_script)
    dupes = find_duplicate_phrases(bad_script)
    cluttered = find_long_screen_text(bad_script)
    assert any("আসল ঝামেলা হলো" in c for c in cliches)
    assert any("Repeated starter" in d for d in dupes)
    assert any("Duplicate idea overlap" in d for d in dupes)
    assert len(cluttered) >= 2
