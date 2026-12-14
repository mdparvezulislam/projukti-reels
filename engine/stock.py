"""Copyright-safe videography & B-roll fetcher (Pexels Video/Photo + Gemini Nano Banana 2.1 + Cinematic Studio)."""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw, ImageFilter

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import sqlite_store, utcnow_iso

FALLBACK_VIDEO_QUERIES = [
    "software developer coding laptop dark",
    "technology server room lights",
    "futuristic data visualization screen",
]


def _record_asset(
    scene_id: int,
    asset_type: str,
    path: Path,
    license_type: str,
    source_url: str,
    copyright_safe: bool = True,
) -> int:
    return sqlite_store.execute(
        """
        INSERT INTO assets (scene_id, asset_type, path, license_type, source_url, copyright_safe, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            scene_id,
            asset_type,
            str(path),
            license_type,
            source_url,
            1 if copyright_safe else 0,
            utcnow_iso(),
        ),
    )


def _fetch_pexels_vertical(query: str, out_dir: Path, scene_id: int) -> dict[str, Any] | None:
    api_key = get_runtime_setting("PEXELS_API_KEY", settings.pexels_api_key)
    if not api_key:
        return None

    queries = [query] + [q for q in FALLBACK_VIDEO_QUERIES if q != query]
    try:
        with httpx.Client(timeout=25.0, headers={"Authorization": api_key}) as client:
            for q in queries:
                resp = client.get(
                    "https://api.pexels.com/videos/search",
                    params={"query": q, "orientation": "portrait", "per_page": 4, "size": "medium"},
                )
                resp.raise_for_status()
                videos = resp.json().get("videos", [])
                for vid in videos:
                    files = sorted(
                        [f for f in vid.get("video_files", []) if f.get("file_type") == "video/mp4"],
                        key=lambda x: abs(int(x.get("width") or 0) - 1080),
                    )
                    if not files:
                        continue
                    dl_url = files[0]["link"]
                    out_path = out_dir / f"pexels_{vid['id']}.mp4"
                    if not out_path.exists():
                        video_bytes = client.get(dl_url).content
                        out_path.write_bytes(video_bytes)
                    _record_asset(
                        scene_id=scene_id,
                        asset_type="video",
                        path=out_path,
                        license_type="pexels_free_license",
                        source_url=vid.get("url") or dl_url,
                    )
                    return {
                        "path": str(out_path),
                        "kind": "video",
                        "license": "pexels_free_license",
                    }
    except Exception:
        return None
    return None


def _cinematic_studio_backdrop(out_path: Path, seed_idx: int = 0) -> Path:
    """Render a rich 1080x1920 depth-of-field bokeh & volumetric light studio backdrop."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1000 + seed_idx * 73)

    palettes = [
        ((9, 14, 24), (6, 182, 212), (245, 158, 11)),
        ((10, 15, 26), (16, 185, 129), (56, 189, 248)),
        ((11, 14, 22), (245, 158, 11), (14, 165, 233)),
    ]
    base_rgb, pri_rgb, sec_rgb = palettes[seed_idx % len(palettes)]

    img = Image.new("RGB", (1080, 1920), base_rgb)

    # Soft bokeh & volumetric glow layer
    glow = Image.new("RGB", (1080, 1920), base_rgb)
    gdraw = ImageDraw.Draw(glow)

    # Diagonal volumetric studio beam
    gdraw.polygon(
        [(-120, 260), (620, -80), (1240, 1280), (420, 1620)],
        fill=(
            min(255, base_rgb[0] + pri_rgb[0] // 7),
            min(255, base_rgb[1] + pri_rgb[1] // 7),
            min(255, base_rgb[2] + pri_rgb[2] // 7),
        ),
    )

    for i in range(14):
        cx = rng.randint(60, 1020)
        cy = rng.randint(180, 1740)
        r = rng.randint(60, 240)
        col = pri_rgb if i % 2 == 0 else sec_rgb
        tint = (
            int(base_rgb[0] * 0.65 + col[0] * 0.35),
            int(base_rgb[1] * 0.65 + col[1] * 0.35),
            int(base_rgb[2] * 0.65 + col[2] * 0.35),
        )
        gdraw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tint)

    glow = glow.filter(ImageFilter.GaussianBlur(radius=68))
    img = Image.blend(img, glow, alpha=0.82)

    # Crisp geometric perspective telemetry lines + subtle depth rings
    draw = ImageDraw.Draw(img)
    grid_col = (26, 38, 58)
    for x in range(0, 1080, 90):
        draw.line([(x, 0), (x, 1920)], fill=grid_col, width=1)
    for y in range(0, 1920, 90):
        draw.line([(0, y), (1080, y)], fill=grid_col, width=1)

    # Subtle orbital focal rings
    cx, cy = 540, 880 + ((seed_idx % 3) - 1) * 90
    for rad in (220, 340, 480):
        step = 18
        for deg in range(0, 360, step):
            a1 = math.radians(deg)
            a2 = math.radians(deg + step * 0.55)
            draw.line(
                [
                    (cx + rad * math.cos(a1), cy + rad * math.sin(a1)),
                    (cx + rad * math.cos(a2), cy + rad * math.sin(a2)),
                ],
                fill=(45, 72, 104),
                width=2,
            )

    img.save(out_path, format="PNG")
    return out_path


def fetch_scene_broll(scene: dict[str, Any]) -> dict[str, Any]:
    """Resolve copyright-safe videography/B-roll (Pexels MP4 -> Nano Banana 2.1 -> Cinematic studio)."""
    scene_id = int(scene["id"])
    stock_dir = settings.assets_dir / "stock" / f"script_{scene['script_id']}"
    stock_dir.mkdir(parents=True, exist_ok=True)

    pexels = _fetch_pexels_vertical(scene["visual_prompt"], stock_dir, scene_id)
    if pexels:
        return pexels

    enable_img = get_runtime_setting(
        "ENABLE_GEMINI_IMAGE", "true" if settings.enable_gemini_image else "false"
    ).lower() in {"1", "true", "yes"}
    if enable_img and ai_router.has_gemini():
        img_path = stock_dir / f"nano_scene_{scene['order_no']:02d}.png"
        try:
            ai_router.gemini_generate_image(
                prompt=(
                    f"Cinematic 35mm shallow depth-of-field editorial photography, {scene['visual_prompt']}, "
                    "dark studio lighting, rich realistic textures, no text, no logos, no watermarks, 9:16 vertical"
                ),
                out_path=img_path,
                aspect_ratio="9:16",
            )
            _record_asset(
                scene_id=scene_id,
                asset_type="image",
                path=img_path,
                license_type="gemini_nano_banana_generated",
                source_url="gemini://gemini-nano-banana-2.1",
            )
            return {
                "path": str(img_path),
                "kind": "image",
                "license": "gemini_nano_banana_generated",
            }
        except Exception:
            pass

    proc_path = _cinematic_studio_backdrop(
        stock_dir / f"studio_scene_{scene['order_no']:02d}.png", seed_idx=int(scene["order_no"])
    )
    _record_asset(
        scene_id=scene_id,
        asset_type="image",
        path=proc_path,
        license_type="procedural_original",
        source_url="local://cinematic-studio-backdrop",
    )
    return {"path": str(proc_path), "kind": "image", "license": "procedural_original"}
