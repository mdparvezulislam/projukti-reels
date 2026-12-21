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
    "iphone", "samsung", "galaxy", "pixel", "oneplus", "xiaomi", "apple", "mac",
    "macbook", "ipad", "ai", "gemini", "chatgpt", "openai", "claude", "gpu", "rtx",
    "snapdragon", "chip", "battery", "mah", "camera", "laptop", "smartphone", "gadget",
    "launch", "official", "price", "specs", "review", "free", "update", "feature",
    "android", "ios", "windows", "security", "breach", "hack", "leaked", "ultra",
}

SOURCE_BONUS: dict[str, float] = {
    "gsmarena": 14.0,
    "9to5mac": 12.0,
    "androidauthority": 12.0,
    "gnews_tech_us": 13.0,
    "gnews_ai": 13.0,
    "gnews_bn_tech": 12.0,
    "gtrends_bd": 14.0,
    "gtrends_us": 11.0,
    "gnews_sci_us": 10.0,
    "gnews_security": 11.0,
    "gnews_diy": 10.0,
    "theverge": 10.0,
    "techcrunch": 9.0,
    "engadget": 8.0,
    "arstechnica": 7.0,
    "hackernews": 3.0,
    "github_trending": 5.0,
}

LOW_INTEREST_HINTS = ("quarterly earnings", "series c", "b2b saas", "board member", "rfc ")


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
    viral = max(25.0, min(96.0, viral))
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
            "Score each candidate strongly preferring MASS-APPEAL VIRAL TECH NEWS & NEW GADGETS:\n"
            "- High viral_score (80-96): New smartphones (OnePlus/Samsung/iPhone/Pixel), chips/GPUs, shocking battery/camera specs, viral AI apps/models users can try today, price shocks, consumer security warnings, or major Windows/Android/iOS feature updates.\n"
            "- Medium score (55-75): Developer tools, tech startups, open-source releases.\n"
            "- Low score (20-50): Cryptic single-word projects, dry enterprise B2B news, internal corporate PR.\n"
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
            "Prioritize smartphones, gadgets, viral AI tools, breaking updates & security news for 45-75s tech reels (give 80+ to consumer gadgets/AI, <=45 to obscure CLI tools): "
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
