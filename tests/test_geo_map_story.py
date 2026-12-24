"""Unit & template compilation tests for the `geo_map_story` animated map VFX engine."""

from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent.scene_director import direct_geo_map_scenes
from core.categories import CATEGORY_BY_KEY, classify_topic_category
from engine.geo_map import (
    COUNTRY_META,
    camera_for_country,
    extract_mentioned_countries,
    load_compact_world_atlas,
    to_bn_digits,
)
from engine.vfx_assets import ensure_sfx_wav

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "engine" / "templates"


def test_world_atlas_loads_offline_with_key_countries():
    atlas = load_compact_world_atlas()
    ids = {c["id"] for c in atlas["countries"]}
    assert len(ids) >= 150
    for code in ("BGD", "IND", "PAK", "CHN", "USA", "RUS", "DEU", "GBR", "FRA", "BRA"):
        assert code in ids
        assert code in COUNTRY_META
    assert len(atlas["rivers_bd"]) >= 4


def test_country_extraction_and_bn_digits():
    assert to_bn_digits(195) == "১৯৫"
    assert to_bn_digits("365") == "৩৬৫"
    found = extract_mentioned_countries("বাংলাদেশ ও ভারত সীমান্তে চীনের নজর!", limit=4)
    assert "BGD" in found and "IND" in found and "CHN" in found
    cam = camera_for_country("BGD")
    assert 88.0 <= cam["lon"] <= 92.0 and 21.0 <= cam["lat"] <= 26.0


def test_category_registered_for_geo_map_whatif():
    assert "geo_map_whatif" in CATEGORY_BY_KEY
    assert CATEGORY_BY_KEY["geo_map_whatif"].recommended_style == "geo_map_story"
    assert classify_topic_category("যদি ১৯৫টা দেশ একসাথে যুদ্ধ শুরু করে", source="manual") == "geo_map_whatif"


def test_direct_geo_map_scenes_both_modes():
    skit_scenes = [
        {
            "order_no": 1,
            "duration_sec": 5.0,
            "narration_text": "ভারত, তুমি কি জানো আমার মানচিত্রের ভেতরে একটা মজার রহস্য আছে?",
            "on_screen_headline": "বাংলাদেশের লুকানো রহস্য",
            "on_screen_subtext": "",
            "emotion": "suspense",
        },
        {
            "order_no": 2,
            "duration_sec": 5.0,
            "narration_text": "রাজধানী ঢাকা থেকে শুরু করে সব নদীর গল্প!",
            "on_screen_headline": "রাজধানী: ঢাকা",
            "on_screen_subtext": "নদীমাতৃক দেশ",
            "emotion": "excited",
        },
        {
            "order_no": 3,
            "duration_sec": 4.5,
            "narration_text": "সাবধান! এখানে সবাই বিপদে পড়ে যাবে!",
            "on_screen_headline": "সতর্ক অ্যালার্ট",
            "on_screen_subtext": "",
            "emotion": "angry",
        },
    ]
    skit_plan = direct_geo_map_scenes(skit_scenes, "বাংলাদেশ ও ভারতের মজার ম্যাপ গল্প", language="bn")
    assert skit_plan[1]["sub_mode"] == "country_skit"
    assert skit_plan[2]["fact_card"] is not None
    cfg3 = json.loads(skit_plan[3]["config_json"])
    assert cfg3["alert_fx"] is True

    war_scenes = [
        {
            "order_no": 1,
            "duration_sec": 5.0,
            "narration_text": "যদি একদিন সকাল ছয়টায় পৃথিবীর ১৯৫টা দেশ একসাথে যুদ্ধ শুরু করে!",
            "on_screen_headline": "১৯৫ দেশের বিশ্বযুদ্ধ",
            "on_screen_subtext": "",
            "emotion": "suspense",
        },
        {
            "order_no": 2,
            "duration_sec": 6.0,
            "narration_text": "চীন আর ভারতের মধ্যে লড়াই, ৭০ লাখ সেনা ও ধানের মজুত নিয়ে প্রস্তুত বাংলাদেশ!",
            "on_screen_headline": "বাংলাদেশের মজুত",
            "on_screen_subtext": "১০০%",
            "emotion": "excited",
        },
        {
            "order_no": 3,
            "duration_sec": 5.0,
            "narration_text": "বর্ষার কাদা ও শত শত নদী পেরিয়ে শেষ পর্যন্ত জিতলো বাংলাদেশ!",
            "on_screen_headline": "চূড়ান্ত বিজয়",
            "on_screen_subtext": "",
            "emotion": "excited",
        },
    ]
    war_plan = direct_geo_map_scenes(war_scenes, "যদি ১৯৫টা দেশ যুদ্ধ করে", language="bn")
    assert war_plan[1]["sub_mode"] == "what_if_war_map"
    assert json.loads(war_plan[1]["config_json"])["globe_mode"] is True
    assert war_plan[2]["dashboard"] is not None
    assert json.loads(war_plan[3]["config_json"])["winner_country"] == "BGD"


def test_geo_map_template_renders_clean_html():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("geo_map_stage.html")
    scenes = [
        {
            "order_no": 1,
            "duration_sec": 5.0,
            "narration_text": "যদি ১৯৫টা দেশ যুদ্ধ শুরু করে, বাংলাদেশ কি জিতবে?",
            "on_screen_headline": "১৯৫ দেশের লড়াই",
            "on_screen_subtext": "",
            "emotion": "suspense",
        }
    ]
    plan = direct_geo_map_scenes(scenes, "যদি ১৯৫টা দেশ যুদ্ধ করে", language="bn")
    html = tpl.render(
        language="bn",
        fonts={"display": "", "bengali": "", "inter": ""},
        headline="১৯৫ দেশের লড়াই",
        studio_name="PROJUKTI REELS",
        stage=plan[1],
    )
    assert "mapCanvas" in html
    assert "__setStageTime" in html
    assert "দেশ বাকি" in html


def test_map_sfx_aliases_resolve():
    p, vol = ensure_sfx_wav("explosion")
    assert p is not None and p.exists() and vol > 0
    p2, _ = ensure_sfx_wav("map_zoom")
    assert p2 is not None and p2.exists()
