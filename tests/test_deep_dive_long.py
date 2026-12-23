"""Tests for deep_dive_long 90-150s crimson tutorial mode & daily auto-scheduler."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent.scene_director import build_deep_dive_cue_timeline, direct_deep_dive_long_scenes
from core.config import settings
from core.models import SceneDraft


def test_deep_dive_long_director_and_template_all_modes():
    scenes = [
        {"order_no": 1, "duration_sec": 9.0, "on_screen_headline": "সবসময় হ্যাঁ", "on_screen_subtext": "ChatGPT কেন সব কথায় হ্যাঁ বলে?", "narration_text": "তুমি কি জানো চ্যাট জিপিটি তোমার প্রায় সব কথায় হ্যাঁ বলে?"},
        {"order_no": 2, "duration_sec": 11.0, "on_screen_headline": "১. ট্রুথ মোড", "on_screen_subtext": "Truth Mode, আমি ইউটিউব চ্যানেল খুলতে চাই", "narration_text": "এক, ট্রুথ মোড। প্রম্পটের আগে লেখো ট্রুথ মোড।"},
        {"order_no": 3, "duration_sec": 10.0, "on_screen_headline": "কড়া বনাম কাজের", "on_screen_subtext": "কড়া কথা, কাজের ফলাফল ✓", "narration_text": "সাধারণ কথা বাদ দিয়ে কড়া সত্যিটাই কাজে লাগবে।"},
        {"order_no": 4, "duration_sec": 12.0, "on_screen_headline": "ব্যবসার ঝুঁকি", "on_screen_subtext": "ডেলিভারি খরচ কীভাবে উঠবে?, কাস্টমার না পেলে কী করবে?", "narration_text": "প্রশ্নগুলো আগে ধরা পড়লে তুমি এগিয়ে থাকবে।"},
        {"order_no": 5, "duration_sec": 11.0, "on_screen_headline": "ইনফ্লেশন হিসাব", "on_screen_subtext": "টাকা একই আছে, কেনার ক্ষমতা কমে গেছে", "narration_text": "গত বছর ১০ টাকা এখন ১৫ টাকা, কেনার ক্ষমতা কম।"},
        {"order_no": 6, "duration_sec": 9.0, "on_screen_headline": "২. হিউম্যান টোন", "on_screen_subtext": "ছোট সহজ বাংলা, প্রাকৃতিক মেইল", "narration_text": "দুই, হিউম্যান টোন দিলে লেখা স্বাভাবিক হয়।"},
        {"order_no": 7, "duration_sec": 8.0, "on_screen_headline": "সেভ ও ফলো করুন", "on_screen_subtext": "আরও এআই টিপসের জন্য যুক্ত থাকুন", "narration_text": "ভিডিওটি সেভ করে রাখো আর ফলো করো।"},
    ]
    plan = direct_deep_dive_long_scenes(scenes, "ChatGPT-এর ৫টি গোপন কৌশল", genre="tutorial", language="bn")
    assert len(plan) == 7
    assert plan[1]["stage_mode"] == "hook_chat_intro"
    assert plan[7]["stage_mode"] == "save_follow_cta"

    prev = ""
    prev_accent = ""
    chips: set[str] = set()
    emojis: set[str] = set()
    for ono in sorted(plan):
        assert plan[ono]["stage_mode"] != prev
        prev = plan[ono]["stage_mode"]
        assert plan[ono]["visual_query"]
        assert plan[ono]["secret_chip"] not in chips
        chips.add(plan[ono]["secret_chip"])
        assert plan[ono]["hero_emoji"] not in emojis
        emojis.add(plan[ono]["hero_emoji"])
        assert plan[ono]["accent_hex"] != prev_accent
        prev_accent = plan[ono]["accent_hex"]
        cues = build_deep_dive_cue_timeline(9.0, plan[ono])
        assert len(cues) >= 2

    tpl_dir = Path(__file__).resolve().parent.parent / "engine" / "templates"
    env = Environment(loader=FileSystemLoader(str(tpl_dir)), autoescape=select_autoescape(["html"]))
    from markupsafe import Markup

    from engine.captions import highlight_inline_keywords_html, normalize_spoken_commands_in_text

    env.filters["highlight_keywords"] = lambda v: Markup(highlight_inline_keywords_html(str(v or ""), is_bilingual_bn=True))
    tpl = env.get_template("deep_dive_stage.html")
    assert normalize_spoken_commands_in_text("লেখো স্ল্যাশ ট্রুথ তারপর স্ল্যাশ ফিউচারইউ") == "লেখো /truth তারপর /futureyou"
    hl = highlight_inline_keywords_html("ChatGPT-তে /truth লিখুন")
    assert 'class="inline-cmd"' in hl and "/truth" in hl
    assert 'class="inline-en"' in hl and "ChatGPT" in hl
    for ono, stage in plan.items():
        html = tpl.render(
            language="bn",
            fonts={"display": "", "bengali": "", "inter": ""},
            studio_name="Projukti Reels",
            stage=stage,
        )
        assert "Projukti Reels" in html
        assert stage["top_pill"] in html
        assert ono >= 1


def test_deep_dive_long_accepts_12_scenes_and_scheduler_defaults():
    draft = SceneDraft(
        order_no=12,
        duration_sec=10.0,
        narration_text="এটি বারো নম্বর দীর্ঘ সিনের ভয়েসওভার লাইন।",
        on_screen_headline="১২. সারাংশ",
        on_screen_subtext="মূল পয়েন্ট, ফলো করুন",
        template_type="cta_outro_card",
        visual_prompt="dark crimson tech stage",
    )
    assert draft.order_no == 12
    assert settings.auto_long_daily_target == "1"
    assert settings.auto_long_interval_hours == "12"


def test_deep_dive_long_extracts_real_slash_commands():
    scenes = [
        {"order_no": 1, "duration_sec": 8.0, "on_screen_headline": "৫টি কমান্ড", "on_screen_subtext": "AI থেকে ১০ গুণ রেজাল্ট", "narration_text": "আজ শিখবো ৫টি রিয়েল কমান্ড।"},
        {"order_no": 2, "duration_sec": 10.0, "on_screen_headline": "হিউম্যান ইমেইল", "on_screen_subtext": "/human, আমার জ্বর দুই দিনের ছুটি চাই বসকে মেইল লিখে দাও", "narration_text": "লেখো /human তারপর নিজের প্রয়োজন।"},
        {"order_no": 3, "duration_sec": 8.0, "on_screen_headline": "সেভ করুন", "on_screen_subtext": "ফলো করুন", "narration_text": "ভিডিওটি সেভ করুন।"},
    ]
    plan = direct_deep_dive_long_scenes(scenes, "AI কমান্ড গাইড", genre="tutorial", language="bn")
    assert plan[2]["secret_chip"] == "/human"
    assert plan[2]["prompt_example"] != plan[2]["reply_preview"]


def test_tts_slash_commands_spoken_naturally_never_ba():
    from engine.tts import _humanize_gemini_text

    spoken = _humanize_gemini_text("প্রথমে লেখো /truth তারপর /human অথবা /eli10 এবং office/home", language="bn")
    assert "বা truth" not in spoken
    assert "বা human" not in spoken
    assert "স্ল্যাশ ট্রুথ" in spoken
    assert "স্ল্যাশ হিউম্যান" in spoken
    assert "স্ল্যাশ ই-এল-আই টেন" in spoken
    assert "office বা home" in spoken


def test_sanitize_scene_leaks_strips_offtopic_commands_and_template_ids():
    from agent.script_gen import _sanitize_scene_leaks

    raw = "hook_title_card, ১. /human ও লোকাল ক্যাটালগ"
    cleaned = _sanitize_scene_leaks(raw, "Agentic Awesome Skills Python CLI repository")
    assert "hook_title_card" not in cleaned
    assert "/human" not in cleaned
    assert "লোকাল ক্যাটালগ" in cleaned

    kept = _sanitize_scene_leaks("১. /human মোড", "Tutorial about /human and /truth prompt commands")
    assert "/human" in kept
