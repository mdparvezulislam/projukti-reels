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
}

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


def resolve_three_world_key(title: str, genre: str = "tech", category: str = "") -> str:
    """Choose the best matching visual world — title/content keywords ALWAYS beat stale topic category tags."""
    low = f"{title} {genre}".lower()
    if any(k in low for k in ("সাইবার", "হ্যাকার", "হ্যাকিং", "হ্যাক", "হামলা", "তথ্য ফাঁস", "পাসওয়ার্ড", "পাসওয়ার্ড", "প্রতারণা", "জালিয়াতি", "জালিয়াতি", "ফিশিং", "স্ক্যাম", "cyber", "hack", "breach", "scam", "backdoor", "phishing", "malware")):
        return "cyber_security"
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
    cat = str(category or "").strip().lower()
    if cat in WORLD_PRESETS:
        return cat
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
    base_world = resolve_three_world_key(title, genre=genre, category=category)
    base_preset = WORLD_PRESETS.get(base_world, WORLD_PRESETS["ai_tech"])
    smart_cat_label = base_preset["badge_bn"] if language == "bn" else base_preset["badge_en"]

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
        preset = dict(WORLD_PRESETS.get(world_key, WORLD_PRESETS["ai_tech"]))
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

        # Align typography layout cleanly — keep it punchy like the reference reel (ZERO duplicate quote boxes!)
        if idx == 0:
            layout = "hero_low"
        elif idx == total - 1:
            layout = "cta_outro"
        else:
            layout = "hero_low"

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

        # Rich SVG illustration (always present for bespoke vector look!)
        from engine.dynamic_3d_assets import build_rich_fallback_svg

        rich_svg = str(dyn_art.get("rich_svg") or "").strip() or build_rich_fallback_svg(
            world_key, preset["accent"], preset["accent2"]
        )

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

        badge_text = smart_cat_label if world_key == base_world else (preset["badge_bn"] if language == "bn" else preset["badge_en"])
        eyebrow = sub if (sub and len(sub.split()) <= 4 and sub != head) else badge_text
        progress_pct = int(round(((idx + 1) / max(1, total)) * 100))
        prev_pct = int(round((idx / max(1, total)) * 100))

        # 16 diverse 3D + GLB + SVG hybrid visual archetypes — shuffled deterministically by issue_no so NO two reels share the same serial order!
        arch_cycle = (
            "glb_showcase_3d",
            "unlocked_vault_3d",
            "showcase_phone_3d",
            "workflow_hub_3d",
            "orbital_rings_3d",
            "wave_area_3d",
            "prism_bars_3d",
            "glass_orb_pulse",
            "hero_svg_studio",
            "object_grid_4",
            "dials_control",
            "locked_tiles_free",
            "ui_waveform_card",
            "balance_scale_compare",
            "timeline_blocks",
            "rec_button_hook",
        )
        low_txt = f"{head} {sub} {narr}".lower()
        ai_arch = str(dyn_art.get("scene_archetype") or "")
        # Pick fresh visual variety per reel seed rather than always starting with rec_button_hook!
        if ai_arch in arch_cycle and ai_arch != prev_arch:
            scene_archetype = ai_arch
        elif any(k in low_txt for k in ("তুলনা", "মতোই", "বনাম", "বদলে", "vs", "better", "compare", "পার্থক্য")) and prev_arch != "balance_scale_compare":
            scene_archetype = "balance_scale_compare"
        elif any(k in low_txt for k in ("যেকোনো চ্যাট", "আলাদা বট", "ওয়ার্কফ্লো", "workflow", "hub", "একই সাথে", "সব চ্যাট")) and prev_arch != "workflow_hub_3d":
            scene_archetype = "workflow_hub_3d"
        elif any(k in low_txt for k in ("আনলক", "খুলে", "ভল্ট", "বিনামূল্যে", "unlock", "vault", "open")) and prev_arch != "unlocked_vault_3d":
            scene_archetype = "unlocked_vault_3d"
        elif any(k in low_txt for k in ("চিপ", "রকেট", "টেলিস্কোপ", "শিল্ড", "মডেল", "হার্ডওয়্যার", "chip", "rocket", "shield", "glb")) and prev_arch != "glb_showcase_3d":
            scene_archetype = "glb_showcase_3d"
        elif any(k in low_txt for k in ("আপডেট", "নতুন ফিচার", "স্মার্ট", "ফোন", "অ্যাপে", "launch", "update", "showcase")) and prev_arch != "showcase_phone_3d":
            scene_archetype = "showcase_phone_3d"
        elif any(k in low_txt for k in ("ফ্রি", "টাকা", "দাম", "লক", "পেইড", "free", "paid", "price", "lock")) and prev_arch != "locked_tiles_free":
            scene_archetype = "locked_tiles_free"
        elif any(k in low_txt for k in ("বছর", "বৃদ্ধি", "ঝুঁকি", "বাড়ছে", "হার", "শতাংশ", "%", "wave", "growth", "rise", "surge", "chart")) and prev_arch != "wave_area_3d":
            scene_archetype = "wave_area_3d"
        elif any(k in low_txt for k in ("ধাপ", "স্কোর", "র‍্যাংক", "তালিকা", "বেশি", "কম", "rank", "bar", "metric")) and prev_arch != "prism_bars_3d":
            scene_archetype = "prism_bars_3d"
        elif any(k in low_txt for k in ("বিশ্ব", "গ্লোবাল", "নেটওয়ার্ক", "সিস্টেম", "ইকোসিস্টেম", "global", "network", "orbit")) and prev_arch != "orbital_rings_3d":
            scene_archetype = "orbital_rings_3d"
        elif any(k in low_txt for k in ("ভয়েস", "স্ক্যান", "শনাক্ত", "ডিটেক্ট", "voice", "scan", "detect")) and prev_arch != "ui_waveform_card":
            scene_archetype = "ui_waveform_card"
        elif any(k in low_txt for k in ("কন্ট্রোল", "স্পিড", "সেটিং", "গতি", "control", "speed", "iso")) and prev_arch != "dials_control":
            scene_archetype = "dials_control"
        elif any(k in low_txt for k in ("এডিট", "ক্যাপশন", "টাইমলাইন", "edit", "caption", "timeline")) and prev_arch != "timeline_blocks":
            scene_archetype = "timeline_blocks"
        elif any(k in low_txt for k in ("৪টি", "৩টি", "4টা", "অ্যাপ", "টুল", "ফিচার", "app", "tool")) and prev_arch != "object_grid_4":
            scene_archetype = "object_grid_4"
        else:
            cand_arch = [a for a in arch_cycle if a != prev_arch]
            scene_archetype = cand_arch[(issue_no * 5 + idx * 7) % len(cand_arch)]
        if scene_archetype == prev_arch or scene_archetype in used_archs:
            cand_arch = [a for a in arch_cycle if a != prev_arch and a not in used_archs]
            if not cand_arch:
                cand_arch = [a for a in arch_cycle if a != prev_arch]
            scene_archetype = cand_arch[(issue_no + idx) % len(cand_arch)]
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
        light_pal, dark_pal = TOPIC_THEMES.get(base_world, TOPIC_THEMES["editorial_news"])
        rot_acc, rot_acc2, rot_dark, rot_light = EXTRA_ACCENT_ROTATION[(issue_no + (0 if idx < 2 else 1)) % len(EXTRA_ACCENT_ROTATION)]
        chosen_pal = dict(light_pal if studio_tone == "mustard" else dark_pal)
        if issue_no % 2 == 1:
            chosen_pal["accent"] = rot_acc
            chosen_pal["accent2"] = rot_acc2
            if studio_tone == "mustard":
                chosen_pal["bg_a"] = rot_light
                chosen_pal["bg_b"] = rot_light
            else:
                chosen_pal["bg_a"] = rot_dark
                chosen_pal["bg_b"] = rot_dark
        preset.update(chosen_pal)

        # Keep hero_low ultra-clean: NEVER repeat the eyebrow or bottom caption sentence!
        clean_lead = "" if (not lead_line or lead_line.strip().lower() == eyebrow.strip().lower()) else lead_line
        if layout == "hero_low":
            clean_lead = ""

        # Resolve real binary .glb 3D hero asset from assets/models_3d/ (built via three-live-cli)
        from engine.glb_library import match_glb_asset_for_scene, resolve_glb_asset_path

        glb_asset = str(dyn_art.get("glb_asset") or "").strip()
        if not glb_asset or resolve_glb_asset_path(glb_asset) is None:
            glb_asset = match_glb_asset_for_scene(f"{title} {head} {narr}", world_key)
        glb_url = f"/assets/models_3d/{glb_asset}.glb" if (glb_asset and resolve_glb_asset_path(glb_asset)) else ""
        if scene_archetype == "glb_showcase_3d" and not glb_url:
            scene_archetype = "glass_orb_pulse" if prev_arch != "glass_orb_pulse" else "orbital_rings_3d"

        # Dynamic visual mode: keep hook & outro pure 3D world, allow hybrid photo card on middle scenes when requested
        scene_visual_mode = visual_mode
        if idx not in (0, total - 1) and str(dyn_art.get("visual_mode") or "") == "hybrid_photo_card" and photo_uri:
            scene_visual_mode = "hybrid_photo_card"

        plan[order_no] = {
            "stage_mode": f"three_{world_key}",
            "visual_mode": scene_visual_mode,
            "scene_archetype": scene_archetype,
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
