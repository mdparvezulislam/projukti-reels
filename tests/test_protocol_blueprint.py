"""Unit & template compilation tests for the `protocol_blueprint` Ghost Mode HUD engine."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent.scene_director import direct_protocol_scenes
from core.categories import CATEGORY_BY_KEY, classify_topic_category

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "engine" / "templates"


def test_protocol_category_registered_and_classified():
    assert "protocol_discipline" in CATEGORY_BY_KEY
    assert CATEGORY_BY_KEY["protocol_discipline"].recommended_style == "protocol_blueprint"
    assert (
        classify_topic_category("২০২৭ সালের জন্য Ghost Mode ৯০ দিনের রুটিন", source="manual")
        == "protocol_discipline"
    )


def test_direct_protocol_scenes_rotates_layouts_without_repeats():
    scenes = [
        {"order_no": 1, "duration_sec": 5.0, "narration_text": "রাত ২টায় আমি AI-কে একটা চ্যালেঞ্জ দিলাম!", "on_screen_headline": "02:00 AM", "on_screen_subtext": "Ghost Mode Protocol"},
        {"order_no": 2, "duration_sec": 5.5, "narration_text": "তিনটি মূল স্তম্ভ মিলিয়ে তৈরি হলো নতুন রুটিন।", "on_screen_headline": "৩টি মূল স্তম্ভ", "on_screen_subtext": "ফোকাস ও শৃঙ্খলা"},
        {"order_no": 3, "duration_sec": 5.5, "narration_text": "জানুয়ারি থেকে এপ্রিল পর্যন্ত এই রোডম্যাপ অনুসরণ করুন।", "on_screen_headline": "৯০ দিনের রোডম্যাপ", "on_screen_subtext": "JAN-APR"},
        {"order_no": 4, "duration_sec": 5.5, "narration_text": "নিয়ম এক: কোনো মিউজিক নয়, কোনো নোটিফিকেশন নয়।", "on_screen_headline": "নিয়ম ১: নীরবতা", "on_screen_subtext": "ফোন অন্য রুমে"},
        {"order_no": 5, "duration_sec": 5.5, "narration_text": "১০টা জিনিস নয়, শুধু ১টি হাই-ইনকাম স্কিলে ফোকাস করুন।", "on_screen_headline": "১টি স্কিল", "on_screen_subtext": "২ ঘণ্টা ডিপ ওয়ার্ক"},
        {"order_no": 6, "duration_sec": 5.5, "narration_text": "বিকেলে অন্তত ৩০ মিনিট ঘাম ঝরানো ব্যায়াম করুন।", "on_screen_headline": "৩০ মিনিট ব্যায়াম", "on_screen_subtext": "দৈনিক শৃঙ্খলা"},
        {"order_no": 7, "duration_sec": 5.5, "narration_text": "প্রতিদিন রাত ১০টায় AI-এর কাছে সারাদিনের জবাবদিহি করুন।", "on_screen_headline": "AI অডিট", "on_screen_subtext": "রাত ১০:০০"},
        {"order_no": 8, "duration_sec": 6.0, "narration_text": "৩০ দিন হাসবে, ৬০ দিন চুপ থাকবে, ৯০ দিনে জানতে চাইবে কীভাবে শুরু করবে!", "on_screen_headline": "৯০ দিনের জয়", "on_screen_subtext": "চূড়ান্ত ধাপ"},
    ]
    plan = direct_protocol_scenes(scenes, "Ghost Mode 2027", language="bn")
    assert len(plan) == 8
    assert plan[1]["layout"] == "hero_time_badge"
    assert plan[7]["layout"] == "terminal_audit"
    assert plan[8]["layout"] == "day_arc_timeline"
    # Verify NO two consecutive scenes repeat the same layout
    layouts = [plan[i]["layout"] for i in range(1, 9)]
    for a, b in zip(layouts, layouts[1:], strict=False):
        assert a != b


def test_protocol_stage_template_renders_clean_html():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("protocol_stage.html")
    scenes = [
        {"order_no": 1, "duration_sec": 5.0, "narration_text": "রাত ২টায় Ghost Mode প্রোটোকল শুরু!", "on_screen_headline": "02:00 AM", "on_screen_subtext": "GHOST MODE PROTOCOL"}
    ]
    plan = direct_protocol_scenes(scenes, "Ghost Mode 2027", language="bn")
    html = tpl.render(
        language="bn",
        fonts={"display": "", "bengali": "", "inter": "", "mono": ""},
        headline="02:00 AM",
        studio_name="PROJUKTI REELS",
        stage=plan[1],
    )
    assert "protoRoot" in html
    assert "__setStageTime" in html
    assert "GHOST MODE PROTOCOL" in html
