"""Playwright HTML-to-PNG 1080x1920 template renderer + cinematic backdrop & videography HUD support."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

from core.ai_router import heavy_stage_lock
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from engine.stock import _cinematic_studio_backdrop, fetch_scene_broll

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def _resolve_fonts() -> dict[str, str]:
    fonts_dir = settings.assets_dir / "fonts"
    candidates = {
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


def render_scene_visuals(script_id: int) -> list[dict[str, Any]]:
    """Render 1080x1920 PNG cards/HUDs via Playwright and bind stock videography or studio backdrops."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")

    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    if not scenes:
        raise ValueError(f"No scenes found for script {script_id}")

    out_dir = settings.out_dir / "visuals" / f"script_{script_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    stock_dir = settings.assets_dir / "stock" / f"script_{script_id}"
    stock_dir.mkdir(parents=True, exist_ok=True)

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    fonts = _resolve_fonts()
    total_scenes = len(scenes)
    rendered: list[dict[str, Any]] = []

    with heavy_stage_lock:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            try:
                for scene in scenes:
                    order_no = int(scene["order_no"])
                    template_name = f"{scene['template_type']}.html"
                    if not (TEMPLATES_DIR / template_name).exists():
                        template_name = "news_headline_card.html"

                    broll_uri = ""
                    broll_video_path = ""
                    transparent_hud = False

                    if int(scene.get("use_broll") or 0) == 1:
                        broll = fetch_scene_broll(scene)
                        if broll["kind"] == "image":
                            broll_uri = _file_to_data_uri(Path(broll["path"]))
                        else:
                            broll_video_path = broll["path"]
                            transparent_hud = True
                    else:
                        # Every scene gets a distinct studio depth-of-field bokeh backdrop
                        studio_bg = _cinematic_studio_backdrop(
                            stock_dir / f"studio_bg_{order_no:02d}.png", seed_idx=order_no
                        )
                        broll_uri = _file_to_data_uri(studio_bg)

                    tpl = env.get_template(template_name)
                    html = tpl.render(
                        language=script["language"],
                        fonts=fonts,
                        order_no=order_no,
                        total_scenes=total_scenes,
                        headline=scene.get("on_screen_headline") or script["title"],
                        subtext=scene.get("on_screen_subtext") or scene["narration_text"][:130],
                        broll_image_uri=broll_uri,
                        transparent_hud=transparent_hud,
                    )

                    html_path = out_dir / f"scene_{order_no:02d}.html"
                    png_path = out_dir / f"scene_{order_no:02d}.png"
                    html_path.write_text(html, encoding="utf-8")

                    page.goto(f"file://{html_path}", wait_until="load")
                    page.evaluate("() => document.fonts.ready")
                    page.screenshot(
                        path=str(png_path),
                        full_page=False,
                        omit_background=transparent_hud,
                    )

                    sqlite_store.execute(
                        "UPDATE scenes SET visual_path = ? WHERE id = ?",
                        (broll_video_path or str(png_path), int(scene["id"])),
                    )
                    sqlite_store.execute(
                        """
                        INSERT INTO assets (scene_id, asset_type, path, license_type, source_url, copyright_safe, created_at)
                        VALUES (?, 'image', ?, 'original_template', ?, 1, ?)
                        """,
                        (
                            int(scene["id"]),
                            str(png_path),
                            f"template://{template_name}",
                            utcnow_iso(),
                        ),
                    )
                    rendered.append(
                        {
                            "scene_id": int(scene["id"]),
                            "order_no": order_no,
                            "png_path": str(png_path),
                            "broll_video_path": broll_video_path,
                        }
                    )
            finally:
                browser.close()

    return rendered
