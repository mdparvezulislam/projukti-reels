"""Topic ranking agent prioritizing viral tech news, gadgets & updates (Gemini + Ollama)."""

from __future__ import annotations

import json
from typing import Any

from agent.scraper import enrich_topic_with_article
from core.ai_router import ai_router
from core.categories import TOPIC_CATEGORY_KEYS, classify_topic_category
from core.db import analytics_db, sqlite_store
from core.model_registry import get_model
from core.models import TopicRankingBatch

GADGET_VIRAL_WORDS = {
    "ai", "llm", "gemini", "chatgpt", "openai", "claude", "anthropic", "agent",
    "gpu", "rtx", "nvidia", "quantum", "fusion", "nasa", "spacex", "robot",
    "esp32", "arduino", "raspberry", "python", "rust", "linux", "docker", "github",
    "open-source", "opensource", "security", "breach", "hack", "zero-day", "scam",
    "malware", "ransomware", "lawsuit", "free", "update", "windows", "release",
}

PHONE_REVIEW_WORDS = (
    "smartphone review", "phone review", "camera test", "camera design", "camera bump",
    "battery test", "mah battery", "unboxing", "hands-on", "hands on", "gsmarena",
    "geekbench", "antutu", "table wobble", "foldable phone", "oneplus ", "redmi ",
    "poco ", "vivo ", "oppo ", "realme ", "iphone duo", "iphone 17", "iphone 18",
    "galaxy s25", "galaxy s26", "pixel 10", "pixel 11", "$99 phone", "budget phone",
)

SOURCE_BONUS: dict[str, float] = {
    "gsmarena": -25.0,
    "9to5mac": -6.0,
    "androidauthority": -6.0,
    "gnews_tech_us": 11.0,
    "gnews_ai": 14.0,
    "gnews_bn_tech": 14.0,
    "gnews_bd_top": 14.0,
    "gnews_bd_viral": 14.0,
    "gtrends_bd": 16.0,
    "gtrends_us": 11.0,
    "gnews_sci_us": 12.0,
    "gnews_security": 13.0,
    "gnews_diy": 12.0,
    "theverge": 9.0,
    "techcrunch": 10.0,
    "engadget": 6.0,
    "arstechnica": 9.0,
    "hackernews": 10.0,
    "github_trending": 12.0,
}

LOW_INTEREST_HINTS = ("quarterly earnings", "series c", "b2b saas", "board member", "rfc ")


def _is_phone_review(title: str, raw_text: str, source: str) -> bool:
    """Detect pure smartphone hardware/camera/review stories excluded from Projukti Reels."""
    src = (source or "").lower()
    if src == "gsmarena":
        return True
    blob = f"{title} {raw_text[:260]}".lower()
    # Keep real AI / OS security / lawsuit / coding-agent stories even if they mention iPhone/Android
    keep_signals = ("ai agent", "coding agent", "zero-day", "vulnerability", "hack", "breach", "lawsuit", "malware", "scam", "security update")
    if any(k in blob for k in keep_signals):
        return False
    return any(p in blob for p in PHONE_REVIEW_WORDS)


def _heuristic_score(topic: dict[str, Any], hot_phrases: set[str]) -> tuple[float, float, str]:
    title = str(topic.get("title") or "")
    raw_txt = str(topic.get("raw_text") or "")
    src = str(topic.get("source") or "").lower()
    text = f"{title} {raw_txt}".lower()

    hot_hits = sum(1 for phrase in hot_phrases if phrase in text)
    gadget_hits = sum(1 for kw in GADGET_VIRAL_WORDS if kw in text)
    src_boost = SOURCE_BONUS.get(src, 4.0)
    short_title_penalty = 14.0 if len(title.split()) < 3 else 0.0
    noise_penalty = 16.0 if any(bad in text for bad in LOW_INTEREST_HINTS) else 0.0

    viral = 44.0 + src_boost + hot_hits * 4.5 + gadget_hits * 5.5 - short_title_penalty - noise_penalty
    if _is_phone_review(title, raw_txt, src):
        viral = min(viral, 30.0)
    viral = max(20.0, min(96.0, viral))
    risk = 12.0 if "leak" not in text and "movie" not in text and "trailer" not in text else 38.0
    angle = f"Full 60s breakdown of '{title[:72]}' — specs, impact & viewer debate"
    return round(viral, 1), round(risk, 1), angle


def rank_pending_topics(limit: int = 20) -> list[dict[str, Any]]:
    """Enrich thin headlines, score viral tech/gadget impact, and rank pending topics."""
    pending = sqlite_store.query_all(
        "SELECT id, source, title, url, raw_text FROM topics WHERE status = 'new' ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    if not pending:
        return []

    hot_rows = analytics_db.top_hook_candidates(limit=25)
    hot_phrases = [r["phrase"] for r in hot_rows]
    hot_set = set(hot_phrases)

    # Enrich top thin items before AI ranking so sparse HackerNews/RSS titles get real context
    thin_candidates = [t for t in pending if len(str(t.get("raw_text") or "")) < 180][:4]
    for tc in thin_candidates:
        try:
            updated_tc = enrich_topic_with_article(int(tc["id"]), min_chars=240)
            tc["raw_text"] = updated_tc.get("raw_text", tc.get("raw_text", ""))
        except Exception:
            pass

    ranked_map: dict[int, dict[str, Any]] = {}

    if ai_router.has_gemini():
        payload = [
            {
                "topic_id": t["id"],
                "source": t["source"],
                "title": t["title"],
                "summary": str(t.get("raw_text") or "")[:450],
            }
            for t in pending
        ]
        prompt = (
            "You are the executive tech/gadget producer for Projukti Reels (Bangladeshi tech & gadget channel making 40-80s high-retention Reels).\n"
            f"Trending hook keywords from DuckDB: {json.dumps(hot_phrases[:15])}\n\n"
            "Score each candidate strongly preferring BANGLADESH TRENDING + AI, CYBERSECURITY, SCIENCE/SPACE, OPEN-SOURCE & DIY CODING:\n"
            "- High viral_score (82-96): Fresh breaking Bangladesh updates/tech/cyber warnings (Google Trends BD, Bangla news), AI agents/models/apps users can try today (Gemini, OpenAI, Claude, GitHub Trending), cybersecurity warnings/breaches/scams, NASA/SpaceX/quantum/robotics breakthroughs, ESP32/Arduino/Python DIY projects.\n"
            "- Medium score (55-75): Developer tools, tech startups, policy/lawsuits.\n"
            "- Low score (15-40): Smartphone hardware/camera/battery reviews (DO NOT pick phone reviews, unboxings, or camera wobble rumors!), cryptic single-word projects, dry enterprise B2B PR.\n"
            "- copyright_risk (0-100): 0 = factual public tech news / specs to explain originally; high = copyrighted movies/music/trailers.\n"
            "- recommended_angle: specific 1-sentence hook + key detail + viewer comment prompt for a 45-75s reel.\n"
            f"- category: pick the best category from {list(TOPIC_CATEGORY_KEYS)}.\n"
            "- should_produce: true if viral_score >= 65 and copyright_risk <= 35.\n\n"
            f"Topics:\n{json.dumps(payload, ensure_ascii=False)}"
        )
        try:
            res = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=TopicRankingBatch,
                model=get_model("fast"),
            )
            for item in res.rankings:
                ranked_map[item.topic_id] = item.model_dump()
        except Exception:
            ranked_map = {}

    if not ranked_map:
        ollama_prompt = (
            'Return JSON {"rankings": [{"topic_id": int, "viral_score": float, '
            '"copyright_risk": float, "recommended_angle": str, "should_produce": bool}]}. '
            "Prioritize AI agents/tools, cybersecurity warnings, science/space, open-source & ESP32/DIY coding for 45-75s reels (penalize pure smartphone hardware/camera reviews <=30): "
            f"{json.dumps([{'topic_id': t['id'], 'source': t['source'], 'title': t['title'], 'summary': str(t.get('raw_text') or '')[:180]} for t in pending])}"
        )
        ollama_res = ai_router.ollama_generate_json(ollama_prompt)
        if ollama_res and isinstance(ollama_res.get("rankings"), list):
            for item in ollama_res["rankings"]:
                if isinstance(item, dict) and "topic_id" in item:
                    ranked_map[int(item["topic_id"])] = item

    updated: list[dict[str, Any]] = []
    with sqlite_store.write_conn() as conn:
        for topic in pending:
            tid = int(topic["id"])
            if tid in ranked_map:
                info = ranked_map[tid]
                viral = float(info.get("viral_score", 60.0))
                risk = float(info.get("copyright_risk", 15.0))
                angle = str(info.get("recommended_angle", ""))[:220]
                ai_cat = str(info.get("category") or "").strip()
                category = ai_cat if ai_cat in TOPIC_CATEGORY_KEYS else classify_topic_category(
                    str(topic.get("title") or ""),
                    str(topic.get("raw_text") or ""),
                    str(topic.get("source") or ""),
                )
            else:
                viral, risk, angle = _heuristic_score(topic, hot_set)
                category = classify_topic_category(
                    str(topic.get("title") or ""),
                    str(topic.get("raw_text") or ""),
                    str(topic.get("source") or ""),
                )

            if _is_phone_review(str(topic.get("title") or ""), str(topic.get("raw_text") or ""), str(topic.get("source") or "")):
                viral = min(viral, 30.0)
            conn.execute(
                """
                UPDATE topics
                SET viral_score = ?, copyright_risk = ?, recommended_angle = ?, category = ?, status = 'ranked'
                WHERE id = ?
                """,
                (viral, risk, angle, category, tid),
            )
            updated.append(
                {
                    "id": tid,
                    "title": topic["title"],
                    "category": category,
                    "viral_score": viral,
                    "copyright_risk": risk,
                    "recommended_angle": angle,
                }
            )

    updated.sort(key=lambda x: x["viral_score"] - x["copyright_risk"], reverse=True)
    return updated
