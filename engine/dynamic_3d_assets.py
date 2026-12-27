"""Hybrid Gemini <-> Ollama Dynamic 3D Scene Art & Extruded SVG Icon Generator.

Generates unique per-script / per-scene:
  1. Clean filled vector SVG icon paths -> extruded into real 3D metal/glass/glow
     meshes by Three.js `SVGLoader` + `ExtrudeGeometry`.
  2. Composable 3D prop specifications (`box`, `sphere`, `torus`, `octahedron`, etc.)
     so every reel looks bespoke and never repeats the same static template.
  3. Story-matched color accents, camera choreography, and real photo queries.

8 GB Mac mini M1 RAM Safety:
  - Uses `core.ai_router.ai_router.ollama_generate_json(...)` which sends
    `keep_alive: 0` and explicitly unloads the 4 GB `qwen3.5:4b` model before
    Playwright Chromium + Three.js + FFmpeg start rendering.
  - Strictly validates and sanitizes every SVG path and prop spec; falls back to
    curated procedural SVG icons if an LLM emits invalid geometry.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.ai_router import ai_router
from core.config import settings

VALID_WORLDS: tuple[str, ...] = (
    "ai_tech",
    "cyber_security",
    "science_space",
    "coding_diy",
    "geo_map_whatif",
    "health_facts",
    "sports_viral",
    "protocol_discipline",
    "editorial_news",
)

VALID_CAMERAS: tuple[str, ...] = (
    "orbit_push",
    "crane_reveal",
    "iso_sweep",
    "dolly_side",
    "spiral_rise",
    "hero_pullback",
)

VALID_VISUAL_MODES: tuple[str, ...] = (
    "cinema_live_bleed",
    "doc_vector_stage",
    "data_spotlight",
    "split_editorial",
    "threejs_hero_world",
    "kinetic_quote",
)

_SAFE_PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9eE\s,.\-+]+$")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_DANGEROUS_SVG_RE = re.compile(
    r"(<\s*script\b.*?<\s*/\s*script\s*>|<\s*foreignObject\b.*?<\s*/\s*foreignObject\s*>"
    r"|<\s*image\b[^>]*>|on[a-z]+\s*=\s*['\"][^'\"]*['\"]|javascript\s*:|https?\s*://)",
    flags=re.IGNORECASE | re.DOTALL,
)


class SvgPathPart(BaseModel):
    d: str = Field(..., min_length=4, max_length=1800)
    fill: str = "#22D3EE"


class DynamicSvgIcon(BaseModel):
    name: str = "hero_icon"
    paths: list[SvgPathPart] = Field(default_factory=list, max_length=10)
    finish: Literal["metal", "glass", "matte", "neon"] = "metal"
    depth: float = Field(default=14.0, ge=6.0, le=26.0)
    bevel: float = Field(default=1.4, ge=0.4, le=2.4)
    spin_mode: Literal["turntable", "float", "pendulum", "pulse"] = "float"


class DynamicPropSpec(BaseModel):
    kind: Literal["box", "sphere", "icosahedron", "octahedron", "torus", "cylinder", "cone", "ring"] = "octahedron"
    pos: list[float] = Field(default_factory=lambda: [2.2, 0.4, -0.8], min_length=3, max_length=3)
    scale: list[float] = Field(default_factory=lambda: [0.45, 0.45, 0.45], min_length=3, max_length=3)
    rot: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)
    color: str = "#22D3EE"
    emissive: str = "#000000"
    emissive_intensity: float = Field(default=0.25, ge=0.0, le=1.6)
    metalness: float = Field(default=0.65, ge=0.0, le=1.0)
    roughness: float = Field(default=0.25, ge=0.05, le=1.0)
    orbit_speed: float = Field(default=0.35, ge=-1.5, le=1.5)
    float_amp: float = Field(default=0.18, ge=0.0, le=0.6)


class DynamicSceneArt(BaseModel):
    order_no: int
    world_key: str = "ai_tech"
    camera_rig: str = "orbit_push"
    visual_mode: str = "threejs_hero_world"
    scene_archetype: str = "hero_svg_studio"
    studio_tone: Literal["mustard", "obsidian"] = "mustard"
    accent: str = "#E11D48"
    accent2: str = "#F59E0B"
    mood_label: str = ""
    glb_asset: str = ""
    card_labels: list[str] = Field(default_factory=list, max_length=4)
    compare_left: str = ""
    compare_right: str = ""
    hero_keyword: str = ""
    hero_icon: DynamicSvgIcon = Field(default_factory=DynamicSvgIcon)
    rich_svg: str = ""
    props: list[DynamicPropSpec] = Field(default_factory=list, max_length=8)
    photo_query: str = ""
    use_photo_card: bool = False
    source_provider: str = "fallback"


class LocalSceneBlueprint(BaseModel):
    """Compact blueprint schema tailored for 4B local Ollama models (strict GBNF JSON grammar, no raw SVG XML)."""

    order_no: int
    world_key: Literal[
        "ai_tech",
        "cyber_security",
        "science_space",
        "coding_diy",
        "geo_map_whatif",
        "health_facts",
        "sports_viral",
        "protocol_discipline",
        "editorial_news",
    ] = "ai_tech"
    camera_rig: Literal[
        "orbit_push",
        "crane_reveal",
        "iso_sweep",
        "dolly_side",
        "spiral_rise",
        "hero_pullback",
    ] = "orbit_push"
    scene_archetype: Literal[
        "custom_svg_3d",
        "showcase_phone_3d",
        "workflow_hub_3d",
        "glb_showcase_3d",
        "unlocked_vault_3d",
        "orbital_rings_3d",
        "wave_area_3d",
        "prism_bars_3d",
        "glass_orb_pulse",
        "object_grid_4",
        "dials_control",
        "locked_tiles_free",
        "ui_waveform_card",
        "balance_scale_compare",
        "timeline_blocks",
        "rec_button_hook",
        "hero_svg_studio",
    ] = "custom_svg_3d"
    studio_tone: Literal["mustard", "obsidian"] = "mustard"
    glb_asset: Literal[
        "",
        "ai_neural_core",
        "cyber_shield",
        "chip_processor",
        "space_telescope",
        "globe_network",
        "rocket_launch",
        "trophy_crest",
        "vault_lock",
    ] = ""
    accent: str = "#E11D48"
    accent2: str = "#F59E0B"
    card_labels: list[str] = Field(default_factory=list, max_length=4)
    compare_left: str = ""
    compare_right: str = ""
    hero_keyword: str = ""
    photo_query: str = ""
    use_photo_card: bool = False


class LocalSceneBlueprintBundle(BaseModel):
    scenes: list[LocalSceneBlueprint] = Field(default_factory=list)


class DynamicScriptArtBundle(BaseModel):
    scenes: list[DynamicSceneArt] = Field(default_factory=list)


class BespokeSvgSceneItem(BaseModel):
    order_no: int
    concept_name: str = ""
    svg_markup: str = Field(default="", max_length=12000)


class BespokeSvgBatch(BaseModel):
    items: list[BespokeSvgSceneItem] = Field(default_factory=list)


# Clean, closed-fill procedural fallback SVGs on a 128x128 viewBox (never fail extrusion)
FALLBACK_ICON_PATHS: dict[str, list[dict[str, str]]] = {
    "ai_tech": [
        {"d": "M64 14 L108 38 L108 90 L64 114 L20 90 L20 38 Z", "fill": "#22D3EE"},
        {"d": "M64 36 L88 50 L88 78 L64 92 L40 78 L40 50 Z", "fill": "#A78BFA"},
    ],
    "cyber_security": [
        {"d": "M64 12 L106 28 L100 72 C96 94 82 108 64 118 C46 108 32 94 28 72 L22 28 Z", "fill": "#FF4D4D"},
        {"d": "M54 50 L74 50 L74 78 L54 78 Z", "fill": "#FBBF24"},
    ],
    "science_space": [
        {"d": "M64 16 C86 16 102 36 102 64 C102 92 86 112 64 112 C42 112 26 92 26 64 C26 36 42 16 64 16 Z", "fill": "#60A5FA"},
        {"d": "M64 4 L74 28 L98 30 L78 44 L84 68 L64 54 L44 68 L50 44 L30 30 L54 28 Z", "fill": "#FBBF24"},
    ],
    "coding_diy": [
        {"d": "M34 30 L94 30 L94 98 L34 98 Z", "fill": "#2DD4BF"},
        {"d": "M48 44 L80 44 L80 84 L48 84 Z", "fill": "#FB923C"},
        {"d": "M18 46 L32 46 L32 58 L18 58 Z", "fill": "#FB923C"},
        {"d": "M96 70 L110 70 L110 82 L96 82 Z", "fill": "#FB923C"},
    ],
    "geo_map_whatif": [
        {"d": "M64 12 C88 12 104 30 104 52 C104 82 64 118 64 118 C64 118 24 82 24 52 C24 30 40 12 64 12 Z", "fill": "#38BDF8"},
        {"d": "M64 34 C74 34 82 42 82 52 C82 62 74 70 64 70 C54 70 46 62 46 52 C46 42 54 34 64 34 Z", "fill": "#FDE047"},
    ],
    "health_facts": [
        {"d": "M64 108 L26 70 C14 58 14 38 26 28 C38 18 54 22 64 36 C74 22 90 18 102 28 C114 38 114 58 102 70 Z", "fill": "#0F766E"},
        {"d": "M56 46 L72 46 L72 82 L56 82 Z", "fill": "#EA580C"},
    ],
    "sports_viral": [
        {"d": "M36 18 L92 18 L86 64 C84 78 76 88 64 90 C52 88 44 78 42 64 Z", "fill": "#FACC15"},
        {"d": "M54 90 L74 90 L78 110 L50 110 Z", "fill": "#34D399"},
    ],
    "protocol_discipline": [
        {"d": "M64 14 L112 96 L84 96 L64 60 L44 96 L16 96 Z", "fill": "#F59E0B"},
        {"d": "M30 100 L98 100 L98 114 L30 114 Z", "fill": "#E4E4E7"},
    ],
    "editorial_news": [
        {"d": "M22 22 L106 22 L106 106 L22 106 Z", "fill": "#D93829"},
        {"d": "M34 38 L94 38 L94 56 L34 56 Z", "fill": "#FFE033"},
        {"d": "M34 66 L74 66 L74 88 L34 88 Z", "fill": "#F4EFE6"},
    ],
}


def _safe_hex(color: str, fallback: str) -> str:
    c = str(color or "").strip()
    return c if _HEX_RE.match(c) else fallback


def _clamp_vec3(vec: list[Any], lo: float, hi: float, fallback: list[float]) -> list[float]:
    if not isinstance(vec, list) or len(vec) != 3:
        return list(fallback)
    out: list[float] = []
    for i, val in enumerate(vec):
        try:
            f = float(val)
        except Exception:
            f = fallback[i]
        out.append(round(max(lo, min(hi, f)), 3))
    return out


def sanitize_svg_paths(paths: list[SvgPathPart], fallback_world: str, accent: str) -> list[SvgPathPart]:
    """Keep only valid closed SVG path strings with safe hex fills."""
    clean: list[SvgPathPart] = []
    for p in paths[:8]:
        d = re.sub(r"\s+", " ", str(p.d or "")).strip()
        if len(d) < 8 or not _SAFE_PATH_RE.match(d):
            continue
        if not any(ch in d for ch in ("M", "m")):
            continue
        if not (d.endswith("Z") or d.endswith("z")):
            d = d + " Z"
        clean.append(SvgPathPart(d=d, fill=_safe_hex(p.fill, accent)))
    if clean:
        return clean
    fb = FALLBACK_ICON_PATHS.get(fallback_world, FALLBACK_ICON_PATHS["ai_tech"])
    return [SvgPathPart(d=item["d"], fill=item["fill"]) for item in fb]


def build_clean_svg_string(icon: DynamicSvgIcon, fallback_world: str = "ai_tech", accent: str = "#22D3EE") -> str:
    """Serialize sanitized vector icon parts into a clean 128x128 SVG XML string for Three.js SVGLoader."""
    valid_parts = sanitize_svg_paths(icon.paths, fallback_world, accent)
    body = "".join(f'<path d="{p.d}" fill="{p.fill}" stroke="none"/>' for p in valid_parts)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">{body}</svg>'


def _strip_full_canvas_bg_rects(svg_str: str) -> str:
    """Remove opaque outer square/background <rect> wrappers that cause ugly double-box nesting inside our 3D glass card."""
    def _maybe_drop(m: re.Match[str]) -> str:
        tag = m.group(0)
        mw = re.search(r'\bwidth\s*=\s*["\']([0-9.]+)%?["\']', tag, re.IGNORECASE)
        mh = re.search(r'\bheight\s*=\s*["\']([0-9.]+)%?["\']', tag, re.IGNORECASE)
        if not mw or not mh:
            return tag
        w = float(mw.group(1))
        h = float(mh.group(1))
        is_pct_bg = "%" in mw.group(0) and w >= 85 and h >= 85
        is_abs_bg = ("%" not in mw.group(0)) and w >= 360 and h >= 360
        if is_pct_bg or is_abs_bg:
            # Drop only solid filled background rectangles (keep outlined frames with fill="none")
            if re.search(r'\bfill\s*=\s*["\']none["\']', tag, re.IGNORECASE):
                return tag
            return ""
        return tag

    return re.sub(r"<rect\b[^>]*/?>", _maybe_drop, svg_str, flags=re.IGNORECASE)


def sanitize_rich_svg(raw_svg: str, world_key: str, accent: str, accent2: str) -> str:
    """Validate and sanitize a rich multi-layer editorial SVG illustration (safe inline markup only, no dark wrapper boxes)."""
    s = str(raw_svg or "").strip()
    if "<svg" in s and "</svg>" in s and len(s) >= 120:
        s = _DANGEROUS_SVG_RE.sub("", s)
        # Keep only <svg>...</svg> block
        start = s.lower().find("<svg")
        end = s.lower().rfind("</svg>") + 6
        if 0 <= start < end:
            s = _strip_full_canvas_bg_rects(s[start:end])
            # Strip unsafe external xlink/href attributes while keeping internal url(#id) gradients
            s = re.sub(r'(?:xlink:)?href\s*=\s*["\'](?!#)[^"\']*["\']', "", s, flags=re.IGNORECASE)
            # Ensure responsive crisp fill scaling inside our 3D glass stage
            s = re.sub(r'\s(?:width|height)\s*=\s*["\'][0-9.]+(?:px)?["\']', "", s, count=2, flags=re.IGNORECASE)
            # Reject weak 1-2 primitive icons; require crisp multi-layer art!
            prim_count = len(re.findall(r"<(?:path|circle|rect|polygon|ellipse|line)\b", s, flags=re.IGNORECASE))
            if len(s) <= 14000 and prim_count >= 6 and "green screen" not in s.lower():
                return s
    return build_rich_fallback_svg(world_key, accent, accent2)


def build_rich_fallback_svg(world_key: str, accent: str = "#22D3EE", accent2: str = "#A78BFA") -> str:
    """Modern layered editorial vector SVG illustrations (gradients + depth + glow) per category."""
    if world_key == "science_space":
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300" fill="none">'
            f'<defs><linearGradient id="gw" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0%" stop-color="{accent}"/><stop offset="100%" stop-color="{accent2}"/></linearGradient>'
            f'<radialGradient id="rg" cx="50%" cy="50%" r="50%">'
            f'<stop offset="0%" stop-color="{accent}" stop-opacity="0.45"/><stop offset="100%" stop-color="{accent}" stop-opacity="0"/></radialGradient></defs>'
            f'<circle cx="210" cy="150" r="128" fill="url(#rg)"/>'
            f'<g stroke="url(#gw)" stroke-width="2" opacity="0.65">'
            f'<ellipse cx="210" cy="150" rx="145" ry="44" transform="rotate(-16 210 150)"/>'
            f'<ellipse cx="210" cy="150" rx="108" ry="30" transform="rotate(24 210 150)"/></g>'
            f'<g fill="url(#gw)" stroke="#FFF8DC" stroke-width="2.5" stroke-opacity="0.72">'
            f'<polygon points="210,82 238,98 238,130 210,146 182,130 182,98"/>'
            f'<polygon points="210,152 238,168 238,200 210,216 182,200 182,168" opacity="0.9"/>'
            f'<polygon points="154,117 182,133 182,165 154,181 126,165 126,133" opacity="0.88"/>'
            f'<polygon points="266,117 294,133 294,165 266,181 238,165 238,133" opacity="0.88"/></g>'
            f'<circle cx="210" cy="150" r="14" fill="#FFFBEB"/>'
            f'<circle cx="210" cy="150" r="26" stroke="#FFFBEB" stroke-width="1.5" stroke-dasharray="4 6" opacity="0.7"/>'
            f'<circle cx="92" cy="74" r="3" fill="#FFF"/><circle cx="332" cy="86" r="2.5" fill="{accent}"/>'
            f'<circle cx="318" cy="226" r="3.2" fill="#FFF"/><circle cx="108" cy="214" r="2" fill="{accent2}"/></svg>'
        )
    if world_key == "cyber_security":
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300" fill="none">'
            f'<defs><linearGradient id="cs" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0%" stop-color="{accent}"/><stop offset="100%" stop-color="{accent2}"/></linearGradient>'
            f'<radialGradient id="cr" cx="50%" cy="48%" r="48%">'
            f'<stop offset="0%" stop-color="{accent}" stop-opacity="0.38"/><stop offset="100%" stop-color="{accent}" stop-opacity="0"/></radialGradient></defs>'
            f'<circle cx="210" cy="150" r="126" fill="url(#cr)"/>'
            f'<path d="M210 38 L302 74 L290 166 C280 218 248 250 210 268 C172 250 140 218 130 166 L118 74 Z" fill="rgba(12,16,28,0.82)" stroke="url(#cs)" stroke-width="4"/>'
            f'<path d="M210 62 L278 90 L269 158 C262 198 238 224 210 238 C182 224 158 198 151 158 L142 90 Z" stroke="{accent}" stroke-width="1.5" stroke-dasharray="6 6" opacity="0.65"/>'
            f'<rect x="176" y="138" width="68" height="54" rx="12" fill="url(#cs)"/>'
            f'<path d="M190 138 V120 C190 107 200 98 210 98 C220 98 230 107 230 120 V138" stroke="#F8FAFC" stroke-width="7" stroke-linecap="round"/>'
            f'<circle cx="210" cy="161" r="7" fill="#0B0F1A"/><path d="M210 166 V178" stroke="#0B0F1A" stroke-width="5" stroke-linecap="round"/>'
            f'<line x1="78" y1="150" x2="122" y2="150" stroke="{accent}" stroke-width="2" opacity="0.7"/>'
            f'<line x1="298" y1="150" x2="342" y2="150" stroke="{accent2}" stroke-width="2" opacity="0.7"/></svg>'
        )
    if world_key == "health_facts":
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300" fill="none">'
            f'<defs><linearGradient id="hg" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0%" stop-color="{accent}"/><stop offset="100%" stop-color="{accent2}"/></linearGradient></defs>'
            f'<circle cx="210" cy="150" r="110" fill="{accent}" fill-opacity="0.10"/>'
            f'<path d="M210 242 C136 206 106 150 116 102 C126 56 170 50 210 92 C250 50 294 56 304 102 C314 150 284 206 210 242 Z" fill="url(#hg)" fill-opacity="0.92"/>'
            f'<path d="M126 152 H166 L184 114 L208 188 L228 134 L244 152 H294" stroke="#FFFDF9" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle cx="210" cy="150" r="126" stroke="{accent}" stroke-width="1.5" stroke-dasharray="8 8" opacity="0.42"/></svg>'
        )
    if world_key == "coding_diy":
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300" fill="none">'
            f'<defs><linearGradient id="cd" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0%" stop-color="{accent}"/><stop offset="100%" stop-color="{accent2}"/></linearGradient></defs>'
            f'<rect x="66" y="48" width="288" height="204" rx="20" fill="rgba(10,18,28,0.88)" stroke="url(#cd)" stroke-width="3"/>'
            f'<circle cx="96" cy="76" r="6" fill="#EF4444"/><circle cx="118" cy="76" r="6" fill="#F59E0B"/><circle cx="140" cy="76" r="6" fill="#22C55E"/>'
            f'<path d="M126 140 L102 162 L126 184" stroke="{accent}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M168 188 L194 134" stroke="#F8FAFC" stroke-width="6" stroke-linecap="round"/>'
            f'<path d="M224 140 L248 162 L224 184" stroke="{accent2}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<rect x="268" y="132" width="58" height="12" rx="6" fill="{accent}" opacity="0.85"/>'
            f'<rect x="268" y="156" width="42" height="12" rx="6" fill="{accent2}" opacity="0.65"/>'
            f'<rect x="268" y="180" width="50" height="12" rx="6" fill="#F8FAFC" opacity="0.45"/></svg>'
        )
    if world_key == "editorial_news":
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300" fill="none">'
            f'<rect x="86" y="48" width="256" height="212" rx="10" fill="#151412" opacity="0.14"/>'
            f'<rect x="74" y="36" width="256" height="212" rx="10" fill="#FFFDF8" stroke="#151412" stroke-width="4"/>'
            f'<rect x="96" y="60" width="128" height="24" rx="4" fill="{accent}"/>'
            f'<rect x="96" y="100" width="212" height="14" rx="4" fill="#151412"/>'
            f'<rect x="96" y="124" width="182" height="14" rx="4" fill="#151412" opacity="0.72"/>'
            f'<rect x="96" y="156" width="98" height="72" rx="6" fill="{accent2}" stroke="#151412" stroke-width="2.5"/>'
            f'<rect x="210" y="156" width="98" height="12" rx="4" fill="#524B42" opacity="0.5"/>'
            f'<rect x="210" y="178" width="84" height="12" rx="4" fill="#524B42" opacity="0.38"/>'
            f'<rect x="210" y="200" width="94" height="12" rx="4" fill="#524B42" opacity="0.28"/></svg>'
        )
    # Default: sleek neural/optical vision vector for ai_tech, geo_map_whatif, sports_viral, protocol_discipline
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 300" fill="none">'
        f'<defs><linearGradient id="ng" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{accent}"/><stop offset="100%" stop-color="{accent2}"/></linearGradient>'
        f'<radialGradient id="nr" cx="50%" cy="50%" r="48%">'
        f'<stop offset="0%" stop-color="{accent}" stop-opacity="0.42"/><stop offset="100%" stop-color="{accent}" stop-opacity="0"/></radialGradient></defs>'
        f'<circle cx="210" cy="150" r="126" fill="url(#nr)"/>'
        f'<g stroke="url(#ng)" stroke-width="2.5" opacity="0.82">'
        f'<line x1="112" y1="90" x2="210" y2="150"/><line x1="308" y1="90" x2="210" y2="150"/>'
        f'<line x1="104" y1="208" x2="210" y2="150"/><line x1="316" y1="208" x2="210" y2="150"/>'
        f'<line x1="112" y1="90" x2="308" y2="90" opacity="0.4"/><line x1="104" y1="208" x2="316" y2="208" opacity="0.4"/></g>'
        f'<rect x="164" y="104" width="92" height="92" rx="22" fill="rgba(8,14,28,0.9)" stroke="url(#ng)" stroke-width="4"/>'
        f'<circle cx="210" cy="150" r="24" stroke="#F8FAFC" stroke-width="3.5"/>'
        f'<circle cx="210" cy="150" r="9" fill="{accent}"/>'
        f'<circle cx="112" cy="90" r="12" fill="{accent}"/><circle cx="308" cy="90" r="12" fill="{accent2}"/>'
        f'<circle cx="104" cy="208" r="12" fill="{accent2}"/><circle cx="316" cy="208" r="12" fill="{accent}"/></svg>'
    )


VALID_ARCHETYPES: tuple[str, ...] = (
    "custom_svg_3d",
    "showcase_phone_3d",
    "workflow_hub_3d",
    "glb_showcase_3d",
    "unlocked_vault_3d",
    "rec_button_hook",
    "object_grid_4",
    "dials_control",
    "locked_tiles_free",
    "ui_waveform_card",
    "balance_scale_compare",
    "timeline_blocks",
    "orbital_rings_3d",
    "wave_area_3d",
    "prism_bars_3d",
    "glass_orb_pulse",
    "hero_svg_studio",
)

VALID_GLB_ASSETS: tuple[str, ...] = (
    "ai_neural_core",
    "cyber_shield",
    "chip_processor",
    "space_telescope",
    "globe_network",
    "rocket_launch",
    "trophy_crest",
    "vault_lock",
)


def _sanitize_scene_art(art: DynamicSceneArt, base_world: str, fallback_accent: str, fallback_accent2: str, provider: str) -> DynamicSceneArt:
    world_key = art.world_key if art.world_key in VALID_WORLDS else base_world
    cam_rig = art.camera_rig if art.camera_rig in VALID_CAMERAS else "orbit_push"
    visual_mode = "hybrid_photo_card" if (art.use_photo_card and str(art.photo_query or "").strip()) else "threejs_hero_world"
    scene_archetype = art.scene_archetype if art.scene_archetype in VALID_ARCHETYPES else "hero_svg_studio"
    studio_tone: Literal["mustard", "obsidian"] = "obsidian" if art.studio_tone == "obsidian" else "mustard"
    accent = _safe_hex(art.accent, fallback_accent)
    accent2 = _safe_hex(art.accent2, fallback_accent2)
    raw_glb = str(art.glb_asset or "").strip().lower().removesuffix(".glb")
    glb_asset = raw_glb if raw_glb in VALID_GLB_ASSETS else ""

    icon = art.hero_icon.model_copy(deep=True)
    icon.paths = sanitize_svg_paths(icon.paths, world_key, accent)
    icon.depth = round(max(6.0, min(26.0, float(icon.depth or 14.0))), 2)
    icon.bevel = round(max(0.4, min(2.4, float(icon.bevel or 1.4))), 2)
    rich_svg = sanitize_rich_svg(art.rich_svg, world_key, accent, accent2)

    props: list[DynamicPropSpec] = []
    for pr in art.props[:6]:
        props.append(
            DynamicPropSpec(
                kind=pr.kind,
                pos=_clamp_vec3(pr.pos, -4.5, 4.5, [2.2, 0.3, -0.8]),
                scale=_clamp_vec3(pr.scale, 0.12, 1.8, [0.42, 0.42, 0.42]),
                rot=_clamp_vec3(pr.rot, -3.14, 3.14, [0.0, 0.0, 0.0]),
                color=_safe_hex(pr.color, accent),
                emissive=_safe_hex(pr.emissive, "#000000"),
                emissive_intensity=round(max(0.0, min(1.6, float(pr.emissive_intensity))), 2),
                metalness=round(max(0.0, min(1.0, float(pr.metalness))), 2),
                roughness=round(max(0.05, min(1.0, float(pr.roughness))), 2),
                orbit_speed=round(max(-1.5, min(1.5, float(pr.orbit_speed))), 2),
                float_amp=round(max(0.0, min(0.6, float(pr.float_amp))), 2),
            )
        )

    return DynamicSceneArt(
        order_no=int(art.order_no),
        world_key=world_key,
        camera_rig=cam_rig,
        visual_mode=visual_mode,
        scene_archetype=scene_archetype,
        studio_tone=studio_tone,
        accent=accent,
        accent2=accent2,
        mood_label=str(art.mood_label or "")[:36],
        glb_asset=glb_asset,
        card_labels=[
            (" ".join(str(x).strip().split()[:2]))[:16] if len(str(x).strip()) <= 16 else (str(x).strip()[:16].rsplit(" ", 1)[0] if " " in str(x).strip()[:16] else str(x).strip().split()[0])
            for x in (art.card_labels or [])
            if str(x).strip()
        ][:4],
        compare_left=(str(art.compare_left or "").strip()[:14].rsplit(" ", 1)[0] if len(str(art.compare_left or "").strip()) > 14 and " " in str(art.compare_left or "").strip()[:14] else str(art.compare_left or "").strip()[:14]),
        compare_right=(str(art.compare_right or "").strip()[:14].rsplit(" ", 1)[0] if len(str(art.compare_right or "").strip()) > 14 and " " in str(art.compare_right or "").strip()[:14] else str(art.compare_right or "").strip()[:14]),
        hero_keyword=(str(art.hero_keyword or "").strip()[:18].rsplit(" ", 1)[0] if len(str(art.hero_keyword or "").strip()) > 18 and " " in str(art.hero_keyword or "").strip()[:18] else str(art.hero_keyword or "").strip()[:18]),
        hero_icon=icon,
        rich_svg=rich_svg,
        props=props,
        photo_query=str(art.photo_query or "")[:80],
        use_photo_card=bool(art.use_photo_card),
        source_provider=provider,
    )


def _make_default_props(world_key: str, accent: str, accent2: str, seed: int) -> list[DynamicPropSpec]:
    """Generate distinct procedural orbiting geometry when AI output leaves props empty."""
    alt_kind = ("octahedron", "torus", "icosahedron", "box", "cylinder", "cone")[seed % 6]
    return [
        DynamicPropSpec(
            kind=alt_kind,
            pos=[2.35, 0.65, -0.55],
            scale=[0.46, 0.46, 0.46],
            color=accent,
            emissive=accent,
            emissive_intensity=0.45,
            metalness=0.8,
            roughness=0.18,
            orbit_speed=0.42,
            float_amp=0.22,
        ),
        DynamicPropSpec(
            kind="ring" if world_key != "editorial_news" else "box",
            pos=[-2.15, -0.35, -0.9],
            scale=[0.62, 0.62, 0.25],
            color=accent2,
            emissive=accent2,
            emissive_intensity=0.32,
            metalness=0.65,
            roughness=0.28,
            orbit_speed=-0.28,
            float_amp=0.18,
        ),
        DynamicPropSpec(
            kind="sphere",
            pos=[-1.65, 1.55, -1.6],
            scale=[0.28, 0.28, 0.28],
            color=accent,
            emissive=accent,
            emissive_intensity=0.55,
            metalness=0.3,
            roughness=0.14,
            orbit_speed=0.58,
            float_amp=0.26,
        ),
    ]


def _build_art_prompt(title: str, genre: str, base_world: str, scenes: list[dict[str, Any]]) -> str:
    scene_lines = []
    for sc in scenes:
        head = str(sc.get("on_screen_headline") or "")[:90]
        narr = str(sc.get("narration_text") or "")[:160]
        vis = str(sc.get("visual_prompt") or "")[:140]
        scene_lines.append(f"- order_no={sc['order_no']} | visual_prompt={vis} | headline={head} | narration={narr}")

    joined = "\n".join(scene_lines)
    return (
        "You are a 3D tactile product-render motion graphics director for viral vertical 1080x1920 Three.js reels.\n"
        f"Story title: {title}\nGenre: {genre}\nBase world: {base_world}\n\n"
        "GOLDEN RULE: For EVERY scene below, the viewer must SEE the EXACT 3D animated object that the voiceover is talking about at that exact moment!\n"
        "1. scene_archetype (choose the BEST unique visual style for that narration; NEVER repeat consecutively or reuse the same order every reel!):\n"
        "   - showcase_phone_3d: app updates, AI feature launches, mobile/product demos (3D titanium smartphone + floating Bangla notification chips)\n"
        "   - workflow_hub_3d: one skill across all chats, ecosystems, integrations, automation hubs (central glowing 3D sphere + curved energy tubes + 4 Bangla nodes)\n"
        "   - orbital_rings_3d: global systems, networks, AI ecosystems, orbits, cycles (3D gyroscope circles + orbiting nodes)\n"
        "   - wave_area_3d: trends, surges, layoffs, growth curves, risk waves, time shifts (3D undulating area wave surface)\n"
        "   - prism_bars_3d: rankings, stats, growth steps, years, benchmarks (4 glossy ascending 3D bars popping one-by-one)\n"
        "   - glass_orb_pulse: breakthroughs, warnings, predictions, future tech, core idea (crystal 3D orb + pulsing circles)\n"
        "   - hero_svg_studio: unique physical concept shown as a bold extruded 3D SVG icon\n"
        "   - object_grid_4: listing 3-4 items/tools/skills (3D phone + 4 sequential labeled cubes)\n"
        "   - dials_control: controls, metrics, speed, quality (4 sequential circular studio dials)\n"
        "   - locked_tiles_free: paid vs free, security lock, barrier, unlock (4 sequential tiles + 3D padlocks)\n"
        "   - ui_waveform_card: voice, AI detection, scan, analysis (dark 3D monitor + live waveform)\n"
        "   - balance_scale_compare: comparing two sides (A vs B, old vs new) (REAL animated 3D balance scale!)\n"
        "   - timeline_blocks: steps, workflow, process, sequence (3D editing timeline blocks)\n"
        "   - rec_button_hook: urgent start/stop/alert or CTA (glossy 3D red REC button + viewfinder)\n"
        "2. studio_tone: alternate 'mustard' (warm golden #F4B400 studio) and 'obsidian' (dramatic #121214 spotlight) across scenes for rhythm!\n"
        "3. card_labels: 2 to 4 SHORT exact labels (1-2 words each, in the narration language) drawn onto the 3D cubes/dials/tiles!\n"
        "4. compare_left & compare_right: short 1-2 word labels when scene_archetype == 'balance_scale_compare'.\n"
        "5. hero_keyword: 1 punchy word from the narration to slam bold in signal red/accent!\n"
        "6. world_key: one of [ai_tech, cyber_security, science_space, coding_diy, geo_map_whatif, "
        "health_facts, sports_viral, protocol_discipline, editorial_news].\n"
        "7. camera_rig: one of [orbit_push, crane_reveal, iso_sweep, dolly_side, spiral_rise, hero_pullback]. Avoid repeating consecutively.\n"
        "8. accent & accent2: bold 6-digit hex colors (signal red #E11D48, amber #F59E0B, emerald #10B981, cyan #06B6D4).\n"
        "9. hero_icon: CLEAN minimalist filled vector icon on viewBox 0 0 128 128 (1-4 closed <path> entries starting with M, ending with Z, no strokes/text).\n"
        "10. rich_svg: BESPOKE modern vector illustration matching the exact narration concept (no scripts, no text, no external URLs).\n"
        "11. use_photo_card: false (keep cohesive tactile 3D product-render look).\n\n"
        f"Scenes:\n{joined}\n"
        "Return strict JSON matching the schema."
    )


def _build_local_blueprint_prompt(title: str, genre: str, base_world: str, scenes: list[dict[str, Any]]) -> str:
    """Compact blueprint prompt including `visual_prompt` so EVERY scene maps 100% to what the voice says."""
    scene_lines = []
    for sc in scenes:
        head = str(sc.get("on_screen_headline") or "")[:80]
        narr = str(sc.get("narration_text") or "")[:140]
        vis = str(sc.get("visual_prompt") or "")[:120]
        scene_lines.append(f"- order_no={sc['order_no']} | visual_prompt={vis} | headline={head} | narration={narr}")
    joined = "\n".join(scene_lines)
    return (
        "Direct a vertical 1080x1920 3D reel. Return ONLY a JSON blueprint matching the schema.\n"
        f"Title: {title}\nGenre: {genre}\nBase world: {base_world}\n"
        "STRICT MATCH RULE: The viewer MUST see the EXACT object named in `visual_prompt` & `narration`!\n"
        "DEFAULT TO `custom_svg_3d` (which renders a bespoke AI-drawn illustration inside a 3D glass studio stage!) "
        "UNLESS the scene LITERALLY names one of these exact physical objects:\n"
        "- balance_scale_compare (ONLY if literal balance scale / A vs B comparison)\n"
        "- showcase_phone_3d (ONLY if literal smartphone/mobile app screen)\n"
        "- rec_button_hook (ONLY if literal camera record button / filming)\n"
        "- dials_control (ONLY if literal camera ISO/shutter/control dials)\n"
        "- prism_bars_3d (ONLY if literal ascending bar chart / ranking — NEVER for $0/zero fee!)\n"
        "- timeline_blocks (ONLY if literal video editing timeline)\n"
        "- ui_waveform_card (ONLY if literal audio waveform / voice scan)\n"
        "- glb_showcase_3d (ONLY if `glb_asset` matches the exact hero object: chip_processor, rocket_launch, space_telescope, trophy_crest, globe_network, cyber_shield, vault_lock, ai_neural_core)\n"
        "- custom_svg_3d (BEST for everything else: digital eye, locked vault keypad, python terminal, $0 counter, privacy shield+cookies, dual monitors, news feed hologram, comment bubble+thumbs up, etc.!)\n"
        "Rules: alternate studio_tone ('mustard' <-> 'obsidian'), avoid repeating camera_rig consecutively, "
        "write 2-4 SHORT whole-word card_labels (1-2 words in narration language), keep use_photo_card=false.\n\n"
        f"Scenes:\n{joined}"
    )


def _generate_bespoke_scene_svgs(
    scenes: list[dict[str, Any]],
    title: str,
    accent: str,
    accent2: str,
    *,
    is_light: bool = False,
) -> dict[int, tuple[str, str]]:
    """Ask Gemini for one crisp, unmistakable 512x512 flat-vector SVG per scene matching its exact visual_prompt."""
    if not scenes or not ai_router.has_gemini():
        return {}
    scene_lines = []
    for idx, sc in enumerate(scenes):
        vp = str(sc.get("visual_prompt") or "")[:140]
        hd = str(sc.get("on_screen_headline") or "")[:80]
        nr = str(sc.get("narration_text") or "")[:130]
        tone_hint = "LIGHT studio (use vivid bold strokes & rich dark-accent fills so it pops on white/pastel!)" if (idx % 2 == 0) else "DARK spotlight (use luminous crisp gradients & bright strokes so it pops on obsidian!)"
        scene_lines.append(f"- order_no={sc['order_no']} | THEME={tone_hint} | MUST DRAW: {vp} | headline={hd} | narration={nr}")
    prompt = (
        f"You are a world-class Kurzgesagt / Apple flat-vector SVG illustrator.\n"
        f"Video topic: {title}\n"
        f"Color palette: primary={accent}, secondary={accent2}.\n"
        "For EVERY scene below, output ONE clean, unmistakable, multi-layer SVG (`viewBox=\"0 0 512 512\"`) "
        "that LITERALLY depicts the exact object described in `MUST DRAW`!\n"
        "STRICT SVG RULES:\n"
        "- Use ONLY `<svg>`, `<defs>`, `<linearGradient>`, `<radialGradient>`, `<stop>`, `<g>`, `<path>`, `<circle>`, `<ellipse>`, `<rect>`, `<polygon>`, `<line>`, `<polyline>`.\n"
        "- 10 to 24 clean bold primitives centered nicely around (256, 256) with generous margin (stay inside 56..456).\n"
        "- ABSOLUTELY NO `<rect>` background frame, NO dark square behind the icon, NO `<text>`, NO `<script>`, NO `<image>`, NO external URLs! Transparent canvas only!\n"
        "- Respect each scene's `THEME` (`LIGHT` vs `DARK`) so shapes have awesome contrast directly over the stage.\n"
        f"\nScenes:\n" + "\n".join(scene_lines)
    )
    from core.model_registry import get_model

    for role in ("director", "fast"):
        try:
            batch = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=BespokeSvgBatch,
                model=get_model(role),
                system_instruction="Output ONLY valid JSON matching BespokeSvgBatch. Every svg_markup must be clean valid inline SVG XML with viewBox='0 0 512 512'.",
            )
            if batch and batch.items:
                out: dict[int, tuple[str, str]] = {}
                for it in batch.items:
                    svg_txt = str(it.svg_markup or "").strip()
                    if "<svg" in svg_txt.lower() and "</svg>" in svg_txt.lower() and "<text" not in svg_txt.lower():
                        out[int(it.order_no)] = (str(it.concept_name or "")[:36], svg_txt)
                if out:
                    return out
        except Exception:
            continue
    return {}


def _compute_cache_path(
    cache_dir: Path, title: str, scenes: list[dict[str, Any]], base_world: str, mode: str = "auto"
) -> Path:
    sig_src = json.dumps(
        {
            "schema": "v5_transparent_semantic_svg",
            "mode": mode,
            "title": title,
            "base_world": base_world,
            "scenes": [
                {
                    "order_no": s.get("order_no"),
                    "headline": s.get("on_screen_headline"),
                    "visual_prompt": str(s.get("visual_prompt") or "")[:120],
                    "narration": str(s.get("narration_text") or "")[:120],
                }
                for s in scenes
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:12]
    return cache_dir / f"art_v5_{mode}_{digest}.json"


def _call_ollama_dynamic_json(
    prompt: str,
    system: str = "",
    *,
    json_schema: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Call local Ollama qwen3.5:4b with strict GBNF JSON Schema grammar and immediate RAM unload."""
    return ai_router.ollama_generate_json(
        prompt=prompt,
        system=system,
        json_schema=json_schema or LocalSceneBlueprintBundle.model_json_schema(),
        timeout=65.0,
        temperature=0.35,
    )


def _parse_ollama_bundle(raw: dict[str, Any] | None) -> DynamicScriptArtBundle | None:
    if not isinstance(raw, dict):
        return None
    if "scenes" in raw and isinstance(raw["scenes"], list):
        try:
            return DynamicScriptArtBundle.model_validate(raw)
        except Exception:
            pass
        try:
            bp = LocalSceneBlueprintBundle.model_validate(raw)
            return DynamicScriptArtBundle(
                scenes=[
                    DynamicSceneArt(
                        order_no=sc.order_no,
                        world_key=sc.world_key,
                        camera_rig=sc.camera_rig,
                        scene_archetype=sc.scene_archetype,
                        studio_tone=sc.studio_tone,
                        glb_asset=sc.glb_asset,
                        accent=sc.accent,
                        accent2=sc.accent2,
                        card_labels=sc.card_labels,
                        compare_left=sc.compare_left,
                        compare_right=sc.compare_right,
                        hero_keyword=sc.hero_keyword,
                        photo_query=sc.photo_query,
                        use_photo_card=sc.use_photo_card,
                        source_provider="ollama",
                    )
                    for sc in bp.scenes
                ]
            )
        except Exception:
            pass
    # Handle lenient single-scene or loose key responses
    if "scene_arts" in raw and isinstance(raw["scene_arts"], list):
        try:
            return DynamicScriptArtBundle.model_validate({"scenes": raw["scene_arts"]})
        except Exception:
            return None
    return None


def generate_dynamic_3d_art_for_script(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str,
    base_world: str,
    world_presets: dict[str, dict[str, Any]],
    *,
    mode: Literal["auto", "ollama", "gemini", "off"] = "auto",
    cache_dir: Path | None = None,
) -> dict[int, dict[str, Any]]:
    """Return `{order_no: sanitized_dynamic_art_dict}` using Hybrid Gemini 4 Hydrogen <-> Ollama qwen3.5:4b (strict JSON schema)."""
    if not scenes:
        return {}

    target_cache_dir = cache_dir or (settings.assets_dir / "generated_3d")
    target_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = _compute_cache_path(target_cache_dir, title, scenes, base_world, mode=mode)

    if mode != "off" and cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached:
                return {int(k): v for k, v in cached.items()}
        except Exception:
            pass

    bundle: DynamicScriptArtBundle | None = None
    used_provider = "fallback"

    if mode != "off":
        from core.model_registry import get_model

        director_model = get_model("director")

        # 1. Gemini-first when mode is auto or gemini (compact blueprint schema -> fast & zero truncated XML; falls back across registry chain!)
        if mode in {"auto", "gemini"} and ai_router.has_gemini():
            try:
                bp_prompt = _build_local_blueprint_prompt(title, genre, base_world, scenes)
                bp_bundle = ai_router.gemini_structured(
                    prompt=bp_prompt,
                    schema_cls=LocalSceneBlueprintBundle,
                    model=director_model,
                    system_instruction="Return ONLY valid JSON matching the requested schema.",
                )
                bundle = _parse_ollama_bundle(bp_bundle.model_dump())
                if bundle is not None:
                    used_provider = f"gemini/{director_model}"
            except Exception:
                bundle = None

        # 2. Local Ollama qwen3.5:4b ($0 offline / auto fallback) — strict Pydantic JSON Schema + keep_alive: 0!
        if bundle is None and mode in {"auto", "ollama"}:
            local_prompt = _build_local_blueprint_prompt(title, genre, base_world, scenes)
            raw_ollama = _call_ollama_dynamic_json(
                prompt=local_prompt,
                system="Return ONLY valid JSON matching the provided schema. No markdown, no explanations.",
                json_schema=LocalSceneBlueprintBundle.model_json_schema(),
            )
            bundle = _parse_ollama_bundle(raw_ollama)
            if bundle is not None:
                used_provider = f"ollama/{settings.ollama_model}"

    by_order: dict[int, DynamicSceneArt] = {}
    if bundle is not None:
        for item in bundle.scenes:
            by_order[int(item.order_no)] = item

    # Dedicated bespoke per-scene SVG illustration pass (strictly depicts sc["visual_prompt"] + narration!)
    bespoke_svgs: dict[int, tuple[str, str]] = {}
    if mode in {"auto", "gemini"} and ai_router.has_gemini():
        base_preset_svg = world_presets.get(base_world, world_presets["ai_tech"])
        bespoke_svgs = _generate_bespoke_scene_svgs(
            scenes=scenes,
            title=title,
            accent=str(base_preset_svg.get("accent") or "#22D3EE"),
            accent2=str(base_preset_svg.get("accent2") or "#A78BFA"),
            is_light=bool(base_preset_svg.get("is_light")),
        )

    from engine.semantic_svg import build_semantic_svg_for_prompt, is_clean_bespoke_svg

    out: dict[int, dict[str, Any]] = {}
    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        preset = world_presets.get(base_world, world_presets["ai_tech"])
        raw_art = by_order.get(order_no)
        if raw_art is None:
            raw_art = DynamicSceneArt(
                order_no=order_no,
                world_key=base_world,
                camera_rig=VALID_CAMERAS[idx % len(VALID_CAMERAS)],
                scene_archetype="custom_svg_3d",
                accent=preset["accent"],
                accent2=preset["accent2"],
                hero_icon=DynamicSvgIcon(
                    name=f"{base_world}_{order_no}",
                    paths=[SvgPathPart(d=p["d"], fill=p["fill"]) for p in FALLBACK_ICON_PATHS.get(base_world, FALLBACK_ICON_PATHS["ai_tech"])],
                    finish="glass" if base_world == "ai_tech" else ("matte" if preset.get("is_light") else "metal"),
                    depth=14.0,
                    bevel=1.35,
                    spin_mode=("float", "turntable", "pendulum", "pulse")[idx % 4],
                ),
                props=_make_default_props(base_world, preset["accent"], preset["accent2"], order_no * 13 + idx * 7),
                source_provider="fallback",
            )
            prov = "fallback"
        else:
            prov = used_provider

        clean = _sanitize_scene_art(raw_art, base_world, preset["accent"], preset["accent2"], prov)
        if not clean.props:
            clean.props = _make_default_props(clean.world_key, clean.accent, clean.accent2, order_no * 17 + idx)

        # Always attach a 100% topic/visual_prompt-matched 512x512 layered SVG illustration!
        sem_key, sem_svg = build_semantic_svg_for_prompt(
            visual_prompt=str(sc.get("visual_prompt") or ""),
            narration_text=str(sc.get("narration_text") or ""),
            headline=str(sc.get("on_screen_headline") or ""),
            accent=clean.accent,
            accent2=clean.accent2,
            is_light=bool(preset.get("is_light")),
        )
        ai_concept, ai_svg = bespoke_svgs.get(order_no, ("", ""))
        # Prefer bespoke Gemini SVG for novel concepts (not already matched in our curated library)
        # and whenever Gemini draws rich multi-layer detail (>= 12 primitives); otherwise use the crisp curated semantic SVG!
        use_gemini_svg = False
        sanitized_ai = ""
        if ai_svg:
            sanitized_ai = sanitize_rich_svg(ai_svg, clean.world_key, clean.accent, clean.accent2)
            prim_n = len(re.findall(r"<(?:path|circle|rect|polygon|ellipse|line|polyline)\b", sanitized_ai, flags=re.IGNORECASE))
            if (
                is_clean_bespoke_svg(sanitized_ai)
                and 'id="ng"' not in sanitized_ai
                and 'id="cs"' not in sanitized_ai
                and (sem_key == "brain_ai" or prim_n >= 14)
            ):
                use_gemini_svg = True
        if use_gemini_svg:
            clean.rich_svg = sanitized_ai
            clean.mood_label = ai_concept or sem_key
            svg_source = "gemini_svg"
        else:
            clean.rich_svg = sem_svg
            clean.mood_label = sem_key
            svg_source = "semantic_svg"

        svg_str = build_clean_svg_string(clean.hero_icon, fallback_world=clean.world_key, accent=clean.accent)
        data = clean.model_dump()
        data["hero_svg"] = svg_str
        data["semantic_concept"] = sem_key
        data["svg_source"] = svg_source
        # Zero-GPU spatial & WCAG contrast lint via Google three-live-cli when installed
        try:
            from engine.three_live_bridge import (
                build_props_validation_script,
                three_live_available,
                validate_three_js_scene,
            )

            if three_live_available() and data.get("props"):
                rep = validate_three_js_scene(
                    build_props_validation_script(data["props"], clean.accent, clean.accent2)
                )
                data["three_live_lint"] = {
                    "ok": rep.ok,
                    "meshes": rep.meshes,
                    "codes": rep.codes,
                    "warnings": rep.warnings[:4],
                }
        except Exception:
            pass
        out[order_no] = data

    # Cache only when real AI output succeeded (so offline fallback can retry next time)
    if used_provider != "fallback" and out:
        try:
            cache_file.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return out
