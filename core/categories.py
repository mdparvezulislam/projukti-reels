"""Canonical Reel content categories, Google News/Trends RSS feeds, and classifier."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CategorySpec:
    """Metadata and signal keywords for one automated Reel content category."""

    key: str
    label: str
    label_bn: str
    description: str
    recommended_style: str
    keywords: tuple[str, ...]
    google_feeds: tuple[tuple[str, str], ...] = ()


CONTENT_CATEGORIES: tuple[CategorySpec, ...] = (
    CategorySpec(
        key="all",
        label="All Trending (Auto Mix)",
        label_bn="সব ট্রেন্ডিং (অটো সেরা বাছাই)",
        description="Automatically ranks & picks the highest viral velocity topic across every active feed.",
        recommended_style="threejs_3d",
        keywords=(),
    ),
    CategorySpec(
        key="ai_tech",
        label="AI, Agents & Software",
        label_bn="AI, নতুন সফটওয়্যার ও অটোমেশন",
        description="Gemini, OpenAI, Claude, LLMs, AI video/voice apps, and major developer releases.",
        recommended_style="threejs_3d",
        keywords=(
            "ai", "llm", "gemini", "openai", "chatgpt", "claude", "anthropic",
            "gpt", "agent", "copilot", "perplexity", "deepseek", "midjourney",
            "sora", "runway", "nvidia", "cuda", "automation", "software", "model",
            "এআই", "কৃত্রিম বুদ্ধিমত্তা", "চ্যাটজিপিটি", "জেমিনি",
        ),
        google_feeds=(
            (
                "gnews_ai",
                "https://news.google.com/rss/search?q=AI+Gemini+OpenAI+ChatGPT+Claude+when:2d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_bn_tech",
                "https://news.google.com/rss/search?q=AI+প্রযুক্তি+সফটওয়্যার+when:3d&hl=bn&gl=BD&ceid=BD:bn",
            ),
        ),
    ),
    CategorySpec(
        key="science_space",
        label="Science, Space & Future Tech",
        label_bn="বিজ্ঞান, স্পেস ও ভবিষ্যৎ প্রযুক্তি",
        description="SpaceX, NASA, quantum breakthroughs, fusion, biotech, robotics, and EV energy.",
        recommended_style="threejs_3d",
        keywords=(
            "nasa", "space", "spacex", "rocket", "mars", "moon", "quantum",
            "superconduct", "fusion", "nuclear", "solar", "biotech", "scientist",
            "researcher", "discovery", "robot", "humanoid", "physics", "biology",
            "cancer", "telescope", "james webb", "satellite", "galaxy", "exoplanet",
            "নাসা", "মহাকাশ", "বিজ্ঞান", "রোবট", "গবেষণা", "কোয়ান্টাম",
        ),
        google_feeds=(
            (
                "gnews_sci_us",
                "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_sci_bn",
                "https://news.google.com/rss/search?q=নাসা+মহাকাশ+বিজ্ঞান+আবিষ্কার+when:7d&hl=bn&gl=BD&ceid=BD:bn",
            ),
        ),
    ),
    CategorySpec(
        key="cyber_security",
        label="Cybersecurity & Scams",
        label_bn="সাইবার সিকিউরিটি ও সতর্কবার্তা",
        description="Data breaches, zero-days, malware, outages, bans, privacy changes & user safety.",
        recommended_style="threejs_3d",
        keywords=(
            "security", "cyber", "cybersecurity", "hack", "hacker", "breach", "leak", "malware",
            "ransomware", "scam", "phishing", "zero-day", "vulnerability", "cve", "password",
            "passkey", "outage", "suspend", "privacy", "spyware", "backdoor", "lawsuit",
            "সাইবার", "হ্যাকার", "হ্যাকিং", "হামলা", "তথ্য ফাঁস", "প্রতারণা", "স্ক্যাম", "পাসওয়ার্ড", "ফিশিং", "ম্যালওয়্যার", "র‍্যানসমওয়্যার",
        ),
        google_feeds=(
            (
                "gnews_security",
                "https://news.google.com/rss/search?q=cybersecurity+hack+data+breach+scam+when:3d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_security_bn",
                "https://news.google.com/rss/search?q=সাইবার+হামলা+হ্যাকার+তথ্য+ফাঁস+প্রতারণা+when:7d&hl=bn&gl=BD&ceid=BD:bn",
            ),
        ),
    ),
    CategorySpec(
        key="coding_diy",
        label="DIY Hardware, ESP32 & Coding",
        label_bn="হার্ডওয়্যার প্রজেক্ট, ESP32 ও কোডিং",
        description="ESP32, Arduino, Raspberry Pi, sensors, electronics builds, Python & GitHub Trending.",
        recommended_style="blueprint_workbench",
        keywords=(
            "esp32", "arduino", "raspberry", "raspberry pi", "mosfet", "gpio", "sensor", "pcb",
            "drone", "circuit", "microcontroller", "python", "fastapi", "rust", "golang",
            "typescript", "linux", "docker", "github", "open-source", "opensource",
            "api", "cli", "sdk", "framework", "terminal", "coding", "robotics", "electronics",
            "কোডিং", "প্রোগ্রামিং", "পাইথন", "হার্ডওয়্যার", "রোবোটিক্স",
        ),
        google_feeds=(
            (
                "gnews_diy",
                "https://news.google.com/rss/search?q=ESP32+OR+Arduino+OR+Raspberry+Pi+OR+DIY+electronics+when:14d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_coding_tools",
                "https://news.google.com/rss/search?q=Python+OR+Rust+OR+GitHub+open+source+developer+tool+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
        ),
    ),
    CategorySpec(
        key="global_viral",
        label="Google Trends & Global Buzz",
        label_bn="গুগল ট্রেন্ডস ও ভাইরাল নিউজ",
        description="Live Google Daily Trends (Bangladesh & US) capturing breaking viral consumer waves.",
        recommended_style="vox_editorial",
        keywords=(
            "viral", "trending", "google trends", "tiktok", "youtube", "instagram",
            "meta", "creators", "monetization", "bangladesh",
            "বাংলাদেশ", "ঢাকা", "breaking", "million", "update",
        ),
        google_feeds=(
            (
                "gnews_tech_global",
                "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_global_viral_en",
                "https://news.google.com/rss/search?q=(breakthrough+OR+launch+OR+banned+OR+record+OR+million+OR+billion)+(AI+OR+tech+OR+science+OR+space)+when:2d&hl=en-US&gl=US&ceid=US:en",
            ),
        ),
    ),
    CategorySpec(
        key="geo_map_whatif",
        label="Map Animation & What-If Stories",
        label_bn="ম্যাপ অ্যানিমেশন ও What-If গল্প",
        description="Animated flag-clipped world maps, country-as-character skits, 3D globes & What-If simulations.",
        recommended_style="geo_map_story",
        keywords=(
            "what if", "যদি", "মানচিত্র", "ম্যাপ", "সীমান্ত", "রাজধানী", "মহাদেশ", "ভৌগোলিক",
            "ভূগোল", "প্রণালী", "সমুদ্র", "দ্বীপ", "geopolitic", "geopolitics", "geography",
            "world map", "border", "strait", "canal", "island", "earth", "continent", "atlas", "globe",
        ),
        google_feeds=(
            (
                "gnews_geo_world",
                "https://news.google.com/rss/search?q=geography+OR+world+borders+OR+map+OR+geopolitics+OR+strait+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_geo_bn",
                "https://news.google.com/rss/search?q=মানচিত্র+OR+সীমান্ত+OR+ভূগোল+OR+আন্তর্জাতিক+কূটনীতি+when:7d&hl=bn&gl=BD&ceid=BD:bn",
            ),
            (
                "gnews_geo_earth",
                "https://news.google.com/rss/search?q=earth+science+oceans+continents+climate+map+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
        ),
    ),
    CategorySpec(
        key="protocol_discipline",
        label="Ghost Mode, Routine & AI Protocols",
        label_bn="ঘোস্ট মোড, রুটিন ও AI প্রোটোকল",
        description="Dark-tactical 90-day self-improvement blueprints, dopamine detox, deep work & AI audit routines.",
        recommended_style="protocol_blueprint",
        keywords=(
            "ghost mode", "monk mode", "protocol", "routine", "রুটিন", "প্রোটোকল",
            "ডোপামিন", "dopamine", "deep work", "ডিপ ওয়ার্ক", "৯০ দিন", "90 day",
            "focus", "ফোকাস", "discipline", "ডিসিপ্লিন", "habit", "অভ্যাস",
            "জবাবদিহি", "শৃঙ্খলা", "productivity", "sleep", "ঘুম", "study", "পড়াশোনা",
            "time management", "স্মৃতিশক্তি", "মনোযোগ", "brain", "burnout",
        ),
        google_feeds=(
            (
                "gnews_protocol_en",
                "https://news.google.com/rss/search?q=productivity+OR+deep+work+OR+habits+OR+focus+OR+dopamine+detox+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_protocol_sleep",
                "https://news.google.com/rss/search?q=sleep+science+focus+brain+memory+discipline+study+tips+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_protocol_bn",
                "https://news.google.com/rss/search?q=মনোযোগ+OR+পড়াশোনা+OR+অভ্যাস+OR+ডিসিপ্লিন+OR+ঘুম+টিপস+when:14d&hl=bn&gl=BD&ceid=BD:bn",
            ),
        ),
    ),
    CategorySpec(
        key="health_facts",
        label="Health, Nutrition & Daily Facts",
        label_bn="স্বাস্থ্য, পুষ্টি ও যাচাইকৃত টিপস",
        description="100% USDA/NIH-verified Good • Better • Best nutrition rankings, daily health tips & science-backed facts.",
        recommended_style="tier_compare",
        keywords=(
            "nutrition", "vitamin", "protein", "iron", "potassium", "calcium", "fiber",
            "omega-3", "folate", "magnesium", "zinc", "diet", "healthy", "health",
            "nutrient", "heart health", "gut health", "blood sugar", "hydration", "exercise",
            "পুষ্টি", "ভিটামিন", "প্রোটিন", "আয়রন", "পটাশিয়াম", "ক্যালসিয়াম", "ফাইবার",
            "স্বাস্থ্য", "খাবার", "ডায়েট", "ডাল", "ডিম", "আমলকী", "পেয়ারা", "usda", "nih", "who",
            "রক্তচাপ", "হৃদরোগ", "ডায়াবেটিস", "ওজন", "পানি",
        ),
        google_feeds=(
            (
                "gnews_health_verified",
                "https://news.google.com/rss/search?q=nutrition+OR+vitamin+OR+protein+study+Harvard+OR+NIH+OR+Mayo+Clinic+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_health_science",
                "https://news.google.com/rss/search?q=healthy+food+science+diet+heart+gut+health+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_health_bn",
                "https://news.google.com/rss/search?q=পুষ্টি+ভিটামিন+প্রোটিন+খাবার+উপকারিতা+when:7d&hl=bn&gl=BD&ceid=BD:bn",
            ),
        ),
    ),
    CategorySpec(
        key="sports_viral",
        label="Sports, Cricket & Viral Highlights",
        label_bn="স্পোর্টস, ক্রিকেট ও ভাইরাল ফ্যাক্টস",
        description="Cricket records, Bangladesh Tigers, football milestones, Olympic feats & fascinating sports stats.",
        recommended_style="threejs_3d",
        keywords=(
            "cricket", "ক্রিকেট", "football", "ফুটবল", "fifa", "icc", "bpl", "ipl",
            "bangladesh cricket", "টাইগার", "সাকিব", "লিটন", "মেসি", "রোনালদো", "messi",
            "ronaldo", "mbappe", "world cup", "বিশ্বকাপ", "রেকর্ড", "goal",
            "গোল", "wicket", "উইকেট", "century", "সেঞ্চুরি", "match", "ম্যাচ", "tournament",
            "টুর্নামেন্ট", "olympic", "অলিম্পিক", "sports", "খেলা", "স্পোর্টস",
        ),
        google_feeds=(
            (
                "gnews_sports_bd",
                "https://news.google.com/rss/search?q=বাংলাদেশ+ক্রিকেট+ফুটবল+রেকর্ড+FIFA+ICC+when:2d&hl=bn&gl=BD&ceid=BD:bn",
            ),
            (
                "gnews_sports_global",
                "https://news.google.com/rss/search?q=cricket+football+world+record+stats+highlight+when:2d&hl=en-US&gl=US&ceid=US:en",
            ),
        ),
    ),
)

VALID_CATEGORY_KEYS: tuple[str, ...] = tuple(c.key for c in CONTENT_CATEGORIES)
TOPIC_CATEGORY_KEYS: tuple[str, ...] = tuple(c.key for c in CONTENT_CATEGORIES if c.key != "all")
CATEGORY_BY_KEY: dict[str, CategorySpec] = {c.key: c for c in CONTENT_CATEGORIES}


def normalize_category_key(value: str | None) -> str:
    """Return a validated category key, defaulting safely to 'all'."""
    clean = str(value or "").strip().lower()
    return clean if clean in CATEGORY_BY_KEY else "all"


def classify_topic_category(
    title: str,
    raw_text: str = "",
    source: str = "",
) -> str:
    """Deterministically classify a topic into one of our actionable Reel categories."""
    src = (source or "").strip().lower()
    hay = f"{title} {raw_text[:1200]}".lower()

    # Source priors when unambiguous
    if src in {"gnews_security", "gnews_security_bn", "bleepingcomputer", "thehackernews", "krebsonsecurity"}:
        return "cyber_security"
    if src in {"gnews_sci_us", "gnews_sci_bn", "nasa_breaking", "sciencedaily_space", "space_com", "bbc_science"}:
        return "science_space"
    if src in {"gnews_diy", "gnews_coding_tools", "hackaday", "raspberrypi"}:
        return "coding_diy"
    if src in {"verified_health_db", "gnews_health_verified", "gnews_health_science", "gnews_health_bn", "sciencedaily_nutri", "sciencedaily_fit", "medicalxpress"}:
        return "health_facts"
    if src in {"gnews_sports_bd", "gnews_sports_global", "espncricinfo", "bbc_sport"}:
        return "sports_viral"
    if src in {"gnews_geo_world", "gnews_geo_bn", "gnews_geo_earth", "visualcapitalist", "atlasobscura"}:
        return "geo_map_whatif"
    if src in {"gnews_protocol_en", "gnews_protocol_sleep", "gnews_protocol_bn", "sciencedaily_mind", "sciencedaily_sleep", "fs_blog"}:
        return "protocol_discipline"

    def _kw_match(kw: str, text: str) -> bool:
        if kw.isascii():
            # Strict word-boundary match prevents "nih" matching "nihilism", "who" matching "whole", "ai" matching "detail"!
            return bool(re.search(rf"\b{re.escape(kw)}\b", text))
        return kw in text

    title_low = (title or "").lower()
    scores: dict[str, int] = {k: 0 for k in TOPIC_CATEGORY_KEYS}
    for spec in CONTENT_CATEGORIES:
        if spec.key == "all":
            continue
        for kw in spec.keywords:
            if _kw_match(kw, hay):
                weight = 3 if _kw_match(kw, title_low) else 1
                if spec.key in {"geo_map_whatif", "global_viral"} and kw in {"বাংলাদেশ", "bangladesh", "দেশ", "বিশ্ব", "world"}:
                    weight = 1
                scores[spec.key] += weight

    if src == "github_trending":
        scores["coding_diy"] += 3
    elif src in {"gtrends_bd", "gtrends_us"}:
        scores["global_viral"] += 3
    elif src in {"gnews_ai", "hackernews", "gnews_bn_tech"}:
        scores["ai_tech"] += 2

    best_key = max(TOPIC_CATEGORY_KEYS, key=lambda k: scores[k])
    if scores[best_key] > 0:
        return best_key
    if src in {"gtrends_bd", "gtrends_us"}:
        return "global_viral"
    return "ai_tech"


def get_google_category_feeds() -> list[tuple[str, str]]:
    """Collect all category-backed Google News RSS feeds cleanly."""
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for spec in CONTENT_CATEGORIES:
        for src, url in spec.google_feeds:
            if url not in seen:
                seen.add(url)
                out.append((src, url))
    return out


def list_categories_payload() -> list[dict[str, Any]]:
    """Serializable category metadata list for API & Next.js UI."""
    return [
        {
            "key": c.key,
            "label": c.label,
            "label_bn": c.label_bn,
            "description": c.description,
            "recommended_style": c.recommended_style,
        }
        for c in CONTENT_CATEGORIES
    ]
