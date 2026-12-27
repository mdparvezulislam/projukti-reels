"""End-to-end CLI pipeline runner & QC re-render entrypoint."""

from __future__ import annotations

import argparse
import json
from typing import Any, Literal

from agent.qc_agent import run_qc_for_render
from agent.ranker import rank_pending_topics
from agent.scraper import run_all_scrapers
from agent.script_gen import generate_script_for_topic
from core.db import sqlite_store, utcnow_iso
from engine.render import render_script_video
from engine.tts import synthesize_script_audio
from engine.visuals import render_scene_visuals


def _ensure_demo_topic() -> int:
    existing = sqlite_store.query_one("SELECT id FROM topics ORDER BY id DESC LIMIT 1")
    if existing:
        return int(existing["id"])
    return sqlite_store.execute(
        """
        INSERT INTO topics (source, title, url, raw_text, viral_score, copyright_risk, recommended_angle, status, created_at)
        VALUES (?, ?, ?, ?, 86.0, 10.0, ?, 'ranked', ?)
        """,
        (
            "demo_seed",
            "Apple Silicon M1 Local AI Automation with Gemini 4 & FFmpeg VideoToolbox",
            "https://projukti.local/demo/m1-ai-reels",
            "Local automation pipelines combine Ollama qwen3.5:4b, Gemini 4 Hydrogen, Playwright templates, and M1 VideoToolbox hardware acceleration to render 1080x1920 tech reels in under a minute.",
            "Show how an 8GB Mac Mini M1 runs a full automated Bangla tech reel pipeline locally.",
            utcnow_iso(),
        ),
    )


def produce_full_reel(
    topic_id: int | None = None,
    language: Literal["bn", "en"] = "bn",
    tts_provider: Literal["auto", "edge", "gemini"] | None = None,
    voice: str | None = None,
    visual_style: Literal[
        "threejs_3d",
        "vox_editorial",
        "explainer_clone",
        "blueprint_workbench",
        "deep_dive_long",
        "geo_map_story",
        "protocol_blueprint",
        "tier_compare",
        "cinematic_cards",
    ]
    | None = None,
    auto_fix_retries: int = 1,
) -> dict[str, Any]:
    """Execute Script -> TTS -> Visuals -> FFmpeg Render -> QC (+ auto-fix retry)."""
    script_info = generate_script_for_topic(
        topic_id=topic_id, language=language, visual_style=visual_style
    )
    script_id = int(script_info["script_id"])
    tts_res = synthesize_script_audio(script_id, tts_provider=tts_provider, voice_override=voice)
    vis_res = render_scene_visuals(script_id)
    render_res = render_script_video(script_id)
    qc_res = run_qc_for_render(int(render_res["render_id"]))

    attempts = 0
    while not qc_res["qc_passed"] and attempts < auto_fix_retries:
        attempts += 1
        render_res = render_script_video(script_id, font_scale=0.90, margin_v=405)
        qc_res = run_qc_for_render(int(render_res["render_id"]))

    return {
        "script": script_info,
        "tts_scenes": len(tts_res),
        "visuals_rendered": len(vis_res),
        "render": render_res,
        "qc": qc_res,
    }


def auto_produce_latest_reel(
    language: Literal["bn", "en"] = "bn",
    tts_provider: Literal["auto", "edge", "gemini"] | None = None,
    voice: str | None = None,
    visual_style: Literal["explainer_clone", "blueprint_workbench", "cinematic_cards"] | None = None,
    scrape_fresh: bool = True,
    include_youtube: bool = True,
    auto_fix_retries: int = 1,
) -> dict[str, Any]:
    """One-shot automation: scrape fresh viral feeds -> rank gadgets/AI news -> enrich -> 40-80s reel."""
    scrape_res: dict[str, Any] = {}
    ranked_count = 0
    if scrape_fresh:
        scrape_res = run_all_scrapers(include_youtube=include_youtube)
        ranked = rank_pending_topics(limit=50)
        ranked_count = len(ranked)
    produced = produce_full_reel(
        topic_id=None,
        language=language,
        tts_provider=tts_provider,
        voice=voice,
        visual_style=visual_style,
        auto_fix_retries=auto_fix_retries,
    )
    return {
        "scrape": scrape_res,
        "ranked_count": ranked_count,
        "produce": produced,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Projukti Reels Pipeline CLI")
    parser.add_argument("--auto", action="store_true", help="Full auto: scrape, rank, enrich, and produce 40-80s reel")
    parser.add_argument("--scrape", action="store_true", help="Run RSS/GitHub/YT scrapers")
    parser.add_argument("--rank", action="store_true", help="Rank pending topics")
    parser.add_argument("--produce", action="store_true", help="Produce full reel end-to-end")
    parser.add_argument("--demo-seed", action="store_true", help="Seed a demo topic if DB is empty")
    parser.add_argument("--topic-id", type=int, default=None)
    parser.add_argument("--language", choices=["bn", "en"], default="bn")
    parser.add_argument(
        "--style",
        choices=[
            "threejs_3d",
            "vox_editorial",
            "explainer_clone",
            "blueprint_workbench",
            "deep_dive_long",
            "geo_map_story",
            "protocol_blueprint",
            "tier_compare",
            "cinematic_cards",
        ],
        default=None,
    )
    parser.add_argument("--rerender-script", type=int, default=None)
    parser.add_argument("--font-scale", type=float, default=1.0)
    parser.add_argument("--margin-v", type=int, default=380)
    args = parser.parse_args()

    out: dict[str, Any] = {}
    if args.auto:
        out["auto_produce"] = auto_produce_latest_reel(
            language=args.language,
            visual_style=args.style,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    if args.scrape:
        out["scrape"] = run_all_scrapers(include_youtube=True)
    if args.demo_seed:
        demo_id = _ensure_demo_topic()
        out["demo_topic_id"] = demo_id
        if args.topic_id is None:
            args.topic_id = demo_id
    if args.rank:
        out["rank"] = rank_pending_topics()
    if args.rerender_script is not None:
        r = render_script_video(
            args.rerender_script, font_scale=args.font_scale, margin_v=args.margin_v
        )
        q = run_qc_for_render(int(r["render_id"]))
        out["rerender"] = {"render": r, "qc": q}
    elif args.produce:
        out["produce"] = produce_full_reel(
            topic_id=args.topic_id, language=args.language, visual_style=args.style
        )

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
