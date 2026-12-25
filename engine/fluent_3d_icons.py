"""Dynamic Keyword-Synced 3D Icon Engine.

Matches spoken Bangla/English words (e.g. 'discipline', 'workout', 'coding', 'cyber',
'money', 'sleep', 'focus', 'ai', '3d') to real Microsoft Fluent 3D Emoji PNGs
(MIT open-source via jsDelivr CDN, cached locally in assets/vfx/3d_icons/) with an
instant zero-cost 3D-shaded SVG fallback badge when offline or for rare keywords.
"""

from __future__ import annotations

import hashlib
import html
import re
from pathlib import Path
from typing import Any

import httpx

from core.config import settings

ICONS_3D_DIR = settings.assets_dir / "vfx" / "3d_icons"

# Microsoft Fluent UI Emoji 3D asset base (MIT licensed, crisp 256px 3D PNGs)
_FLUENT_BASE = "https://cdn.jsdelivr.net/gh/microsoft/fluentui-emoji@main/assets"

# Curated map: key -> (Fluent folder name, filename prefix, Bangla/English keyword triggers, fallback color)
_CONCEPT_3D_MAP: dict[str, tuple[str, str, tuple[str, ...], str]] = {
    "discipline": ("Flexed biceps", "flexed_biceps_3d", ("discipline", "ডিসিপ্লিন", "শৃঙ্খলা", "আত্মনিয়ন্ত্রণ", "মনোবল", "নিয়ম", "রুটিন", "routine", "protocol", "ghost mode", "monk mode"), "#F59E0B"),
    "workout": ("Person lifting weights", "person_lifting_weights_3d", ("workout", "ওয়ার্কআউট", "ওয়ার্কআউট", "জিম", "ব্যায়াম", "ব্যায়াম", "gym", "fitness", "ফিটনেস", "exercise", "muscle", "পেশি", "run", "দৌড়"), "#EF4444"),
    "focus": ("Bullseye", "bullseye_3d", ("focus", "ফোকাস", "লক্ষ্য", "টার্গেট", "target", "goal", "গোল", "deep work", "ডিপ ওয়ার্ক", "মনোযোগ"), "#06B6D4"),
    "sleep": ("Sleeping face", "sleeping_face_3d", ("sleep", "ঘুম", "বিশ্রাম", "রাত", "night", "rest", "ডোপামিন", "detox"), "#6366F1"),
    "time": ("Stopwatch", "stopwatch_3d", ("time", "সময়", "সময়", "ঘড়ি", "মিনিট", "সেকেন্ড", "ঘণ্টা", "fast", "দ্রুত", "speed", "গতি", "days", "৯০ দিন", "90 day"), "#38BDF8"),
    "brain": ("Brain", "brain_3d", ("brain", "ব্রেইন", "মস্তিষ্ক", "মানসিক", "mind", "চিন্তা", "বুদ্ধি", "intelligence", "বুদ্ধিমত্তা", "think", "memory"), "#EC4899"),
    "ai": ("Robot", "robot_3d", ("ai", "এআই", "কৃত্রিম বুদ্ধিমত্তা", "llm", "chatbot", "agent", "এজেন্ট", "মডেল", "model", "gpt", "claude", "gemini", "openai"), "#22D3EE"),
    "coding": ("Laptop", "laptop_3d", ("coding", "কোডিং", "প্রোগ্রামিং", "code", "কোড", "developer", "ডেভেলপার", "software", "সফটওয়্যার", "পাইথন", "python", "app", "অ্যাপ"), "#10B981"),
    "security": ("Shield", "shield_3d", ("security", "সিকিউরিটি", "সাইবার", "cyber", "সুরক্ষা", "নিরাপত্তা", "protect", "ডিফেন্ড", "privacy", "প্রাইভেসি", "ফায়ারওয়াল"), "#22C55E"),
    "hack": ("Skull", "skull_3d", ("hack", "হ্যাক", "হ্যাকার", "hacker", "malware", "ransomware", "backdoor", "ব্যাকডোর", "breach", "ফাঁস", "হামলা", "attack"), "#EF4444"),
    "warning": ("Warning", "warning_3d", ("warning", "সতর্ক", "সতর্কতা", "ঝুঁকি", "risk", "danger", "ভয়ংকর", "সমস্যা", "catch", "ক্যাচ", "ভুল", "mistake", "scam", "প্রতারণা"), "#F59E0B"),
    "lock": ("Locked", "locked_3d", ("lock", "লক", "পাসওয়ার্ড", "password", "passkey", "এনক্রিপ্ট", "encrypt", "secret", "গোপন"), "#A855F7"),
    "money": ("Money bag", "money_bag_3d", ("money", "টাকা", "ডলার", "dollar", "price", "দাম", "cost", "খরচ", "ফ্রি", "free", "প্ল্যান", "বাজেট", "earn", "আয়", "আয়", "রিচার্জ", "salary"), "#10B981"),
    "trophy": ("Trophy", "trophy_3d", ("trophy", "চ্যাম্পিয়ন", "চ্যাম্পিয়ন", "champion", "winner", "বিজয়ী", "জয়", "win", "award", "পুরস্কার", "সেরা", "best", "number 1", "র‍্যাংক"), "#FACC15"),
    "rocket": ("Rocket", "rocket_3d", ("rocket", "রকেট", "লঞ্চ", "launch", "space", "স্পেস", "মহাকাশ", "spacex", "nasa", "release", "রিলিজ", "বিপ্লব", "startup"), "#F97316"),
    "earth": ("Globe showing Asia-Australia", "globe_showing_asia-australia_3d", ("earth", "পৃথিবী", "বিশ্ব", "world", "global", "দেশ", "country", "bangladesh", "বাংলাদেশ", "ঢাকা", "ভূমিকম্প", "map", "ম্যাপ"), "#38BDF8"),
    "fire": ("Fire", "fire_3d", ("fire", "ভাইরাল", "viral", "হট", "trending", "ট্রেন্ডিং", "ব্রেকিং", "breaking", "আগুন", "জোরদার", "explosion", "বিস্ফোরণ"), "#F97316"),
    "chart": ("Chart increasing", "chart_increasing_3d", ("chart", "গ্রোথ", "growth", "বৃদ্ধি", "ডেটা", "data", "analytics", "স্ট্যাট", "benchmark", "বেঞ্চমার্ক", "রেজাল্ট", "ফলাফল", "হিসাব"), "#22C55E"),
    "book": ("Books", "books_3d", ("book", "বই", "শিক্ষা", "পড়াশোনা", "শিখুন", "learn", "tutorial", "টিউটোরিয়াল", "গাইড", "guide", "টিপস", "tips", "ধাপ", "step"), "#60A5FA"),
    "cloud": ("Cloud", "cloud_3d", ("cloud", "ক্লাউড", "server", "সার্ভার", "hosting", "হোস্টিং", "api", "online", "ইন্টারনেট", "internet"), "#38BDF8"),
    "chip": ("Desktop computer", "desktop_computer_3d", ("chip", "চিপ", "gpu", "cpu", "processor", "nvidia", "hardware", "হার্ডওয়্যার", "ram", "র‍্যাম", "পিসি", "desktop", "ডেস্কটপ", "3d", "থ্রিডি", "cad"), "#8B5CF6"),
    "phone": ("Mobile phone", "mobile_phone_3d", ("phone", "ফোন", "মোবাইল", "mobile", "iphone", "আইফোন", "android", "অ্যান্ড্রয়েড", "স্মার্টফোন", "app store"), "#06B6D4"),
    "mic": ("Studio microphone", "studio_microphone_3d", ("mic", "মাইক", "ভয়েস", "ভয়েস", "voice", "audio", "অডিও", "সাউন্ড", "sound", "tts", "কণ্ঠ", "podcast", "কথা"), "#F43F5E"),
    "video": ("Clapper board", "clapper_board_3d", ("video", "ভিডিও", "reel", "রিল", "সিনেমা", "movie", "edit", "এডিট", "অ্যানিমেশন", "animation", "ফ্রেম", "frame"), "#EC4899"),
    "lightning": ("High voltage", "high_voltage_3d", ("lightning", "দ্রুত", "instant", "তৎক্ষণাৎ", "শক্তি", "power", "energy", "বিদ্যুৎ", "ব্যাটারি", "battery", "turbo", "সুপার"), "#FACC15"),
    "idea": ("Light bulb", "light_bulb_3d", ("idea", "আইডিয়া", "আইডিয়া", "টিপস", "হ্যাক", "ট্রিক", "trick", "সমাধান", "solution", "নতুন", "উদ্ভাবন", "discovery", "আবিষ্কার"), "#FDE047"),
    "tools": ("Hammer and wrench", "hammer_and_wrench_3d", ("tool", "টুল", "টুলস", "সেটআপ", "setup", "বানান", "build", "তৈরি", "diy", "esp32", "arduino", "ইঞ্জিনিয়ারিং", "মেকানিক্যাল"), "#94A3B8"),
    "heart": ("Red heart", "red_heart_3d", ("heart", "হেলথ", "স্বাস্থ্য", "health", "চিকিৎসা", "medicine", "ভালোবাসা", "পছন্দ", "like", "লাইক"), "#EF4444"),
    "search": ("Magnifying glass tilted left", "magnifying_glass_tilted_left_3d", ("search", "সার্চ", "খুঁজুন", "গবেষণা", "research", "তদন্ত", "check", "যাচাই", "audit", "শনাক্ত"), "#38BDF8"),
    "bookmark": ("Bookmark", "bookmark_3d", ("save", "সেভ", "bookmark", "রাখুন", "মনে রাখুন", "follow", "ফলো", "comment", "কমেন্ট", "share", "শেয়ার"), "#10B981"),
    "bank": ("Bank", "bank_3d", ("bank", "ব্যাংক", "পেমেন্ট", "payment", "ফিন্যান্স", "finance", "বিকাশ", "নগদ", "ক্রেডিট", "ক্রিপ্টো", "crypto"), "#22C55E"),
    "megaphone": ("Megaphone", "megaphone_3d", ("news", "নিউজ", "আপডেট", "update", "ঘোষণা", "announcement", "নোটিফিকেশন", "notification", "সাবস্ক্রাইব"), "#F59E0B"),
}


def _safe_ascii_word(word: str) -> bool:
    return bool(re.fullmatch(r"[a-zA-Z0-9]+", word))


def detect_3d_concepts(text: str, max_icons: int = 2) -> list[dict[str, Any]]:
    """Detect spoken concept keywords from narration/headline for dynamic 3D animated icons."""
    raw = str(text or "").strip()
    if not raw:
        return []
    low = raw.lower()
    hits: list[tuple[int, str]] = []
    for key, (_folder, _fname, triggers, _color) in _CONCEPT_3D_MAP.items():
        first_pos: int | None = None
        for trig in triggers:
            tl = trig.lower()
            if _safe_ascii_word(tl) and len(tl) <= 4:
                m = re.search(rf"(?<![a-z0-9]){re.escape(tl)}(?![a-z0-9])", low)
                if m:
                    pos = m.start()
                    first_pos = pos if first_pos is None else min(first_pos, pos)
            else:
                idx = low.find(tl)
                if idx != -1:
                    first_pos = idx if first_pos is None else min(first_pos, idx)
        if first_pos is not None:
            hits.append((first_pos, key))
    hits.sort(key=lambda x: x[0])
    out: list[dict[str, Any]] = []
    for _pos, key in hits[:max_icons]:
        out.append(resolve_3d_icon_asset(key))
    return out


def _write_procedural_3d_svg(key: str, label: str, accent: str) -> Path:
    """Create a crisp local 3D-shaded glossy SVG badge icon (<2ms, $0, offline-safe)."""
    ICONS_3D_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.md5(f"{key}:{accent}".encode()).hexdigest()[:8]
    out_svg = ICONS_3D_DIR / f"proc_{key}_{digest}.svg"
    if out_svg.exists() and out_svg.stat().st_size > 100:
        return out_svg
    safe_lbl = html.escape(label[:4].upper() or "AI")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        f'<defs>'
        f'<radialGradient id="g{digest}" cx="32%" cy="24%" r="78%">'
        f'<stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.72"/>'
        f'<stop offset="35%" stop-color="{accent}" stop-opacity="0.96"/>'
        f'<stop offset="100%" stop-color="#0B1120" stop-opacity="0.98"/>'
        f'</radialGradient>'
        f'</defs>'
        f'<rect x="8" y="12" width="112" height="112" rx="30" fill="#000000" fill-opacity="0.38"/>'
        f'<rect x="8" y="6" width="112" height="112" rx="30" fill="url(#g{digest})" stroke="#FFFFFF" stroke-opacity="0.35" stroke-width="2.5"/>'
        f'<ellipse cx="48" cy="28" rx="30" ry="14" fill="#FFFFFF" fill-opacity="0.28"/>'
        f'<text x="64" y="75" text-anchor="middle" font-family="system-ui, sans-serif" font-weight="900" font-size="36" fill="#FFFFFF">{safe_lbl}</text>'
        f'</svg>'
    )
    out_svg.write_text(svg, encoding="utf-8")
    return out_svg


def resolve_3d_icon_asset(concept_key: str, *, allow_download: bool = True) -> dict[str, Any]:
    """Fetch & locally cache a Microsoft Fluent 3D PNG icon (fallback: procedural 3D SVG)."""
    ICONS_3D_DIR.mkdir(parents=True, exist_ok=True)
    spec = _CONCEPT_3D_MAP.get(concept_key)
    if not spec:
        svg_p = _write_procedural_3d_svg(re.sub(r"[^a-z0-9_]", "_", concept_key.lower())[:16] or "topic", concept_key, "#38BDF8")
        return {
            "key": concept_key,
            "path": str(svg_p.resolve()),
            "color": "#38BDF8",
            "is_3d_png": False,
        }
    folder, fname, _trigs, color = spec
    local_png = ICONS_3D_DIR / f"{concept_key}.png"
    if local_png.exists() and local_png.stat().st_size > 1000:
        return {
            "key": concept_key,
            "path": str(local_png.resolve()),
            "color": color,
            "is_3d_png": True,
        }
    if allow_download:
        folder_enc = folder.replace(" ", "%20")
        url = f"{_FLUENT_BASE}/{folder_enc}/3D/{fname}.png"
        try:
            with httpx.Client(timeout=4.5, follow_redirects=True) as client:
                resp = client.get(url)
                if resp.status_code == 200 and len(resp.content) > 1000:
                    local_png.write_bytes(resp.content)
                    return {
                        "key": concept_key,
                        "path": str(local_png.resolve()),
                        "color": color,
                        "is_3d_png": True,
                    }
        except Exception:
            pass
    svg_p = _write_procedural_3d_svg(concept_key, concept_key[:2], color)
    return {
        "key": concept_key,
        "path": str(svg_p.resolve()),
        "color": color,
        "is_3d_png": False,
    }


def list_3d_icon_stats() -> dict[str, Any]:
    ICONS_3D_DIR.mkdir(parents=True, exist_ok=True)
    png_cnt = len([p for p in ICONS_3D_DIR.glob("*.png") if p.stat().st_size > 1000])
    svg_cnt = len(list(ICONS_3D_DIR.glob("*.svg")))
    return {
        "concept_count": len(_CONCEPT_3D_MAP),
        "cached_3d_pngs": png_cnt,
        "cached_3d_svgs": svg_cnt,
    }


_STAGE_FALLBACK_CONCEPTS: dict[str, tuple[str, ...]] = {
    "hook_question": ("fire", "lightning"),
    "hook_chat_intro": ("ai", "fire"),
    "character_compare": ("chart", "warning"),
    "metric_surge": ("chart", "trophy"),
    "step_checklist": ("tools", "book"),
    "numbered_circles": ("book", "focus"),
    "code_terminal": ("coding", "chip"),
    "emblem_reveal": ("idea", "ai"),
    "shield_summary": ("security", "trophy"),
    "follow_cta": ("trophy", "bookmark"),
    "save_follow_cta": ("bookmark", "trophy"),
    "cinema_fullbleed": ("rocket", "fire"),
    "spec_bento": ("chip", "tools"),
    "story_timeline": ("time", "rocket"),
}


def ensure_scene_3d_icons(
    text: str,
    *,
    stage_mode: str = "",
    scene_index: int = 1,
    max_icons: int = 2,
) -> list[dict[str, Any]]:
    """Guarantee at least 1 animated 3D concept icon for every single scene."""
    hits = detect_3d_concepts(text, max_icons=max_icons)
    if hits:
        return hits
    fb_pool = _STAGE_FALLBACK_CONCEPTS.get(stage_mode) or ("idea", "lightning", "ai", "rocket", "trophy")
    chosen_key = fb_pool[max(0, scene_index - 1) % len(fb_pool)]
    return [resolve_3d_icon_asset(chosen_key)]
