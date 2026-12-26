"""Editorial Duotone Architectural Vector Icon Engine (Claude / Adobe / Apple Keynote style).

Replaces cartoonish toy emojis with ultra-crisp, studio-grade geometric vector icons
(Lucide / SF-Symbols inspired, stroke-width=1.85, subtle glass/duotone depth, infinite
resolution at 1080p/4K, $0 cost, zero external downloads).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from core.config import settings

EDITORIAL_ICONS_DIR = settings.assets_dir / "vfx" / "editorial_icons"

# Crisp geometric SVG inner paths (24x24 viewBox, rendered at 256x256 with duotone stroke + soft glow)
_VECTOR_PATHS: dict[str, str] = {
    "ai": '<path d="M12 3a3 3 0 0 0-3 3v1H7a3 3 0 0 0-3 3v4a3 3 0 0 0 3 3h2v1a3 3 0 0 0 6 0v-1h2a3 3 0 0 0 3-3v-4a3 3 0 0 0-3-3h-2V6a3 3 0 0 0-3-3z"/><circle cx="9.5" cy="12" r="1.25" fill="currentColor" stroke="none"/><circle cx="14.5" cy="12" r="1.25" fill="currentColor" stroke="none"/><path d="M9.5 15.2h5"/>',
    "brain": '<path d="M9.5 4.5a3 3 0 0 0-3 3v.5A2.5 2.5 0 0 0 4 10.5a2.5 2.5 0 0 0 1 2 2.5 2.5 0 0 0 .5 4A2.5 2.5 0 0 0 8 19a2.5 2.5 0 0 0 4 0V5a2.5 2.5 0 0 0-2.5-.5z"/><path d="M14.5 4.5a3 3 0 0 1 3 3v.5a2.5 2.5 0 0 1 2.5 2.5 2.5 2.5 0 0 1-1 2 2.5 2.5 0 0 1-.5 4A2.5 2.5 0 0 1 16 19a2.5 2.5 0 0 1-4 0V5a2.5 2.5 0 0 1 2.5-.5z"/>',
    "time": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5"/><path d="M9 2h6"/><path d="M12 2v3"/><path d="M18.5 6.5l1.5-1.5"/>',
    "lightning": '<path d="M13 2 4 14h7l-1 8 10-12h-7l0-8z"/>',
    "warning": '<path d="M10.3 3.9 2.2 18a2 2 0 0 0 1.7 3h16.2a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4"/><circle cx="12" cy="17" r=".8" fill="currentColor"/>',
    "stop": '<polygon points="7.9 2 16.1 2 22 7.9 22 16.1 16.1 22 7.9 22 2 16.1 2 7.9 7.9 2"/><path d="M8 12h8"/>',
    "security": '<path d="M12 2 4 5.5v6c0 5.1 3.4 9.7 8 11 4.6-1.3 8-5.9 8-11v-6L12 2z"/><path d="m9 12 2 2 4-4"/>',
    "hack": '<path d="M12 2 4 5.5v6c0 5.1 3.4 9.7 8 11 4.6-1.3 8-5.9 8-11v-6L12 2z"/><path d="M9.5 9.5l5 5M14.5 9.5l-5 5"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/><circle cx="12" cy="16" r="1.2" fill="currentColor" stroke="none"/>',
    "coding": '<path d="m8 8-4 4 4 4"/><path d="m16 8 4 4-4 4"/><path d="m14 4-4 16"/>',
    "chip": '<rect x="7" y="7" width="10" height="10" rx="2"/><rect x="10" y="10" width="4" height="4" rx=".5"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
    "cloud": '<path d="M17.5 19H7a4.5 4.5 0 0 1-.8-8.9A5.5 5.5 0 0 1 17 8.4a4 4 0 0 1 .5 10.6z"/>',
    "rocket": '<path d="M4.5 16.5c-1.5 1.3-2 5-2 5s3.7-.5 5-2c.7-.8.7-2.1-.1-2.9a2.1 2.1 0 0 0-2.9-.1z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.9A12.9 12.9 0 0 1 22 2c0 2.7-.8 7.5-6 11a22 22 0 0 1-4 2z"/><path d="M9 12H4s.6-3 2-4c1.6-1.1 5 0 5 0"/><path d="M12 15v5s3-.6 4-2c1.1-1.6 0-5 0-5"/>',
    "earth": '<circle cx="12" cy="12" r="9.5"/><path d="M2.5 12h19"/><path d="M12 2.5a15 15 0 0 1 0 19"/><path d="M12 2.5a15 15 0 0 0 0 19"/>',
    "planet": '<circle cx="12" cy="12" r="5.5"/><ellipse cx="12" cy="12" rx="10.5" ry="3.8" transform="rotate(-24 12 12)"/>',
    "star": '<path d="M12 2.5 14.4 9l6.6.6-5 4.3 1.5 6.6L12 17l-5.5 3.5L8 13.9l-5-4.3L9.6 9 12 2.5z"/>',
    "sparkles": '<path d="M12 3l1.6 5.2L19 10l-5.4 1.8L12 17l-1.6-5.2L5 10l5.4-1.8L12 3z"/><path d="M19 15l.7 2.3L22 18l-2.3.7L19 21l-.7-2.3L16 18l2.3-.7L19 15z"/>',
    "christmas_tree": '<path d="M12 3 6.5 10h3L5 16h4.5L7 20h10l-2.5-4H19l-4.5-6h3L12 3z"/><path d="M12 20v2"/>',
    "telescope": '<path d="m10 14 7-4"/><path d="M3 16 18 7l2 3.5-15 9L3 16z"/><path d="m10 16-2 6"/><path d="m14 13.5 2 8.5"/><path d="M12 14.5V22"/>',
    "eye": '<path d="M2 12s3.8-7 10-7 10 7 10 7-3.8 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3.2"/>',
    "city": '<path d="M3 21V9l5-3v15"/><path d="M8 21V4l8 3v14"/><path d="M16 21v-8l5 2v6"/><path d="M2 21h20"/><path d="M11 10h2M11 14h2M11 18h2"/>',
    "distance": '<path d="M2 12h20"/><path d="m6 8-4 4 4 4"/><path d="m18 8 4 4-4 4"/>',
    "chart": '<path d="M3 3v18h18"/><path d="m7 14 4-4 4 3 5-6"/><circle cx="20" cy="7" r="1.2" fill="currentColor" stroke="none"/>',
    "megaphone": '<path d="m3 11 14-6v14L3 13v-2z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/><path d="M19 8.5a4 4 0 0 1 0 7"/>',
    "bookmark": '<path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4-7 4V4a1 1 0 0 1 1-1z"/>',
    "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    "student": '<path d="M22 10 12 5 2 10l10 5 10-5z"/><path d="M6 12v5c0 1.8 2.7 3 6 3s6-1.2 6-3v-5"/>',
    "scientist": '<path d="M9 3h6"/><path d="M10 3v6.5L4.8 18.2A2 2 0 0 0 6.5 21h11a2 2 0 0 0 1.7-2.8L14 9.5V3"/><path d="M7.5 15h9"/>',
    "money": '<circle cx="12" cy="12" r="9"/><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.5 0-2.5.8-2.5 2s1 1.7 2.5 2 2.5.8 2.5 2-1 2-2.5 2c-1.2 0-2.2-.6-2.7-1.6"/><path d="M12 6.5v11"/>',
    "bank": '<path d="M3 10h18L12 4 3 10z"/><path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8"/><path d="M3 20h18"/>',
    "phone": '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M10.5 18h3"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3M9 21h6"/>',
    "video": '<rect x="2.5" y="6" width="13.5" height="12" rx="2.5"/><path d="m16 10 5.5-3v10L16 14v-4z"/>',
    "idea": '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.8 10.7c.7.6 1.3 1.5 1.5 2.3h4.6c.2-.8.8-1.7 1.5-2.3A6 6 0 0 0 12 3z"/>',
    "tools": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.7-3.7a6 6 0 0 1-7.9 7.9l-6.9 6.9a2.1 2.1 0 0 1-3-3l6.9-6.9a6 6 0 0 1 7.9-7.9l-3.7 3.7z"/>',
    "heart": '<path d="M12 20.5 4.8 13.6A5 5 0 0 1 12 6.8a5 5 0 0 1 7.2 6.8L12 20.5z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/>',
    "satellite": '<path d="M13 7 9 3 5 7l4 4"/><path d="m17 11 4 4-4 4-4-4"/><path d="m8 12 4 4 6-6-4-4Z"/><path d="M16 8 3 21"/><path d="M9 21a6 6 0 0 0-6-6"/>',
    "camera": '<path d="M4 7h3l2-2.5h6L17 7h3a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2z"/><circle cx="12" cy="13" r="3.5"/>',
    "car": '<path d="M5 17H3v-5l2.3-5.2A2 2 0 0 1 7.1 5.5h9.8a2 2 0 0 1 1.8 1.3L21 12v5h-2"/><circle cx="7.5" cy="17" r="2.2"/><circle cx="16.5" cy="17" r="2.2"/><path d="M9.7 17h4.6"/>',
    "court": '<path d="M12 3v18"/><path d="M5 21h14"/><path d="M5 7h14"/><path d="m5 7-2.5 6h5L5 7z"/><path d="m19 7-2.5 6h5L19 7z"/>',
    "trophy": '<path d="M6 9H4a2 2 0 0 1-2-2V5h4"/><path d="M18 9h2a2 2 0 0 0 2-2V5h-4"/><path d="M6 5h12v5a6 6 0 0 1-12 0V5z"/><path d="M12 16v4M8 21h8"/>',
    "focus": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none"/>',
    "atom": '<circle cx="12" cy="12" r="1.8" fill="currentColor" stroke="none"/><ellipse cx="12" cy="12" rx="10" ry="4" transform="rotate(35 12 12)"/><ellipse cx="12" cy="12" rx="10" ry="4" transform="rotate(-35 12 12)"/>',
    "dna": '<path d="M7 3c0 5 10 5 10 9s-10 4-10 9"/><path d="M17 3c0 5-10 5-10 9s10 4 10 9"/><path d="M8.5 6h7M8.5 18h7"/>',
    "cricket": '<circle cx="17" cy="7" r="3"/><path d="M4 20 14 10"/><path d="m11.5 7.5 5 5"/>',
    "football": '<circle cx="12" cy="12" r="9.5"/><polygon points="12 7.5 16 10.5 14.5 15 9.5 15 8 10.5 12 7.5"/>',
    "question": '<circle cx="12" cy="12" r="9.5"/><path d="M9.4 9.2a2.8 2.8 0 0 1 5.3.9c0 1.8-2.7 2.4-2.7 4"/><circle cx="12" cy="17.2" r=".8" fill="currentColor"/>',
    "message": '<path d="M21 14a3 3 0 0 1-3 3H8l-5 4V6a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v8z"/>',
    "key": '<circle cx="7.5" cy="14.5" r="4"/><path d="m10.5 11.5 9.5-9.5"/><path d="m16 6 2.5 2.5"/><path d="m18.5 3.5 2 2"/>',
    "moon": '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/>',
    "sun": '<circle cx="12" cy="12" r="4.5"/><path d="M12 2.5v2M12 19.5v2M4.5 4.5l1.4 1.4M18.1 18.1l1.4 1.4M2.5 12h2M19.5 12h2M4.5 19.5l1.4-1.4M18.1 5.9l1.4-1.4"/>',
    "water": '<path d="M12 2.7 6 11a6.5 6.5 0 1 0 12 0L12 2.7z"/>',
    "energy": '<rect x="3" y="7" width="16" height="10" rx="2"/><path d="M21 10v4"/><path d="M7 10v4M11 10v4"/>',
    "fire": '<path d="M12 2.5c2 3.5 6 6 6 11a6 6 0 1 1-12 0c0-2.5 1.3-4.6 3-6 0 1.8.8 2.8 1.5 3.2.2-3 1.5-5.8 1.5-8.2z"/>',
    "celebration": '<path d="m4 20 5-13 8 8-13 5z"/><path d="M14 5l1.5-2M19 10l2-1.5M17 7l3-3"/>',
    "discipline": '<path d="M12 2 4 5.5v6c0 5.1 3.4 9.7 8 11 4.6-1.3 8-5.9 8-11v-6L12 2z"/><path d="M12 7v10M8.5 10.5 12 7l3.5 3.5"/>',
    "workout": '<path d="M6.5 6.5v11M17.5 6.5v11M3.5 9v6M20.5 9v6M6.5 12h11"/>',
    "sleep": '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/><path d="M14.5 5h4l-4 4h4"/>',
    "airplane": '<path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"/>',
    "credit_card": '<rect x="2.5" y="5.5" width="19" height="13" rx="2.5"/><path d="M2.5 10h19"/><path d="M6.5 14.5h4"/>',
    "house": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5"/><path d="M9.5 21v-6h5v6"/>',
    "medicine": '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M12 8v8M8 12h8"/>',
    "weather": '<path d="M17.5 18H7a4.5 4.5 0 0 1-.8-8.9A5.5 5.5 0 0 1 17 7.4a4 4 0 0 1 .5 10.6z"/><path d="m13 13-2 4h3l-2 4"/>',
    "game": '<rect x="2.5" y="7" width="19" height="10" rx="5"/><path d="M8 10v4M6 12h4"/><circle cx="15.5" cy="11" r=".8" fill="currentColor"/><circle cx="17.5" cy="13" r=".8" fill="currentColor"/>',
    "gift": '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M5 12v8a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8M12 8v13"/><path d="M12 8H8.5a2.5 2.5 0 1 1 0-5C11 3 12 8 12 8zM12 8h3.5a2.5 2.5 0 1 0 0-5C13 3 12 8 12 8z"/>',
}

_CATEGORY_EYEBROWS: dict[str, str] = {
    "ai": "AI INTELLIGENCE",
    "brain": "NEURAL INSIGHT",
    "time": "SPEED & TIMING",
    "lightning": "HIGH IMPACT",
    "warning": "KEY WARNING",
    "stop": "CRITICAL ALERT",
    "security": "CYBER DEFENSE",
    "hack": "SECURITY BREACH",
    "lock": "PRIVACY SHIELD",
    "coding": "ENGINEERING",
    "chip": "HARDWARE ARCHITECTURE",
    "cloud": "CLOUD INFRASTRUCTURE",
    "rocket": "SPACE & LAUNCH",
    "earth": "GLOBAL IMPACT",
    "planet": "DEEP SPACE",
    "star": "ASTROPHYSICS",
    "sparkles": "DISCOVERY",
    "christmas_tree": "COSMIC CLUSTER",
    "telescope": "OBSERVATORY",
    "eye": "VISUAL TRUTH",
    "city": "REAL-WORLD ANALOGY",
    "distance": "SCALE & DISTANCE",
    "chart": "DATA METRIC",
    "megaphone": "LIVE BRIEFING",
    "bookmark": "YOUR VERDICT",
    "book": "DEEP KNOWLEDGE",
    "student": "LEARNING INSIGHT",
    "scientist": "RESEARCH LAB",
    "money": "COST & VALUE",
    "bank": "FINANCE ALERT",
    "phone": "MOBILE TECH",
    "mic": "VOICE & AUDIO",
    "video": "PRODUCTION",
    "idea": "CORE CONCEPT",
    "tools": "ENGINEERING SETUP",
    "heart": "HEALTH DATA",
    "search": "INVESTIGATION",
    "satellite": "ORBITAL NETWORK",
    "camera": "IMAGING OPTICS",
    "car": "MOBILITY ANALOGY",
    "court": "POLICY & LAW",
    "trophy": "TOP BENCHMARK",
    "focus": "KEY TAKEAWAY",
    "atom": "QUANTUM SCIENCE",
    "dna": "BIOTECH",
    "cricket": "CRICKET STAT",
    "football": "MATCH INSIGHT",
    "question": "OPEN QUESTION",
    "message": "DISCUSSION",
    "key": "ACCESS TOKEN",
    "moon": "LUNAR EVENT",
    "sun": "SOLAR ENERGY",
    "water": "HYDRATION DATA",
    "energy": "POWER SYSTEM",
    "fire": "TRENDING NOW",
    "celebration": "HIGHLIGHT",
    "discipline": "PROTOCOL",
    "workout": "PERFORMANCE",
    "sleep": "RECOVERY",
    "airplane": "AVIATION",
    "credit_card": "BANKING",
    "house": "HOME TECH",
    "medicine": "MEDICAL FACT",
    "weather": "CLIMATE ALERT",
    "game": "GAMING TECH",
    "gift": "BONUS VALUE",
}


def get_editorial_eyebrow(concept_key: str) -> str:
    return _CATEGORY_EYEBROWS.get(concept_key, "KEY INSIGHT")


def render_editorial_icon_svg(concept_key: str, *, accent: str = "#38BDF8") -> Path:
    """Render & cache a razor-sharp 256x256 Adobe/Claude-style duotone glass vector SVG."""
    EDITORIAL_ICONS_DIR.mkdir(parents=True, exist_ok=True)
    inner = _VECTOR_PATHS.get(concept_key) or _VECTOR_PATHS["sparkles"]
    safe_accent = accent if (accent.startswith("#") and len(accent) in {4, 7}) else "#38BDF8"
    digest = hashlib.md5(f"{concept_key}:{safe_accent}".encode()).hexdigest()[:8]
    out_svg = EDITORIAL_ICONS_DIR / f"ed_{concept_key}_{digest}.svg"
    if out_svg.exists() and out_svg.stat().st_size > 200:
        return out_svg
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">'
        f'<defs>'
        f'<linearGradient id="bg{digest}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{safe_accent}" stop-opacity="0.28"/>'
        f'<stop offset="50%" stop-color="#111827" stop-opacity="0.88"/>'
        f'<stop offset="100%" stop-color="#05070B" stop-opacity="0.96"/>'
        f'</linearGradient>'
        f'<linearGradient id="st{digest}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#FFFFFF"/>'
        f'<stop offset="100%" stop-color="{safe_accent}"/>'
        f'</linearGradient>'
        f'<linearGradient id="rim{digest}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.48"/>'
        f'<stop offset="55%" stop-color="{safe_accent}" stop-opacity="0.35"/>'
        f'<stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.06"/>'
        f'</linearGradient>'
        f'<filter id="gl{digest}" x="-30%" y="-30%" width="160%" height="160%">'
        f'<feGaussianBlur stdDeviation="4.5" result="b"/>'
        f'<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>'
        f'</filter>'
        f'</defs>'
        # Layered isometric architectural backplate (subtle 3D depth, ZERO cartoon look!)
        f'<rect x="28" y="34" width="208" height="208" rx="44" fill="{safe_accent}" fill-opacity="0.14"/>'
        f'<rect x="18" y="18" width="212" height="212" rx="44" fill="url(#bg{digest})" stroke="url(#rim{digest})" stroke-width="3"/>'
        # Subtle precision grid crosshairs inside glass tile
        f'<line x1="124" y1="36" x2="124" y2="212" stroke="#FFFFFF" stroke-opacity="0.05" stroke-width="1.5"/>'
        f'<line x1="36" y1="124" x2="212" y2="124" stroke="#FFFFFF" stroke-opacity="0.05" stroke-width="1.5"/>'
        # Crisp glowing duotone geometric vector glyph
        f'<g transform="translate(56,56) scale(5.65)" fill="none" stroke="url(#st{digest})" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" color="{safe_accent}" filter="url(#gl{digest})">'
        f'{inner}'
        f'</g>'
        f'</svg>'
    )
    out_svg.write_text(svg, encoding="utf-8")
    return out_svg
