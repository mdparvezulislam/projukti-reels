"""Auto-Evolving Dynamic 3D World & Style Registry.

Whenever a reel arrives with a genuinely NEW topic/category outside the built-in
12 worlds (e.g. EV automotive, agriculture, travel/visa, law/court, real estate,
weather, startups, entertainment, gadget reviews), this module automatically:
  1. Checks saved auto-generated worlds in `db/dynamic_worlds.json` for keyword match.
  2. If still unmatched, generates a bespoke, high-contrast world preset + Bangla/English
     badge + typography/headline style + 3D floor backdrop + badge chrome + caption theme
     via Gemini (`fast`), Ollama (`qwen3.5:4b`), or deterministic offline synthesis.
  3. Validates all hex colors and luminance contrast, persists atomically to
     `db/dynamic_worlds.json`, and returns both the preset & style pack.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.ai_router import ai_router
from core.config import settings
from core.model_registry import get_model

HeadlineStyle = Literal[
    "marker_highlight",
    "underline_ribbon",
    "neon_glow_accent",
    "stamp_box",
    "kinetic_outline",
    "editorial_split",
]
BackdropStyle = Literal[
    "editorial_grid",
    "radar_rings",
    "dot_matrix",
    "horizon_glow",
    "blueprint_cross",
    "clean_paper",
]
BadgeStyle = Literal[
    "pill_glass",
    "stamp_solid",
    "bracket_hud",
    "ribbon_cut",
    "chip_outline",
]
SfxType = Literal["click", "pop", "whoosh", "page_flip", "data_beep", "boom"]

_SAFE_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_SAFE_SLUG = re.compile(r"[^a-z0-9_]+")
_LOCK = threading.Lock()


class AutoWorldSpec(BaseModel):
    world_slug: str = Field(..., min_length=3, max_length=32)
    badge_bn: str = Field(..., min_length=2, max_length=24)
    badge_en: str = Field(..., min_length=2, max_length=24)
    keywords: list[str] = Field(default_factory=list, min_length=2, max_length=12)
    is_light: bool = False
    bg_a: str = "#0C1426"
    bg_b: str = "#162444"
    bg_c: str = "#1E3A5F"
    accent: str = "#38BDF8"
    accent2: str = "#FACC15"
    text_color: str = "#F8FAFC"
    muted_color: str = "#CBD5E1"
    headline_style: HeadlineStyle = "editorial_split"
    backdrop_style: BackdropStyle = "dot_matrix"
    badge_style: BadgeStyle = "chip_outline"
    sfx: SfxType = "pop"
    caption_accent: str = "#38BDF8"
    caption_text_on_active: str = "#07101C"
    caption_pill_bg: str = "rgba(8, 16, 30, 0.90)"


_DETERMINISTIC_SWATCHES: tuple[dict[str, Any], ...] = (
    {
        "is_light": False, "bg_a": "#0E1324", "bg_b": "#182240", "bg_c": "#263664",
        "accent": "#60A5FA", "accent2": "#F472B6", "text_color": "#F8FAFC", "muted_color": "#CBD5E1",
        "headline_style": "neon_glow_accent", "backdrop_style": "radar_rings", "badge_style": "bracket_hud",
        "sfx": "whoosh", "caption_accent": "#60A5FA", "caption_text_on_active": "#061020",
        "caption_pill_bg": "rgba(10, 16, 34, 0.90)",
    },
    {
        "is_light": True, "bg_a": "#F5F2EB", "bg_b": "#E8E1D3", "bg_c": "#FFFFFF",
        "accent": "#C2410C", "accent2": "#0F766E", "text_color": "#1C1917", "muted_color": "#57534E",
        "headline_style": "underline_ribbon", "backdrop_style": "clean_paper", "badge_style": "stamp_solid",
        "sfx": "page_flip", "caption_accent": "#FB923C", "caption_text_on_active": "#1C0E06",
        "caption_pill_bg": "rgba(26, 18, 14, 0.92)",
    },
    {
        "is_light": False, "bg_a": "#140D20", "bg_b": "#231638", "bg_c": "#382259",
        "accent": "#C084FC", "accent2": "#2DD4BF", "text_color": "#FAF5FF", "muted_color": "#DDD6FE",
        "headline_style": "kinetic_outline", "backdrop_style": "horizon_glow", "badge_style": "pill_glass",
        "sfx": "pop", "caption_accent": "#C084FC", "caption_text_on_active": "#140826",
        "caption_pill_bg": "rgba(18, 10, 30, 0.90)",
    },
    {
        "is_light": True, "bg_a": "#ECF8F5", "bg_b": "#D3EDE6", "bg_c": "#FFFFFF",
        "accent": "#0F766E", "accent2": "#D97706", "text_color": "#0A231F", "muted_color": "#2E5A53",
        "headline_style": "editorial_split", "backdrop_style": "dot_matrix", "badge_style": "chip_outline",
        "sfx": "click", "caption_accent": "#2DD4BF", "caption_text_on_active": "#04201C",
        "caption_pill_bg": "rgba(8, 26, 22, 0.90)",
    },
    {
        "is_light": False, "bg_a": "#1C1208", "bg_b": "#2E1E0C", "bg_c": "#4A3012",
        "accent": "#F59E0B", "accent2": "#38BDF8", "text_color": "#FFFBEB", "muted_color": "#FDE68A",
        "headline_style": "stamp_box", "backdrop_style": "blueprint_cross", "badge_style": "ribbon_cut",
        "sfx": "boom", "caption_accent": "#F59E0B", "caption_text_on_active": "#140C02",
        "caption_pill_bg": "rgba(24, 16, 8, 0.92)",
    },
    {
        "is_light": True, "bg_a": "#FDF2F8", "bg_b": "#F7DAE9", "bg_c": "#FFFFFF",
        "accent": "#BE185D", "accent2": "#1D4ED8", "text_color": "#1F0A14", "muted_color": "#6B2A48",
        "headline_style": "marker_highlight", "backdrop_style": "editorial_grid", "badge_style": "ribbon_cut",
        "sfx": "pop", "caption_accent": "#F472B6", "caption_text_on_active": "#1C0814",
        "caption_pill_bg": "rgba(26, 10, 18, 0.92)",
    },
)

_STOP_WORDS_BN = {"নিয়ে", "নিয়ে", "থেকে", "করল", "করেছে", "হবে", "জন্য", "কিভাবে", "কেন", "নতুন", "একটি", "এই", "ও", "আর", "বা", "এবং"}
_STOP_WORDS_EN = {"the", "and", "for", "with", "from", "that", "this", "how", "why", "new", "about", "what", "will", "your", "into"}


def _registry_path() -> Path:
    db_dir = Path(settings.sqlite_path).parent if getattr(settings, "sqlite_path", None) else Path("db")
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "dynamic_worlds.json"


def _hex_lum(hx: str) -> float:
    h = hx.lstrip("#")
    r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _sanitize_slug(raw: str) -> str:
    s = _SAFE_SLUG.sub("_", str(raw or "").strip().lower()).strip("_")
    return s[:28] if len(s) >= 3 else ""


def _sanitize_spec(spec: AutoWorldSpec) -> AutoWorldSpec:
    spec.world_slug = _sanitize_slug(spec.world_slug) or "custom_topic"
    spec.badge_en = str(spec.badge_en or "FEATURE DESK").strip().upper()[:24]
    spec.badge_bn = " ".join(str(spec.badge_bn or "বিশেষ ডেস্ক").strip().split())[:24]

    for field in ("bg_a", "bg_b", "bg_c", "accent", "accent2", "text_color", "muted_color", "caption_accent", "caption_text_on_active"):
        val = str(getattr(spec, field) or "").strip()
        if not _SAFE_HEX.match(val):
            fallback = "#F8FAFC" if field == "text_color" and not spec.is_light else "#141414" if field == "text_color" else "#38BDF8"
            setattr(spec, field, fallback)

    # Guarantee high contrast between text_color & bg_a
    bg_l = _hex_lum(spec.bg_a)
    spec.is_light = bg_l >= 0.55
    if spec.is_light and _hex_lum(spec.text_color) > 0.45:
        spec.text_color = "#141414"
        spec.muted_color = "#475569"
    elif (not spec.is_light) and _hex_lum(spec.text_color) < 0.55:
        spec.text_color = "#F8FAFC"
        spec.muted_color = "#CBD5E1"

    # Guarantee active caption text contrasts sharply against caption_accent
    if _hex_lum(spec.caption_accent) >= 0.52 and _hex_lum(spec.caption_text_on_active) > 0.45:
        spec.caption_text_on_active = "#0F172A"
    elif _hex_lum(spec.caption_accent) < 0.52 and _hex_lum(spec.caption_text_on_active) < 0.55:
        spec.caption_text_on_active = "#FFFFFF"

    kws = []
    seen: set[str] = set()
    for kw in spec.keywords:
        c = str(kw or "").strip().lower()
        if len(c) >= 2 and c not in seen:
            kws.append(c)
            seen.add(c)
    spec.keywords = kws[:12]
    return spec


def load_dynamic_worlds() -> dict[str, dict[str, Any]]:
    p = _registry_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_dynamic_world(entry: dict[str, Any]) -> None:
    p = _registry_path()
    slug = str(entry.get("world") or "").strip()
    if not slug:
        return
    with _LOCK:
        cur = load_dynamic_worlds()
        cur[slug] = entry
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)


def to_preset_and_style_pack(spec: AutoWorldSpec) -> dict[str, Any]:
    return {
        "world": spec.world_slug,
        "bg_a": spec.bg_a,
        "bg_b": spec.bg_b,
        "bg_c": spec.bg_c,
        "accent": spec.accent,
        "accent2": spec.accent2,
        "text_color": spec.text_color,
        "muted_color": spec.muted_color,
        "is_light": bool(spec.is_light),
        "sfx": spec.sfx,
        "badge_bn": spec.badge_bn,
        "badge_en": spec.badge_en,
        "exposure": 1.02 if spec.is_light else 1.16,
        "keywords": list(spec.keywords),
        "auto_generated": True,
        "style_pack": {
            "name": f"auto_{spec.world_slug}",
            "headline_style": spec.headline_style,
            "backdrop_style": spec.backdrop_style,
            "badge_style": spec.badge_style,
            "layout_cycle": ["hero_low", "editorial_top", "stat_split", "quote_float"],
            "caption_accent": spec.caption_accent,
            "caption_text_on_active": spec.caption_text_on_active,
            "caption_pill_bg": spec.caption_pill_bg,
        },
    }


def match_saved_dynamic_world(title: str, genre: str = "", category: str = "") -> tuple[str, dict[str, Any]] | None:
    """Return an existing auto-generated world if its keywords/slug match this topic."""
    saved = load_dynamic_worlds()
    if not saved:
        return None
    low = f"{title} {genre}".lower()
    for slug, entry in saved.items():
        kws = [str(k).lower() for k in (entry.get("keywords") or []) if len(str(k).strip()) >= 2]
        if kws and any(k in low for k in kws):
            return slug, entry
    cat = str(category or "").strip().lower()
    if cat in saved:
        return cat, saved[cat]
    return None


def _extract_topic_keywords(title: str, category: str = "") -> list[str]:
    clean = re.sub(r"[!?।,:;\"'()\[\]{}|/]+", " ", f"{title} {category}").lower()
    toks: list[str] = []
    seen: set[str] = set()
    for w in clean.split():
        if len(w) < 3 or w in _STOP_WORDS_BN or w in _STOP_WORDS_EN or w in seen:
            continue
        toks.append(w)
        seen.add(w)
        if len(toks) >= 8:
            break
    return toks or ["topic", "update"]


def _build_deterministic_world(title: str, genre: str, category: str) -> AutoWorldSpec:
    kws = _extract_topic_keywords(title, category)
    cat_slug = _sanitize_slug(category)
    seed_key = cat_slug if (cat_slug and cat_slug not in {"all", "general", "news", "tech"}) else "_".join(kws[:2])
    digest = hashlib.sha256(f"{seed_key}|{title}".encode()).hexdigest()
    swatch = _DETERMINISTIC_SWATCHES[int(digest[:4], 16) % len(_DETERMINISTIC_SWATCHES)]

    en_slug = cat_slug if (cat_slug and cat_slug not in {"all", "general", "news", "tech"}) else f"topic_{digest[:6]}"
    # Build crisp Bangla badge from leading distinctive Bangla word(s)
    bn_words = [w for w in re.sub(r"[!?।,:;\"'()\[\]{}]+", " ", title).split() if re.search(r"[\u0980-\u09FF]", w) and w not in _STOP_WORDS_BN]
    badge_bn = " ".join(bn_words[:2]) if bn_words else "বিশেষ ডেস্ক"
    badge_en = (en_slug.replace("_", " ").upper()[:22]) if not en_slug.startswith("topic_") else "SPECIAL DESK"

    return _sanitize_spec(
        AutoWorldSpec(
            world_slug=en_slug,
            badge_bn=badge_bn,
            badge_en=badge_en,
            keywords=kws,
            **swatch,
        )
    )


def get_or_create_dynamic_world(
    title: str,
    genre: str = "tech",
    category: str = "",
    *,
    existing_keys: set[str] | None = None,
    mode: Literal["auto", "ollama", "gemini", "off"] = "auto",
) -> tuple[str, dict[str, Any]]:
    """Find a matching saved dynamic world OR auto-create and persist a brand-new bespoke world."""
    hit = match_saved_dynamic_world(title, genre=genre, category=category)
    if hit is not None:
        return hit

    spec: AutoWorldSpec | None = None
    prompt = (
        f"Create a BRAND-NEW visual broadcast category theme for this video topic:\n"
        f"TITLE: {title}\nGENRE: {genre}\nCATEGORY_HINT: {category}\n\n"
        "Return strict JSON matching AutoWorldSpec:\n"
        "- `world_slug`: short snake_case English slug representing the topic domain (e.g. `ev_automotive`, `agri_tech`, `travel_visa`, `law_court`, `gadget_review`, `weather_alert`, `cinema_ent`).\n"
        "- `badge_bn`: crisp 2-word natural Bangla desk label (e.g. `অটো ডেস্ক`, `কৃষি প্রযুক্তি`, `ভ্রমণ ও ভিসা`).\n"
        "- `badge_en`: crisp 2-word uppercase English desk label.\n"
        "- `keywords`: 6-10 lowercase Bangla & English trigger keywords for this domain so future similar topics reuse this world.\n"
        "- Distinct harmonious hex colors (`#RRGGBB`) with strong contrast between `text_color` and `bg_a`.\n"
        "- Pick fitting `headline_style`, `backdrop_style`, `badge_style`, `sfx`, and matching `caption_accent`."
    )

    if mode in {"auto", "gemini"} and ai_router.has_gemini():
        try:
            spec = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=AutoWorldSpec,
                model=get_model("fast"),
                system_instruction="Output ONLY valid JSON matching AutoWorldSpec with crisp Bangla badge and strong color contrast.",
            )
        except Exception:
            spec = None

    if spec is None and mode in {"auto", "ollama"}:
        raw_ol = ai_router.ollama_generate_json(
            prompt=prompt,
            system="Output ONLY valid JSON matching the schema.",
            json_schema=AutoWorldSpec.model_json_schema(),
            timeout=35.0,
            temperature=0.45,
        )
        if raw_ol:
            try:
                spec = AutoWorldSpec.model_validate(raw_ol)
            except Exception:
                spec = None

    if spec is None:
        spec = _build_deterministic_world(title, genre, category)
    else:
        spec = _sanitize_spec(spec)
        if not spec.keywords:
            spec.keywords = _extract_topic_keywords(title, category)

    # Avoid clobbering built-in preset keys
    reserved = set(existing_keys or set())
    if spec.world_slug in reserved:
        spec.world_slug = f"{spec.world_slug[:22]}_dyn"

    entry = to_preset_and_style_pack(spec)
    _save_dynamic_world(entry)
    return spec.world_slug, entry
