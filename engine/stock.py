"""Copyright-safe videography & B-roll fetcher (Pexels Video/Photo + Gemini Nano Banana 2.1 + Cinematic Studio)."""

from __future__ import annotations

import hashlib
import json
import random
import re
import threading
import time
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


_STOCK_URL_LOCK = threading.Lock()


def _try_reserve_url(seen_urls: set[str], *keys: str) -> bool:
    """Atomically check & reserve URL keys across parallel scene prefetch threads."""
    with _STOCK_URL_LOCK:
        for k in keys:
            if k and k in seen_urls:
                return False
        for k in keys:
            if k:
                seen_urls.add(k)
        return True


def _download_bytes_with_deadline(
    client: httpx.Client,
    url: str,
    max_bytes: int = 16_000_000,
    deadline_sec: float = 12.0,
) -> bytes | None:
    """Stream HTTP bytes with a strict wall-clock deadline so slow CloudFront trickles never stall renders."""
    if not hasattr(client, "stream"):
        try:
            resp = client.get(url)
            content = getattr(resp, "content", b"")
            if getattr(resp, "status_code", 200) == 200 and content and len(content) <= max_bytes:
                return bytes(content)
            return None
        except Exception:
            return None
    t_end = time.monotonic() + deadline_sec
    buf = bytearray()
    try:
        with client.stream("GET", url) as resp:
            if resp.status_code != 200:
                return None
            cl = int(resp.headers.get("content-length") or 0)
            if cl > max_bytes:
                return None
            for chunk in resp.iter_bytes(chunk_size=65536):
                if time.monotonic() > t_end:
                    return None
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    return None
        return bytes(buf)
    except Exception:
        return None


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
    is_moon_query = any(k in search_q.lower() for k in ("moon", "lunar", "eclipse"))
    is_campus_query = any(k in search_q.lower() for k in ("university", "school", "college", "student", "classroom", "campus", "library"))
    vid_bad_titles = (
        "icon", "logo", "diagram", "chart", "flag", "jupiter", "saturn", "venus",
        "lecture", "conference", "talk", "interview", "speech", "parliament",
        "meeting", "panel", "tour", "visitor",
        "office", "cartoon", "anime", "meme", "slideshow",
    )
    if not is_campus_query:
        vid_bad_titles = (*vid_bad_titles, "campus", "university", "group", "building", "tower", "facade", "plaza", "headquarters", "sony")
    if is_moon_query:
        vid_bad_titles = (*vid_bad_titles, "mars", "mercury", "neptune", "uranus", "pluto")
    fallback_vid_queries = (
        [search_q, "timelapse clouds sky", "city night timelapse"]
        if any(k in search_q.lower() for k in ("school", "college", "holiday", "calendar", "government", "weather", "notice", "student"))
        else [search_q, "technology abstract motion", "timelapse city night"]
    )
    headers = {"User-Agent": "ProjuktiReels/1.0 (https://github.com/projukti-reels; local-studio)"}
    try:
        with httpx.Client(timeout=6.0, headers=headers, follow_redirects=True) as client:
            for q_try in fallback_vid_queries:
                resp = client.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrsearch": f"{q_try} filetype:video",
                        "gsrnamespace": 6,
                        "gsrlimit": 12,
                        "prop": "imageinfo",
                        "iiprop": "url|size|mime",
                        "format": "json",
                    },
                )
                if resp.status_code != 200:
                    continue
                pages = (resp.json().get("query") or {}).get("pages") or {}
                for page in pages.values():
                    title_low = str(page.get("title") or "").lower()
                    if any(bad in title_low for bad in vid_bad_titles):
                        continue
                    info = (page.get("imageinfo") or [{}])[0]
                    mime = str(info.get("mime") or "").lower()
                    dl_url = str(info.get("url") or "")
                    size_bytes = int(info.get("size") or 0)
                    if not dl_url.startswith("http"):
                        continue
                    if "video" not in mime and not dl_url.lower().endswith((".mp4", ".webm")):
                        continue
                    if size_bytes > 18_000_000:
                        continue
                    if not _try_reserve_url(seen_urls, dl_url):
                        continue
                    raw_vid = out_dir / f"wiki_raw_{scene_id}.webm"
                    out_mp4 = out_dir / f"wiki_broll_{scene_id}.mp4"
                    dl_bytes = _download_bytes_with_deadline(client, dl_url, max_bytes=16_000_000, deadline_sec=10.0)
                    if dl_bytes and len(dl_bytes) >= 20_000:
                        raw_vid.write_bytes(dl_bytes)
                        res = subprocess.run(
                            [
                                "ffmpeg", "-y", "-t", "10", "-i", str(raw_vid),
                                "-an", "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p",
                                "-c:v", "h264_videotoolbox", "-b:v", "6M",
                                str(out_mp4),
                            ],
                            capture_output=True,
                        )
                        raw_vid.unlink(missing_ok=True)
                        if res.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 20_000:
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
                    if not _try_reserve_url(seen_urls, vid_page):
                        continue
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
    """Distill concrete 2-3 photographic nouns from a scene prompt, avoiding abstract filler."""
    low = prompt.lower()
    if any(k in low for k in ("supermoon", "full moon", "lunar", "eclipse", "moonlight", "moon", "চাঁদ", "পূর্ণিমা", "সুপারমুন")):
        return "full moon night sky"
    if any(k in low for k in ("starship", "falcon", "rocket launch", "spacex", "nasa launch", "rocket")):
        return "rocket launch space"
    if any(k in low for k in ("freebuff", "coding", "copilot", "cursor", "ide", "programming", "developer", "open source", "terminal", "cli", "api", "কোডিং")):
        return "computer programming dark monitor"
    if any(k in low for k in ("honor", "magic", "iphone", "galaxy", "pixel", "smartphone", "flagship", "fingerprint", "oled", "display", "battery", "aluminum", "chassis", "weight", "ergonom", "brightness", "nits")):
        return "smartphone hardware studio"
    if any(k in low for k in ("uv", "ultraviolet", "chemical", "molecule", "pfas", "pfoa", "catalyst", "pollution", "water filter", "forever chemical", "biotech", "chemistry", "scientist", "researcher", "laboratory", "microscope", "dna")):
        return "chemistry laboratory microscope"
    if any(k in low for k in ("robot", "humanoid", "robotics", "drone", "actuator")):
        return "robotics engineering hardware"
    if any(k in low for k in ("mars", "orbit", "satellite", "telescope", "nebula", "cosmos")):
        return "deep space telescope galaxy"
    if any(k in low for k in ("cloud", "gcp", "azure", "server", "outage", "suspend", "datacenter", "firestore")):
        return "server room data center"
    if any(k in low for k in ("superconduct", "physics", "quantum", "material", "chip", "processor", "snapdragon", "nvidia", "gpu", "cpu")):
        return "microchip circuit board macro"
    if any(k in low for k in ("parking", "garage", "gate", "car", "ev", "vehicle")):
        return "electric car technology"
    if any(k in low for k in ("student", "college", "school", "campus", "university", "madrassa", "education", "exam", "classroom", "কলেজ", "স্কুল", "মাদ্রাসা", "শিক্ষা")):
        return "university campus students"
    if any(k in low for k in ("calendar", "holiday", "notice", "government", "weekend", "schedule", "ছুটি", "ক্যালেন্ডার", "প্রজ্ঞাপন")):
        return "calendar clock timelapse"
    if any(k in low for k in ("weather", "rain", "storm", "cyclone", "flood", "climate", "sky", "cloud", "বৃষ্টি", "আবহাওয়া", "ঝড়")):
        return "dramatic clouds sky timelapse"
    if any(k in low for k in ("lawsuit", "sue", "sued", "court", "judge", "gavel", "ftc", "legal", "fine", "penalty", "মামলা", "আদালত")):
        return "courtroom gavel law"
    if any(k in low for k in ("child", "kid", "parent", "family", "parental", "roblox", "শিশু", "অভিভাবক")):
        return "parent child tablet home"
    if any(k in low for k in ("bank", "money", "dollar", "stock", "market", "crypto", "bitcoin", "economy", "price", "টাকা", "দাম", "বাজার")):
        return "stock market finance chart"
    stop = {
        "the", "a", "an", "in", "on", "at", "with", "of", "for", "and", "or", "to", "from",
        "vertical", "portrait", "cinematic", "dark", "studio", "shot", "scene", "lighting",
        "resolution", "macro", "9:16", "realistic", "moody", "dramatic", "looking", "showing",
        "split", "screen", "comparing", "slow", "fast", "manual", "instant", "processing",
        "process", "review", "advanced", "clean", "minimalist", "glowing", "neon", "setup",
        "modern", "displaying", "light", "bright", "style", "effect", "under", "pressure",
        "sleek", "aesthetic", "photography", "photo", "used", "using", "use", "completely",
        "efficiently", "break", "down", "making", "make", "made", "real", "actual", "new",
        "latest", "huge", "editorial", "lifestyle", "hands", "desk", "hardware", "architecture",
        "detail", "comparison", "scientists", "researchers", "people",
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
    is_space_query = any(w in search_q.lower() for w in ("space", "telescope", "galaxy", "planet", "orbit", "satellite", "nasa", "rocket"))
    bad_titles = (
        "icon", "logo", "diagram", "chart", "flag", ".svg",
        "fakulti", "faculty", "building", "campus", "universit", "school",
        "street", "road", "parking", "sign", "facade", "plaza", "station",
        "museum", "hospital", "map", "poster", "flyer", "wall",
        "screenshot", "css", "html", "stylesheet", "bootstrap", "code_snippet",
        "wordpress", "php", "syntax", "source_code", "jquery", "javascript", "laravel",
        "disc", "album", "vinyl", "cover", "label", "stamp", "postcard",
        "certificate", "scan", "conference", "podium", "lecture", "panel", "group", "people", "crowd", "tour", "visitor", "office", "lawn", "exterior", "headquarters", "observatory",
        "building", "tower", "facade", "plaza", "campus", "sony", "corporate", "mall", "street",
        "church", "cathedral", "chapel", "temple", "mosque", "abbey", "altar", "butterfly", "moth", "insect", "beetle", "animal", "bird", "fish", "contour", "topograph", "elevation", "geolog", "census", "chart",
        "flower", "blossom", "petal", "plant", "garden", "tree", "leaf", "flora", "botan",
        "rubik", "puzzle", "cube", "doll", "anime", "manga", "cosplay", "cartoon", "avatar",
        "snowglobe", "christmas", "snowman", "toy", "ornament", "clipart",
        "barcode", "qrcode", "text_", "watermark", "template", "jupiter", "saturn",
    )
    if not is_space_query:
        bad_titles = (*bad_titles, "milky_way", "milky way", "night_sky", "night sky", "nebula", "starfield", "constellation", "galaxy")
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
                    # Require at least one concrete topic noun in the filename/title so Wikimedia never returns churches/maps/insects
                    req_noun_tokens = [t for t in search_q.lower().split() if len(t) >= 4 and t not in {"dark", "night", "studio", "modern", "space", "deep", "full"}]
                    if req_noun_tokens and not any(tok in title_low for tok in req_noun_tokens):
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
                    if not _try_reserve_url(seen_urls, dedupe_key, dl_url):
                        continue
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
            req_tokens = [w for w in search_q.split() if len(w) >= 4 and w not in {"dark", "night", "studio", "modern"}]
            dl_attempts = 0
            for q_try in query_variants[:2]:
                if len(collected) >= max_images or dl_attempts >= 4:
                    break
                try:
                    resp = client.get(
                        "https://api.openverse.org/v1/images/",
                        params={
                            "q": q_try,
                            "page_size": 10,
                            "category": "photograph",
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
                        bad_ov = (
                            "toddler", "baby", "selfie", "font awesome", "icon",
                            "anime", "manga", "cosplay", "doll", "figurine", "cartoon", "illustration", "drawing", "meme",
                        )
                        if not is_space_query:
                            bad_ov = (*bad_ov, "milky way", "night sky", "starfield", "galaxy", "nebula", "astro")
                        if any(bad in meta_txt for bad in bad_ov):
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


def _normalize_video_to_portrait(
    raw_mp4: Path, out_mp4: Path, duration_limit: float = 12.0
) -> Path:
    """Strip audio and normalize stock/AI video into 1080x1920@30fps yuv420p MP4."""
    import shutil
    import subprocess

    if not raw_mp4.exists() or raw_mp4.stat().st_size < 32_768:
        if raw_mp4 != out_mp4:
            shutil.copy2(raw_mp4, out_mp4)
        return out_mp4

    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1,fps=30,"
        "eq=contrast=1.03:saturation=1.06,format=yuv420p"
    )
    dur_cap = f"{max(3.0, min(16.0, float(duration_limit))):.2f}"
    for codec, extra in (
        ("h264_videotoolbox", ["-b:v", "7M"]),
        ("libx264", ["-preset", "veryfast", "-crf", "20"]),
    ):
        cmd = [
            "ffmpeg", "-y", "-i", str(raw_mp4),
            "-t", dur_cap,
            "-vf", vf,
            "-an", "-c:v", codec, *extra,
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True)
        if res.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 8192:
            if raw_mp4 != out_mp4:
                raw_mp4.unlink(missing_ok=True)
            return out_mp4
    if raw_mp4 != out_mp4 and not out_mp4.exists():
        shutil.copy2(raw_mp4, out_mp4)
    return out_mp4


_OFFTOPIC_PIXABAY_TAGS = {
    "flower", "flowers", "dandelion", "blossom", "petal", "rose", "tulip", "garden",
    "butterfly", "insect", "bee", "cat", "kitten", "dog", "puppy", "pet", "bird",
    "food", "recipe", "cooking", "cake", "baking", "coffee", "tea", "wine",
    "wedding", "bride", "couple", "kiss", "romance", "valentines", "christmas", "santa",
    "halloween", "baby", "newborn", "yoga", "makeup", "nail", "haircut", "fashion",
    "whatsapp", "snapchat", "tiktok", "facebook", "instagram", "emoji", "smiley",
}


def _score_pixabay_hit(hit: dict[str, Any], search_q: str, topic_hint: str = "") -> int:
    """Rank Pixabay video candidates by tag relevance, avoiding off-topic clips like flowers on tech news."""
    tags_raw = str(hit.get("tags") or "").lower()
    tags_words = {w for w in re.findall(r"[a-z]{3,}", tags_raw)}
    hay = f"{search_q} {topic_hint}".lower()
    q_words = {w for w in re.findall(r"[a-z]{3,}", hay)}
    if not (q_words & _OFFTOPIC_PIXABAY_TAGS) and (tags_words & _OFFTOPIC_PIXABAY_TAGS):
        return -100
    score = len(tags_words & q_words) * 20
    # Slight bonus for portrait/vertical clips & longer smooth clips
    videos_map = hit.get("videos") or {}
    cand = videos_map.get("large") or videos_map.get("medium") or {}
    w = int(cand.get("width") or 0)
    h = int(cand.get("height") or 0)
    if h > w > 0:
        score += 12
    elif w >= 1280:
        score += 6
    dur = int(hit.get("duration") or 0)
    if 6 <= dur <= 45:
        score += 5
    return score


def _fetch_nasa_video(
    query: str,
    out_dir: Path,
    scene_id: int,
    exclude_urls: set[str] | None = None,
) -> dict[str, Any] | None:
    """Fetch public-domain HD space/science/earth videos from NASA Image & Video Library (FREE, zero API key)."""
    low = query.lower()
    space_triggers = (
        "space", "moon", "lunar", "supermoon", "eclipse", "rocket", "starship", "spacex",
        "nasa", "mars", "orbit", "satellite", "telescope", "galaxy", "nebula", "planet",
        "earth", "asteroid", "comet", "solar", "astronaut", "cosmos", "launch",
    )
    if not any(k in low for k in space_triggers):
        return None

    search_q = _extract_stock_query(query)
    seen_urls: set[str] = exclude_urls if exclude_urls is not None else set()
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0, connect=5.0), follow_redirects=True) as client:
            resp = client.get(
                "https://images-api.nasa.gov/search",
                params={"q": search_q, "media_type": "video", "page_size": 10},
            )
            if resp.status_code != 200:
                return None
            items = ((resp.json().get("collection") or {}).get("items")) or []
            for item in items:
                data_obj = (item.get("data") or [{}])[0]
                nasa_id = str(data_obj.get("nasa_id") or "").strip()
                if not nasa_id:
                    continue
                nasa_meta = f"{nasa_id} {data_obj.get('title') or ''}".lower()
                if any(
                    bad in nasa_meta
                    for bad in (
                        "logo", "bumper", "music", "intro", "outro", "credits",
                        "interview", "speech", "briefing", "conference", "panel", "podcast",
                    )
                ):
                    continue
                src_key = f"nasa://{nasa_id}"
                if not _try_reserve_url(seen_urls, src_key):
                    continue
                coll_href = str(item.get("href") or "")
                if not coll_href.startswith("http"):
                    continue
                assets_r = client.get(coll_href)
                if assets_r.status_code != 200:
                    continue
                mp4_urls = [
                    str(u) for u in assets_r.json()
                    if isinstance(u, str) and u.lower().endswith(".mp4") and ("~small" in u or "~medium" in u or "~mobile" in u or "~orig" in u)
                ]
                # Prefer medium (~720p) for fast M1 download & crisp 1080x1920 upscale
                mp4_urls.sort(key=lambda u: 0 if "~medium" in u else (1 if "~small" in u else (2 if "~mobile" in u else 3)))
                if not mp4_urls:
                    continue
                dl_url = mp4_urls[0]
                raw_path = out_dir / f"nasa_{nasa_id}_raw.mp4"
                out_path = out_dir / f"nasa_{nasa_id}.mp4"
                dl_bytes = _download_bytes_with_deadline(client, dl_url, max_bytes=14_000_000, deadline_sec=9.0)
                if not dl_bytes or len(dl_bytes) < 30_000:
                    continue
                raw_path.write_bytes(dl_bytes)
                _normalize_video_to_portrait(raw_path, out_path, duration_limit=12.0)
                if out_path.exists() and out_path.stat().st_size > 20_000:
                    _record_asset(
                        scene_id=scene_id,
                        asset_type="video",
                        path=out_path,
                        license_type="nasa_public_domain",
                        source_url=src_key,
                    )
                    return {
                        "path": str(out_path),
                        "kind": "video",
                        "license": "nasa_public_domain",
                        "source": "nasa",
                    }
    except Exception:
        return None
    return None


def _fetch_pixabay_vertical(
    query: str,
    out_dir: Path,
    scene_id: int,
    exclude_urls: set[str] | None = None,
) -> dict[str, Any] | None:
    """Fetch free HD video from Pixabay API using tag-relevance scoring (no Pexels key required)."""
    api_key = get_runtime_setting("PIXABAY_API_KEY", settings.pixabay_api_key).strip()
    if not api_key:
        return None

    seen_urls: set[str] = exclude_urls if exclude_urls is not None else set()
    primary_q = _extract_stock_query(query)
    queries = [primary_q, *FALLBACK_VIDEO_QUERIES[:2]]
    try:
        with httpx.Client(timeout=httpx.Timeout(18.0, connect=6.0), follow_redirects=True) as client:
            for q in queries:
                if not q:
                    continue
                resp = client.get(
                    "https://pixabay.com/api/videos/",
                    params={
                        "key": api_key,
                        "q": q,
                        "per_page": 20,
                        "safesearch": "true",
                    },
                )
                resp.raise_for_status()
                raw_hits = list(resp.json().get("hits", []))
                scored_hits = [
                    (_score_pixabay_hit(h, q, query), h) for h in raw_hits
                ]
                # Drop blatantly off-topic clips (e.g. flowers/cats on tech/holiday news)
                scored_hits = [pair for pair in scored_hits if pair[0] >= 0]
                scored_hits.sort(key=lambda pair: pair[0], reverse=True)
                for _sc, hit in scored_hits:
                    vid_page = str(hit.get("pageURL") or f"pixabay://{hit.get('id')}")
                    if not _try_reserve_url(seen_urls, vid_page):
                        continue
                    videos_map = hit.get("videos") or {}
                    candidate = (
                        videos_map.get("medium")
                        or videos_map.get("small")
                        or videos_map.get("large")
                    )
                    if not candidate or not candidate.get("url"):
                        continue
                    if int(candidate.get("size") or 0) > 18_000_000:
                        candidate = videos_map.get("small") or candidate
                    dl_url = str(candidate["url"])
                    raw_path = out_dir / f"pixabay_{hit['id']}_raw.mp4"
                    out_path = out_dir / f"pixabay_{hit['id']}.mp4"
                    if not out_path.exists():
                        dl_bytes = _download_bytes_with_deadline(client, dl_url, max_bytes=18_000_000, deadline_sec=12.0)
                        if not dl_bytes:
                            continue
                        raw_path.write_bytes(dl_bytes)
                        _normalize_video_to_portrait(raw_path, out_path, duration_limit=12.0)
                    _record_asset(
                        scene_id=scene_id,
                        asset_type="video",
                        path=out_path,
                        license_type="pixabay_free_license",
                        source_url=vid_page,
                    )
                    return {
                        "path": str(out_path),
                        "kind": "video",
                        "license": "pixabay_free_license",
                        "source": "pixabay",
                    }
    except Exception:
        return None
    return None


def _fetch_gemini_omni_clip(
    scene: dict[str, Any],
    out_dir: Path,
    first_frame_path: Path | None = None,
) -> dict[str, Any] | None:
    """Generate a cinema-grade 9:16 video hook/climax clip via Gemini Omni 1.2 Flash with zero crash risk."""
    enable_omni = get_runtime_setting(
        "ENABLE_GEMINI_OMNI", "true" if settings.enable_gemini_omni else "false"
    ).strip().lower() in {"1", "true", "yes", "on"}
    if not enable_omni or not ai_router.has_gemini():
        return None

    scene_id = int(scene["id"])
    order_no = int(scene.get("order_no") or 1)
    res_val = get_runtime_setting("OMNI_VIDEO_RESOLUTION", settings.omni_video_resolution).strip() or "720p"
    dur_sec = max(4, min(8, int(round(float(scene.get("duration_sec") or 5.0)))))
    raw_mp4 = out_dir / f"omni_{scene_id}_{order_no:02d}_raw.mp4"
    out_mp4 = out_dir / f"omni_{scene_id}_{order_no:02d}.mp4"

    if out_mp4.exists() and out_mp4.stat().st_size > 16_384:
        return {
            "path": str(out_mp4),
            "kind": "video",
            "license": "gemini_omni_generated",
            "source": "omni",
        }

    visual_desc = str(scene.get("visual_prompt") or scene.get("on_screen_headline") or "Modern technology laboratory").strip()
    cinema_prompt = (
        f"Continuous, unbroken vertical 9:16 cinema camera shot, no scene cuts, shallow depth of field, "
        f"dramatic studio rim lighting, realistic textures, no text overlays, no watermarks: {visual_desc}"
    )
    try:
        ai_router.gemini_generate_video_clip(
            prompt=cinema_prompt,
            out_mp4=raw_mp4,
            duration_sec=dur_sec,
            aspect_ratio="9:16",
            resolution=res_val,
            first_frame_path=first_frame_path,
        )
        _normalize_video_to_portrait(raw_mp4, out_mp4, duration_limit=float(dur_sec + 1))
        _record_asset(
            scene_id=scene_id,
            asset_type="video",
            path=out_mp4,
            license_type="gemini_omni_generated",
            source_url=f"omni://{get_model('video')}",
        )
        return {
            "path": str(out_mp4),
            "kind": "video",
            "license": "gemini_omni_generated",
            "source": "omni",
        }
    except Exception:
        raw_mp4.unlink(missing_ok=True)
        return None


def fetch_scene_broll_pack(
    scene: dict[str, Any],
    count: int = 3,
    palette: dict[str, str] | None = None,
    exclude_urls: set[str] | None = None,
    allow_omni: bool = False,
    realism_tier: str | None = None,
) -> list[dict[str, Any]]:
    """Resolve real HD video (Gemini Omni 1.2 Flash -> Pexels -> Pixabay -> Wikimedia) or stock photos."""
    scene_id = int(scene["id"])
    order_no = int(scene.get("order_no") or 1)
    stock_dir = settings.assets_dir / "stock" / f"script_{scene['script_id']}"
    stock_dir.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []

    # Never repeat the same opening hook image/clip across consecutive Reels
    hook_hist_path = settings.assets_dir / "stock" / "_recent_hooks.json"
    merged_exclude: set[str] = set(exclude_urls or set())
    recent_hooks: list[str] = []
    if order_no == 1 and hook_hist_path.exists():
        try:
            recent_hooks = [str(x) for x in json.loads(hook_hist_path.read_text(encoding="utf-8")) if x]
            merged_exclude.update(recent_hooks[-20:])
        except Exception:
            recent_hooks = []

    def _record_hook_item(chosen: dict[str, Any]) -> None:
        if order_no != 1:
            return
        sig = str(chosen.get("source_url") or Path(str(chosen.get("path") or "")).name).strip()
        if not sig:
            return
        try:
            updated = [x for x in recent_hooks if x != sig][-19:] + [sig]
            hook_hist_path.write_text(json.dumps(updated), encoding="utf-8")
        except Exception:
            pass

    effective_tier = (
        realism_tier
        or get_runtime_setting("VIDEO_REALISM_TIER", settings.video_realism_tier)
        or "hybrid_cinema_hook"
    ).strip()

    if allow_omni and effective_tier != "stock_free":
        omni_vid = _fetch_gemini_omni_clip(scene, stock_dir)
        if omni_vid:
            _record_hook_item(omni_vid)
            items.append(omni_vid)
            return items

    nasa_vid = _fetch_nasa_video(
        scene["visual_prompt"], stock_dir, scene_id, exclude_urls=merged_exclude
    )
    if nasa_vid:
        _record_hook_item(nasa_vid)
        items.append(nasa_vid)
        return items

    pixabay = _fetch_pixabay_vertical(
        scene["visual_prompt"], stock_dir, scene_id, exclude_urls=merged_exclude
    )
    if pixabay:
        _record_hook_item(pixabay)
        items.append(pixabay)
        return items

    pexels = _fetch_pexels_vertical(
        scene["visual_prompt"], stock_dir, scene_id, exclude_urls=merged_exclude
    )
    if pexels:
        p_path = Path(pexels["path"])
        norm_p = p_path.with_name(f"{p_path.stem}_norm.mp4")
        if p_path.exists() and p_path.stat().st_size >= 32_768 and not norm_p.exists():
            _normalize_video_to_portrait(p_path, norm_p, duration_limit=12.0)
            pexels["path"] = str(norm_p)
        pexels.setdefault("source", "pexels")
        _record_hook_item(pexels)
        items.append(pexels)
        return items

    wiki_vid = _fetch_wikimedia_video(
        scene["visual_prompt"], stock_dir, scene_id, exclude_urls=merged_exclude
    )
    if wiki_vid:
        wiki_vid.setdefault("source", "wikimedia")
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
