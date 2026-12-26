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

from core.ai_router import ai_router, heavy_stage_lock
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

_SAFE_PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9eE\s,.\-+]+$")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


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
    accent: str = "#22D3EE"
    accent2: str = "#A78BFA"
    mood_label: str = ""
    hero_icon: DynamicSvgIcon = Field(default_factory=DynamicSvgIcon)
    props: list[DynamicPropSpec] = Field(default_factory=list, max_length=8)
    photo_query: str = ""
    use_photo_card: bool = False
    source_provider: str = "fallback"


class DynamicScriptArtBundle(BaseModel):
    scenes: list[DynamicSceneArt] = Field(default_factory=list)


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


def _sanitize_scene_art(art: DynamicSceneArt, base_world: str, fallback_accent: str, fallback_accent2: str, provider: str) -> DynamicSceneArt:
    world_key = art.world_key if art.world_key in VALID_WORLDS else base_world
    cam_rig = art.camera_rig if art.camera_rig in VALID_CAMERAS else "orbit_push"
    accent = _safe_hex(art.accent, fallback_accent)
    accent2 = _safe_hex(art.accent2, fallback_accent2)

    icon = art.hero_icon.model_copy(deep=True)
    icon.paths = sanitize_svg_paths(icon.paths, world_key, accent)
    icon.depth = round(max(6.0, min(26.0, float(icon.depth or 14.0))), 2)
    icon.bevel = round(max(0.4, min(2.4, float(icon.bevel or 1.4))), 2)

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
        accent=accent,
        accent2=accent2,
        mood_label=str(art.mood_label or "")[:36],
        hero_icon=icon,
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
        scene_lines.append(f"- order_no={sc['order_no']} | headline={head} | narration={narr}")

    joined = "\n".join(scene_lines)
    return (
        "You are a 3D motion graphics art director for vertical 1080x1920 Three.js reels.\n"
        f"Story title: {title}\nGenre: {genre}\nBase world: {base_world}\n\n"
        "For EVERY scene below, design a UNIQUE visual package so the video never looks templated:\n"
        "1. world_key: one of [ai_tech, cyber_security, science_space, coding_diy, geo_map_whatif, "
        "health_facts, sports_viral, protocol_discipline, editorial_news]. Vary worlds slightly across mid scenes when fitting.\n"
        "2. camera_rig: one of [orbit_push, crane_reveal, iso_sweep, dolly_side, spiral_rise, hero_pullback]. Avoid repeating consecutively.\n"
        "3. accent & accent2: crisp 6-digit hex colors matching this specific story mood.\n"
        "4. hero_icon: a CLEAN minimalist vector icon representing that exact scene's concept on viewBox 0 0 128 128.\n"
        "   STRICT SVG RULES for 3D ExtrudeGeometry:\n"
        "   - 1 to 4 simple CLOSED filled <path> entries (every `d` MUST start with M and end with Z).\n"
        "   - Use ONLY geometric commands (M, L, C, Q, Z). NO strokes, NO text, NO gradients, NO overlapping messy fragments.\n"
        "   - Keep coordinates cleanly inside [12..116].\n"
        "   - finish: one of [metal, glass, matte, neon]. spin_mode: [turntable, float, pendulum, pulse].\n"
        "5. props: 3 to 5 orbiting 3D companion shapes (kind in [box, sphere, icosahedron, octahedron, torus, cylinder, cone, ring]), "
        "positions around radius 1.8..3.4 so the center stays clean.\n"
        "6. photo_query: concise 2-4 word English stock photo search phrase (only if a real photo card adds clarity).\n"
        "7. use_photo_card: true mainly for real-world news, people, hardware products, or editorial stories.\n\n"
        f"Scenes:\n{joined}\n"
        "Return strict JSON matching the schema."
    )


def _compute_cache_path(cache_dir: Path, title: str, scenes: list[dict[str, Any]], base_world: str) -> Path:
    sig_src = json.dumps(
        {
            "title": title,
            "base_world": base_world,
            "scenes": [
                {
                    "order_no": s.get("order_no"),
                    "headline": s.get("on_screen_headline"),
                    "narration": str(s.get("narration_text") or "")[:120],
                }
                for s in scenes
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:12]
    return cache_dir / f"art_{digest}.json"


def _call_ollama_dynamic_json(prompt: str, system: str = "") -> dict[str, Any] | None:
    """Call local Ollama qwen3.5:4b with cold-load-safe timeout and immediate RAM unload."""
    import httpx

    status = ai_router.ollama_status()
    if not status.get("running") or not status.get("model_pulled"):
        return None
    base = str(status["base_url"]).rstrip("/")
    model = str(status["configured_model"])
    with heavy_stage_lock:
        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    f"{base}/api/generate",
                    json={
                        "model": model,
                        "system": system,
                        "prompt": prompt,
                        "format": "json",
                        "stream": False,
                        "think": False,
                        "keep_alive": 0,
                        "options": {"num_ctx": 4096, "temperature": 0.45},
                    },
                )
                resp.raise_for_status()
                raw = resp.json().get("response", "{}")
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
        finally:
            ai_router.unload_ollama()


def _parse_ollama_bundle(raw: dict[str, Any] | None) -> DynamicScriptArtBundle | None:
    if not isinstance(raw, dict):
        return None
    if "scenes" in raw and isinstance(raw["scenes"], list):
        try:
            return DynamicScriptArtBundle.model_validate(raw)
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
    """Return `{order_no: sanitized_dynamic_art_dict}` using Hybrid Gemini <-> Ollama qwen3.5:4b."""
    if not scenes:
        return {}

    target_cache_dir = cache_dir or (settings.assets_dir / "generated_3d")
    target_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = _compute_cache_path(target_cache_dir, title, scenes, base_world)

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
        prompt = _build_art_prompt(title, genre, base_world, scenes)
        sys_inst = (
            "Output ONLY valid JSON matching the requested schema. "
            "All SVG path strings must be simple closed filled shapes inside 0..128."
        )

        # 1. Gemini-first when mode is auto or gemini
        if mode in {"auto", "gemini"} and ai_router.has_gemini():
            try:
                bundle = ai_router.gemini_structured(
                    prompt=prompt,
                    schema_cls=DynamicScriptArtBundle,
                    model=settings.gemini_fast_model,
                    system_instruction=sys_inst,
                )
                used_provider = f"gemini/{settings.gemini_fast_model}"
            except Exception:
                bundle = None

        # 2. Local Ollama qwen3.5:4b ($0 offline / auto fallback) — auto-unloads via keep_alive: 0!
        if bundle is None and mode in {"auto", "ollama"}:
            schema_hint = (
                '{"scenes":[{"order_no":1,"world_key":"ai_tech","camera_rig":"orbit_push",'
                '"accent":"#22D3EE","accent2":"#A78BFA","mood_label":"kinetic neural",'
                '"hero_icon":{"name":"chip","paths":[{"d":"M28 28 L100 28 L100 100 L28 100 Z","fill":"#22D3EE"}],'
                '"finish":"metal","depth":14,"bevel":1.4,"spin_mode":"float"},'
                '"props":[{"kind":"octahedron","pos":[2.3,0.6,-0.5],"scale":[0.45,0.45,0.45],'
                '"rot":[0,0,0],"color":"#22D3EE","emissive":"#22D3EE","emissive_intensity":0.4,'
                '"metalness":0.8,"roughness":0.2,"orbit_speed":0.4,"float_amp":0.2}],'
                '"photo_query":"ai chip hardware","use_photo_card":false}]}'
            )
            raw_ollama = _call_ollama_dynamic_json(
                prompt=f"{prompt}\n\nJSON EXAMPLE:\n{schema_hint}",
                system=sys_inst,
            )
            bundle = _parse_ollama_bundle(raw_ollama)
            if bundle is not None:
                used_provider = f"ollama/{settings.ollama_model}"

    by_order: dict[int, DynamicSceneArt] = {}
    if bundle is not None:
        for item in bundle.scenes:
            by_order[int(item.order_no)] = item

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

        svg_str = build_clean_svg_string(clean.hero_icon, fallback_world=clean.world_key, accent=clean.accent)
        data = clean.model_dump()
        data["hero_svg"] = svg_str
        out[order_no] = data

    # Cache only when real AI output succeeded (so offline fallback can retry next time)
    if used_provider != "fallback" and out:
        try:
            cache_file.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return out
