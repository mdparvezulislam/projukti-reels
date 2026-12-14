"""FastAPI backend server for Projukti Reels Studio."""

from __future__ import annotations

import concurrent.futures
import json
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from agent.publisher import publish_render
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
    move_script_scene,
)
from agent.voice_stylist import (
    activate_voice_profile,
    delete_voice_profile,
    design_voice_from_style,
    list_voice_profiles,
    replicate_own_voice,
)
from api.worker import worker
from core.ai_router import ai_router
from core.config import settings
from core.db import analytics_db, sqlite_store, utcnow_iso
from core.models import (
    AddSceneRequest,
    AutoPerfectRequest,
    CustomScriptRequest,
    DesignVoiceRequest,
    ExpandBriefRequest,
    GeneratePipelineRequest,
    MoveSceneRequest,
    PublishTriggerRequest,
    RenderStartRequest,
    ReplicateVoiceRequest,
    SceneRewriteRequest,
    SceneUpdateRequest,
    SettingsUpdateRequest,
    SynthesizeVoicesRequest,
)
from engine.tts import synthesize_scene_audio, synthesize_script_audio
from engine.visuals import render_scene_visuals

SECRET_KEYS = {
    "GEMINI_API_KEY",
    "PEXELS_API_KEY",
    "YOUTUBE_REFRESH_TOKEN",
    "META_PAGE_ACCESS_TOKEN",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    sqlite_store.init_schema()
    analytics_db.init_schema()
    worker.start()
    yield
    await worker.stop()


app = FastAPI(title="Projukti Reels Studio API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "gemini_configured": ai_router.has_gemini(),
        "ollama": ai_router.ollama_status(),
        "analytics": analytics_db.corpus_stats(),
        "counts": {
            "topics": sqlite_store.query_one("SELECT COUNT(*) AS c FROM topics")["c"],
            "scripts": sqlite_store.query_one("SELECT COUNT(*) AS c FROM scripts")["c"],
            "renders": sqlite_store.query_one("SELECT COUNT(*) AS c FROM renders")["c"],
            "publications": sqlite_store.query_one("SELECT COUNT(*) AS c FROM publications")["c"],
            "queued_jobs": sqlite_store.query_one("SELECT COUNT(*) AS c FROM jobs WHERE status IN ('queued','running')")["c"],
        },
    }


@app.get("/api/topics")
def list_topics(limit: int = 50) -> list[dict[str, Any]]:
    return sqlite_store.query_all(
        "SELECT * FROM topics ORDER BY (viral_score - copyright_risk) DESC, id DESC LIMIT ?",
        (limit,),
    )


@app.post("/api/topics/scrape")
def trigger_scrape(sync: bool = False) -> dict[str, Any]:
    if sync:
        res = run_all_scrapers(include_youtube=True)
        ranked = rank_pending_topics(limit=15)
        return {"mode": "sync", "scrape": res, "ranked_count": len(ranked)}
    job_id = sqlite_store.create_job("scrape_and_rank", {"include_youtube": True, "limit": 15})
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
            topic_id=req.topic_id, language=req.language, genre=req.genre
        )
    job_id = sqlite_store.create_job("generate_script", req.model_dump())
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
    prov = tts_provider if tts_provider in {"auto", "edge", "gemini", "piper"} else None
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
        r.get("provider_used") in {"piper_local", "google_tts", "edge_fallback"} for r in res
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
    return sqlite_store.query_all(
        """
        SELECT r.*, s.title AS script_title, s.language AS language
        FROM renders r
        JOIN scripts s ON r.script_id = s.id
        ORDER BY r.id DESC
        LIMIT ?
        """,
        (limit,),
    )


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
    if remaining and int(remaining["c"]) == 0:
        _safe_rmtree(settings.out_dir / "renders" / f"script_{script_id}")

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
        SELECT p.*, r.final_mp4, s.title AS script_title
        FROM publications p
        JOIN renders r ON p.render_id = r.id
        JOIN scripts s ON r.script_id = s.id
        ORDER BY p.id DESC
        LIMIT ?
        """,
        (limit,),
    )


@app.post("/api/publish")
def trigger_publish(req: PublishTriggerRequest) -> dict[str, Any]:
    try:
        res = publish_render(
            render_id=req.render_id,
            platforms=req.platforms,
            mode=req.mode,
            scheduled_for=req.scheduled_for,
            title_override=req.title_override,
            description_override=req.description_override,
        )
        return {"results": res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/analytics")
def get_analytics() -> dict[str, Any]:
    return {
        "corpus": analytics_db.corpus_stats(),
        "top_hooks": analytics_db.top_hook_candidates(limit=30),
    }


@app.get("/api/jobs")
def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    return sqlite_store.query_all("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int) -> dict[str, Any]:
    job = sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: int) -> dict[str, Any]:
    sqlite_store.execute(
        "UPDATE jobs SET status = 'failed', logs = logs || '\nCancelled by user', updated_at = ? WHERE id = ? AND status IN ('queued', 'running')",
        (utcnow_iso(), job_id),
    )
    return {"cancelled": True, "job_id": job_id}


@app.post("/api/jobs/clear")
def clear_jobs(include_queued: bool = True) -> dict[str, Any]:
    if include_queued:
        sqlite_store.execute("DELETE FROM jobs WHERE status IN ('completed', 'failed', 'queued')")
    else:
        sqlite_store.execute("DELETE FROM jobs WHERE status IN ('completed', 'failed')")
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


@app.post("/api/voices/{voice_id}/activate")
def set_active_voice(voice_id: str) -> dict[str, Any]:
    return activate_voice_profile(voice_id)


@app.delete("/api/voices/{voice_id}")
def remove_voice_profile(voice_id: str) -> dict[str, Any]:
    return delete_voice_profile(voice_id)


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return sqlite_store.get_all_settings(mask_secrets=True)


@app.put("/api/settings")
def update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
    for key, val in req.updates.items():
        # Skip masked placeholder values so existing secrets aren't overwritten with bullets
        if key in SECRET_KEYS and ("••••" in val or "..." in val):
            continue
        sqlite_store.set_setting(key, val, is_secret=(key in SECRET_KEYS))
        if key in {"GEMINI_API_KEY", "GEMINI_TTS_MODEL"}:
            ai_router.clear_tts_cooldown()
    return sqlite_store.get_all_settings(mask_secrets=True)
