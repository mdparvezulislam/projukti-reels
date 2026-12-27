"""Composite real-life natural 9:16 photos with bespoke 3D natural-life SVG icons for script 165."""

from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STOCK_DIR = ROOT / "out" / "visuals" / "script_165" / "stock"
OUT_DIR = ROOT / "out" / "visuals" / "script_165"
FONTS_DIR = ROOT / "assets" / "fonts"
DB_PATH = ROOT / "db" / "projukti.db"


def _font_data_uri(filename: str) -> str:
    data = (FONTS_DIR / filename).read_bytes()
    return f"data:font/ttf;base64,{base64.b64encode(data).decode('ascii')}"


def _img_data_uri(path: Path) -> str:
    data = path.read_bytes()
    mime = "image/jpeg" if path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


SVG_SCENES: dict[int, str] = {
    # Scene 1: 3D Faceted Emerald-Cyan Glass Gem morphing into Skill Prisms + Botanical Leaves
    1: """
    <svg viewBox="0 0 420 420" class="hero-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <radialGradient id="s1Glow" cx="50%" cy="48%" r="48%">
          <stop offset="0%" stop-color="#34d399" stop-opacity="0.55"/>
          <stop offset="55%" stop-color="#06b6d4" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="#06b6d4" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="gemTop" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#a7f3d0"/>
          <stop offset="50%" stop-color="#22d3ee"/>
          <stop offset="100%" stop-color="#0284c7"/>
        </linearGradient>
        <linearGradient id="gemLeft" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#10b981"/>
          <stop offset="100%" stop-color="#065f46"/>
        </linearGradient>
        <linearGradient id="gemRight" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#38bdf8"/>
          <stop offset="100%" stop-color="#1e3a8a"/>
        </linearGradient>
        <linearGradient id="leafGrad" x1="0%" y1="100%" x2="100%" y2="0%">
          <stop offset="0%" stop-color="#047857"/>
          <stop offset="50%" stop-color="#10b981"/>
          <stop offset="100%" stop-color="#6ee7b7"/>
        </linearGradient>
        <linearGradient id="prismGold" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#fef08a"/>
          <stop offset="100%" stop-color="#f59e0b"/>
        </linearGradient>
        <filter id="drop3d" x="-25%" y="-25%" width="150%" height="150%">
          <feDropShadow dx="0" dy="20" stdDeviation="16" flood-color="#022c22" flood-opacity="0.55"/>
        </filter>
      </defs>
      <circle cx="210" cy="210" r="185" fill="url(#s1Glow)"/>
      <!-- Orbital light rings -->
      <ellipse cx="210" cy="218" rx="164" ry="52" fill="none" stroke="rgba(167,243,208,0.42)" stroke-width="2" transform="rotate(-14 210 218)"/>
      <ellipse cx="210" cy="218" rx="142" ry="44" fill="none" stroke="rgba(56,189,248,0.34)" stroke-width="1.5" stroke-dasharray="10 12" transform="rotate(16 210 218)"/>
      <!-- Botanical 3D leaves framing the gem -->
      <path d="M128 286 C72 258 58 190 92 142 C126 168 150 226 128 286 Z" fill="url(#leafGrad)" opacity="0.92" filter="url(#drop3d)"/>
      <path d="M126 282 C104 232 96 184 93 145" stroke="#d1fae5" stroke-width="2.2" stroke-linecap="round" opacity="0.65"/>
      <path d="M294 282 C348 250 362 184 328 136 C294 166 270 224 294 282 Z" fill="url(#leafGrad)" opacity="0.9" filter="url(#drop3d)"/>
      <path d="M295 278 C316 230 323 182 327 139" stroke="#d1fae5" stroke-width="2.2" stroke-linecap="round" opacity="0.65"/>
      <!-- Main 3D Faceted Glass Gem -->
      <g filter="url(#drop3d)">
        <polygon points="210,76 288,158 210,192 132,158" fill="url(#gemTop)"/>
        <polygon points="132,158 210,192 210,326" fill="url(#gemLeft)"/>
        <polygon points="288,158 210,192 210,326" fill="url(#gemRight)"/>
        <polygon points="210,76 248,150 210,192 172,150" fill="rgba(255,255,255,0.36)"/>
        <polygon points="210,76 172,150 132,158" fill="rgba(255,255,255,0.22)"/>
        <polygon points="210,76 248,150 288,158" fill="rgba(186,230,253,0.45)"/>
        <path d="M132 158 L210 76 L288 158 L210 326 Z" fill="none" stroke="rgba(255,255,255,0.68)" stroke-width="2.2"/>
        <line x1="210" y1="76" x2="210" y2="326" stroke="rgba(255,255,255,0.45)" stroke-width="1.6"/>
      </g>
      <!-- Floating mini skill prism (spark) -->
      <g transform="translate(308,98) rotate(12)" filter="url(#drop3d)">
        <polygon points="0,-28 24,0 0,28 -24,0" fill="url(#prismGold)"/>
        <polygon points="0,-28 12,0 0,28" fill="rgba(255,255,255,0.35)"/>
      </g>
      <g transform="translate(104,116) rotate(-18)">
        <polygon points="0,-16 14,0 0,16 -14,0" fill="#a7f3d0" opacity="0.9"/>
      </g>
      <!-- Specular sparkles -->
      <circle cx="176" cy="116" r="4.5" fill="#ffffff" opacity="0.9"/>
      <circle cx="256" cy="240" r="3" fill="#e0f2fe" opacity="0.85"/>
    </svg>
    """,
    # Scene 2: 3D Isometric Stacked Glass-Ceramic Skill Cubes + Speed Arcs
    2: """
    <svg viewBox="0 0 420 420" class="hero-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <radialGradient id="s2Glow" cx="50%" cy="50%" r="48%">
          <stop offset="0%" stop-color="#facc15" stop-opacity="0.45"/>
          <stop offset="52%" stop-color="#10b981" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="#10b981" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="cTop1" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#fef08a"/><stop offset="100%" stop-color="#f59e0b"/>
        </linearGradient>
        <linearGradient id="cLeft1" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#f59e0b"/><stop offset="100%" stop-color="#b45309"/>
        </linearGradient>
        <linearGradient id="cRight1" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#fcd34d"/><stop offset="100%" stop-color="#d97706"/>
        </linearGradient>
        <linearGradient id="cTop2" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#a7f3d0"/><stop offset="100%" stop-color="#10b981"/>
        </linearGradient>
        <linearGradient id="cLeft2" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#059669"/><stop offset="100%" stop-color="#064e3b"/>
        </linearGradient>
        <linearGradient id="cRight2" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#34d399"/><stop offset="100%" stop-color="#047857"/>
        </linearGradient>
        <linearGradient id="cTop3" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#bae6fd"/><stop offset="100%" stop-color="#0ea5e9"/>
        </linearGradient>
        <linearGradient id="cLeft3" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#0284c7"/><stop offset="100%" stop-color="#0c4a6e"/>
        </linearGradient>
        <linearGradient id="cRight3" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#38bdf8"/><stop offset="100%" stop-color="#0369a1"/>
        </linearGradient>
        <filter id="s2Shadow" x="-25%" y="-25%" width="150%" height="150%">
          <feDropShadow dx="0" dy="18" stdDeviation="14" flood-color="#000000" flood-opacity="0.45"/>
        </filter>
      </defs>
      <circle cx="210" cy="210" r="185" fill="url(#s2Glow)"/>
      <!-- Upward kinetic speed arcs -->
      <path d="M88 265 A135 135 0 0 1 132 108" fill="none" stroke="#fef08a" stroke-width="5" stroke-linecap="round" opacity="0.72"/>
      <path d="M332 252 A132 132 0 0 0 288 106" fill="none" stroke="#6ee7b7" stroke-width="5" stroke-linecap="round" opacity="0.72"/>
      <!-- Bottom Left Cube (Emerald) -->
      <g transform="translate(132,226)" filter="url(#s2Shadow)">
        <polygon points="0,-42 62,-10 0,24 -62,-10" fill="url(#cTop2)" stroke="rgba(255,255,255,0.55)" stroke-width="1.6"/>
        <polygon points="-62,-10 0,24 0,88 -62,54" fill="url(#cLeft2)" stroke="rgba(255,255,255,0.28)" stroke-width="1.2"/>
        <polygon points="62,-10 0,24 0,88 62,54" fill="url(#cRight2)" stroke="rgba(255,255,255,0.35)" stroke-width="1.2"/>
      </g>
      <!-- Bottom Right Cube (Sky Blue) -->
      <g transform="translate(286,226)" filter="url(#s2Shadow)">
        <polygon points="0,-42 62,-10 0,24 -62,-10" fill="url(#cTop3)" stroke="rgba(255,255,255,0.55)" stroke-width="1.6"/>
        <polygon points="-62,-10 0,24 0,88 -62,54" fill="url(#cLeft3)" stroke="rgba(255,255,255,0.28)" stroke-width="1.2"/>
        <polygon points="62,-10 0,24 0,88 62,54" fill="url(#cRight3)" stroke="rgba(255,255,255,0.35)" stroke-width="1.2"/>
      </g>
      <!-- Top Elevated Hero Cube (Sunlit Gold) -->
      <g transform="translate(210,136)" filter="url(#s2Shadow)">
        <polygon points="0,-54 78,-14 0,28 -78,-14" fill="url(#cTop1)" stroke="rgba(255,255,255,0.75)" stroke-width="2"/>
        <polygon points="-78,-14 0,28 0,104 -78,62" fill="url(#cLeft1)" stroke="rgba(255,255,255,0.32)" stroke-width="1.4"/>
        <polygon points="78,-14 0,28 0,104 78,62" fill="url(#cRight1)" stroke="rgba(255,255,255,0.45)" stroke-width="1.4"/>
        <!-- Glowing lightning bolt inside top face -->
        <polygon points="4,-26 -14,-6 0,-6 -6,12 18,-10 2,-10" fill="#ffffff" opacity="0.95"/>
      </g>
      <!-- Botanical sparkle dots -->
      <circle cx="96" cy="148" r="6" fill="#fef08a" opacity="0.9"/>
      <circle cx="326" cy="150" r="5" fill="#a7f3d0" opacity="0.9"/>
    </svg>
    """,
    # Scene 3: 4 Superpower 3D Glass Tiles (Writing, Coding, Research, Automation)
    3: """
    <div class="grid-4">
      <div class="tile3d">
        <svg viewBox="0 0 110 110" class="tile-svg">
          <defs>
            <linearGradient id="penG" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="#fde68a"/><stop offset="100%" stop-color="#d97706"/>
            </linearGradient>
          </defs>
          <circle cx="55" cy="55" r="46" fill="rgba(245,158,11,0.18)"/>
          <path d="M78 24 L86 32 L46 72 L28 82 L38 64 Z" fill="url(#penG)" stroke="#fff" stroke-width="2" stroke-linejoin="round"/>
          <circle cx="48" cy="62" r="4" fill="#78350f"/>
          <path d="M24 88 C36 88 52 92 78 88" stroke="#fef08a" stroke-width="3.5" stroke-linecap="round" fill="none"/>
        </svg>
        <span class="tile-label">লেখা</span>
      </div>
      <div class="tile3d">
        <svg viewBox="0 0 110 110" class="tile-svg">
          <defs>
            <linearGradient id="codeG" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="#67e8f9"/><stop offset="100%" stop-color="#0284c7"/>
            </linearGradient>
          </defs>
          <circle cx="55" cy="55" r="46" fill="rgba(14,165,233,0.18)"/>
          <rect x="20" y="26" width="70" height="58" rx="14" fill="url(#codeG)" stroke="#fff" stroke-width="2"/>
          <path d="M43 44 L31 55 L43 66 M67 44 L79 55 L67 66 M58 41 L51 69" stroke="#ffffff" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        </svg>
        <span class="tile-label">কোডিং</span>
      </div>
      <div class="tile3d">
        <svg viewBox="0 0 110 110" class="tile-svg">
          <defs>
            <linearGradient id="resG" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="#6ee7b7"/><stop offset="100%" stop-color="#059669"/>
            </linearGradient>
          </defs>
          <circle cx="55" cy="55" r="46" fill="rgba(16,185,129,0.18)"/>
          <circle cx="50" cy="48" r="24" fill="url(#resG)" fill-opacity="0.45" stroke="#fff" stroke-width="5"/>
          <circle cx="43" cy="40" r="6" fill="rgba(255,255,255,0.65)"/>
          <line x1="68" y1="66" x2="84" y2="82" stroke="#a7f3d0" stroke-width="9" stroke-linecap="round"/>
        </svg>
        <span class="tile-label">রিসার্চ</span>
      </div>
      <div class="tile3d">
        <svg viewBox="0 0 110 110" class="tile-svg">
          <defs>
            <linearGradient id="autoG" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="#e9d5ff"/><stop offset="100%" stop-color="#7c3aed"/>
            </linearGradient>
          </defs>
          <circle cx="55" cy="55" r="46" fill="rgba(139,92,246,0.18)"/>
          <circle cx="55" cy="55" r="28" fill="url(#autoG)" stroke="#fff" stroke-width="2.5"/>
          <path d="M58 34 L42 56 L54 56 L50 76 L68 52 L56 52 Z" fill="#fef08a"/>
        </svg>
        <span class="tile-label">অটোমেশন</span>
      </div>
    </div>
    """,
    # Scene 4: 3D Unlocked Emerald Glass Padlock + Natural Leaf + 100% Free Aura
    4: """
    <svg viewBox="0 0 420 420" class="hero-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <radialGradient id="s4Glow" cx="50%" cy="50%" r="48%">
          <stop offset="0%" stop-color="#34d399" stop-opacity="0.6"/>
          <stop offset="55%" stop-color="#facc15" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="#10b981" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="lockBody" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#6ee7b7"/><stop offset="55%" stop-color="#10b981"/><stop offset="100%" stop-color="#065f46"/>
        </linearGradient>
        <linearGradient id="shackleG" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#fef9c3"/><stop offset="100%" stop-color="#eab308"/>
        </linearGradient>
        <filter id="s4Shadow" x="-25%" y="-25%" width="150%" height="150%">
          <feDropShadow dx="0" dy="20" stdDeviation="16" flood-color="#022c22" flood-opacity="0.55"/>
        </filter>
      </defs>
      <circle cx="210" cy="210" r="185" fill="url(#s4Glow)"/>
      <!-- Sunburst rays -->
      <g stroke="rgba(254,240,138,0.34)" stroke-width="3" stroke-linecap="round">
        <line x1="210" y1="42" x2="210" y2="74"/>
        <line x1="94" y1="90" x2="116" y2="112"/>
        <line x1="326" y1="90" x2="304" y2="112"/>
        <line x1="56" y1="196" x2="88" y2="196"/>
        <line x1="332" y1="196" x2="364" y2="196"/>
      </g>
      <!-- Open Shackle -->
      <path d="M158 176 V126 C158 84 262 84 262 126 V142" fill="none" stroke="url(#shackleG)" stroke-width="26" stroke-linecap="round" filter="url(#s4Shadow)"/>
      <!-- Main 3D Glass Padlock Body -->
      <g filter="url(#s4Shadow)">
        <rect x="112" y="170" width="196" height="158" rx="38" fill="url(#lockBody)" stroke="rgba(255,255,255,0.72)" stroke-width="3"/>
        <rect x="128" y="186" width="164" height="44" rx="22" fill="rgba(255,255,255,0.22)"/>
        <!-- Checkmark inside lock -->
        <path d="M170 254 L198 282 L254 224" fill="none" stroke="#ffffff" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>
      </g>
      <!-- Sprouting natural leaf on top-right -->
      <path d="M294 176 C334 156 350 116 336 90 C306 106 286 142 294 176 Z" fill="#34d399" stroke="#d1fae5" stroke-width="2" filter="url(#s4Shadow)"/>
    </svg>
    """,
    # Scene 5: 3D Connected Glass Chat Hub + Satellite Skill Nodes
    5: """
    <svg viewBox="0 0 420 420" class="hero-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <radialGradient id="s5Glow" cx="50%" cy="50%" r="48%">
          <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.55"/>
          <stop offset="60%" stop-color="#6366f1" stop-opacity="0.24"/>
          <stop offset="100%" stop-color="#6366f1" stop-opacity="0"/>
        </radialGradient>
        <radialGradient id="hubSphere" cx="35%" cy="30%" r="68%">
          <stop offset="0%" stop-color="#e0f2fe"/><stop offset="45%" stop-color="#0ea5e9"/><stop offset="100%" stop-color="#1e3a8a"/>
        </radialGradient>
        <linearGradient id="satGreen" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#a7f3d0"/><stop offset="100%" stop-color="#059669"/>
        </linearGradient>
        <linearGradient id="satAmber" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#fde68a"/><stop offset="100%" stop-color="#d97706"/>
        </linearGradient>
        <linearGradient id="satViolet" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#ddd6fe"/><stop offset="100%" stop-color="#7c3aed"/>
        </linearGradient>
        <filter id="s5Shadow" x="-25%" y="-25%" width="150%" height="150%">
          <feDropShadow dx="0" dy="16" stdDeviation="14" flood-color="#0f172a" flood-opacity="0.55"/>
        </filter>
      </defs>
      <circle cx="210" cy="210" r="185" fill="url(#s5Glow)"/>
      <!-- Glowing fiber curves connecting hub to chat bubbles -->
      <path d="M210 210 Q145 160 96 122" fill="none" stroke="#7dd3fc" stroke-width="5" stroke-dasharray="9 8" opacity="0.85"/>
      <path d="M210 210 Q285 165 326 128" fill="none" stroke="#6ee7b7" stroke-width="5" stroke-dasharray="9 8" opacity="0.85"/>
      <path d="M210 210 Q210 285 210 326" fill="none" stroke="#fcd34d" stroke-width="5" stroke-dasharray="9 8" opacity="0.85"/>
      <!-- Satellite Chat Nodes -->
      <g transform="translate(96,118)" filter="url(#s5Shadow)">
        <rect x="-44" y="-32" width="88" height="60" rx="22" fill="url(#satViolet)" stroke="#fff" stroke-width="2.5"/>
        <circle cx="-18" cy="-2" r="6" fill="#fff"/>
        <circle cx="0" cy="-2" r="6" fill="#fff"/>
        <circle cx="18" cy="-2" r="6" fill="#fff"/>
      </g>
      <g transform="translate(324,124)" filter="url(#s5Shadow)">
        <rect x="-44" y="-32" width="88" height="60" rx="22" fill="url(#satGreen)" stroke="#fff" stroke-width="2.5"/>
        <path d="M-16 -2 L-4 10 L18 -14" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
      </g>
      <g transform="translate(210,328)" filter="url(#s5Shadow)">
        <rect x="-48" y="-30" width="96" height="58" rx="22" fill="url(#satAmber)" stroke="#fff" stroke-width="2.5"/>
        <path d="M0 -18 L6 -4 L20 -2 L9 7 L12 20 L0 12 L-12 20 L-9 7 L-20 -2 L-6 -4 Z" fill="#fff"/>
      </g>
      <!-- Central 3D Luminous Glass Hub -->
      <g filter="url(#s5Shadow)">
        <circle cx="210" cy="210" r="66" fill="url(#hubSphere)" stroke="rgba(255,255,255,0.8)" stroke-width="3"/>
        <ellipse cx="188" cy="182" rx="22" ry="12" fill="rgba(255,255,255,0.42)" transform="rotate(-25 188 182)"/>
        <path d="M210 176 L218 202 L244 210 L218 218 L210 244 L202 218 L176 210 L202 202 Z" fill="#ffffff"/>
      </g>
    </svg>
    """,
    # Scene 6: 3D Glowing Horizon Starlight Beacon + Comment Bubble
    6: """
    <svg viewBox="0 0 420 420" class="hero-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <radialGradient id="s6Glow" cx="50%" cy="48%" r="48%">
          <stop offset="0%" stop-color="#fb923c" stop-opacity="0.62"/>
          <stop offset="52%" stop-color="#f43f5e" stop-opacity="0.24"/>
          <stop offset="100%" stop-color="#f43f5e" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="bubbleG" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#fef08a"/><stop offset="55%" stop-color="#fb923c"/><stop offset="100%" stop-color="#e11d48"/>
        </linearGradient>
        <filter id="s6Shadow" x="-25%" y="-25%" width="150%" height="150%">
          <feDropShadow dx="0" dy="20" stdDeviation="16" flood-color="#431407" flood-opacity="0.6"/>
        </filter>
      </defs>
      <circle cx="210" cy="210" r="185" fill="url(#s6Glow)"/>
      <ellipse cx="210" cy="296" rx="142" ry="30" fill="none" stroke="rgba(254,240,138,0.45)" stroke-width="2.5"/>
      <g filter="url(#s6Shadow)">
        <path d="M98 148 C98 112 128 84 166 84 H254 C292 84 322 112 322 148 V226 C322 262 292 290 254 290 H194 L142 336 V290 H166 C128 290 98 262 98 226 Z" fill="url(#bubbleG)" stroke="rgba(255,255,255,0.75)" stroke-width="3"/>
        <ellipse cx="164" cy="122" rx="48" ry="16" fill="rgba(255,255,255,0.28)"/>
        <!-- 4-point Gemini Star Spark inside -->
        <path d="M210 132 L222 176 L266 188 L222 200 L210 244 L198 200 L154 188 L198 176 Z" fill="#ffffff"/>
      </g>
      <circle cx="88" cy="116" r="8" fill="#fef08a" opacity="0.9"/>
      <circle cx="338" cy="252" r="6" fill="#fed7aa" opacity="0.9"/>
    </svg>
    """,
}


def build_html(
    scene: dict,
    bg_uri: str,
    anek_uri: str,
    hind_uri: str,
    inter_uri: str,
) -> str:
    order_no = int(scene["order_no"])
    headline = scene["on_screen_headline"]
    eyebrow = scene["on_screen_subtext"]
    accent_map = {
        1: ("#34d399", "#06b6d4", "GOOGLE GEMINI · UPDATE"),
        2: ("#facc15", "#10b981", "SMARTER & FASTER"),
        3: ("#38bdf8", "#a7f3d0", "4 SUPERPOWERS · ONE SKILL"),
        4: ("#34d399", "#fde047", "PERSONAL ACCOUNTS · FREE"),
        5: ("#38bdf8", "#a78bfa", "SEAMLESS WORKFLOW"),
        6: ("#fb923c", "#f43f5e", "FOLLOW · PROJUKTI REELS"),
    }
    c1, c2, tag = accent_map.get(order_no, ("#34d399", "#38bdf8", "PROJUKTI REELS"))
    hero = SVG_SCENES[order_no]
    cta_pill = (
        f'<div class="cta-pill"><span>কমেন্টে লিখুন ↓</span></div>'
        if order_no == 6
        else (
            f'<div class="cta-pill free-pill"><span>১০০% ফ্রি আনলকড ✓</span></div>'
            if order_no == 4
            else ""
        )
    )
    return f"""<!doctype html>
<html lang="bn">
<head>
<meta charset="utf-8" />
<style>
  @font-face {{
    font-family: 'AnekBangla';
    src: url('{anek_uri}') format('truetype');
    font-weight: 100 900;
  }}
  @font-face {{
    font-family: 'HindSiliguri';
    src: url('{hind_uri}') format('truetype');
    font-weight: 700;
  }}
  @font-face {{
    font-family: 'InterVar';
    src: url('{inter_uri}') format('truetype');
    font-weight: 100 900;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    overflow: hidden;
    background: #070b10;
    font-family: 'AnekBangla', 'HindSiliguri', sans-serif;
    color: #ffffff;
  }}
  .canvas {{
    position: relative;
    width: 1080px;
    height: 1920px;
    overflow: hidden;
  }}
  .bg-photo {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    filter: contrast(1.06) saturate(1.08) brightness(0.76);
  }}
  .scrim-top {{
    position: absolute;
    inset: 0;
    background:
      linear-gradient(180deg,
        rgba(6, 12, 18, 0.84) 0%,
        rgba(6, 12, 18, 0.42) 32%,
        rgba(6, 12, 18, 0.28) 54%,
        rgba(4, 9, 14, 0.88) 80%,
        rgba(3, 6, 10, 0.96) 100%
      );
  }}
  .aura {{
    position: absolute;
    width: 780px;
    height: 780px;
    left: 150px;
    top: 470px;
    border-radius: 50%;
    background: radial-gradient(circle, {c1}38 0%, {c2}1c 45%, transparent 72%);
    filter: blur(42px);
  }}
  .content {{
    position: relative;
    z-index: 2;
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 156px 76px 460px;
  }}
  .brand-row {{
    width: 100%;
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 52px;
  }}
  .pill {{
    display: inline-flex;
    align-items: center;
    gap: 12px;
    padding: 14px 28px;
    border-radius: 999px;
    background: rgba(10, 18, 28, 0.56);
    border: 1.5px solid rgba(255, 255, 255, 0.28);
    backdrop-filter: blur(18px);
    font-family: 'InterVar', 'AnekBangla', sans-serif;
    font-size: 24px;
    font-weight: 700;
    letter-spacing: 1.4px;
    color: {c1};
    text-transform: uppercase;
  }}
  .dot {{
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: {c1};
    box-shadow: 0 0 16px {c1};
  }}
  .step-badge {{
    padding: 12px 24px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.14);
    border: 1.5px solid rgba(255, 255, 255, 0.28);
    backdrop-filter: blur(16px);
    font-family: 'InterVar', sans-serif;
    font-size: 24px;
    font-weight: 700;
    letter-spacing: 1px;
    color: #f8fafc;
  }}
  .headline-block {{
    text-align: center;
    margin-bottom: 34px;
  }}
  .sub-tag {{
    display: inline-block;
    font-size: 30px;
    font-weight: 600;
    color: #e2e8f0;
    opacity: 0.92;
    margin-bottom: 14px;
    text-shadow: 0 4px 18px rgba(0, 0, 0, 0.65);
  }}
  .headline {{
    font-family: 'HindSiliguri', 'AnekBangla', sans-serif;
    font-size: 88px;
    font-weight: 700;
    line-height: 1.12;
    letter-spacing: -0.5px;
    color: #ffffff;
    text-shadow: 0 10px 36px rgba(0, 0, 0, 0.72);
  }}
  .hero-stage {{
    flex: 1;
    width: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
  }}
  .glass-card {{
    width: 680px;
    padding: 46px 40px;
    border-radius: 56px;
    background: linear-gradient(155deg, rgba(255, 255, 255, 0.16), rgba(10, 18, 28, 0.34));
    border: 2px solid rgba(255, 255, 255, 0.28);
    backdrop-filter: blur(22px);
    box-shadow: 0 32px 80px rgba(0, 0, 0, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.38);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
  }}
  .hero-svg {{
    width: 470px;
    height: 470px;
    display: block;
  }}
  .grid-4 {{
    width: 100%;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 28px;
  }}
  .tile3d {{
    background: linear-gradient(160deg, rgba(255, 255, 255, 0.16), rgba(8, 15, 24, 0.48));
    border: 1.8px solid rgba(255, 255, 255, 0.26);
    border-radius: 36px;
    padding: 28px 20px 24px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
    box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.32);
  }}
  .tile-svg {{
    width: 124px;
    height: 124px;
  }}
  .tile-label {{
    font-family: 'HindSiliguri', sans-serif;
    font-size: 38px;
    font-weight: 700;
    color: #f8fafc;
    text-shadow: 0 4px 12px rgba(0, 0, 0, 0.55);
  }}
  .cta-pill {{
    margin-top: 32px;
    padding: 18px 42px;
    border-radius: 999px;
    background: linear-gradient(135deg, {c1}, {c2});
    color: #05111a;
    font-family: 'HindSiliguri', sans-serif;
    font-size: 34px;
    font-weight: 700;
    box-shadow: 0 16px 38px {c1}55;
  }}
  .free-pill {{
    color: #022c22;
  }}
</style>
</head>
<body>
  <div class="canvas">
    <img src="{bg_uri}" class="bg-photo" alt="" />
    <div class="scrim-top"></div>
    <div class="aura"></div>
    <div class="content">
      <div class="brand-row">
        <div class="pill"><span class="dot"></span><span>{tag}</span></div>
        <div class="step-badge">0{order_no} / 06</div>
      </div>
      <div class="headline-block">
        <div class="sub-tag">{eyebrow}</div>
        <div class="headline">{headline}</div>
      </div>
      <div class="hero-stage">
        <div class="glass-card">
          {hero}
        </div>
        {cta_pill}
      </div>
    </div>
  </div>
</body>
</html>"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    anek_uri = _font_data_uri("AnekBangla-Variable.ttf")
    hind_uri = _font_data_uri("HindSiliguri-Bold.ttf")
    inter_uri = _font_data_uri("Inter-Variable.ttf")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    scenes = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM scenes WHERE script_id = 165 ORDER BY order_no"
        ).fetchall()
    ]
    assert len(scenes) == 6, f"Expected 6 scenes, got {len(scenes)}"

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
        for sc in scenes:
            order_no = int(sc["order_no"])
            bg_path = STOCK_DIR / f"scene_{order_no:02d}_bg.jpg"
            assert bg_path.exists(), f"Missing background: {bg_path}"
            html = build_html(
                scene=sc,
                bg_uri=_img_data_uri(bg_path),
                anek_uri=anek_uri,
                hind_uri=hind_uri,
                inter_uri=inter_uri,
            )
            page.set_content(html, wait_until="load")
            out_png = OUT_DIR / f"scene_{order_no:02d}.png"
            page.screenshot(path=str(out_png), type="png")
            stage_meta = json.dumps({"punch_zoom": order_no in (1, 3, 4, 6), "show_host_pip": False})
            conn.execute(
                "UPDATE scenes SET visual_path = ?, stage_data_json = ?, motion = ? WHERE id = ?",
                (str(out_png), stage_meta, "zoom_in_slow", sc["id"]),
            )
            print(f"Rendered {out_png} ({out_png.stat().st_size // 1024} KB)")
        browser.close()

    conn.execute("UPDATE scripts SET visual_style = 'cinematic_cards' WHERE id = 165")
    conn.commit()
    conn.close()
    print("DB updated for script 165!")


if __name__ == "__main__":
    main()
