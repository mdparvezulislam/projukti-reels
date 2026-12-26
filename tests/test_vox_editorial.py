"""Tests for Vox Warm Paper + MagnatesMedia Cinema Hook hybrid (`vox_editorial`) style."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from engine.vox_director import (
    _extract_stat_token,
    _split_highlight_headline,
    direct_vox_editorial_scenes,
)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "engine" / "templates"


def _sample_scenes() -> list[dict]:
    return [
        {
            "order_no": 1,
            "duration_sec": 5.3,
            "template_type": "hook_title_card",
            "on_screen_headline": "রাজার এআই সতর্কবার্তা",
            "on_screen_subtext": "বড়দিনের ভাষণ",
            "narration_text": "বড়দিনের ঐতিহাসিক ভাষণে ব্রিটিশ রাজা চার্লস এবার কৃত্রিম বুদ্ধিমত্তা নিয়ে গভীর সতর্কবার্তা দিয়েছেন।",
        },
        {
            "order_no": 2,
            "duration_sec": 6.8,
            "template_type": "news_headline_card",
            "on_screen_headline": "বাড়ছে বিশ্ব উদ্বেগ",
            "on_screen_subtext": "অনিয়ন্ত্রিত বিকাশ",
            "narration_text": "বিশেষজ্ঞরা বলছেন এআই প্রযুক্তির দ্রুত বিকাশ এখন সাধারণ মানুষের জীবনে বড় প্রভাব ফেলছে।",
        },
        {
            "order_no": 3,
            "duration_sec": 6.2,
            "template_type": "metric_counter_card",
            "on_screen_headline": "২০২৬ সালে নতুন নিয়ম",
            "on_screen_subtext": "নীতিমালা আলোচনা",
            "narration_text": "২০২৬ সালের মধ্যে বিশ্বের প্রায় ৬৮ শতাংশ দেশ নতুন এআই নীতিমালা তৈরি করতে যাচ্ছে।",
        },
        {
            "order_no": 4,
            "duration_sec": 5.9,
            "template_type": "explainer_stage",
            "on_screen_headline": "নিয়ন্ত্রণহীন গতি",
            "on_screen_subtext": "ঝুঁকিপূর্ণ উপমা",
            "narration_text": "তিনি সতর্ক করেছেন যে নিয়ন্ত্রণ ছাড়া এই প্রযুক্তি সমাজে বিভ্রান্তি ও ঝুঁকি বাড়াতে পারে।",
        },
        {
            "order_no": 5,
            "duration_sec": 6.1,
            "template_type": "comparison_split_card",
            "on_screen_headline": "ঝুঁকি বনাম করণীয়",
            "on_screen_subtext": "সামাজিক প্রভাব",
            "narration_text": "একদিকে ভুল তথ্যের ঝুঁকি বাড়ছে, অন্যদিকে সচেতন ব্যবহারে কাজের গতি অনেক বৃদ্ধি পাচ্ছে।",
        },
        {
            "order_no": 6,
            "duration_sec": 6.4,
            "template_type": "explainer_stage",
            "on_screen_headline": "নিরাপদ ব্যবহারের উপায়",
            "on_screen_subtext": "সচেতন পদক্ষেপ",
            "narration_text": "তথ্য যাচাই করুন। অজানা লিংকে ক্লিক করবেন না। বিশ্বস্ত মাধ্যম থেকে খবর নিন।",
        },
        {
            "order_no": 7,
            "duration_sec": 5.5,
            "template_type": "cta_outro_card",
            "on_screen_headline": "আপনার মতামত কী?",
            "on_screen_subtext": "কমেন্টে লিখুন",
            "narration_text": "এআই নিয়ন্ত্রণ নিয়ে আপনার মতামত কমেন্টে জানান এবং আরও আপডেট পেতে ফলো করুন।",
        },
    ]


def test_vox_editorial_hybrid_alternation_no_repeats() -> None:
    scenes = _sample_scenes()
    plan = direct_vox_editorial_scenes(
        scenes,
        "রাজার এআই বার্তা",
        genre="tech",
        language="bn",
        studio_name="Projukti Reels",
        issue_no=132,
    )
    assert len(plan) == 7
    assert plan[1]["stage_mode"] == "cinema_hook"
    assert plan[1]["is_cinema"] is True
    assert plan[4]["stage_mode"] == "cinema_peak"
    assert plan[4]["is_cinema"] is True
    assert plan[7]["stage_mode"] == "paper_cta"
    assert plan[7]["is_cinema"] is False

    modes = [plan[i]["stage_mode"] for i in range(1, 8)]
    for a, b in zip(modes, modes[1:], strict=False):
        assert a != b, f"Adjacent duplicate layout found: {a} -> {b}"


def test_vox_editorial_stat_and_highlight_helpers() -> None:
    hl = _split_highlight_headline("বড়দিনের ভাষণে এআই সতর্কবার্তা")
    assert hl["mark"]
    stat = _extract_stat_token("২০২৬ সালে নতুন নিয়ম", "", "৬৮ শতাংশ দেশ", 3, "bn")
    assert stat["is_real_stat"] == "1"
    assert "২০২৬" in stat["value"] or "৬৮" in stat["value"]


def test_vox_editorial_template_renders_all_modes() -> None:
    scenes = _sample_scenes()
    plan = direct_vox_editorial_scenes(scenes, "রাজার এআই বার্তা", genre="tech", language="bn", issue_no=132)
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("vox_editorial_stage.html")
    fonts = {"display": "", "bengali": "", "inter": "", "mono": ""}
    for ono, st in plan.items():
        html = tpl.render(
            language="bn",
            fonts=fonts,
            transparent_hud=bool(st["is_cinema"]),
            stage=st,
        )
        assert st["studio_name"] in html
        assert "window.__setStageTime" in html
        assert "window.__startStageClock" in html
        if st["is_cinema"]:
            assert "is-cinema" in html
        else:
            assert "is-paper" in html
            assert "paper-halftone" in html
            assert ono >= 2
