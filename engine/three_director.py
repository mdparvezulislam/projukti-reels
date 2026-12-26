"""Category-aware Three.js 3D Scene Director for Projukti Reels.

Builds deterministic 3D world specs (palette, hero geometry, shader mood, camera
choreography, real floating photo texture, synced audio beat cues, and crisp minimal
Bangla/English overlay text) across all 9 content categories.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from engine.captions import _align_words_energy_aware
from engine.dynamic_3d_assets import generate_dynamic_3d_art_for_script
from engine.vox_director import (
    BN_DIGITS,
    _extract_concise_points,
    _extract_stat_token,
    _resolve_smart_category_label,
    _split_highlight_headline,
    fetch_editorial_photo_uri,
)

# 9 distinct procedural 3D visual worlds (no single dark template!)
WORLD_PRESETS: dict[str, dict[str, Any]] = {
    "ai_tech": {
        "world": "ai_tech",
        "bg_a": "#070B18",
        "bg_b": "#111E3D",
        "bg_c": "#1D4ED8",
        "accent": "#22D3EE",
        "accent2": "#A78BFA",
        "text_color": "#F8FAFC",
        "muted_color": "#94A3B8",
        "is_light": False,
        "sfx": "data_beep",
        "badge_bn": "এআই ৩ডি ব্রিফ",
        "badge_en": "AI 3D BRIEF",
        "exposure": 1.15,
    },
    "cyber_security": {
        "world": "cyber_security",
        "bg_a": "#0B0709",
        "bg_b": "#200C12",
        "bg_c": "#7F1D1D",
        "accent": "#FF4D4D",
        "accent2": "#FBBF24",
        "text_color": "#FFFFFF",
        "muted_color": "#FCA5A5",
        "is_light": False,
        "sfx": "electric_spark",
        "badge_bn": "সাইবার অ্যালার্ট",
        "badge_en": "CYBER ALERT",
        "exposure": 1.12,
    },
    "science_space": {
        "world": "science_space",
        "bg_a": "#040611",
        "bg_b": "#101A3B",
        "bg_c": "#312E81",
        "accent": "#FBBF24",
        "accent2": "#60A5FA",
        "text_color": "#F8FAFC",
        "muted_color": "#CBD5E1",
        "is_light": False,
        "sfx": "space_whoosh",
        "badge_bn": "বিজ্ঞান ও মহাকাশ",
        "badge_en": "SPACE DESK",
        "exposure": 1.18,
    },
    "coding_diy": {
        "world": "coding_diy",
        "bg_a": "#061518",
        "bg_b": "#0C2C33",
        "bg_c": "#115E59",
        "accent": "#FB923C",
        "accent2": "#2DD4BF",
        "text_color": "#F8FAFC",
        "muted_color": "#99F6E4",
        "is_light": False,
        "sfx": "click",
        "badge_bn": "টেক ও হার্ডওয়্যার",
        "badge_en": "HARDWARE LAB",
        "exposure": 1.14,
    },
    "geo_map_whatif": {
        "world": "geo_map_whatif",
        "bg_a": "#050B16",
        "bg_b": "#0C213E",
        "bg_c": "#0369A1",
        "accent": "#38BDF8",
        "accent2": "#FDE047",
        "text_color": "#F8FAFC",
        "muted_color": "#BAE6FD",
        "is_light": False,
        "sfx": "whoosh",
        "badge_bn": "গ্লোবাল ম্যাপ",
        "badge_en": "WORLD MAP",
        "exposure": 1.15,
    },
    "health_facts": {
        "world": "health_facts",
        "bg_a": "#F6F1E8",
        "bg_b": "#E4F2EA",
        "bg_c": "#FDE6D2",
        "accent": "#0F766E",
        "accent2": "#EA580C",
        "text_color": "#151412",
        "muted_color": "#475569",
        "is_light": True,
        "sfx": "pop",
        "badge_bn": "স্বাস্থ্য ও পুষ্টি",
        "badge_en": "HEALTH FACT",
        "exposure": 1.02,
    },
    "sports_viral": {
        "world": "sports_viral",
        "bg_a": "#07140E",
        "bg_b": "#0F2F21",
        "bg_c": "#065F46",
        "accent": "#FACC15",
        "accent2": "#34D399",
        "text_color": "#FFFFFF",
        "muted_color": "#BBF7D0",
        "is_light": False,
        "sfx": "boom",
        "badge_bn": "স্পোর্টস ডেস্ক",
        "badge_en": "SPORTS DESK",
        "exposure": 1.16,
    },
    "protocol_discipline": {
        "world": "protocol_discipline",
        "bg_a": "#0A0A0C",
        "bg_b": "#18181B",
        "bg_c": "#27272A",
        "accent": "#F59E0B",
        "accent2": "#E4E4E7",
        "text_color": "#FAFAFA",
        "muted_color": "#A1A1AA",
        "is_light": False,
        "sfx": "tick",
        "badge_bn": "ফোকাস প্রোটোকল",
        "badge_en": "PROTOCOL",
        "exposure": 1.08,
    },
    "editorial_news": {
        "world": "editorial_news",
        "bg_a": "#F4EFE6",
        "bg_b": "#EDE5D7",
        "bg_c": "#E5D8C5",
        "accent": "#D93829",
        "accent2": "#FFE033",
        "text_color": "#151412",
        "muted_color": "#524B42",
        "is_light": True,
        "sfx": "page_flip",
        "badge_bn": "এডিটোরিয়াল ৩ডি",
        "badge_en": "EDITORIAL 3D",
        "exposure": 1.00,
    },
}

CAMERA_RIGS: tuple[str, ...] = (
    "orbit_push",
    "crane_reveal",
    "iso_sweep",
    "dolly_side",
    "spiral_rise",
    "hero_pullback",
)

# Subtle layout modes for HTML5 typography over the 3D WebGL2 canvas
TEXT_LAYOUTS: tuple[str, ...] = (
    "hero_low",
    "editorial_top",
    "stat_split",
    "quote_float",
    "steps_rail",
)


def _fmt_num(val: int, language: str) -> str:
    s = f"{val:02d}"
    return s.translate(BN_DIGITS) if language == "bn" else s


def resolve_three_world_key(title: str, genre: str = "tech", category: str = "") -> str:
    """Choose the best matching procedural 3D world from topic category, title & genre."""
    cat = str(category or "").strip().lower()
    if cat in WORLD_PRESETS:
        return cat
    low = f"{title} {genre} {cat}".lower()
    if any(k in low for k in ("সাইবার", "হ্যাকার", "হামলা", "তথ্য ফাঁস", "পাসওয়ার্ড", "cyber", "hack", "breach", "scam", "backdoor", "phishing")):
        return "cyber_security"
    if any(k in low for k in ("নাসা", "মহাকাশ", "স্পেসএক্স", "গ্রহ", "তারা", "nasa", "space", "webb", "roman", "quantum", "fusion", "mars", "rocket")):
        return "science_space"
    if any(k in low for k in ("ক্রিকেট", "ফুটবল", "ম্যাচ", "গোল", "উইকেট", "sports", "cricket", "football", "fifa")):
        return "sports_viral"
    if any(k in low for k in ("ভিটামিন", "পুষ্টি", "স্বাস্থ্য", "খাবার", "প্রোটিন", "health", "vitamin", "nutrition", "food")):
        return "health_facts"
    if any(k in low for k in ("esp32", "arduino", "python", "rust", "কোডিং", "সার্কিট", "চিপ", "পিসিবি", "github", "coding", "hardware")):
        return "coding_diy"
    if any(k in low for k in ("মানচিত্র", "দেশ", "সীমান্ত", "যুদ্ধ", "পৃথিবী", "map", "what if", "geopolitics", "border", "globe")):
        return "geo_map_whatif"
    if any(k in low for k in ("ডিসিপ্লিন", "অভ্যাস", "ফোকাস", "প্রোটোকল", "discipline", "habit", "protocol", "dopamine")):
        return "protocol_discipline"
    if any(k in low for k in ("এআই", "জেমিনি", "ক্লড", "চ্যাটজিপিটি", "রোবট", "ai", "llm", "gemini", "claude", "openai", "chatgpt", "agent")):
        return "ai_tech"
    if genre == "news":
        return "editorial_news"
    if genre == "health":
        return "health_facts"
    return "ai_tech"


def _pick_scene_world_override(base_world: str, idx: int, total: int, narration: str, headline: str) -> str:
    """Introduce subtle visual-world variety on long reels without breaking brand coherence."""
    low = f"{headline} {narration}".lower()
    if idx == 0 or idx == total - 1:
        return base_world
    # Alternate a warm editorial 3D news card scene inside dark tech/cyber reels for contrast!
    if base_world in {"ai_tech", "cyber_security", "science_space"} and idx == total // 2:
        return "editorial_news"
    if base_world == "editorial_news" and any(k in low for k in ("সাইবার", "হ্যাকার", "পাসওয়ার্ড", "cyber", "hack")):
        return "cyber_security"
    if base_world == "editorial_news" and any(k in low for k in ("এআই", "মডেল", "ai", "robot")):
        return "ai_tech"
    return base_world


def direct_threejs_scenes(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str = "tech",
    language: str = "bn",
    *,
    category: str = "",
    studio_name: str = "PROJUKTI REELS",
    issue_no: int = 1,
    photo_cache_dir: Path | None = None,
    fetch_photos: bool = False,
    dynamic_art_mode: Literal["auto", "ollama", "gemini", "off"] = "off",
) -> dict[int, dict[str, Any]]:
    """Build deterministic Three.js 3D stage payloads for every scene in a script."""
    total = len(scenes)
    base_world = resolve_three_world_key(title, genre=genre, category=category)
    smart_cat_label = _resolve_smart_category_label(title, genre, language)

    # Hybrid Gemini <-> Ollama dynamic SVG 3D icons & composable props (keep_alive: 0 auto-unload!)
    dynamic_art_map: dict[int, dict[str, Any]] = {}
    if dynamic_art_mode != "off":
        try:
            dynamic_art_map = generate_dynamic_3d_art_for_script(
                scenes=scenes,
                title=title,
                genre=genre,
                base_world=base_world,
                world_presets=WORLD_PRESETS,
                mode=dynamic_art_mode,
            )
        except Exception:
            dynamic_art_map = {}

    plan: dict[int, dict[str, Any]] = {}
    used_photo_urls: set[str] = set()
    prev_layout = ""
    prev_cam = ""
    trans_cycle = ("dissolve", "smoothleft", "fadefast", "smoothup", "wiperight")

    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        dur = max(3.2, float(sc.get("duration_sec") or 6.0))
        head = re.sub(r"#\w+", "", str(sc.get("on_screen_headline") or title)).strip()
        sub = re.sub(r"#\w+", "", str(sc.get("on_screen_subtext") or "")).strip()
        narr = str(sc.get("narration_text") or "").strip()
        audio_p = Path(str(sc["audio_path"])) if sc.get("audio_path") else None
        word_events = _align_words_energy_aware(narr, audio_p, dur)

        world_key = _pick_scene_world_override(base_world, idx, total, narr, head)
        dyn_art = dynamic_art_map.get(order_no) or {}
        if dyn_art.get("world_key") in WORLD_PRESETS and idx not in (0, total - 1):
            world_key = str(dyn_art["world_key"])
        preset = dict(WORLD_PRESETS.get(world_key, WORLD_PRESETS["ai_tech"]))
        # Apply story-matched custom hex accents from Hybrid AI when present
        if dyn_art.get("accent"):
            preset["accent"] = str(dyn_art["accent"])
        if dyn_art.get("accent2"):
            preset["accent2"] = str(dyn_art["accent2"])

        # Choose non-repeating camera rig (prefer AI choreography when valid & non-repeating)
        cam_rig = CAMERA_RIGS[idx % len(CAMERA_RIGS)]
        ai_cam = str(dyn_art.get("camera_rig") or "")
        if idx == 0:
            cam_rig = "orbit_push"
        elif idx == total - 1:
            cam_rig = "hero_pullback"
        elif ai_cam in CAMERA_RIGS and ai_cam != prev_cam:
            cam_rig = ai_cam
        elif cam_rig == prev_cam:
            cam_rig = CAMERA_RIGS[(idx + 1) % len(CAMERA_RIGS)]
        prev_cam = cam_rig

        # Choose non-repeating text layout
        if idx == 0:
            layout = "hero_low"
        elif idx == total - 1:
            layout = "cta_outro"
        else:
            cand_pool = [ly for ly in TEXT_LAYOUTS if ly != prev_layout]
            if re.search(r"[\d০-৯]+%", f"{head} {narr}") and "stat_split" in cand_pool:
                layout = "stat_split"
            elif idx == total - 2 and total >= 5 and "steps_rail" in cand_pool:
                layout = "steps_rail"
            else:
                layout = cand_pool[idx % len(cand_pool)]
        prev_layout = layout

        hl_parts = _split_highlight_headline(head or title)
        stat = _extract_stat_token(head, sub, narr, order_no, language)
        points = _extract_concise_points(narr, head, sub, max_items=3)
        first_sent = (narr.split("।")[0] if "।" in narr else narr).strip(" .।,")
        sent_words = first_sent.split()
        if len(sent_words) <= 12:
            quote_line = first_sent
        elif "," in first_sent and 4 <= len(first_sent.split(",")[0].split()) <= 11:
            quote_line = first_sent.split(",")[0].strip()
        else:
            quote_line = " ".join(sent_words[:9]).rstrip(",") + "…"

        photo_uri = ""
        want_photo = bool(fetch_photos) and (
            True if not dyn_art else bool(dyn_art.get("use_photo_card") or world_key == "editorial_news")
        )
        if photo_cache_dir is not None and want_photo:
            photo_query = str(dyn_art.get("photo_query") or sc.get("visual_prompt") or head or title)
            photo_uri = fetch_editorial_photo_uri(
                photo_query,
                narr,
                photo_cache_dir,
                tag=f"t3d_s{order_no:02d}",
                used_urls=used_photo_urls,
            )

        lead_line = next(
            (p for p in points if p.strip().lower() != (head or "").strip().lower()),
            sub if (sub and sub.strip().lower() != (head or "").strip().lower()) else "",
        )

        # Beat timing for crisp audio-synced DOM entrances & whisper-soft SFX
        reveal_times = [0.22, 0.58, 1.35, 2.25]
        if word_events and len(word_events) >= 6:
            for k_i in range(3):
                ev_idx = min(len(word_events) - 1, int(round((k_i + 0.5) * len(word_events) / 3.2)))
                et = float(word_events[ev_idx].get("start") or reveal_times[k_i + 1])
                reveal_times[k_i + 1] = round(max(0.45, min(dur - 0.8, et)), 2)

        sub_cues = [
            {"at": 0.08, "t": 0.08, "sfx": preset["sfx"], "role": "world_enter"},
            {"at": reveal_times[1], "t": reveal_times[1], "sfx": "tick", "role": "headline"},
        ]
        if layout == "steps_rail":
            for b_i in range(min(3, len(points))):
                bt = reveal_times[min(b_i + 1, 3)]
                sub_cues.append({"at": bt, "t": bt, "sfx": "pop", "role": f"step_{b_i}"})

        badge_text = smart_cat_label or (preset["badge_bn"] if language == "bn" else preset["badge_en"])
        eyebrow = sub if (sub and len(sub.split()) <= 4 and sub != head) else badge_text
        progress_pct = int(round(((idx + 1) / max(1, total)) * 100))
        prev_pct = int(round((idx / max(1, total)) * 100))

        plan[order_no] = {
            "stage_mode": f"three_{world_key}",
            "world": world_key,
            "is_light": bool(preset["is_light"]),
            "palette": preset,
            "camera_rig": cam_rig,
            "layout": layout,
            "duration_sec": dur,
            "order_no": order_no,
            "order_label": _fmt_num(order_no, language),
            "total_scenes": total,
            "total_label": _fmt_num(total, language),
            "issue_label": f"#{issue_no}",
            "studio_name": studio_name.upper(),
            "category_label": badge_text,
            "eyebrow": eyebrow,
            "headline": head or title,
            "hl_lead": hl_parts["lead"],
            "hl_mark": hl_parts["mark"],
            "hl_tail": hl_parts["tail"],
            "lead_line": lead_line,
            "quote_line": quote_line,
            "stat": stat,
            "points": points,
            "bar_pct": 54 + ((order_no * 17 + idx * 9) % 38),
            "photo_uri": photo_uri,
            "cta_prompt": "কমেন্টে আপনার মতামত লিখুন" if language == "bn" else "Share your view in the comments",
            "cta_sub": "আরও ৩ডি ব্রিফ পেতে ফলো করুন" if language == "bn" else "Follow for daily 3D briefings",
            "progress_pct": progress_pct,
            "prev_progress_pct": prev_pct,
            "reveal_times": reveal_times,
            "accent_hex": preset["accent"],
            "visual_pack": "keynote_editorial" if preset["is_light"] else "dev_blueprint",
            "transition_fx": trans_cycle[idx % len(trans_cycle)],
            "sub_cues": sub_cues,
            "seed": (issue_no * 31 + order_no * 17) % 997,
            "hero_svg": str(dyn_art.get("hero_svg") or ""),
            "hero_icon": dyn_art.get("hero_icon") or {},
            "dynamic_props": dyn_art.get("props") or [],
            "art_provider": str(dyn_art.get("source_provider") or "procedural"),
        }
    return plan
