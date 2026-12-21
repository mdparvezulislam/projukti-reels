"""Copyright-safe videography & B-roll fetcher (Pexels Video/Photo + Gemini Nano Banana 2.1 + Cinematic Studio)."""

from __future__ import annotations

import hashlib
import random
import re
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from core.ai_router import ai_router, get_runtime_setting
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from core.model_registry import get_model

FALLBACK_VIDEO_QUERIES = [
    "software developer coding laptop dark",
    "technology server room lights",
    "futuristic data visualization screen",
]


def recent_used_asset_urls(limit: int = 150) -> set[str]:
    """Return recently used HTTP asset URLs across all scripts so no two Reels reuse the same clip."""
    rows = sqlite_store.query_all(
        "SELECT source_url FROM assets WHERE source_url LIKE 'http%' ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return {str(r["source_url"]) for r in rows if r.get("source_url")}


def _fetch_wikimedia_video(
    query: str,
    out_dir: Path,
    scene_id: int,
    exclude_urls: set[str] | None = None,
) -> dict[str, Any] | None:
    """Fetch a short copyright-safe CC/PD video clip from Wikimedia Commons and crop to 1080x1920 MP4."""
    import subprocess

    search_q = _extract_stock_query(query)
    seen_urls: set[str] = exclude_urls if exclude_urls is not None else set()
    headers = {"User-Agent": "ProjuktiReels/1.0 (https://github.com/projukti-reels; local-studio)"}
    try:
        with httpx.Client(timeout=6.0, headers=headers, follow_redirects=True) as client:
            resp = client.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": f"{search_q} filetype:video",
                    "gsrnamespace": 6,
                    "gsrlimit": 6,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "format": "json",
                },
            )
            if resp.status_code != 200:
                return None
            pages = (resp.json().get("query") or {}).get("pages") or {}
            for page in pages.values():
                info = (page.get("imageinfo") or [{}])[0]
                mime = str(info.get("mime") or "").lower()
                dl_url = str(info.get("url") or "")
                size_bytes = int(info.get("size") or 0)
                if not dl_url.startswith("http") or dl_url in seen_urls:
                    continue
                if "video" not in mime and not dl_url.lower().endswith((".mp4", ".webm")):
                    continue
                if size_bytes > 18_000_000:
                    continue
                raw_vid = out_dir / f"wiki_raw_{scene_id}.webm"
                out_mp4 = out_dir / f"wiki_broll_{scene_id}.mp4"
                dl = client.get(dl_url)
                if dl.status_code != 200 or len(dl.content) < 20_000:
                    continue
                raw_vid.write_bytes(dl.content)
                res = subprocess.run(
                    [
                        "ffmpeg", "-y", "-t", "8", "-i", str(raw_vid),
                        "-an", "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p",
                        "-c:v", "h264_videotoolbox", "-b:v", "6M",
                        str(out_mp4),
                    ],
                    capture_output=True,
                )
                raw_vid.unlink(missing_ok=True)
                if res.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 20_000:
                    seen_urls.add(dl_url)
                    _record_asset(
                        scene_id=scene_id,
                        asset_type="video",
                        path=out_mp4,
                        license_type="wikimedia_commons_video",
                        source_url=dl_url,
                    )
                    return {
                        "path": str(out_mp4),
                        "kind": "video",
                        "license": "wikimedia_commons_video",
                    }
    except Exception:
        return None
    return None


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


def _fetch_pexels_vertical(
    query: str,
    out_dir: Path,
    scene_id: int,
    exclude_urls: set[str] | None = None,
) -> dict[str, Any] | None:
    api_key = get_runtime_setting("PEXELS_API_KEY", settings.pexels_api_key)
    if not api_key:
        return None

    seen_urls: set[str] = exclude_urls if exclude_urls is not None else set()
    queries = [query] + [q for q in FALLBACK_VIDEO_QUERIES if q != query]
    try:
        with httpx.Client(timeout=25.0, headers={"Authorization": api_key}) as client:
            for q in queries:
                resp = client.get(
                    "https://api.pexels.com/videos/search",
                    params={"query": q, "orientation": "portrait", "per_page": 6, "size": "medium"},
                )
                resp.raise_for_status()
                videos = resp.json().get("videos", [])
                for vid in videos:
                    vid_page = str(vid.get("url") or f"pexels://{vid.get('id')}")
                    if vid_page in seen_urls:
                        continue
                    files = sorted(
                        [f for f in vid.get("video_files", []) if f.get("file_type") == "video/mp4"],
                        key=lambda x: abs(int(x.get("width") or 0) - 1080),
                    )
                    if not files:
                        continue
                    dl_url = files[0]["link"]
                    seen_urls.add(vid_page)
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


def _cinematic_studio_backdrop(
    out_path: Path, seed_idx: int = 0, palette: dict[str, str] | None = None
) -> Path:
    """Render a rich 1080x1920 depth-of-field bokeh & volumetric light studio backdrop matched to scene palette."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1000 + seed_idx * 73)

    def _hex_rgb(h: str) -> tuple[int, int, int]:
        h = h.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

    if palette and palette.get("bg_mid") and palette.get("primary") and palette.get("bright"):
        base_rgb = _hex_rgb(palette["bg_mid"])
        pri_rgb = _hex_rgb(palette["primary"])
        sec_rgb = _hex_rgb(palette["bright"])
    else:
        palettes = [
            ((24, 8, 16), (244, 63, 94), (253, 164, 175)),
            ((6, 26, 20), (16, 185, 129), (110, 231, 183)),
            ((28, 16, 6), (245, 158, 11), (253, 230, 138)),
            ((8, 19, 44), (59, 130, 246), (147, 197, 253)),
            ((22, 10, 38), (168, 85, 247), (233, 213, 255)),
        ]
        base_rgb, pri_rgb, sec_rgb = palettes[seed_idx % len(palettes)]

    img = Image.new("RGB", (1080, 1920), base_rgb)

    # Rich multi-layer anamorphic spotlight & bokeh depth field
    glow = Image.new("RGB", (1080, 1920), base_rgb)
    gdraw = ImageDraw.Draw(glow)

    # Sweeping volumetric light beams (varied angles per seed)
    x_shift = ((seed_idx % 3) - 1) * 180
    gdraw.polygon(
        [(-140 + x_shift, 180), (680 + x_shift, -120), (1260, 1340), (360, 1740)],
        fill=(
            min(255, base_rgb[0] + pri_rgb[0] // 4),
            min(255, base_rgb[1] + pri_rgb[1] // 4),
            min(255, base_rgb[2] + pri_rgb[2] // 4),
        ),
    )

    for i in range(18):
        cx = rng.randint(40, 1040)
        cy = rng.randint(120, 1800)
        r = rng.randint(80, 310)
        col = pri_rgb if i % 2 == 0 else sec_rgb
        mix = 0.42 if i % 3 == 0 else 0.28
        tint = (
            min(255, int(base_rgb[0] * (1 - mix) + col[0] * mix)),
            min(255, int(base_rgb[1] * (1 - mix) + col[1] * mix)),
            min(255, int(base_rgb[2] * (1 - mix) + col[2] * mix)),
        )
        gdraw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tint)

    glow = glow.filter(ImageFilter.GaussianBlur(radius=82))
    img = Image.blend(img, glow, alpha=0.90)

    img.save(out_path, format="PNG")
    return out_path


def _extract_stock_query(prompt: str) -> str:
    """Distill concrete 2-3 visual photo nouns from a scene prompt, avoiding code screenshots."""
    low = prompt.lower()
    if any(k in low for k in ("honor", "magic", "iphone", "galaxy", "pixel", "smartphone", "flagship", "fingerprint", "oled", "display", "battery", "aluminum", "chassis", "weight", "ergonom", "brightness", "nits")):
        return "smartphone hardware studio"
    if any(k in low for k in ("cloud", "gcp", "azure", "server", "outage", "suspend", "datacenter", "firestore")):
        return "server room data center"
    if any(k in low for k in ("superconduct", "physics", "quantum", "laboratory", "material", "chip", "processor", "snapdragon")):
        return "microchip circuit board macro"
    if any(k in low for k in ("parking", "garage", "gate", "car", "ev", "vehicle")):
        return "electric car technology"
    stop = {
        "the", "a", "an", "in", "on", "at", "with", "of", "for", "and", "or", "to", "from",
        "vertical", "portrait", "cinematic", "dark", "studio", "shot", "scene", "lighting",
        "resolution", "macro", "9:16", "realistic", "moody", "dramatic", "looking", "showing",
        "split", "screen", "comparing", "slow", "fast", "manual", "instant", "processing",
        "process", "review", "advanced", "clean", "minimalist", "glowing", "neon", "setup",
        "modern", "displaying", "light", "bright", "style", "effect", "under", "pressure",
        "sleek", "aesthetic", "photography", "photo",
    }
    words = [w for w in re.findall(r"[a-zA-Z]{3,}", low) if w not in stop]
    return " ".join(words[:3]) or "modern electronics hardware"


def _crop_to_portrait_png(raw_bytes: bytes, out_path: Path) -> bool:
    """Validate downloaded image, center-crop cleanly to 1080x1920 vertical PNG."""
    try:
        with Image.open(BytesIO(raw_bytes)) as im:
            im.load()
            if im.width < 320 or im.height < 320:
                return False
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            fitted = ImageOps.fit(rgb, (1080, 1920), method=Image.Resampling.LANCZOS)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            fitted.save(out_path, format="PNG")
        return out_path.exists() and out_path.stat().st_size > 2_000
    except Exception:
        return False


def _fetch_open_stock_pack(
    query: str,
    out_dir: Path,
    scene_id: int,
    max_images: int = 3,
    exclude_urls: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Fast copyright-safe multi-shot photography via Wikimedia Commons (1200px thumbs) + Openverse fallback."""
    search_q = _extract_stock_query(query)
    q_hash = hashlib.md5(search_q.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
    headers = {"User-Agent": "ProjuktiReels/1.0 (https://github.com/projukti-reels; local-studio)"}
    collected: list[dict[str, Any]] = []
    seen_urls: set[str] = exclude_urls if exclude_urls is not None else set()
    bad_titles = (
        "icon", "logo", "diagram", "chart", "flag", ".svg",
        "fakulti", "faculty", "building", "campus", "universit", "school",
        "street", "road", "parking", "sign", "facade", "plaza", "station",
        "museum", "hospital", "map", "poster", "flyer", "wall",
        "screenshot", "css", "html", "stylesheet", "bootstrap", "code_snippet",
        "wordpress", "php", "syntax", "source_code", "jquery", "javascript", "laravel",
        "disc", "album", "vinyl", "cover", "label", "stamp", "postcard",
        "certificate", "scan", "conference", "podium", "lecture", "panel",
        "flower", "blossom", "petal", "plant", "garden", "tree", "leaf", "flora", "botan",
        "rubik", "puzzle", "cube", "doll",
        "snowglobe", "christmas", "snowman", "toy", "ornament", "clipart",
        "barcode", "qrcode", "text_", "watermark", "template",
    )
    query_variants = [
        search_q,
        f"{search_q.split()[0]} photography" if search_q.split() else "",
        " ".join(search_q.split()[:2]),
        "smartphone electronics hardware",
        "data center technology",
    ]
    query_variants = [q for i, q in enumerate(query_variants) if q.strip() and q not in query_variants[:i]]

    with httpx.Client(timeout=4.5, headers=headers, follow_redirects=True) as client:
        # 1. Fast Wikimedia Commons bitmap search (~0.6s search + 1200px pre-scaled thumb download)
        for q_try in query_variants:
            if len(collected) >= max_images:
                break
            try:
                r2 = client.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrsearch": f"{q_try} filetype:bitmap",
                        "gsrnamespace": 6,
                        "gsrlimit": 10,
                        "prop": "imageinfo",
                        "iiprop": "url|size|mime",
                        "iiurlwidth": 1200,
                        "format": "json",
                    },
                )
                if r2.status_code != 200:
                    continue
                pages = (r2.json().get("query") or {}).get("pages") or {}
                for page in pages.values():
                    if len(collected) >= max_images:
                        break
                    title_low = str(page.get("title") or "").lower()
                    if any(bad in title_low for bad in bad_titles):
                        continue
                    info = (page.get("imageinfo") or [{}])[0]
                    mime = str(info.get("mime") or "").lower()
                    w = int(info.get("width") or 0)
                    h = int(info.get("height") or 0)
                    orig_url = str(info.get("url") or "")
                    dl_url = str(info.get("thumburl") or orig_url)
                    if mime not in {"image/jpeg", "image/png", "image/webp"}:
                        continue
                    if w < 640 or h < 420 or not dl_url.startswith("http"):
                        continue
                    dedupe_key = orig_url or dl_url
                    if dedupe_key in seen_urls or dl_url in seen_urls:
                        continue
                    seen_urls.add(dedupe_key)
                    seen_urls.add(dl_url)
                    out_path = out_dir / f"open_stock_{scene_id}_{q_hash}_{len(collected)+1}.png"
                    try:
                        dl = client.get(dl_url)
                        if dl.status_code == 200 and _crop_to_portrait_png(dl.content, out_path):
                            _record_asset(
                                scene_id=scene_id,
                                asset_type="image",
                                path=out_path,
                                license_type="wikimedia_commons_safe",
                                source_url=orig_url or dl_url,
                            )
                            collected.append(
                                {
                                    "path": str(out_path),
                                    "kind": "image",
                                    "license": "wikimedia_commons_safe",
                                }
                            )
                    except Exception:
                        continue
            except Exception:
                continue

        # 2. Quick Openverse CC fallback (strictly capped download tries so it never hangs)
        if len(collected) < max_images:
            req_tokens = [w for w in search_q.split() if len(w) >= 3]
            dl_attempts = 0
            for q_try in query_variants[:2]:
                if len(collected) >= max_images or dl_attempts >= 4:
                    break
                try:
                    resp = client.get(
                        "https://api.openverse.org/v1/images/",
                        params={
                            "q": q_try,
                            "page_size": 8,
                            "license_type": "commercial,modification",
                        },
                    )
                    if resp.status_code != 200:
                        continue
                    for item in resp.json().get("results", []):
                        if len(collected) >= max_images or dl_attempts >= 4:
                            break
                        meta_txt = " ".join(
                            [str(item.get("title") or "")]
                            + [str(t.get("name") or "") for t in (item.get("tags") or []) if isinstance(t, dict)]
                        ).lower()
                        if req_tokens and not any(tok in meta_txt for tok in req_tokens):
                            continue
                        if any(bad in meta_txt for bad in ("toddler", "baby", "selfie", "font awesome", "icon")):
                            continue
                        img_url = str(item.get("url") or item.get("thumbnail") or "")
                        if not img_url.startswith("http") or img_url in seen_urls:
                            continue
                        seen_urls.add(img_url)
                        dl_attempts += 1
                        out_path = out_dir / f"open_stock_{scene_id}_{q_hash}_{len(collected)+1}.png"
                        try:
                            dl = client.get(img_url)
                            if dl.status_code == 200 and _crop_to_portrait_png(dl.content, out_path):
                                src_url = str(item.get("foreign_landing_url") or img_url)
                                _record_asset(
                                    scene_id=scene_id,
                                    asset_type="image",
                                    path=out_path,
                                    license_type="openverse_cc_safe",
                                    source_url=src_url,
                                )
                                collected.append(
                                    {
                                        "path": str(out_path),
                                        "kind": "image",
                                        "license": "openverse_cc_safe",
                                    }
                                )
                        except Exception:
                            continue
                except Exception:
                    continue
    return collected


def fetch_scene_broll_pack(
    scene: dict[str, Any],
    count: int = 3,
    palette: dict[str, str] | None = None,
    exclude_urls: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Resolve 2-3 distinct visual shots for one scene (Pexels MP4 / Nano Banana / Openverse Pack + AI Studio)."""
    scene_id = int(scene["id"])
    stock_dir = settings.assets_dir / "stock" / f"script_{scene['script_id']}"
    stock_dir.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []

    pexels = _fetch_pexels_vertical(
        scene["visual_prompt"], stock_dir, scene_id, exclude_urls=exclude_urls
    )
    if pexels:
        items.append(pexels)
        return items

    if int(scene.get("order_no") or 0) in {1, 2, 4}:
        wiki_vid = _fetch_wikimedia_video(
            scene["visual_prompt"], stock_dir, scene_id, exclude_urls=exclude_urls
        )
        if wiki_vid:
            items.append(wiki_vid)
            return items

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
                source_url=f"gemini://{get_model('image')}",
            )
            items.append({"path": str(img_path), "kind": "image", "license": "gemini_nano_banana_generated"})
        except Exception:
            pass

    if len(items) < count:
        items.extend(
            _fetch_open_stock_pack(
                scene["visual_prompt"],
                stock_dir,
                scene_id,
                max_images=count - len(items),
                exclude_urls=exclude_urls,
            )
        )

    # Guarantee multi-angle studio lighting cuts so a single scene never feels static
    while len(items) < min(2, count):
        idx_k = len(items) + 1
        proc_path = _cinematic_studio_backdrop(
            stock_dir / f"studio_scene_{scene['order_no']:02d}_v{idx_k}.png",
            seed_idx=int(scene["order_no"]) + idx_k * 17,
            palette=palette,
        )
        _record_asset(
            scene_id=scene_id,
            asset_type="image",
            path=proc_path,
            license_type="procedural_original",
            source_url="local://cinematic-studio-backdrop",
        )
        items.append({"path": str(proc_path), "kind": "image", "license": "procedural_original"})
    return items
