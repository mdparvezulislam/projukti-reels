"""Content-Wise AI Scene Art Director: uses Gemini + Local Ollama qwen3.5:4b to direct bespoke colors, SVG scenes, and layouts per beat."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.ai_router import ai_router
from core.model_registry import get_model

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
                model=get_model("fast"),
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


# =====================================================================
# Explainer Clone Art Director ("explainer_clone" — 4-Zone Vector Reel)
# =====================================================================

StageArchetype = Literal[
    "hook_question",
    "cinema_fullbleed",
    "spec_bento",
    "story_timeline",
    "emblem_reveal",
    "code_terminal",
    "metric_surge",
    "character_compare",
    "step_checklist",
    "numbered_circles",
    "shield_summary",
    "follow_cta",
]

VisualPackKey = Literal[
    "keynote_editorial",
    "breaking_incident",
    "science_magazine",
    "dev_blueprint",
    "cinema_story",
]

ExplainerThemeKey = Literal[
    "plum_gold",
    "emerald_gold",
    "bronze_gold",
    "cobalt_cyan",
    "violet_neon",
    "crimson_ember",
]

EmblemKey = Literal[
    "spark_ai",
    "code_terminal",
    "shield_check",
    "lightbulb_idea",
    "clock_process",
    "rocket_scale",
    "lantern_guidance",
    "compass_path",
]

EXPLAINER_THEMES: dict[str, dict[str, str]] = {
    "plum_gold": {
        "bg_top": "#1E0A16",
        "bg_mid": "#110710",
        "bg_bot": "#06080D",
        "accent": "#F6C851",
        "accent_soft": "rgba(246, 200, 81, 0.22)",
        "accent_border": "rgba(246, 200, 81, 0.65)",
        "horizon_line": "#D4AE4B",
        "floor_top": "#0C3E2A",
        "floor_bot": "#041910",
        "orb_a": "rgba(246, 200, 81, 0.18)",
        "orb_b": "rgba(16, 185, 129, 0.16)",
    },
    "emerald_gold": {
        "bg_top": "#062619",
        "bg_mid": "#041510",
        "bg_bot": "#03090B",
        "accent": "#34D399",
        "accent_soft": "rgba(52, 211, 153, 0.24)",
        "accent_border": "rgba(52, 211, 153, 0.68)",
        "horizon_line": "#10B981",
        "floor_top": "#0D452F",
        "floor_bot": "#051C13",
        "orb_a": "rgba(34, 197, 94, 0.20)",
        "orb_b": "rgba(246, 200, 81, 0.16)",
    },
    "bronze_gold": {
        "bg_top": "#241706",
        "bg_mid": "#140D05",
        "bg_bot": "#080705",
        "accent": "#FBBF24",
        "accent_soft": "rgba(251, 191, 36, 0.24)",
        "accent_border": "rgba(251, 191, 36, 0.70)",
        "horizon_line": "#CFA848",
        "floor_top": "#1A3224",
        "floor_bot": "#05130C",
        "orb_a": "rgba(245, 158, 11, 0.20)",
        "orb_b": "rgba(56, 189, 248, 0.14)",
    },
    "cobalt_cyan": {
        "bg_top": "#071B3B",
        "bg_mid": "#051024",
        "bg_bot": "#030712",
        "accent": "#38BDF8",
        "accent_soft": "rgba(56, 189, 248, 0.24)",
        "accent_border": "rgba(56, 189, 248, 0.68)",
        "horizon_line": "#0EA5E9",
        "floor_top": "#0B2C4A",
        "floor_bot": "#04111F",
        "orb_a": "rgba(56, 189, 248, 0.20)",
        "orb_b": "rgba(168, 85, 247, 0.16)",
    },
    "violet_neon": {
        "bg_top": "#1F0A38",
        "bg_mid": "#110621",
        "bg_bot": "#05030D",
        "accent": "#C084FC",
        "accent_soft": "rgba(192, 132, 252, 0.24)",
        "accent_border": "rgba(192, 132, 252, 0.68)",
        "horizon_line": "#A855F7",
        "floor_top": "#211042",
        "floor_bot": "#080518",
        "orb_a": "rgba(168, 85, 247, 0.22)",
        "orb_b": "rgba(244, 63, 94, 0.16)",
    },
    "crimson_ember": {
        "bg_top": "#2A0813",
        "bg_mid": "#16050B",
        "bg_bot": "#070306",
        "accent": "#FB7185",
        "accent_soft": "rgba(251, 113, 133, 0.24)",
        "accent_border": "rgba(251, 113, 133, 0.68)",
        "horizon_line": "#F43F5E",
        "floor_top": "#2A121C",
        "floor_bot": "#0C0509",
        "orb_a": "rgba(244, 63, 94, 0.20)",
        "orb_b": "rgba(245, 158, 11, 0.16)",
    },
}

_BN_DIGIT_TRANS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def format_locale_digits(value: int | str, language: str = "bn") -> str:
    txt = str(value)
    return txt.translate(_BN_DIGIT_TRANS) if language == "bn" else txt


def _clean_stage_text(text: str, max_len: int = 34, language: str = "bn") -> str:
    """Strip non-Bangla typo scripts (Cyrillic/Devanagari/Malayalam) and truncate cleanly at word boundaries."""
    cleaned = re.sub(r"[\u0400-\u04FF\u0900-\u097F\u0A00-\u0D7F]+", "", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[:max_len].rsplit(" ", 1)[0].strip()
    return cut if len(cut) >= 3 else cleaned[:max_len].strip()


class ExplainerMilestone(BaseModel):
    step_no: int = Field(ge=1, le=5)
    label: str = Field(max_length=22, description="Ultra-concise 1-2 word Bengali or English milestone tile label.")


class ExplainerSceneStage(BaseModel):
    order_no: int
    theme: ExplainerThemeKey
    stage_mode: StageArchetype
    emblem: EmblemKey = "spark_ai"
    progress_pct: int = Field(ge=0, le=100)
    completed_steps: int = Field(ge=0, le=5)
    active_step: int = Field(ge=1, le=5)
    stage_title: str = Field(default="", max_length=90)
    pills: list[str] = Field(default_factory=list, max_length=5)
    compare_left: str = Field(default="", max_length=65)
    compare_right: str = Field(default="", max_length=65)


class ExplainerPlan(BaseModel):
    topic_badge: str = Field(max_length=38, description="Short topic label displayed in header badge.")
    character_style: Literal["tech_creator", "modern_explainer", "traditional_scholar"] = "modern_explainer"
    milestones: list[ExplainerMilestone] = Field(min_length=4, max_length=5)
    scenes: list[ExplainerSceneStage] = Field(min_length=2, max_length=10)


def _infer_character_style(title: str, genre: str) -> str:
    txt = f"{title} {genre}".lower()
    if any(k in txt for k in ("নামাজ", "ইসলাম", "সুরা", "রমজান", "হাদিস", "কুরআন", "prayer", "islam")):
        return "traditional_scholar"
    if any(k in txt for k in ("ai", "code", "python", "api", "app", "tech", "software", "এআই", "কোড", "টেক", "অ্যাপ")):
        return "tech_creator"
    return "modern_explainer"


def _infer_explainer_emblem(scene_txt: str, title: str) -> EmblemKey:
    txt = f"{scene_txt} {title}".lower()
    if any(k in txt for k in ("নামাজ", "ইসলাম", "সিজদা", "রাকাত", "আল্লাহ", "prayer", "lantern")):
        return "lantern_guidance"
    if any(k in txt for k in ("code", "bug", "git", "api", "terminal", "python", "কোড", "ডেটা")):
        return "code_terminal"
    if any(k in txt for k in ("shield", "safe", "security", "নিরাপদ", "ভুল", "সুরক্ষা", "rule")):
        return "shield_check"
    if any(k in txt for k in ("fast", "speed", "growth", "launch", "rocket", "দ্রুত", "আয়", "গ্রোথ")):
        return "rocket_scale"
    if any(k in txt for k in ("time", "wait", "step", "রাকাত", "সময়", "ধাপ", "মিনিট")):
        return "clock_process"
    if any(k in txt for k in ("idea", "secret", "tip", "রহস্য", "জানেন", "আইডিয়া")):
        return "lightbulb_idea"
    if any(k in txt for k in ("path", "guide", "way", "নিয়ম", "উপায়", "পদ্ধতি")):
        return "compass_path"
    return "spark_ai"


def render_explainer_emblem_svg(emblem: str, accent: str = "#F6C851") -> str:
    """Return high-craft glowing 2D vector SVG illustration for the lower explainer stage."""
    glow_bg = '<defs><filter id="eglow" x="-25%" y="-25%" width="150%" height="150%"><feDropShadow dx="0" dy="0" stdDeviation="10" flood-color="' + accent + '" flood-opacity="0.55"/></filter></defs>'
    if emblem == "shield_check":
        return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
          <circle cx="130" cy="130" r="110" fill="none" stroke="rgba(246,200,81,0.3)" stroke-width="2.5" stroke-dasharray="12 10">
            <animateTransform attributeName="transform" type="rotate" from="0 130 130" to="360 130 130" dur="18s" repeatCount="indefinite"/>
          </circle>
          <path d="M130 22 L218 58 V126 C218 182 178 220 130 238 C82 220 42 182 42 126 V58 Z"
                fill="rgba(246,200,81,0.14)" stroke="{accent}" stroke-width="8" filter="url(#eglow)"/>
          <path d="M130 42 L198 70 V126 C198 170 166 198 130 214 C94 198 62 170 62 126 V70 Z"
                fill="rgba(16,185,129,0.18)" stroke="rgba(255,255,255,0.28)" stroke-width="2.5"/>
          <path d="M92 128 L120 156 L172 100" fill="none" stroke="#22C55E" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>"""
    if emblem == "code_terminal":
        return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
          <rect x="24" y="42" width="212" height="176" rx="22" fill="rgba(12,20,30,0.92)" stroke="{accent}" stroke-width="6" filter="url(#eglow)"/>
          <line x1="24" y1="84" x2="236" y2="84" stroke="rgba(255,255,255,0.16)" stroke-width="3"/>
          <circle cx="54" cy="63" r="6" fill="#EF4444"/><circle cx="76" cy="63" r="6" fill="{accent}"/><circle cx="98" cy="63" r="6" fill="#22C55E"/>
          <path d="M62 122 L92 146 L62 170" fill="none" stroke="{accent}" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
          <line x1="110" y1="170" x2="178" y2="170" stroke="#22C55E" stroke-width="10" stroke-linecap="round">
            <animate attributeName="opacity" values="1;0.3;1" dur="1.1s" repeatCount="indefinite"/>
          </line>
          <line x1="110" y1="128" x2="196" y2="128" stroke="rgba(248,250,252,0.58)" stroke-width="7" stroke-linecap="round"/>
        </svg>"""
    if emblem == "clock_process":
        return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
          <circle cx="130" cy="130" r="102" fill="rgba(246,200,81,0.10)" stroke="{accent}" stroke-width="6" filter="url(#eglow)"/>
          <circle cx="130" cy="130" r="80" fill="none" stroke="#22C55E" stroke-width="4" stroke-dasharray="16 10">
            <animateTransform attributeName="transform" type="rotate" from="0 130 130" to="360 130 130" dur="12s" repeatCount="indefinite"/>
          </circle>
          <path d="M130 68 V130 L172 152" fill="none" stroke="#F8FAFC" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>
          <line x1="130" y1="130" x2="130" y2="62" stroke="{accent}" stroke-width="5" stroke-linecap="round">
            <animateTransform attributeName="transform" type="rotate" from="0 130 130" to="360 130 130" dur="6s" repeatCount="indefinite"/>
          </line>
          <circle cx="130" cy="130" r="11" fill="{accent}"/>
        </svg>"""
    if emblem == "rocket_scale":
        return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
          <circle cx="130" cy="130" r="100" fill="rgba(16,185,129,0.10)" stroke="rgba(246,200,81,0.4)" stroke-width="3" stroke-dasharray="10 10">
            <animateTransform attributeName="transform" type="rotate" from="0 130 130" to="360 130 130" dur="16s" repeatCount="indefinite"/>
          </circle>
          <path d="M130 34 C162 66 174 114 162 162 H98 C86 114 98 66 130 34 Z" fill="rgba(246,200,81,0.22)" stroke="{accent}" stroke-width="7" filter="url(#eglow)"/>
          <circle cx="130" cy="108" r="18" fill="#22C55E" stroke="#F8FAFC" stroke-width="4"/>
          <path d="M98 142 L68 172 H98 Z M162 142 L192 172 H162 Z" fill="{accent}"/>
          <path d="M114 166 L130 226 L146 166" fill="#F97316" opacity="0.9">
            <animate attributeName="opacity" values="0.95;0.55;0.95" dur="0.35s" repeatCount="indefinite"/>
          </path>
        </svg>"""
    if emblem == "lightbulb_idea":
        return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
          <circle cx="130" cy="104" r="82" fill="rgba(246,200,81,0.08)" stroke="{accent}" stroke-width="2.5" stroke-dasharray="8 8">
            <animateTransform attributeName="transform" type="rotate" from="0 130 104" to="360 130 104" dur="14s" repeatCount="indefinite"/>
          </circle>
          <circle cx="130" cy="104" r="64" fill="rgba(246,200,81,0.18)" stroke="{accent}" stroke-width="7" filter="url(#eglow)"/>
          <path d="M104 158 H156 L148 196 H112 Z" fill="rgba(255,255,255,0.18)" stroke="{accent}" stroke-width="5"/>
          <line x1="112" y1="214" x2="148" y2="214" stroke="#22C55E" stroke-width="8" stroke-linecap="round"/>
          <path d="M130 74 V118 M112 96 H148" fill="none" stroke="#F8FAFC" stroke-width="8" stroke-linecap="round"/>
        </svg>"""
    if emblem == "lantern_guidance":
        return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
          <circle cx="130" cy="130" r="96" fill="rgba(246,200,81,0.10)" stroke="rgba(246,200,81,0.42)" stroke-width="3" stroke-dasharray="12 10">
            <animateTransform attributeName="transform" type="rotate" from="0 130 130" to="360 130 130" dur="22s" repeatCount="indefinite"/>
          </circle>
          <path d="M104 54 H156 L176 92 L162 184 H98 L84 92 Z" fill="rgba(246,200,81,0.18)" stroke="{accent}" stroke-width="6.5" filter="url(#eglow)"/>
          <path d="M130 98 C144 118 144 142 130 156 C116 142 116 118 130 98 Z" fill="#FDE68A">
            <animate attributeName="opacity" values="0.95;0.65;0.95" dur="1.4s" repeatCount="indefinite"/>
          </path>
          <circle cx="130" cy="40" r="10" fill="none" stroke="{accent}" stroke-width="5"/>
          <line x1="88" y1="204" x2="172" y2="204" stroke="#22C55E" stroke-width="8" stroke-linecap="round"/>
        </svg>"""
    if emblem == "compass_path":
        return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
          <circle cx="130" cy="130" r="102" fill="rgba(16,185,129,0.12)" stroke="{accent}" stroke-width="7" filter="url(#eglow)"/>
          <circle cx="130" cy="130" r="82" fill="none" stroke="rgba(246,200,81,0.45)" stroke-width="2.5" stroke-dasharray="10 8"/>
          <g>
            <animateTransform attributeName="transform" type="rotate" values="-8 130 130;8 130 130;-8 130 130" dur="3.5s" repeatCount="indefinite"/>
            <polygon points="130,54 152,130 108,130" fill="{accent}"/>
            <polygon points="130,206 152,130 108,130" fill="#22C55E"/>
          </g>
          <circle cx="130" cy="130" r="10" fill="#0B1218" stroke="#F8FAFC" stroke-width="3"/>
        </svg>"""
    # Default: spark_ai (multi-layer glowing holographic AI core)
    return f"""<svg viewBox="0 0 260 260" class="w-full h-full overflow-visible">{glow_bg}
      <circle cx="130" cy="130" r="100" fill="rgba(246,200,81,0.08)" stroke="{accent}" stroke-width="3" stroke-dasharray="10 8">
        <animateTransform attributeName="transform" type="rotate" from="0 130 130" to="360 130 130" dur="18s" repeatCount="indefinite"/>
      </circle>
      <circle cx="130" cy="130" r="76" fill="rgba(16,185,129,0.10)" stroke="#22C55E" stroke-width="3" stroke-dasharray="18 10">
        <animateTransform attributeName="transform" type="rotate" from="360 130 130" to="0 130 130" dur="12s" repeatCount="indefinite"/>
      </circle>
      <path d="M130 38 L152 108 L222 130 L152 152 L130 222 L108 152 L38 130 L108 108 Z"
            fill="rgba(246,200,81,0.28)" stroke="{accent}" stroke-width="7" filter="url(#eglow)"/>
      <circle cx="130" cy="130" r="24" fill="#22C55E" stroke="#F8FAFC" stroke-width="4">
        <animate attributeName="r" values="20;26;20" dur="2.2s" repeatCount="indefinite"/>
      </circle>
      <circle cx="130" cy="30" r="7" fill="#FDE68A"/>
      <circle cx="230" cy="130" r="6" fill="#4ADE80"/>
    </svg>"""


def extract_speech_mouth_frames(
    audio_path: Path | None, duration_sec: float, fps: int = 12
) -> list[int]:
    """Sample normalized speech RMS intensity (0..100) at fixed fps for rhythmic actor lip-sync."""
    n_frames = max(6, int(round(max(1.0, float(duration_sec)) * fps)))
    if not audio_path or not audio_path.exists() or audio_path.suffix.lower() != ".wav":
        # Clean synthetic speech cadence wave when source WAV unavailable
        return [int(55 + 35 * abs((i % 5) - 2) / 2) if (i % 9) < 7 else 8 for i in range(n_frames)]

    import struct
    import wave

    try:
        with wave.open(str(audio_path), "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            pcm = wf.readframes(wf.getnframes())
    except Exception:
        return [50 if (i % 8) < 6 else 5 for i in range(n_frames)]

    if sw != 2 or sr <= 0:
        return [50] * n_frames

    total_samples = len(pcm) // (2 * n_ch)
    samples_per_bin = max(1, int(sr / fps))
    raw_rms: list[float] = []
    for i in range(n_frames):
        st = min(total_samples, i * samples_per_bin)
        en = min(total_samples, st + samples_per_bin)
        if en <= st:
            raw_rms.append(0.0)
            continue
        acc = 0.0
        # Subsample every 4th sample for ultra-fast scan
        step_s = max(1, (en - st) // 160)
        cnt = 0
        for s in range(st, en, step_s):
            v = struct.unpack_from("<h", pcm, s * 2 * n_ch)[0] / 32768.0
            acc += v * v
            cnt += 1
        raw_rms.append((acc / max(1, cnt)) ** 0.5)

    peak = max(raw_rms) if raw_rms else 0.0
    if peak < 0.01:
        return [0] * n_frames
    return [min(100, max(0, int(round((val / peak) ** 0.72 * 100)))) for val in raw_rms]


def _select_visual_pack(title: str, scenes_text: str, genre: str) -> VisualPackKey:
    """Choose a distinct visual art direction world tailored specifically to this reel topic."""
    hay = f"{title} {scenes_text}".lower()
    if genre == "story":
        return "cinema_story"
    if any(k in hay for k in ("suspend", "outage", "ban", "breach", "hack", "leak", "shutdown", "blocked", "warning", "সাসপেন্ড", "ডাউন", "হ্যাক")):
        return "breaking_incident"
    if any(k in hay for k in ("superconduct", "physics", "quantum", "scientist", "laboratory", "0°c", "সেলসিয়াস", "সুপারকন্ডাক্টর", "গবেষক", "আবিষ্কার")):
        return "science_magazine"
    if any(k in hay for k in ("iphone", "honor", "galaxy", "pixel", "smartphone", "snapdragon", "oled", "battery", "mah", "camera", "ফোন", "ডিসপ্লে", "ক্যামেরা", "ব্যাটারি")):
        return "keynote_editorial"
    return "dev_blueprint"


def _localize_mode_kicker(mode: StageArchetype, visual_pack: VisualPackKey, language: str) -> str:
    if language != "bn":
        en_map = {
            "hook_question": "KEY STORY",
            "cinema_fullbleed": "VISUAL BRIEF",
            "spec_bento": "CORE SPECS",
            "story_timeline": "HOW IT UNFOLDED",
            "emblem_reveal": "DEEP DIVE",
            "code_terminal": "SYSTEM TRACE",
            "metric_surge": "KEY METRIC",
            "character_compare": "PROS VS LIMITS",
            "step_checklist": "TAKEAWAYS",
            "numbered_circles": "WORKFLOW",
            "shield_summary": "HIGHLIGHT",
            "follow_cta": "YOUR VERDICT",
        }
        return en_map.get(mode, "TECH BRIEF")
    if visual_pack == "breaking_incident" and mode in {"hook_question", "story_timeline", "emblem_reveal"}:
        return "ব্রেকিং ঘটনা" if mode == "hook_question" else ("ঘটনার ধারাবাহিকতা" if mode == "story_timeline" else "মূল সংকট")
    if visual_pack == "keynote_editorial" and mode in {"spec_bento", "metric_surge", "character_compare"}:
        return "মূল স্পেকস" if mode == "spec_bento" else ("পরীক্ষিত তথ্য" if mode == "metric_surge" else "ভালো বনাম সীমাবদ্ধতা")
    bn_map = {
        "hook_question": "মূল ঘটনা",
        "cinema_fullbleed": "বিস্তারিত প্রেক্ষাপট",
        "spec_bento": "গুরুত্বপূর্ণ ফিচার",
        "story_timeline": "ধাপে ধাপে ঘটনা",
        "emblem_reveal": "সহজ বিশ্লেষণ",
        "code_terminal": "সিস্টেম আর্কিটেকচার",
        "metric_surge": "মূল পরিসংখ্যান",
        "character_compare": "সুবিধা বনাম চ্যালেঞ্জ",
        "step_checklist": "জরুরি পয়েন্ট",
        "numbered_circles": "কার্যপদ্ধতি",
        "shield_summary": "মূল সারসংক্ষেপ",
        "follow_cta": "আপনার মতামত",
    }
    return bn_map.get(mode, "টেক বিশ্লেষণ")


_SPOKEN_FILLER_PREFIXES = (
    "আচ্ছা", "নাম্বারস যদি দেখেন", "সবচেয়ে অবাক করা ব্যাপার", "সবচেয়ে অবাক করা ব্যাপার",
    "টেকনিক্যালি বলতে গেলে", "কিন্তু এখানে একটা টুইস্ট", "একটা টুইস্ট আছে",
    "ভাই আসল কথা", "তাহলে এখন প্রশ্ন", "চলুন দেখি", "দেখেন ভাই", "আরে ভাই",
    "একটু খেয়াল করুন", "একটু খেয়াল করুন", "মানে বুঝতে পারছেন",
    "প্রযুক্তির দুনিয়ায়", "এরপরই ঘটে", "বাস্তবে এর ফল", "বাস্তবে এর মানে", "এ থেকে বাঁচার",
    "তাই সিকিউরিটি", "সব মিলিয়ে", "কিন্তু এর পেছনের কারণ", "তবে হ্যাঁ",
    "listen closely", "here is the catch", "let's look at", "to be honest",
)


def _usable_stage_clause(phrase: str, max_len: int, language: str) -> str:
    """Return cleaned visual stage pill/label text, skipping conversational filler."""
    cleaned = _clean_stage_text(phrase, max_len, language)
    low = cleaned.lower().strip(" :-—।,!?")
    if len(low) < 4:
        return ""
    if any(low.startswith(fp.lower()) for fp in _SPOKEN_FILLER_PREFIXES):
        return ""
    return cleaned


def _pick_scene_emoji(text: str, mode: str, emotion: str = "neutral") -> tuple[str, str]:
    """Select expressive topic- & emotion-matched emoji pair for animated video badges."""
    low = text.lower()
    if any(k in low for k in ("moon", "supermoon", "lunar", "eclipse", "চাঁদ", "পূর্ণিমা", "সুপারমুন")):
        return ("🌕", "✨")
    if any(k in low for k in ("rocket", "starship", "spacex", "nasa", "orbit", "mars", "মহাকাশ", "রকেট")):
        return ("🚀", "🌌")
    if any(k in low for k in ("code", "coding", "api", "terminal", "cli", "freebuff", "open source", "কোডিং", "প্রোগ্রাম")):
        return ("💻", "⚡")
    if any(k in low for k in ("ai", "gpt", "claude", "gemini", "llm", "model", "robot", "এআই", "মডেল", "রোবট")):
        return ("🤖", "✨")
    if any(k in low for k in ("student", "college", "school", "university", "madrassa", "holiday", "কলেজ", "স্কুল", "মাদ্রাসা", "ছুটি", "শিক্ষা")):
        return ("🎓", "⏰")
    if any(k in low for k in ("battery", "charge", "mah", "power", "ব্যাটারি", "চার্জ")):
        return ("🔋", "⚡")
    if any(k in low for k in ("trophy", "win", "record", "best", "champion", "রেকর্ড", "সেরা")):
        return ("🏆", "🌟")
    if any(k in low for k in ("crash", "drop", "fall", "down", "কমেছে", "ধস")):
        return ("📉", "🚨")
    if any(k in low for k in ("weather", "storm", "rain", "cyclone", "flood", "ঝড়", "বৃষ্টি", "আবহাওয়া")):
        return ("🌩️", "🌊")
    if any(k in low for k in ("hack", "security", "breach", "virus", "ban", "warning", "সতর্ক", "হ্যাক", "ঝুঁকি", "নিরাপত্তা")):
        return ("🔒", "🚨")
    if any(k in low for k in ("uv", "lab", "science", "chemical", "catalyst", "quantum", "বিজ্ঞান", "ল্যাব", "কেমিক্যাল")):
        return ("🧪", "💡")
    if any(k in low for k in ("phone", "iphone", "galaxy", "pixel", "camera", "battery", "display", "ফোন", "ব্যাটারি", "ক্যামেরা")):
        return ("📱", "🔥")
    if any(k in low for k in ("$", "million", "funding", "price", "user", "মিলিয়ন", "কোটি", "ফান্ড", "দাম", "ব্যবহারকারী")):
        return ("📈", "💰")
    if any(k in low for k in ("ad", "ads", "বিজ্ঞাপন", "বিরক্তি", "ফ্রি", "free", "subscription", "সাবস্ক্রিপশন")):
        return ("⚖️", "💡")
    mode_defaults: dict[str, tuple[str, str]] = {
        "cinema_fullbleed": ("🔥", "✨"),
        "hook_question": ("🤯", "⚡"),
        "spec_bento": ("🧩", "💎"),
        "metric_surge": ("📊", "🚀"),
        "story_timeline": ("🧭", "✨"),
        "character_compare": ("⚔️", "✨"),
        "code_terminal": ("💻", "⚡"),
        "step_checklist": ("✅", "🎯"),
        "numbered_circles": ("🔄", "⚡"),
        "shield_summary": ("🛡️", "💎"),
        "follow_cta": ("💬", "🚀"),
    }
    if emotion in {"urgent", "shock"}:
        return ("⚡", "🔥")
    return mode_defaults.get(mode, ("💡", "✨"))


def direct_explainer_clone_scenes(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str = "tech",
    language: str = "bn",
) -> dict[int, dict[str, Any]]:
    """Plan per-scene dynamic motion-graphics compositions tailored uniquely to every topic (zero static boxes)."""
    if not scenes:
        return {}

    char_style = _infer_character_style(title, genre)
    joined_scenes_text = " ".join(
        f"{s.get('on_screen_headline', '')} {s.get('narration_text', '')}" for s in scenes
    )
    visual_pack: VisualPackKey = _select_visual_pack(title, joined_scenes_text, genre)
    milestone_target = 4 if len(scenes) <= 5 else 5
    summary = [
        {
            "order_no": int(s["order_no"]),
            "template_type": str(s.get("template_type") or ""),
            "headline": str(s.get("on_screen_headline") or "")[:65],
            "subtext": str(s.get("on_screen_subtext") or "")[:80],
            "narration": str(s.get("narration_text") or "")[:140],
        }
        for s in scenes
    ]

    prompt = (
        f"You are directing a bespoke vertical Reel visually tailored to THIS specific topic (visual_pack={visual_pack}).\n"
        f"NEVER make two unrelated videos look like the same template card box.\n"
        f"Title: {title} | Language: {language} | Genre: {genre}\n"
        f"CRITICAL LANGUAGE RULE: Write topic_badge, milestones, stage_title, pills, and compare_left/compare_right STRICTLY in language={language} (keep short hardware/unit tokens like 120Hz OLED, 12GB, $449, GCP intact).\n"
        f"Plan:\n"
        f"1. topic_badge: crisp topic tag (10-24 chars in language={language}).\n"
        f"2. milestones: exactly {milestone_target} brief 1-2 word beat labels in {language}.\n"
        f"3. scenes: for EVERY scene in order_no:\n"
        f"   - theme: cycle distinctly across 'plum_gold', 'cobalt_cyan', 'emerald_gold', 'violet_neon', 'bronze_gold', 'crimson_ember' fitting {visual_pack} (NEVER repeat two consecutive scenes!).\n"
        f"   - stage_mode: pick genuinely varied editorial compositions matching scene meaning:\n"
        f"       'cinema_fullbleed' -> full-bleed motion photography + kinetic lower-third headline (great for hooks/visual reveals!)\n"
        f"       'spec_bento' -> clean 2-3 tile factual/spec cards (hardware/feature breakdowns)\n"
        f"       'story_timeline' -> connected Step 1->2->3 causal narrative chain (great for incidents, science & multi-part flows)\n"
        f"       'metric_surge' -> large stat spotlight (USE ONLY when the scene states an explicit real number/price/metric!)\n"
        f"       'character_compare' -> Pros/Update vs Caveat/Limitation split\n"
        f"       'emblem_reveal' -> multi-shot photo cinema frame + compact insight\n"
        f"       'code_terminal' -> USE ONLY if code, API, CLI, or terminal logs are actually discussed\n"
        f"       'step_checklist' -> staggered takeaway rows\n"
        f"       'follow_cta' -> final scene verdict + debate question CTA\n"
        f"     NEVER repeat the same stage_mode in two consecutive scenes!\n"
        f"   - emblem: spark_ai, code_terminal, shield_check, lightbulb_idea, clock_process, rocket_scale, lantern_guidance, compass_path.\n"
        f"   - progress_pct: smooth progression 0 -> 100 across scenes.\n"
        f"   - completed_steps: 0..{milestone_target}.\n"
        f"   - active_step: 1..{milestone_target}.\n"
        f"   - stage_title: punchy visual headline (max 48 chars, in {language}, NO filler).\n"
        f"   - pills: 2-3 factual highlights (2-6 words each, in {language}; NEVER copy stage_title or conversational filler like 'আচ্ছা দেখেন').\n"
        f"   - compare_left / compare_right: crisp contrasting phrases (e.g., limitation vs benefit) for character_compare.\n"
        f"Scenes:\n{json.dumps(summary, ensure_ascii=False)}"
    )

    plan_obj: ExplainerPlan | None = None
    if ai_router.has_gemini():
        for model_role in ("director", "fast"):
            try:
                plan_obj = ai_router.gemini_structured(
                    prompt=prompt,
                    schema_cls=ExplainerPlan,
                    model=get_model(model_role),
                )
                if plan_obj is not None:
                    break
            except Exception:
                plan_obj = None

    # Only fall back to local Ollama when Gemini key is absent (prevents 8GB M1 RAM swap stalls during visual rendering)
    if plan_obj is None and not ai_router.has_gemini():
        raw_ollama = ai_router.ollama_generate_json(
            'Return JSON {"topic_badge":str,"character_style":"tech_creator","milestones":[{"step_no":1,"label":str}],"scenes":[{"order_no":1,"theme":"cobalt_cyan","stage_mode":"hook_question","emblem":"spark_ai","progress_pct":0,"completed_steps":0,"active_step":1,"stage_title":str,"pills":[str],"compare_left":"","compare_right":""}]}. '
            + prompt
        )
        if raw_ollama:
            try:
                plan_obj = ExplainerPlan.model_validate(raw_ollama)
            except Exception:
                plan_obj = None

    # Build topic-derived chapter labels cleanly instead of generic fixed boilerplate
    scene_head_labels = [
        _clean_stage_text(str(s.get("on_screen_headline") or ""), 20, language)
        for s in scenes
        if str(s.get("on_screen_headline") or "").strip()
    ]
    milestones_out: list[dict[str, Any]] = []
    if plan_obj and plan_obj.milestones:
        for i, m in enumerate(plan_obj.milestones[:milestone_target]):
            fb = scene_head_labels[i] if i < len(scene_head_labels) else format_locale_digits(i + 1, language)
            milestones_out.append(
                {
                    "step_no": i + 1,
                    "step_label": format_locale_digits(i + 1, language),
                    "label": _clean_stage_text(m.label, 22, language) or fb,
                }
            )
    while len(milestones_out) < milestone_target:
        idx = len(milestones_out)
        fb = scene_head_labels[idx % len(scene_head_labels)] if scene_head_labels else format_locale_digits(idx + 1, language)
        milestones_out.append(
            {
                "step_no": idx + 1,
                "step_label": format_locale_digits(idx + 1, language),
                "label": fb,
            }
        )

    raw_title_clean = re.sub(r"#\S+", "", title)
    if language == "bn":
        bn_parts = [p.strip() for p in re.split(r"\s*[—–|]+\s*|\s+[:\-]+\s+", raw_title_clean) if re.search(r"[\u0980-\u09FF]", p)]
        title_fallback = _clean_stage_text(bn_parts[0] if bn_parts else raw_title_clean, 28, language)
    else:
        title_fallback = _clean_stage_text(raw_title_clean, 28, language)
    # Never end a topic badge mid-phrase on a dangling preposition/article (e.g. 'Roblox Sued By FTC Over')
    title_fallback = re.sub(
        r"\s+\b(?:over|about|with|for|by|of|in|on|to|and|the|or|a|an|at|from)\b\s*$",
        "",
        title_fallback,
        flags=re.IGNORECASE,
    ).strip()

    ai_badge = _clean_stage_text(plan_obj.topic_badge, 32, language) if plan_obj and plan_obj.topic_badge.strip() else ""
    ai_badge = re.sub(
        r"\s+\b(?:over|about|with|for|by|of|in|on|to|and|the|or|a|an|at|from)\b\s*$",
        "",
        ai_badge,
        flags=re.IGNORECASE,
    ).strip()
    if language == "bn" and ai_badge and not re.search(r"[\u0980-\u09FF]", ai_badge) and re.search(r"[\u0980-\u09FF]", title_fallback):
        ai_badge = title_fallback

    clean_badge = (
        ai_badge
        or title_fallback
        or ("সহজ বিশ্লেষণ" if language == "bn" else "Deep Dive")
    )
    resolved_char = plan_obj.character_style if plan_obj else char_style
    if char_style == "traditional_scholar":
        resolved_char = "traditional_scholar"

    ai_scene_map = {int(s.order_no): s for s in plan_obj.scenes} if plan_obj else {}

    tpl_to_stage: dict[str, StageArchetype] = {
        "hook_title_card": "cinema_fullbleed" if visual_pack in {"science_magazine", "cinema_story"} else "hook_question",
        "viral_hook_banner": "hook_question",
        "viral_hook_pill": "spec_bento",
        "news_headline_card": "story_timeline" if visual_pack == "breaking_incident" else ("spec_bento" if visual_pack == "keynote_editorial" else "cinema_fullbleed"),
        "code_diff_card": "code_terminal" if visual_pack == "dev_blueprint" else "spec_bento",
        "metric_counter_card": "metric_surge",
        "comparison_split_card": "character_compare",
        "split_reaction_hook": "character_compare",
        "product_showcase_card": "spec_bento",
        "cta_outro_card": "follow_cta",
    }
    pack_archetypes: dict[VisualPackKey, list[StageArchetype]] = {
        "keynote_editorial": ["cinema_fullbleed", "spec_bento", "metric_surge", "emblem_reveal", "character_compare", "step_checklist"],
        "breaking_incident": ["story_timeline", "cinema_fullbleed", "character_compare", "emblem_reveal", "step_checklist"],
        "science_magazine": ["cinema_fullbleed", "metric_surge", "story_timeline", "emblem_reveal", "character_compare", "spec_bento"],
        "dev_blueprint": ["code_terminal", "spec_bento", "metric_surge", "numbered_circles", "character_compare", "emblem_reveal"],
        "cinema_story": ["cinema_fullbleed", "story_timeline", "shield_summary", "emblem_reveal", "step_checklist"],
    }
    pack_themes: dict[VisualPackKey, list[ExplainerThemeKey]] = {
        "keynote_editorial": ["bronze_gold", "cobalt_cyan", "plum_gold", "emerald_gold", "crimson_ember"],
        "breaking_incident": ["crimson_ember", "bronze_gold", "cobalt_cyan", "violet_neon", "plum_gold"],
        "science_magazine": ["emerald_gold", "violet_neon", "cobalt_cyan", "bronze_gold", "plum_gold"],
        "dev_blueprint": ["cobalt_cyan", "violet_neon", "emerald_gold", "plum_gold", "crimson_ember"],
        "cinema_story": ["plum_gold", "bronze_gold", "emerald_gold", "cobalt_cyan", "crimson_ember"],
    }
    archetype_cycle = pack_archetypes[visual_pack]
    theme_cycle = pack_themes[visual_pack]

    n = len(scenes)
    out: dict[int, dict[str, Any]] = {}
    prev_mode = ""
    used_modes: set[str] = set()
    prev_theme = ""
    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        ai_s = ai_scene_map.get(order_no)
        tpl_raw = str(sc.get("template_type") or "").strip()
        sc_txt = f"{sc.get('on_screen_headline', '')} {sc.get('on_screen_subtext', '')} {sc.get('narration_text', '')}"
        headline = str(sc.get("on_screen_headline") or "").strip()
        subtext = str(sc.get("on_screen_subtext") or "").strip()

        # Extract concrete verified metric FIRST so metric_surge is NEVER chosen without a real stat
        metric_text = f"{headline} {subtext} {sc.get('narration_text', '')}"
        metric_matches = [
            m.group(1).strip()
            for m in re.finditer(
                r"([$৳€£]?[\d০-৯]+(?:[.,][\d০-৯]+)*\s*(?:°[CFcf]?|°|x|×|%|(?:mAh|GB|TB|MB|fps|ms|ns|Hz|kHz|GHz|Wh|nm|MP|W|V|K|M|B|s|গুণ|কোটি|লাখ|হাজার|ঘণ্টা|মিনিট|জিবি|গ্রাম|ইঞ্চি|নিট)\b)?)",
                metric_text,
            )
            if m.group(1).strip()
        ]
        unit_metric = next(
            (cand for cand in metric_matches if re.search(r"[^\d০-৯.,\s]", cand)),
            "",
        )
        nonzero_metric = next(
            (cand for cand in metric_matches if re.sub(r"[0০.,\s]", "", cand)),
            "",
        )
        real_metric = unit_metric or nonzero_metric
        metric_val = real_metric[:12] if real_metric else ""

        if n == 1:
            pct = 100
        elif idx == 0:
            pct = 0
        elif idx == n - 1:
            pct = 100
        else:
            pct = int(round((idx / max(1, n - 1)) * 100))

        prev_pct = 0 if idx == 0 else int(out[int(scenes[idx - 1]["order_no"])]["progress_pct"])
        if ai_s and ai_s.progress_pct >= prev_pct and (idx > 0 or ai_s.progress_pct <= 15):
            pct = max(prev_pct, min(100, ai_s.progress_pct))

        completed = min(milestone_target, int((pct / 100) * milestone_target + 0.001))
        if idx == n - 1:
            completed = milestone_target
        active_step = min(milestone_target, completed + 1)

        is_code_scene = visual_pack == "dev_blueprint" or any(
            k in sc_txt.lower() for k in ("code", "api", "terminal", "cli", "git", "python", "server", "এপিআই", "কোড")
        )
        if idx == 0:
            mode: StageArchetype = (
                "cinema_fullbleed"
                if (ai_s and ai_s.stage_mode == "cinema_fullbleed") or visual_pack in {"science_magazine", "cinema_story"}
                else "hook_question"
            )
        elif idx == n - 1:
            mode = ai_s.stage_mode if (ai_s and ai_s.stage_mode in {"follow_cta", "shield_summary"}) else "follow_cta"
        else:
            all_variety_pool: list[StageArchetype] = list(
                dict.fromkeys([
                    *archetype_cycle,
                    "spec_bento",
                    "story_timeline",
                    "emblem_reveal",
                    "step_checklist",
                    "numbered_circles",
                    "character_compare",
                    "shield_summary",
                    "cinema_fullbleed",
                ])
            )
            cand = ai_s.stage_mode if (ai_s and ai_s.stage_mode) else tpl_to_stage.get(tpl_raw)
            if cand == "code_terminal" and not is_code_scene:
                cand = "spec_bento" if visual_pack == "keynote_editorial" else "story_timeline"
            if cand == "metric_surge" and not metric_val:
                cand = "spec_bento" if visual_pack == "keynote_editorial" else "numbered_circles"
            if cand and cand != prev_mode and cand not in used_modes and cand not in {"hook_question", "follow_cta"}:
                mode = cand
            else:
                fresh_pool = [
                    m for m in all_variety_pool
                    if m not in used_modes
                    and m != prev_mode
                    and m not in {"hook_question", "follow_cta"}
                    and (m != "metric_surge" or metric_val)
                    and (m != "code_terminal" or is_code_scene)
                ]
                if not fresh_pool:
                    fresh_pool = [
                        m for m in all_variety_pool
                        if m != prev_mode and (m != "metric_surge" or metric_val) and (m != "code_terminal" or is_code_scene)
                    ]
                mode = fresh_pool[(idx + 1) % len(fresh_pool)] if fresh_pool else "emblem_reveal"
        prev_mode = mode
        used_modes.add(mode)

        theme_cand = ai_s.theme if (ai_s and ai_s.theme in EXPLAINER_THEMES) else theme_cycle[idx % len(theme_cycle)]
        if theme_cand == prev_theme:
            theme_cand = theme_cycle[(idx + 1) % len(theme_cycle)]
            if theme_cand == prev_theme:
                theme_cand = theme_cycle[0] if theme_cycle[0] != prev_theme else theme_cycle[-1]
        prev_theme = theme_cand
        theme_key: ExplainerThemeKey = theme_cand
        theme = EXPLAINER_THEMES[theme_key]
        emblem: EmblemKey = (
            "shield_check"
            if mode == "shield_summary"
            else (ai_s.emblem if (ai_s and ai_s.emblem) else _infer_explainer_emblem(sc_txt, title))
        )

        # Prefer Bangla headline when language=='bn' so stage never shows pure-English cards under Bangla audio
        ai_title = ai_s.stage_title.strip() if ai_s else ""
        has_bn_head = bool(re.search(r"[\u0980-\u09FF]", headline))
        has_bn_ai = bool(re.search(r"[\u0980-\u09FF]", ai_title))
        if language == "bn":
            if has_bn_head:
                raw_stage_title = headline
            elif has_bn_ai:
                raw_stage_title = ai_title
            else:
                raw_stage_title = _usable_stage_clause(str(sc.get("narration_text") or ""), 64, language) or headline or subtext
        else:
            raw_stage_title = headline or ai_title or subtext
        stage_title = _clean_stage_text(raw_stage_title, 68, language)

        _connector_stops = {
            "অর্থাৎ", "তবে", "কিন্তু", "তাই", "ফলে", "আর", "এবং", "সোজা কথায়", "সোজা কথায়",
            "আসল", "এখানে", "এবার", "কারণ", "মূলত", "তবে হ্যাঁ", "অথচ", "তাছাড়া", "তাছাড়া",
        }
        pills: list[str] = []
        stage_title_low = stage_title.lower().strip(" .!?।")
        for raw_p in (ai_s.pills if ai_s else []):
            usable = _usable_stage_clause(raw_p, 56, language)
            if usable and (usable.strip(" .!?।,:") in _connector_stops or len(usable.strip(" .!?।,:")) < 6):
                usable = ""
            if language == "bn" and usable and not re.search(r"[\u0980-\u09FF\d]", usable):
                usable = ""
            if usable and usable.lower().strip(" .!?।") != stage_title_low and usable not in pills:
                pills.append(usable)
        pills = pills[:4]
        if language == "bn":
            pills = [re.sub(r"\bরিজিনাল\b", "অরিজিনাল", p) for p in pills]
        if len(pills) < 2:
            factual_src = [p.strip() for p in re.split(r"[।,;?•!\n]+", f"{subtext}। {headline}") if len(p.strip()) >= 6]
            factual_candidates = (
                [p for p in factual_src if re.search(r"[\u0980-\u09FF]", p)] + factual_src
                if language == "bn"
                else factual_src
            )
            for part in factual_candidates:
                usable = _usable_stage_clause(part, 54, language)
                if usable and (usable.strip(" .!?।,:") in _connector_stops or len(usable.strip(" .!?।,:")) < 6):
                    continue
                if usable and usable.lower().strip(" .!?।") != stage_title_low and usable not in pills:
                    pills.append(usable)
                if len(pills) >= 3:
                    break
            if len(pills) < 2:
                narration_src = [p.strip() for p in re.split(r"[।,;?•!\n]+", str(sc.get("narration_text", ""))) if len(p.strip()) >= 6]
                for part in narration_src:
                    usable = _usable_stage_clause(part, 54, language)
                    if usable and (usable.strip(" .!?।,:") in _connector_stops or len(usable.strip(" .!?।,:")) < 6):
                        continue
                    if usable and usable.lower().strip(" .!?।") != stage_title_low and usable not in pills:
                        pills.append(usable)
                    if len(pills) >= 2:
                        break
            if not pills:
                pills = [_clean_stage_text(subtext or stage_title, 44, language) or clean_badge]

        c_left_raw = ai_s.compare_left if (ai_s and ai_s.compare_left.strip()) else ""
        c_right_raw = ai_s.compare_right if (ai_s and ai_s.compare_right.strip()) else ""
        narr_clauses = [
            _usable_stage_clause(part.strip(), 50, language)
            for part in re.split(r"[।,;?!\n]+", str(sc.get("narration_text") or ""))
            if len(part.strip()) >= 8
        ]
        narr_clauses = [c for c in narr_clauses if c and c.lower().strip(" .!?।") != stage_title_low]
        c_left_fb = (
            next((p for p in pills if p.lower().strip(" .!?।") != stage_title_low and (language != "bn" or re.search(r"[\u0980-\u09FF]", p))), "")
            or (narr_clauses[0] if narr_clauses else _clean_stage_text(headline, 52, language))
        )
        c_right_fb = (
            next(
                (p for p in pills if p != c_left_fb and p.lower().strip(" .!?।") != stage_title_low and (language != "bn" or re.search(r"[\u0980-\u09FF]", p))),
                "",
            )
            or (narr_clauses[1] if len(narr_clauses) > 1 else (narr_clauses[0] if narr_clauses and narr_clauses[0] != c_left_fb else _usable_stage_clause(subtext, 52, language)))
            or _clean_stage_text(clean_badge, 52, language)
        )
        c_left = _usable_stage_clause(c_left_raw, 52, language)
        if not c_left or c_left.lower().strip(" .!?।") == stage_title_low or (language == "bn" and not re.search(r"[\u0980-\u09FF]", c_left)):
            c_left = c_left_fb
        c_right = _usable_stage_clause(c_right_raw, 52, language)
        if not c_right or c_right.lower().strip(" .!?।") in {stage_title_low, c_left.lower().strip(" .!?।")} or (language == "bn" and not re.search(r"[\u0980-\u09FF]", c_right)):
            c_right = c_right_fb
        if c_right.lower().strip(" .!?।") == c_left.lower().strip(" .!?।"):
            c_right = narr_clauses[-1] if narr_clauses and narr_clauses[-1] != c_left else _clean_stage_text(clean_badge, 52, language)

        sub_parts = [ln.strip() for ln in re.split(r"[\n•;|]+|,\s+", subtext) if ln.strip()]
        code_lines = sub_parts[:4] if len(sub_parts) >= 2 else [
            _clean_stage_text(stage_title, 42, language),
            *[_clean_stage_text(p, 46, language) for p in pills[:3]],
        ]

        persisted_raw = str(sc.get("stage_data_json") or "").strip()
        persisted: dict[str, Any] = {}
        if persisted_raw and persisted_raw != "{}":
            try:
                loaded = json.loads(persisted_raw)
                if isinstance(loaded, dict):
                    persisted = loaded
            except Exception:
                persisted = {}

        is_hw_topic = any(
            k in f"{title} {sc_txt}".lower()
            for k in ("phone", "snapdragon", "chip", "battery", "display", "camera", "ram", "oled", "honor", "iphone", "galaxy", "pixel", "gadget")
        )
        terminal_title = "hardware_specs.log" if is_hw_topic else "system_trace.log"
        persisted_mode = str(persisted.get("stage_mode") or "")
        # Never keep a stale persisted mode that duplicates an earlier scene's layout
        resolved_mode = mode if (not persisted_mode or persisted_mode in (used_modes - {mode})) else persisted_mode
        if resolved_mode not in used_modes:
            used_modes.add(resolved_mode)

        sid_num = int(sc.get("script_id") or 1)
        seed_idx = sid_num * 7 + order_no * 3

        # Dynamic topic-aware kicker labels so no two videos reuse identical static headers
        kicker_pools_bn: dict[str, tuple[str, ...]] = {
            "character_compare": ("বাস্তব তুলনা", "দুই দিকের হিসাব", "কী বদলাচ্ছে", "মূল পার্থক্য", "লাভ বনাম বাস্তবতা"),
            "spec_bento": ("মূল পয়েন্ট", "গুরুত্বপূর্ণ দিক", "ভেতরের ফিচার", "যা জানতে হবে"),
            "metric_surge": ("বড় সংখ্যা", "রিয়েল ডাটা", "পরিসংখ্যান", "চমকানো তথ্য"),
            "story_timeline": ("ঘটনার ক্রম", "কীভাবে ঘটছে", "ধাপে ধাপে", "পুরো প্রক্রিয়া"),
            "step_checklist": ("কাজের তালিকা", "লক্ষ্য করুন", "গুরুত্বপূর্ণ চেকলিস্ট"),
            "code_terminal": ("টেক আর্কিটেকচার", "সিস্টেম ইনসাইড", "ডেভেলপার নোট"),
            "shield_summary": ("চূড়ান্ত সারাংশ", "মূল টেকঅ্যাওয়ে", "একনজরে আসল কথা"),
            "follow_cta": ("আপনার মতামত", "কমেন্টে জানান", "কী মনে হয়?"),
            "cinema_fullbleed": ("ব্রেকিং আপডেট", "আজকের বড় খবর", "মূল প্রেক্ষাপট", "হট টপিক"),
            "hook_question": ("ভাবার বিষয়", "সত্যি কি সম্ভব?", "জেনে নিন", "অবাক তথ্য"),
        }
        if language == "bn":
            k_pool = kicker_pools_bn.get(resolved_mode)
            kicker_lbl = k_pool[seed_idx % len(k_pool)] if k_pool else _localize_mode_kicker(resolved_mode, visual_pack, language)  # type: ignore[arg-type]
        else:
            kicker_lbl = _localize_mode_kicker(resolved_mode, visual_pack, language)  # type: ignore[arg-type]

        compare_pairs_bn = (
            ("আগের সীমাবদ্ধতা", "নতুন সম্ভাবনা"),
            ("সমস্যার দিক", "বাস্তব সমাধান"),
            ("পুরনো নিয়ম", "স্মার্ট পরিবর্তন"),
            ("ঝুঁকি বা বাধা", "মূল সুবিধা"),
            ("সাধারণ ধারণা", "আসল বাস্তবতা"),
        )
        compare_pairs_en = (
            ("OLD LIMIT", "NEW EDGE"),
            ("THE FRICTION", "THE PAYOFF"),
            ("BEFORE", "RIGHT NOW"),
            ("TRADEOFF", "REAL GAIN"),
        )
        if language == "bn":
            comp_l_lbl, comp_r_lbl = compare_pairs_bn[seed_idx % len(compare_pairs_bn)]
        else:
            comp_l_lbl, comp_r_lbl = compare_pairs_en[seed_idx % len(compare_pairs_en)]

        compare_variants = ("side_by_side", "verdict_bar", "shift_arrow", "diagonal_duel")
        compare_variant = compare_variants[seed_idx % len(compare_variants)]
        layout_variant = ("a", "b", "c")[seed_idx % 3]
        hero_emoji, alt_emoji = _pick_scene_emoji(f"{title} {sc_txt}", resolved_mode, str(sc.get("emotion") or "neutral"))

        # Deep VFX preset, expressive host mood, cinema transition & Noto animated emoji lookup
        vfx_by_pack: dict[str, tuple[str, ...]] = {
            "breaking_incident": ("radar_scan", "shockwave_pulse", "embers", "light_leak", "hud_telemetry"),
            "science_magazine": ("aurora_beams", "light_leak", "radar_scan", "shockwave_pulse", "embers"),
            "keynote_editorial": ("light_leak", "aurora_beams", "hud_telemetry", "embers", "confetti_burst"),
            "dev_blueprint": ("hud_telemetry", "aurora_beams", "radar_scan", "shockwave_pulse", "light_leak"),
            "cinema_story": ("embers", "light_leak", "aurora_beams", "confetti_burst", "shockwave_pulse"),
        }
        vfx_pool = vfx_by_pack.get(visual_pack, ("aurora_beams", "embers", "light_leak", "radar_scan", "hud_telemetry"))
        vfx_preset = vfx_pool[(seed_idx + idx) % len(vfx_pool)]
        if resolved_mode == "follow_cta":
            vfx_preset = "confetti_burst"
        elif resolved_mode == "code_terminal" and is_code_scene:
            vfx_preset = "matrix_rain"

        emotion_low = str(sc.get("emotion") or "neutral").lower()
        if idx == 0 or emotion_low in {"shock", "surprised", "curious"}:
            host_mood = "shocked"
        elif emotion_low in {"urgent", "warning", "alert", "tense"} or visual_pack == "breaking_incident":
            host_mood = "warning"
        elif resolved_mode == "follow_cta" or emotion_low in {"excited", "celebrate", "happy"}:
            host_mood = "celebrating"
        elif resolved_mode == "character_compare":
            host_mood = "thinking"
        elif resolved_mode == "metric_surge":
            host_mood = "pointing_up"
        else:
            host_mood = "explaining"

        transition_pool = (
            "zoomin",
            "wiperight",
            "smoothup",
            "circleopen",
            "fadewhite",
            "smoothleft",
            "slidedown",
            "wipeleft",
        )
        transition_fx = transition_pool[(seed_idx + idx * 3) % len(transition_pool)]
        if idx == 0:
            transition_fx = "zoomin"
        elif emotion_low in {"urgent", "shock"}:
            transition_fx = "fadewhite"

        from engine.brand_icons import detect_scene_brands
        from engine.fluent_3d_icons import build_icon_timeline, ensure_scene_3d_icons
        from engine.vfx_assets import ensure_noto_emoji_gif, resolve_content_sfx_key

        brand_icons = detect_scene_brands(
            f"{sc.get('on_screen_headline') or ''} {sc.get('on_screen_subtext') or ''} {sc.get('narration_text') or ''}",
            max_icons=3,
        )
        sc_dur_f = float(sc.get("duration_sec") or 6.0)
        icon_timeline = build_icon_timeline(
            f"{sc.get('narration_text') or ''} {sc.get('on_screen_headline') or ''}",
            duration_sec=sc_dur_f,
            stage_mode=resolved_mode,
            scene_index=order_no,
            max_icons=4,
        )
        icons_3d = icon_timeline[:2] if icon_timeline else ensure_scene_3d_icons(
            f"{sc.get('on_screen_headline') or ''} {sc.get('narration_text') or ''}",
            stage_mode=resolved_mode,
            scene_index=order_no,
            max_icons=2,
        )

        if "used_exp_emojis" not in locals():
            used_exp_emojis: set[str] = set()
            used_exp_gifs: set[str] = set()
        _exp_fb_emojis = ("🚨", "⚖️", "⚠️", "💡", "📊", "🛡️", "🎯", "💬", "🚀", "🔥", "🔍", "📌")
        hero_emoji_gif = ""
        for _cand_em in (hero_emoji, *_exp_fb_emojis):
            if _cand_em in used_exp_emojis:
                continue
            _g = ensure_noto_emoji_gif(_cand_em, fallback_cp="1f525")
            if _g and _g not in used_exp_gifs:
                hero_emoji = _cand_em
                hero_emoji_gif = _g
                break
        if not hero_emoji_gif:
            hero_emoji_gif = ensure_noto_emoji_gif(hero_emoji, fallback_cp="1f525")
        used_exp_emojis.add(hero_emoji)
        if hero_emoji_gif:
            used_exp_gifs.add(hero_emoji_gif)

        alt_emoji_gif = ensure_noto_emoji_gif(alt_emoji, fallback_cp="2728")
        content_sfx = resolve_content_sfx_key(f"{title} {sc_txt}", resolved_mode, fallback="pop")
        is_serious_news = visual_pack == "breaking_incident" or any(
            k in f"{title} {sc_txt}".lower()
            for k in ("lawsuit", "sue", "sued", "child", "safety", "scam", "breach", "hack", "মামলা", "শিশু", "ঝুঁকি", "প্রতারণা", "হ্যাক")
        )
        show_host_pip = (not is_serious_news) and (resolved_mode not in {"shield_summary", "cinema_fullbleed"} or idx in {0, n - 1})
        host_side = "right" if (idx % 2 == 0) else "left"
        punch_zoom = idx == 0 or resolved_mode in {"metric_surge", "character_compare", "follow_cta"} or host_mood in {"shocked", "warning"}

        stage_payload = {
            "visual_pack": visual_pack,
            "kicker_label": kicker_lbl,
            "compare_left_label": comp_l_lbl,
            "compare_right_label": comp_r_lbl,
            "compare_variant": compare_variant,
            "layout_variant": layout_variant,
            "hero_emoji": hero_emoji,
            "alt_emoji": alt_emoji,
            "hero_emoji_gif": hero_emoji_gif,
            "alt_emoji_gif": alt_emoji_gif,
            "brand_icons": brand_icons,
            "icons_3d": icons_3d,
            "icon_timeline": icon_timeline,
            "content_sfx": content_sfx,
            "vfx_preset": vfx_preset,
            "host_mood": host_mood,
            "show_host_pip": show_host_pip,
            "host_side": host_side,
            "transition_fx": transition_fx,
            "punch_zoom": punch_zoom,
            "hide_header_pill": idx == 0,
            "topic_badge": clean_badge.rstrip(":-–—।").strip(),
            "character_style": resolved_char,
            "terminal_title": str(persisted.get("terminal_title") or terminal_title),
            "milestones": milestones_out,
            "theme_key": theme_key,
            "theme": theme,
            "stage_mode": resolved_mode,
            "emblem": persisted.get("emblem") or emblem,
            "emblem_svg": render_explainer_emblem_svg(str(persisted.get("emblem") or emblem), theme["accent"]),
            "progress_pct": int(persisted.get("progress_pct", pct)),
            "prev_progress_pct": prev_pct,
            "pct_label": format_locale_digits(int(persisted.get("progress_pct", pct)), language) + "%",
            "completed_steps": int(persisted.get("completed_steps", completed)),
            "active_step": int(persisted.get("active_step", active_step)),
            "stage_title": str(persisted.get("stage_title") or stage_title),
            "short_label": " ".join(str(persisted.get("stage_title") or stage_title).rstrip(":-–—।").split()[:4]),
            "stage_subtext": _clean_stage_text(subtext, 44, language),
            "pills": [
                p for p in (persisted.get("pills") or pills)
                if str(p).strip() and str(p).strip().lower() != str(persisted.get("stage_title") or stage_title).strip().lower()
                and str(p).strip().lower() != _clean_stage_text(subtext, 44, language).strip().lower()
            ][:3],
            "compare_left": str(persisted.get("compare_left") or c_left),
            "compare_right": str(persisted.get("compare_right") or c_right),
            "metric_value": metric_val or (format_locale_digits(order_no, language) + "x"),
            "code_lines": code_lines[:5],
            "circle_labels": [format_locale_digits(i + 1, language) for i in range(max(3, min(4, len(pills))))],
            "cta_share": "শেয়ার করুন" if language == "bn" else "Share",
            "cta_follow": "+ ফলো করুন" if language == "bn" else "+ Follow",
            "scene_index": order_no,
            "total_scenes": n,
            "mouth_frames": [],
        }
        stage_payload["sub_cues"] = build_explainer_cue_timeline(
            scene_dur=float(sc.get("duration_sec") or 5.5),
            narration_text=str(sc.get("narration_text") or ""),
            stage_payload=stage_payload,
            language=language,
            word_events=None,
        )
        out[order_no] = stage_payload
    try:
        from agent.scene_verifier import verify_and_repair_scene_directions

        ordered_stages = [out[int(sc["order_no"])] for sc in scenes if int(sc["order_no"]) in out]
        verify_and_repair_scene_directions(
            scenes,
            ordered_stages,
            script_id=int(scenes[0].get("script_id") or 0) if scenes else None,
        )
    except Exception:
        pass
    return out


def build_explainer_cue_timeline(
    scene_dur: float,
    narration_text: str,
    stage_payload: dict[str, Any],
    language: str = "bn",
    word_events: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build 0.8s-1.6s word-synced choreography cues across all 9 dynamic scene modes."""
    dur = max(2.2, float(scene_dur))
    mode = str(stage_payload.get("stage_mode") or "hook_question")
    pct_start = int(stage_payload.get("prev_progress_pct", 0))
    pct_end = int(stage_payload.get("progress_pct", 0))
    pills = list(stage_payload.get("pills") or [])

    trigger_times: list[float] = [0.0]
    if word_events and len(word_events) >= 4 and float(word_events[-1].get("end", 0.0)) >= dur * 0.5:
        total_w = len(word_events)
        for frac in (0.20, 0.42, 0.64, 0.84):
            idx = min(total_w - 1, max(1, int(round(frac * (total_w - 1)))))
            t_val = float(word_events[idx].get("start", frac * dur))
            if t_val - trigger_times[-1] >= 0.72 and t_val < dur - 0.35:
                trigger_times.append(round(t_val, 3))
    else:
        step = max(0.85, min(1.45, dur / 4.5))
        cur = step
        while cur < dur - 0.42 and len(trigger_times) < 5:
            trigger_times.append(round(cur, 3))
            cur += step

    def _pct_at(frac: float) -> tuple[int, str]:
        val = int(round(pct_start + (pct_end - pct_start) * frac))
        return val, f"{format_locale_digits(val, language)}%"

    cues: list[dict[str, Any]] = []
    n_t = len(trigger_times)
    allow_morph = dur >= 6.4 and mode in {"hook_question", "character_compare"}
    for i, t_sec in enumerate(trigger_times):
        frac = min(1.0, (i + 1) / max(1, n_t)) if i > 0 else 0.14
        p_val, p_lbl = _pct_at(frac)
        if mode in {"hook_question", "cinema_fullbleed"}:
            poses = ["walk_enter", "point_up", "explain_gesture", "think_question", "present_right"]
            fx_list = ["hero_enter", "q_orb_pop", "pill_1_pop", "spotlight_surge", "holo_morph" if allow_morph else "spotlight_surge"]
        elif mode == "spec_bento":
            poses = ["present_right", "point_up", "explain_gesture", "focus_lean", "celebrate"]
            fx_list = ["hero_enter", "pill_1_pop", "check_1", "check_2", "spotlight_surge"]
        elif mode in {"story_timeline", "numbered_circles"}:
            poses = ["walk_enter", "point_up", "explain_gesture", "present_right", "celebrate"]
            fx_list = ["beam_draw", "node_1_2_glow", "node_3_4_glow", "pill_drop", "all_nodes_pulse"]
        elif mode == "character_compare":
            poses = ["walk_enter", "present_right", "point_compare", "focus_lean", "celebrate" if pct_end >= 90 else "explain_gesture"]
            fx_list = ["hero_enter", "rival_slide", "vs_beam_ignite", "holo_morph" if allow_morph else "emblem_peek", "spotlight_surge"]
        elif mode == "code_terminal":
            poses = ["explain_gesture", "focus_lean", "present_right", "point_up", "celebrate"]
            fx_list = ["term_open", "line_1", "line_2", "line_3", "term_ready"]
        elif mode == "metric_surge":
            poses = ["point_up", "present_right", "focus_lean", "celebrate", "celebrate"]
            fx_list = ["gauge_boot", "bars_fill", "metric_pop", "aura_pulse", "spotlight_surge"]
        elif mode == "step_checklist":
            poses = ["walk_enter", "present_right", "explain_gesture", "focus_lean", "point_compare"]
            fx_list = ["hero_enter", "check_1", "check_2", "check_3", "check_complete"]
        elif mode == "numbered_circles":
            poses = ["walk_enter", "point_up", "explain_gesture", "present_right", "celebrate"]
            fx_list = ["beam_draw", "node_1_2_glow", "node_3_4_glow", "pill_drop", "all_nodes_pulse"]
        elif mode == "follow_cta":
            poses = ["walk_enter", "explain_gesture", "celebrate", "present_right", "celebrate"]
            fx_list = ["hero_enter", "subtitle_drop", "cta_buttons_pop", "follow_pulse", "gold_sparks"]
        else:
            poses = ["walk_enter", "point_up", "present_right", "focus_lean", "celebrate"]
            fx_list = ["halo_expand", "emblem_ignite", "pill_fan_in", "aura_pulse", "shield_glow"]

        fx_name = fx_list[i % len(fx_list)]
        if fx_name in {"holo_morph", "beam_draw"}:
            cue_sfx = "whip"
        elif fx_name in {"hero_enter"} and i == 0:
            cue_sfx = "boom"
        elif fx_name in {"vs_beam_ignite", "emblem_ignite"}:
            cue_sfx = "glitch"
        elif fx_name in {"metric_pop", "term_ready"}:
            cue_sfx = "level_up"
        elif fx_name in {"cta_buttons_pop", "gold_sparks"}:
            cue_sfx = "sparkle"
        elif fx_name in {"node_1_2_glow", "node_3_4_glow"}:
            cue_sfx = "ping"
        elif fx_name in {"pill_1_pop", "check_1"}:
            cue_sfx = "click"
        elif fx_name in {"check_2", "check_3"}:
            cue_sfx = "tick"
        elif fx_name in {"spotlight_surge", "aura_pulse"} and i == n_t - 1:
            cue_sfx = "riser"
        elif pct_end > pct_start and i == n_t - 1:
            cue_sfx = "chime"
        elif i == 1 and stage_payload.get("content_sfx"):
            cue_sfx = str(stage_payload["content_sfx"])
        elif i in (1, 2, 3):
            cue_sfx = "shutter" if i == 2 else "pop"
        else:
            cue_sfx = ""

        cues.append(
            {
                "t": round(t_sec, 3),
                "pose": poses[i % len(poses)],
                "fx": fx_name,
                "morph_emblem": fx_name == "holo_morph",
                "shockwave": i == n_t - 1 or fx_name in {"vs_beam_ignite", "check_complete", "emblem_ignite", "metric_pop", "term_ready"},
                "pct": p_val if i < n_t - 1 else pct_end,
                "pct_label": p_lbl if i < n_t - 1 else f"{format_locale_digits(pct_end, language)}%",
                "reveal_pills": min(len(pills), i + 1),
                "camera_scale": round(1.0 + (0.032 if i % 2 == 1 else 0.058 if i == n_t - 1 else 0.012), 3),
                "camera_pan_x": -10 if (i % 3 == 1) else (8 if (i % 3 == 2) else 0),
                "sfx": cue_sfx,
            }
        )
    return cues


# ---------------------------------------------------------------------------
# Blueprint Workbench Art Director ("blueprint_workbench" — Zero Studio Tech VFX)
# ---------------------------------------------------------------------------

BlueprintStageMode = Literal[
    "hardware_exploded",
    "metric_readout",
    "flow_rotation",
    "architecture_stack",
    "code_oscilloscope",
    "workbench_overview",
]

BLUEPRINT_MODE_CYCLE: list[BlueprintStageMode] = [
    "workbench_overview",
    "hardware_exploded",
    "metric_readout",
    "flow_rotation",
    "architecture_stack",
    "code_oscilloscope",
]


class BlueprintSceneItem(BaseModel):
    """Art direction for one blueprint_workbench scene."""

    order_no: int
    stage_mode: BlueprintStageMode
    hud_title: str = Field(max_length=32)
    hud_subtitle: str = Field(max_length=42)
    metric_left_label: str = Field(default="", max_length=20)
    metric_left_val: str = Field(default="", max_length=18)
    metric_right_label: str = Field(default="", max_length=20)
    metric_right_val: str = Field(default="", max_length=18)
    gauge_label: str = Field(default="SYSTEM LOAD", max_length=20)
    gauge_pct: int = Field(default=68, ge=10, le=100)
    emblem: EmblemKey = "code_terminal"


class BlueprintPlan(BaseModel):
    """Batch Zero-Studio-style blueprint direction plan."""

    scenes: list[BlueprintSceneItem] = Field(min_length=1)


def _extract_blueprint_pair(text: str, headline: str, subtext: str) -> tuple[str, str, str, str]:
    """Extract two crisp contrasting readout values for metric_readout HUD boxes."""
    nums = re.findall(r"(?:~?\d+(?:\.\d+)?\s*(?:mA|A|V|W|Hz|kHz|MHz|GHz|ms|s|%|GB|TB|nm|x|X))", f"{headline} {subtext} {text}")
    if len(nums) >= 2:
        return ("INPUT / LIMIT", nums[0].strip(), "ACTUAL NEED", nums[1].strip())
    if len(nums) == 1:
        return ("BASELINE", "1x", "TARGET", nums[0].strip())
    return ("DIRECT PIN", "LOW", "DRIVER / FIX", "OPTIMAL")


def direct_blueprint_workbench_scenes(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str = "tech",
    language: str = "bn",
) -> dict[int, dict[str, Any]]:
    """Plan per-scene Zero-Studio-style teal cutting-mat + orange chamfered HUD + schematic VFX."""
    if not scenes:
        return {}

    summary = [
        {
            "order_no": int(s["order_no"]),
            "headline": str(s.get("on_screen_headline") or "")[:50],
            "subtext": str(s.get("on_screen_subtext") or "")[:70],
            "narration": str(s.get("narration_text") or "")[:140],
        }
        for s in scenes
    ]
    prompt = (
        "You are directing a Zero-Studio-style technical blueprint explainer Reel (teal cutting-mat grid, "
        "charcoal chamfered HUD badges with orange step numbers, leader lines, and cel-shaded isometric schematics).\n"
        f"Title: {title} | Genre: {genre} | Language: {language}\n"
        "For EVERY scene in order_no, return:\n"
        "- stage_mode: vary across 'workbench_overview', 'hardware_exploded', 'metric_readout', 'flow_rotation', 'architecture_stack', 'code_oscilloscope' (never repeat two consecutive scenes!).\n"
        "- hud_title: crisp 2-4 word UPPERCASE tech label (e.g. 'ESP32 PIN', 'MPU6050', 'PHONE = REMOTE', 'API GATEWAY').\n"
        "- hud_subtitle: crisp 2-4 word UPPERCASE spec/context (e.g. 'GYRO + ACCEL', 'NO SEPARATE REMOTE', '40 mA MAX').\n"
        "- metric_left_label, metric_left_val, metric_right_label, metric_right_val: short contrasting specs/numbers when relevant.\n"
        "- gauge_label: short 2-word uppercase dial label (e.g. 'MOTOR SPEED', 'CPU LOAD', 'SIGNAL SYNC').\n"
        "- gauge_pct: 15..98.\n"
        "- emblem: one of spark_ai, code_terminal, shield_check, lightbulb_idea, clock_process, rocket_scale, lantern_guidance, compass_path.\n"
        f"Scenes:\n{json.dumps(summary, ensure_ascii=False)}"
    )

    plan_obj: BlueprintPlan | None = None
    if ai_router.has_gemini():
        try:
            plan_obj = ai_router.gemini_structured(
                prompt=prompt,
                schema_cls=BlueprintPlan,
                model=get_model("fast"),
            )
        except Exception:
            plan_obj = None

    by_order: dict[int, BlueprintSceneItem] = {}
    if plan_obj:
        for item in plan_obj.scenes:
            by_order[int(item.order_no)] = item

    out: dict[int, dict[str, Any]] = {}
    n = len(scenes)
    prev_mode = ""
    import hashlib as _hashlib

    title_offset = _hashlib.md5(title.encode("utf-8"), usedforsecurity=False).digest()[0] % len(BLUEPRINT_MODE_CYCLE)
    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        item = by_order.get(order_no)
        raw_head = str(sc.get("on_screen_headline") or title).strip()
        raw_sub = str(sc.get("on_screen_subtext") or "").strip()
        raw_narr = str(sc.get("narration_text") or "").strip()

        if item:
            mode = item.stage_mode
            if mode == prev_mode:
                mode = BLUEPRINT_MODE_CYCLE[(BLUEPRINT_MODE_CYCLE.index(mode) + 1) % len(BLUEPRINT_MODE_CYCLE)]
            hud_title = item.hud_title.strip().upper() or raw_head[:28].upper()
            hud_sub = item.hud_subtitle.strip().upper() or raw_sub[:38].upper() or "TECH BREAKDOWN"
            m_ll = item.metric_left_label.strip().upper()
            m_lv = item.metric_left_val.strip()
            m_rl = item.metric_right_label.strip().upper()
            m_rv = item.metric_right_val.strip()
            g_lbl = item.gauge_label.strip().upper() or "SYSTEM LOAD"
            g_pct = int(item.gauge_pct)
            emblem = item.emblem
        else:
            mode = BLUEPRINT_MODE_CYCLE[(idx + title_offset) % len(BLUEPRINT_MODE_CYCLE)]
            if idx == n - 1 and prev_mode != "workbench_overview":
                mode = "workbench_overview"
            elif mode == prev_mode:
                mode = BLUEPRINT_MODE_CYCLE[(BLUEPRINT_MODE_CYCLE.index(mode) + 1) % len(BLUEPRINT_MODE_CYCLE)]
            hud_title = (raw_head[:28] or f"STEP {order_no:02d}").upper()
            hud_sub = (raw_sub[:38] or "ARCHITECTURE & FLOW").upper()
            m_ll, m_lv, m_rl, m_rv = _extract_blueprint_pair(raw_narr, raw_head, raw_sub)
            g_lbl = "SYSTEM SPEED" if idx % 2 == 0 else "STABILITY"
            g_pct = min(96, 35 + idx * 12)
            emblem = _infer_explainer_emblem(f"{raw_head} {raw_narr}", genre)

        if not m_lv or not m_rv:
            m_ll, m_lv, m_rl, m_rv = _extract_blueprint_pair(raw_narr, raw_head, raw_sub)

        prev_mode = mode
        stage_payload: dict[str, Any] = {
            "order_no": order_no,
            "step_badge": f"{order_no:02d}",
            "stage_mode": mode,
            "hud_title": hud_title,
            "hud_subtitle": hud_sub,
            "metric_left_label": m_ll,
            "metric_left_val": m_lv,
            "metric_right_label": m_rl,
            "metric_right_val": m_rv,
            "gauge_label": g_lbl,
            "gauge_pct": g_pct,
            "emblem": emblem,
            "emblem_svg": render_explainer_emblem_svg(str(emblem), "#FF5722"),
            "progress_pct": int(round((idx + 1) / max(1, n) * 100)),
            "scene_index": order_no,
            "total_scenes": n,
            "narration_preview": raw_narr[:120],
            "code_lines": [
                f"// {hud_title}",
                f"init({hud_sub.lower().replace(' ', '_')[:22]});",
                f"calibrate(target={g_pct}%);",
                "status: READY_TO_DEPLOY",
            ],
        }
        stage_payload["sub_cues"] = build_blueprint_cue_timeline(
            scene_dur=float(sc.get("duration_sec") or 5.5),
            stage_payload=stage_payload,
            word_events=None,
        )
        out[order_no] = stage_payload
    return out


def build_blueprint_cue_timeline(
    scene_dur: float,
    stage_payload: dict[str, Any],
    word_events: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build crisp 0.6s-1.2s HUD/leader-line/camera-zoom VFX cues for blueprint_workbench."""
    dur = max(2.0, float(scene_dur))
    trigger_times: list[float] = [0.0]
    if word_events and len(word_events) >= 4:
        total_w = len(word_events)
        for frac in (0.18, 0.40, 0.65, 0.85):
            idx = min(total_w - 1, max(1, int(round(frac * (total_w - 1)))))
            t_val = float(word_events[idx].get("start", frac * dur))
            if t_val - trigger_times[-1] >= 0.55 and t_val < dur - 0.3:
                trigger_times.append(round(t_val, 3))
    else:
        step = max(0.65, min(1.2, dur / 4.2))
        cur = step
        while cur < dur - 0.35 and len(trigger_times) < 5:
            trigger_times.append(round(cur, 3))
            cur += step

    cues: list[dict[str, Any]] = []
    n_t = len(trigger_times)
    for i, t_sec in enumerate(trigger_times):
        cue_sfx = "pop" if i in (1, 2) else ("woosh" if i == 3 else ("chime" if i == n_t - 1 and n_t > 2 else ""))
        cues.append(
            {
                "t": round(t_sec, 3),
                "phase": i + 1,
                "leader_active": i >= 1,
                "metrics_active": i >= 2,
                "pulse_active": i >= 3,
                "camera_scale": round(1.0 + (0.045 if i == 1 else 0.08 if i >= 2 else 0.0), 3),
                "camera_pan_x": -14 if i == 1 else (12 if i == 2 else 0),
                "camera_pan_y": -10 if i == 2 else 0,
                "sfx": cue_sfx,
            }
        )
    return cues


# ---------------------------------------------------------------------------
# Deep-Dive Long Explainer Art Director ("deep_dive_long" — 90-150s Crimson VFX)
# ---------------------------------------------------------------------------

DeepDiveStageMode = Literal[
    "hook_chat_intro",
    "prompt_input_demo",
    "flow_transform",
    "question_stack",
    "dual_meter_bars",
    "icon_spotlight",
    "chapter_title",
    "save_follow_cta",
]


class DeepDiveScenePlan(BaseModel):
    """Gemini-directed per-scene visual choreography synced 1:1 to spoken narration."""

    order_no: int = Field(ge=1, le=16)
    stage_mode: DeepDiveStageMode
    top_pill: str = Field(min_length=2, max_length=28)
    secret_chip: str = Field(min_length=1, max_length=24)
    stage_title: str = Field(min_length=2, max_length=58)
    stage_subtext: str = Field(default="", max_length=140)
    prompt_example: str = Field(default="", max_length=72)
    reply_preview: str = Field(default="", max_length=90)
    flow_from: str = Field(default="", max_length=42)
    flow_to: str = Field(default="", max_length=42)
    questions: list[str] = Field(default_factory=list, max_length=3)
    meter_top_label: str = Field(default="", max_length=32)
    meter_bot_label: str = Field(default="", max_length=32)
    meter_top_pct: int = Field(default=92, ge=20, le=100)
    meter_bot_pct: int = Field(default=48, ge=10, le=100)
    emoji_char: str = Field(default="💡", max_length=6)
    visual_query: str = Field(default="", max_length=48)
    sfx_key: str = Field(default="", max_length=24)


class DeepDivePlan(BaseModel):
    """Full episode art-direction plan ensuring zero repetition & exact voice-to-visual sync."""

    scenes: list[DeepDiveScenePlan]


def direct_deep_dive_long_scenes(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str = "tutorial",
    language: str = "bn",
) -> dict[int, dict[str, Any]]:
    """Plan voice-synced 8-mode crimson dark-UI scenes with AI-matched background footage, chips, emojis & SFX."""
    if not scenes:
        return {}

    from engine.brand_icons import detect_scene_brands
    from engine.vfx_assets import ensure_noto_emoji_gif, resolve_content_sfx_key

    # Ask Gemini 3.7 Flash Director to choreograph EVERY scene so on-screen visuals match spoken words 1:1
    ai_map: dict[int, DeepDiveScenePlan] = {}
    if ai_router.has_gemini():
        scene_briefs = [
            {
                "order_no": int(s["order_no"]),
                "headline": str(s.get("on_screen_headline") or "")[:60],
                "subtext": str(s.get("on_screen_subtext") or "")[:110],
                "narration": str(s.get("narration_text") or "")[:200],
            }
            for s in scenes
        ]
        dir_prompt = (
            f"You are an elite motion-graphics director for a high-retention vertical Reel (style: dark crimson minimal UI + live atmospheric background footage + animated emoji).\n"
            f"Title: {title} | Language: {language} | Genre: {genre}\n"
            f"RULE #1 (100% VOICE-TO-SCENE MATCH): What the viewer SEES MUST directly illustrate what the narrator says in THAT exact scene! NEVER put a game controller or gadget inside a fake AI chat prompt box unless the narrator actually talks about typing a prompt.\n"
            f"RULE #2 (NO REPETITION): NEVER repeat the same `stage_mode` in two consecutive scenes. NEVER repeat the same `secret_chip` (e.g., NEVER repeat 'সিক্রেট কৌশল'!). NEVER repeat the same `emoji_char` more than twice across the video. NEVER make `prompt_example == reply_preview`.\n"
            f"RULE #3 (REAL TOPIC COMMANDS ONLY): Put a `/command` in `secret_chip` ONLY if that exact `/command` literally appears in THIS scene's spoken narration or headline — NEVER invent or leak unrelated `/commands` or internal template names (`hook_title_card`, `comparison_split_card`, etc.)!\n"
            f"RULE #4 (`visual_query`): Provide a HYPER-SPECIFIC 2-4 word ENGLISH physical stock video/photo query matching the EXACT object or action spoken right now (e.g., 'studio condenser microphone dark', 'nvidia graphics card hardware', 'audio soundwave equalizer screen', 'laptop headphones desk night', 'code editor monitor dark', 'rocket launch pad'). NEVER return vague abstract words or social-media icon spam!\n"
            f"RULE #5 (`sfx_key`): Vary distinctly across scenes from: typing, coin_drop, space_whoosh, data_beep, heartbeat, electric_spark, bell_soft, camera_flash, page_flip, crowd_cheer, shutter, glitch, ping, ding, sparkle, boom, whip.\n"
            f"RULE #6 (LANGUAGE): All visible text (`top_pill`, `stage_title`, `prompt_example`, `reply_preview`, `flow_from`, `flow_to`, `questions`, `meter_*_label`) STRICTLY in {language} (keep `/commands` & short product/tech tokens intact).\n"
            f"Modes: hook_chat_intro (scene 1 only), chapter_title, prompt_input_demo, flow_transform, question_stack, dual_meter_bars, icon_spotlight, save_follow_cta (last scene only).\n"
            f"Scenes:\n{json.dumps(scene_briefs, ensure_ascii=False)}"
        )
        for role in ("director", "fast"):
            try:
                plan_obj = ai_router.gemini_structured(
                    prompt=dir_prompt,
                    schema_cls=DeepDivePlan,
                    model=get_model(role),
                )
                if plan_obj and plan_obj.scenes:
                    ai_map = {int(item.order_no): item for item in plan_obj.scenes}
                    break
            except Exception:
                continue

    body_cycle: tuple[DeepDiveStageMode, ...] = (
        "prompt_input_demo",
        "flow_transform",
        "icon_spotlight",
        "question_stack",
        "chapter_title",
        "dual_meter_bars",
    )
    fallback_emojis = ("🤯", "🎯", "✍️", "🛡️", "💡", "⚡", "📈", "⏳", "🚀", "🎉", "🔥", "🧠", "📌", "🔍", "💎")
    fallback_sfx_cycle = ("camera_flash", "typing", "whip", "ping", "page_flip", "data_beep", "coin_drop", "heartbeat", "electric_spark", "sparkle")
    transition_pool = ("zoomin", "fadewhite", "smoothup", "wiperight", "circleopen", "slidedown", "wipeleft")
    vfx_pool = ("embers", "light_leak", "radar_scan", "shockwave_pulse", "hud_telemetry")

    # Semantic studio accent palette (zero monotone videos — every main point pops in its own color!)
    accent_palettes: dict[str, tuple[str, str, str, str]] = {
        "crimson": ("#EF4444", "#F87171", "rgba(239, 68, 68, 0.38)", "rgba(239, 68, 68, 0.56)"),
        "cyan": ("#06B6D4", "#67E8F9", "rgba(6, 182, 212, 0.36)", "rgba(34, 211, 238, 0.54)"),
        "emerald": ("#10B981", "#6EE7B7", "rgba(16, 185, 129, 0.36)", "rgba(52, 211, 153, 0.54)"),
        "amber": ("#F59E0B", "#FDE68A", "rgba(245, 158, 11, 0.38)", "rgba(251, 191, 36, 0.56)"),
        "sky": ("#0EA5E9", "#7DD3FC", "rgba(14, 165, 233, 0.36)", "rgba(56, 189, 248, 0.54)"),
        "rose": ("#F43F5E", "#FDA4AF", "rgba(244, 63, 94, 0.38)", "rgba(251, 113, 133, 0.56)"),
    }
    palette_order = ("crimson", "cyan", "emerald", "amber", "sky", "rose")

    n = len(scenes)
    out: dict[int, dict[str, Any]] = {}
    prev_mode = ""
    prev_sfx = ""
    prev_accent = ""
    used_chips: set[str] = set()
    used_emojis: set[str] = set()
    used_emoji_gifs: set[str] = set()
    mode_counts: dict[str, int] = {}
    chapter_counter = 0

    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        ai_s = ai_map.get(order_no)
        headline = _clean_stage_text(str((ai_s.stage_title if ai_s and ai_s.stage_title else sc.get("on_screen_headline")) or ""), 56, language)
        subtext = _clean_stage_text(str((ai_s.stage_subtext if ai_s and ai_s.stage_subtext else sc.get("on_screen_subtext")) or ""), 150, language)
        narr = str(sc.get("narration_text") or "").strip()
        sc_txt = f"{headline} {subtext} {narr}"

        # Pick mode matching scene semantics — NEVER repeat consecutive & NEVER overuse the same body mode
        if idx == 0:
            mode: DeepDiveStageMode = "hook_chat_intro"
        elif idx == n - 1:
            mode = "save_follow_cta"
        else:
            cand: DeepDiveStageMode | None = None
            if ai_s and ai_s.stage_mode not in {"hook_chat_intro", "save_follow_cta"}:
                cand = ai_s.stage_mode
            if not cand or cand == prev_mode or mode_counts.get(cand, 0) >= 2:
                # Pick least-used body mode distinct from previous scene
                eligible = [m for m in body_cycle if m != prev_mode]
                eligible.sort(key=lambda m: (mode_counts.get(m, 0), body_cycle.index(m)))
                cand = eligible[0]
            mode = cand
        prev_mode = mode
        mode_counts[mode] = mode_counts.get(mode, 0) + 1

        if mode in {"chapter_title", "prompt_input_demo"}:
            chapter_counter = min(9, chapter_counter + 1)

        parts = [p.strip() for p in re.split(r"[,।;•|\n]+", subtext or narr) if len(p.strip()) >= 4]
        pills = [_clean_stage_text(p, 48, language) for p in parts[:3] if _clean_stage_text(p, 48, language)]
        if not pills:
            pills = [headline or ("মূল বিষয়" if language == "bn" else "Key Insight")]

        # Extract real copy-paste /command or unique scene keyword (STRICT zero duplicate chips!)
        cmd_match = re.search(r"(?<!\w)(/[a-zA-Z][a-zA-Z0-9_-]{2,18})\b", f"{subtext} {headline} {narr}")
        if cmd_match and cmd_match.group(1) not in used_chips:
            secret_chip = cmd_match.group(1)
        elif ai_s and ai_s.secret_chip.strip() and ai_s.secret_chip.strip() not in used_chips:
            secret_chip = ai_s.secret_chip.strip()[:22]
        elif ":" in headline and headline.split(":", 1)[0][:20] not in used_chips:
            secret_chip = headline.split(":", 1)[0][:20]
        else:
            words_h = [w for w in headline.split() if len(w) >= 2]
            cand_chip = " ".join(words_h[:2])[:20] if words_h else ""
            if not cand_chip or cand_chip in used_chips:
                cand_chip = (
                    f"ধাপ {format_locale_digits(idx + 1, language)}"
                    if language == "bn"
                    else f"Step {idx + 1}"
                )
            secret_chip = cand_chip
        used_chips.add(secret_chip)

        m_num = re.search(r"[\d০-৯]+", headline)
        raw_num = m_num.group(0) if m_num else str(max(1, chapter_counter))
        # Normalize single digit padding consistently in active locale (e.g. '০৫', never '0৫')
        if len(raw_num) == 1:
            chapter_num = format_locale_digits(0, language) + format_locale_digits(int(raw_num.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))), language)
        else:
            chapter_num = format_locale_digits(raw_num, language) if raw_num.isdigit() else raw_num

        # Pick UNIQUE emoji sticker + GIF file across the ENTIRE video (zero duplicate stickers!)
        emoji_candidates: list[str] = []
        if ai_s and ai_s.emoji_char.strip():
            emoji_candidates.append(ai_s.emoji_char.strip())
        emoji_candidates.append(_pick_scene_emoji(f"{title} {sc_txt}", "hook_question", str(sc.get("emotion") or "neutral"))[0])
        emoji_candidates.extend(fallback_emojis)

        hero_emoji = emoji_candidates[0]
        hero_emoji_gif = ""
        for em in emoji_candidates:
            if em in used_emojis:
                continue
            if idx > 0 and em == "🤖" and not any(k in sc_txt.lower() for k in ("robot", "রোবট", "ai")):
                continue
            gif_path = ensure_noto_emoji_gif(em, fallback_cp="1f525")
            if gif_path and gif_path not in used_emoji_gifs:
                hero_emoji = em
                hero_emoji_gif = gif_path
                break
        if not hero_emoji_gif:
            hero_emoji_gif = ensure_noto_emoji_gif(hero_emoji, fallback_cp="1f525")
        used_emojis.add(hero_emoji)
        if hero_emoji_gif:
            used_emoji_gifs.add(hero_emoji_gif)

        # Pick semantic per-scene accent color (distinct from previous scene!)
        low_sc = sc_txt.lower()
        if idx == 0:
            accent_key = "crimson"
        elif idx == n - 1:
            accent_key = "rose"
        elif "/truth" in low_sc or any(k in low_sc for k in ("সত্যি", "fact", "truth", "science")):
            accent_key = "cyan"
        elif "/human" in low_sc or any(k in low_sc for k in ("হিউম্যান", "মানুষ", "মেইল", "email", "human")):
            accent_key = "emerald"
        elif "/redteam" in low_sc or any(k in low_sc for k in ("রেড", "ঝুঁকি", "লস", "ফাঁদ", "ভুল", "সতর্ক")):
            accent_key = "crimson"
        elif "/eli10" in low_sc or any(k in low_sc for k in ("সহজ", "শিশু", "api", "json", "python", "কোড")):
            accent_key = "amber"
        elif "/futureyou" in low_sc or any(k in low_sc for k in ("ভবিষ্যৎ", "১ বছর", "অভ্যাস", "future", "growth")):
            accent_key = "sky"
        else:
            accent_key = palette_order[idx % len(palette_order)]
        if accent_key == prev_accent:
            accent_key = palette_order[(palette_order.index(accent_key) + 1) % len(palette_order)]
        prev_accent = accent_key
        accent_hex, accent_bright, accent_glow, accent_border = accent_palettes[accent_key]

        sfx_cand = (ai_s.sfx_key.strip().lower() if (ai_s and ai_s.sfx_key.strip()) else "") or resolve_content_sfx_key(
            f"{headline} {narr}", mode, fallback=fallback_sfx_cycle[idx % len(fallback_sfx_cycle)]
        )
        if sfx_cand == prev_sfx:
            sfx_cand = fallback_sfx_cycle[(idx + 2) % len(fallback_sfx_cycle)]
        prev_sfx = sfx_cand
        content_sfx = sfx_cand

        top_pill_lbl = (
            _clean_stage_text(ai_s.top_pill, 26, language)
            if (ai_s and ai_s.top_pill.strip())
            else (
                "মূল প্রশ্ন" if (idx == 0 and language == "bn")
                else ("রিয়েল কমান্ড" if (cmd_match and language == "bn")
                else ("প্রম্পট ডেমো" if (mode == "prompt_input_demo" and language == "bn")
                else ("মূল পার্থক্য" if (mode == "flow_transform" and language == "bn")
                else ("গুরুত্বপূর্ণ প্রশ্ন" if (mode == "question_stack" and language == "bn")
                else ("বাস্তব হিসাব" if (mode == "dual_meter_bars" and language == "bn")
                else ("সেভ করে রাখুন" if (mode == "save_follow_cta" and language == "bn")
                else ("পয়েন্ট " + chapter_num if language == "bn" else f"STEP {chapter_num}")))))))
            )
        )

        flow_from = _clean_stage_text(ai_s.flow_from, 42, language) if (ai_s and ai_s.flow_from.strip()) else (pills[0] if pills else ("সাধারণ" if language == "bn" else "Before"))
        flow_to = _clean_stage_text(ai_s.flow_to, 42, language) if (ai_s and ai_s.flow_to.strip()) else (pills[1] if len(pills) > 1 else (headline if headline != flow_from else ("কাজের ✓" if language == "bn" else "Smart ✓")))
        if flow_to == flow_from:
            flow_to = headline if headline and headline != flow_from else ("সেরা রেজাল্ট ✓" if language == "bn" else "Better Result ✓")

        meter_top_lbl = _clean_stage_text(ai_s.meter_top_label, 30, language) if (ai_s and ai_s.meter_top_label.strip()) else (pills[0][:28] if pills else ("আগের অবস্থা" if language == "bn" else "Input"))
        meter_bot_lbl = _clean_stage_text(ai_s.meter_bot_label, 30, language) if (ai_s and ai_s.meter_bot_label.strip()) else (pills[1][:28] if len(pills) > 1 else ("আসল প্রভাব" if language == "bn" else "Result"))
        meter_top_pct = int(ai_s.meter_top_pct) if ai_s else 94
        meter_bot_pct = int(ai_s.meter_bot_pct) if ai_s else (52 if idx % 2 == 0 else 86)

        questions_list = [
            _clean_stage_text(q, 54, language)
            for q in ((ai_s.questions if (ai_s and ai_s.questions) else pills)[:3])
            if _clean_stage_text(q, 54, language)
        ] or [headline]

        prompt_example = _clean_stage_text(ai_s.prompt_example, 68, language) if (ai_s and ai_s.prompt_example.strip()) else (pills[0] if pills else headline)
        if secret_chip.startswith("/") and prompt_example.lower().startswith(secret_chip.lower()):
            prompt_example = prompt_example[len(secret_chip):].lstrip(" ,:;|-–—") or prompt_example
        reply_preview = (
            _clean_stage_text(ai_s.reply_preview, 84, language)
            if (ai_s and ai_s.reply_preview.strip() and ai_s.reply_preview.strip() != prompt_example)
            else (
                pills[1]
                if len(pills) > 1 and pills[1] != prompt_example
                else (
                    headline
                    if headline and headline != prompt_example
                    else _clean_stage_text(narr, 64, language)
                )
            )
        )

        visual_query = (
            ai_s.visual_query.strip()[:48]
            if (ai_s and ai_s.visual_query.strip())
            else str(sc.get("visual_prompt") or "dark modern laptop technology")[:48]
        )

        progress_pct = 0 if idx == 0 else (100 if idx == n - 1 else int(round((idx / max(1, n - 1)) * 100)))
        prev_pct = 0 if idx == 0 else int(out[int(scenes[idx - 1]["order_no"])]["progress_pct"])

        from engine.fluent_3d_icons import build_icon_timeline, ensure_scene_3d_icons

        brand_icons_dd = detect_scene_brands(
            f"{headline} {subtext} {narr}",
            max_icons=3,
        )
        dd_dur = float(sc.get("duration_sec") or 6.0)
        icon_timeline_dd = build_icon_timeline(
            f"{narr} {headline}",
            duration_sec=dd_dur,
            stage_mode=mode,
            scene_index=order_no,
            max_icons=4,
        )
        icons_3d_dd = icon_timeline_dd[:2] if icon_timeline_dd else ensure_scene_3d_icons(
            f"{headline} {narr}",
            stage_mode=mode,
            scene_index=order_no,
            max_icons=2,
        )
        stage_payload: dict[str, Any] = {
            "stage_mode": mode,
            "visual_pack": "breaking_incident",
            "top_pill": top_pill_lbl,
            "chapter_num": chapter_num,
            "secret_chip": secret_chip,
            "stage_title": headline or _clean_stage_text(narr, 44, language),
            "short_label": " ".join((headline or _clean_stage_text(narr, 36, language)).rstrip(":-–—।").split()[:4]),
            "stage_subtext": subtext,
            "window_title": ("AI চ্যাট" if (idx == 0 and language == "bn") else ("প্রো রেজাল্ট" if (mode == "prompt_input_demo" and language == "bn") else ("AI উত্তর" if language == "bn" else "AI Output"))),
            "prompt_example": prompt_example,
            "reply_preview": reply_preview,
            "flow_from": flow_from,
            "flow_to": flow_to,
            "questions": questions_list,
            "meter_top_label": meter_top_lbl,
            "meter_bot_label": meter_bot_lbl,
            "meter_top_pct": meter_top_pct,
            "meter_bot_pct": meter_bot_pct,
            "visual_query": visual_query,
            "hero_emoji": hero_emoji,
            "alt_emoji": hero_emoji,
            "hero_emoji_gif": hero_emoji_gif,
            "brand_icons": brand_icons_dd,
            "icons_3d": icons_3d_dd,
            "icon_timeline": icon_timeline_dd,
            "accent_key": accent_key,
            "accent_hex": accent_hex,
            "accent_bright": accent_bright,
            "accent_glow": accent_glow,
            "accent_border": accent_border,
            "vfx_preset": "confetti_burst" if idx == n - 1 else vfx_pool[idx % len(vfx_pool)],
            "transition_fx": "zoomin" if idx == 0 else transition_pool[idx % len(transition_pool)],
            "punch_zoom": idx in {0, n - 1} or mode in {"chapter_title", "flow_transform"},
            "content_sfx": content_sfx,
            "progress_pct": progress_pct,
            "prev_progress_pct": prev_pct,
            "cta_save": "সেভ করে রাখুন" if language == "bn" else "Save This",
            "cta_follow": "+ ফলো করুন" if language == "bn" else "+ Follow",
            "scene_index": order_no,
            "total_scenes": n,
        }
        stage_payload["sub_cues"] = build_deep_dive_cue_timeline(
            scene_dur=float(sc.get("duration_sec") or 9.0),
            stage_payload=stage_payload,
            word_events=None,
        )
        out[order_no] = stage_payload
    try:
        from agent.scene_verifier import verify_and_repair_scene_directions

        ordered_stages = [out[int(sc["order_no"])] for sc in scenes if int(sc["order_no"]) in out]
        verify_and_repair_scene_directions(
            scenes,
            ordered_stages,
            script_id=int(scenes[0].get("script_id") or 0) if scenes else None,
        )
    except Exception:
        pass
    return out


def build_deep_dive_cue_timeline(
    scene_dur: float,
    stage_payload: dict[str, Any],
    word_events: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build crisp reveal & SFX cues synced to spoken beats for deep_dive_long scenes."""
    dur = max(2.5, float(scene_dur))
    mode = str(stage_payload.get("stage_mode") or "hook_chat_intro")
    c_sfx = str(stage_payload.get("content_sfx") or "pop")
    trigger_times: list[float] = [0.0]
    if word_events and len(word_events) >= 6:
        total_w = len(word_events)
        for frac in (0.22, 0.48, 0.72, 0.88):
            idx = min(total_w - 1, max(1, int(round(frac * (total_w - 1)))))
            t_val = float(word_events[idx].get("start", frac * dur))
            if t_val - trigger_times[-1] >= 0.8 and t_val < dur - 0.35:
                trigger_times.append(round(t_val, 3))
    else:
        step = max(1.0, min(2.0, dur / 4.2))
        cur = step
        while cur < dur - 0.45 and len(trigger_times) < 5:
            trigger_times.append(round(cur, 3))
            cur += step

    cues: list[dict[str, Any]] = []
    n_t = len(trigger_times)
    for i, t_sec in enumerate(trigger_times):
        if i == 0:
            sfx_k = "boom" if mode in {"chapter_title", "hook_chat_intro"} else ""
        elif i == 1:
            sfx_k = "typing" if mode == "prompt_input_demo" else c_sfx
        elif i == n_t - 1:
            sfx_k = "sparkle" if mode == "save_follow_cta" else "ding"
        else:
            sfx_k = "ping" if mode == "question_stack" else "click"
        cues.append(
            {
                "t": round(t_sec, 3),
                "step": i + 1,
                "pct": int(round(
                    int(stage_payload.get("prev_progress_pct", 0))
                    + (int(stage_payload.get("progress_pct", 100)) - int(stage_payload.get("prev_progress_pct", 0)))
                    * ((i + 1) / max(1, n_t))
                )),
                "camera_scale": round(1.0 + (0.032 if i % 2 == 1 else 0.052 if i == n_t - 1 else 0.0), 3),
                "sfx": sfx_k,
            }
        )
    return cues


def _infer_geo_sub_mode(title: str, full_text: str) -> Literal["country_skit", "what_if_war_map"]:
    """Auto-select between talking-country skit (Reel 1) and What-If battle/simulation map (Reel 2)."""
    hay = f"{title} {full_text}".lower()
    if any(
        k in hay
        for k in (
            "what if", "যদি", "যুদ্ধ", "১৯৫", "195", "দখল", "জিত", "পৃথিবী", "মজুত",
            "সামরিক", "পারমাণবিক", "সকাল", "বিশ্বযুদ্ধ", "war", "battle", "globe", "simulation",
            "ইন্টারনেট", "ক্যাবল", "সাবমেরিন", "ব্ল্যাকআউট", "সমুদ্র", "রকেট", "সুপারকম্পিউটার",
        )
    ):
        return "what_if_war_map"
    return "country_skit"


def _infer_geo_theme(title: str, full_text: str) -> str:
    """Detect the REAL visual theme of a geo-map story so we never put war missiles on tech/internet reels."""
    hay = f"{title} {full_text}".lower()
    if any(k in hay for k in ("ইন্টারনেট", "ক্যাবল", "সাবমেরিন", "ব্ল্যাকআউট", "ওয়াইফাই", "internet", "cable", "blackout")):
        return "internet_cable"
    if any(k in hay for k in ("ai", "সুপারকম্পিউটার", "gpu", "চিপ", "রোবট", "ডেটা সেন্টার", "software")):
        return "ai_tech_race"
    if any(k in hay for k in ("সমুদ্রপৃষ্ঠ", "বরফ", "বন্যা", "জলবায়ু", "sea level", "climate", "flood")):
        return "climate_sea"
    if any(k in hay for k in ("রকেট", "চাঁদ", "মঙ্গল", "nasa", "spacex", "space race", "মহাকাশ")):
        return "space_race"
    return "war_battle"


def _highlight_caption_html(text: str) -> str:
    """Wrap numbers/key punch words in yellow highlight spans matching viral map-reel captions."""
    import html as _html

    clean = _html.escape((text or "").strip())
    if not clean:
        return ""
    tokens = clean.split()
    out: list[str] = []
    for idx, tok in enumerate(tokens):
        is_num = any(ch.isdigit() or ch in "০১২৩৪৫৬৭৮৯%$" for ch in tok)
        is_emphasis = idx in (1, len(tokens) - 1) and len(tok) >= 3 and len(tokens) >= 4
        if is_num or is_emphasis:
            out.append(f'<span class="kw">{tok}</span>')
        else:
            out.append(tok)
    return " ".join(out)


def _extract_geo_emoji(text: str, emotion: str, sub_mode: str, idx: int) -> str:
    low = (text or "").lower()
    if any(k in low for k in ("সাবধান", "বিপদ", "হুমকি", "panic", "alert", "ভয়", "সতর্ক")):
        return "😱"
    if any(k in low for k in ("হাসি", "মজা", "ফানি", "funny", "lol", "কমেডি")):
        return "😎"
    if any(k in low for k in ("জিত", "বিজয়", "সেরা", "এক নম্বর", "১ নম্বর", "win", "victory")):
        return "🥳"
    if any(k in low for k in ("যুদ্ধ", "আক্রমণ", "মিসাইল", "war", "attack")):
        return "🤯"
    if any(k in low for k in ("গোপন", "লুকানো", "secret", "রহস্য")):
        return "🤫"
    if emotion == "excited":
        return "🤩"
    if emotion == "suspense":
        return "🤔"
    if emotion == "angry":
        return "😠"
    if sub_mode == "what_if_war_map":
        return ["🌍", "⚔️", "🚀", "🔥", "🏆"][idx % 5]
    return ["🤔", "🤫", "😲", "😎", "🤓", "🧐", "🥳", "😰"][idx % 8]


def direct_geo_map_scenes(
    scenes: list[dict[str, Any]],
    script_title: str,
    genre: str = "tech",
    language: str = "bn",
) -> dict[int, dict[str, Any]]:
    """Direct every scene of a `geo_map_story` Reel (supports both Country Skit & What-If Map Simulation)."""
    from engine.geo_map import (
        CAMERA_PRESETS,
        COUNTRY_META,
        camera_for_country,
        extract_mentioned_countries,
        get_country_emoji,
        get_country_label,
        load_compact_world_atlas,
        to_bn_digits,
    )
    from engine.vfx_assets import ensure_noto_emoji_gif

    full_text = " ".join(str(s.get("narration_text") or "") for s in scenes)
    sub_mode = _infer_geo_sub_mode(script_title, full_text)
    geo_theme = _infer_geo_theme(script_title, full_text)
    atlas = load_compact_world_atlas()
    atlas_json = json.dumps(atlas, ensure_ascii=False, separators=(",", ":"))
    total = max(1, len(scenes))

    # Theme-matched HUD labels & icon sets (NO war missiles on internet/AI/climate videos!)
    theme_cfg: dict[str, dict[str, Any]] = {
        "internet_cable": {
            "counter_label_bn": "সংযোগ বাকি",
            "arc_icon": "📡",
            "arc_color": "#38BDF8",
            "alt_color": "#F43F5E",
            "day_labels": ["সকাল ০৬:০০", "১০ মিনিট", "১ ঘণ্টা", "৬ ঘণ্টা", "দিন ১", "দিন ৩", "সপ্তাহ ১", "ফলাফল"],
            "dash_title": "ইন্টারনেট বিচ্ছিন্ন হলে টিকে থাকার সক্ষমতা",
            "dash_badge": "বিকল্প ব্যাকআপ",
            "bar_labels": [("বাংলাদেশ (ক্যাশ+লোকাল)", "৭২%", 25, 72), ("চীন (অভ্যন্তরীণ নেট)", "৮৬%", 40, 86), ("আমেরিকা (ক্লাউড নির্ভর)", "৩৪%", 85, 34)],
        },
        "ai_tech_race": {
            "counter_label_bn": "শীর্ষ দেশ",
            "arc_icon": "⚡",
            "arc_color": "#A855F7",
            "alt_color": "#38BDF8",
            "day_labels": ["২০২৫", "২০২৬", "২০২৭", "২০২৮", "২০২৯", "২০৩০", "২০৩২", "চূড়ান্ত"],
            "dash_title": "AI ও সুপারকম্পিউটিং শক্তি",
            "dash_badge": "টেক রেস",
            "bar_labels": [("আমেরিকা (GPU)", "৯২%", 45, 92), ("চীন (ডেটা)", "৮৫%", 40, 85), ("বাংলাদেশ (ট্যালেন্ট)", "৬৮%", 15, 68)],
        },
        "climate_sea": {
            "counter_label_bn": "ঝুঁকির দেশ",
            "arc_icon": "🌊",
            "arc_color": "#0EA5E9",
            "alt_color": "#F59E0B",
            "day_labels": ["ধাপ ১", "+১ মি.", "+২ মি.", "+৪ মি.", "+৬ মি.", "+৮ মি.", "+১০ মি.", "ফলাফল"],
            "dash_title": "উপকূলীয় ঝুঁকি ও প্রস্তুতি",
            "dash_badge": "সতর্কতা",
            "bar_labels": [("বাংলাদেশ", "৮৪%", 25, 84), ("জাপান", "৬৮%", 30, 68), ("আমেরিকা", "৫৫%", 20, 55)],
        },
        "space_race": {
            "counter_label_bn": "মিশন দেশ",
            "arc_icon": "🚀",
            "arc_color": "#FACC15",
            "alt_color": "#38BDF8",
            "day_labels": ["২০২৬", "২০২৭", "২০২৮", "২০২৯", "২০৩০", "২০৩২", "২০৩৫", "চূড়ান্ত"],
            "dash_title": "স্পেস ও স্যাটেলাইট রেস",
            "dash_badge": "মিশন স্কোর",
            "bar_labels": [("আমেরিকা", "৯৪%", 40, 94), ("চীন", "৮২%", 35, 82), ("ভারত", "৭০%", 25, 70)],
        },
        "war_battle": {
            "counter_label_bn": "দেশ বাকি",
            "arc_icon": "✈️",
            "arc_color": "#FACC15",
            "alt_color": "#EF4444",
            "day_labels": ["সকাল ০৬:০০", "দিন ১", "দিন ৭", "দিন ৩০", "দিন ১২০", "দিন ৩৬৫", "দিন ৩৬৫", "শেষ লড়াই"],
            "dash_title": "সামরিক ও খাদ্য মজুত",
            "dash_badge": "বিশ্বে ১ নম্বর",
            "bar_labels": [("বাংলাদেশ", "১০০%", 18, 98), ("চীন", "৪৫%", 75, 42), ("আমেরিকা", "৩৮%", 80, 35)],
        },
    }
    tc = theme_cfg[geo_theme]
    is_war_theme = geo_theme == "war_battle"

    # Deterministic smooth countdown progression for `what_if_war_map`
    countdown_stops = [195, 193, 157, 72, 33, 25, 12, 5, 1] if is_war_theme else [195, 160, 112, 68, 42, 24, 15]
    day_labels_bn = tc["day_labels"]

    plan: dict[int, dict[str, Any]] = {}
    prev_cam: dict[str, float] = dict(CAMERA_PRESETS["south_asia"] if sub_mode == "country_skit" else CAMERA_PRESETS["world"])
    last_dash_idx = -99

    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        dur = float(sc.get("duration_sec") or 6.0)
        narr = str(sc.get("narration_text") or "").strip()
        head = str(sc.get("on_screen_headline") or script_title).strip()
        sub = str(sc.get("on_screen_subtext") or "").strip()
        emo = str(sc.get("emotion") or "neutral")
        combined = f"{head} {sub} {narr}"

        mentioned = extract_mentioned_countries(combined, limit=5)
        low_comb = combined.lower()
        if any(k in low_comb for k in ("ইউরোপ", "europe")):
            for eu_iso in ("GBR", "DEU", "FRA"):
                if eu_iso not in mentioned:
                    mentioned.append(eu_iso)
        if not mentioned:
            mentioned = ["BGD", "IND"] if sub_mode == "country_skit" else ["BGD", "CHN", "IND", "USA"]
        primary_iso = mentioned[0]
        primary_meta = COUNTRY_META.get(primary_iso, COUNTRY_META["BGD"])

        # Camera motion & 3D Globe triggers (opening & climax for What-If mode when >= 3 scenes)
        is_first = idx == 0
        is_last = idx == total - 1
        globe_mode = sub_mode == "what_if_war_map" and (is_first or (is_last and total >= 3))

        if globe_mode:
            cam_start = dict(CAMERA_PRESETS["world"])
            cam_end = dict(CAMERA_PRESETS["world"])
        elif sub_mode == "country_skit":
            cam_end = camera_for_country(primary_iso, default_zoom=6.0)
            if primary_iso == "BGD":
                cam_end = {"lon": 90.35, "lat": 23.68, "zoom": 8.6}
            cam_start = prev_cam if idx > 0 else dict(CAMERA_PRESETS["south_asia"])
        else:
            if any(k in combined.lower() for k in ("ইউরোপ", "জার্মানি", "ফ্রান্স", "ব্রিটেন", "europe")):
                cam_end = dict(CAMERA_PRESETS["europe"])
            elif any(k in combined.lower() for k in ("ব্রাজিল", "দক্ষিণ আমেরিকা", "brazil")):
                cam_end = dict(CAMERA_PRESETS["south_america"])
            elif any(k in combined.lower() for k in ("আমেরিকা", "যুক্তরাষ্ট্র", "usa")):
                cam_end = dict(CAMERA_PRESETS["americas"])
            elif any(k in combined.lower() for k in ("নদী", "বর্ষা", "কাদা", "ধান", "সেনা", "মজুত")):
                cam_end = camera_for_country("BGD", default_zoom=10.5)
            elif any(k in combined.lower() for k in ("ভারত", "পাকিস্তান", "দক্ষিণ এশিয়া", "চীন")):
                cam_end = dict(CAMERA_PRESETS["south_asia"])
            else:
                cam_end = camera_for_country(primary_iso, default_zoom=3.6)
            cam_start = prev_cam if idx > 0 else dict(CAMERA_PRESETS["world"])
        prev_cam = dict(cam_end)

        # Countdown & Day counter progression
        stop_idx = min(len(countdown_stops) - 1, int(round((idx / max(1, total - 1)) * (len(countdown_stops) - 1))))
        next_stop_idx = min(len(countdown_stops) - 1, stop_idx + 1)
        c_from = countdown_stops[stop_idx]
        c_to = countdown_stops[next_stop_idx] if not is_last else 1
        time_label = day_labels_bn[min(len(day_labels_bn) - 1, idx)] if language == "bn" else f"DAY {max(1, idx * 7)}"

        # Dynamic VFX elements per beat
        hero_em = _extract_geo_emoji(combined, emo, sub_mode, idx)
        hero_gif = ensure_noto_emoji_gif(hero_em, allow_download=True)
        show_rivers = any(k in combined.lower() for k in ("নদী", "বর্ষা", "কাদা", "বদ্বীপ", "river", "monsoon", "delta"))
        weather_fx = "rain" if show_rivers or "বৃষ্টি" in combined else ""
        alert_fx = sub_mode == "country_skit" and is_last and any(k in combined.lower() for k in ("বিপদ", "হুমকি", "অ্যালার্ট", "সতর্ক", "সাবধান", "alert", "panic"))

        # Theme-matched flow / cable / attack arcs (never show war annexation on non-war topics!)
        arcs: list[dict[str, Any]] = []
        conquered_by: dict[str, str] = {}
        if sub_mode == "what_if_war_map" and not globe_mode and len(mentioned) >= 2:
            origin = mentioned[0]
            for target in mentioned[1:4]:
                if target != origin:
                    is_blackout = geo_theme == "internet_cable" and any(
                        k in low_comb for k in ("বন্ধ", "কেটে", "থমকে", "বিচ্ছিন্ন", "পতন", "সংকট", "ফেল")
                    )
                    arcs.append({
                        "from": origin,
                        "to": target,
                        "color": tc["alt_color"] if (is_blackout or (is_war_theme and origin != "BGD")) else tc["arc_color"],
                        "icon": "✂️" if is_blackout else ("🛰️" if ("স্যাটেলাইট" in low_comb or "satellite" in low_comb) else tc["arc_icon"]),
                    })
                    if is_war_theme and (is_last or idx >= total - 2 or any(k in low_comb for k in ("দখল", "জিত", "মুছে", "আগায়", "এগিয়ে"))):
                        conquered_by[target] = origin

        # Speech bubbles & Fact Card for Country Skit mode
        speech_bubbles: list[dict[str, Any]] = []
        fact_card: dict[str, Any] | None = None
        if sub_mode == "country_skit":
            if 0 < idx < total - 1 and sub:
                fact_card = {
                    "title": head[:32],
                    "emoji": hero_em,
                    "value": sub[:44],
                    "color": str(primary_meta.get("accent") or "#006A4E"),
                }
            elif idx in (1, total - 2):
                speech_bubbles.append({
                    "country": primary_iso,
                    "text": head[:26],
                    "dx": 0,
                    "dy": -195,
                })

        # Data Dashboard bars matched to the REAL story theme — NEVER repeat on consecutive scenes!
        dashboard: dict[str, Any] | None = None
        wants_dash = (
            sub_mode == "what_if_war_map"
            and not globe_mode
            and (idx - last_dash_idx) >= 3
            and any(
                k in low_comb
                for k in (
                    "মজুত", "শক্তি", "ধান", "খাবার", "তেল", "জনবল", "লাখ", "কোটি",
                    "power", "food", "army", "%", "৯৮", "ব্যাকআপ", "সক্ষমতা",
                )
            )
        )
        if wants_dash:
            last_dash_idx = idx
            dashboard = {
                "title": head[:36] if len(head) >= 6 else tc["dash_title"],
                "badge": tc["dash_badge"] if (is_war_theme or idx in (2, 4)) else "",
                "bars": [
                    {
                        "label": lbl,
                        "value_text": vtxt,
                        "from_pct": fpct,
                        "to_pct": tpct,
                        "color": (
                            "linear-gradient(90deg, #10B981, #34D399)"
                            if b_idx == 0
                            else (
                                "linear-gradient(90deg, #38BDF8, #818CF8)"
                                if b_idx == 1
                                else "linear-gradient(90deg, #F59E0B, #EF4444)"
                            )
                        ),
                    }
                    for b_idx, (lbl, vtxt, fpct, tpct) in enumerate(tc["bar_labels"])
                ],
            }
        # Alternate non-dashboard middle scenes with crisp Fact Card spotlight for strong visual variety
        elif (
            sub_mode == "what_if_war_map"
            and not globe_mode
            and fact_card is None
            and 0 < idx < total - 1
            and (idx % 2 == 0)
            and sub
        ):
            fact_card = {
                "title": head[:34],
                "emoji": hero_em,
                "value": sub[:46],
                "color": "#0284C7" if geo_theme == "internet_cable" else str(primary_meta.get("accent") or "#006A4E"),
            }

        launch_badge: dict[str, str] | None = None
        if sub_mode == "what_if_war_map" and any(k in combined.lower() for k in ("পারমাণবিক", "nuclear", "launch", "বোমা")):
            launch_badge = {"btn": "LAUNCH", "text": "চাপলেই শেষ সবাই!"}

        # Location pin on capital for Country Skit or spotlight beats
        pin_country = primary_iso if (sub_mode == "country_skit" and any(k in combined.lower() for k in ("রাজধানী", "দিল্লি", "ঢাকা", "capital", "টুঙ্গিপাড়া"))) else ""

        cfg_payload = {
            "sub_mode": sub_mode,
            "duration_sec": dur,
            "globe_mode": globe_mode,
            "globe_lon": 86.0 if is_last else 60.0,
            "globe_lat": 22.0,
            "globe_spin": 16.0,
            "cam_start": cam_start,
            "cam_end": cam_end,
            "highlight_countries": mentioned,
            "conquered_by": conquered_by,
            "map_tags": mentioned[:4],
            "arcs": arcs,
            "speech_bubbles": speech_bubbles,
            "pin_country": pin_country,
            "show_rivers": show_rivers,
            "weather_fx": weather_fx,
            "alert_fx": alert_fx or (geo_theme == "internet_cable" and "ব্ল্যাকআউট" in low_comb),
            "winner_country": "BGD" if (is_war_theme and is_last) else "",
            "counter_from": c_from,
            "counter_to": c_to,
        }

        sfx_cue = (
            "boom" if is_first
            else "heartbeat" if (alert_fx or launch_badge)
            else "space_whoosh" if (arcs or globe_mode)
            else "whoosh"
        )

        # Split full narration into timed 5-6 word karaoke chunks (ZERO truncation or '…' clipping)
        cap_raw = (narr if narr else head).strip()
        words = cap_raw.split()
        chunk_size = 6
        raw_chunks = [
            " ".join(words[i : i + chunk_size]) for i in range(0, len(words), chunk_size)
        ] or [cap_raw]
        caption_chunks_html = [_highlight_caption_html(ch) for ch in raw_chunks]
        cfg_payload["caption_chunks"] = caption_chunks_html

        plan[order_no] = {
            "sub_mode": sub_mode,
            "speaker_name": get_country_label(primary_iso, language),
            "speaker_emoji": get_country_emoji(primary_iso),
            "speaker_bg": str(primary_meta.get("accent") or "#006A4E"),
            "hero_emoji": hero_em,
            "hero_emoji_gif": hero_gif,
            "counter_label": tc["counter_label_bn"] if language == "bn" else "LEFT",
            "counter_start_bn": to_bn_digits(c_from) if language == "bn" else str(c_from),
            "time_label": time_label,
            "show_headline": is_first or (not dashboard and not fact_card),
            "dashboard": dashboard,
            "fact_card": fact_card,
            "launch_badge": launch_badge,
            "caption_html": caption_chunks_html[0],
            "atlas_json": atlas_json,
            "config_json": json.dumps(cfg_payload, ensure_ascii=False),
            "sfx_cue": sfx_cue,
            "transition_fx": "zoomin" if is_first else ("smoothleft" if idx % 2 == 0 else "fadefast"),
        }

    return plan


# === PROTOCOL BLUEPRINT (Ghost Mode / 90-Day Routine / Dark Cyber-Tactical HUD) ===
PROTOCOL_PALETTES: dict[str, dict[str, str]] = {
    "emerald": {
        "bg_top": "#07382D",
        "bg_bot": "#020A08",
        "accent": "#10B981",
        "bright": "#6EE7B7",
        "glow": "rgba(16, 185, 129, 0.28)",
        "border": "rgba(52, 211, 153, 0.56)",
        "card_bg": "rgba(5, 22, 18, 0.88)",
        "pill_bg": "rgba(6, 40, 32, 0.90)",
    },
    "cobalt": {
        "bg_top": "#0B2447",
        "bg_bot": "#020712",
        "accent": "#38BDF8",
        "bright": "#BAE6FD",
        "glow": "rgba(56, 189, 248, 0.28)",
        "border": "rgba(96, 165, 250, 0.56)",
        "card_bg": "rgba(6, 16, 36, 0.88)",
        "pill_bg": "rgba(10, 30, 64, 0.90)",
    },
    "crimson": {
        "bg_top": "#3B0A14",
        "bg_bot": "#0B0204",
        "accent": "#F43F5E",
        "bright": "#FDA4AF",
        "glow": "rgba(244, 63, 94, 0.30)",
        "border": "rgba(251, 113, 133, 0.58)",
        "card_bg": "rgba(28, 7, 12, 0.88)",
        "pill_bg": "rgba(48, 10, 18, 0.90)",
    },
    "gold": {
        "bg_top": "#332206",
        "bg_bot": "#0A0602",
        "accent": "#F59E0B",
        "bright": "#FDE68A",
        "glow": "rgba(245, 158, 11, 0.28)",
        "border": "rgba(251, 191, 36, 0.58)",
        "card_bg": "rgba(24, 16, 5, 0.88)",
        "pill_bg": "rgba(42, 28, 8, 0.90)",
    },
}


def _extract_protocol_pillars(narr: str, head: str, sub: str) -> list[dict[str, str]]:
    """Build content-specific 3-pillar cards from the actual scene narration (zero generic placeholders)."""
    raw_parts = [p.strip(" ,।;-—:") for p in re.split(r"[,।;/+|]| এবং | ও | আর ", f"{sub} {narr}") if p.strip(" ,।;-—:")]
    picked: list[str] = []
    for p in raw_parts:
        words = p.split()
        label = " ".join(words[:3]).strip()
        if 2 <= len(label) <= 28 and label not in picked:
            picked.append(label)
        if len(picked) >= 3:
            break
    fallbacks = [head[:24] or "মূল লক্ষ্য", "গভীর ফোকাস", "দৈনিক শৃঙ্খলা"]
    while len(picked) < 3:
        picked.append(fallbacks[len(picked)])
    subs = ["CORE ANCHOR", "KEY PROTOCOL", "DAILY EXECUTION"]
    nums = ["০১", "০২", "০৩"]
    return [{"num": nums[i], "title": picked[i], "sub": subs[i]} for i in range(3)]


def direct_protocol_scenes(
    scenes: list[dict[str, Any]],
    script_title: str,
    genre: str = "tech",
    language: str = "bn",
) -> dict[int, dict[str, Any]]:
    """Direct every scene of a `protocol_blueprint` Reel with 8 alternating HUD layouts, animated icons & Gemini polish."""
    from engine.vfx_assets import ensure_noto_emoji_gif

    total = max(1, len(scenes))
    plan: dict[int, dict[str, Any]] = {}
    layout_rotation = [
        "hero_time_badge",
        "three_pillar_grid",
        "month_timeline",
        "rule_duo_cards",
        "strikethrough_vs_check",
        "countdown_ring",
        "terminal_audit",
        "day_arc_timeline",
    ]
    palette_rotation = ["emerald", "cobalt", "gold", "crimson"]

    # Optional Gemini art-director pass to tailor kicker/hero/contrast text 1:1 to this topic (fast fail-safe)
    gemini_overrides: dict[int, dict[str, str]] = {}
    if ai_router.has_gemini() and len(scenes) >= 2:
        try:
            class _ProtoBeat(BaseModel):
                order_no: int
                kicker: str = Field(max_length=40)
                hero_value: str = Field(default="", max_length=18)
                bad_text: str = Field(default="", max_length=32)
                good_text: str = Field(default="", max_length=32)
                term_line: str = Field(default="", max_length=58)
                emoji: str = Field(default="⚡", max_length=4)

            class _ProtoPlan(BaseModel):
                beats: list[_ProtoBeat]

            brief = "\n".join(
                f"#{s['order_no']} | {s.get('on_screen_headline','')} | {str(s.get('narration_text',''))[:140]}"
                for s in scenes
            )
            res = ai_router.gemini_structured(
                prompt=(
                    f"Create crisp, non-generic HUD visual copy for a viral dark-cyber protocol Reel titled '{script_title}'.\n"
                    "Match EVERY beat's exact content (never repeat generic phrases!). Keep kicker in short uppercase English (e.g. '02:00 AM | GHOST MODE'). "
                    "Keep bad_text/good_text in short punchy Bangla matching that scene. Return JSON beats.\n"
                    f"Scenes:\n{brief}"
                ),
                schema_cls=_ProtoPlan,
                model=get_model("fast"),
            )
            for b in res.beats:
                gemini_overrides[int(b.order_no)] = b.model_dump()
        except Exception:
            gemini_overrides = {}

    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        dur = float(sc.get("duration_sec") or 6.0)
        narr = str(sc.get("narration_text") or "").strip()
        head = str(sc.get("on_screen_headline") or script_title).strip()
        sub = str(sc.get("on_screen_subtext") or "").strip()
        low = f"{head} {sub} {narr}".lower()
        is_first = idx == 0
        is_last = idx == total - 1
        ov = gemini_overrides.get(order_no) or {}

        # STRICT Content-Aware layout selection (100% matched to WHAT the narrator is saying!)
        is_cta = is_last and any(k in low for k in ("কমেন্ট", "মতামত", "ফলো", "comment", "?", "কি আসলেই", "আপনার"))
        if is_first:
            layout = "hero_time_badge"
            pal_key = "emerald"
        elif is_cta:
            layout = "cta_question_card"
            pal_key = "cobalt"
        elif any(k in low for k in ("৩০ দিন", "৬০ দিন", "৯০ দিন", "হাসবে", "হাসাহাসি", "day 90", "day 30")):
            layout = "day_arc_timeline"
            pal_key = "gold"
        elif any(k in low for k in ("স্তম্ভ", "ডোপামিন", "ডিপ ওয়ার্ক", "নিউরোসায়েন্স", "৪টি নিয়ম", "৩টি নিয়ম")) and "নয়" not in low:
            layout = "three_pillar_grid"
            pal_key = "cobalt"
        elif any(k in low for k in ("জানুয়ারি", "এপ্রিল", "jan", "feb", "mar", "apr")):
            layout = "month_timeline"
            pal_key = "cobalt"
        elif any(k in low for k in ("নয়,", "নয় ", "শুধু ১", "বদলে", "vs", "১০টা জিনিস")):
            layout = "strikethrough_vs_check"
            pal_key = "emerald"
        elif any(k in low for k in ("জবাবদিহি", "রাত ১০টা", "প্রম্পট", "audit", "terminal", "report")):
            layout = "terminal_audit"
            pal_key = "cobalt"
        elif any(k in low for k in ("৩০ মিনিট", "৫০ মিনিট", "ব্যায়াম", "timer")):
            layout = "countdown_ring"
            pal_key = "crimson"
        elif any(k in low for k in ("অভাব", "বাধা", "ভুল", "নষ্ট", "ব্যর্থ", "এলোমেলো", "সমস্যা")):
            layout = "rule_duo_cards"
            pal_key = "crimson"
        elif any(k in low for k in ("মিউজিক", "নোটিফিকেশন", "ফোন", "সতর্ক", "no scroll")):
            layout = "rule_duo_cards"
            pal_key = "crimson"
        else:
            layout = layout_rotation[(idx + 1) % len(layout_rotation)]
            pal_key = palette_rotation[idx % len(palette_rotation)]

        # Prevent repeating the exact same layout back-to-back (never break CTA/arc/first)
        if idx > 0 and not is_cta and plan.get(order_no - 1, {}).get("layout") == layout:
            layout = "three_pillar_grid" if layout != "three_pillar_grid" else "rule_duo_cards"

        palette = PROTOCOL_PALETTES[pal_key]
        show_ekg = pal_key == "crimson"

        # Dynamic animated Noto Emoji icon per scene (content-matched!)
        is_problem_beat = any(k in low for k in ("অভাব", "বাধা", "ভুল", "নষ্ট", "ব্যর্থ", "এলোমেলো", "সমস্যা"))
        is_silence_beat = any(k in low for k in ("মিউজিক", "নোটিফিকেশন", "ফোন", "no scroll"))
        if ov.get("emoji"):
            hero_em = str(ov["emoji"])
        elif is_cta:
            hero_em = "💬"
        elif is_first:
            hero_em = "⚡"
        elif is_problem_beat:
            hero_em = "⚠️"
        elif layout == "day_arc_timeline":
            hero_em = "🏆"
        elif layout == "terminal_audit":
            hero_em = "🤖"
        elif layout == "countdown_ring":
            hero_em = "🔥"
        else:
            hero_em = "🧠"

        # Extract punchy kicker pill label (strictly matched to THIS scene!)
        if ov.get("kicker") and not (is_cta and "90" in str(ov["kicker"])):
            kicker = str(ov["kicker"]).upper()[:40]
        elif is_first:
            kicker = "02:00 AM | GHOST MODE PROTOCOL" if ("২টা" in low or "ghost" in low) else "PROTOCOL | INIT"
        elif is_cta:
            kicker = "YOUR TURN | COMMENT BELOW"
        elif layout == "day_arc_timeline":
            kicker = "TRANSFORMATION | 30 • 60 • 90 DAYS"
        elif layout == "three_pillar_grid":
            kicker = "CORE FRAMEWORK | KEY PILLARS"
        elif layout == "terminal_audit":
            kicker = "22:00 PM | AI ACCOUNTABILITY AUDIT"
        elif layout == "countdown_ring":
            kicker = "PHYSICAL FORGE | LASER TIMER"
        elif is_problem_beat:
            kicker = "THE PROBLEM | REALITY CHECK"
        elif is_silence_beat:
            kicker = f"RULE {order_no:02d} | STRICT SILENCE"
        elif layout == "strikethrough_vs_check":
            kicker = f"RULE {order_no:02d} | LASER FOCUS"
        else:
            kicker = f"STEP {order_no:02d} | PROTOCOL BRIEF"

        # Timed 5–6 word karaoke pill chunks (ZERO truncation!)
        words = (narr if narr else head).split()
        raw_chunks = [" ".join(words[i : i + 6]) for i in range(0, len(words), 6)] or [head]
        caption_chunks = [_highlight_caption_html(c) for c in raw_chunks]

        hero_gif = ensure_noto_emoji_gif(hero_em, allow_download=True)
        warn_gif = ensure_noto_emoji_gif("⚠️" if is_problem_beat else "🛑", allow_download=True)
        lock_gif = ensure_noto_emoji_gif("🎯" if is_problem_beat else "🔒", allow_download=True)

        # Content-matched animated 3D SVG icons (replaces flat images/emojis with crisp 3D depth!)
        from engine.icons_3d import render_3d_icon, resolve_3d_icon_key

        hero_3d_key = resolve_3d_icon_key(f"{head} {sub} {narr}", layout=layout)
        hero_icon_3d = render_3d_icon(
            hero_3d_key, size=136, accent=palette["accent"], bright=palette["bright"]
        )
        duo_icon_a = render_3d_icon(
            "warning_3d" if is_problem_beat else "phone_lock_3d",
            size=92, accent=palette["accent"], bright=palette["bright"],
        )
        duo_icon_b = render_3d_icon(
            "shield_3d" if is_problem_beat else "brain_3d",
            size=92, accent=palette["accent"], bright=palette["bright"],
        )

        # Build content-matched duo cards (NEVER show phone-lock icons on problem statements!)
        if is_problem_beat:
            duo_cards = [
                {"icon": "⚠️", "icon_3d": duo_icon_a, "gif": warn_gif, "title": head[:30] or "মূল সমস্যা", "sub": "ROOT BOTTLENECK", "warn": True},
                {"icon": "🎯", "icon_3d": duo_icon_b, "gif": lock_gif, "title": sub[:30] or "লক্ষ্য পূরণে বাধা", "sub": "WHY MOST FAIL", "warn": True},
            ]
        else:
            duo_cards = [
                {"icon": "🚫", "icon_3d": duo_icon_a, "gif": warn_gif, "title": head[:30] or "কোনো মিউজিক নয়", "sub": "STRICT SILENCE", "warn": True},
                {"icon": "📵", "icon_3d": duo_icon_b, "gif": lock_gif, "title": sub[:30] or "নোটিফিকেশন অফ", "sub": "AIRPLANE / LOCKED", "warn": True},
            ]

        # Extract structured card payloads straight from this scene
        m_num = re.search(r"([০-৯\d]+)", f"{head} {narr}")
        num_val = m_num.group(1) if m_num else "90"

        item: dict[str, Any] = {
            "layout": layout,
            "palette_key": pal_key,
            "palette": palette,
            "show_ekg": show_ekg,
            "kicker": kicker,
            "duration_sec": dur,
            "progress_pct": int(round(((idx + 1) / total) * 100)),
            "caption_html": caption_chunks[0],
            "caption_chunks_json": json.dumps(caption_chunks, ensure_ascii=False),
            "hero_emoji_gif": hero_gif,
            "hero_icon_3d": hero_icon_3d,
            "hero_icon_3d_key": hero_3d_key,
            "hero_value": str(ov.get("hero_value") or "").strip() or (
                "02:00 AM" if "২টা" in low else (f"{num_val} DAYS" if ("দিন" in low or "day" in low) else head[:14])
            ),
            "hero_sub": "কমেন্টে আপনার মতামত জানান 👇" if is_cta else (sub[:50] if sub else head[:42]),
            "pillars": [
                {
                    **p_item,
                    "icon_3d": render_3d_icon(
                        resolve_3d_icon_key(p_item["title"]),
                        size=128,
                        accent=palette["accent"],
                        bright=palette["bright"],
                    ),
                }
                for p_item in _extract_protocol_pillars(narr, head, sub)
            ],
            "months": [
                {"code": "JAN", "label": "দিন ০১–৩০"},
                {"code": "FEB", "label": "দিন ৩১–৬০"},
                {"code": "MAR", "label": "দিন ৬১–৯০"},
                {"code": "APR", "label": "নতুন রূপান্তর"},
            ],
            "duo": duo_cards,
            "bad_text": str(ov.get("bad_text") or "").strip() or "১০টা জিনিস একসাথে",
            "bad_sub": "DISTRACTION TRAP",
            "good_text": str(ov.get("good_text") or "").strip() or (head[:28] or "১টি হাই-ইনকাম স্কিল"),
            "good_sub": sub[:32] or "২ ঘণ্টা / দিন — ডিপ ওয়ার্ক",
            "ring_value": num_val,
            "ring_unit": "MINUTES" if "মিনিট" in low else ("DAYS" if "দিন" in low else "FOCUS"),
            "term_title": "AI_ACCOUNTABILITY_LOG.SYS",
            "term_line": str(ov.get("term_line") or "").strip() or "Report today's execution & wasted hours...",
            "term_status": "DAILY REVIEW MANDATORY",
            "arc_nodes": [
                {"day": "30", "label": "হাসাহাসি", "sub": "PHASE 01", "color": "#F43F5E"},
                {"day": "60", "label": "অবাক দৃষ্টি", "sub": "PHASE 02", "color": "#FBBF24"},
                {"day": "90", "label": "কীভাবে শুরু?", "sub": "VICTORY", "color": "#10B981"},
            ],
            "transition_fx": "fadefast" if idx % 2 == 0 else "smoothleft",
        }
        plan[order_no] = item

    return plan


def _fetch_tier_item_photo_uri(photo_query: str, fallback_icon: str, cache_dir: Path | None = None) -> tuple[str, bool]:
    """Fetch a crisp local food/object photo via Pixabay API (cached), falling back to real 3D Fluent PNG."""
    import base64
    import hashlib

    import httpx

    from core.config import settings as _settings
    from core.runtime import get_runtime_setting
    from engine.fluent_3d_icons import resolve_3d_icon_asset

    pix_dir = cache_dir or (_settings.assets_dir / "vfx" / "tier_photos")
    pix_dir.mkdir(parents=True, exist_ok=True)
    slug = hashlib.md5(photo_query.lower().strip().encode()).hexdigest()[:12]
    cached_jpg = pix_dir / f"{slug}.jpg"
    if cached_jpg.exists() and cached_jpg.stat().st_size > 4000:
        b64 = base64.b64encode(cached_jpg.read_bytes()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}", False

    pix_key = (get_runtime_setting("PIXABAY_API_KEY", _settings.pixabay_api_key) or "").strip()
    if pix_key and photo_query.strip():
        try:
            with httpx.Client(timeout=6.0, follow_redirects=True) as client:
                r = client.get(
                    "https://pixabay.com/api/",
                    params={
                        "key": pix_key,
                        "q": photo_query.strip(),
                        "image_type": "photo",
                        "safesearch": "true",
                        "per_page": 3,
                    },
                )
                if r.status_code == 200:
                    hits = (r.json() or {}).get("hits") or []
                    if hits:
                        img_url = str(hits[0].get("webformatURL") or hits[0].get("previewURL") or "")
                        if img_url.startswith("https://"):
                            img_r = client.get(img_url)
                            if img_r.status_code == 200 and len(img_r.content) > 4000:
                                cached_jpg.write_bytes(img_r.content)
                                b64 = base64.b64encode(img_r.content).decode("ascii")
                                return f"data:image/jpeg;base64,{b64}", False
        except Exception:
            pass

    ic = resolve_3d_icon_asset(fallback_icon or "heart", allow_download=False)
    p = Path(str(ic.get("path") or ""))
    if p.exists():
        mime = "image/png" if p.suffix.lower() == ".png" else "image/svg+xml"
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}", True
    return "", True


def direct_tier_compare_scenes(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str = "health",
    language: str = "bn",
    *,
    fetch_photos: bool = True,
) -> dict[int, dict[str, Any]]:
    """Build audio-synced Good/Better/Best comparison stage payloads strictly from verified facts."""
    import base64

    from core.verified_health_facts import (
        CARD_BY_KEY,
        VERIFIED_HEALTH_CARDS,
        get_theme_palette,
        verify_tier_card,
    )
    from engine.fluent_3d_icons import resolve_3d_icon_asset
    from engine.sync_timeline import align_tier_item_cues

    def _icon_uri(icon_key: str) -> str:
        ic_obj = resolve_3d_icon_asset(icon_key or "heart", allow_download=False)
        ip = Path(str(ic_obj.get("path") or ""))
        if ip.exists():
            imime = "image/png" if ip.suffix.lower() == ".png" else "image/svg+xml"
            return f"data:{imime};base64,{base64.b64encode(ip.read_bytes()).decode('ascii')}"
        return ""

    plan: dict[int, dict[str, Any]] = {}
    used_sources: list[str] = []
    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        dur = max(3.2, float(sc.get("duration_sec") or 6.5))
        head = str(sc.get("on_screen_headline") or "").strip()
        sub = str(sc.get("on_screen_subtext") or "").strip()
        narr = str(sc.get("narration_text") or "").strip()
        audio_p = sc.get("audio_path")
        tpl = str(sc.get("template_type") or "")
        is_cta = tpl == "cta_outro_card" or idx == len(scenes) - 1 and ("ফলো" in head or "follow" in head.lower())

        # Match verified card from embedded key in stage_data_json / headline / visual_prompt
        matched_card = None
        existing_stage: dict[str, Any] = {}
        if sc.get("stage_data_json"):
            try:
                existing_stage = json.loads(str(sc["stage_data_json"]))
            except Exception:
                existing_stage = {}
        ckey = str(sc.get("tier_card_key") or existing_stage.get("card_key") or "").strip()
        if ckey and ckey in CARD_BY_KEY:
            matched_card = CARD_BY_KEY[ckey]
        if matched_card is None and not is_cta:
            low_blob = f"{head} {sc.get('narration_text') or ''}".lower()
            for cand in VERIFIED_HEALTH_CARDS:
                if cand.title_bn in head or cand.title_en.lower() in low_blob or cand.title_bn in low_blob:
                    matched_card = cand
                    break
        if matched_card is None and not is_cta:
            matched_card = VERIFIED_HEALTH_CARDS[idx % len(VERIFIED_HEALTH_CARDS)]

        if is_cta:
            ic = resolve_3d_icon_asset("trophy", allow_download=False)
            cta_uri = ""
            p = Path(str(ic.get("path") or ""))
            if p.exists():
                mime = "image/png" if p.suffix.lower() == ".png" else "image/svg+xml"
                cta_uri = f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"
            uniq_srcs = sorted(set(used_sources)) or ["USDA FoodData Central", "NIH Office of Dietary Supplements"]
            plan[order_no] = {
                "stage_mode": "tier_compare_cta",
                "is_cta": True,
                "duration_sec": dur,
                "palette": get_theme_palette("peach"),
                "verified_badge": "১০০% যাচাইকৃত" if language == "bn" else "100% Verified",
                "cta_icon_uri": cta_uri,
                "cta_title": "১০০% যাচাইকৃত দৈনন্দিন টিপস" if language == "bn" else "100% Verified Daily Facts",
                "cta_sources": (f"তথ্যসূত্র: {', '.join(uniq_srcs)}" if language == "bn" else f"Sources: {', '.join(uniq_srcs)}"),
                "cta_button": "ফলো করুন" if language == "bn" else "Follow Now",
                "disclaimer": (
                    "সাধারণ শিক্ষামূলক পুষ্টি তথ্য · কোনো চিকিৎসকের প্রেসক্রিপশন নয়"
                    if language == "bn"
                    else "Educational nutrition data · Not medical advice"
                ),
                "transition_fx": "smoothleft",
            }
            continue

        assert matched_card is not None
        ok_card, card_errs = verify_tier_card(matched_card)
        if not ok_card:
            raise ValueError(f"Unverified tier card rejected: {card_errs}")
        used_sources.append(matched_card.source_name)
        pal = get_theme_palette(matched_card.theme_key)

        stage_items: list[dict[str, Any]] = []
        for it in matched_card.items:
            if fetch_photos:
                uri, is_ic = _fetch_tier_item_photo_uri(it.photo_query, it.fluent_icon)
            else:
                ic = resolve_3d_icon_asset(it.fluent_icon or "heart", allow_download=False)
                p = Path(str(ic.get("path") or ""))
                if p.exists():
                    mime = "image/png" if p.suffix.lower() == ".png" else "image/svg+xml"
                    uri = f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"
                else:
                    uri = ""
                is_ic = True
            icon_3d_uri = _icon_uri(it.fluent_icon or "heart")
            stage_items.append(
                {
                    "tier_label": it.tier_label_bn if language == "bn" else it.tier_label_en,
                    "name": it.name_bn if language == "bn" else it.name_en,
                    "name_bn": it.name_bn,
                    "name_en": it.name_en,
                    "value": it.value,
                    "value_label": it.value_label_bn if language == "bn" else it.value_label_en,
                    "img_uri": uri,
                    "icon_3d_uri": icon_3d_uri,
                    "is_icon": is_ic,
                }
            )

        title_disp = matched_card.title_bn if language == "bn" else matched_card.title_en
        cues = align_tier_item_cues(
            narr,
            audio_p,
            dur,
            stage_items,
            title=title_disp,
            language=language,
        )

        # Pick a lively 3D hero icon for the opening beat before Col 1 enters
        intro_icon_uri = _icon_uri(matched_card.items[2].fluent_icon or "trophy")

        plan[order_no] = {
            "stage_mode": "tier_compare",
            "card_key": matched_card.key,
            "is_cta": False,
            "duration_sec": dur,
            "title": title_disp,
            "unit": matched_card.unit_bn if language == "bn" else matched_card.unit_en,
            "source_name": matched_card.source_name,
            "source_url": matched_card.source_url,
            "verified_badge": "USDA / NIH যাচাইকৃত" if language == "bn" else "USDA / NIH Verified",
            "disclaimer": matched_card.caveat_bn if language == "bn" else matched_card.caveat_en,
            "intro_icon_uri": intro_icon_uri,
            "palette": pal,
            "items": stage_items,
            "cues": cues,
            "transition_fx": "smoothleft",
            "subtext_raw": sub,
        }
    return plan






