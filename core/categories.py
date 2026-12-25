"""Canonical Reel content categories, Google News/Trends RSS feeds, and classifier."""

from __future__ import annotations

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
        recommended_style="explainer_clone",
        keywords=(),
    ),
    CategorySpec(
        key="ai_tech",
        label="AI, Agents & Software",
        label_bn="AI, নতুন সফটওয়্যার ও অটোমেশন",
        description="Gemini, OpenAI, Claude, LLMs, AI video/voice apps, and major developer releases.",
        recommended_style="explainer_clone",
        keywords=(
            "ai", "llm", "gemini", "openai", "chatgpt", "claude", "anthropic",
            "gpt", "agent", "copilot", "perplexity", "deepseek", "midjourney",
            "sora", "runway", "nvidia", "cuda", "automation", "software", "model",
        ),
        google_feeds=(
            (
                "gnews_ai",
                "https://news.google.com/rss/search?q=AI+Gemini+OpenAI+ChatGPT+Claude+when:1d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_bn_tech",
                "https://news.google.com/rss/search?q=AI+technology+cybersecurity+science+when:1d&hl=bn&gl=BD&ceid=BD:bn",
            ),
        ),
    ),
    CategorySpec(
        key="science_space",
        label="Science, Space & Future Tech",
        label_bn="বিজ্ঞান, স্পেস ও ভবিষ্যৎ প্রযুক্তি",
        description="SpaceX, NASA, quantum breakthroughs, fusion, biotech, robotics, and EV energy.",
        recommended_style="explainer_clone",
        keywords=(
            "nasa", "space", "spacex", "rocket", "mars", "moon", "quantum",
            "superconduct", "fusion", "nuclear", "solar", "biotech", "scientist",
            "researcher", "discovery", "robot", "humanoid", "physics", "biology",
            "medicine", "cancer", "telescope", "james webb", "satellite",
        ),
        google_feeds=(
            (
                "gnews_sci_us",
                "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en",
            ),
        ),
    ),
    CategorySpec(
        key="cyber_security",
        label="Cybersecurity & Scams",
        label_bn="সাইবার সিকিউরিটি ও সতর্কবার্তা",
        description="Data breaches, zero-days, malware, outages, bans, privacy changes & user safety.",
        recommended_style="explainer_clone",
        keywords=(
            "security", "hack", "breach", "leak", "malware", "ransomware", "scam",
            "phishing", "zero-day", "vulnerability", "cve", "password", "passkey",
            "outage", "suspend", "ban", "privacy", "warning", "virus", "spyware",
            "lawsuit", "fine",
        ),
        google_feeds=(
            (
                "gnews_security",
                "https://news.google.com/rss/search?q=cybersecurity+hack+data+breach+scam+when:3d&hl=en-US&gl=US&ceid=US:en",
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
            "esp32", "arduino", "raspberry", "mosfet", "gpio", "sensor", "pcb",
            "drone", "circuit", "microcontroller", "python", "fastapi", "rust",
            "typescript", "linux", "docker", "github", "open-source", "opensource",
            "api", "cli", "sdk", "framework", "terminal",
        ),
        google_feeds=(
            (
                "gnews_diy",
                "https://news.google.com/rss/search?q=ESP32+Arduino+Raspberry+Pi+coding+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
        ),
    ),
    CategorySpec(
        key="global_viral",
        label="Google Trends & Global Buzz",
        label_bn="গুগল ট্রেন্ডস ও ভাইরাল নিউজ",
        description="Live Google Daily Trends (Bangladesh & US) capturing breaking viral consumer waves.",
        recommended_style="explainer_clone",
        keywords=(
            "viral", "trending", "google trends", "tiktok", "youtube", "instagram",
            "meta", "creators", "monetization", "launch", "price", "bangladesh",
            "বাংলাদেশ", "ঢাকা", "breaking", "million", "record", "update",
        ),
        google_feeds=(
            (
                "gnews_bd_top",
                "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=bn&gl=BD&ceid=BD:bn",
            ),
            (
                "gnews_bd_viral",
                "https://news.google.com/rss/search?q=বাংলাদেশ+প্রযুক্তি+AI+সাইবার+বিজ্ঞান+when:1d&hl=bn&gl=BD&ceid=BD:bn",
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
            "what if", "যদি", "মানচিত্র", "ম্যাপ", "দেশ", "বাংলাদেশ", "ভারত", "চীন", "রাশিয়া",
            "আমেরিকা", "বিশ্ব", "সীমান্ত", "রাজধানী", "মহাদেশ", "ভৌগোলিক", "geopolitic",
            "world map", "country", "flag", "atlas", "globe", "battle royale",
        ),
        google_feeds=(
            (
                "gnews_geo_world",
                "https://news.google.com/rss/search?q=world+geography+borders+countries+map+what+if+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_geo_bn",
                "https://news.google.com/rss/search?q=বাংলাদেশ+বিশ্ব+সীমান্ত+মানচিত্র+ভূগোল+when:7d&hl=bn&gl=BD&ceid=BD:bn",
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
            "জবাবদিহি", "শৃঙ্খলা", "productivity", "গোল্ডেন ব্লক",
        ),
        google_feeds=(
            (
                "gnews_protocol_en",
                "https://news.google.com/rss/search?q=deep+work+dopamine+detox+productivity+routine+habits+when:7d&hl=en-US&gl=US&ceid=US:en",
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
            "পুষ্টি", "ভিটামিন", "প্রোটিন", "আয়রন", "পটাশিয়াম", "ক্যালসিয়াম", "ফাইবার",
            "স্বাস্থ্য", "খাবার", "ডায়েট", "ডাল", "ডিম", "আমলকী", "পেয়ারা", "usda", "nih", "who",
        ),
        google_feeds=(
            (
                "gnews_health_verified",
                "https://news.google.com/rss/search?q=nutrition+science+vitamin+protein+study+NIH+Harvard+Health+when:7d&hl=en-US&gl=US&ceid=US:en",
            ),
            (
                "gnews_health_bn",
                "https://news.google.com/rss/search?q=স্বাস্থ্য+পুষ্টি+ভিটামিন+প্রোটিন+গবেষণা+when:7d&hl=bn&gl=BD&ceid=BD:bn",
            ),
        ),
    ),
    CategorySpec(
        key="sports_viral",
        label="Sports, Cricket & Viral Highlights",
        label_bn="স্পোর্টস, ক্রিকেট ও ভাইরাল ফ্যাক্টস",
        description="Cricket records, Bangladesh Tigers, football milestones, Olympic feats & fascinating sports stats.",
        recommended_style="explainer_clone",
        keywords=(
            "cricket", "ক্রিকেট", "football", "ফুটবল", "fifa", "icc", "bpl", "ipl",
            "bangladesh cricket", "টাইগার", "সাকিব", "লিটন", "মেসি", "রোনালদো", "messi",
            "ronaldo", "mbappe", "world cup", "বিশ্বকাপ", "record", "রেকর্ড", "goal",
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
    if src == "gnews_security":
        return "cyber_security"
    if src == "gnews_sci_us":
        return "science_space"
    if src == "gnews_diy":
        return "coding_diy"
    if src in {"verified_health_db", "gnews_health_verified", "gnews_health_bn"}:
        return "health_facts"
    if src in {"gnews_sports_bd", "gnews_sports_global"}:
        return "sports_viral"

    scores: dict[str, int] = {k: 0 for k in TOPIC_CATEGORY_KEYS}
    for spec in CONTENT_CATEGORIES:
        if spec.key == "all":
            continue
        for kw in spec.keywords:
            if kw in hay:
                # Longer phrases & title matches carry extra weight
                weight = 3 if kw in (title or "").lower() else 1
                # Avoid generic country names ('বাংলাদেশ') hijacking sports/health/tech stories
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
