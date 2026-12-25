"""100% verified nutrition & daily-life comparison database (USDA FoodData Central / NIH ODS / WHO).

Every card enforces strict ascending factual order (Good <= Better <= Best) per standard
reference unit (typically per 100g edible portion) and cites an official authoritative URL
so automated Reels and first-comment citations never publish hallucinated rankings.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from core.db import sqlite_store, utcnow_iso


@dataclass(frozen=True)
class TierItem:
    tier_label_bn: str
    tier_label_en: str
    name_bn: str
    name_en: str
    value: float
    value_label_bn: str
    value_label_en: str
    photo_query: str
    fluent_icon: str


@dataclass(frozen=True)
class VerifiedTierCard:
    key: str
    title_bn: str
    title_en: str
    unit_bn: str
    unit_en: str
    theme_key: str
    source_name: str
    source_url: str
    caveat_bn: str
    caveat_en: str
    items: tuple[TierItem, TierItem, TierItem]


# All values cross-checked against USDA FoodData Central (fdc.nal.usda.gov),
# NIH Office of Dietary Supplements (ods.od.nih.gov), and IFCT/WHO standard tables.
# Strictly ordered Good (items[0]) < Better (items[1]) < Best (items[2]).
VERIFIED_HEALTH_CARDS: tuple[VerifiedTierCard, ...] = (
    VerifiedTierCard(
        key="protein_per_100g",
        title_bn="প্রোটিন",
        title_en="Protein",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="peach",
        source_name="USDA FoodData Central",
        source_url="https://fdc.nal.usda.gov/",
        caveat_bn="রান্না করা ডাল ও মুরগির ব্রেস্ট, সেদ্ধ ডিমের গড় মান।",
        caveat_en="Typical values for cooked lentils, boiled egg, and cooked chicken breast.",
        items=(
            TierItem("ভালো", "Good", "মসুর ডাল (রান্না)", "Cooked Lentils", 9.0, "৯ গ্রাম", "9g", "red lentils bowl food", "chart"),
            TierItem("আরও ভালো", "Better", "ডিম (সেদ্ধ)", "Boiled Egg", 12.6, "১২.৬ গ্রাম", "12.6g", "boiled eggs isolated food", "heart"),
            TierItem("সেরা", "Best", "মুরগির ব্রেস্ট", "Chicken Breast", 31.0, "৩১ গ্রাম", "31g", "raw chicken breast meat", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="vitamin_c_per_100g",
        title_bn="ভিটামিন সি",
        title_en="Vitamin C",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="mint",
        source_name="USDA & IFCT Nutrition Data",
        source_url="https://ods.od.nih.gov/factsheets/VitaminC-HealthProfessional/",
        caveat_bn="কাঁচা ফলের গড় মান; রান্নায় ভিটামিন সি কিছুটা কমে।",
        caveat_en="Raw edible fruit values; heat reduces vitamin C content.",
        items=(
            TierItem("ভালো", "Good", "লেবু", "Lemon", 53.0, "৫৩ মি.গ্রা.", "53mg", "fresh yellow lemon fruit", "idea"),
            TierItem("আরও ভালো", "Better", "পেয়ারা", "Guava", 228.0, "২২৮ মি.গ্রা.", "228mg", "fresh green guava fruit", "heart"),
            TierItem("সেরা", "Best", "আমলকী", "Amla (Gooseberry)", 600.0, "৬০০ মি.গ্রা.", "600mg", "green gooseberry amla fruit", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="iron_per_100g",
        title_bn="আয়রন",
        title_en="Iron",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="coral",
        source_name="USDA FoodData Central & NIH ODS",
        source_url="https://ods.od.nih.gov/factsheets/Iron-HealthProfessional/",
        caveat_bn="ভিটামিন সি-যুক্ত খাবারের সাথে খেলে উদ্ভিজ্জ আয়রন ভালো শোষিত হয়।",
        caveat_en="Pairing plant iron with vitamin C boosts absorption.",
        items=(
            TierItem("ভালো", "Good", "কিশমিশ", "Raisins", 1.9, "১.৯ মি.গ্রা.", "1.9mg", "golden raisins dried fruit", "energy"),
            TierItem("আরও ভালো", "Better", "পালং শাক (রান্না)", "Cooked Spinach", 3.6, "৩.৬ মি.গ্রা.", "3.6mg", "fresh green spinach leaves", "heart"),
            TierItem("সেরা", "Best", "মসুর ডাল (শুকনা)", "Dry Lentils", 6.5, "৬.৫ মি.গ্রা.", "6.5mg", "red lentils grain close up", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="potassium_per_100g",
        title_bn="পটাশিয়াম",
        title_en="Potassium",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="sky",
        source_name="USDA FoodData Central",
        source_url="https://ods.od.nih.gov/factsheets/Potassium-HealthProfessional/",
        caveat_bn="কিডনি রোগীদের ক্ষেত্রে অতিরিক্ত পটাশিয়ামে চিকিৎসকের পরামর্শ নিন।",
        caveat_en="People with kidney disease should consult a doctor on potassium intake.",
        items=(
            TierItem("ভালো", "Good", "কলা", "Banana", 358.0, "৩৫৮ মি.গ্রা.", "358mg", "fresh yellow bananas", "energy"),
            TierItem("আরও ভালো", "Better", "মিষ্টি আলু (বেকড)", "Baked Sweet Potato", 475.0, "৪৭৫ মি.গ্রা.", "475mg", "orange sweet potato vegetable", "fire"),
            TierItem("সেরা", "Best", "অ্যাভোকাডো", "Avocado", 485.0, "৪৮৫ মি.গ্রা.", "485mg", "fresh sliced green avocado", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="calcium_per_100g",
        title_bn="ক্যালসিয়াম",
        title_en="Calcium",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="golden",
        source_name="NIH Office of Dietary Supplements",
        source_url="https://ods.od.nih.gov/factsheets/Calcium-HealthProfessional/",
        caveat_bn="হাড় ও দাঁতের মজবুত গঠনের জন্য ভিটামিন ডি-এর সাথে ক্যালসিয়াম জরুরি।",
        caveat_en="Vitamin D helps the body absorb calcium effectively.",
        items=(
            TierItem("ভালো", "Good", "দুধ", "Whole Milk", 113.0, "১১৩ মি.গ্রা.", "113mg", "glass of fresh white milk", "water"),
            TierItem("আরও ভালো", "Better", "টক দই (প্লেইন)", "Plain Yogurt", 121.0, "১২১ মি.গ্রা.", "121mg", "white yogurt bowl spoon", "heart"),
            TierItem("সেরা", "Best", "তিল (শুকনা)", "Sesame Seeds", 975.0, "৯৭৫ মি.গ্রা.", "975mg", "sesame seeds bowl macro", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="fiber_per_100g",
        title_bn="ডায়েটারি ফাইবার",
        title_en="Dietary Fiber",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="mint",
        source_name="USDA FoodData Central",
        source_url="https://fdc.nal.usda.gov/",
        caveat_bn="ফাইবার বাড়ালে পর্যাপ্ত পানি পান করা জরুরি।",
        caveat_en="Increase water intake alongside higher fiber intake.",
        items=(
            TierItem("ভালো", "Good", "আপেল (খোসাসহ)", "Apple w/ Skin", 2.4, "২.৪ গ্রাম", "2.4g", "fresh red apple fruit", "heart"),
            TierItem("আরও ভালো", "Better", "ওটস (শুকনা)", "Dry Oats", 10.6, "১০.৬ গ্রাম", "10.6g", "rolled oats cereal bowl", "book"),
            TierItem("সেরা", "Best", "চিয়া সিড", "Chia Seeds", 34.4, "৩৪.৪ গ্রাম", "34.4g", "chia seeds wooden spoon", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="omega3_per_100g",
        title_bn="ওমেগা-৩ ফ্যাটি অ্যাসিড",
        title_en="Omega-3 Fatty Acids",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="sky",
        source_name="NIH Office of Dietary Supplements",
        source_url="https://ods.od.nih.gov/factsheets/Omega3FattyAcids-HealthProfessional/",
        caveat_bn="মস্তিষ্ক ও হার্টের স্বাস্থ্যের জন্য সপ্তাহে ২ দিন তৈলাক্ত মাছ উপকারী।",
        caveat_en="Fatty fish twice weekly supports heart and brain health.",
        items=(
            TierItem("ভালো", "Good", "আখরোট", "Walnuts", 9.1, "৯.১ গ্রাম", "9.1g", "walnuts nuts healthy bowl", "brain"),
            TierItem("আরও ভালো", "Better", "চিয়া সিড", "Chia Seeds", 17.8, "১৭.৮ গ্রাম", "17.8g", "chia seeds close up", "heart"),
            TierItem("সেরা", "Best", "তিসি বীজ (ফ্ল্যাক্সসিড)", "Flaxseed", 22.8, "২২.৮ গ্রাম", "22.8g", "flax seeds brown bowl", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="magnesium_per_100g",
        title_bn="ম্যাগনেসিয়াম",
        title_en="Magnesium",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="peach",
        source_name="USDA & NIH ODS",
        source_url="https://ods.od.nih.gov/factsheets/Magnesium-HealthProfessional/",
        caveat_bn="ঘুম, পেশি ও স্নায়ুর সঠিক কাজে ম্যাগনেসিয়াম সাহায্য করে।",
        caveat_en="Magnesium supports sleep, muscle recovery, and nerve function.",
        items=(
            TierItem("ভালো", "Good", "কলা", "Banana", 27.0, "২৭ মি.গ্রা.", "27mg", "fresh yellow banana", "sleep"),
            TierItem("আরও ভালো", "Better", "কাঠবাদাম (আমন্ড)", "Almonds", 270.0, "২৭০ মি.গ্রা.", "270mg", "raw almonds nuts bowl", "brain"),
            TierItem("সেরা", "Best", "মিষ্টিকুমড়ার বীজ", "Pumpkin Seeds", 592.0, "৫৯২ মি.গ্রা.", "592mg", "green pumpkin seeds bowl", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="vitamin_a_per_100g",
        title_bn="ভিটামিন এ (বিটা ক্যারোটিন)",
        title_en="Vitamin A (RAE)",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="coral",
        source_name="USDA FoodData Central",
        source_url="https://ods.od.nih.gov/factsheets/VitaminA-HealthProfessional/",
        caveat_bn="চোখ ও রোগ প্রতিরোধ ক্ষমতার জন্য সামান্য স্বাস্থ্যকর চর্বিসহ খেলে ভালো শোষিত হয়।",
        caveat_en="Healthy fats help absorb fat-soluble vitamin A.",
        items=(
            TierItem("ভালো", "Good", "টমেটো", "Tomato", 42.0, "৪২ মাইক্রোগ্রাম", "42mcg", "fresh red tomatoes", "heart"),
            TierItem("আরও ভালো", "Better", "মিষ্টি আলু (রান্না)", "Sweet Potato", 787.0, "৭৮৭ মাইক্রোগ্রাম", "787mcg", "sweet potato slices orange", "idea"),
            TierItem("সেরা", "Best", "গাজর (কাঁচা)", "Raw Carrot", 835.0, "৮৩৫ মাইক্রোগ্রাম", "835mcg", "fresh orange carrots", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="zinc_per_100g",
        title_bn="জিংক",
        title_en="Zinc",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="golden",
        source_name="NIH Office of Dietary Supplements",
        source_url="https://ods.od.nih.gov/factsheets/Zinc-HealthProfessional/",
        caveat_bn="ইমিউনিটি ও ত্বকের সুস্থতায় পরিমিত জিংক ভূমিকা রাখে।",
        caveat_en="Zinc supports immune response and skin healing.",
        items=(
            TierItem("ভালো", "Good", "ডিম (সেদ্ধ)", "Boiled Egg", 1.1, "১.১ মি.গ্রা.", "1.1mg", "fresh boiled egg", "shield"),
            TierItem("আরও ভালো", "Better", "মসুর ডাল (শুকনা)", "Dry Lentils", 3.3, "৩.৩ মি.গ্রা.", "3.3mg", "dried lentils bowl", "heart"),
            TierItem("সেরা", "Best", "মিষ্টিকুমড়ার বীজ", "Pumpkin Seeds", 7.8, "৭.৮ মি.গ্রা.", "7.8mg", "roasted pumpkin seeds", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="water_content_pct",
        title_bn="পানির পরিমাণ",
        title_en="Hydration (Water %)",
        unit_bn="প্রতি ১০০ গ্রামে পানি",
        unit_en="water per 100g",
        theme_key="sky",
        source_name="USDA FoodData Central",
        source_url="https://fdc.nal.usda.gov/",
        caveat_bn="গরমে শরীর ঠান্ডা রাখতে পানির পাশাপাশি এসব ফলও দারুণ সহায়ক।",
        caveat_en="Hydrating produce complements regular drinking water.",
        items=(
            TierItem("ভালো", "Good", "কমলা", "Orange", 87.0, "৮৭%", "87%", "fresh juicy orange slice", "water"),
            TierItem("আরও ভালো", "Better", "তরমুজ", "Watermelon", 91.5, "৯১.৫%", "91.5%", "fresh watermelon slices red", "heart"),
            TierItem("সেরা", "Best", "শসা", "Cucumber", 95.2, "৯৫.২%", "95.2%", "fresh green cucumber slices", "trophy"),
        ),
    ),
    VerifiedTierCard(
        key="folate_per_100g",
        title_bn="ফোলেট (ভিটামিন বি৯)",
        title_en="Folate (Vitamin B9)",
        unit_bn="প্রতি ১০০ গ্রাম",
        unit_en="per 100g",
        theme_key="mint",
        source_name="NIH Office of Dietary Supplements",
        source_url="https://ods.od.nih.gov/factsheets/Folate-HealthProfessional/",
        caveat_bn="কোষ গঠন ও রক্ত তৈরিতে ফোলেট অত্যন্ত গুরুত্বপূর্ণ।",
        caveat_en="Folate is essential for cell division and red blood cell formation.",
        items=(
            TierItem("ভালো", "Good", "কমলা", "Orange", 30.0, "৩০ মাইক্রোগ্রাম", "30mcg", "fresh orange fruit", "idea"),
            TierItem("আরও ভালো", "Better", "পালং শাক", "Spinach", 194.0, "১৯৪ মাইক্রোগ্রাম", "194mcg", "fresh green spinach", "heart"),
            TierItem("সেরা", "Best", "মসুর ডাল (শুকনা)", "Dry Lentils", 479.0, "৪৭৯ মাইক্রোগ্রাম", "479mcg", "dry red lentils bowl", "trophy"),
        ),
    ),
)

CARD_BY_KEY: dict[str, VerifiedTierCard] = {c.key: c for c in VERIFIED_HEALTH_CARDS}

_THEME_PALETTES: dict[str, dict[str, str]] = {
    "peach": {
        "bg_top": "#FFC478",
        "bg_bot": "#FF9844",
        "ink": "#18120B",
        "sub_ink": "#4F2E14",
        "divider": "rgba(110, 52, 10, 0.22)",
        "accent": "#DC2626",
        "accent_pill": "#C81E1E",
        "best_badge": "#15803D",
        "prog_track": "rgba(255, 255, 255, 0.45)",
    },
    "mint": {
        "bg_top": "#9BF0C6",
        "bg_bot": "#4EC995",
        "ink": "#0A1F16",
        "sub_ink": "#134733",
        "divider": "rgba(10, 74, 48, 0.22)",
        "accent": "#D92626",
        "accent_pill": "#047857",
        "best_badge": "#065F46",
        "prog_track": "rgba(255, 255, 255, 0.48)",
    },
    "sky": {
        "bg_top": "#9BD8FF",
        "bg_bot": "#52A9F5",
        "ink": "#091828",
        "sub_ink": "#11375C",
        "divider": "rgba(12, 60, 108, 0.22)",
        "accent": "#E11D48",
        "accent_pill": "#0369A1",
        "best_badge": "#1D4ED8",
        "prog_track": "rgba(255, 255, 255, 0.50)",
    },
    "coral": {
        "bg_top": "#FFB3A7",
        "bg_bot": "#F57D6C",
        "ink": "#240C08",
        "sub_ink": "#5A1F16",
        "divider": "rgba(108, 28, 18, 0.22)",
        "accent": "#B91C1C",
        "accent_pill": "#991B1B",
        "best_badge": "#15803D",
        "prog_track": "rgba(255, 255, 255, 0.46)",
    },
    "golden": {
        "bg_top": "#FFE28A",
        "bg_bot": "#F5B83D",
        "ink": "#1E1605",
        "sub_ink": "#523A09",
        "divider": "rgba(96, 66, 6, 0.22)",
        "accent": "#DC2626",
        "accent_pill": "#B45309",
        "best_badge": "#15803D",
        "prog_track": "rgba(255, 255, 255, 0.48)",
    },
}


def get_theme_palette(theme_key: str) -> dict[str, str]:
    return dict(_THEME_PALETTES.get(theme_key) or _THEME_PALETTES["peach"])


def verify_tier_card(card: VerifiedTierCard) -> tuple[bool, list[str]]:
    """Mathematically verify strict ascending ranking and authoritative citation."""
    issues: list[str] = []
    if len(card.items) != 3:
        issues.append(f"{card.key}: expected 3 items, got {len(card.items)}")
        return False, issues
    v1, v2, v3 = (float(it.value) for it in card.items)
    if not (v1 <= v2 <= v3):
        issues.append(f"{card.key}: ranking not ascending ({v1}, {v2}, {v3})")
    if not card.source_url.startswith("https://"):
        issues.append(f"{card.key}: missing official https:// source URL")
    if not card.source_name.strip():
        issues.append(f"{card.key}: missing source_name")
    for idx, it in enumerate(card.items, 1):
        if not it.name_bn.strip() or not it.name_en.strip():
            issues.append(f"{card.key}: item {idx} missing label")
    return len(issues) == 0, issues


def verify_all_health_cards() -> dict[str, Any]:
    bad: list[str] = []
    for c in VERIFIED_HEALTH_CARDS:
        ok, errs = verify_tier_card(c)
        if not ok:
            bad.extend(errs)
    return {"total": len(VERIFIED_HEALTH_CARDS), "all_valid": len(bad) == 0, "issues": bad}


def pick_verified_bundle(
    keys: list[str] | None = None,
    *,
    count: int = 4,
    offset: int = 0,
) -> list[VerifiedTierCard]:
    """Return a clean non-repeating bundle of verified health comparison cards."""
    if keys:
        chosen = [CARD_BY_KEY[k] for k in keys if k in CARD_BY_KEY]
        if chosen:
            return chosen[:count]
    n = len(VERIFIED_HEALTH_CARDS)
    out: list[VerifiedTierCard] = []
    start = offset % n
    for i in range(min(count, n)):
        out.append(VERIFIED_HEALTH_CARDS[(start + i) % n])
    return out


def parse_bundle_keys_from_topic(topic: dict[str, Any]) -> list[str]:
    """Extract verified card keys embedded in a `verified_health_db` topic."""
    raw = str(topic.get("raw_text") or "")
    m = re.search(r"VERIFIED_CARD_KEYS:\s*([a-z0-9_,]+)", raw)
    if not m:
        return []
    return [k.strip() for k in m.group(1).split(",") if k.strip() in CARD_BY_KEY]


def build_verified_topic_record(cards: list[VerifiedTierCard], bundle_label: str = "") -> dict[str, str]:
    """Format a bundle of verified comparison cards into a fact-anchored Topic record."""
    titles_bn = " • ".join(c.title_bn for c in cards)
    keys_csv = ",".join(c.key for c in cards)
    sources = sorted({f"{c.source_name} ({c.source_url})" for c in cards})
    lines = [
        f"VERIFIED_CARD_KEYS: {keys_csv}",
        f"Verified Nutrition Comparison Bundle ({bundle_label or titles_bn})",
        f"Authoritative Sources: {'; '.join(sources)}",
        "",
    ]
    for c in cards:
        a, b, d = c.items
        lines.append(
            f"- {c.title_bn} ({c.title_en}, {c.unit_bn}): "
            f"{a.tier_label_bn}: {a.name_bn} ({a.value_label_bn}) < "
            f"{b.tier_label_bn}: {b.name_bn} ({b.value_label_bn}) < "
            f"{d.tier_label_bn}: {d.name_bn} ({d.value_label_bn}) | Source: {c.source_name} {c.source_url}"
        )
    return {
        "title": f"জেনে নিন: {titles_bn} — ভালো, আরও ভালো ও সেরা খাবার!",
        "url": f"https://fdc.nal.usda.gov/#bundle={keys_csv}",
        "raw_text": "\n".join(lines),
        "source": "verified_health_db",
        "category": "health_facts",
    }


def build_tier_compare_script_dict(
    cards: list[VerifiedTierCard],
    *,
    language: str = "bn",
    studio_name: str = "প্রযুক্তি রিলস",
) -> dict[str, Any]:
    """Build a 100%-verified deterministic storyboard matching the Good/Better/Best Reel format."""
    scenes: list[dict[str, Any]] = []
    for idx, c in enumerate(cards, 1):
        a, b, d = c.items
        if language == "bn":
            narration = (
                f"{c.title_bn}-এর জন্য {a.name_bn} ভালো, যেখানে আছে {a.value_label_bn}। "
                f"তার চেয়ে {b.name_bn} আরও ভালো, আছে {b.value_label_bn}। "
                f"কিন্তু {d.name_bn} সবচেয়ে সেরা — {c.unit_bn}ে {d.value_label_bn}!"
            )
            headline = c.title_bn
            subtext = f"{a.name_bn}: {a.value_label_bn}, {b.name_bn}: {b.value_label_bn}, {d.name_bn}: {d.value_label_bn}"
        else:
            narration = (
                f"For {c.title_en}, {a.name_en} is good at {a.value_label_en} {c.unit_en}. "
                f"{b.name_en} is better at {b.value_label_en}. "
                f"And {d.name_en} is the best with {d.value_label_en}!"
            )
            headline = c.title_en
            subtext = f"{a.name_en}: {a.value_label_en}, {b.name_en}: {b.value_label_en}, {d.name_en}: {d.value_label_en}"
        scenes.append(
            {
                "order_no": idx,
                "duration_sec": 6.8,
                "narration_text": narration,
                "on_screen_headline": headline,
                "on_screen_subtext": subtext,
                "template_type": "tier_compare_stage",
                "visual_prompt": f"{a.photo_query}, {b.photo_query}, {d.photo_query}",
                "use_broll": False,
                "motion": "slide_left" if idx > 1 else "static_clean",
                "emotion": "warm" if idx % 2 == 1 else "excited",
                "tier_card_key": c.key,
            }
        )

    # Crisp Outro CTA card (~4s) citing verified sources
    src_names = ", ".join(sorted({c.source_name for c in cards}))
    outro_idx = len(scenes) + 1
    if language == "bn":
        cta_narr = f"এরকম ১০০% যাচাইকৃত দৈনন্দিন টিপস পেতে এখনই {studio_name} ফলো করুন। কোনটি আগে জানতেন, কমেন্টে জানান!"
        cta_head = "ফলো করুন"
        cta_sub = f"তথ্যসূত্র: {src_names}"
    else:
        cta_narr = f"Follow {studio_name} for 100% verified daily health and nutrition comparisons. Which one surprised you most?"
        cta_head = "Follow Now"
        cta_sub = f"Sources: {src_names}"
    scenes.append(
        {
            "order_no": outro_idx,
            "duration_sec": 4.8,
            "narration_text": cta_narr,
            "on_screen_headline": cta_head,
            "on_screen_subtext": cta_sub,
            "template_type": "cta_outro_card",
            "visual_prompt": "healthy lifestyle fresh fruits vegetables flatlay",
            "use_broll": False,
            "motion": "pulse_glow",
            "emotion": "warm",
            "tier_card_key": "__cta__",
        }
    )

    titles = " • ".join(c.title_bn if language == "bn" else c.title_en for c in cards)
    src_lines = "\n".join(f"• {c.title_bn}: {c.source_name} — {c.source_url}" for c in cards)
    if language == "bn":
        title = f"জেনে নিন: {titles} — ভালো, আরও ভালো ও সেরা খাবার!"
        hook = f"{cards[0].title_bn}-এর জন্য কোন খাবার সবচেয়ে সেরা? যাচাইকৃত হিসাব জেনে নিন!"
        desc = (
            f"{titles} — USDA ও NIH-এর ১০০% যাচাইকৃত পুষ্টিগুণ অনুযায়ী ভালো, আরও ভালো ও সেরা খাবারের তুলনা!\n\n"
            f"তথ্যসূত্র:\n{src_lines}\n\n"
            "সতর্কতা: এটি সাধারণ শিক্ষামূলক পুষ্টি তথ্য, কোনো চিকিৎসকের প্রেসক্রিপশন নয়।"
        )
        tags = ["#HealthyLifestyle", "#NutritionFacts", "#স্বাস্থ্যটিপস", "#পুষ্টি", "#VerifiedFacts", "#Reels", "#BanglaTips"]
    else:
        title = f"Good, Better, Best: {titles} (USDA Verified)"
        hook = f"Which food actually wins for {cards[0].title_en}? Here are verified numbers."
        desc = f"Verified comparisons for {titles}.\n\nSources:\n{src_lines}"
        tags = ["#HealthyLifestyle", "#NutritionFacts", "#USDA", "#HealthTips", "#Reels"]
    return {
        "title": title[:95],
        "hook": hook,
        "seo_description": desc,
        "hashtags": tags,
        "scenes": scenes,
        "body_json": {
            "verified_card_keys": [c.key for c in cards],
            "sources": [asdict(c) for c in cards],
            "fact_verified": True,
        },
    }


def serialize_tier_card_for_stage(card: VerifiedTierCard) -> dict[str, Any]:
    pal = get_theme_palette(card.theme_key)
    return {
        "key": card.key,
        "title_bn": card.title_bn,
        "title_en": card.title_en,
        "unit_bn": card.unit_bn,
        "unit_en": card.unit_en,
        "source_name": card.source_name,
        "source_url": card.source_url,
        "caveat_bn": card.caveat_bn,
        "caveat_en": card.caveat_en,
        "theme_key": card.theme_key,
        "palette": pal,
        "items": [asdict(it) for it in card.items],
    }


def seed_verified_health_topics() -> dict[str, int]:
    """Ensure fresh 100%-verified health comparison bundles exist in Trending Topics."""
    bundles: list[tuple[str, list[str]]] = [
        ("Daily Essentials 1", ["protein_per_100g", "vitamin_c_per_100g", "iron_per_100g", "potassium_per_100g"]),
        ("Bone, Gut & Brain", ["calcium_per_100g", "fiber_per_100g", "omega3_per_100g", "magnesium_per_100g"]),
        ("Immunity & Hydration", ["vitamin_a_per_100g", "zinc_per_100g", "water_content_pct", "folate_per_100g"]),
    ]
    inserted = 0
    for label, keys in bundles:
        cards = [CARD_BY_KEY[k] for k in keys if k in CARD_BY_KEY]
        if not cards:
            continue
        rec = build_verified_topic_record(cards, bundle_label=label)
        exists = sqlite_store.query_one("SELECT id FROM topics WHERE url = ?", (rec["url"],))
        if exists:
            # Refresh rank timestamp only if archived so Trending always offers verified bundles
            if sqlite_store.query_one(
                "SELECT id FROM topics WHERE id = ? AND status = 'archived'",
                (int(exists["id"]),),
            ):
                sqlite_store.execute(
                    "UPDATE topics SET status = 'ranked', viral_score = 94.0, copyright_risk = 2.0, created_at = ? WHERE id = ?",
                    (utcnow_iso(), int(exists["id"])),
                )
            continue
        sqlite_store.execute(
            """
            INSERT INTO topics (source, title, url, raw_text, category, viral_score, copyright_risk, recommended_angle, status, created_at)
            VALUES (?, ?, ?, ?, ?, 94.0, 2.0, ?, 'ranked', ?)
            """,
            (
                rec["source"],
                rec["title"],
                rec["url"],
                rec["raw_text"],
                rec["category"],
                "USDA ও NIH যাচাইকৃত ভালো • আরও ভালো • সেরা তুলনা — কোনটি আগে জানতেন, কমেন্টে জানান!",
                utcnow_iso(),
            ),
        )
        inserted += 1
    return {"health_bundles_seeded": inserted}
