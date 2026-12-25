"""Tests for 100%-verified Health/Nutrition category & Good/Better/Best `tier_compare` Reel style."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent.scene_director import direct_tier_compare_scenes
from core.categories import classify_topic_category, list_categories_payload
from core.verified_health_facts import (
    CARD_BY_KEY,
    VERIFIED_HEALTH_CARDS,
    build_tier_compare_script_dict,
    build_verified_topic_record,
    parse_bundle_keys_from_topic,
    verify_all_health_cards,
)


def test_all_verified_health_cards_strictly_ordered_and_cited() -> None:
    report = verify_all_health_cards()
    assert report["total"] >= 10
    assert report["all_valid"] is True, f"Invalid cards: {report['issues']}"
    # Double check Vitamin C specifically (guava 228mg > lemon 53mg, amla 600mg best!)
    vit_c = CARD_BY_KEY["vitamin_c_per_100g"]
    assert vit_c.items[0].value < vit_c.items[1].value < vit_c.items[2].value
    assert vit_c.items[0].name_en == "Lemon"
    assert vit_c.items[1].name_en == "Guava"
    assert "Amla" in vit_c.items[2].name_en


def test_health_facts_category_registered_and_classifies() -> None:
    cats = list_categories_payload()
    hf = next((c for c in cats if c["key"] == "health_facts"), None)
    assert hf is not None
    assert hf["recommended_style"] == "tier_compare"
    assert classify_topic_category("প্রোটিনের জন্য ডাল, ডিম ও মুরগি", "", "") == "health_facts"
    assert classify_topic_category("Vitamin C rich fruits study", "", "gnews_health_verified") == "health_facts"
    assert classify_topic_category("Daily Essentials", "", "verified_health_db") == "health_facts"


def test_tier_compare_topic_bundle_and_script_builder() -> None:
    cards = list(VERIFIED_HEALTH_CARDS[:4])
    rec = build_verified_topic_record(cards, bundle_label="Test Bundle")
    assert rec["category"] == "health_facts"
    assert rec["source"] == "verified_health_db"
    parsed_keys = parse_bundle_keys_from_topic(rec)
    assert parsed_keys == [c.key for c in cards]

    script = build_tier_compare_script_dict(cards, language="bn", studio_name="প্রযুক্তি রিলস")
    assert len(script["scenes"]) == 5  # 4 comparison cards + 1 outro CTA
    assert script["body_json"]["fact_verified"] is True
    assert "USDA" in script["seo_description"]
    assert script["scenes"][-1]["template_type"] == "cta_outro_card"


def test_tier_compare_director_and_template_render() -> None:
    cards = list(VERIFIED_HEALTH_CARDS[:3])
    script = build_tier_compare_script_dict(cards, language="bn", studio_name="প্রযুক্তি রিলস")
    plan = direct_tier_compare_scenes(
        script["scenes"], script["title"], genre="health", language="bn", fetch_photos=False
    )
    assert len(plan) == 4
    assert plan[1]["is_cta"] is False
    assert len(plan[1]["items"]) == 3
    assert len(plan[1]["cues"]) == 3
    assert plan[4]["is_cta"] is True

    env = Environment(
        loader=FileSystemLoader(str(Path("engine/templates"))),
        autoescape=select_autoescape(["html"]),
    )
    tpl = env.get_template("tier_compare_stage.html")
    html_card = tpl.render(
        language="bn",
        fonts={},
        studio_name="Projukti Reels",
        stage=plan[1],
    )
    assert "ভালো" in html_card and "আরও ভালো" in html_card and "সেরা" in html_card
    assert "USDA FoodData Central" in html_card
    assert "check-path" in html_card

    html_cta = tpl.render(
        language="bn",
        fonts={},
        studio_name="Projukti Reels",
        stage=plan[4],
    )
    assert "ফলো করুন" in html_cta


def test_trending_dedupe_and_category_balance() -> None:
    from api.main import _balance_rows_across_categories, _dedupe_topic_rows

    dup_rows = [
        {"id": 1, "title": "সিঙ্গাপুরে এআই-সংশ্লিষ্ট সাইবার হামলা, ঝুঁকিতে ১১ লাখের তথ্য - প্রবাসীর দিগন্ত", "category": "cyber_security", "priority_score": 105.0},
        {"id": 2, "title": "সিঙ্গাপুরে সাইবার হামলায় ১১ লাখ মানুষের তথ্য ফাঁস - 24 Live Newspaper", "category": "cyber_security", "priority_score": 98.0},
        {"id": 3, "title": "বাংলাদেশ ক্রিকেট দলের নতুন রেকর্ড", "category": "sports_viral", "priority_score": 96.0},
        {"id": 4, "title": "জেনে নিন: প্রোটিন ও ভিটামিন সি", "category": "health_facts", "priority_score": 99.0},
        {"id": 5, "title": "OpenAI launches faster coding agent", "category": "ai_tech", "priority_score": 95.0},
    ]
    deduped = _dedupe_topic_rows(dup_rows, 10)
    assert len(deduped) == 4  # Singapore cyber breach collapsed to 1!
    balanced = _balance_rows_across_categories(deduped, 4)
    cats = [r["category"] for r in balanced]
    assert len(set(cats)) == 4  # All 4 categories represented!
    assert classify_topic_category("বাংলাদেশ ক্রিকেট দলের নতুন রেকর্ড", "", "") == "sports_viral"


def test_seed_verified_health_topics_real_schema(tmp_path: Path, monkeypatch) -> None:
    from core.db import SQLiteStore
    from core.verified_health_facts import seed_verified_health_topics

    db = SQLiteStore(tmp_path / "health.db")
    db.init_schema()
    monkeypatch.setattr("core.verified_health_facts.sqlite_store", db)
    res1 = seed_verified_health_topics()
    assert res1["health_bundles_seeded"] == 3
    res2 = seed_verified_health_topics()
    assert res2["health_bundles_seeded"] == 0
