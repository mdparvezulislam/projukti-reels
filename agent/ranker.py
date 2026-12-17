"""Topic ranking agent: combines DuckDB hook trends with Ollama qwen3.5:4b / Gemini 3.5 Flash-Lite."""

from __future__ import annotations

import json
from typing import Any

from core.ai_router import ai_router
from core.db import analytics_db, sqlite_store
from core.model_registry import get_model
from core.models import TopicRankingBatch


def _heuristic_score(topic: dict[str, Any], hot_phrases: set[str]) -> tuple[float, float, str]:
    text = f"{topic['title']} {topic['raw_text']}".lower()
    hits = sum(1 for phrase in hot_phrases if phrase in text)
    viral = min(92.0, 52.0 + hits * 6.5 + (8.0 if "ai" in text or "apple" in text else 0.0))
    risk = 12.0 if "leak" not in text and "movie" not in text else 35.0
    angle = f"Explain why '{topic['title'][:75]}' matters for devs & creators in 45s"
    return round(viral, 1), round(risk, 1), angle


def rank_pending_topics(limit: int = 15) -> list[dict[str, Any]]:
    """Rank unranked topics on viral potential and copyright safety."""
    pending = sqlite_store.query_all(
        "SELECT id, source, title, url, raw_text FROM topics WHERE status = 'new' ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    if not pending:
        return []

    hot_rows = analytics_db.top_hook_candidates(limit=25)
    hot_phrases = [r["phrase"] for r in hot_rows]

    ranked_map: dict[int, dict[str, Any]] = {}

    # 1. Try Gemini 3.5 Flash-Lite structured ranking first when API key is configured
    if ai_router.has_gemini():
        payload = [
            {"topic_id": t["id"], "source": t["source"], "title": t["title"], "summary": t["raw_text"][:350]}
            for t in pending
        ]
        prompt = (
            "You are the executive producer for Projukti Reels (a Bangladeshi tech Shorts/Reels channel).\n"
            f"Trending hook phrases from DuckDB analytics: {json.dumps(hot_phrases[:15])}\n\n"
            "Score each candidate topic:\n"
            "- viral_score (0-100): curiosity, practical impact, visual tech demo potential.\n"
            "- copyright_risk (0-100): 0 = safe public news/OSS fact to explain from scratch; "
            "high = copyrighted trailer/music/celebrity rumor.\n"
            "- recommended_angle: crisp 1-sentence angle for a 45s Bangla reel.\n"
            "- should_produce: true if viral_score >= 60 and copyright_risk <= 35.\n\n"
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

    # 2. Fallback to local Ollama qwen3.5:4b if Gemini unavailable or failed
    if not ranked_map:
        ollama_prompt = (
            "Return JSON {\"rankings\": [{\"topic_id\": int, \"viral_score\": float, "
            "\"copyright_risk\": float, \"recommended_angle\": str, \"should_produce\": bool}]}. "
            f"Rank these tech topics for 45-sec viral tech reels: {json.dumps([{'topic_id': t['id'], 'title': t['title']} for t in pending])}"
        )
        ollama_res = ai_router.ollama_generate_json(ollama_prompt)
        if ollama_res and isinstance(ollama_res.get("rankings"), list):
            for item in ollama_res["rankings"]:
                if isinstance(item, dict) and "topic_id" in item:
                    ranked_map[int(item["topic_id"])] = item

    # 3. Deterministic heuristic fallback for remaining topics
    hot_set = set(hot_phrases)
    updated: list[dict[str, Any]] = []
    with sqlite_store.write_conn() as conn:
        for topic in pending:
            tid = int(topic["id"])
            if tid in ranked_map:
                info = ranked_map[tid]
                viral = float(info.get("viral_score", 60.0))
                risk = float(info.get("copyright_risk", 15.0))
                angle = str(info.get("recommended_angle", ""))[:220]
            else:
                viral, risk, angle = _heuristic_score(topic, hot_set)

            conn.execute(
                """
                UPDATE topics
                SET viral_score = ?, copyright_risk = ?, recommended_angle = ?, status = 'ranked'
                WHERE id = ?
                """,
                (viral, risk, angle, tid),
            )
            updated.append(
                {
                    "id": tid,
                    "title": topic["title"],
                    "viral_score": viral,
                    "copyright_risk": risk,
                    "recommended_angle": angle,
                }
            )

    updated.sort(key=lambda x: x["viral_score"] - x["copyright_risk"], reverse=True)
    return updated
