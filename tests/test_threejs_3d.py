"""Tests for category-aware Three.js WebGL2 3D reel director, template & renderer contracts."""

from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from engine.three_director import (
    WORLD_PRESETS,
    direct_threejs_scenes,
    resolve_three_world_key,
)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "engine" / "templates"


def test_all_9_categories_map_to_distinct_3d_worlds() -> None:
    expected = {
        "ai_tech",
        "cyber_security",
        "science_space",
        "coding_diy",
        "geo_map_whatif",
        "health_facts",
        "sports_viral",
        "protocol_discipline",
        "editorial_news",
    }
    assert set(WORLD_PRESETS.keys()) == expected
    assert resolve_three_world_key("ব্যাংক সার্ভারে সাইবার হামলা", "news") == "cyber_security"
    assert resolve_three_world_key("NASA James Webb telescope discovery", "tech") == "science_space"
    assert resolve_three_world_key("ESP32 coding circuit guide", "tutorial") == "coding_diy"
    assert resolve_three_world_key("ভিটামিন সি সমৃদ্ধ খাবার", "health") == "health_facts"
    assert resolve_three_world_key("বাংলাদেশ ক্রিকেট রেকর্ড", "news") == "sports_viral"
    assert resolve_three_world_key("Gemini vs Claude AI agent", "tech") == "ai_tech"
    # Light/editorial worlds stay daylight-bright, not one dark template
    assert WORLD_PRESETS["health_facts"]["is_light"] is True
    assert WORLD_PRESETS["editorial_news"]["is_light"] is True


def test_three_director_non_repeating_camera_and_layouts() -> None:
    scenes = [
        {
            "order_no": i,
            "duration_sec": 5.5,
            "template_type": "cta_outro_card" if i == 6 else "news_headline_card",
            "on_screen_headline": f"পয়েন্ট {i} এআই আপডেট",
            "on_screen_subtext": "প্রযুক্তি সংবাদ",
            "narration_text": f"আজকের এআই আপডেটের {i} নম্বর গুরুত্বপূর্ণ তথ্য এটি। আরও জানতে সাথে থাকুন।",
        }
        for i in range(1, 7)
    ]
    plan = direct_threejs_scenes(scenes, "Claude AI Update", genre="tech", language="bn", category="ai_tech", issue_no=201)
    assert len(plan) == 6
    assert plan[1]["camera_rig"] == "orbit_push"
    assert plan[6]["camera_rig"] == "hero_pullback"
    assert plan[6]["layout"] == "cta_outro"
    # Mid-scene uses warm editorial 3D news plane for dramatic contrast!
    assert plan[4]["world"] == "editorial_news"
    assert plan[4]["is_light"] is True
    cams = [plan[i]["camera_rig"] for i in range(1, 7)]
    layouts = [plan[i]["layout"] for i in range(1, 7)]
    for a, b in zip(cams, cams[1:], strict=False):
        assert a != b
    for a, b in zip(layouts, layouts[1:], strict=False):
        assert a != b


def test_three_stage_template_renders_deterministically_for_every_world() -> None:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("three_stage.html")
    fonts = {"display": "", "display_url": "", "bengali": "", "bengali_url": "", "mono": "", "mono_url": ""}
    for cat in WORLD_PRESETS:
        scenes = [
            {
                "order_no": 1,
                "duration_sec": 5.0,
                "template_type": "hook_title_card",
                "on_screen_headline": f"{cat} headline",
                "on_screen_subtext": "3D Test",
                "narration_text": "Testing deterministic 3D world generation on Apple M1 Metal.",
            }
        ]
        st = direct_threejs_scenes(scenes, f"Test {cat}", category=cat, language="en")[1]
        html = tpl.render(
            language="en",
            fonts=fonts,
            three_url="/engine/vendor/three/three.module.min.js",
            stage_json=json.dumps(st, ensure_ascii=False),
            stage=st,
        )
        assert "window.__seek3D" in html
        assert "window.__ready3D = true" in html
        assert "/engine/vendor/three/three.module.min.js" in html


def test_local_threejs_vendor_bundle_present() -> None:
    vendor = Path("engine/vendor/three")
    assert (vendor / "three.module.min.js").stat().st_size > 100_000
    assert (vendor / "three.core.min.js").stat().st_size > 100_000
