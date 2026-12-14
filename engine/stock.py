"""Copyright-safe B-roll fetcher (Pexels API + Gemini Nano Banana 2.1) with SQLite asset ledger."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import httpx
from PIL import Image, ImageDraw

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import sqlite_store, utcnow_iso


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
        (scene_id, asset_type, str(path), license_type, source_url, 1 if copyright_safe else 0, utcnow_iso()),
    )


def _fetch_pexels_vertical(query: str, out_dir: Path, scene_id: int) -> Optional[dict[str, Any]]:
    api_key = get_runtime_setting("PEXELS_API_KEY", settings.pexels_api_key)
    if not api_key:
        return None

    try:
        with httpx.Client(timeout=20.0, headers={"Authorization": api_key}) as client:
            resp = client.get(
                "https://api.pexels.com/videos/search",
                params={"query": query, "orientation": "portrait", "per_page": 3, "size": "medium"},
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
                return {"path": str(out_path), "kind": "video", "license": "pexels_free_license"}
    except Exception:
        return None
    return None


def _procedural_tech_backdrop(out_path: Path, seed_idx: int = 0) -> Path:
    """Create a sleek dark-grid procedural 1080x1920 image when no stock/AI key is set."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1080, 1920), (10, 14, 23))
    draw = ImageDraw.Draw(img)
    accent = (0, 212, 255) if seed_idx % 2 == 0 else (245, 158, 11)
    for x in range(0, 1080, 90):
        draw.line([(x, 0), (x, 1920)], fill=(22, 30, 46), width=1)
    for y in range(0, 1920, 90):
        draw.line([(0, y), (1080, y)], fill=(22, 30, 46), width=1)
    draw.ellipse([240, 560, 840, 1160], outline=accent, width=3)
    draw.ellipse([340, 660, 740, 1060], outline=(45, 65, 95), width=2)
    img.save(out_path, format="PNG")
    return out_path


def fetch_scene_broll(scene: dict[str, Any]) -> dict[str, Any]:
    """Resolve copyright-safe B-roll for a scene (Pexels -> Nano Banana 2.1 -> Procedural grid)."""
    scene_id = int(scene["id"])
    stock_dir = settings.assets_dir / "stock" / f"script_{scene['script_id']}"
    stock_dir.mkdir(parents=True, exist_ok=True)

    pexels = _fetch_pexels_vertical(scene["visual_prompt"], stock_dir, scene_id)
    if pexels:
        return pexels

    if ai_router.has_gemini():
        img_path = stock_dir / f"nano_scene_{scene['order_no']:02d}.png"
        try:
            ai_router.gemini_generate_image(
                prompt=(
                    f"Editorial dark-mode technology photography, {scene['visual_prompt']}, "
                    "clean minimal composition, no text, no logos, no watermarks, 9:16 vertical"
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
            return {"path": str(img_path), "kind": "image", "license": "gemini_nano_banana_generated"}
        except Exception:
            pass

    proc_path = _procedural_tech_backdrop(
        stock_dir / f"proc_scene_{scene['order_no']:02d}.png", seed_idx=int(scene["order_no"])
    )
    _record_asset(
        scene_id=scene_id,
        asset_type="image",
        path=proc_path,
        license_type="procedural_original",
        source_url="local://procedural-tech-grid",
    )
    return {"path": str(proc_path), "kind": "image", "license": "procedural_original"}
