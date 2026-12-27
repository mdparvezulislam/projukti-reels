"""FastAPI backend server for Projukti Reels Studio."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import shutil
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from pydantic import BaseModel

from agent.hook_extractor import analyze_ingest_for_viral_hooks
from agent.publisher import (
    _count_today_posts_for_destination,
    mask_token,
    publish_render,
    run_autopilot_rule,
    sync_facebook_insights,
)
from agent.qc_agent import run_qc_for_render
from agent.ranker import rank_pending_topics
from agent.scraper import run_all_scrapers
from agent.script_gen import (
    add_script_scene,
    ai_auto_perfect_script,
    ai_rewrite_scene,
    delete_script_scene,
    expand_custom_brief,
    generate_custom_script,
    generate_script_for_topic,
    generate_scripts_from_ingest,
    move_script_scene,
)
from agent.video_ingestor import (
    detect_video_platform,
    ingest_local_video_file,
    ingest_video_link,
)
from agent.voice_stylist import (
    activate_voice_profile,
    delete_voice_profile,
    design_voice_from_style,
    list_voice_profiles,
    replicate_own_voice,
)
from api.automation_status import router as automation_status_router
from api.security import ensure_token_available, install_auth_middleware
from api.worker import worker
from core.ai_router import ai_router
from core.categories import CATEGORY_BY_KEY, list_categories_payload, normalize_category_key
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.events import job_events
from core.model_registry import get_model
from core.models import (
    AddSceneRequest,
    AutoPerfectRequest,
    AutopilotRuleRequest,
    BatchRenderRequest,
    CustomScriptRequest,
    DesignVoiceRequest,
    DestinationCreateRequest,
    ExpandBriefRequest,
    GenerateCopyRequest,
    GeneratedSocialCopy,
    GenerateFromIngestRequest,
    GeneratePipelineRequest,
    GroupShareUpdateRequest,
    MoveSceneRequest,
    ProductCreateRequest,
    PublishTriggerRequest,
    RemixVoiceRequest,
    RenderStartRequest,
    ReplicateVoiceRequest,
    SceneRewriteRequest,
    SceneUpdateRequest,
    SettingsUpdateRequest,
    StorageCleanupRequest,
    SynthesizeVoicesRequest,
    VideoLinkIngestRequest,
    VoiceAuditionRequest,
)
from core.runtime import (
    SECRET_KEYS,
    get_effective_settings,
    get_runtime_setting,
    resolve_youtube_secrets_path,
)
from core.shop import (
    get_default_cta_keyword,
    get_default_hashtags,
    get_shop_name,
    get_shop_url,
    get_studio_name,
    parse_hashtags,
)
from engine.tts import synthesize_scene_audio, synthesize_script_audio
from engine.visuals import render_scene_visuals


def _cors_origins() -> list[str]:
    base = ["http://127.0.0.1:3000", "http://localhost:3000"]
    extra = [
        o.strip()
        for o in get_runtime_setting("CORS_ORIGINS", settings.cors_origins).split(",")
        if o.strip()
    ]
    return list(dict.fromkeys([*base, *extra]))


@asynccontextmanager
async def lifespan(app: FastAPI):
    sqlite_store.init_schema()
    analytics_db.init_schema()
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        try:
            from core.secrets import migrate_legacy_secrets

            migrate_legacy_secrets(store=sqlite_store)
        except Exception:
            pass
        ensure_token_available()
    worker.start()
    yield
    await worker.stop()


app = FastAPI(title="Projukti Reels Studio API", version="0.1.0", lifespan=lifespan)
app.include_router(automation_status_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Studio-Token"],
)

install_auth_middleware(app)


@app.get("/", include_in_schema=False)
def root(request: Request):
    host = request.url.hostname or "127.0.0.1"
    dash_url = f"http://{host}:3000/queue"
    accept = request.headers.get("accept", "")
    if "text/html" in accept:
        return RedirectResponse(url=dash_url, status_code=307)
    return JSONResponse(
        {
            "status": "ok",
            "service": f"{get_studio_name()} Studio API",
            "dashboard_url": dash_url,
            "docs_url": f"{str(request.base_url).rstrip('/')}/docs",
        }
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/api/health")
def health() -> dict[str, Any]:
    enable_omni = get_runtime_setting(
        "ENABLE_GEMINI_OMNI", "true" if settings.enable_gemini_omni else "false"
    ).lower() in {"1", "true", "yes", "on"}
    video_tier = get_runtime_setting("VIDEO_REALISM_TIER", settings.video_realism_tier)
    pexels_ok = bool(get_runtime_setting("PEXELS_API_KEY", settings.pexels_api_key).strip())
    pixabay_ok = bool(get_runtime_setting("PIXABAY_API_KEY", settings.pixabay_api_key).strip())
    warnings: list[str] = []
    if video_tier in {"hybrid_cinema_hook", "full_omni_ai"} and not enable_omni:
        warnings.append(
            f"VIDEO_REALISM_TIER={video_tier} but ENABLE_GEMINI_OMNI=false (requires Google Cloud Paid Billing)."
        )
    if not pexels_ok and not pixabay_ok:
        warnings.append(
            "PIXABAY_API_KEY is unset; falling back to NASA public-domain + Wikimedia Commons video + Deep VFX."
        )
    active_source_mode = (
        "hybrid_omni_plus_stock"
        if (enable_omni and video_tier != "stock_free")
        else ("pixabay_nasa_plus_vfx" if pixabay_ok else ("live_stock_plus_vfx" if pexels_ok else "nasa_wikimedia_plus_vfx"))
    )
    return {
        "status": "ok",
        "studio_name": get_studio_name(),
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "gemini_configured": ai_router.has_gemini(),
        "ollama": ai_router.ollama_status(),
        "models": {
            "script": get_model("script"),
            "director": get_model("director"),
            "fast": get_model("fast"),
            "vision": get_model("vision"),
            "ollama": get_model("ollama"),
        },
        "video_readiness": {
            "active_source_mode": active_source_mode,
            **__import__("engine.vfx_assets", fromlist=["asset_bank_stats"]).asset_bank_stats(),
            "warnings": warnings,
        },
        "automation": {
            "auto_produce_interval_hours": get_runtime_setting("AUTO_PRODUCE_INTERVAL_HOURS", "0"),
            "auto_produce_daily_target": get_runtime_setting("AUTO_PRODUCE_DAILY_TARGET", "5"),
            "auto_publish_after_qc": get_runtime_setting("AUTO_PUBLISH_AFTER_QC", "false").lower() in {"1", "true", "yes", "on"},
            "auto_cleanup_after_publish": get_runtime_setting("AUTO_CLEANUP_AFTER_PUBLISH", "true").lower() in {"1", "true", "yes", "on"},
            "schedule_hours": get_runtime_setting("SCHEDULE_HOURS", settings.schedule_hours),
            "publish_mode": get_runtime_setting("PUBLISH_MODE", settings.publish_mode),
        },
        "defaults": {
            "studio_name": get_studio_name(),
            "shop_name": get_shop_name(),
            "shop_url": get_shop_url(),
            "default_cta_keyword": get_default_cta_keyword(),
            "default_hashtags": get_default_hashtags(),
            "language": get_runtime_setting("DEFAULT_LANGUAGE", settings.default_language),
            "tts_provider": get_runtime_setting("DEFAULT_TTS_PROVIDER", settings.default_tts_provider),
            "active_voice": get_runtime_setting("DEFAULT_GEMINI_VOICE", settings.default_gemini_voice),
            "voice_realism_tier": get_runtime_setting("VOICE_REALISM_TIER", settings.voice_realism_tier),
            "voice_continuity_mode": get_runtime_setting("VOICE_CONTINUITY_MODE", settings.voice_continuity_mode),
            "banglabox_ready": __import__("engine.local_bangla_cloner", fromlist=["is_banglabox_available"]).is_banglabox_available(),
            "fish_configured": bool(get_runtime_setting("FISH_API_KEY", settings.fish_api_key).strip()),
            "cartesia_configured": bool(get_runtime_setting("CARTESIA_API_KEY", settings.cartesia_api_key).strip()),
            "elevenlabs_configured": bool(get_runtime_setting("ELEVENLABS_API_KEY", "").strip()),
            "sarvam_configured": bool(get_runtime_setting("SARVAM_API_KEY", settings.sarvam_api_key).strip()),
            "visual_style": get_runtime_setting("DEFAULT_VISUAL_STYLE", settings.default_visual_style),
            "video_realism_tier": get_runtime_setting("VIDEO_REALISM_TIER", settings.video_realism_tier),
            "omni_video_resolution": get_runtime_setting("OMNI_VIDEO_RESOLUTION", settings.omni_video_resolution),
            "enable_gemini_omni": get_runtime_setting(
                "ENABLE_GEMINI_OMNI", "true" if settings.enable_gemini_omni else "false"
            ).lower()
            in {"1", "true", "yes", "on"},
            "pexels_configured": bool(get_runtime_setting("PEXELS_API_KEY", settings.pexels_api_key).strip()),
            "pixabay_configured": bool(get_runtime_setting("PIXABAY_API_KEY", settings.pixabay_api_key).strip()),
            "content_category": normalize_category_key(
                get_runtime_setting("DEFAULT_CONTENT_CATEGORY", settings.default_content_category)
            ),
            "publish_mode": get_runtime_setting("PUBLISH_MODE", settings.publish_mode),
        },
        "analytics": analytics_db.corpus_stats(),
        "counts": {
            "topics": sqlite_store.query_one("SELECT COUNT(*) AS c FROM topics")["c"],
            "scripts": sqlite_store.query_one("SELECT COUNT(*) AS c FROM scripts")["c"],
            "dynamic_worlds": len(__import__("engine.auto_world_registry", fromlist=["load_dynamic_worlds"]).load_dynamic_worlds()),
            "renders": sqlite_store.query_one("SELECT COUNT(*) AS c FROM renders")["c"],
            "publications": sqlite_store.query_one("SELECT COUNT(*) AS c FROM publications")["c"],
            "ingests": sqlite_store.query_one("SELECT COUNT(*) AS c FROM source_ingests")["c"],
            "products": sqlite_store.query_one("SELECT COUNT(*) AS c FROM products")["c"],
            "destinations": sqlite_store.query_one("SELECT COUNT(*) AS c FROM destinations")["c"],
            "pending_group_shares": sqlite_store.query_one("SELECT COUNT(*) AS c FROM group_share_tasks WHERE status = 'pending'")["c"],
            "queued_jobs": sqlite_store.query_one("SELECT COUNT(*) AS c FROM jobs WHERE status IN ('queued','running')")["c"],
        },
    }


@app.get("/api/worlds")
def list_visual_worlds() -> dict[str, Any]:
    """List all 12 built-in category worlds plus every auto-generated dynamic world."""
    from engine.auto_world_registry import load_dynamic_worlds
    from engine.three_director import STYLE_PACKS, WORLD_PRESETS

    dyn = load_dynamic_worlds()
    return {
        "builtin_count": len(WORLD_PRESETS),
        "dynamic_count": len(dyn),
        "style_pack_count": len(STYLE_PACKS),
        "builtin": [
            {"world": k, "badge_bn": v.get("badge_bn"), "badge_en": v.get("badge_en"), "is_light": bool(v.get("is_light")), "accent": v.get("accent")}
            for k, v in WORLD_PRESETS.items()
        ],
        "dynamic": [
            {
                "world": k,
                "badge_bn": v.get("badge_bn"),
                "badge_en": v.get("badge_en"),
                "is_light": bool(v.get("is_light")),
                "accent": v.get("accent"),
                "keywords": v.get("keywords", []),
                "style_pack": (v.get("style_pack") or {}).get("headline_style"),
                "backdrop_style": (v.get("style_pack") or {}).get("backdrop_style"),
                "badge_style": (v.get("style_pack") or {}).get("badge_style"),
            }
            for k, v in dyn.items()
        ],
    }


def _topic_priority_score(row: dict[str, Any], now_utc: Any) -> float:
    """Rank fresh, high-viral, BD-relevant topics first so today's hottest ideas surface on top."""
    from datetime import datetime

    base = float(row.get("viral_score") or 0.0) - float(row.get("copyright_risk") or 0.0)
    src = str(row.get("source") or "").lower()
    title = str(row.get("title") or "")
    # Freshness boost
    fresh_boost = 0.0
    created_s = str(row.get("created_at") or "").strip()
    if created_s:
        try:
            dt = datetime.fromisoformat(created_s.replace("Z", "+00:00"))
            age_h = max(0.0, (now_utc - dt).total_seconds() / 3600.0)
            if age_h <= 6.0:
                fresh_boost = 10.0
            elif age_h <= 12.0:
                fresh_boost = 6.0
            elif age_h <= 24.0:
                fresh_boost = 2.0
            else:
                fresh_boost = -8.0
        except Exception:
            pass
    # Bangladesh local trending & verified high-reach priority boosts
    bd_boost = 0.0
    if src == "verified_health_db":
        bd_boost = 10.0
    elif src in {"gtrends_bd", "gnews_bd_top", "gnews_bd_viral", "gnews_bn_tech", "gnews_sports_bd", "gnews_health_bn"}:
        bd_boost = 8.0
    elif any("\u0980" <= ch <= "\u09FF" for ch in title) or "bangladesh" in title.lower():
        bd_boost = 6.0
    return round(base + fresh_boost + bd_boost, 2)


def _dedupe_topic_rows(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Collapse near-duplicate breaking headlines across Bangla/English outlets."""
    import re as _re

    stop = {
        "the", "and", "for", "with", "from", "into", "over", "after", "new", "in", "of", "to", "on", "at", "by", "is", "are", "how", "why", "what",
        "news", "live", "newspaper", "report", "reports", "today", "latest", "এখন", "হচ্ছে", "করা", "করেছে", "জানা", "যায়", "থেকে",
    }
    seen_sets: list[set[str]] = []
    seen_events: set[str] = set()
    out: list[dict[str, Any]] = []
    for r in rows:
        raw_title = str(r.get("title") or "")
        # Strip trailing newspaper/site attribution (" - 24 Live Newspaper", " | Prothom Alo")
        clean_title = _re.split(r"\s+[-–—|]\s+(?=[^-–—|]{2,40}$)", raw_title)[0].lower().strip()
        toks = {t for t in _re.findall(r"[\w\u0980-\u09FF]{3,}", clean_title) if t not in stop}
        # Collapse same major event across English/Bangla pairs
        event_key = ""
        if "earthquake" in clean_title or "ভূমিকম্প" in clean_title:
            event_key = "quake_bd"
        elif ("সিঙ্গাপুর" in clean_title or "singapore" in clean_title) and ("সাইবার" in clean_title or "cyber" in clean_title):
            event_key = "sg_cyber_breach"
        if event_key and event_key in seen_events:
            continue
        if toks and any(
            len(toks & prev) >= max(2, int(0.42 * min(len(toks), len(prev))))
            for prev in seen_sets
        ):
            continue
        if event_key:
            seen_events.add(event_key)
        if toks:
            seen_sets.append(toks)
        out.append(r)
        if len(out) >= limit:
            break
    return out


def _balance_rows_across_categories(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Round-robin interleave highest-priority stories across all active categories for feed variety."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        ck = str(r.get("category") or "global_viral")
        buckets.setdefault(ck, []).append(r)
    if len(buckets) <= 1:
        return rows[:limit]
    ordered_cats = sorted(
        buckets.keys(),
        key=lambda k: float(buckets[k][0].get("priority_score") or 0.0),
        reverse=True,
    )
    out: list[dict[str, Any]] = []
    idx = 0
    while len(out) < limit:
        added_any = False
        for ck in ordered_cats:
            if idx < len(buckets[ck]):
                out.append(buckets[ck][idx])
                added_any = True
                if len(out) >= limit:
                    break
        if not added_any:
            break
        idx += 1
    return out


@app.get("/api/topics")
def list_topics(
    limit: int = 50,
    category: str | None = None,
    search: str = "",
    max_age_hours: int = 24,
    include_scripted: bool = False,
) -> list[dict[str, Any]]:
    from datetime import UTC, datetime, timedelta

    now_utc = datetime.now(UTC)
    cutoff_iso = (now_utc - timedelta(hours=max(1, int(max_age_hours)))).isoformat()
    status_clause = "status != 'archived'" if include_scripted else "status IN ('new', 'ranked')"
    base_where = f"WHERE {status_clause} AND category != 'gadgets_mobile'"
    params: list[Any] = []
    cat = normalize_category_key(category)
    if category and cat != "all":
        base_where += " AND category = ?"
        params.append(cat)
    q = search.strip()
    if q:
        base_where += " AND (LOWER(title) LIKE ? OR LOWER(raw_text) LIKE ?)"
        like = f"%{q.lower()}%"
        params.extend([like, like])

    fetch_cap = max(limit * 3, 120)
    rows = sqlite_store.query_all(
        f"SELECT * FROM topics {base_where} AND created_at >= ? ORDER BY created_at DESC, (viral_score - copyright_risk) DESC LIMIT ?",
        (*params, cutoff_iso, fetch_cap),
    )
    if not rows:
        # Gentle fallback to 48h unscripted only when 24h window is completely empty
        cutoff_48 = (now_utc - timedelta(hours=48)).isoformat()
        rows = sqlite_store.query_all(
            f"SELECT * FROM topics {base_where} AND created_at >= ? ORDER BY created_at DESC, (viral_score - copyright_risk) DESC LIMIT ?",
            (*params, cutoff_48, fetch_cap),
        )
    for r in rows:
        r["priority_score"] = _topic_priority_score(r, now_utc)
    rows.sort(key=lambda x: (float(x.get("priority_score") or 0.0), str(x.get("created_at") or "")), reverse=True)
    deduped = _dedupe_topic_rows(rows, fetch_cap)
    if (not category or cat == "all") and not q:
        return _balance_rows_across_categories(deduped, limit)
    return deduped[:limit]


@app.post("/api/topics/cleanup")
def cleanup_topics(max_age_hours: int = 24) -> dict[str, Any]:
    """Archive old unscripted topics, clean HTML entities, and remove stale clutter from Trending feed."""
    import html as _html
    from datetime import UTC, datetime, timedelta

    cutoff_iso = (datetime.now(UTC) - timedelta(hours=max(1, int(max_age_hours)))).isoformat()
    stale_res = sqlite_store.execute(
        """
        UPDATE topics
        SET status = 'archived'
        WHERE status IN ('new', 'ranked')
          AND (category = 'gadgets_mobile' OR created_at < ?)
        """,
        (cutoff_iso,),
    )
    # Clean HTML entities like &nbsp; / &amp; from active topic snippets
    dirty_rows = sqlite_store.query_all(
        "SELECT id, raw_text, title FROM topics WHERE status IN ('new', 'ranked') AND (raw_text LIKE '%&%' OR title LIKE '%&%')"
    )
    entities_fixed = 0
    for dr in dirty_rows:
        nt = _html.unescape(_html.unescape(str(dr["title"] or ""))).replace("\xa0", " ").strip()
        nr = _html.unescape(_html.unescape(str(dr["raw_text"] or ""))).replace("\xa0", " ").strip()
        if nt != dr["title"] or nr != dr["raw_text"]:
            sqlite_store.execute("UPDATE topics SET title = ?, raw_text = ? WHERE id = ?", (nt, nr, int(dr["id"])))
            entities_fixed += 1
    scripted_hidden = sqlite_store.query_one("SELECT COUNT(*) AS c FROM topics WHERE status = 'scripted'")
    return {
        "ok": True,
        "archived_stale": stale_res,
        "entities_fixed": entities_fixed,
        "scripted_hidden": int((scripted_hidden or {"c": 0})["c"]),
    }


@app.get("/api/trends/summary")
def get_trends_summary(
    category: str | None = None,
    search: str = "",
    limit: int = 60,
    max_age_hours: int = 24,
) -> dict[str, Any]:
    """Return content categories, Google hot phrases, sync timestamps, and fresh unscripted ranked stories."""
    from datetime import UTC, datetime, timedelta

    cutoff_iso = (datetime.now(UTC) - timedelta(hours=max(1, int(max_age_hours)))).isoformat()
    active_cat = normalize_category_key(
        get_runtime_setting("DEFAULT_CONTENT_CATEGORY", settings.default_content_category)
    )
    filter_cat = normalize_category_key(category) if category else "all"
    count_rows = sqlite_store.query_all(
        """
        SELECT category,
               COUNT(*) AS total_count,
               SUM(CASE WHEN status IN ('ranked', 'new') THEN 1 ELSE 0 END) AS ready_count
        FROM topics
        WHERE status IN ('new', 'ranked') AND category != 'gadgets_mobile' AND created_at >= ?
        GROUP BY category
        """,
        (cutoff_iso,),
    )
    counts_map: dict[str, dict[str, int]] = {
        str(r["category"]): {"total": int(r["total_count"]), "ready": int(r["ready_count"] or 0)}
        for r in count_rows
    }
    total_all = sum(v["total"] for v in counts_map.values())
    ready_all = sum(v["ready"] for v in counts_map.values())

    categories_out: list[dict[str, Any]] = []
    for item in list_categories_payload():
        k = item["key"]
        if k == "all":
            categories_out.append({**item, "total_count": total_all, "ready_count": ready_all})
        else:
            cinfo = counts_map.get(k, {"total": 0, "ready": 0})
            categories_out.append({**item, "total_count": cinfo["total"], "ready_count": cinfo["ready"]})

    topics_list = list_topics(
        limit=limit,
        category=filter_cat,
        search=search,
        max_age_hours=max_age_hours,
        include_scripted=False,
    )
    hot_keywords = analytics_db.top_hook_candidates(limit=16)
    return {
        "categories": categories_out,
        "active_category": active_cat,
        "filter_category": filter_cat,
        "max_age_hours": max_age_hours,
        "last_sync_at": sqlite_store.get_setting("TRENDS_LAST_SYNC_AT", ""),
        "auto_refresh_hours": get_runtime_setting(
            "TRENDS_AUTO_REFRESH_HOURS", settings.trends_auto_refresh_hours
        ),
        "google_hot_keywords": hot_keywords,
        "topics": topics_list,
    }


@app.post("/api/trends/category")
def set_active_trend_category(payload: dict[str, Any]) -> dict[str, Any]:
    """Set the default priority content category used by Auto-Reel & background automation."""
    raw_cat = str(payload.get("category") or "").strip().lower()
    if raw_cat not in CATEGORY_BY_KEY:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid category '{raw_cat}'. Choose one of {list(CATEGORY_BY_KEY.keys())}",
        )
    sqlite_store.set_setting("DEFAULT_CONTENT_CATEGORY", raw_cat, is_secret=False)
    return {"ok": True, "active_category": raw_cat}


@app.post("/api/topics/scrape")
def trigger_scrape(sync: bool = False) -> dict[str, Any]:
    if sync:
        res = run_all_scrapers(include_youtube=True)
        ranked = rank_pending_topics(limit=35)
        return {"mode": "sync", "scrape": res, "ranked_count": len(ranked)}
    job_id = sqlite_store.create_job("scrape_and_rank", {"include_youtube": True, "limit": 35})
    return {"mode": "queued", "job_id": job_id}


@app.post("/api/topics/rank")
def trigger_rank() -> dict[str, Any]:
    ranked = rank_pending_topics(limit=20)
    return {"ranked_count": len(ranked), "topics": ranked}


@app.get("/api/scripts")
def list_scripts(limit: int = 50) -> list[dict[str, Any]]:
    rows = sqlite_store.query_all("SELECT * FROM scripts ORDER BY id DESC LIMIT ?", (limit,))
    for r in rows:
        r["hashtags"] = json.loads(r.get("hashtags_json") or "[]")
    return rows


@app.get("/api/scripts/{script_id}")
def get_script(script_id: int) -> dict[str, Any]:
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    renders = sqlite_store.query_all(
        "SELECT * FROM renders WHERE script_id = ? ORDER BY id DESC", (script_id,)
    )
    script["hashtags"] = json.loads(script.get("hashtags_json") or "[]")
    script["scenes"] = scenes
    script["renders"] = renders
    return script


@app.post("/api/scripts/generate")
def trigger_generate_script(req: GeneratePipelineRequest) -> dict[str, Any]:
    if not req.auto_render:
        return generate_script_for_topic(
            topic_id=req.topic_id,
            language=req.language,
            genre=req.genre,
            scene_count=req.scene_count,
            visual_style=req.visual_style,
            category=req.category,
        )
    job_id = sqlite_store.create_job("generate_script", req.model_dump())
    return {"status": "queued", "job_id": job_id}


@app.post("/api/pipeline/auto-produce")
def trigger_auto_produce_viral(req: GeneratePipelineRequest | None = None) -> dict[str, Any]:
    """Queue end-to-end Scrape -> Gadget/News Rank -> Enrich -> 40-80s Reel Render -> QC."""
    opts = req or GeneratePipelineRequest()
    payload = opts.model_dump()
    payload["topic_id"] = None
    payload["auto_render"] = True
    payload["auto_scrape"] = True
    if not payload.get("category"):
        payload["category"] = normalize_category_key(
            get_runtime_setting("DEFAULT_CONTENT_CATEGORY", settings.default_content_category)
        )
    job_id = sqlite_store.create_job("auto_produce_viral", payload)
    return {"status": "queued", "job_id": job_id}


@app.post("/api/scripts/expand-brief")
def api_expand_brief(req: ExpandBriefRequest) -> dict[str, str]:
    return expand_custom_brief(title=req.title, genre=req.genre, language=req.language)


@app.post("/api/scripts/custom")
def trigger_custom_script(req: CustomScriptRequest) -> dict[str, Any]:
    if not req.auto_render:
        return generate_custom_script(
            title=req.title,
            details=req.details,
            genre=req.genre,
            language=req.language,
            scene_count=req.scene_count,
            input_mode=req.input_mode,
            ai_engine=req.ai_engine,
            visual_style=req.visual_style,
        )
    job_id = sqlite_store.create_job("generate_custom", req.model_dump())
    return {"status": "queued", "job_id": job_id}


@app.patch("/api/scripts/{script_id}/status")
def update_script_status(script_id: int, status: str) -> dict[str, Any]:
    if status not in {"draft", "approved", "rejected", "rendered"}:
        raise HTTPException(status_code=400, detail="Invalid status")
    sqlite_store.execute(
        "UPDATE scripts SET status = ?, updated_at = ? WHERE id = ?",
        (status, utcnow_iso(), script_id),
    )
    return {"script_id": script_id, "status": status}


@app.patch("/api/scenes/{scene_id}")
def update_scene(scene_id: int, req: SceneUpdateRequest) -> dict[str, Any]:
    scene = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,))
    if not scene:
        raise HTTPException(status_code=404, detail="Scene not found")
    updates = req.model_dump(exclude_none=True)
    if "use_broll" in updates:
        updates["use_broll"] = 1 if updates["use_broll"] else 0
    if not updates:
        return scene

    cols = ", ".join(f"{k} = ?" for k in updates.keys())
    vals = list(updates.values()) + [scene_id]
    sqlite_store.execute(f"UPDATE scenes SET {cols} WHERE id = ?", tuple(vals))
    return sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,)) or {}


@app.post("/api/scenes/{scene_id}/preview-voice")
def preview_scene_voice(
    scene_id: int,
    tts_provider: str | None = None,
    voice: str | None = None,
) -> dict[str, Any]:
    scene = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,))
    if not scene:
        raise HTTPException(status_code=404, detail="Scene not found")
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (scene["script_id"],))
    lang = "en" if script and script["language"] == "en" else "bn"
    prov = tts_provider if tts_provider in {"auto", "edge", "gemini"} else None
    return synthesize_scene_audio(
        int(scene["script_id"]), scene, lang, tts_provider=prov, voice_override=voice or None
    )


@app.post("/api/scenes/{scene_id}/regenerate-visual")
def regenerate_script_visuals(scene_id: int) -> dict[str, Any]:
    t0 = time.monotonic()
    scene = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,))
    if not scene:
        raise HTTPException(status_code=404, detail="Scene not found")
    res = render_scene_visuals(int(scene["script_id"]), scene_id=scene_id)
    updated = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,)) or scene
    return {
        "script_id": scene["script_id"],
        "rendered": res,
        "scene": updated,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }


@app.post("/api/scripts/{script_id}/synthesize-voices")
def synthesize_all_script_voices(
    script_id: int,
    req: SynthesizeVoicesRequest | None = None,
) -> dict[str, Any]:
    """Synthesize TTS audio for missing or all scenes fast and return updated scene list."""
    t0 = time.monotonic()
    script = sqlite_store.query_one("SELECT id FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    opts = req or SynthesizeVoicesRequest()
    res = synthesize_script_audio(
        script_id=script_id,
        tts_provider=opts.tts_provider,
        voice_override=opts.voice,
        only_missing=opts.only_missing,
    )
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    fallback_used = any(
        r.get("provider_used") in {"google_tts", "edge_fallback"} for r in res
    )
    elapsed = round(time.monotonic() - t0, 2)
    used_modes = sorted({str(r.get("provider_used") or "") for r in res if r.get("provider_used")})
    note = (
        f"Completed all voices in {elapsed}s via {', '.join(used_modes)} (Gemini daily TTS quota reached)."
        if fallback_used
        else f"Synthesized {len(res)} scenes cleanly in {elapsed}s via {', '.join(used_modes) or 'gemini'}."
    )
    return {
        "script_id": script_id,
        "synthesized": res,
        "scenes": scenes,
        "elapsed_sec": elapsed,
        "note": note,
    }


@app.post("/api/scripts/{script_id}/ai-perfect")
def trigger_ai_perfect_script(
    script_id: int,
    req: AutoPerfectRequest | None = None,
) -> dict[str, Any]:
    """AI-polish an entire script (story flow, Bangla naturalness, templates) and optionally render in Ultra."""
    script = sqlite_store.query_one("SELECT id FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    opts = req or AutoPerfectRequest()
    if not opts.auto_render:
        perf = ai_auto_perfect_script(script_id)
        if opts.regenerate_voices:
            synthesize_script_audio(
                script_id,
                tts_provider=opts.tts_provider,
                voice_override=opts.voice,
                only_missing=False,
            )
        return {"status": "completed", **perf}
    job_id = sqlite_store.create_job(
        "auto_perfect_script",
        {"script_id": script_id, **opts.model_dump()},
    )
    return {"status": "queued", "job_id": job_id, "script_id": script_id}


@app.post("/api/scripts/{script_id}/scenes")
def api_add_scene(script_id: int, req: AddSceneRequest | None = None) -> dict[str, Any]:
    opts = req or AddSceneRequest()
    try:
        scene = add_script_scene(
            script_id=script_id,
            after_order_no=opts.after_order_no,
            instruction=opts.instruction,
        )
        return {"scene": scene}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/scripts/{script_id}/scenes/{scene_id}/move")
def api_move_scene(script_id: int, scene_id: int, req: MoveSceneRequest) -> dict[str, Any]:
    try:
        scenes = move_script_scene(script_id, scene_id, req.direction)
        return {"scenes": scenes}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/scripts/{script_id}/scenes/{scene_id}")
def api_delete_scene(script_id: int, scene_id: int) -> dict[str, Any]:
    try:
        scenes = delete_script_scene(script_id, scene_id)
        return {"scenes": scenes}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/scenes/{scene_id}/ai-rewrite")
def api_ai_rewrite_scene(
    scene_id: int,
    req: SceneRewriteRequest | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    opts = req or SceneRewriteRequest()
    try:
        updated = ai_rewrite_scene(scene_id, instruction=opts.instruction)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    script_id = int(updated["script_id"])
    if opts.regenerate_media:
        script = sqlite_store.query_one("SELECT language FROM scripts WHERE id = ?", (script_id,))
        lang = "en" if script and script["language"] == "en" else "bn"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_audio = pool.submit(
                synthesize_scene_audio,
                script_id,
                updated,
                lang,
                opts.tts_provider,
                opts.voice,
            )
            f_vis = pool.submit(render_scene_visuals, script_id, scene_id)
            f_audio.result()
            f_vis.result()
        updated = sqlite_store.query_one("SELECT * FROM scenes WHERE id = ?", (scene_id,)) or updated
    return {"scene": updated, "elapsed_sec": round(time.monotonic() - t0, 2)}


@app.get("/api/renders")
def list_renders(limit: int = 40) -> list[dict[str, Any]]:
    rows = sqlite_store.query_all(
        """
        SELECT r.*, s.title AS script_title, s.language AS language, s.visual_style AS visual_style
        FROM renders r
        JOIN scripts s ON r.script_id = s.id
        ORDER BY r.id DESC
        LIMIT ?
        """,
        (limit,),
    )
    if not rows:
        return rows
    r_ids = [int(r["id"]) for r in rows]
    placeholders = ",".join("?" for _ in r_ids)
    pub_rows = sqlite_store.query_all(
        f"""
        SELECT render_id, platform, mode, status, url, plays_count, likes_count, comments_count, shares_count
        FROM publications
        WHERE render_id IN ({placeholders})
        ORDER BY id DESC
        """,
        tuple(r_ids),
    )
    pubs_by_render: dict[int, list[dict[str, Any]]] = {}
    for p in pub_rows:
        pubs_by_render.setdefault(int(p["render_id"]), []).append(p)
    for r in rows:
        mp4_p = str(r.get("final_mp4") or "").strip()
        th_p = str(r.get("thumbnail_path") or "").strip()
        r["has_local_video"] = bool(mp4_p and Path(mp4_p).exists())
        r["has_thumbnail"] = bool(th_p and Path(th_p).exists())
        r["publications"] = pubs_by_render.get(int(r["id"]), [])
        try:
            from core.agent_contracts import summarize_agent_reports

            s_rep = summarize_agent_reports(
                script_id=int(r["script_id"]), render_id=int(r["id"])
            )
            r["agent_summary"] = {
                "stages_reported": s_rep["stages_reported"],
                "stages_passed": s_rep["stages_passed"],
                "overall_score": s_rep["overall_score"],
                "all_passed": s_rep["all_passed"],
                "total_repairs": s_rep["total_repairs"],
            }
        except Exception:
            r["agent_summary"] = None
    return rows


@app.get("/api/scripts/{script_id}/agent-reports")
def get_script_agent_reports(script_id: int) -> dict[str, Any]:
    from core.agent_contracts import summarize_agent_reports

    return summarize_agent_reports(script_id=script_id)


@app.get("/api/renders/{render_id}/agent-reports")
def get_render_agent_reports(render_id: int) -> dict[str, Any]:
    from core.agent_contracts import summarize_agent_reports

    return summarize_agent_reports(render_id=render_id)


@app.post("/api/renders/start/{script_id}")
def start_render(
    script_id: int,
    req: RenderStartRequest | None = None,
) -> dict[str, Any]:
    script = sqlite_store.query_one("SELECT id FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    opts = req or RenderStartRequest()
    job_id = sqlite_store.create_job(
        "render_script",
        {"script_id": script_id, **opts.model_dump()},
    )
    return {"status": "queued", "job_id": job_id, "script_id": script_id, "quality": opts.quality}


@app.post("/api/renders/batch")
def start_batch_render(req: BatchRenderRequest) -> dict[str, Any]:
    """Queue renders for several scripts at once with shared option presets."""
    script_ids = []
    missing: list[int] = []
    for sid in req.script_ids:
        exists = sqlite_store.query_one("SELECT id FROM scripts WHERE id = ?", (sid,))
        if exists:
            script_ids.append(sid)
        else:
            missing.append(sid)
    if not script_ids:
        raise HTTPException(status_code=404, detail="None of the provided scripts exist")
    opts = {
        "quality": req.quality,
        "tts_provider": req.tts_provider,
        "voice": req.voice,
        "regenerate_voices": req.regenerate_voices,
        "regenerate_visuals": req.regenerate_visuals,
        "use_mlx_whisper": req.use_mlx_whisper,
        "burn_captions": req.burn_captions,
    }
    job_ids = []
    for sid in script_ids:
        job_ids.append(sqlite_store.create_job("render_script", {"script_id": sid, **opts}))
    return {
        "status": "queued",
        "queued": len(job_ids),
        "script_ids": script_ids,
        "job_ids": job_ids,
        "missing": missing,
        "quality": req.quality,
    }


@app.post("/api/renders/{render_id}/upgrade")
def trigger_upgrade_render(render_id: int) -> dict[str, Any]:
    """Queue a fresh Ultra-HD 15M VideoToolbox render preserving/healing audio and visuals."""
    render = sqlite_store.query_one("SELECT * FROM renders WHERE id = ?", (render_id,))
    if not render:
        raise HTTPException(status_code=404, detail="Render not found")
    script_id = int(render["script_id"])
    job_id = sqlite_store.create_job(
        "render_script",
        {
            "script_id": script_id,
            "quality": "ultra",
            "regenerate_voices": False,
            "regenerate_visuals": True,
        },
    )
    return {"status": "queued", "job_id": job_id, "script_id": script_id, "quality": "ultra"}


@app.post("/api/renders/{render_id}/qc")
def trigger_qc(render_id: int) -> dict[str, Any]:
    return run_qc_for_render(render_id)


@app.post("/api/renders/{render_id}/fix-rerender")
def trigger_fix_rerender(render_id: int) -> dict[str, Any]:
    job_id = sqlite_store.create_job("fix_rerender", {"render_id": render_id})
    return {"status": "queued", "job_id": job_id, "render_id": render_id}


@app.post("/api/renders/{render_id}/fix-failed-scenes")
def trigger_fix_failed_scenes(render_id: int) -> dict[str, Any]:
    from core.agent_contracts import fetch_agent_reports

    rows = fetch_agent_reports(render_id=render_id, limit=200)
    latest: dict[tuple[str, int], dict[str, Any]] = {}
    for row in rows:
        so = int(row.get("scene_order") or 0)
        if so <= 0:
            continue
        key = (str(row["stage"]), so)
        if key not in latest:
            latest[key] = row
    fail_vis = sorted(so for (st, so), r in latest.items() if st == "visual_stock" and not r["passed"])
    fail_voi = sorted(so for (st, so), r in latest.items() if st == "voice" and not r["passed"])
    job_id = sqlite_store.create_job(
        "fix_failed_scenes",
        {
            "render_id": render_id,
            "failing_visual_scenes": fail_vis,
            "failing_voice_scenes": fail_voi,
        },
    )
    return {
        "status": "queued",
        "job_id": job_id,
        "render_id": render_id,
        "failing_visual_scenes": fail_vis,
        "failing_voice_scenes": fail_voi,
    }


def _safe_unlink(path_str: str) -> bool:
    if not path_str:
        return False
    p = Path(path_str).resolve()
    allowed_roots = [settings.out_dir.resolve(), settings.assets_dir.resolve()]
    if any(root in p.parents for root in allowed_roots) and p.is_file():
        p.unlink()
        return True
    return False


def _safe_rmtree(dir_path: Path) -> None:
    resolved = dir_path.resolve()
    allowed_roots = [settings.out_dir.resolve(), settings.assets_dir.resolve()]
    if any(root in resolved.parents for root in allowed_roots) and resolved.is_dir():
        shutil.rmtree(resolved, ignore_errors=True)


@app.delete("/api/renders/{render_id}")
def delete_render_permanently(render_id: int) -> dict[str, Any]:
    render = sqlite_store.query_one("SELECT * FROM renders WHERE id = ?", (render_id,))
    if not render:
        return {"deleted": True, "already_missing": True, "render_id": render_id}

    script_id = int(render["script_id"])
    mp4_path = str(render.get("final_mp4") or "")
    thumb_path = str(render.get("thumbnail_path") or "")

    sqlite_store.execute("DELETE FROM renders WHERE id = ?", (render_id,))

    # Only delete media files if no sibling render row still references them
    if mp4_path:
        mp4_refs = sqlite_store.query_one(
            "SELECT COUNT(*) AS c FROM renders WHERE final_mp4 = ?", (mp4_path,)
        )
        if not mp4_refs or int(mp4_refs["c"]) == 0:
            _safe_unlink(mp4_path)
    if thumb_path:
        thumb_refs = sqlite_store.query_one(
            "SELECT COUNT(*) AS c FROM renders WHERE thumbnail_path = ?", (thumb_path,)
        )
        if not thumb_refs or int(thumb_refs["c"]) == 0:
            _safe_unlink(thumb_path)

    _safe_rmtree(settings.out_dir / "qc_fix" / f"render_{render_id}")
    remaining = sqlite_store.query_one(
        "SELECT COUNT(*) AS c FROM renders WHERE script_id = ?", (script_id,)
    )
    if not remaining or int(remaining["c"]) == 0:
        from core.storage import purge_script_artifacts

        purge_script_artifacts(script_id, remove_qc_fix=False)

    return {"deleted": True, "render_id": render_id}


@app.delete("/api/scripts/{script_id}")
def delete_script_permanently(script_id: int) -> dict[str, Any]:
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")

    renders = sqlite_store.query_all(
        "SELECT id FROM renders WHERE script_id = ?", (script_id,)
    )
    for r in renders:
        _safe_rmtree(settings.out_dir / "qc_fix" / f"render_{int(r['id'])}")

    sqlite_store.execute("DELETE FROM scripts WHERE id = ?", (script_id,))
    _safe_rmtree(settings.out_dir / "audio" / f"script_{script_id}")
    _safe_rmtree(settings.out_dir / "visuals" / f"script_{script_id}")
    _safe_rmtree(settings.out_dir / "renders" / f"script_{script_id}")
    _safe_rmtree(settings.assets_dir / "stock" / f"script_{script_id}")

    return {"deleted": True, "script_id": script_id}


@app.get("/api/media/{subpath:path}")
def serve_out_media(subpath: str):
    """Safely serve generated MP4, JPG, PNG, MP3, WAV files from out/."""
    base = settings.out_dir.resolve()
    target = (base / subpath).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    return FileResponse(path=str(target))


@app.get("/api/publish")
def list_publications(limit: int = 50) -> list[dict[str, Any]]:
    return sqlite_store.query_all(
        """
        SELECT p.*, r.final_mp4, s.title AS script_title, d.name AS destination_name
        FROM publications p
        JOIN renders r ON p.render_id = r.id
        JOIN scripts s ON r.script_id = s.id
        LEFT JOIN destinations d ON p.destination_id = d.id
        ORDER BY p.id DESC
        LIMIT ?
        """,
        (limit,),
    )


def _include_in_default_destinations(dest_id: int) -> None:
    """Ensure newly connected/created FB Page or YouTube Channel is auto-selected for upcoming reels."""
    if dest_id <= 0:
        return
    raw = sqlite_store.get_setting("DEFAULT_PUBLISH_DEST_IDS", "")
    try:
        current = [int(x) for x in json.loads(raw)] if raw else []
    except Exception:
        current = []
    if not raw:
        rows = sqlite_store.query_all(
            "SELECT id FROM destinations WHERE enabled = 1 AND dest_type IN ('facebook_page', 'youtube_channel') ORDER BY id ASC"
        )
        current = [int(r["id"]) for r in rows]
    if dest_id not in current:
        current.append(dest_id)
    sqlite_store.set_setting("DEFAULT_PUBLISH_DEST_IDS", json.dumps(current), is_secret=False)
    sqlite_store.execute(
        "UPDATE autopilot_rules SET destination_ids_json = ? WHERE name LIKE 'Daily % Auto-Post%'",
        (json.dumps(current),),
    )


@app.post("/api/publish")
def trigger_publish(req: PublishTriggerRequest) -> dict[str, Any]:
    if req.background and not req.scheduled_for:
        render = sqlite_store.query_one(
            "SELECT id, qc_passed, final_mp4 FROM renders WHERE id = ?", (req.render_id,)
        )
        if not render:
            raise HTTPException(status_code=404, detail=f"Render {req.render_id} not found")
        if int(render.get("qc_passed") or 0) != 1:
            raise HTTPException(status_code=400, detail="Render has not passed QC yet. Run QC before publishing.")
        raw_mp4 = str(render.get("final_mp4") or "").strip()
        if not raw_mp4 or not Path(raw_mp4).is_file():
            raise HTTPException(
                status_code=409,
                detail="Local MP4 was already cleaned up after publishing. Re-render this script before posting again.",
            )
        job_id = sqlite_store.create_job("publish_reel", req.model_dump())
        return {"status": "queued", "job_id": job_id}
    try:
        res = publish_render(
            render_id=req.render_id,
            platforms=req.platforms,
            destination_ids=req.destination_ids or None,
            mode=req.mode,
            scheduled_for=req.scheduled_for,
            title_override=req.title_override,
            description_override=req.description_override,
            first_comment=req.first_comment,
            spin_captions=req.spin_captions,
            create_group_shares=req.create_group_shares,
        )
        return {"results": res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/publish/sync-insights")
def api_sync_insights() -> dict[str, Any]:
    return sync_facebook_insights(limit=30)


@app.delete("/api/publish/{pub_id}")
def delete_publication(pub_id: int) -> dict[str, Any]:
    sqlite_store.execute("DELETE FROM publications WHERE id = ?", (pub_id,))
    return {"deleted": True, "publication_id": pub_id}


class PublicationScheduleUpdate(BaseModel):
    scheduled_for: str


@app.post("/api/publish/{pub_id}/publish-now")
def publish_scheduled_now(pub_id: int) -> dict[str, Any]:
    """Atomically promote a scheduled publication to immediate background upload."""
    row = sqlite_store.query_one("SELECT * FROM publications WHERE id = ?", (pub_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Publication record not found")
    if str(row.get("status") or "") != "scheduled":
        raise HTTPException(
            status_code=409,
            detail=f"Only scheduled publications can be published now (current status: {row.get('status')}).",
        )
    render = sqlite_store.query_one(
        "SELECT id, final_mp4 FROM renders WHERE id = ?", (int(row["render_id"]),)
    )
    raw_mp4 = str((render or {}).get("final_mp4") or "").strip()
    if not raw_mp4 or not Path(raw_mp4).is_file():
        raise HTTPException(
            status_code=409,
            detail="Local MP4 is missing or already cleaned up. Re-render this script before publishing.",
        )

    now_iso = datetime.now(UTC).isoformat()
    with sqlite_store.write_conn() as conn:
        cur = conn.execute(
            "UPDATE publications SET status = 'queued', claimed_at = ?, "
            "scheduled_for = ?, attempt_count = attempt_count + 1 "
            "WHERE id = ? AND status = 'scheduled'",
            (now_iso, now_iso, pub_id),
        )
        if not cur.rowcount:
            raise HTTPException(
                status_code=409,
                detail="Publication was already claimed by the scheduler or is no longer scheduled.",
            )
        claimed = dict(conn.execute("SELECT * FROM publications WHERE id = ?", (pub_id,)).fetchone())

    attempt = int(claimed.get("attempt_count") or 1)
    payload = {
        "publication_id": pub_id,
        "render_id": claimed["render_id"],
        "platform": claimed["platform"],
        "destination_id": claimed.get("destination_id"),
        "mode": claimed["mode"],
    }
    try:
        job_id = sqlite_store.create_job(
            "publish_due",
            payload,
            dedupe_key=f"scheduled_publish:{pub_id}:attempt:{attempt}",
        )
    except Exception as exc:
        sqlite_store.execute(
            "UPDATE publications SET status = 'scheduled', claimed_at = '' "
            "WHERE id = ? AND status = 'queued'",
            (pub_id,),
        )
        raise HTTPException(status_code=500, detail=f"Could not queue publish job: {exc}") from exc

    return {"status": "queued", "publication_id": pub_id, "job_id": job_id}


@app.patch("/api/publish/{pub_id}/schedule")
def update_publication_schedule(pub_id: int, body: PublicationScheduleUpdate) -> dict[str, Any]:
    """Update the scheduled UTC timestamp for a still-scheduled publication."""
    raw_ts = (body.scheduled_for or "").strip()
    if not raw_ts:
        raise HTTPException(status_code=422, detail="scheduled_for timestamp is required.")
    try:
        parsed = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid ISO-8601 datetime format.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    normalized_iso = parsed.astimezone(UTC).isoformat()

    row = sqlite_store.query_one("SELECT id, status FROM publications WHERE id = ?", (pub_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Publication record not found")
    with sqlite_store.write_conn() as conn:
        cur = conn.execute(
            "UPDATE publications SET scheduled_for = ?, error_message = '' "
            "WHERE id = ? AND status = 'scheduled'",
            (normalized_iso, pub_id),
        )
        if not cur.rowcount:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot reschedule publication while status is '{row.get('status')}'.",
            )
    return {
        "updated": True,
        "publication_id": pub_id,
        "scheduled_for": normalized_iso,
        "status": "scheduled",
    }


@app.post("/api/publish/{pub_id}/retry")
def retry_publication(pub_id: int, background: bool = False) -> dict[str, Any]:
    row = sqlite_store.query_one("SELECT * FROM publications WHERE id = ?", (pub_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Publication record not found")
    render = sqlite_store.query_one(
        "SELECT id, final_mp4 FROM renders WHERE id = ?", (int(row["render_id"]),)
    )
    raw_mp4 = str((render or {}).get("final_mp4") or "").strip()
    if not raw_mp4 or not Path(raw_mp4).is_file():
        raise HTTPException(
            status_code=409,
            detail="Local MP4 was already cleaned up after publishing. Re-render this script before retrying.",
        )
    mode = "live" if row.get("mode") == "live" else "sandbox"
    dest_ids = [int(row["destination_id"])] if row.get("destination_id") else None
    if background:
        job_id = sqlite_store.create_job(
            "publish_reel",
            {
                "render_id": int(row["render_id"]),
                "platforms": [row["platform"]],
                "destination_ids": dest_ids,
                "mode": mode,
                "spin_captions": False,
                "create_group_shares": False,
            },
        )
        return {"status": "queued", "job_id": job_id}
    res = publish_render(
        render_id=int(row["render_id"]),
        platforms=[row["platform"]],
        destination_ids=dest_ids,
        mode=mode,
    )
    return {"results": res}


@app.get("/api/publish/defaults")
def get_publish_defaults() -> dict[str, Any]:
    """Return user's saved default target destination IDs and Auto-Publish preference."""
    raw = sqlite_store.get_setting("DEFAULT_PUBLISH_DEST_IDS", "[]")
    try:
        ids = [int(x) for x in json.loads(raw or "[]")]
    except Exception:
        ids = []
    auto_pub = get_runtime_setting("AUTO_PUBLISH_AFTER_QC", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    return {"destination_ids": ids, "auto_publish_after_qc": auto_pub}


@app.put("/api/publish/defaults")
def set_publish_defaults(payload: dict[str, Any]) -> dict[str, Any]:
    """Save default target destination IDs & Auto-Publish toggle permanently."""
    ids = [int(x) for x in (payload.get("destination_ids") or [])]
    sync_autopilot = bool(payload.get("sync_autopilot", True))
    sqlite_store.set_setting("DEFAULT_PUBLISH_DEST_IDS", json.dumps(ids), is_secret=False)
    if "auto_publish_after_qc" in payload:
        sqlite_store.set_setting(
            "AUTO_PUBLISH_AFTER_QC",
            "true" if bool(payload["auto_publish_after_qc"]) else "false",
            is_secret=False,
        )
    if sync_autopilot and ids:
        sqlite_store.execute(
            "UPDATE autopilot_rules SET destination_ids_json = ? WHERE name LIKE 'Daily % Auto-Post%'",
            (json.dumps(ids),),
        )
    auto_pub = get_runtime_setting("AUTO_PUBLISH_AFTER_QC", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    return {"ok": True, "destination_ids": ids, "auto_publish_after_qc": auto_pub, "synced_autopilot": sync_autopilot}


@app.get("/api/analytics")
def get_analytics() -> dict[str, Any]:
    return {
        "corpus": analytics_db.corpus_stats(),
        "top_hooks": analytics_db.top_hook_candidates(limit=30),
        "reach": analytics_db.reach_summary(),
    }


# --- Video Link Ingest & Viral Hook Extraction ---


def _hydrate_ingest(row: dict[str, Any]) -> dict[str, Any]:
    row["transcript_segments"] = json.loads(row.get("transcript_segments_json") or "[]")
    row["viral_moments"] = json.loads(row.get("viral_moments_json") or "[]")
    row["analysis"] = json.loads(row.get("analysis_json") or "{}")
    return row


@app.get("/api/ingest")
def list_ingests(limit: int = 30) -> list[dict[str, Any]]:
    rows = sqlite_store.query_all(
        "SELECT * FROM source_ingests ORDER BY id DESC LIMIT ?", (limit,)
    )
    return [_hydrate_ingest(r) for r in rows]


@app.get("/api/ingest/{ingest_id}")
def get_ingest(ingest_id: int) -> dict[str, Any]:
    row = sqlite_store.query_one("SELECT * FROM source_ingests WHERE id = ?", (ingest_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Ingest not found")
    return _hydrate_ingest(row)


@app.post("/api/ingest/video-link")
def api_ingest_video_link(req: VideoLinkIngestRequest) -> dict[str, Any]:
    try:
        platform = detect_video_platform(req.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if req.sync:
        try:
            row = ingest_video_link(req.url, use_mlx_whisper=req.use_mlx_whisper)
            analyzed = analyze_ingest_for_viral_hooks(int(row["id"]), product_id=req.product_id)
            return {"mode": "sync", "ingest": _hydrate_ingest(analyzed)}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    ingest_id = sqlite_store.execute(
        """
        INSERT INTO source_ingests (source_url, platform, status, created_at)
        VALUES (?, ?, 'queued', ?)
        """,
        (req.url.strip(), platform, utcnow_iso()),
    )
    job_id = sqlite_store.create_job(
        "ingest_video_link",
        {
            "ingest_id": ingest_id,
            "url": req.url.strip(),
            "use_mlx_whisper": req.use_mlx_whisper,
            "product_id": req.product_id,
        },
    )
    return {"mode": "queued", "ingest_id": ingest_id, "job_id": job_id, "platform": platform}


@app.post("/api/ingest/upload-video")
async def api_upload_video_ingest(
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str, Form()] = "",
    use_mlx_whisper: Annotated[bool, Form()] = False,
    product_id: Annotated[int | None, Form()] = None,
    sync: Annotated[bool, Form()] = False,
) -> dict[str, Any]:
    """Upload a local video file (.mp4/.mov/.mkv/.webm) to store locally & run Pro Video Editor."""
    orig_name = file.filename or "upload.mp4"
    ext = Path(orig_name).suffix.lower() or ".mp4"
    if ext not in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
        raise HTTPException(
            status_code=400, detail="Supported formats: .mp4, .mov, .mkv, .webm, .m4v"
        )

    clean_title = (title or Path(orig_name).stem).strip()[:280]
    ingest_id = sqlite_store.execute(
        """
        INSERT INTO source_ingests (source_url, platform, title, status, created_at)
        VALUES (?, 'upload', ?, 'queued', ?)
        """,
        (f"upload://{orig_name}", clean_title, utcnow_iso()),
    )
    work_dir = settings.out_dir / "ingests" / f"ingest_{ingest_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    target_path = work_dir / f"source{ext}"

    total_bytes = 0
    max_bytes = 500 * 1024 * 1024
    with target_path.open("wb") as out_f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                out_f.close()
                target_path.unlink(missing_ok=True)
                sqlite_store.execute("DELETE FROM source_ingests WHERE id = ?", (ingest_id,))
                raise HTTPException(status_code=400, detail="Video file exceeds 500 MB limit.")
            out_f.write(chunk)

    if sync:
        try:
            row = ingest_local_video_file(
                target_path,
                title=clean_title,
                use_mlx_whisper=use_mlx_whisper,
                ingest_id=ingest_id,
            )
            analyzed = analyze_ingest_for_viral_hooks(int(row["id"]), product_id=product_id)
            return {"mode": "sync", "ingest": _hydrate_ingest(analyzed)}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    job_id = sqlite_store.create_job(
        "ingest_uploaded_video",
        {
            "ingest_id": ingest_id,
            "video_path": str(target_path),
            "title": clean_title,
            "use_mlx_whisper": use_mlx_whisper,
            "product_id": product_id,
        },
    )
    return {
        "mode": "queued",
        "ingest_id": ingest_id,
        "job_id": job_id,
        "platform": "upload",
    }


@app.post("/api/ingest/{ingest_id}/reanalyze")
def api_reanalyze_ingest(ingest_id: int, product_id: int | None = None) -> dict[str, Any]:
    try:
        analyzed = analyze_ingest_for_viral_hooks(ingest_id, product_id=product_id)
        return {"ingest": _hydrate_ingest(analyzed)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/ingest/{ingest_id}/generate-reels")
def api_generate_from_ingest(ingest_id: int, req: GenerateFromIngestRequest) -> dict[str, Any]:
    row = sqlite_store.query_one("SELECT id FROM source_ingests WHERE id = ?", (ingest_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Ingest not found")
    if not req.auto_render:
        created = generate_scripts_from_ingest(
            ingest_id=ingest_id,
            mode=req.mode,
            hook_framework=req.hook_framework,
            framing_mode=req.framing_mode,
            audio_mix_mode=req.audio_mix_mode,
            product_id=req.product_id,
            language=req.language,
            generate_ab_variants=req.generate_ab_variants,
            moment_index=req.moment_index,
            scene_count=req.scene_count,
            use_gemini_omni=req.use_gemini_omni,
            trim_silence=req.trim_silence,
            enhance_quality=req.enhance_quality,
            pace_speed=req.pace_speed,
            include_cta_outro=req.include_cta_outro,
            burn_captions=req.burn_captions,
        )
        return {"status": "completed", "scripts": created}

    job_id = sqlite_store.create_job(
        "generate_from_ingest",
        {"ingest_id": ingest_id, **req.model_dump()},
    )
    return {"status": "queued", "job_id": job_id, "ingest_id": ingest_id}


@app.delete("/api/ingest/{ingest_id}")
def delete_ingest(ingest_id: int) -> dict[str, Any]:
    sqlite_store.execute("DELETE FROM source_ingests WHERE id = ?", (ingest_id,))
    _safe_rmtree(settings.out_dir / "ingests" / f"ingest_{ingest_id}")
    return {"deleted": True, "ingest_id": ingest_id}


# --- E-Commerce Product Catalog ---


def _hydrate_product(row: dict[str, Any]) -> dict[str, Any]:
    row["benefits"] = json.loads(row.get("benefits_json") or "[]")
    return row


@app.get("/api/products")
def list_products() -> list[dict[str, Any]]:
    rows = sqlite_store.query_all("SELECT * FROM products ORDER BY id DESC")
    return [_hydrate_product(r) for r in rows]


@app.post("/api/products")
def create_product(req: ProductCreateRequest) -> dict[str, Any]:
    now = utcnow_iso()
    pid = sqlite_store.execute(
        """
        INSERT INTO products (
            name, category, regular_price, offer_price, currency,
            benefits_json, cta_keyword, order_url, brand_name, image_path,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            req.name.strip(),
            req.category.strip(),
            req.regular_price.strip(),
            req.offer_price.strip(),
            req.currency.strip() or "BDT",
            json.dumps([b.strip() for b in req.benefits if b.strip()], ensure_ascii=False),
            req.cta_keyword.strip() or get_default_cta_keyword() or "DAM",
            req.order_url.strip(),
            req.brand_name.strip(),
            req.image_path.strip(),
            now,
            now,
        ),
    )
    row = sqlite_store.query_one("SELECT * FROM products WHERE id = ?", (pid,))
    return _hydrate_product(row or {})


@app.put("/api/products/{product_id}")
def update_product(product_id: int, req: ProductCreateRequest) -> dict[str, Any]:
    existing = sqlite_store.query_one("SELECT id FROM products WHERE id = ?", (product_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found")
    sqlite_store.execute(
        """
        UPDATE products
        SET name = ?, category = ?, regular_price = ?, offer_price = ?, currency = ?,
            benefits_json = ?, cta_keyword = ?, order_url = ?, brand_name = ?,
            image_path = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            req.name.strip(),
            req.category.strip(),
            req.regular_price.strip(),
            req.offer_price.strip(),
            req.currency.strip() or "BDT",
            json.dumps([b.strip() for b in req.benefits if b.strip()], ensure_ascii=False),
            req.cta_keyword.strip() or get_default_cta_keyword() or "DAM",
            req.order_url.strip(),
            req.brand_name.strip(),
            req.image_path.strip(),
            utcnow_iso(),
            product_id,
        ),
    )
    row = sqlite_store.query_one("SELECT * FROM products WHERE id = ?", (product_id,))
    return _hydrate_product(row or {})


@app.post("/api/products/{product_id}/image")
async def upload_product_image(
    product_id: int, file: Annotated[UploadFile, File(...)]
) -> dict[str, Any]:
    existing = sqlite_store.query_one("SELECT id FROM products WHERE id = ?", (product_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found")
    ext = ".png" if (file.filename or "").lower().endswith(".png") else ".jpg"
    dest_dir = settings.out_dir / "products"
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_path = dest_dir / f"product_{product_id}{ext}"
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Product image must be under 10 MB")
    out_path.write_bytes(data)
    sqlite_store.execute(
        "UPDATE products SET image_path = ?, updated_at = ? WHERE id = ?",
        (str(out_path), utcnow_iso(), product_id),
    )
    row = sqlite_store.query_one("SELECT * FROM products WHERE id = ?", (product_id,))
    return _hydrate_product(row or {})


@app.delete("/api/products/{product_id}")
def delete_product(product_id: int) -> dict[str, Any]:
    sqlite_store.execute("DELETE FROM products WHERE id = ?", (product_id,))
    return {"deleted": True, "product_id": product_id}


@app.post("/api/products/from-url")
def extract_product_from_url(payload: dict[str, str]) -> dict[str, Any]:
    """Fetch public store/product OpenGraph & meta details from any e-commerce URL cleanly."""
    from urllib.parse import urlparse

    import httpx
    from bs4 import BeautifulSoup

    url = (payload.get("url") or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Enter a valid http(s) store or product URL.")

    try:
        with httpx.Client(timeout=12.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = client.get(url)
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        og_title = soup.find("meta", property="og:title")
        og_desc = soup.find("meta", property="og:description")
        og_site = soup.find("meta", property="og:site_name")
        meta_desc = soup.find("meta", attrs={"name": "description"})
        price_meta = soup.find("meta", property="product:price:amount")

        title = (
            (og_title.get("content") if og_title else None)
            or (soup.title.string if soup.title and soup.title.string else "")
            or parsed.netloc
        ).strip()
        desc = (
            (og_desc.get("content") if og_desc else None)
            or (meta_desc.get("content") if meta_desc else None)
            or ""
        ).strip()
        brand = (
            (og_site.get("content") if og_site else None)
            or title.split("—")[0].split("|")[0].strip()
        )[:80]
        price = str(price_meta.get("content") or "").strip() if price_meta else ""
        benefits = [b.strip()[:90] for b in desc.replace("।", ".").split(".") if b.strip()][:3]
        return {
            "name": title[:140],
            "brand_name": brand,
            "order_url": url,
            "offer_price": price,
            "benefits": benefits,
            "description": desc[:400],
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not read store URL: {exc}") from exc


# --- Multi-Page & Group Destinations + Daily Auto-Pilot + Group Share Kit ---


def _safe_destination_view(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out["access_token"] = mask_token(str(row.get("access_token") or ""))
    out["has_token"] = bool(str(row.get("access_token") or "").strip())
    out["enabled"] = bool(int(row.get("enabled") or 0))
    if row.get("id"):
        out["today_count"] = _count_today_posts_for_destination(int(row["id"]))
    return out


@app.get("/api/destinations")
def list_destinations() -> list[dict[str, Any]]:
    rows = sqlite_store.query_all("SELECT * FROM destinations ORDER BY id DESC")
    return [_safe_destination_view(r) for r in rows]


@app.post("/api/destinations")
def create_destination(req: DestinationCreateRequest) -> dict[str, Any]:
    did = sqlite_store.execute(
        """
        INSERT INTO destinations (
            dest_type, name, external_id, url, access_token,
            niche, language, daily_limit, default_hashtags, default_cta, enabled, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            req.dest_type,
            req.name.strip(),
            req.external_id.strip(),
            req.url.strip(),
            req.access_token.strip(),
            req.niche.strip(),
            req.language,
            req.daily_limit,
            req.default_hashtags.strip(),
            req.default_cta.strip(),
            1 if req.enabled else 0,
            utcnow_iso(),
        ),
    )
    row = sqlite_store.query_one("SELECT * FROM destinations WHERE id = ?", (did,))
    if req.enabled and req.dest_type in {"facebook_page", "youtube_channel"}:
        _include_in_default_destinations(did)
    return _safe_destination_view(row or {})


@app.put("/api/destinations/{dest_id}")
def update_destination(dest_id: int, req: DestinationCreateRequest) -> dict[str, Any]:
    existing = sqlite_store.query_one("SELECT * FROM destinations WHERE id = ?", (dest_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Destination not found")
    token = req.access_token.strip()
    if "••••" in token or "..." in token:
        token = str(existing.get("access_token") or "")
    sqlite_store.execute(
        """
        UPDATE destinations
        SET dest_type = ?, name = ?, external_id = ?, url = ?, access_token = ?,
            niche = ?, language = ?, daily_limit = ?, default_hashtags = ?, default_cta = ?, enabled = ?
        WHERE id = ?
        """,
        (
            req.dest_type,
            req.name.strip(),
            req.external_id.strip(),
            req.url.strip(),
            token,
            req.niche.strip(),
            req.language,
            req.daily_limit,
            req.default_hashtags.strip(),
            req.default_cta.strip(),
            1 if req.enabled else 0,
            dest_id,
        ),
    )
    row = sqlite_store.query_one("SELECT * FROM destinations WHERE id = ?", (dest_id,))
    return _safe_destination_view(row or {})


@app.post("/api/destinations/{dest_id}/test")
def test_destination_token(dest_id: int) -> dict[str, Any]:
    row = sqlite_store.query_one("SELECT * FROM destinations WHERE id = ?", (dest_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Destination not found")
    if row["dest_type"] == "facebook_group":
        return {"ok": True, "note": "Group Share Kit destination ready (uses Page-first compliant share queue)."}
    if row["dest_type"] == "youtube_channel":
        secrets_path = resolve_youtube_secrets_path()
        refresh_token = get_runtime_setting("YOUTUBE_REFRESH_TOKEN", settings.youtube_refresh_token)
        if not secrets_path or not refresh_token or not Path(secrets_path).exists():
            raise HTTPException(
                status_code=400,
                detail="YouTube OAuth not connected yet. Click 'Connect YouTube (1-Click OAuth)' first.",
            )
        import httpx
        from google.auth.transport.requests import Request as GoogleAuthRequest
        from google.oauth2.credentials import Credentials

        try:
            client_cfg = json.loads(Path(secrets_path).read_text(encoding="utf-8"))
            sec = client_cfg.get("installed") or client_cfg.get("web") or client_cfg
            creds = Credentials(
                token=None,
                refresh_token=refresh_token,
                token_uri=sec.get("token_uri", "https://oauth2.googleapis.com/token"),
                client_id=sec["client_id"],
                client_secret=sec["client_secret"],
                scopes=["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"],
            )
            creds.refresh(GoogleAuthRequest())
            with httpx.Client(timeout=12.0) as client:
                ch = client.get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    params={"part": "snippet", "mine": "true"},
                    headers={"Authorization": f"Bearer {creds.token}"},
                )
                ch.raise_for_status()
                items = ch.json().get("items") or []
                return {"ok": True, "channel": items[0].get("snippet", {}).get("title") if items else "Connected"}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"YouTube OAuth check failed: {exc}") from exc
    try:
        from core.secrets import decrypt_token

        token = decrypt_token(row.get("access_token") or "")
    except Exception:
        token = str(row.get("access_token") or "").strip()
    token = token.strip()
    page_id = str(row.get("external_id") or "").strip()
    if not token or not page_id:
        raise HTTPException(status_code=400, detail="Page ID and Page Access Token are required.")
    version = get_runtime_setting("META_GRAPH_VERSION", settings.meta_graph_version) or "v27.0"
    import httpx

    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.get(
                f"https://graph.facebook.com/{version}/{page_id}",
                params={"fields": "id,name,fan_count", "access_token": token},
            )
            resp.raise_for_status()
            return {"ok": True, "page": resp.json()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Meta API check failed: {exc}") from exc


@app.delete("/api/destinations/{dest_id}")
def delete_destination(dest_id: int) -> dict[str, Any]:
    sqlite_store.execute("DELETE FROM destinations WHERE id = ?", (dest_id,))
    return {"deleted": True, "destination_id": dest_id}


@app.get("/api/auth/youtube/start")
def youtube_oauth_start(request: Request) -> dict[str, Any]:
    """Generate a Google OAuth 2.0 URL for 1-click YouTube Shorts connection on localhost."""
    secrets_path = resolve_youtube_secrets_path()
    if not secrets_path or not Path(secrets_path).exists():
        raise HTTPException(
            status_code=400,
            detail="Set YOUTUBE_CLIENT_SECRETS_PATH (client_secret.json) in Settings first.",
        )
    from google_auth_oauthlib.flow import Flow

    callback_url = str(request.url_for("youtube_oauth_callback"))
    flow = Flow.from_client_secrets_file(
        secrets_path,
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.readonly",
        ],
        redirect_uri=callback_url,
    )
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    sqlite_store.set_setting("YT_OAUTH_STATE", state, is_secret=True)
    sqlite_store.set_setting(
        "YT_OAUTH_CODE_VERIFIER",
        str(getattr(flow, "code_verifier", "") or ""),
        is_secret=True,
    )
    return {"auth_url": auth_url, "redirect_uri": callback_url}


@app.get("/api/auth/youtube/callback")
def youtube_oauth_callback(request: Request, code: str = "", state: str = "") -> RedirectResponse:
    """Handle Google OAuth callback, save refresh_token, and auto-register YouTube destination."""
    secrets_path = resolve_youtube_secrets_path()
    if not secrets_path or not Path(secrets_path).exists():
        raise HTTPException(status_code=400, detail="Missing YOUTUBE_CLIENT_SECRETS_PATH.")
    if not code:
        raise HTTPException(status_code=400, detail="Missing authorization code from Google.")

    import httpx
    from google_auth_oauthlib.flow import Flow

    callback_url = str(request.url_for("youtube_oauth_callback"))
    flow = Flow.from_client_secrets_file(
        secrets_path,
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.readonly",
        ],
        state=state or None,
        redirect_uri=callback_url,
    )
    saved_verifier = sqlite_store.get_setting("YT_OAUTH_CODE_VERIFIER", "")
    if saved_verifier:
        flow.code_verifier = saved_verifier
    # Google often returns extra granted scopes (openid/email/profile) alongside YouTube scopes.
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    try:
        flow.fetch_token(code=code)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"YouTube OAuth token exchange failed ({exc}). Click 'Save Path & Connect YouTube' in Settings to retry.",
        ) from exc
    creds = flow.credentials
    if creds.refresh_token:
        sqlite_store.set_setting("YOUTUBE_REFRESH_TOKEN", creds.refresh_token, is_secret=True)

    channel_id = "mine"
    channel_name = "YouTube Channel"
    try:
        with httpx.Client(timeout=12.0) as client:
            ch = client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {creds.token}"},
            )
            if ch.status_code == 200:
                items = ch.json().get("items") or []
                if items:
                    channel_id = str(items[0].get("id") or "mine")
                    channel_name = str(items[0].get("snippet", {}).get("title") or "YouTube Channel")
    except Exception:
        pass

    existing = sqlite_store.query_one(
        "SELECT id FROM destinations WHERE dest_type = 'youtube_channel' AND external_id = ?",
        (channel_id,),
    )
    if existing:
        yt_dest_id = int(existing["id"])
        sqlite_store.execute(
            "UPDATE destinations SET name = ?, enabled = 1 WHERE id = ?",
            (channel_name, yt_dest_id),
        )
    else:
        yt_dest_id = sqlite_store.execute(
            """
            INSERT INTO destinations (
                name, dest_type, external_id, access_token, niche, language,
                daily_limit, default_cta, enabled, created_at
            ) VALUES (?, 'youtube_channel', ?, '', 'tech', 'bn', 5, '', 1, ?)
            """,
            (channel_name, channel_id, utcnow_iso()),
        )
    _include_in_default_destinations(yt_dest_id)
    return RedirectResponse(url="http://127.0.0.1:3000/publish?yt_connected=1")


@app.post("/api/auth/facebook/exchange-token")
def facebook_exchange_token(payload: dict[str, Any]) -> dict[str, Any]:
    """Exchange a short-lived Meta User Token (or System User Token) for never-expiring Page Tokens."""
    import httpx

    app_id = str(payload.get("app_id") or "").strip()
    app_secret = str(payload.get("app_secret") or "").strip()
    short_token = str(payload.get("short_token") or "").strip()
    version = get_runtime_setting("META_GRAPH_VERSION", settings.meta_graph_version) or "v27.0"
    if not short_token:
        raise HTTPException(status_code=400, detail="Provide a Meta User or System User Access Token.")

    user_token = short_token
    with httpx.Client(timeout=18.0) as client:
        if app_id and app_secret:
            ex = client.get(
                f"https://graph.facebook.com/{version}/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": app_id,
                    "client_secret": app_secret,
                    "fb_exchange_token": short_token,
                },
            )
            if ex.status_code >= 400:
                raise HTTPException(status_code=400, detail=f"Token exchange failed: {ex.text[:240]}")
            user_token = str(ex.json().get("access_token") or short_token)

        pages_resp = client.get(
            f"https://graph.facebook.com/{version}/me/accounts",
            params={"fields": "id,name,access_token", "access_token": user_token},
        )
        if pages_resp.status_code >= 400:
            raise HTTPException(status_code=400, detail=f"Could not fetch Facebook Pages: {pages_resp.text[:240]}")
        pages = pages_resp.json().get("data") or []

    if not pages:
        raise HTTPException(
            status_code=400,
            detail="No Facebook Pages returned. Ensure pages_show_list & pages_manage_posts permissions are granted.",
        )

    saved: list[dict[str, Any]] = []
    from core.secrets import encrypt_token

    for idx, pg in enumerate(pages):
        pid = str(pg.get("id") or "").strip()
        pname = str(pg.get("name") or f"Page {pid}").strip()
        ptoken = str(pg.get("access_token") or user_token).strip()
        if not pid or not ptoken:
            continue
        if idx == 0:
            sqlite_store.set_setting("META_PAGE_ID", pid, is_secret=False)
            sqlite_store.set_setting("META_PAGE_ACCESS_TOKEN", ptoken, is_secret=True)
        existing = sqlite_store.query_one(
            "SELECT id FROM destinations WHERE dest_type = 'facebook_page' AND external_id = ?",
            (pid,),
        )
        if existing:
            sqlite_store.execute(
                "UPDATE destinations SET name = ?, access_token = ?, enabled = 1 WHERE id = ?",
                (pname, encrypt_token(ptoken), int(existing["id"])),
            )
            did = int(existing["id"])
        else:
            did = sqlite_store.execute(
                """
                INSERT INTO destinations (
                    name, dest_type, external_id, access_token, niche, language,
                    daily_limit, default_cta, enabled, created_at
                ) VALUES (?, 'facebook_page', ?, ?, 'tech', 'bn', 25, '', 1, ?)
                """,
                (pname, pid, encrypt_token(ptoken), utcnow_iso()),
            )
        _include_in_default_destinations(did)
        saved.append({"id": did, "name": pname, "page_id": pid})

    return {"ok": True, "pages_connected": len(saved), "pages": saved}


@app.get("/api/scheduler/bd-best-times")
def get_bd_best_times() -> dict[str, Any]:
    """Return today's Bangladesh (Asia/Dhaka) 10-slot peak schedule, analytics & progress."""
    from core.bd_scheduler import refresh_daily_bd_schedule_config

    return refresh_daily_bd_schedule_config(force=False)


@app.post("/api/scheduler/bd-best-times/refresh")
def refresh_bd_best_times(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Force daily re-analysis & update SCHEDULE_HOURS + autopilot rule to optimal BD 10 slots."""
    from core.bd_scheduler import refresh_daily_bd_schedule_config

    body = payload or {}
    target = int(body["daily_target"]) if body.get("daily_target") else None
    if target is not None:
        target = max(1, min(15, target))
        sqlite_store.set_setting("AUTO_PRODUCE_DAILY_TARGET", str(target), is_secret=False)
        sqlite_store.set_setting("AUTO_PRODUCE_INTERVAL_HOURS", str(round(max(1.0, 16.0 / target), 1)), is_secret=False)
    sqlite_store.set_setting("AUTO_SCHEDULE_SMART_SLOTS", "true", is_secret=False)
    return refresh_daily_bd_schedule_config(force=True, daily_target=target)


@app.post("/api/automation/setup-daily-5")
def setup_daily_5_automation(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """One-click preset: auto-generate up to 10+ Reels/day & schedule at Bangladesh peak BST times."""
    from core.bd_scheduler import compute_adaptive_bd_slots

    body = payload or {}
    daily_target = max(1, min(15, int(body.get("daily_target", 10))))
    interval_hours = round(max(1.0, 16.0 / daily_target), 1)
    bd_plan = compute_adaptive_bd_slots(min_slots=max(10, daily_target))
    slots_csv = str(body.get("slots_csv") or bd_plan["slots_csv"]).strip()

    sqlite_store.set_setting("AUTO_PRODUCE_DAILY_TARGET", str(daily_target), is_secret=False)
    sqlite_store.set_setting("AUTO_PRODUCE_INTERVAL_HOURS", str(interval_hours), is_secret=False)
    sqlite_store.set_setting("AUTO_SCHEDULE_SMART_SLOTS", "true", is_secret=False)
    sqlite_store.set_setting("SCHEDULE_HOURS", slots_csv, is_secret=False)

    dests = sqlite_store.query_all(
        "SELECT id FROM destinations WHERE enabled = 1 AND dest_type IN ('facebook_page', 'youtube_channel') ORDER BY id ASC"
    )
    dest_ids = [int(d["id"]) for d in dests]
    rule_name = f"Daily {daily_target}x BD Peak Auto-Schedule (FB + YT)"
    existing = sqlite_store.query_one(
        "SELECT id FROM autopilot_rules WHERE name LIKE 'Daily % Auto-%' ORDER BY id DESC LIMIT 1"
    )
    if existing:
        rid = int(existing["id"])
        sqlite_store.execute(
            """
            UPDATE autopilot_rules
            SET name = ?, destination_ids_json = ?, slots_csv = ?, jitter_minutes = 10,
                cooldown_days = 3, language = 'any', auto_first_comment = 1, enabled = 1
            WHERE id = ?
            """,
            (rule_name, json.dumps(dest_ids), slots_csv, rid),
        )
    else:
        rid = sqlite_store.execute(
            """
            INSERT INTO autopilot_rules (
                name, destination_ids_json, slots_csv, jitter_minutes, cooldown_days,
                language, auto_first_comment, enabled, created_at
            ) VALUES (?, ?, ?, 10, 3, 'any', 1, 1, ?)
            """,
            (rule_name, json.dumps(dest_ids), slots_csv, utcnow_iso()),
        )

    rule_row = sqlite_store.query_one("SELECT * FROM autopilot_rules WHERE id = ?", (rid,))
    return {
        "ok": True,
        "daily_target": daily_target,
        "interval_hours": interval_hours,
        "slots_csv": slots_csv,
        "bd_day_type": bd_plan["day_type"],
        "bd_reason_bn": bd_plan["reason_bn"],
        "destination_ids": dest_ids,
        "rule": _hydrate_rule(rule_row or {}),
    }


def _hydrate_rule(row: dict[str, Any]) -> dict[str, Any]:
    row["destination_ids"] = json.loads(row.get("destination_ids_json") or "[]")
    row["enabled"] = bool(int(row.get("enabled") or 0))
    row["auto_first_comment"] = bool(int(row.get("auto_first_comment") or 0))
    return row


@app.get("/api/autopilot")
def list_autopilot_rules() -> list[dict[str, Any]]:
    rows = sqlite_store.query_all("SELECT * FROM autopilot_rules ORDER BY id DESC")
    return [_hydrate_rule(r) for r in rows]


@app.post("/api/autopilot")
def create_autopilot_rule(req: AutopilotRuleRequest) -> dict[str, Any]:
    rid = sqlite_store.execute(
        """
        INSERT INTO autopilot_rules (
            name, destination_ids_json, slots_csv, jitter_minutes, cooldown_days,
            language, auto_first_comment, enabled, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            req.name.strip(),
            json.dumps(req.destination_ids),
            req.slots_csv.strip(),
            req.jitter_minutes,
            req.cooldown_days,
            req.language,
            1 if req.auto_first_comment else 0,
            1 if req.enabled else 0,
            utcnow_iso(),
        ),
    )
    row = sqlite_store.query_one("SELECT * FROM autopilot_rules WHERE id = ?", (rid,))
    return _hydrate_rule(row or {})


@app.post("/api/autopilot/{rule_id}/run-now")
def trigger_autopilot_now(rule_id: int) -> dict[str, Any]:
    try:
        return run_autopilot_rule(rule_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/api/autopilot/{rule_id}/toggle")
def toggle_autopilot_rule(rule_id: int, enabled: bool) -> dict[str, Any]:
    sqlite_store.execute(
        "UPDATE autopilot_rules SET enabled = ? WHERE id = ?", (1 if enabled else 0, rule_id)
    )
    row = sqlite_store.query_one("SELECT * FROM autopilot_rules WHERE id = ?", (rule_id,))
    return _hydrate_rule(row or {})


@app.delete("/api/autopilot/{rule_id}")
def delete_autopilot_rule(rule_id: int) -> dict[str, Any]:
    sqlite_store.execute("DELETE FROM autopilot_rules WHERE id = ?", (rule_id,))
    return {"deleted": True, "rule_id": rule_id}


@app.get("/api/group-shares")
def list_group_shares(limit: int = 50) -> list[dict[str, Any]]:
    return sqlite_store.query_all(
        """
        SELECT g.*, d.name AS group_name, d.url AS group_url,
               r.final_mp4, s.title AS script_title
        FROM group_share_tasks g
        JOIN destinations d ON g.destination_id = d.id
        JOIN renders r ON g.render_id = r.id
        JOIN scripts s ON r.script_id = s.id
        ORDER BY CASE WHEN g.status = 'pending' THEN 0 ELSE 1 END, g.id DESC
        LIMIT ?
        """,
        (limit,),
    )


@app.patch("/api/group-shares/{task_id}")
def update_group_share_status(task_id: int, req: GroupShareUpdateRequest) -> dict[str, Any]:
    shared_at = utcnow_iso() if req.status == "shared" else ""
    sqlite_store.execute(
        "UPDATE group_share_tasks SET status = ?, shared_at = ? WHERE id = ?",
        (req.status, shared_at, task_id),
    )
    return sqlite_store.query_one("SELECT * FROM group_share_tasks WHERE id = ?", (task_id,)) or {}


# --- AI Viral Post Copy Generator (Title, Page Caption, Group Caption, Hashtags) ---


@app.post("/api/publish/generate-copy")
def api_generate_social_copy(req: GenerateCopyRequest) -> dict[str, Any]:
    """Generate high-reach Facebook Reels / Group / Shorts titles, captions, and order CTA."""
    script: dict[str, Any] | None = None
    if req.render_id is not None:
        r = sqlite_store.query_one("SELECT script_id FROM renders WHERE id = ?", (req.render_id,))
        if r:
            script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (int(r["script_id"]),))
    elif req.script_id is not None:
        script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (req.script_id,))

    pid = req.product_id or (script.get("product_id") if script else None)
    prod = sqlite_store.query_one("SELECT * FROM products WHERE id = ?", (int(pid),)) if pid else None

    shop_name = get_shop_name()
    shop_url = get_shop_url()
    brand_hashtags = parse_hashtags(get_default_hashtags())

    title_txt = str(script.get("title") or (prod["name"] if prod else shop_name)) if script else (prod["name"] if prod else shop_name)
    hook_txt = str(script.get("hook") or "") if script else ""
    scenes = (
        sqlite_store.query_all("SELECT narration_text FROM scenes WHERE script_id = ? ORDER BY order_no", (int(script["id"]),))
        if script
        else []
    )
    spoken = " ".join(s["narration_text"] for s in scenes)[:1400]
    prod_info = (
        f"Product: {prod['name']} | Regular: {prod['regular_price']} {prod['currency']} | "
        f"Offer: {prod['offer_price']} {prod['currency']} | Benefits: {prod['benefits_json']} | "
        f"Keyword: {prod['cta_keyword']} | Order URL: {prod['order_url'] or shop_url}"
        if prod
        else f"Shop: {shop_name} | Website: {shop_url}"
    )

    from agent.publisher import extract_verified_resource_info, format_resource_comment_line

    res_info = extract_verified_resource_info(script) if (script and not prod) else {"name": "", "url": "", "kind": ""}
    res_comment_line = format_resource_comment_line(res_info, lang=req.language) if not prod else ""

    if ai_router.has_gemini():
        lang_txt = "natural Bangladeshi Dhaka Bangla (bn-BD)" if req.language == "bn" else "punchy English"
        if prod:
            prompt = (
                f"Generate viral social media posting copy for {req.target_platform} in {lang_txt}.\n"
                f"Video Title: {title_txt}\n"
                f"Hook: {hook_txt}\n"
                f"Spoken Content: {spoken}\n"
                f"E-Commerce Store Info: {prod_info}\n\n"
                f"Rules:\n"
                f"1. Provide 3 scroll-stopping title_options.\n"
                f"2. page_caption MUST be concise, engaging, end with a Comment Keyword CTA, and contain ZERO external URLs.\n"
                f"3. group_caption should feel conversational for Bangladeshi e-commerce Facebook Groups.\n"
                f"4. first_comment_cta should include the exact order URL ({prod.get('order_url') or shop_url}), offer price, and inbox prompt.\n"
                f"5. Return 5-8 relevant hashtags including {' '.join(brand_hashtags[:3]) or '#Reels #Bangladesh'}."
            )
        else:
            prompt = (
                f"Generate viral tech/creator social media posting copy for {req.target_platform} in {lang_txt}.\n"
                f"Video Title: {title_txt}\n"
                f"Hook: {hook_txt}\n"
                f"Spoken Content: {spoken}\n\n"
                f"Rules:\n"
                f"1. Provide 3 scroll-stopping title_options.\n"
                f"2. page_caption MUST be concise, engaging, spark curiosity, mention that the tool/link is in the first comment if helpful, and contain ZERO external URLs and ZERO 'order/buy/stock' claims.\n"
                f"3. group_caption should feel like a helpful tech creator sharing an insight in a Facebook community.\n"
                f"4. first_comment_cta MUST be a dynamic, thought-provoking 1-sentence question about this specific topic (do NOT add URLs yourself — our system appends the verified link cleanly).\n"
                f"5. Return 5-8 relevant tech/creator hashtags including #ProjuktiReels #TechBangla #Reels."
            )
        try:
            res = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=GeneratedSocialCopy,
                model=get_model("fast"),
            )
            data = res.model_dump()
            if res_comment_line and res_comment_line not in data["first_comment_cta"]:
                data["first_comment_cta"] = f"{res_comment_line}\n\n{data['first_comment_cta']}"
            return data
        except Exception:
            pass

    if not prod:
        if req.language == "bn":
            q_fb = f"👇 '{title_txt[:45]}' — আপনার মতে এর কোন অংশটা সবচেয়ে কাজের মনে হলো? কমেন্টে জানান!"
            return GeneratedSocialCopy(
                title_options=[
                    f"🔥 {title_txt[:65]}",
                    f"৯০% মানুষ এটা জানত না! {title_txt[:50]}",
                    f"⚡ মাত্র ৬০ সেকেন্ডে: {title_txt[:52]}",
                ],
                page_caption=(
                    f"⚡ {hook_txt or title_txt}\n\n"
                    f"পুরো বিষয়টা সহজভাবে বুঝতে ভিডিওটি শেষ পর্যন্ত দেখুন! টুল/সোর্স লিংক প্রথম কমেন্টে 👇"
                ),
                group_caption=(
                    f"টেক ও নতুন প্রজেক্ট নিয়ে যারা আগ্রহী, তাদের জন্য দারুণ একটি ভিডিও — '{title_txt[:55]}'। দেখে মতামত জানাবেন!"
                ),
                first_comment_cta=f"{res_comment_line}\n\n{q_fb}" if res_comment_line else q_fb,
                hashtags=["#ProjuktiReels", "#TechBangla", "#Bangladesh", "#Reels", "#AI", "#TechNews"],
            ).model_dump()
        q_en = f"👇 What part of '{title_txt[:45]}' surprised you most? Let us know below!"
        return GeneratedSocialCopy(
            title_options=[
                f"🔥 {title_txt[:65]}",
                f"Most people miss this! {title_txt[:50]}",
                f"⚡ Quick breakdown: {title_txt[:52]}",
            ],
            page_caption=(
                f"⚡ {hook_txt or title_txt}\n\n"
                f"Watch till the end for the full breakdown — tool/source link is in the first comment!"
            ),
            group_caption=f"Sharing a quick tech breakdown on '{title_txt[:55]}' — curious what everyone thinks!",
            first_comment_cta=f"{res_comment_line}\n\n{q_en}" if res_comment_line else q_en,
            hashtags=["#ProjuktiReels", "#TechReels", "#AI", "#Engineering", "#Shorts"],
        ).model_dump()

    kw = prod["cta_keyword"] if prod and prod.get("cta_keyword") else get_default_cta_keyword() or "DAM"
    offer = f"মাত্র {prod['offer_price']} {prod['currency']}" if prod and prod.get("offer_price") else "সেরা অফারে"
    order_link = (prod["order_url"] if prod and prod.get("order_url") else shop_url)
    if req.language == "bn":
        return GeneratedSocialCopy(
            title_options=[
                f"🔥 {title_txt[:65]}",
                f"৯০% মানুষ এটা জানত না! {title_txt[:50]}",
                f"⚡ {offer} — {title_txt[:55]}",
            ],
            page_caption=(
                f"🔥 {hook_txt or title_txt}\n\n"
                f"✅ সেরা কোয়ালিটি এখন {shop_name}-তে ({offer})!\n"
                f"👇 দাম ও অর্ডার লিংক পেতে কমেন্টে '{kw}' লিখুন বা First Comment দেখুন!"
            ),
            group_caption=(
                f"ভাই/আপু, যারা ভালো মানের {title_txt[:45]} খুঁজছেন তারা ভিডিওটা শেষ পর্যন্ত দেখুন! "
                f"{offer} স্টক থাকা অবস্থায় নিতে ইনবক্স বা কমেন্টে '{kw}' লিখুন।"
            ),
            first_comment_cta=f"🛒 সরাসরি অর্ডার করুন ({shop_name}): {order_link} | অফার: {offer} | ইনবক্স করুন বা '{kw}' লিখুন!",
            hashtags=[*(brand_hashtags[:3]), "#FacebookReels", "#Bangladesh", "#ViralGadgets", "#OfferBD"],
        ).model_dump()

    return GeneratedSocialCopy(
        title_options=[
            f"🔥 {title_txt[:65]}",
            f"Watch before buying! {title_txt[:50]}",
            f"Best Deal at {shop_name}: {title_txt[:45]}",
        ],
        page_caption=(
            f"🔥 {hook_txt or title_txt}\n\n"
            f"✅ Available now at {shop_name}!\n"
            f"👇 Comment '{kw}' or check the First Comment for the direct order link!"
        ),
        group_caption=(
            f"Check out this quick demo of {title_txt}! Comment '{kw}' if you want the current offer & delivery details."
        ),
        first_comment_cta=f"🛒 Order directly at {shop_name}: {order_link}",
        hashtags=[*(brand_hashtags[:2]), "#Reels", "#SmartGadgets", "#Bangladesh", "#Viral"],
    ).model_dump()


# --- Shop Setup & Storage Cleanup ---


@app.post("/api/commerce/setup-shop")
def setup_shop() -> dict[str, Any]:
    """Idempotently configure the shop defaults from settings (name, URL, hashtags, CTA)."""
    shop_name = get_shop_name()
    shop_url = get_shop_url()
    default_hashtags = get_default_hashtags()

    page = sqlite_store.query_one(
        "SELECT id FROM destinations WHERE name = ?",
        (shop_name,),
    )
    if not page and shop_url:
        sqlite_store.execute(
            """
            INSERT INTO destinations (
                dest_type, name, external_id, url, access_token, niche, language,
                daily_limit, default_hashtags, default_cta, enabled, created_at
            ) VALUES ('facebook_page', ?, '', ?, '', 'ecommerce', 'bn', 6, ?, 'অর্ডার করতে কমেন্টে করুন অথবা স্টোর ভিজিট করুন!', 1, ?)
            """,
            (shop_name, shop_url, default_hashtags, utcnow_iso()),
        )
    return {
        "ok": True,
        "shop_name": shop_name,
        "shop_url": shop_url,
        "default_hashtags": default_hashtags,
    }


def _dir_size_bytes(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
    total_b = 0
    count = 0
    for f in path.rglob("*"):
        if f.is_file():
            total_b += f.stat().st_size
            count += 1
    return total_b, count


def _storage_snapshot() -> dict[str, Any]:
    buckets = {
        "ingests": settings.out_dir / "ingests",
        "renders": settings.out_dir / "renders",
        "visuals": settings.out_dir / "visuals",
        "audio": settings.out_dir / "audio",
        "qc_fix": settings.out_dir / "qc_fix",
        "stock": settings.assets_dir / "stock",
        "products": settings.out_dir / "products",
    }
    breakdown: dict[str, dict[str, Any]] = {}
    total_bytes = 0
    total_files = 0
    for name, folder in buckets.items():
        sz, cnt = _dir_size_bytes(folder)
        total_bytes += sz
        total_files += cnt
        breakdown[name] = {
            "bytes": sz,
            "mb": round(sz / (1024 * 1024), 2),
            "files": cnt,
        }
    return {
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "total_files": total_files,
        "breakdown": breakdown,
    }


@app.get("/api/storage/stats")
def api_storage_stats() -> dict[str, Any]:
    return _storage_snapshot()


@app.post("/api/storage/cleanup")
def api_storage_cleanup(req: StorageCleanupRequest) -> dict[str, Any]:
    """Reclaim disk space by removing temp caches, old ingests, or failed renders safely."""
    before = _storage_snapshot()
    deleted_files = 0

    def _rm_file(p: Path) -> None:
        nonlocal deleted_files
        if p.is_file():
            p.unlink(missing_ok=True)
            deleted_files += 1

    if req.scope in {"temp_caches", "all_safe"}:
        # Remove intermediate render artifacts while preserving final projukti_reel_*.mp4 and thumb_*.jpg
        renders_root = settings.out_dir / "renders"
        if renders_root.exists():
            for sdir in renders_root.glob("script_*"):
                for sub_name in ("clips", "qc_frames", "caption_frames"):
                    sub = sdir / sub_name
                    if sub.is_dir():
                        deleted_files += sum(1 for f in sub.rglob("*") if f.is_file())
                        shutil.rmtree(sub, ignore_errors=True)
                for tmp_name in ("video_raw.mp4", "voice_full.wav", "audio_master.wav", "voice_concat.txt", "captions.txt", "captions_concat.txt"):
                    _rm_file(sdir / tmp_name)

        qc_fix_root = settings.out_dir / "qc_fix"
        if qc_fix_root.exists():
            deleted_files += sum(1 for f in qc_fix_root.rglob("*") if f.is_file())
            shutil.rmtree(qc_fix_root, ignore_errors=True)

        vis_root = settings.out_dir / "visuals"
        if vis_root.exists():
            for ext in ("*.webm", "*.html"):
                for f in vis_root.rglob(ext):
                    _rm_file(f)

        voices_root = settings.out_dir / "voices"
        if voices_root.exists():
            for f in voices_root.glob("demo_*.wav"):
                _rm_file(f)

        live_ids = {int(r["id"]) for r in sqlite_store.query_all("SELECT id FROM scripts")}
        for folder_root in (settings.out_dir / "audio", settings.out_dir / "visuals", settings.out_dir / "renders"):
            if folder_root.exists():
                for sdir in folder_root.glob("script_*"):
                    tail = sdir.name.split("_", 1)[1] if "_" in sdir.name else ""
                    if tail.isdigit() and int(tail) not in live_ids:
                        deleted_files += sum(1 for f in sdir.rglob("*") if f.is_file())
                        shutil.rmtree(sdir, ignore_errors=True)

        stock_root = settings.assets_dir / "stock"
        if stock_root.exists():
            for f in stock_root.rglob("studio_bg_*.png"):
                _rm_file(f)

        ing_root = settings.out_dir / "ingests"
        if ing_root.exists():
            for idir in ing_root.glob("ingest_*"):
                for sub_name in ("clips", "frames"):
                    sub = idir / sub_name
                    if sub.is_dir():
                        deleted_files += sum(1 for f in sub.rglob("*") if f.is_file())
                        shutil.rmtree(sub, ignore_errors=True)

    if req.scope in {"failed_renders", "all_safe"}:
        failed = sqlite_store.query_all(
            "SELECT id, final_mp4, thumbnail_path FROM renders WHERE qc_passed = 0"
        )
        for r in failed:
            if r.get("final_mp4"):
                _safe_unlink(str(r["final_mp4"]))
                deleted_files += 1
            if r.get("thumbnail_path"):
                _safe_unlink(str(r["thumbnail_path"]))
            sqlite_store.execute("DELETE FROM renders WHERE id = ?", (int(r["id"]),))

    if req.scope in {"old_ingests", "all_safe"}:
        ing_root = settings.out_dir / "ingests"
        if ing_root.exists():
            deleted_files += sum(1 for f in ing_root.rglob("*") if f.is_file())
            shutil.rmtree(ing_root, ignore_errors=True)
        sqlite_store.execute(
            "UPDATE source_ingests SET local_video_path = '', local_audio_path = '', status = 'cleaned'"
        )

    after = _storage_snapshot()
    freed_mb = round(max(0.0, float(before["total_mb"]) - float(after["total_mb"])), 2)
    return {
        "scope": req.scope,
        "deleted_files": deleted_files,
        "freed_mb": freed_mb,
        "before": before,
        "after": after,
    }


@app.get("/api/jobs")
def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    return sqlite_store.query_all("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))


@app.get("/api/jobs/stream")
async def stream_jobs(request: Request) -> Response:
    """Server-Sent Events feed broadcasting the live job list on every change."""

    async def event_source():
        yield _sse("snapshot", sqlite_store.query_all("SELECT * FROM jobs ORDER BY id DESC LIMIT 30"))
        while True:
            try:
                await asyncio.wait_for(job_events.wait_and_reset(), timeout=20.0)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            if await request.is_disconnected():
                break
            yield _sse("jobs", sqlite_store.query_all("SELECT * FROM jobs ORDER BY id DESC LIMIT 30"))

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int) -> dict[str, Any]:
    job = sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: int) -> dict[str, Any]:
    sqlite_store.execute(
        "UPDATE jobs SET status = 'failed', stage_label = 'Cancelled by user', logs = logs || '\nCancelled by user', updated_at = ? WHERE id = ? AND status IN ('queued', 'running')",
        (utcnow_iso(), job_id),
    )
    job_events.notify()
    return {"cancelled": True, "job_id": job_id}


@app.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: int) -> dict[str, Any]:
    """Re-queue a failed or cancelled job with its original payload."""
    job = sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if str(job.get("status")) in {"queued", "running"}:
        raise HTTPException(
            status_code=409,
            detail="Job is still active. Wait for it to finish or cancel it before retrying.",
        )
    payload = json.loads(str(job.get("payload_json") or "{}"))
    new_job_id = sqlite_store.create_job(str(job["job_type"]), payload)
    return {"retried": True, "old_job_id": job_id, "job_id": new_job_id}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: int) -> dict[str, Any]:
    """Permanently delete a finished, failed, or queued job card from the jobs log."""
    job = sqlite_store.query_one("SELECT id FROM jobs WHERE id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    sqlite_store.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    job_events.notify()
    return {"deleted": True, "job_id": job_id}


@app.post("/api/jobs/clear")
def clear_jobs(include_queued: bool = True) -> dict[str, Any]:
    if include_queued:
        sqlite_store.execute("DELETE FROM jobs WHERE status IN ('completed', 'failed', 'queued')")
    else:
        sqlite_store.execute("DELETE FROM jobs WHERE status IN ('completed', 'failed')")
    job_events.notify()
    return {"cleared": True}


@app.get("/api/voices")
def get_voice_profiles() -> dict[str, Any]:
    return list_voice_profiles()


@app.post("/api/voices/design")
def create_designed_voice(req: DesignVoiceRequest) -> dict[str, Any]:
    try:
        profile = design_voice_from_style(
            display_name=req.display_name,
            style_description=req.style_description,
            source_url=req.source_url,
            gender=req.gender,
            language_code=req.language_code,
            set_active=req.set_active,
        )
        return {"profile": profile}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/voices/replicate")
def create_replicated_voice(req: ReplicateVoiceRequest) -> dict[str, Any]:
    try:
        profile = replicate_own_voice(
            display_name=req.display_name,
            source_audio_b64=req.source_audio_b64,
            source_mime=req.source_mime,
            consent_audio_b64=req.consent_audio_b64,
            consent_mime=req.consent_mime,
            language_code=req.language_code,
            set_active=req.set_active,
        )
        return {"profile": profile}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/voices/remix")
def create_remixed_voice(req: RemixVoiceRequest) -> dict[str, Any]:
    from agent.voice_stylist import remix_existing_voice

    try:
        profile = remix_existing_voice(
            base_voice_id=req.base_voice_id,
            display_name=req.display_name,
            instructions=req.instructions,
            gender=req.gender,
            language_code=req.language_code,
            set_active=req.set_active,
        )
        return {"profile": profile}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/voices/audition")
def audition_voice(req: VoiceAuditionRequest) -> dict[str, Any]:
    from agent.voice_stylist import audition_voice_sample

    try:
        return audition_voice_sample(
            text=req.text,
            voice_id=req.voice_id,
            voice_realism_tier=req.voice_realism_tier,
            language=req.language,
            emotion=req.emotion,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/voices/reference-sample")
async def upload_voice_reference_sample(file: Annotated[UploadFile, File(...)]) -> dict[str, Any]:
    """Upload a 5-20s clean Bangla speech sample for local zero-shot voice cloning."""
    from engine.local_bangla_cloner import save_custom_reference_wav

    data = await file.read()
    if len(data) < 2000 or len(data) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio clip must be between 2 KB and 25 MB.")
    voices_dir = settings.out_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "ref.wav").suffix.lower() or ".wav"
    tmp_src = voices_dir / f"_raw_ref_upload{ext}"
    tmp_src.write_bytes(data)
    try:
        dest = save_custom_reference_wav(tmp_src)
        return {"ok": True, "reference_wav": str(dest)}
    finally:
        tmp_src.unlink(missing_ok=True)


@app.post("/api/voices/{voice_id}/activate")
def set_active_voice(voice_id: str) -> dict[str, Any]:
    return activate_voice_profile(voice_id)


@app.delete("/api/voices/{voice_id}")
def remove_voice_profile(voice_id: str) -> dict[str, Any]:
    return delete_voice_profile(voice_id)


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return get_effective_settings(mask_secrets=True, store=sqlite_store)


@app.put("/api/settings")
def update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
    for key, val in req.updates.items():
        # Skip masked placeholder values so existing secrets aren't overwritten with bullets
        if key in SECRET_KEYS and ("••••" in val or "..." in val):
            continue
        sqlite_store.set_setting(key, val, is_secret=(key in SECRET_KEYS))
        if key in {
            "GEMINI_API_KEY",
            "GEMINI_TTS_MODEL",
            "GEMINI_TTS31_MODEL",
            "GEMINI_TTS_LIVE_MODEL",
        }:
            ai_router.clear_tts_cooldown()
    return get_effective_settings(mask_secrets=True, store=sqlite_store)


@app.delete("/api/settings/{key}")
def reset_setting(key: str) -> dict[str, Any]:
    """Delete a SQLite setting override so it falls back dynamically to .env / default."""
    sqlite_store.execute("DELETE FROM settings WHERE key = ?", (key,))
    if key in {
        "GEMINI_API_KEY",
        "GEMINI_TTS_MODEL",
        "GEMINI_TTS31_MODEL",
        "GEMINI_TTS_LIVE_MODEL",
    }:
        ai_router.clear_tts_cooldown()
    return get_effective_settings(mask_secrets=True, store=sqlite_store)
