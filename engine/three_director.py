"""Category-aware Three.js 3D Scene Director for Projukti Reels.

Builds deterministic 3D world specs (palette, hero geometry, shader mood, camera
choreography, real floating photo texture, synced audio beat cues, and crisp minimal
Bangla/English overlay text) across all 9 content categories.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from engine.beatlock import extract_vocal_beats, snap_times_to_beats
from engine.captions import _align_words_energy_aware
from engine.dynamic_3d_assets import generate_dynamic_3d_art_for_script
from engine.vox_director import (
    BN_DIGITS,
    _extract_concise_points,
    _extract_stat_token,
    _split_highlight_headline,
    fetch_editorial_photo_uri,
    fetch_editorial_video_clip,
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
    "education_desk": {
        "world": "education_desk",
        "bg_a": "#F2F7F4",
        "bg_b": "#DDEBE3",
        "bg_c": "#FFFDF8",
        "accent": "#047857",
        "accent2": "#F59E0B",
        "text_color": "#0F241D",
        "muted_color": "#2E5447",
        "is_light": True,
        "sfx": "page_flip",
        "badge_bn": "শিক্ষা ডেস্ক",
        "badge_en": "EDUCATION DESK",
        "exposure": 1.02,
    },
    "fact_check_alert": {
        "world": "fact_check_alert",
        "bg_a": "#FFF5F5",
        "bg_b": "#FCE4E4",
        "bg_c": "#FFFFFF",
        "accent": "#DC2626",
        "accent2": "#0F172A",
        "text_color": "#180A0C",
        "muted_color": "#64242A",
        "is_light": True,
        "sfx": "boom",
        "badge_bn": "ফ্যাক্ট চেক",
        "badge_en": "FACT CHECK",
        "exposure": 1.02,
    },
    "finance_business": {
        "world": "finance_business",
        "bg_a": "#071713",
        "bg_b": "#0E2921",
        "bg_c": "#164234",
        "accent": "#F59E0B",
        "accent2": "#10B981",
        "text_color": "#F8FAFC",
        "muted_color": "#A7F3D0",
        "is_light": False,
        "sfx": "click",
        "badge_bn": "অর্থনীতি ও বাজার",
        "badge_en": "FINANCE DESK",
        "exposure": 1.16,
    },
}

# Category-mapped & issue-rotated visual template style packs (distinct text, badge, floor, caption & layout!)
STYLE_PACKS: dict[str, dict[str, Any]] = {
    "editorial_marker": {
        "name": "editorial_marker",
        "headline_style": "marker_highlight",
        "backdrop_style": "editorial_grid",
        "badge_style": "stamp_solid",
        "layout_cycle": ("hero_low", "editorial_top", "hero_low", "quote_float"),
        "caption_accent": "#FFE033",
        "caption_text_on_active": "#141414",
        "caption_pill_bg": "rgba(18, 16, 14, 0.92)",
    },
    "cyber_hud": {
        "name": "cyber_hud",
        "headline_style": "neon_glow_accent",
        "backdrop_style": "radar_rings",
        "badge_style": "bracket_hud",
        "layout_cycle": ("hero_low", "editorial_top", "stat_split", "hero_low"),
        "caption_accent": "#22D3EE",
        "caption_text_on_active": "#06101C",
        "caption_pill_bg": "rgba(6, 14, 28, 0.88)",
    },
    "factcheck_stamp": {
        "name": "factcheck_stamp",
        "headline_style": "stamp_box",
        "backdrop_style": "dot_matrix",
        "badge_style": "ribbon_cut",
        "layout_cycle": ("hero_low", "editorial_top", "quote_float", "hero_low"),
        "caption_accent": "#EF4444",
        "caption_text_on_active": "#FFFFFF",
        "caption_pill_bg": "rgba(22, 9, 12, 0.92)",
    },
    "academic_clean": {
        "name": "academic_clean",
        "headline_style": "underline_ribbon",
        "backdrop_style": "clean_paper",
        "badge_style": "chip_outline",
        "layout_cycle": ("hero_low", "editorial_top", "hero_low", "quote_float"),
        "caption_accent": "#10B981",
        "caption_text_on_active": "#06211A",
        "caption_pill_bg": "rgba(8, 24, 20, 0.90)",
    },
    "sports_poster": {
        "name": "sports_poster",
        "headline_style": "kinetic_outline",
        "backdrop_style": "horizon_glow",
        "badge_style": "ribbon_cut",
        "layout_cycle": ("hero_low", "stat_split", "hero_low", "editorial_top"),
        "caption_accent": "#FACC15",
        "caption_text_on_active": "#141414",
        "caption_pill_bg": "rgba(10, 22, 16, 0.92)",
    },
    "executive_split": {
        "name": "executive_split",
        "headline_style": "editorial_split",
        "backdrop_style": "blueprint_cross",
        "badge_style": "pill_glass",
        "layout_cycle": ("hero_low", "editorial_top", "stat_split", "quote_float"),
        "caption_accent": "#F59E0B",
        "caption_text_on_active": "#111111",
        "caption_pill_bg": "rgba(10, 18, 16, 0.92)",
    },
}

WORLD_STYLE_MAP: dict[str, tuple[str, ...]] = {
    "fact_check_alert": ("factcheck_stamp", "editorial_marker"),
    "education_desk": ("academic_clean", "executive_split"),
    "cyber_security": ("cyber_hud", "factcheck_stamp"),
    "ai_tech": ("cyber_hud", "executive_split"),
    "coding_diy": ("executive_split", "cyber_hud"),
    "science_space": ("sports_poster", "cyber_hud"),
    "finance_business": ("executive_split", "editorial_marker"),
    "health_facts": ("academic_clean", "editorial_marker"),
    "sports_viral": ("sports_poster", "editorial_marker"),
    "geo_map_whatif": ("executive_split", "sports_poster"),
    "protocol_discipline": ("executive_split", "academic_clean"),
    "editorial_news": ("editorial_marker", "factcheck_stamp"),
}


def resolve_style_pack(world_key: str, issue_no: int = 1) -> dict[str, Any]:
    """Select a category-authentic style pack rotated across consecutive reels so no two look alike."""
    from engine.auto_world_registry import load_dynamic_worlds

    options = WORLD_STYLE_MAP.get(world_key)
    if options:
        pick = options[(max(1, int(issue_no)) - 1) % len(options)]
        return dict(STYLE_PACKS[pick])
    dyn = load_dynamic_worlds().get(world_key)
    if dyn and isinstance(dyn.get("style_pack"), dict):
        return dict(dyn["style_pack"])
    fallback_keys = tuple(STYLE_PACKS.keys())
    return dict(STYLE_PACKS[fallback_keys[(max(1, int(issue_no)) - 1) % len(fallback_keys)]])

CAMERA_RIGS: tuple[str, ...] = (
    "orbit_push",
    "crane_reveal",
    "iso_sweep",
    "dolly_side",
    "spiral_rise",
    "hero_pullback",
)

# Subtle layout modes for HTML5 typography over the 3D/live canvas
TEXT_LAYOUTS: tuple[str, ...] = (
    "hero_low",
    "editorial_top",
    "stat_split",
    "quote_float",
    "steps_rail",
)

# 6 genuinely distinct Adobe Premiere Pro / Kurzgesagt visual archetypes (never repeat consecutively!)
VISUAL_MODES: tuple[str, ...] = (
    "cinema_live_bleed",
    "doc_vector_stage",
    "split_editorial",
    "threejs_hero_world",
    "data_spotlight",
    "kinetic_quote",
)

PREMIERE_TRANSITIONS: tuple[str, ...] = (
    "smoothleft",
    "dissolve",
    "smoothup",
    "circleopen",
    "wiperight",
    "smoothright",
    "fadeblack",
    "radial",
)


def _fmt_num(val: int, language: str) -> str:
    s = f"{val:02d}"
    return s.translate(BN_DIGITS) if language == "bn" else s


def _trim_word_safe(text: str, max_chars: int = 16) -> str:
    """Trim Bangla/English 3D card labels strictly on whole-word boundaries (NEVER cut a word in half!)."""
    clean = " ".join(str(text or "").strip(".,!।?;:'\"()[]").split())
    if not clean:
        return ""
    if len(clean) <= max_chars:
        return clean
    words = clean.split()
    out: list[str] = []
    cur = 0
    for w in words:
        add = len(w) + (1 if out else 0)
        if out and cur + add > max_chars:
            break
        out.append(w)
        cur += add
    return " ".join(out) if out else words[0]


def _match_builtin_world_key(title: str, genre: str = "tech") -> str | None:
    """Match title/genre against the 12 core built-in worlds without falling back to a default."""
    low = f"{title} {genre}".lower()
    # Fact-check / fake-notice / rumor beats stale cyber_security DB tags when there's no hacking/malware!
    if any(k in low for k in ("ভুয়া বিজ্ঞপ্তি", "ভুয়া বিজ্ঞপ্তি", "ভুয়া নোটিশ", "ভুয়া নোটিশ", "মিথ্যা বিজ্ঞপ্তি", "গুজব", "ফ্যাক্ট চেক", "fake notice", "fake news", "fact check", "hoax", "rumor")) and not any(k in low for k in ("হ্যাকার", "হ্যাকিং", "ম্যালওয়্যার", "ফিশিং", "ransomware", "malware", "hacker")):
        return "fact_check_alert"
    if any(k in low for k in ("শিক্ষক", "শিক্ষা মন্ত্রণাল", "বিদ্যালয়", "বিদ্যালয়", "বিশ্ববিদ্যালয়", "বিশ্ববিদ্যালয়", "পরীক্ষা", "ভর্তি", "কলেজ", "বৃত্তি", "পাঠ্যবই", "education", "teacher", "school", "university", "exam", "admission", "ministry of education")):
        return "education_desk"
    if any(k in low for k in ("সাইবার", "হ্যাকার", "হ্যাকিং", "হ্যাক", "হামলা", "তথ্য ফাঁস", "পাসওয়ার্ড", "পাসওয়ার্ড", "প্রতারণা", "জালিয়াতি", "জালিয়াতি", "ফিশিং", "স্ক্যাম", "cyber", "hack", "breach", "scam", "backdoor", "phishing", "malware")):
        return "cyber_security"
    if any(k in low for k in ("ব্যাংক", "অর্থনীতি", "শেয়ার বাজার", "শেয়ার বাজার", "টাকা", "ডলার", "বাজেট", "ব্যবসা", "বিনিয়োগ", "বিনিয়োগ", "মুদ্রাস্ফীতি", "finance", "economy", "stock", "bank", "inflation", "market", "business", "salary")):
        return "finance_business"
    if any(k in low for k in ("নাসা", "মহাকাশ", "মহাবিশ্ব", "জেমস ওয়েব", "জেমস ওয়েব", "টেলিস্কোপ", "স্পেসএক্স", "গ্যালাক্সি", "নক্ষত্র", "গ্রহ", "তারা", "nasa", "space", "webb", "telescope", "galaxy", "nebula", "roman", "quantum", "fusion", "mars", "rocket")):
        return "science_space"
    if any(k in low for k in ("ক্রিকেট", "ফুটবল", "ম্যাচ", "গোল", "উইকেট", "খেলা", "sports", "cricket", "football", "fifa")):
        return "sports_viral"
    if any(k in low for k in ("ভিটামিন", "পুষ্টি", "স্বাস্থ্য", "খাবার", "প্রোটিন", "ডায়েট", "health", "vitamin", "nutrition", "food")):
        return "health_facts"
    if any(k in low for k in ("esp32", "arduino", "python", "rust", "কোডিং", "সার্কিট", "চিপ", "পিসিবি", "github", "coding", "hardware")):
        return "coding_diy"
    if any(k in low for k in ("মানচিত্র", "সীমান্ত", "যুদ্ধ", "ভৌগোলিক", "map", "what if", "geopolitics", "border", "globe")):
        return "geo_map_whatif"
    if any(k in low for k in ("ডিসিপ্লিন", "অভ্যাস", "ফোকাস", "প্রোটোকল", "ব্যায়াম", "discipline", "habit", "protocol", "dopamine", "workout")):
        return "protocol_discipline"
    if any(k in low for k in ("এআই", "জেমিনি", "ক্লড", "চ্যাটজিপিটি", "ডিপসিক", "রোবট", "deepseek", "ai", "llm", "gemini", "claude", "openai", "chatgpt", "agent")):
        return "ai_tech"
    return None


def _get_world_preset(world_key: str) -> dict[str, Any]:
    if world_key in WORLD_PRESETS:
        return WORLD_PRESETS[world_key]
    from engine.auto_world_registry import load_dynamic_worlds

    dyn = load_dynamic_worlds().get(world_key)
    if dyn:
        return dyn
    return WORLD_PRESETS["ai_tech"]


def resolve_three_world_key(
    title: str,
    genre: str = "tech",
    category: str = "",
    *,
    auto_create: bool = False,
    mode: Literal["auto", "ollama", "gemini", "off"] = "auto",
) -> str:
    """Choose the best matching visual world (built-in -> saved dynamic -> optional auto-create)."""
    hit = _match_builtin_world_key(title, genre=genre)
    if hit is not None:
        return hit

    from engine.auto_world_registry import get_or_create_dynamic_world, match_saved_dynamic_world

    dyn_hit = match_saved_dynamic_world(title, genre=genre, category=category)
    if dyn_hit is not None:
        return dyn_hit[0]

    cat = str(category or "").strip().lower()
    if cat in WORLD_PRESETS:
        return cat

    if auto_create:
        slug, _ = get_or_create_dynamic_world(
            title=title,
            genre=genre,
            category=category,
            existing_keys=set(WORLD_PRESETS.keys()),
            mode=mode,
        )
        return slug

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
    """Build deterministic dynamic cinema + 3D + vector stage payloads for every scene in a script."""
    total = len(scenes)
    base_world = resolve_three_world_key(
        title,
        genre=genre,
        category=category,
        auto_create=True,
        mode=dynamic_art_mode,
    )
    base_preset = _get_world_preset(base_world)
    style_pack = resolve_style_pack(base_world, issue_no=issue_no)
    smart_cat_label = base_preset["badge_bn"] if language == "bn" else base_preset["badge_en"]

    # Hybrid Gemini <-> Ollama dynamic SVG 3D icons & composable props (keep_alive: 0 auto-unload!)
    dynamic_art_map: dict[int, dict[str, Any]] = {}
    live_story_map: dict[int, Any] = {}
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
    try:
        from engine.live_3d_storyboard import build_live_3d_storyboards

        live_story_map = build_live_3d_storyboards(
            scenes=scenes,
            title=title,
            language=language,
            mode=dynamic_art_mode,
        )
    except Exception:
        live_story_map = {}

    plan: dict[int, dict[str, Any]] = {}
    used_photo_urls: set[str] = set()
    used_video_urls: set[str] = set()
    used_archs: set[str] = set()
    prev_cam = ""
    prev_trans = ""
    prev_arch = ""
    prev_tone = ""
    video_cache_dir = (photo_cache_dir.parent / "three_videos") if photo_cache_dir is not None else None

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
        preset = dict(_get_world_preset(world_key))
        if dyn_art.get("accent"):
            preset["accent"] = str(dyn_art["accent"])
        if dyn_art.get("accent2"):
            preset["accent2"] = str(dyn_art["accent2"])

        stat = _extract_stat_token(head, sub, narr, order_no, language)

        # Always render bespoke, live, photoreal Three.js 3D SVG worlds (zero random dark stock clips!)
        visual_mode = "threejs_hero_world"

        # Choose non-repeating camera rig
        cam_rig = CAMERA_RIGS[idx % len(CAMERA_RIGS)]
        ai_cam = str(dyn_art.get("camera_rig") or "")
        if idx == 0:
            cam_rig = "orbit_push"
        elif idx == total - 1:
            cam_rig = "hero_pullback" if prev_cam != "hero_pullback" else "spiral_rise"
        elif ai_cam in CAMERA_RIGS and ai_cam != prev_cam:
            cam_rig = ai_cam
        elif cam_rig == prev_cam:
            cam_rig = CAMERA_RIGS[(idx + 1) % len(CAMERA_RIGS)]
        prev_cam = cam_rig

        # Rotate typography layouts dynamically from the category style pack (no more hero_low everywhere!)
        layout_cycle = style_pack.get("layout_cycle") or ("hero_low", "editorial_top", "hero_low", "quote_float")
        if idx == 0:
            layout = "hero_low"
        elif idx == total - 1:
            layout = "cta_outro"
        else:
            cand_layout = str(layout_cycle[idx % len(layout_cycle)])
            # Only use stat_split when a literal digit/$/% exists in this scene
            if cand_layout == "stat_split" and not re.search(r"[\d০-৯$%]", f"{head} {sub} {narr}"):
                cand_layout = "editorial_top" if (idx % 2 == 1) else "hero_low"
            layout = cand_layout

        # Non-repeating Premiere Pro xfade transition
        trans_cand = [tr for tr in PREMIERE_TRANSITIONS if tr != prev_trans]
        transition_fx = trans_cand[(idx + issue_no) % len(trans_cand)]
        prev_trans = transition_fx

        hl_parts = _split_highlight_headline(head or title)
        points = _extract_concise_points(narr, head, sub, max_items=3)
        first_sent = (narr.split("।")[0] if "।" in narr else narr).strip(" .।,")
        sent_words = first_sent.split()
        if len(sent_words) <= 11:
            quote_line = first_sent
        elif "," in first_sent and 4 <= len(first_sent.split(",")[0].split()) <= 10:
            quote_line = first_sent.split(",")[0].strip()
        else:
            quote_line = " ".join(sent_words[:9]).rstrip(",") + "…"

        # Fetch REAL HD live video clip for cinema/vector/split/quote/outro scenes (+ crisp photo fallback!)
        photo_query = str(dyn_art.get("photo_query") or sc.get("visual_prompt") or head or title)
        bg_video_path = ""
        photo_uri = ""
        if fetch_photos and video_cache_dir is not None and visual_mode != "threejs_hero_world":
            vp = fetch_editorial_video_clip(
                photo_query,
                narr,
                video_cache_dir,
                tag=f"live_s{order_no:02d}",
                used_urls=used_video_urls,
            )
            if vp is not None and vp.exists():
                bg_video_path = str(vp)
        if photo_cache_dir is not None and fetch_photos and visual_mode != "threejs_hero_world" and (
            not bg_video_path or visual_mode in {"doc_vector_stage", "split_editorial"}
        ):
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

        # Rich semantic/bespoke 512x512 SVG illustration matching EXACT visual_prompt + narration!
        from engine.semantic_svg import build_semantic_svg_for_prompt

        sem_concept_fb, sem_svg_fb = build_semantic_svg_for_prompt(
            visual_prompt=str(sc.get("visual_prompt") or ""),
            narration_text=narr,
            headline=head,
            accent=preset["accent"],
            accent2=preset["accent2"],
            is_light=bool(preset["is_light"]),
        )
        rich_svg = str(dyn_art.get("rich_svg") or "").strip() or sem_svg_fb
        semantic_concept = str(dyn_art.get("semantic_concept") or sem_concept_fb)
        svg_source = str(dyn_art.get("svg_source") or "semantic_svg")

        reveal_times = [0.22, 0.58, 1.35, 2.25]
        if word_events and len(word_events) >= 6:
            for k_i in range(3):
                ev_idx = min(len(word_events) - 1, int(round((k_i + 0.5) * len(word_events) / 3.2)))
                et = float(word_events[ev_idx].get("start") or reveal_times[k_i + 1])
                reveal_times[k_i + 1] = round(max(0.45, min(dur - 0.8, et)), 2)

        # STFT spectral-flux beat-lock (inspired by gemini-beatlock): snap reveals to real voice punches!
        vocal_beats = extract_vocal_beats(audio_p, duration_sec=dur, max_beats=6)
        if vocal_beats:
            reveal_times = snap_times_to_beats(reveal_times, vocal_beats, tolerance_sec=0.26)

        sub_cues = [
            {"at": 0.08, "t": 0.08, "sfx": preset["sfx"], "role": "world_enter"},
            {"at": reveal_times[1], "t": reveal_times[1], "sfx": "tick", "role": "headline"},
        ]
        if layout == "steps_rail":
            for b_i in range(min(3, len(points))):
                bt = reveal_times[min(b_i + 1, 3)]
                sub_cues.append({"at": bt, "t": bt, "sfx": "pop", "role": f"step_{b_i}"})

        # Sanitize stray intra-word commas (e.g. `মন্ত্রণাল,য` -> `মন্ত্রণালয়`)
        sub = re.sub(r"([\u0980-\u09FF]),([\u0980-\u09FF])", r"\1\2", sub)
        badge_text = smart_cat_label if world_key == base_world else (preset["badge_bn"] if language == "bn" else preset["badge_en"])
        eyebrow = sub if (sub and len(sub.split()) <= 5 and sub != head) else ""
        if not eyebrow and idx == 0:
            eyebrow = badge_text
        progress_pct = int(round(((idx + 1) / max(1, total)) * 100))
        prev_pct = int(round((idx / max(1, total)) * 100))

        # STRICT SEMANTIC ARCHETYPE ROUTING:
        # NEVER force a random recycled 9:41 phone, ISO dials, or red REC button when the voice is talking about something else!
        vis_low = str(sc.get("visual_prompt") or "").lower()
        match_txt = f"{vis_low} {head} {sub} {narr}".lower()

        def _has_any(kws: tuple[str, ...], text: str = match_txt) -> bool:
            for k in kws:
                if k.isascii() and len(k) <= 4:
                    if re.search(rf"\b{re.escape(k)}\b", text):
                        return True
                elif k in text:
                    return True
            return False

        # Only allow specialized built-in 3D templates when the scene LITERALLY describes that object
        if _has_any(("balance scale", "split scale", "comparing", "তুলনা", "বনাম", "vs")) and not _has_any(("zero dollar", "$0", "comment bubble", "python terminal", "dual monitor", "digital eye")):
            scene_archetype = "balance_scale_compare"
        elif _has_any(("waveform", "voice scan", "অডিও ওয়েভ", "ভয়েস স্ক্যান")):
            scene_archetype = "ui_waveform_card"
        elif _has_any(("video editing timeline", "timeline block", "টাইমলাইন এডিট")):
            scene_archetype = "timeline_blocks"
        elif _has_any(("record button", "rec button", "filming camera", "ক্যামেরা রেকর্ড", "রেকর্ডিং")):
            scene_archetype = "rec_button_hook"
        elif _has_any(("camera dial", "iso dial", "shutter speed", "ডায়াল")):
            scene_archetype = "dials_control"
        elif _has_any(("bar chart", "ascending bar", "ranking bar", "বার চার্ট", "র‍্যাংক")) and not _has_any(("zero dollar", "$0", "জিরো এপিআই ফি", "শূন্য ডলার")):
            scene_archetype = "prism_bars_3d"
        elif _has_any(("smartphone", "iphone", "android phone", "স্মার্টফোন", "মোবাইল অ্যাপ")) and not _has_any(("digital eye", "comment bubble", "dual monitor", "news feed", "zero dollar", "vault")):
            scene_archetype = "showcase_phone_3d"
        elif _has_any(("rocket", "রকেট")) and not _has_any(("eye", "vault", "comment")):
            scene_archetype = "glb_showcase_3d"
        elif _has_any(("telescope", "টেলিস্কোপ", "james webb")):
            scene_archetype = "glb_showcase_3d"
        elif _has_any(("trophy", "ট্রফি", "champion")):
            scene_archetype = "glb_showcase_3d"
        else:
            # DEFAULT: bespoke 512x512 scene SVG (Gemini-drawn or semantic object library!) inside a 3D glass/bevel studio plaque!
            # Guarantees 100% exact Voice = Visual alignment on EVERY single scene!
            scene_archetype = "custom_svg_3d"

        # Avoid duplicate recycled non-custom archetype consecutively
        if scene_archetype != "custom_svg_3d" and scene_archetype == prev_arch:
            scene_archetype = "custom_svg_3d"
        used_archs.add(scene_archetype)
        prev_arch = scene_archetype

        # Signature reference-reel rhythm: alternate warm Golden Mustard (#F4B400) <-> Obsidian (#121214)!
        ai_tone = str(dyn_art.get("studio_tone") or "")
        if ai_tone in {"mustard", "obsidian"} and idx > 0 and ai_tone != prev_tone:
            studio_tone = ai_tone
        else:
            studio_tone = "mustard" if (idx % 2 == 0) else "obsidian"
        prev_tone = studio_tone

        # Derive exact story-matched whole-word labels for 3D cubes/dials/tiles/scale (NEVER cut words mid-character!)
        raw_labels = [_trim_word_safe(x, 16) for x in (dyn_art.get("card_labels") or []) if _trim_word_safe(x, 16)]
        # Prefer crisp comma-separated keywords authored in on_screen_subtext when available
        if len(raw_labels) < 4 and "," in sub:
            seen_w = {x.lower() for x in raw_labels}
            for seg in sub.split(","):
                kw = _trim_word_safe(seg, 16)
                if kw and kw.lower() not in seen_w and len(raw_labels) < 4:
                    raw_labels.append(kw)
                    seen_w.add(kw.lower())
        if len(raw_labels) < 4:
            # Extract clean distinctive content words from the actual scene points/headline/narration
            src_words = [
                w.strip(".,!।?;:'\"()[]")
                for w in f"{head} {' '.join(points)}".split()
                if len(w.strip(".,!।?;:'\"()[]")) >= 3
            ]
            seen_w = {x.lower() for x in raw_labels}
            for w in src_words:
                kw = _trim_word_safe(w, 16)
                if kw and kw.lower() not in seen_w and len(raw_labels) < 4:
                    raw_labels.append(kw)
                    seen_w.add(kw.lower())
        while len(raw_labels) < 4:
            raw_labels.append(f"0{len(raw_labels) + 1}")
        card_labels = [_trim_word_safe(x, 16) for x in raw_labels[:4]]
        compare_left = _trim_word_safe(str(dyn_art.get("compare_left") or card_labels[0]), 14)
        compare_right = _trim_word_safe(str(dyn_art.get("compare_right") or card_labels[1]), 14)
        hero_keyword = _trim_word_safe(str(dyn_art.get("hero_keyword") or hl_parts["mark"] or ""), 18)

        # Per-topic signature Light Studio <-> Dark Spotlight themes (never the same style on every video!)
        TOPIC_THEMES: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
            "ai_tech": (
                {"bg_a": "#EDF4FF", "bg_b": "#DCE8FF", "bg_c": "#FFFFFF", "text_color": "#0F172A", "muted_color": "#334155", "accent": "#2563EB", "accent2": "#06B6D4", "is_light": True, "exposure": 1.02},
                {"bg_a": "#0C1426", "bg_b": "#121E38", "bg_c": "#1D325E", "text_color": "#F8FAFC", "muted_color": "#CBD5E1", "accent": "#22D3EE", "accent2": "#6366F1", "is_light": False, "exposure": 1.18},
            ),
            "coding_diy": (
                {"bg_a": "#E6F6F0", "bg_b": "#D0ECE2", "bg_c": "#F4FCF9", "text_color": "#0B1F1C", "muted_color": "#1F4B43", "accent": "#059669", "accent2": "#0F172A", "is_light": True, "exposure": 1.02},
                {"bg_a": "#0B171A", "bg_b": "#12262B", "bg_c": "#193A40", "text_color": "#F8FAFC", "muted_color": "#A7F3D0", "accent": "#10B981", "accent2": "#F59E0B", "is_light": False, "exposure": 1.18},
            ),
            "cyber_security": (
                {"bg_a": "#F8EFEA", "bg_b": "#F0DDD4", "bg_c": "#FFF8F5", "text_color": "#1A0B0E", "muted_color": "#5C2A32", "accent": "#E11D48", "accent2": "#18181B", "is_light": True, "exposure": 1.02},
                {"bg_a": "#160A0D", "bg_b": "#241016", "bg_c": "#381620", "text_color": "#FFFFFF", "muted_color": "#FECDD3", "accent": "#F43F5E", "accent2": "#FBBF24", "is_light": False, "exposure": 1.18},
            ),
            "science_space": (
                {"bg_a": "#F1F0FA", "bg_b": "#E2DEF5", "bg_c": "#FFFFFF", "text_color": "#14102E", "muted_color": "#3C3566", "accent": "#7C3AED", "accent2": "#F59E0B", "is_light": True, "exposure": 1.02},
                {"bg_a": "#0B0E24", "bg_b": "#141A3D", "bg_c": "#232B60", "text_color": "#F8FAFC", "muted_color": "#DDD6FE", "accent": "#FBBF24", "accent2": "#8B5CF6", "is_light": False, "exposure": 1.18},
            ),
            "health_facts": (
                {"bg_a": "#F4F8F2", "bg_b": "#E1EFE0", "bg_c": "#FFFFFF", "text_color": "#0F241D", "muted_color": "#2E5447", "accent": "#0D9488", "accent2": "#EA580C", "is_light": True, "exposure": 1.02},
                {"bg_a": "#0F201B", "bg_b": "#163028", "bg_c": "#1F4438", "text_color": "#F8FAFC", "muted_color": "#CCFBF1", "accent": "#2DD4BF", "accent2": "#FB923C", "is_light": False, "exposure": 1.16},
            ),
            "sports_viral": (
                {"bg_a": "#F6BA00", "bg_b": "#F4B400", "bg_c": "#FFCF2E", "text_color": "#141414", "muted_color": "#3A2C00", "accent": "#D92B2B", "accent2": "#141414", "is_light": True, "exposure": 1.02},
                {"bg_a": "#0A1A13", "bg_b": "#11291F", "bg_c": "#1A3E2F", "text_color": "#FFFFFF", "muted_color": "#BBF7D0", "accent": "#FACC15", "accent2": "#22C55E", "is_light": False, "exposure": 1.18},
            ),
            "geo_map_whatif": (
                {"bg_a": "#EAF4FC", "bg_b": "#D3E8F8", "bg_c": "#FFFFFF", "text_color": "#081C30", "muted_color": "#23496E", "accent": "#0284C7", "accent2": "#EAB308", "is_light": True, "exposure": 1.02},
                {"bg_a": "#07162A", "bg_b": "#0E2544", "bg_c": "#163A66", "text_color": "#F8FAFC", "muted_color": "#BAE6FD", "accent": "#38BDF8", "accent2": "#FACC15", "is_light": False, "exposure": 1.18},
            ),
            "protocol_discipline": (
                {"bg_a": "#F4EFE6", "bg_b": "#E8DFCF", "bg_c": "#FFFBF4", "text_color": "#141414", "muted_color": "#4A4338", "accent": "#D97706", "accent2": "#141414", "is_light": True, "exposure": 1.02},
                {"bg_a": "#131317", "bg_b": "#1C1C22", "bg_c": "#282832", "text_color": "#FAFAFA", "muted_color": "#D4D4D8", "accent": "#F59E0B", "accent2": "#E52525", "is_light": False, "exposure": 1.18},
            ),
            "editorial_news": (
                {"bg_a": "#F6BA00", "bg_b": "#F4B400", "bg_c": "#FFCF2E", "text_color": "#141414", "muted_color": "#3A2C00", "accent": "#D92B2B", "accent2": "#141414", "is_light": True, "exposure": 1.02},
                {"bg_a": "#131317", "bg_b": "#1A1A21", "bg_c": "#262630", "text_color": "#FAFAFA", "muted_color": "#D4D4D8", "accent": "#F4B400", "accent2": "#E52525", "is_light": False, "exposure": 1.18},
            ),
            "education_desk": (
                {"bg_a": "#F2F7F4", "bg_b": "#DDEBE3", "bg_c": "#FFFFFF", "text_color": "#0F241D", "muted_color": "#2E5447", "accent": "#047857", "accent2": "#F59E0B", "is_light": True, "exposure": 1.02},
                {"bg_a": "#0B1F1A", "bg_b": "#123229", "bg_c": "#1B473B", "text_color": "#F8FAFC", "muted_color": "#A7F3D0", "accent": "#34D399", "accent2": "#FBBF24", "is_light": False, "exposure": 1.16},
            ),
            "fact_check_alert": (
                {"bg_a": "#FFF5F5", "bg_b": "#FDE2E2", "bg_c": "#FFFFFF", "text_color": "#1A0A0D", "muted_color": "#64242A", "accent": "#DC2626", "accent2": "#0F172A", "is_light": True, "exposure": 1.02},
                {"bg_a": "#170A0D", "bg_b": "#281116", "bg_c": "#3D1820", "text_color": "#FFFFFF", "muted_color": "#FECACA", "accent": "#EF4444", "accent2": "#FACC15", "is_light": False, "exposure": 1.18},
            ),
            "finance_business": (
                {"bg_a": "#F9F6EE", "bg_b": "#EDE5D2", "bg_c": "#FFFFFF", "text_color": "#121C18", "muted_color": "#384F45", "accent": "#B45309", "accent2": "#047857", "is_light": True, "exposure": 1.02},
                {"bg_a": "#071713", "bg_b": "#0E2921", "bg_c": "#164234", "text_color": "#F8FAFC", "muted_color": "#A7F3D0", "accent": "#F59E0B", "accent2": "#10B981", "is_light": False, "exposure": 1.16},
            ),
        }
        # Finalized unique hue palette per reel (rotates by issue_no so consecutive reels NEVER share colors!)
        EXTRA_ACCENT_ROTATION: tuple[tuple[str, str, str, str], ...] = (
            ("#F59E0B", "#EF4444", "#0F172A", "#FEF3C7"),  # Amber / Crimson
            ("#10B981", "#06B6D4", "#0B1D1B", "#ECFDF5"),  # Emerald / Cyan
            ("#8B5CF6", "#EC4899", "#180E2B", "#F5F3FF"),  # Violet / Magenta
            ("#0EA5E9", "#FACC15", "#091A2E", "#F0F9FF"),  # Sky / Gold
            ("#F43F5E", "#FB923C", "#240B14", "#FFF1F2"),  # Rose / Coral
            ("#22C55E", "#3B82F6", "#0B1F16", "#F0FDF4"),  # Mint / Cobalt
        )
        light_pal, dark_pal = TOPIC_THEMES.get(base_world, (
            {
                "bg_a": base_preset.get("bg_a", "#F4EFE6") if base_preset.get("is_light") else "#F4EFE6",
                "bg_b": base_preset.get("bg_b", "#E8E1D3") if base_preset.get("is_light") else "#E8E1D3",
                "bg_c": base_preset.get("bg_c", "#FFFFFF") if base_preset.get("is_light") else "#FFFFFF",
                "text_color": "#151412", "muted_color": "#475569",
                "accent": base_preset.get("accent", "#0F766E"), "accent2": base_preset.get("accent2", "#D97706"),
                "is_light": True, "exposure": 1.02,
            },
            {
                "bg_a": base_preset.get("bg_a", "#0C1426") if not base_preset.get("is_light") else "#0E1729",
                "bg_b": base_preset.get("bg_b", "#162444") if not base_preset.get("is_light") else "#182542",
                "bg_c": base_preset.get("bg_c", "#23365E") if not base_preset.get("is_light") else "#263B66",
                "text_color": "#F8FAFC", "muted_color": "#CBD5E1",
                "accent": base_preset.get("accent", "#38BDF8"), "accent2": base_preset.get("accent2", "#FACC15"),
                "is_light": False, "exposure": 1.18,
            },
        ))
        rot_acc, rot_acc2, rot_dark, rot_light = EXTRA_ACCENT_ROTATION[(issue_no + (0 if idx < 2 else 1)) % len(EXTRA_ACCENT_ROTATION)]
        chosen_pal = dict(light_pal if studio_tone == "mustard" else dark_pal)
        if issue_no % 2 == 1 and base_world in TOPIC_THEMES:
            chosen_pal["accent"] = rot_acc
            chosen_pal["accent2"] = rot_acc2
            if studio_tone == "mustard":
                chosen_pal["bg_a"] = rot_light
                chosen_pal["bg_b"] = rot_light
            else:
                chosen_pal["bg_a"] = rot_dark
                chosen_pal["bg_b"] = rot_dark
        preset.update(chosen_pal)

        # Keep hero_low & editorial_top ultra-clean: NEVER duplicate the bottom caption sentence or collide with 3D chips!
        clean_lead = "" if (not lead_line or lead_line.strip().lower() == eyebrow.strip().lower()) else lead_line
        if layout in {"hero_low", "editorial_top"}:
            clean_lead = ""

        # Resolve real binary .glb 3D hero asset from assets/models_3d/ (built via three-live-cli)
        from engine.glb_library import match_glb_asset_for_scene, resolve_glb_asset_path

        glb_asset = str(dyn_art.get("glb_asset") or "").strip()
        if not glb_asset or resolve_glb_asset_path(glb_asset) is None:
            glb_asset = match_glb_asset_for_scene(f"{sc.get('visual_prompt') or ''} {title} {head} {narr}", world_key)
        glb_url = f"/assets/models_3d/{glb_asset}.glb" if (glb_asset and resolve_glb_asset_path(glb_asset)) else ""
        if scene_archetype == "glb_showcase_3d" and not glb_url:
            scene_archetype = "custom_svg_3d"

        # Dynamic visual mode: keep hook & outro pure 3D world, allow hybrid photo card on middle scenes when requested
        scene_visual_mode = visual_mode
        if idx not in (0, total - 1) and str(dyn_art.get("visual_mode") or "") == "hybrid_photo_card" and photo_uri:
            scene_visual_mode = "hybrid_photo_card"

        # Dynamic scene pill label in the SAME language as narration (never leaked English 'AI'/'Vault' on Bangla reels!)
        cand_tag = _trim_word_safe(hero_keyword or "", 22)
        if language == "bn" and cand_tag and not re.search(r"[\u0980-\u09FF]", cand_tag):
            cand_tag = ""
        scene_tag = _trim_word_safe(cand_tag or head or badge_text, 22)
        vs_label = "VS · তুলনা" if language == "bn" else "VS · COMPARE"
        phone_status = _trim_word_safe(badge_text or hero_keyword or head, 18)

        # Route ONLY default `custom_svg_3d` scenes into `live_story_3d`!
        # Preserve specialized literal archetypes (balance_scale_compare, showcase_phone_3d, prism_bars_3d, glb_showcase_3d, etc.)!
        from engine.live_3d_storyboard import serialize_live_story

        live_spec = live_story_map.get(order_no)
        live_story_payload: dict[str, Any] = {}
        live_rig = ""
        if live_spec is not None and scene_archetype == "custom_svg_3d":
            eff_acc = str(live_spec.alert_color or preset["accent"])
            eff_acc2 = str(preset["accent2"])
            live_story_payload = serialize_live_story(live_spec, eff_acc, eff_acc2, bool(preset["is_light"]))
            live_rig = str(live_spec.rig or "story_flow_3d")
            scene_archetype = "live_story_3d"

        plan[order_no] = {
            "stage_mode": f"three_{world_key}",
            "visual_mode": scene_visual_mode,
            "scene_archetype": scene_archetype,
            "style_pack": style_pack["name"],
            "headline_style": style_pack["headline_style"],
            "backdrop_style": style_pack["backdrop_style"],
            "badge_style": style_pack["badge_style"],
            "live_rig": live_rig,
            "live_story": live_story_payload,
            "semantic_concept": semantic_concept,
            "svg_source": svg_source,
            "scene_tag": scene_tag,
            "vs_label": vs_label,
            "phone_status": phone_status,
            "glb_asset": glb_asset,
            "glb_url": glb_url,
            "studio_tone": studio_tone,
            "card_labels": card_labels,
            "compare_left": compare_left,
            "compare_right": compare_right,
            "hero_keyword": hero_keyword,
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
            "lead_line": clean_lead,
            "quote_line": quote_line,
            "stat": stat,
            "points": points,
            "bar_pct": 54 + ((order_no * 17 + idx * 9) % 38),
            "photo_uri": photo_uri,
            "bg_video_path": bg_video_path,
            "has_bg_video": bool(bg_video_path),
            "cta_prompt": "কমেন্টে আপনার মতামত লিখুন" if language == "bn" else "Share your view in the comments",
            "cta_sub": "আরও প্রিমিয়াম ব্রিফ পেতে ফলো করুন" if language == "bn" else "Follow for daily cinema briefings",
            "progress_pct": progress_pct,
            "prev_progress_pct": prev_pct,
            "reveal_times": reveal_times,
            "vocal_beats": vocal_beats,
            "accent_hex": preset["accent"],
            "visual_pack": "keynote_editorial" if preset["is_light"] else "dev_blueprint",
            "transition_fx": transition_fx,
            "sub_cues": sub_cues,
            "seed": (issue_no * 31 + order_no * 17) % 997,
            "hero_svg": str(dyn_art.get("hero_svg") or ""),
            "rich_svg": rich_svg,
            "hero_icon": dyn_art.get("hero_icon") or {},
            "dynamic_props": dyn_art.get("props") or [],
            "art_provider": str(dyn_art.get("source_provider") or "procedural"),
        }
    return plan
