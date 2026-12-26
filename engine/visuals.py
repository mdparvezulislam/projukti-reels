"""Playwright animated HTML5-to-WebM & PNG renderer + genre-aware motion templates."""

from __future__ import annotations

import base64
import concurrent.futures
import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

from agent.scene_director import (
    build_blueprint_cue_timeline,
    build_deep_dive_cue_timeline,
    build_explainer_cue_timeline,
    direct_blueprint_workbench_scenes,
    direct_deep_dive_long_scenes,
    direct_explainer_clone_scenes,
    direct_geo_map_scenes,
    direct_protocol_scenes,
    direct_script_scenes,
    direct_tier_compare_scenes,
    extract_speech_mouth_frames,
)
from core.ai_router import heavy_stage_lock
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from core.runtime import get_runtime_setting
from core.shop import get_default_cta_keyword, get_shop_name, get_studio_name
from engine.captions import _align_words_energy_aware
from engine.stock import _cinematic_studio_backdrop, fetch_scene_broll_pack, recent_used_asset_urls
from engine.three_director import direct_threejs_scenes
from engine.three_renderer import launch_metal_browser, render_three_scene_to_mp4
from engine.vox_director import direct_vox_editorial_scenes, extract_clip_photo_uri

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def _resolve_fonts() -> dict[str, str]:
    fonts_dir = settings.assets_dir / "fonts"
    candidates = {
        "display": [
            fonts_dir / "AnekBangla-Variable.ttf",
            fonts_dir / "HindSiliguri-Bold.ttf",
            fonts_dir / "NotoSansBengali-Bold.ttf",
        ],
        "bengali": [
            fonts_dir / "HindSiliguri-Bold.ttf",
            fonts_dir / "NotoSansBengali-Bold.ttf",
            Path("/System/Library/Fonts/Supplemental/Bangla MN.ttc"),
        ],
        "inter": [fonts_dir / "Inter-Variable.ttf"],
        "mono": [fonts_dir / "JetBrainsMono-Medium.ttf"],
    }
    resolved: dict[str, str] = {}
    for key, paths in candidates.items():
        resolved[key] = ""
        for p in paths:
            if p.exists() and p.stat().st_size > 10_000:
                resolved[key] = str(p)
                break
    return resolved


def _file_to_data_uri(img_path: Path) -> str:
    if not img_path.exists():
        return ""
    mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
    b64 = base64.b64encode(img_path.read_bytes()).decode("utf-8")
    return f"data:{mime};base64,{b64}"


def render_scene_visuals(
    script_id: int,
    scene_id: int | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
    video_realism_tier: str | None = None,
) -> list[dict[str, Any]]:
    """Render animated 1080x1920 WebM scenes + PNG previews via Playwright."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")

    all_scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    if not all_scenes:
        raise ValueError(f"No scenes found for script {script_id}")
    total_scenes = len(all_scenes)
    scenes = [s for s in all_scenes if scene_id is None or int(s["id"]) == scene_id]
    if not scenes:
        raise ValueError(f"Scene {scene_id} not found for script {script_id}")

    genre = str(script.get("genre") or "tech")
    clean_cinema = str(script.get("source_mode") or "") == "pro_video_edit"
    visual_style = str(
        script.get("visual_style")
        or get_runtime_setting("DEFAULT_VISUAL_STYLE", settings.default_visual_style)
        or settings.default_visual_style
    )
    is_explainer_clone = visual_style == "explainer_clone" and not clean_cinema and (
        TEMPLATES_DIR / "explainer_stage.html"
    ).exists()
    is_blueprint_workbench = visual_style == "blueprint_workbench" and not clean_cinema and (
        TEMPLATES_DIR / "blueprint_stage.html"
    ).exists()
    is_deep_dive_long = visual_style == "deep_dive_long" and not clean_cinema and (
        TEMPLATES_DIR / "deep_dive_stage.html"
    ).exists()
    is_geo_map_story = visual_style == "geo_map_story" and not clean_cinema and (
        TEMPLATES_DIR / "geo_map_stage.html"
    ).exists()
    is_protocol_blueprint = visual_style == "protocol_blueprint" and not clean_cinema and (
        TEMPLATES_DIR / "protocol_stage.html"
    ).exists()
    is_tier_compare = visual_style == "tier_compare" and not clean_cinema and (
        TEMPLATES_DIR / "tier_compare_stage.html"
    ).exists()
    is_vox_editorial = visual_style == "vox_editorial" and not clean_cinema and (
        TEMPLATES_DIR / "vox_editorial_stage.html"
    ).exists()
    is_threejs_3d = visual_style == "threejs_3d" and not clean_cinema and (
        TEMPLATES_DIR / "three_stage.html"
    ).exists()
    effective_realism_tier = (
        video_realism_tier
        or get_runtime_setting("VIDEO_REALISM_TIER", settings.video_realism_tier)
        or "hybrid_cinema_hook"
    ).strip()
    climax_order = max(2, (total_scenes + 1) // 2) if total_scenes >= 3 else 1
    product_ctx: dict[str, Any] | None = None
    if script.get("product_id"):
        prod = sqlite_store.query_one(
            "SELECT * FROM products WHERE id = ?", (int(script["product_id"]),)
        )
        if prod:
            prod_img_uri = ""
            if prod.get("image_path"):
                prod_img_uri = _file_to_data_uri(Path(str(prod["image_path"])))
            product_ctx = {
                "name": prod.get("name") or "",
                "regular_price": prod.get("regular_price") or "",
                "offer_price": prod.get("offer_price") or "",
                "currency": prod.get("currency") or "BDT",
                "benefits": json.loads(prod.get("benefits_json") or "[]"),
                "cta_keyword": prod.get("cta_keyword") or get_default_cta_keyword() or "DAM",
                "brand_name": prod.get("brand_name") or get_shop_name(),
                "image_uri": prod_img_uri,
            }

    out_dir = settings.out_dir / "visuals" / f"script_{script_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    stock_dir = settings.assets_dir / "stock" / f"script_{script_id}"
    stock_dir.mkdir(parents=True, exist_ok=True)

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    from markupsafe import Markup

    from engine.captions import highlight_inline_keywords_html

    def _hl_kw_filter(val: Any) -> Markup:
        return Markup(highlight_inline_keywords_html(str(val or ""), is_bilingual_bn=(str(script.get("language") or "bn") == "bn")))

    env.filters["highlight_keywords"] = _hl_kw_filter
    fonts = _resolve_fonts()
    studio_name = get_studio_name()
    art_plan = direct_script_scenes(all_scenes, str(script.get("title") or ""), genre=genre)
    explainer_plan: dict[int, dict[str, Any]] = {}
    blueprint_plan: dict[int, dict[str, Any]] = {}
    deep_dive_plan: dict[int, dict[str, Any]] = {}
    geo_map_plan: dict[int, dict[str, Any]] = {}
    protocol_plan: dict[int, dict[str, Any]] = {}
    tier_compare_plan: dict[int, dict[str, Any]] = {}
    vox_plan: dict[int, dict[str, Any]] = {}
    three_plan: dict[int, dict[str, Any]] = {}
    if is_threejs_3d:
        topic_cat = ""
        if script.get("topic_id"):
            t_row = sqlite_store.query_one("SELECT category FROM topics WHERE id = ?", (int(script["topic_id"]),))
            topic_cat = str((t_row or {}).get("category") or "")
        dyn_mode_raw = str(get_runtime_setting("THREE_DIRECTOR_MODE", "auto") or "auto").strip().lower()
        dyn_mode = dyn_mode_raw if dyn_mode_raw in {"auto", "ollama", "gemini", "off"} else "auto"
        three_plan = direct_threejs_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
            category=topic_cat,
            studio_name=studio_name,
            issue_no=script_id,
            photo_cache_dir=stock_dir / "three_photos",
            fetch_photos=True,
            dynamic_art_mode=dyn_mode,  # type: ignore[arg-type]
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in three_plan:
                compact = {k: v for k, v in three_plan[ono].items() if k not in {"photo_uri", "rich_svg"}}
                sqlite_store.execute(
                    "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                    (json.dumps(compact, ensure_ascii=False), int(s_row["id"])),
                )
    elif is_vox_editorial:
        vox_plan = direct_vox_editorial_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
            studio_name=studio_name,
            issue_no=script_id,
            photo_cache_dir=stock_dir / "vox_clips",
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in vox_plan:
                compact = {k: v for k, v in vox_plan[ono].items() if k != "photo_uri"}
                sqlite_store.execute(
                    "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                    (json.dumps(compact, ensure_ascii=False), int(s_row["id"])),
                )
    elif is_tier_compare:
        tier_compare_plan = direct_tier_compare_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
            fetch_photos=True,
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in tier_compare_plan:
                compact = {
                    k: v for k, v in tier_compare_plan[ono].items() if k not in {"items", "cta_icon_uri"}
                }
                sqlite_store.execute(
                    "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                    (json.dumps(compact, ensure_ascii=False), int(s_row["id"])),
                )
    elif is_protocol_blueprint:
        protocol_plan = direct_protocol_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in protocol_plan:
                sqlite_store.execute(
                    "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                    (json.dumps(protocol_plan[ono], ensure_ascii=False), int(s_row["id"])),
                )
    elif is_geo_map_story:
        geo_map_plan = direct_geo_map_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in geo_map_plan:
                compact = {k: v for k, v in geo_map_plan[ono].items() if k != "atlas_json"}
                sqlite_store.execute(
                    "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                    (json.dumps(compact, ensure_ascii=False), int(s_row["id"])),
                )
    elif is_deep_dive_long:
        deep_dive_plan = direct_deep_dive_long_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in deep_dive_plan:
                ap = Path(str(s_row["audio_path"])) if s_row.get("audio_path") else None
                sc_dur = float(s_row.get("duration_sec") or 9.0)
                w_ev = _align_words_energy_aware(str(s_row.get("narration_text") or ""), ap, sc_dur)
                deep_dive_plan[ono]["sub_cues"] = build_deep_dive_cue_timeline(
                    scene_dur=sc_dur,
                    stage_payload=deep_dive_plan[ono],
                    word_events=w_ev,
                )
                if deep_dive_plan[ono].get("icon_timeline"):
                    from engine.sync_timeline import resync_icon_timeline_with_audio

                    deep_dive_plan[ono]["icon_timeline"] = resync_icon_timeline_with_audio(
                        deep_dive_plan[ono]["icon_timeline"],
                        str(s_row.get("narration_text") or ""),
                        ap,
                        sc_dur,
                    )
                sqlite_store.execute(
                    "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                    (json.dumps(deep_dive_plan[ono], ensure_ascii=False), int(s_row["id"])),
                )
    elif is_blueprint_workbench:
        blueprint_plan = direct_blueprint_workbench_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in blueprint_plan:
                ap = Path(str(s_row["audio_path"])) if s_row.get("audio_path") else None
                sc_dur = float(s_row.get("duration_sec") or 5.5)
                w_ev = _align_words_energy_aware(str(s_row.get("narration_text") or ""), ap, sc_dur)
                blueprint_plan[ono]["sub_cues"] = build_blueprint_cue_timeline(
                    scene_dur=sc_dur,
                    stage_payload=blueprint_plan[ono],
                    word_events=w_ev,
                )
                compact = {k: v for k, v in blueprint_plan[ono].items() if k != "emblem_svg"}
                sqlite_store.execute(
                    "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                    (json.dumps(compact, ensure_ascii=False), int(s_row["id"])),
                )
    elif is_explainer_clone:
        explainer_plan = direct_explainer_clone_scenes(
            all_scenes,
            str(script.get("title") or ""),
            genre=genre,
            language=str(script.get("language") or "bn"),
        )
        for s_row in all_scenes:
            ono = int(s_row["order_no"])
            if ono in explainer_plan:
                ap = Path(str(s_row["audio_path"])) if s_row.get("audio_path") else None
                sc_dur = float(s_row.get("duration_sec") or 5.5)
                w_ev = _align_words_energy_aware(str(s_row.get("narration_text") or ""), ap, sc_dur)
                explainer_plan[ono]["mouth_frames"] = extract_speech_mouth_frames(ap, sc_dur, fps=12)
                explainer_plan[ono]["sub_cues"] = build_explainer_cue_timeline(
                    scene_dur=sc_dur,
                    narration_text=str(s_row.get("narration_text") or ""),
                    stage_payload=explainer_plan[ono],
                    language=str(script.get("language") or "bn"),
                    word_events=w_ev,
                )
                if explainer_plan[ono].get("icon_timeline"):
                    from engine.sync_timeline import resync_icon_timeline_with_audio

                    explainer_plan[ono]["icon_timeline"] = resync_icon_timeline_with_audio(
                        explainer_plan[ono]["icon_timeline"],
                        str(s_row.get("narration_text") or ""),
                        ap,
                        sc_dur,
                    )
                # Persist compact stage metadata + synced sub_cues (without huge inline SVG)
                if not s_row.get("stage_data_json") or s_row.get("stage_data_json") == "{}":
                    compact = {k: v for k, v in explainer_plan[ono].items() if k != "emblem_svg"}
                    sqlite_store.execute(
                        "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                        (json.dumps(compact, ensure_ascii=False), int(s_row["id"])),
                    )
                else:
                    try:
                        existing_st = json.loads(str(s_row["stage_data_json"]))
                        if isinstance(existing_st, dict):
                            for fld in (
                                "stage_mode",
                                "kicker_label",
                                "compare_variant",
                                "layout_variant",
                                "compare_left_label",
                                "compare_right_label",
                                "hero_emoji",
                                "alt_emoji",
                                "hero_emoji_gif",
                                "alt_emoji_gif",
                                "vfx_preset",
                                "host_mood",
                                "show_host_pip",
                                "host_side",
                                "transition_fx",
                                "punch_zoom",
                                "sub_cues",
                                "icons_3d",
                                "icon_timeline",
                                "cue_overlays",
                            ):
                                if fld in explainer_plan[ono]:
                                    existing_st[fld] = explainer_plan[ono][fld]
                            sqlite_store.execute(
                                "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                                (json.dumps(existing_st, ensure_ascii=False), int(s_row["id"])),
                            )
                    except Exception:
                        pass
    poster_bg_uri = (
        str(product_ctx["image_uri"]) if product_ctx and product_ctx.get("image_uri") else ""
    )
    rendered: list[dict[str, Any]] = []
    used_broll_urls: set[str] = recent_used_asset_urls(150)

    # Pre-fetch real stock/AI photography concurrently across scenes before opening Chromium
    broll_specs: list[tuple[int, dict[str, Any], int, bool]] = []
    for scene in scenes:
        ono = int(scene["order_no"])
        src_c = str(scene.get("source_clip_path") or "").strip()
        if src_c and Path(src_c).exists():
            continue
        if is_blueprint_workbench and ono in blueprint_plan:
            continue
        if is_geo_map_story and ono in geo_map_plan:
            continue
        if is_protocol_blueprint and ono in protocol_plan:
            continue
        if is_tier_compare and ono in tier_compare_plan:
            continue
        if is_threejs_3d and ono in three_plan:
            continue
        if is_vox_editorial and ono in vox_plan:
            # Reuse existing real stock clip if already cached on disk; otherwise fetch fresh HD B-roll
            existing_vis = str(scene.get("visual_path") or "").strip()
            has_real_stock = bool(
                existing_vis
                and Path(existing_vis).exists()
                and Path(existing_vis).suffix.lower() in {".mp4", ".mov"}
                and "/out/visuals/" not in existing_vis
            )
            if vox_plan[ono]["is_cinema"] or (not vox_plan[ono].get("photo_uri") and not has_real_stock):
                if not has_real_stock:
                    broll_specs.append((ono, scene, 1, False))
            continue
        if is_deep_dive_long and ono in deep_dive_plan:
            vq = str(deep_dive_plan[ono].get("visual_query") or "").strip()
            sc_copy = dict(scene)
            if vq:
                sc_copy["visual_prompt"] = vq
            broll_specs.append((ono, sc_copy, 1, False))
            continue
        if is_explainer_clone and ono in explainer_plan:
            # ALWAYS fetch real live video / multi-angle B-roll for every explainer scene (zero blank gradient-only slides)
            wants_bg = True
            if wants_bg:
                omni_ok = (
                    effective_realism_tier == "full_omni_ai"
                    and (ono == 1 or int(scene.get("use_broll") or 0) == 1 or ono == climax_order)
                ) or (effective_realism_tier == "hybrid_cinema_hook" and ono in {1, climax_order})
                broll_specs.append((ono, scene, 2, omni_ok))
        elif (
            int(scene.get("use_broll") or 0) == 1
            or ono == 1
            or (
                effective_realism_tier in {"hybrid_cinema_hook", "full_omni_ai"}
                and scene.get("template_type") != "cta_outro_card"
            )
        ):
            omni_ok = (
                effective_realism_tier == "full_omni_ai"
                and (ono == 1 or int(scene.get("use_broll") or 0) == 1 or ono == climax_order)
            ) or (effective_realism_tier == "hybrid_cinema_hook" and ono in {1, climax_order})
            broll_specs.append((ono, scene, 2 if ono == 1 else 3, omni_ok))

    prefetched_packs: dict[int, list[dict[str, Any]]] = {}
    if broll_specs:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(broll_specs))) as pool:
            futs = {
                pool.submit(
                    fetch_scene_broll_pack,
                    sc,
                    count=cnt,
                    palette=art_plan[ono]["palette"] if art_plan.get(ono) else None,
                    exclude_urls=used_broll_urls,
                    allow_omni=omni_flag,
                    realism_tier=effective_realism_tier,
                ): ono
                for ono, sc, cnt, omni_flag in broll_specs
            }
            for fut in concurrent.futures.as_completed(futs):
                ono = futs[fut]
                try:
                    prefetched_packs[ono] = fut.result()
                except Exception:
                    prefetched_packs[ono] = []

    with heavy_stage_lock:
        with sync_playwright() as p:
            browser = launch_metal_browser(p) if is_threejs_3d else p.chromium.launch(headless=True)
            hud_page = None
            try:
                for idx_s, scene in enumerate(scenes, start=1):
                    order_no = int(scene["order_no"])
                    raw_tpl = str(scene["template_type"] or "news_headline_card")
                    # Never render ecommerce product/promo layouts when script has no linked product
                    if not product_ctx and raw_tpl in {
                        "product_showcase_card",
                        "viral_hook_banner",
                        "viral_hook_pill",
                    }:
                        raw_tpl = "hook_title_card" if order_no == 1 else "news_headline_card"
                    template_name = f"{raw_tpl}.html"
                    if not (TEMPLATES_DIR / template_name).exists():
                        template_name = "news_headline_card.html"

                    broll_uris: list[str] = []
                    broll_video_path = ""
                    transparent_hud = False
                    source_clip = str(scene.get("source_clip_path") or "").strip()
                    art = art_plan.get(order_no)

                    # In pro_video_edit clean cinema mode, body scenes keep pure unobstructed footage
                    if (
                        clean_cinema
                        and order_no > 1
                        and scene.get("template_type") != "cta_outro_card"
                        and source_clip
                        and Path(source_clip).exists()
                    ):
                        stale_png = out_dir / f"scene_{order_no:02d}.png"
                        if stale_png.exists():
                            stale_png.unlink(missing_ok=True)
                        sqlite_store.execute(
                            "UPDATE scenes SET visual_path = ? WHERE id = ?",
                            (source_clip, int(scene["id"])),
                        )
                        sqlite_store.execute(
                            """
                            INSERT INTO assets (scene_id, asset_type, path, license_type, source_url, copyright_safe, created_at)
                            VALUES (?, ?, ?, 'original_template', ?, 1, ?)
                            """,
                            (
                                int(scene["id"]),
                                "rendered_video",
                                source_clip,
                                "local_pro_clip",
                                utcnow_iso(),
                            ),
                        )
                        rendered.append(
                            {
                                "scene_id": int(scene["id"]),
                                "order_no": order_no,
                                "visual_path": source_clip,
                            }
                        )
                        if progress_cb:
                            progress_cb(idx_s, len(scenes), f"Visuals {idx_s}/{len(scenes)}")
                        continue

                    if source_clip and Path(source_clip).exists():
                        broll_video_path = source_clip
                        transparent_hud = True
                    elif is_deep_dive_long and order_no in deep_dive_plan:
                        template_name = "deep_dive_stage.html"
                        pack = prefetched_packs.get(order_no) or []
                        for b in pack:
                            if b["kind"] == "video" and not broll_video_path:
                                broll_video_path = b["path"]
                                transparent_hud = True
                            elif b["kind"] == "image":
                                uri = _file_to_data_uri(Path(b["path"]))
                                if uri:
                                    broll_uris.append(uri)
                    elif is_blueprint_workbench and order_no in blueprint_plan:
                        template_name = "blueprint_stage.html"
                    elif is_geo_map_story and order_no in geo_map_plan:
                        template_name = "geo_map_stage.html"
                    elif is_protocol_blueprint and order_no in protocol_plan:
                        template_name = "protocol_stage.html"
                    elif is_threejs_3d and order_no in three_plan:
                        t_mode = str(three_plan[order_no].get("visual_mode") or "threejs_hero_world")
                        if t_mode != "threejs_hero_world" and (TEMPLATES_DIR / "cinema_dynamic_stage.html").exists():
                            template_name = "cinema_dynamic_stage.html"
                        else:
                            template_name = "three_stage.html"
                        transparent_hud = False
                    elif is_vox_editorial and order_no in vox_plan:
                        template_name = "vox_editorial_stage.html"
                        existing_vis = str(scene.get("visual_path") or "").strip()
                        cached_mp4 = (
                            existing_vis
                            if (
                                existing_vis
                                and Path(existing_vis).exists()
                                and Path(existing_vis).suffix.lower() in {".mp4", ".mov"}
                                and "/out/visuals/" not in existing_vis
                            )
                            else ""
                        )
                        pack = prefetched_packs.get(order_no) or []
                        for b in pack:
                            if b["kind"] == "video" and not broll_video_path:
                                broll_video_path = b["path"]
                            elif b["kind"] == "image":
                                uri = _file_to_data_uri(Path(b["path"]))
                                if uri:
                                    broll_uris.append(uri)
                        if not broll_video_path and cached_mp4:
                            broll_video_path = cached_mp4
                        if vox_plan[order_no]["is_cinema"]:
                            if broll_video_path:
                                transparent_hud = True
                        else:
                            # Ensure taped photo clipping always gets a real frame extracted from stock video/photo
                            if not vox_plan[order_no].get("photo_uri"):
                                if broll_video_path:
                                    vox_plan[order_no]["photo_uri"] = extract_clip_photo_uri(
                                        broll_video_path,
                                        stock_dir / "vox_clips",
                                        tag=f"s{order_no:02d}",
                                        seek_sec=0.65 + (order_no % 3) * 0.65,
                                    )
                                elif broll_uris:
                                    vox_plan[order_no]["photo_uri"] = broll_uris[0]
                            transparent_hud = False
                    elif is_tier_compare and order_no in tier_compare_plan:
                        template_name = "tier_compare_stage.html"
                    elif is_explainer_clone and order_no in explainer_plan:
                        template_name = "explainer_stage.html"
                        allow_omni_scene = (
                            effective_realism_tier == "full_omni_ai"
                            and (order_no == 1 or int(scene.get("use_broll") or 0) == 1 or order_no == climax_order)
                        ) or (
                            effective_realism_tier == "hybrid_cinema_hook"
                            and order_no in {1, climax_order}
                        )
                        wants_real_backdrop = True
                        if wants_real_backdrop:
                            pack = prefetched_packs.get(order_no)
                            if pack is None:
                                pack = fetch_scene_broll_pack(
                                    scene,
                                    count=2,
                                    palette=art["palette"] if art else None,
                                    exclude_urls=used_broll_urls,
                                    allow_omni=allow_omni_scene,
                                    realism_tier=effective_realism_tier,
                                )
                            for b in pack:
                                if b["kind"] == "video" and not broll_video_path:
                                    broll_video_path = b["path"]
                                    transparent_hud = True
                                elif b["kind"] == "image":
                                    uri = _file_to_data_uri(Path(b["path"]))
                                    if uri:
                                        broll_uris.append(uri)
                        else:
                            for v_idx in (1, 2):
                                studio_bg = _cinematic_studio_backdrop(
                                    stock_dir / f"stage_bg_{order_no:02d}_v{v_idx}.png",
                                    seed_idx=order_no + script_id * 11 + v_idx * 23,
                                    palette=art["palette"] if art else None,
                                )
                                uri = _file_to_data_uri(studio_bg)
                                if uri:
                                    broll_uris.append(uri)
                    elif (
                        int(scene.get("use_broll") or 0) == 1
                        or order_no == 1
                        or (
                            effective_realism_tier in {"hybrid_cinema_hook", "full_omni_ai"}
                            and scene.get("template_type") != "cta_outro_card"
                        )
                    ):
                        # Hook, climax, and cinema-tier body scenes fetch Gemini Omni or Free HD Stock
                        allow_omni_scene = (
                            effective_realism_tier == "full_omni_ai"
                            and (order_no == 1 or int(scene.get("use_broll") or 0) == 1 or order_no == climax_order)
                        ) or (
                            effective_realism_tier == "hybrid_cinema_hook"
                            and order_no in {1, climax_order}
                        )
                        pack = prefetched_packs.get(order_no)
                        if pack is None:
                            pack = fetch_scene_broll_pack(
                                scene,
                                count=2 if order_no == 1 else 3,
                                palette=art["palette"] if art else None,
                                exclude_urls=used_broll_urls,
                                allow_omni=allow_omni_scene,
                                realism_tier=effective_realism_tier,
                            )
                        for b in pack:
                            if b["kind"] == "video" and not broll_video_path:
                                broll_video_path = b["path"]
                                transparent_hud = True
                            elif b["kind"] == "image":
                                uri = _file_to_data_uri(Path(b["path"]))
                                if uri:
                                    broll_uris.append(uri)
                    else:
                        for v_idx in (1, 2):
                            studio_bg = _cinematic_studio_backdrop(
                                stock_dir / f"studio_bg_{order_no:02d}_v{v_idx}.png",
                                seed_idx=order_no + script_id * 7 + v_idx * 19,
                                palette=art["palette"] if art else None,
                            )
                            uri = _file_to_data_uri(studio_bg)
                            if uri:
                                broll_uris.append(uri)

                    if broll_uris and not poster_bg_uri:
                        poster_bg_uri = broll_uris[0]

                    tpl = env.get_template(template_name)
                    project_root = Path(__file__).resolve().parent.parent
                    font_urls: dict[str, str] = {}
                    for fk, fpath in fonts.items():
                        font_urls[fk] = fpath
                        if fpath:
                            try:
                                rel = Path(fpath).resolve().relative_to(project_root).as_posix()
                                font_urls[f"{fk}_url"] = f"/{rel}"
                            except Exception:
                                font_urls[f"{fk}_url"] = f"file://{fpath}"
                        else:
                            font_urls[f"{fk}_url"] = ""
                    html = tpl.render(
                        language=script["language"],
                        genre=genre,
                        emotion=str(scene.get("emotion") or "neutral"),
                        fonts=font_urls,
                        three_url="/engine/vendor/three/three.module.min.js",
                        stage_json=json.dumps(three_plan.get(order_no) or {}, ensure_ascii=False) if is_threejs_3d else "{}",
                        order_no=order_no,
                        total_scenes=total_scenes,
                        headline=scene.get("on_screen_headline") or script["title"],
                        subtext=scene.get("on_screen_subtext") or scene["narration_text"][:130],
                        broll_image_uri=broll_uris[0] if broll_uris else "",
                        broll_image_uris=broll_uris,
                        transparent_hud=transparent_hud,
                        clean_cinema=clean_cinema,
                        product=product_ctx,
                        studio_name=studio_name,
                        art=art,
                        stage=(
                            three_plan.get(order_no)
                            if is_threejs_3d
                            else (
                                vox_plan.get(order_no)
                                if is_vox_editorial
                                else (
                                    tier_compare_plan.get(order_no)
                                    if is_tier_compare
                                    else (
                                        protocol_plan.get(order_no)
                                        if is_protocol_blueprint
                                        else (
                                            geo_map_plan.get(order_no)
                                            if is_geo_map_story
                                            else (
                                                deep_dive_plan.get(order_no)
                                                if is_deep_dive_long
                                                else (
                                                    blueprint_plan.get(order_no)
                                                    if is_blueprint_workbench
                                                    else (explainer_plan.get(order_no) if is_explainer_clone else None)
                                                )
                                            )
                                        )
                                    )
                                )
                            )
                        ),
                    )

                    html_path = out_dir / f"scene_{order_no:02d}.html"
                    png_path = out_dir / f"scene_{order_no:02d}.png"
                    webm_path = out_dir / f"scene_{order_no:02d}.webm"
                    html_path.write_text(html, encoding="utf-8")

                    if transparent_hud:
                        if hud_page is None:
                            hud_page = browser.new_page(
                                viewport={"width": 1080, "height": 1920}, device_scale_factor=1
                            )
                        hud_page.goto(f"file://{html_path}", wait_until="load")
                        hud_page.evaluate("() => document.fonts.ready")
                        stage_obj = (
                            explainer_plan.get(order_no)
                            if is_explainer_clone
                            else (deep_dive_plan.get(order_no) if is_deep_dive_long else None)
                        )
                        icon_tl = (stage_obj.get("icon_timeline") or []) if isinstance(stage_obj, dict) else []
                        if len(icon_tl) >= 2:
                            # Capture one crisp transparent PNG per spoken-word icon beat (never freeze at t=99!)
                            cue_overlays: list[dict[str, Any]] = []
                            sc_len = float(scene.get("duration_sec") or 6.0)
                            for c_idx, c_item in enumerate(icon_tl):
                                t_start = float(c_item.get("at_sec") or 0.0)
                                t_end = float(icon_tl[c_idx + 1].get("at_sec")) if (c_idx + 1 < len(icon_tl)) else (sc_len + 0.5)
                                if t_end <= t_start:
                                    continue
                                sample_t = min(sc_len + 0.1, t_start + 0.12)
                                hud_page.evaluate(
                                    f"async () => {{ "
                                    f"if (window.__stopStageClock) window.__stopStageClock(); "
                                    f"if (window.__setStageTime) window.__setStageTime({sample_t:.3f}); "
                                    f"const imgs = Array.from(document.querySelectorAll('img')); "
                                    f"await Promise.all(imgs.map(im => im.complete ? Promise.resolve() : new Promise(res => {{ im.onload = res; im.onerror = res; setTimeout(res, 600); }}))); "
                                    f"if (document.getAnimations) document.getAnimations({{ subtree: true }}).forEach(a => {{ try {{ a.finish(); }} catch {{}} }}); "
                                    f"}}"
                                )
                                hud_page.wait_for_timeout(80)
                                ov_png = out_dir / f"scene_{order_no:02d}_cue_{c_idx}.png"
                                hud_page.screenshot(path=str(ov_png), full_page=False, omit_background=True)
                                cue_overlays.append(
                                    {
                                        "path": str(ov_png),
                                        "start": round(t_start, 2),
                                        "end": round(t_end, 2),
                                        "key": str(c_item.get("key") or ""),
                                        "word": str(c_item.get("word") or ""),
                                    }
                                )
                            if cue_overlays:
                                shutil.copyfile(cue_overlays[0]["path"], png_path)
                                if isinstance(stage_obj, dict):
                                    stage_obj["cue_overlays"] = cue_overlays
                                try:
                                    fresh_row = sqlite_store.query_one("SELECT stage_data_json FROM scenes WHERE id = ?", (int(scene["id"]),))
                                    ex_st = json.loads(str((fresh_row or {}).get("stage_data_json") or "{}"))
                                    if isinstance(ex_st, dict):
                                        ex_st["cue_overlays"] = cue_overlays
                                        ex_st["icon_timeline"] = icon_tl
                                        sqlite_store.execute(
                                            "UPDATE scenes SET stage_data_json = ? WHERE id = ?",
                                            (json.dumps(ex_st, ensure_ascii=False), int(scene["id"])),
                                        )
                                except Exception:
                                    pass
                        else:
                            hud_page.evaluate("() => { if (window.__setStageTime) window.__setStageTime(99); }")
                            hud_page.wait_for_timeout(450)
                            hud_page.screenshot(path=str(png_path), full_page=False, omit_background=True)
                        # Capture tiny open-mouth host sprite so live HD video scenes show talking lip-sync
                        if is_explainer_clone and stage_obj and stage_obj.get("show_host_pip") and stage_obj.get("stage_mode") != "shield_summary":
                            try:
                                talk_png = out_dir / f"host_talk_{order_no:02d}.png"
                                dock_x = 44 if str(stage_obj.get("host_side") or "right") == "left" else 858
                                hud_page.evaluate(
                                    "() => { const m = document.getElementById('hero-actor_mouth'); "
                                    "if (m) { m.setAttribute('ry', '9.2'); m.setAttribute('rx', '13.0'); } }"
                                )
                                hud_page.wait_for_timeout(90)
                                hud_page.screenshot(
                                    path=str(talk_png),
                                    clip={"x": dock_x, "y": 1690, "width": 178, "height": 178},
                                    omit_background=True,
                                )
                            except Exception:
                                pass
                        final_visual = broll_video_path
                    elif is_threejs_3d and order_no in three_plan:
                        three_mp4 = out_dir / f"scene_{order_no:02d}_3d.mp4"
                        sc_dur_3d = float(scene.get("duration_sec") or 6.0) + 0.36
                        st_3d = three_plan[order_no]
                        bg_vp_str = str(st_3d.get("bg_video_path") or "").strip()
                        bg_vp = Path(bg_vp_str) if bg_vp_str and Path(bg_vp_str).exists() else None
                        render_three_scene_to_mp4(
                            html_path=html_path,
                            out_mp4=three_mp4,
                            out_preview_png=png_path,
                            duration_sec=sc_dur_3d,
                            serve_root=Path(__file__).resolve().parent.parent,
                            fps=30,
                            bitrate="8M",
                            browser=browser,
                            bg_video_path=bg_vp if template_name == "cinema_dynamic_stage.html" else None,
                            world_key=str(st_3d.get("world") or "ai_tech"),
                            scene_idx=idx_s - 1,
                            visual_mode=str(st_3d.get("visual_mode") or "threejs_hero_world"),
                        )
                        final_visual = str(three_mp4)
                    else:
                        with tempfile.TemporaryDirectory() as rec_dir:
                            ctx = browser.new_context(
                                viewport={"width": 1080, "height": 1920},
                                device_scale_factor=1,
                                record_video_dir=rec_dir,
                                record_video_size={"width": 1080, "height": 1920},
                            )
                            page = ctx.new_page()
                            page.goto(f"file://{html_path}", wait_until="load")
                            page.evaluate("() => document.fonts.ready")
                            if is_vox_editorial or is_explainer_clone or is_blueprint_workbench or is_deep_dive_long or is_geo_map_story or is_protocol_blueprint or is_tier_compare:
                                # Re-start stage clock right after fonts & images finish loading so t=0 aligns with audio t=0!
                                page.evaluate("() => { if (window.__startStageClock) window.__startStageClock(); }")
                                total_rec_ms = max(3600, int(round((float(scene.get("duration_sec") or 5.0) + 0.35) * 1000)))
                                snap_ms = min(int(total_rec_ms * 0.85), max(2200, total_rec_ms - 900))
                                page.wait_for_timeout(snap_ms)
                                page.screenshot(path=str(png_path), full_page=False)
                                page.wait_for_timeout(max(500, total_rec_ms - snap_ms))
                            else:
                                page.wait_for_timeout(650)
                                page.screenshot(path=str(png_path), full_page=False)
                                page.wait_for_timeout(6600)
                            rec_video = page.video
                            ctx.close()
                            if rec_video:
                                shutil.move(rec_video.path(), str(webm_path))
                        final_visual = str(webm_path) if webm_path.exists() else str(png_path)

                    sqlite_store.execute(
                        "UPDATE scenes SET visual_path = ? WHERE id = ?",
                        (final_visual, int(scene["id"])),
                    )
                    sqlite_store.execute(
                        """
                        INSERT INTO assets (scene_id, asset_type, path, license_type, source_url, copyright_safe, created_at)
                        VALUES (?, ?, ?, 'original_template', ?, 1, ?)
                        """,
                        (
                            int(scene["id"]),
                            "video" if final_visual.endswith((".webm", ".mp4")) else "image",
                            final_visual,
                            f"template://{template_name}",
                            utcnow_iso(),
                        ),
                    )
                    rendered.append(
                        {
                            "scene_id": int(scene["id"]),
                            "order_no": order_no,
                            "png_path": str(png_path),
                            "visual_path": final_visual,
                            "broll_video_path": broll_video_path,
                        }
                    )
                    if progress_cb:
                        progress_cb(idx_s, len(scenes), f"Visuals {idx_s}/{len(scenes)}")

                # Generate bespoke 1080x1920 high-CTR cover poster for non-explainer reels
                if scene_id is None and not is_threejs_3d and not is_vox_editorial and not is_explainer_clone and not is_blueprint_workbench and not is_deep_dive_long and not is_geo_map_story and not is_protocol_blueprint and not is_tier_compare and (TEMPLATES_DIR / "poster_cover.html").exists():
                    art1 = art_plan.get(1) or next(iter(art_plan.values()))
                    if not poster_bg_uri:
                        fallback_bg = _cinematic_studio_backdrop(
                            stock_dir / "poster_studio_bg.png",
                            seed_idx=script_id * 17 + 3,
                            palette=art1["palette"],
                        )
                        poster_bg_uri = _file_to_data_uri(fallback_bg)
                    raw_title = str(script.get("title") or "").replace("#Shorts", "").strip()
                    raw_hook = str(script.get("hook") or "").strip()
                    if not raw_hook and all_scenes:
                        raw_hook = str(all_scenes[0].get("on_screen_subtext") or "")[:110]
                    kicker_map = {
                        "story": "FEATURED STORY" if script["language"] == "en" else "স্পেশাল গল্প",
                        "news": "TECH UPDATE" if script["language"] == "en" else "টেক আপডেট",
                        "tutorial": "PRO GUIDE" if script["language"] == "en" else "প্রো গাইড",
                    }
                    kicker = kicker_map.get(
                        genre, "TECH BRIEF" if script["language"] == "en" else "ব্রেকিং টেক"
                    )
                    watch_label = (
                        "TAP TO WATCH REEL"
                        if script["language"] == "en"
                        else "পুরো রিলটি দেখুন ▶"
                    )
                    poster_tpl = env.get_template("poster_cover.html")
                    poster_html = poster_tpl.render(
                        language=script["language"],
                        fonts=fonts,
                        palette=art1["palette"],
                        motif_svg=art1.get("motif_svg", ""),
                        broll_image_uri=poster_bg_uri,
                        title=raw_title[:90],
                        hook=raw_hook[:115],
                        kicker=kicker,
                        watch_label=watch_label,
                        studio_name=studio_name,
                    )
                    poster_html_path = out_dir / f"poster_{script_id}.html"
                    poster_png_path = out_dir / f"poster_{script_id}.png"
                    poster_html_path.write_text(poster_html, encoding="utf-8")
                    p_page = browser.new_page(
                        viewport={"width": 1080, "height": 1920}, device_scale_factor=1
                    )
                    p_page.goto(f"file://{poster_html_path}", wait_until="load")
                    p_page.evaluate("() => document.fonts.ready")
                    p_page.wait_for_timeout(350)
                    p_page.screenshot(path=str(poster_png_path), full_page=False)
                    p_page.close()
            finally:
                browser.close()

    return rendered
