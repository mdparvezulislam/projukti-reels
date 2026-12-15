"""Content-Wise AI Scene Art Director: uses Gemini + Local Ollama qwen3.5:4b to direct bespoke colors, SVG scenes, and layouts per beat."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.ai_router import ai_router
from core.config import settings

PaletteKey = Literal[
    "crimson_breach",
    "emerald_neural",
    "amber_twilight",
    "cobalt_horizon",
    "violet_prism",
    "coral_sunrise",
    "cyan_matrix",
]

MotifKey = Literal[
    "cyber_shield",
    "neural_brain",
    "code_stream",
    "forest_lantern",
    "fox_moon",
    "wireframe_3d",
    "rocket_growth",
    "waveform_studio",
]

LayoutKey = Literal[
    "kinetic_hero",
    "glass_spotlight",
    "split_stage",
    "cinematic_quote",
]

SCENE_PALETTES: dict[str, dict[str, str]] = {
    "crimson_breach": {
        "bg_top": "#240812",
        "bg_mid": "#13050B",
        "bg_bot": "#070306",
        "primary": "#F43F5E",
        "bright": "#FDA4AF",
        "soft": "rgba(244, 63, 94, 0.24)",
        "border": "rgba(251, 113, 133, 0.48)",
        "rgb": "244, 63, 94",
    },
    "emerald_neural": {
        "bg_top": "#05221A",
        "bg_mid": "#04120F",
        "bg_bot": "#020706",
        "primary": "#10B981",
        "bright": "#6EE7B7",
        "soft": "rgba(16, 185, 129, 0.22)",
        "border": "rgba(52, 211, 153, 0.45)",
        "rgb": "16, 185, 129",
    },
    "amber_twilight": {
        "bg_top": "#261505",
        "bg_mid": "#140B04",
        "bg_bot": "#080502",
        "primary": "#F59E0B",
        "bright": "#FDE68A",
        "soft": "rgba(245, 158, 11, 0.24)",
        "border": "rgba(251, 191, 36, 0.48)",
        "rgb": "245, 158, 11",
    },
    "cobalt_horizon": {
        "bg_top": "#071B3B",
        "bg_mid": "#051024",
        "bg_bot": "#020610",
        "primary": "#3B82F6",
        "bright": "#93C5FD",
        "soft": "rgba(59, 130, 246, 0.24)",
        "border": "rgba(96, 165, 250, 0.46)",
        "rgb": "59, 130, 246",
    },
    "violet_prism": {
        "bg_top": "#1C0A33",
        "bg_mid": "#0F061E",
        "bg_bot": "#06030E",
        "primary": "#A855F7",
        "bright": "#E9D5FF",
        "soft": "rgba(168, 85, 247, 0.24)",
        "border": "rgba(192, 132, 252, 0.48)",
        "rgb": "168, 85, 247",
    },
    "coral_sunrise": {
        "bg_top": "#291008",
        "bg_mid": "#170905",
        "bg_bot": "#090402",
        "primary": "#FB923C",
        "bright": "#FED7AA",
        "soft": "rgba(251, 146, 60, 0.24)",
        "border": "rgba(253, 186, 116, 0.48)",
        "rgb": "251, 146, 60",
    },
    "cyan_matrix": {
        "bg_top": "#05202B",
        "bg_mid": "#041118",
        "bg_bot": "#02070B",
        "primary": "#06B6D4",
        "bright": "#67E8F9",
        "soft": "rgba(6, 182, 212, 0.22)",
        "border": "rgba(34, 211, 238, 0.45)",
        "rgb": "6, 182, 212",
    },
}

PALETTE_CYCLE = list(SCENE_PALETTES.keys())
LAYOUT_CYCLE: list[LayoutKey] = ["kinetic_hero", "split_stage", "glass_spotlight", "cinematic_quote"]


class SceneDirectionItem(BaseModel):
    """Art direction decision for one scene."""

    order_no: int
    palette: PaletteKey
    motif: MotifKey
    layout: LayoutKey


class ScriptDirectionPlan(BaseModel):
    """Batch art direction plan across all scenes of a reel."""

    scenes: list[SceneDirectionItem] = Field(min_length=1)


def _infer_motif_from_text(text: str, genre: str) -> MotifKey:
    low = text.lower()
    if any(k in low for k in ("hack", "security", "breach", "red team", "shield", "threat", "হ্যাক", "সিকিউরিটি")):
        return "cyber_shield"
    if any(k in low for k in ("fox", "শেয়াল", "শিয়াল", "moon", "night", "dark")):
        return "fox_moon"
    if any(k in low for k in ("forest", "raisa", "রাইসা", "বন", "woods", "village", "story")) or genre == "story":
        return "forest_lantern"
    if any(k in low for k in ("3d", "video", "render", "astra", "cube", "model", "ভিডিও")):
        return "wireframe_3d"
    if any(k in low for k in ("voice", "audio", "podcast", "tts", "speak", "ভয়েস", "কণ্ঠ")):
        return "waveform_studio"
    if any(k in low for k in ("code", "python", "api", "terminal", "cli", "github", "কোড")):
        return "code_stream"
    if any(k in low for k in ("fast", "speed", "growth", "2x", "benchmark", "দ্রুত", "স্পিড")):
        return "rocket_growth"
    return "neural_brain"


def _infer_palette_from_context(text: str, emotion: str, genre: str, idx: int) -> PaletteKey:
    low = text.lower()
    if emotion in {"angry", "loud"} or any(k in low for k in ("hack", "danger", "alert", "হ্যাক", "সাবধান")):
        return "crimson_breach"
    if emotion == "sad" or genre == "story":
        return "amber_twilight" if idx % 2 == 0 else "cobalt_horizon"
    if any(k in low for k in ("3d", "creative", "astra", "magic", "ai")):
        return "violet_prism" if idx % 2 == 0 else "emerald_neural"
    if emotion == "excited":
        return "coral_sunrise" if idx % 2 == 0 else "emerald_neural"
    return PALETTE_CYCLE[idx % len(PALETTE_CYCLE)]  # type: ignore[return-value]


def _render_motif_svg(motif: MotifKey, primary: str, bright: str) -> str:
    """Return crisp animated inline SVG artwork tailored to the scene's content motif."""
    if motif == "cyber_shield":
        return f"""
        <svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">
          <defs>
            <radialGradient id="shGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stop-color="{primary}" stop-opacity="0.38"/>
              <stop offset="100%" stop-color="{primary}" stop-opacity="0"/>
            </radialGradient>
          </defs>
          <circle cx="210" cy="210" r="185" fill="url(#shGlow)"/>
          <circle cx="210" cy="210" r="158" fill="none" stroke="{primary}" stroke-opacity="0.35" stroke-width="2" stroke-dasharray="14 10">
            <animateTransform attributeName="transform" type="rotate" from="0 210 210" to="360 210 210" dur="14s" repeatCount="indefinite"/>
          </circle>
          <circle cx="210" cy="210" r="118" fill="none" stroke="{bright}" stroke-opacity="0.45" stroke-width="1.5" stroke-dasharray="6 14">
            <animateTransform attributeName="transform" type="rotate" from="360 210 210" to="0 210 210" dur="9s" repeatCount="indefinite"/>
          </circle>
          <path d="M210 74 L308 116 V206 C308 274 266 322 210 348 C154 322 112 274 112 206 V116 Z" fill="{primary}" fill-opacity="0.14" stroke="{bright}" stroke-width="4" stroke-linejoin="round"/>
          <path d="M210 112 L274 140 V204 C274 252 246 286 210 306 C174 286 146 252 146 204 V140 Z" fill="none" stroke="{primary}" stroke-width="2.5" stroke-opacity="0.7"/>
          <line x1="126" y1="210" x2="294" y2="210" stroke="{bright}" stroke-width="3" stroke-opacity="0.8">
            <animate attributeName="y1" values="130;280;130" dur="2.6s" repeatCount="indefinite"/>
            <animate attributeName="y2" values="130;280;130" dur="2.6s" repeatCount="indefinite"/>
          </line>
        </svg>"""
    if motif == "fox_moon":
        return f"""
        <svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">
          <defs>
            <radialGradient id="mGlow" cx="50%" cy="42%" r="48%">
              <stop offset="0%" stop-color="{bright}" stop-opacity="0.55"/>
              <stop offset="100%" stop-color="{primary}" stop-opacity="0"/>
            </radialGradient>
          </defs>
          <circle cx="210" cy="175" r="175" fill="url(#mGlow)"/>
          <circle cx="210" cy="165" r="88" fill="{bright}" fill-opacity="0.22" stroke="{bright}" stroke-width="2.5" stroke-opacity="0.7"/>
          <path d="M90 320 L150 230 L175 268 L210 210 L245 268 L270 230 L330 320 Z" fill="{primary}" fill-opacity="0.25" stroke="{bright}" stroke-width="3" stroke-linejoin="round"/>
          <circle cx="120" cy="110" r="3.5" fill="{bright}"><animate attributeName="opacity" values="0.2;1;0.2" dur="2.2s" repeatCount="indefinite"/></circle>
          <circle cx="310" cy="95" r="4" fill="{bright}"><animate attributeName="opacity" values="1;0.2;1" dur="2.9s" repeatCount="indefinite"/></circle>
          <circle cx="285" cy="145" r="2.5" fill="{primary}"><animate attributeName="opacity" values="0.3;0.9;0.3" dur="1.8s" repeatCount="indefinite"/></circle>
        </svg>"""
    if motif == "forest_lantern":
        return f"""
        <svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">
          <defs>
            <radialGradient id="lGlow" cx="50%" cy="48%" r="45%">
              <stop offset="0%" stop-color="{bright}" stop-opacity="0.58"/>
              <stop offset="55%" stop-color="{primary}" stop-opacity="0.20"/>
              <stop offset="100%" stop-color="{primary}" stop-opacity="0"/>
            </radialGradient>
          </defs>
          <circle cx="210" cy="200" r="170" fill="url(#lGlow)">
            <animate attributeName="r" values="155;182;155" dur="3.4s" repeatCount="indefinite"/>
          </circle>
          <path d="M55 340 L110 175 L165 340 Z M155 340 L215 150 L275 340 Z M265 340 L315 190 L365 340 Z" fill="{primary}" fill-opacity="0.16" stroke="{primary}" stroke-opacity="0.45" stroke-width="2"/>
          <rect x="184" y="152" width="52" height="74" rx="12" fill="{primary}" fill-opacity="0.3" stroke="{bright}" stroke-width="3.5"/>
          <circle cx="210" cy="189" r="16" fill="{bright}">
            <animate attributeName="opacity" values="0.65;1;0.65" dur="1.9s" repeatCount="indefinite"/>
          </circle>
        </svg>"""
    if motif == "wireframe_3d":
        return f"""
        <svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">
          <g transform="translate(210,210)">
            <ellipse rx="160" ry="52" fill="none" stroke="{primary}" stroke-width="2" stroke-opacity="0.55" transform="rotate(-18)">
              <animateTransform attributeName="transform" type="rotate" from="-18" to="342" dur="12s" repeatCount="indefinite"/>
            </ellipse>
            <ellipse rx="160" ry="52" fill="none" stroke="{bright}" stroke-width="2" stroke-opacity="0.42" transform="rotate(42)">
              <animateTransform attributeName="transform" type="rotate" from="42" to="-318" dur="10s" repeatCount="indefinite"/>
            </ellipse>
            <polygon points="0,-105 92,-52 92,52 0,105 -92,52 -92,-52" fill="{primary}" fill-opacity="0.15" stroke="{bright}" stroke-width="3.5"/>
            <line x1="0" y1="-105" x2="0" y2="105" stroke="{bright}" stroke-opacity="0.55" stroke-width="2"/>
            <line x1="-92" y1="-52" x2="92" y2="52" stroke="{primary}" stroke-opacity="0.7" stroke-width="2"/>
            <line x1="92" y1="-52" x2="-92" y2="52" stroke="{primary}" stroke-opacity="0.7" stroke-width="2"/>
          </g>
        </svg>"""
    if motif == "waveform_studio":
        bars = []
        for idx in range(11):
            x = 75 + idx * 27
            h_min = 32 + (idx % 3) * 18
            h_max = 120 + ((idx * 37) % 90)
            dur = f"{1.1 + (idx % 4) * 0.25:.2f}s"
            bars.append(
                f'<rect x="{x}" y="{210 - h_max // 2}" width="14" rx="7" height="{h_max}" fill="{bright if idx % 2 == 0 else primary}" fill-opacity="0.82">'
                f'<animate attributeName="height" values="{h_min};{h_max};{h_min}" dur="{dur}" repeatCount="indefinite"/>'
                f'<animate attributeName="y" values="{210 - h_min // 2};{210 - h_max // 2};{210 - h_min // 2}" dur="{dur}" repeatCount="indefinite"/>'
                f"</rect>"
            )
        return f'<svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">{"".join(bars)}</svg>'
    if motif == "rocket_growth":
        return f"""
        <svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">
          <path d="M55 310 Q160 285 215 210 T355 85" fill="none" stroke="{bright}" stroke-width="5" stroke-linecap="round" stroke-dasharray="440">
            <animate attributeName="stroke-dashoffset" values="440;0" dur="2.0s" repeatCount="indefinite"/>
          </path>
          <path d="M55 310 Q160 285 215 210 T355 85 L355 340 L55 340 Z" fill="{primary}" fill-opacity="0.14"/>
          <circle cx="355" cy="85" r="14" fill="{bright}">
            <animate attributeName="r" values="10;18;10" dur="1.5s" repeatCount="indefinite"/>
          </circle>
        </svg>"""
    if motif == "code_stream":
        return f"""
        <svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">
          <rect x="64" y="96" width="292" height="228" rx="22" fill="{primary}" fill-opacity="0.12" stroke="{primary}" stroke-width="2.5" stroke-opacity="0.55"/>
          <rect x="96" y="142" width="160" height="14" rx="7" fill="{bright}" fill-opacity="0.85"/>
          <rect x="96" y="178" width="220" height="14" rx="7" fill="{primary}" fill-opacity="0.72"/>
          <rect x="128" y="214" width="140" height="14" rx="7" fill="{bright}" fill-opacity="0.65"/>
          <rect x="96" y="250" width="195" height="14" rx="7" fill="{primary}" fill-opacity="0.80">
            <animate attributeName="width" values="110;210;110" dur="2.8s" repeatCount="indefinite"/>
          </rect>
        </svg>"""
    # neural_brain default
    return f"""
    <svg viewBox="0 0 420 420" class="ae-motif-svg" aria-hidden="true">
      <g stroke="{primary}" stroke-width="2.2" stroke-opacity="0.58">
        <line x1="115" y1="150" x2="210" y2="105"/><line x1="115" y1="150" x2="210" y2="210"/>
        <line x1="115" y1="270" x2="210" y2="210"/><line x1="115" y1="270" x2="210" y2="315"/>
        <line x1="210" y1="105" x2="310" y2="170"/><line x1="210" y1="210" x2="310" y2="170"/>
        <line x1="210" y1="210" x2="310" y2="265"/><line x1="210" y1="315" x2="310" y2="265"/>
      </g>
      <circle cx="115" cy="150" r="14" fill="{bright}"/><circle cx="115" cy="270" r="14" fill="{primary}"/>
      <circle cx="210" cy="105" r="16" fill="{primary}"/><circle cx="210" cy="210" r="22" fill="{bright}">
        <animate attributeName="r" values="18;26;18" dur="2.1s" repeatCount="indefinite"/>
      </circle>
      <circle cx="210" cy="315" r="16" fill="{primary}"/>
      <circle cx="310" cy="170" r="15" fill="{bright}"/><circle cx="310" cy="265" r="15" fill="{bright}"/>
    </svg>"""


def direct_script_scenes(
    scenes: list[dict[str, Any]], title: str, genre: str = "tech"
) -> dict[int, dict[str, Any]]:
    """Use Gemini or Local Ollama qwen3.5:4b to assign unique content-matched color worlds, SVG motifs, and layouts."""
    if not scenes:
        return {}

    summary = [
        {
            "order_no": int(s["order_no"]),
            "headline": str(s.get("on_screen_headline") or "")[:60],
            "visual_prompt": str(s.get("visual_prompt") or "")[:90],
            "emotion": str(s.get("emotion") or "neutral"),
        }
        for s in scenes
    ]
    prompt = (
        f"You are an After Effects Motion Graphics Art Director for a vertical Reel.\n"
        f"Video Title: {title} | Genre: {genre}\n"
        f"Available palettes: {', '.join(SCENE_PALETTES.keys())}\n"
        f"Available motifs: cyber_shield, neural_brain, code_stream, forest_lantern, fox_moon, wireframe_3d, rocket_growth, waveform_studio\n"
        f"Available layouts: kinetic_hero, glass_spotlight, split_stage, cinematic_quote\n"
        f"CRITICAL: NEVER assign the same palette or same layout to two consecutive scenes. Match motif & palette to each scene's meaning.\n"
        f"Scenes:\n{json.dumps(summary, ensure_ascii=False)}"
    )

    directed: dict[int, dict[str, str]] = {}

    # 1. Try Gemini fast director first
    if ai_router.has_gemini():
        try:
            plan = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=ScriptDirectionPlan,
                model=settings.gemini_fast_model,
            )
            for item in plan.scenes:
                directed[int(item.order_no)] = item.model_dump()
        except Exception:
            directed = {}

    # 2. Fallback to Local Ollama qwen3.5:4b (runs silently in 8GB M1 RAM)
    if not directed:
        ollama_prompt = (
            'Return JSON {"scenes":[{"order_no":int,"palette":str,"motif":str,"layout":str}]}. '
            + prompt
        )
        res = ai_router.ollama_generate_json(ollama_prompt)
        if res and isinstance(res.get("scenes"), list):
            for item in res["scenes"]:
                if isinstance(item, dict) and "order_no" in item:
                    directed[int(item["order_no"])] = {
                        "palette": str(item.get("palette") or ""),
                        "motif": str(item.get("motif") or ""),
                        "layout": str(item.get("layout") or ""),
                    }

    # 3. Validate, deduplicate consecutive palettes/layouts, and build full CSS/SVG payload
    out: dict[int, dict[str, Any]] = {}
    prev_palette = ""
    prev_layout = ""
    for idx, s in enumerate(scenes):
        order_no = int(s["order_no"])
        raw = directed.get(order_no, {})
        scene_txt = f"{s.get('on_screen_headline', '')} {s.get('visual_prompt', '')} {s.get('narration_text', '')}"
        text_ctx = f"{scene_txt} {title}"
        emotion = str(s.get("emotion") or "neutral")

        pal_name = raw.get("palette", "")
        if pal_name not in SCENE_PALETTES:
            pal_name = _infer_palette_from_context(text_ctx, emotion, genre, idx)
        if pal_name == prev_palette:
            pal_idx = (PALETTE_CYCLE.index(pal_name) + 1) % len(PALETTE_CYCLE)
            pal_name = PALETTE_CYCLE[pal_idx]
        prev_palette = pal_name

        motif_name = raw.get("motif", "")
        if motif_name not in {
            "cyber_shield", "neural_brain", "code_stream", "forest_lantern",
            "fox_moon", "wireframe_3d", "rocket_growth", "waveform_studio",
        }:
            motif_name = _infer_motif_from_text(scene_txt, genre)

        layout_name = raw.get("layout", "")
        if layout_name not in set(LAYOUT_CYCLE):
            layout_name = LAYOUT_CYCLE[idx % len(LAYOUT_CYCLE)]
        if layout_name == prev_layout:
            layout_name = LAYOUT_CYCLE[(LAYOUT_CYCLE.index(layout_name) + 1) % len(LAYOUT_CYCLE)]  # type: ignore[arg-type]
        prev_layout = layout_name

        pal = SCENE_PALETTES[pal_name]
        motif_svg = _render_motif_svg(motif_name, pal["primary"], pal["bright"])  # type: ignore[arg-type]
        out[order_no] = {
            "palette_name": pal_name,
            "palette": pal,
            "motif_name": motif_name,
            "motif_svg": motif_svg,
            "layout": layout_name,
        }
    return out


def strip_ai_markdown_fences(text: str) -> str:
    return re.sub(r"^```[a-zA-Z]*\n|\n```$", "", text.strip())
