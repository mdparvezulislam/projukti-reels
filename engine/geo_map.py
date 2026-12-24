"""Offline GeoJSON World Map Atlas, Flag Pattern Registry & Country Metadata for `geo_map_story`.

Powers BOTH viral map-animation sub-modes 100% locally on M1 8GB with zero external API calls:
  - `country_skit`: Talking country-as-character skits with speaker pills, animated emojis,
    speech bubbles, fact cards, location pins, compasses & border siren alerts.
  - `what_if_war_map`: "What-If" geopolitical map simulations with 3D rotating globe intro/outro,
    flag-clipped country polygons, live annexation morphs, country countdown HUD, day clock,
    animated curved attack/missile arcs, moving tank/jet/ship/soldier units, rain & explosions.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from typing import Any

from core.config import settings

WORLD_GEOJSON_PATH = settings.assets_dir / "vfx" / "maps" / "world_countries.geojson"

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def to_bn_digits(value: int | float | str) -> str:
    """Convert ASCII digits to crisp Bengali numerals."""
    return str(value).translate(BN_DIGITS)


# Curated metadata for major countries + South Asia (any other ISO-3 code resolves gracefully from GeoJSON)
# flag_type: 'bd_circle' | 'h_tri' | 'v_tri' | 'h_two' | 'usa' | 'chn' | 'gbr' | 'jpn' | 'bra' | 'solid' | 'pak' | 'ind'
COUNTRY_META: dict[str, dict[str, Any]] = {
    "BGD": {
        "name_en": "Bangladesh", "name_bn": "বাংলাদেশ", "emoji": "🇧🇩",
        "capital_bn": "ঢাকা", "capital_ll": [90.41, 23.81], "center": [90.35, 23.68],
        "flag": {"type": "bd_circle", "bg": "#006A4E", "fg": "#F42A41"},
        "accent": "#10B981",
    },
    "IND": {
        "name_en": "India", "name_bn": "ভারত", "emoji": "🇮🇳",
        "capital_bn": "দিল্লি", "capital_ll": [77.21, 28.61], "center": [78.96, 22.59],
        "flag": {"type": "ind", "c": ["#FF9933", "#FFFFFF", "#138808"]},
        "accent": "#FF9933",
    },
    "PAK": {
        "name_en": "Pakistan", "name_bn": "পাকিস্তান", "emoji": "🇵🇰",
        "capital_bn": "ইসলামাবাদ", "capital_ll": [73.05, 33.68], "center": [69.35, 30.37],
        "flag": {"type": "pak", "bg": "#01411C", "fg": "#FFFFFF"},
        "accent": "#22C55E",
    },
    "CHN": {
        "name_en": "China", "name_bn": "চীন", "emoji": "🇨🇳",
        "capital_bn": "বেইজিং", "capital_ll": [116.41, 39.90], "center": [104.20, 35.86],
        "flag": {"type": "chn", "bg": "#DE2910", "fg": "#FFDE00"},
        "accent": "#EF4444",
    },
    "USA": {
        "name_en": "USA", "name_bn": "আমেরিকা", "emoji": "🇺🇸",
        "capital_bn": "ওয়াশিংটন", "capital_ll": [-77.04, 38.91], "center": [-98.58, 39.83],
        "flag": {"type": "usa", "bg": "#B22234", "fg": "#FFFFFF", "canton": "#3C3B6E"},
        "accent": "#3B82F6",
    },
    "RUS": {
        "name_en": "Russia", "name_bn": "রাশিয়া", "emoji": "🇷🇺",
        "capital_bn": "মস্কো", "capital_ll": [37.62, 55.75], "center": [95.0, 62.0],
        "flag": {"type": "h_tri", "c": ["#FFFFFF", "#0039A6", "#D52B1E"]},
        "accent": "#60A5FA",
    },
    "DEU": {
        "name_en": "Germany", "name_bn": "জার্মানি", "emoji": "🇩🇪",
        "capital_bn": "বার্লিন", "capital_ll": [13.40, 52.52], "center": [10.45, 51.16],
        "flag": {"type": "h_tri", "c": ["#111111", "#DD0000", "#FFCE00"]},
        "accent": "#FACC15",
    },
    "GBR": {
        "name_en": "UK", "name_bn": "ব্রিটেন", "emoji": "🇬🇧",
        "capital_bn": "লন্ডন", "capital_ll": [-0.13, 51.51], "center": [-2.5, 54.0],
        "flag": {"type": "gbr", "bg": "#012169", "fg": "#C8102E"},
        "accent": "#EF4444",
    },
    "FRA": {
        "name_en": "France", "name_bn": "ফ্রান্স", "emoji": "🇫🇷",
        "capital_bn": "প্যারিস", "capital_ll": [2.35, 48.86], "center": [2.21, 46.23],
        "flag": {"type": "v_tri", "c": ["#002395", "#FFFFFF", "#ED2939"]},
        "accent": "#3B82F6",
    },
    "BRA": {
        "name_en": "Brazil", "name_bn": "ব্রাজিল", "emoji": "🇧🇷",
        "capital_bn": "ব্রাসিলিয়া", "capital_ll": [-47.88, -15.79], "center": [-51.93, -14.23],
        "flag": {"type": "bra", "bg": "#009B3A", "fg": "#FEDF00", "orb": "#002776"},
        "accent": "#22C55E",
    },
    "JPN": {
        "name_en": "Japan", "name_bn": "জাপান", "emoji": "🇯🇵",
        "capital_bn": "টোকিও", "capital_ll": [139.69, 35.69], "center": [138.25, 36.20],
        "flag": {"type": "jpn", "bg": "#FFFFFF", "fg": "#BC002D"},
        "accent": "#F43F5E",
    },
    "KOR": {
        "name_en": "South Korea", "name_bn": "দক্ষিণ কোরিয়া", "emoji": "🇰🇷",
        "capital_bn": "সিউল", "capital_ll": [126.98, 37.57], "center": [127.77, 35.91],
        "flag": {"type": "jpn", "bg": "#FFFFFF", "fg": "#CD2E3A"},
        "accent": "#60A5FA",
    },
    "PRK": {
        "name_en": "North Korea", "name_bn": "উত্তর কোরিয়া", "emoji": "🇰🇵",
        "capital_bn": "পিয়ংইয়ং", "capital_ll": [125.76, 39.04], "center": [127.51, 40.34],
        "flag": {"type": "h_tri", "c": ["#024FA2", "#ED1C27", "#024FA2"]},
        "accent": "#EF4444",
    },
    "IRN": {
        "name_en": "Iran", "name_bn": "ইরান", "emoji": "🇮🇷",
        "capital_bn": "তেহরান", "capital_ll": [51.39, 35.69], "center": [53.69, 32.43],
        "flag": {"type": "h_tri", "c": ["#239F40", "#FFFFFF", "#DA0000"]},
        "accent": "#22C55E",
    },
    "ISR": {
        "name_en": "Israel", "name_bn": "ইসরায়েল", "emoji": "🇮🇱",
        "capital_bn": "জেরুজালেম", "capital_ll": [35.21, 31.77], "center": [34.85, 31.05],
        "flag": {"type": "h_tri", "c": ["#0038B8", "#FFFFFF", "#0038B8"]},
        "accent": "#3B82F6",
    },
    "TUR": {
        "name_en": "Turkey", "name_bn": "তুরস্ক", "emoji": "🇹🇷",
        "capital_bn": "আঙ্কারা", "capital_ll": [32.86, 39.93], "center": [35.24, 38.96],
        "flag": {"type": "solid", "bg": "#E30A17", "fg": "#FFFFFF"},
        "accent": "#EF4444",
    },
    "SAU": {
        "name_en": "Saudi Arabia", "name_bn": "সৌদি আরব", "emoji": "🇸🇦",
        "capital_bn": "রিয়াদ", "capital_ll": [46.67, 24.71], "center": [45.08, 23.89],
        "flag": {"type": "solid", "bg": "#006C35", "fg": "#FFFFFF"},
        "accent": "#10B981",
    },
    "EGY": {
        "name_en": "Egypt", "name_bn": "মিশর", "emoji": "🇪🇬",
        "capital_bn": "কায়রো", "capital_ll": [31.24, 30.04], "center": [30.80, 26.82],
        "flag": {"type": "h_tri", "c": ["#CE1126", "#FFFFFF", "#111111"]},
        "accent": "#EF4444",
    },
    "AUS": {
        "name_en": "Australia", "name_bn": "অস্ট্রেলিয়া", "emoji": "🇦🇺",
        "capital_bn": "ক্যানবেরা", "capital_ll": [149.13, -35.28], "center": [133.77, -25.27],
        "flag": {"type": "gbr", "bg": "#00008B", "fg": "#FFFFFF"},
        "accent": "#38BDF8",
    },
    "CAN": {
        "name_en": "Canada", "name_bn": "কানাডা", "emoji": "🇨🇦",
        "capital_bn": "অটোয়া", "capital_ll": [-75.70, 45.42], "center": [-106.35, 56.13],
        "flag": {"type": "v_tri", "c": ["#FF0000", "#FFFFFF", "#FF0000"]},
        "accent": "#EF4444",
    },
    "MMR": {
        "name_en": "Myanmar", "name_bn": "মিয়ানমার", "emoji": "🇲🇲",
        "capital_bn": "নেপিডো", "capital_ll": [96.13, 19.76], "center": [95.96, 21.92],
        "flag": {"type": "h_tri", "c": ["#FECB00", "#34B233", "#EA2839"]},
        "accent": "#FACC15",
    },
    "NPL": {
        "name_en": "Nepal", "name_bn": "নেপাল", "emoji": "🇳🇵",
        "capital_bn": "কাঠমান্ডু", "capital_ll": [85.32, 27.72], "center": [84.12, 28.39],
        "flag": {"type": "solid", "bg": "#DC143C", "fg": "#003893"},
        "accent": "#F43F5E",
    },
    "BTN": {
        "name_en": "Bhutan", "name_bn": "ভুটান", "emoji": "🇧🇹",
        "capital_bn": "থিম্পু", "capital_ll": [89.64, 27.47], "center": [90.43, 27.51],
        "flag": {"type": "h_two", "c": ["#FFD520", "#FF4E12"]},
        "accent": "#FB923C",
    },
    "LKA": {
        "name_en": "Sri Lanka", "name_bn": "শ্রীলঙ্কা", "emoji": "🇱🇰",
        "capital_bn": "কলম্বো", "capital_ll": [79.86, 6.93], "center": [80.77, 7.87],
        "flag": {"type": "solid", "bg": "#8D153A", "fg": "#FFBE29"},
        "accent": "#F59E0B",
    },
    "AFG": {
        "name_en": "Afghanistan", "name_bn": "আফগানিস্তান", "emoji": "🇦🇫",
        "capital_bn": "কাবুল", "capital_ll": [69.18, 34.53], "center": [67.71, 33.94],
        "flag": {"type": "h_tri", "c": ["#111111", "#D32011", "#007A36"]},
        "accent": "#EF4444",
    },
    "ITA": {
        "name_en": "Italy", "name_bn": "ইতালি", "emoji": "🇮🇹",
        "capital_bn": "রোম", "capital_ll": [12.50, 41.90], "center": [12.57, 41.87],
        "flag": {"type": "v_tri", "c": ["#009246", "#FFFFFF", "#CE2B37"]},
        "accent": "#22C55E",
    },
    "ESP": {
        "name_en": "Spain", "name_bn": "স্পেন", "emoji": "🇪🇸",
        "capital_bn": "মাদ্রিদ", "capital_ll": [-3.70, 40.42], "center": [-3.75, 40.46],
        "flag": {"type": "h_tri", "c": ["#AA151B", "#F1BF00", "#AA151B"]},
        "accent": "#F59E0B",
    },
    "UKR": {
        "name_en": "Ukraine", "name_bn": "ইউক্রেন", "emoji": "🇺🇦",
        "capital_bn": "কিয়েভ", "capital_ll": [30.52, 50.45], "center": [31.17, 48.38],
        "flag": {"type": "h_two", "c": ["#005BBB", "#FFD500"]},
        "accent": "#3B82F6",
    },
    "POL": {
        "name_en": "Poland", "name_bn": "পোল্যান্ড", "emoji": "🇵🇱",
        "capital_bn": "ওয়ারশ", "capital_ll": [21.01, 52.23], "center": [19.15, 51.92],
        "flag": {"type": "h_two", "c": ["#FFFFFF", "#DC143C"]},
        "accent": "#F43F5E",
    },
    "IDN": {
        "name_en": "Indonesia", "name_bn": "ইন্দোনেশিয়া", "emoji": "🇮🇩",
        "capital_bn": "জাকার্তা", "capital_ll": [106.85, -6.21], "center": [113.92, -0.79],
        "flag": {"type": "h_two", "c": ["#FF0000", "#FFFFFF"]},
        "accent": "#EF4444",
    },
    "THA": {
        "name_en": "Thailand", "name_bn": "থাইল্যান্ড", "emoji": "🇹🇭",
        "capital_bn": "ব্যাংকক", "capital_ll": [100.50, 13.76], "center": [100.99, 15.87],
        "flag": {"type": "h_tri", "c": ["#A51931", "#F4F5F8", "#2D2A4A"]},
        "accent": "#3B82F6",
    },
    "VNM": {
        "name_en": "Vietnam", "name_bn": "ভিয়েতনাম", "emoji": "🇻🇳",
        "capital_bn": "হ্যানয়", "capital_ll": [105.85, 21.03], "center": [108.28, 14.06],
        "flag": {"type": "solid", "bg": "#DA251D", "fg": "#FFFF00"},
        "accent": "#EF4444",
    },
    "MYS": {
        "name_en": "Malaysia", "name_bn": "মালয়েশিয়া", "emoji": "🇲🇾",
        "capital_bn": "কুয়ালালামপুর", "capital_ll": [101.69, 3.14], "center": [101.98, 4.21],
        "flag": {"type": "usa", "bg": "#CC0001", "fg": "#FFFFFF", "canton": "#010066"},
        "accent": "#3B82F6",
    },
    "MEX": {
        "name_en": "Mexico", "name_bn": "মেক্সিকো", "emoji": "🇲🇽",
        "capital_bn": "মেক্সিকো সিটি", "capital_ll": [-99.13, 19.43], "center": [-102.55, 23.63],
        "flag": {"type": "v_tri", "c": ["#006847", "#FFFFFF", "#CE1126"]},
        "accent": "#22C55E",
    },
    "ARG": {
        "name_en": "Argentina", "name_bn": "আর্জেন্টিনা", "emoji": "🇦🇷",
        "capital_bn": "বুয়েনস আইরেস", "capital_ll": [-58.38, -34.60], "center": [-63.62, -38.42],
        "flag": {"type": "h_tri", "c": ["#74ACDF", "#FFFFFF", "#74ACDF"]},
        "accent": "#38BDF8",
    },
    "ZAF": {
        "name_en": "South Africa", "name_bn": "দক্ষিণ আফ্রিকা", "emoji": "🇿🇦",
        "capital_bn": "প্রিটোরিয়া", "capital_ll": [28.19, -25.75], "center": [22.94, -30.56],
        "flag": {"type": "h_tri", "c": ["#E03C31", "#007749", "#001489"]},
        "accent": "#10B981",
    },
    "NGA": {
        "name_en": "Nigeria", "name_bn": "নাইজেরিয়া", "emoji": "🇳🇬",
        "capital_bn": "আবুজা", "capital_ll": [7.49, 9.08], "center": [8.68, 9.08],
        "flag": {"type": "v_tri", "c": ["#008751", "#FFFFFF", "#008751"]},
        "accent": "#22C55E",
    },
    "MNG": {
        "name_en": "Mongolia", "name_bn": "মঙ্গোলিয়া", "emoji": "🇲🇳",
        "capital_bn": "উলানবাটর", "capital_ll": [106.92, 47.92], "center": [103.85, 46.86],
        "flag": {"type": "v_tri", "c": ["#C4272F", "#015197", "#C4272F"]},
        "accent": "#3B82F6",
    },
    "KAZ": {
        "name_en": "Kazakhstan", "name_bn": "কাজাখস্তান", "emoji": "🇰🇿",
        "capital_bn": "আস্তানা", "capital_ll": [71.43, 51.16], "center": [66.92, 48.02],
        "flag": {"type": "solid", "bg": "#00AFCA", "fg": "#FEC50C"},
        "accent": "#06B6D4",
    },
    "GRL": {
        "name_en": "Greenland", "name_bn": "গ্রিনল্যান্ড", "emoji": "🇬🇱",
        "capital_bn": "নুক", "capital_ll": [-51.72, 64.18], "center": [-42.60, 71.71],
        "flag": {"type": "h_two", "c": ["#FFFFFF", "#D00C33"]},
        "accent": "#F8FAFC",
    },
    "SWE": {
        "name_en": "Sweden", "name_bn": "সুইডেন", "emoji": "🇸🇪",
        "capital_bn": "স্টকহোম", "capital_ll": [18.07, 59.33], "center": [18.64, 60.13],
        "flag": {"type": "solid", "bg": "#006AA7", "fg": "#FECC00"},
        "accent": "#FACC15",
    },
    "NOR": {
        "name_en": "Norway", "name_bn": "নরওয়ে", "emoji": "🇳🇴",
        "capital_bn": "অসলো", "capital_ll": [10.75, 59.91], "center": [8.47, 60.47],
        "flag": {"type": "solid", "bg": "#BA0C2F", "fg": "#00205B"},
        "accent": "#EF4444",
    },
    "FIN": {
        "name_en": "Finland", "name_bn": "ফিনল্যান্ড", "emoji": "🇫🇮",
        "capital_bn": "হেলসিঙ্কি", "capital_ll": [24.94, 60.17], "center": [25.75, 61.92],
        "flag": {"type": "solid", "bg": "#FFFFFF", "fg": "#003580"},
        "accent": "#3B82F6",
    },
    "DZA": {
        "name_en": "Algeria", "name_bn": "আলজেরিয়া", "emoji": "🇩🇿",
        "capital_bn": "আলজিয়ার্স", "capital_ll": [3.06, 36.75], "center": [1.66, 28.03],
        "flag": {"type": "v_tri", "c": ["#006233", "#FFFFFF", "#D21034"]},
        "accent": "#22C55E",
    },
    "LBY": {
        "name_en": "Libya", "name_bn": "লিবিয়া", "emoji": "🇱🇾",
        "capital_bn": "ত্রিপোলি", "capital_ll": [13.19, 32.89], "center": [17.23, 26.34],
        "flag": {"type": "h_tri", "c": ["#E70013", "#111111", "#239E46"]},
        "accent": "#22C55E",
    },
}

# Region presets for instant cinematic camera framing [lon, lat, zoom_scale]
CAMERA_PRESETS: dict[str, dict[str, float]] = {
    "world": {"lon": 20.0, "lat": 20.0, "zoom": 1.05},
    "south_asia": {"lon": 84.5, "lat": 23.0, "zoom": 4.2},
    "bangladesh": {"lon": 90.35, "lat": 23.68, "zoom": 13.5},
    "india": {"lon": 79.5, "lat": 22.8, "zoom": 4.8},
    "asia": {"lon": 96.0, "lat": 32.0, "zoom": 2.2},
    "europe": {"lon": 14.0, "lat": 51.0, "zoom": 4.0},
    "middle_east": {"lon": 45.0, "lat": 29.0, "zoom": 4.2},
    "americas": {"lon": -78.0, "lat": 10.0, "zoom": 1.7},
    "south_america": {"lon": -59.0, "lat": -16.0, "zoom": 2.9},
    "north_america": {"lon": -98.0, "lat": 41.0, "zoom": 2.4},
    "africa": {"lon": 20.0, "lat": 4.0, "zoom": 2.2},
    "east_asia": {"lon": 115.0, "lat": 34.0, "zoom": 3.0},
}

# Keyword -> ISO-3 matching for both English and Bangla text
COUNTRY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("BGD", ("bangladesh", "বাংলাদেশ", "ঢাকা", "গোপালগঞ্জ", "বঙ্গোপসাগর", "পদ্মা", "লাল-সবুজ")),
    ("IND", ("india", "ভারত", "দিল্লি", "কলকাতা", "ইন্ডিয়া")),
    ("PAK", ("pakistan", "পাকিস্তান", "ইসলামাবাদ", "করাচি")),
    ("CHN", ("china", "চীন", "বেইজিং", "চায়না")),
    ("USA", ("usa", "america", "আমেরিকা", "যুক্তরাষ্ট্র", "ওয়াশিংটন", "মার্কিন")),
    ("RUS", ("russia", "রাশিয়া", "মস্কো")),
    ("DEU", ("germany", "জার্মানি", "বার্লিন")),
    ("GBR", ("britain", "uk", "england", "ব্রিটেন", "যুক্তরাজ্য", "লন্ডন")),
    ("FRA", ("france", "ফ্রান্স", "প্যারিস")),
    ("BRA", ("brazil", "ব্রাজিল")),
    ("JPN", ("japan", "জাপান", "টোকিও")),
    ("KOR", ("south korea", "দক্ষিণ কোরিয়া", "সিউল")),
    ("PRK", ("north korea", "উত্তর কোরিয়া")),
    ("IRN", ("iran", "ইরান", "তেহরান")),
    ("ISR", ("israel", "ইসরায়েল")),
    ("TUR", ("turkey", "তুরস্ক")),
    ("SAU", ("saudi", "সৌদি")),
    ("EGY", ("egypt", "মিশর")),
    ("AUS", ("australia", "অস্ট্রেলিয়া")),
    ("CAN", ("canada", "কানাডা")),
    ("MMR", ("myanmar", "মিয়ানমার")),
    ("NPL", ("nepal", "নেপাল")),
    ("LKA", ("sri lanka", "শ্রীলঙ্কা")),
    ("AFG", ("afghanistan", "আফগানিস্তান")),
    ("ITA", ("italy", "ইতালি", "ভ্যাটিকান")),
    ("UKR", ("ukraine", "ইউক্রেন")),
    ("ESP", ("spain", "স্পেন")),
    ("IDN", ("indonesia", "ইন্দোনেশিয়া")),
    ("MEX", ("mexico", "মেক্সিকো")),
    ("ARG", ("argentina", "আর্জেন্টিনা")),
]

# Stylized Bangladesh major river network polylines [lon, lat] for monsoon/delta VFX
BANGLADESH_RIVERS: list[list[list[float]]] = [
    [[88.08, 24.65], [88.62, 24.36], [89.25, 24.08], [89.78, 23.82], [90.22, 23.48], [90.58, 23.18], [90.68, 22.65]],  # Padma
    [[89.72, 25.92], [89.78, 25.12], [89.80, 24.35], [89.78, 23.82]],  # Jamuna
    [[91.68, 24.89], [91.15, 24.48], [90.82, 24.02], [90.58, 23.18], [90.85, 22.40]],  # Meghna
    [[89.05, 26.25], [89.38, 25.68], [89.66, 25.24]],  # Teesta
    [[91.82, 22.68], [91.78, 22.34], [91.76, 22.18]],  # Karnaphuli
]


def _ring_centroid(ring: list[list[float]]) -> tuple[float, float]:
    if not ring:
        return (0.0, 0.0)
    sx = sum(pt[0] for pt in ring)
    sy = sum(pt[1] for pt in ring)
    n = max(1, len(ring))
    return (sx / n, sy / n)


def _deterministic_palette(iso_code: str) -> dict[str, str]:
    """Generate a cohesive flag-like palette for countries not explicitly listed in COUNTRY_META."""
    h = sum(ord(c) * (i + 3) for i, c in enumerate(iso_code or "XXX"))
    triples = [
        ("#1D4ED8", "#F8FAFC", "#DC2626"),
        ("#047857", "#FDE047", "#DC2626"),
        ("#B91C1C", "#F8FAFC", "#1E3A8A"),
        ("#0F766E", "#F8FAFC", "#F59E0B"),
        ("#15803D", "#F8FAFC", "#111827"),
        ("#CA8A04", "#111827", "#DC2626"),
    ]
    c0, c1, c2 = triples[h % len(triples)]
    kind = "h_tri" if h % 2 == 0 else "v_tri"
    return {"type": kind, "c": [c0, c1, c2]}  # type: ignore[return-value]


@lru_cache(maxsize=1)
def load_compact_world_atlas() -> dict[str, Any]:
    """Load and compact the offline Natural Earth GeoJSON atlas for fast embedding into Playwright HTML."""
    countries: list[dict[str, Any]] = []
    if WORLD_GEOJSON_PATH.exists():
        raw = json.loads(WORLD_GEOJSON_PATH.read_text(encoding="utf-8"))
        for feat in raw.get("features") or []:
            iso = str(feat.get("id") or "").upper()
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            if not iso or iso == "-99":
                continue

            # Round coordinates to 1 decimal place (~11km) — crisp at 1080x1920 & super lightweight (~140KB)
            rings_list: list[list[list[float]]] = []
            if gtype == "Polygon":
                for ring in coords[:1]:
                    if len(ring) >= 3:
                        rings_list.append([[round(float(x), 2), round(float(y), 2)] for x, y in ring])
            elif gtype == "MultiPolygon":
                # Keep largest polygons so tiny distant islands don't bloat payload
                sorted_polys = sorted(coords, key=lambda p: len(p[0]) if p else 0, reverse=True)
                for poly in sorted_polys[:8]:
                    if poly and len(poly[0]) >= 3:
                        rings_list.append([[round(float(x), 2), round(float(y), 2)] for x, y in poly[0]])
            if not rings_list:
                continue

            meta = COUNTRY_META.get(iso)
            if meta:
                cx, cy = meta["center"]
                name_bn = meta["name_bn"]
                name_en = meta["name_en"]
                emoji = meta["emoji"]
                flag = meta["flag"]
                accent = meta["accent"]
                cap_bn = meta.get("capital_bn", "")
                cap_ll = meta.get("capital_ll", [cx, cy])
            else:
                cx, cy = _ring_centroid(rings_list[0])
                name_en = str(props.get("name") or iso)
                name_bn = name_en
                emoji = "🌍"
                flag = _deterministic_palette(iso)
                accent = flag["c"][0] if isinstance(flag.get("c"), list) else "#38BDF8"
                cap_bn = ""
                cap_ll = [round(cx, 2), round(cy, 2)]

            countries.append(
                {
                    "id": iso,
                    "n": name_bn,
                    "en": name_en,
                    "em": emoji,
                    "c": [round(float(cx), 2), round(float(cy), 2)],
                    "cap": cap_bn,
                    "cap_ll": [round(float(cap_ll[0]), 2), round(float(cap_ll[1]), 2)],
                    "a": accent,
                    "f": flag,
                    "r": rings_list,
                }
            )
    return {
        "countries": countries,
        "rivers_bd": BANGLADESH_RIVERS,
    }


def extract_mentioned_countries(text: str, limit: int = 5) -> list[str]:
    """Extract ordered ISO-3 country codes mentioned in Bangla or English text."""
    low = (text or "").lower()
    found: list[str] = []
    for iso, kws in COUNTRY_KEYWORDS:
        if any(k in low for k in kws):
            if iso not in found:
                found.append(iso)
            if len(found) >= limit:
                break
    return found


def get_country_label(iso: str, lang: str = "bn") -> str:
    """Return localized country name."""
    meta = COUNTRY_META.get(iso.upper())
    if not meta:
        return iso.upper()
    return meta["name_bn"] if lang == "bn" else meta["name_en"]


def get_country_emoji(iso: str) -> str:
    """Return flag emoji for an ISO-3 country code."""
    meta = COUNTRY_META.get(iso.upper())
    return str(meta["emoji"]) if meta else "🌍"


def camera_for_country(iso: str, default_zoom: float = 5.5) -> dict[str, float]:
    """Compute a smooth map camera preset centered on a country ISO-3 code."""
    iso_u = (iso or "").upper()
    if iso_u == "BGD":
        return {"lon": 90.35, "lat": 23.68, "zoom": max(default_zoom, 11.5)}
    if iso_u == "IND":
        return {"lon": 79.0, "lat": 22.8, "zoom": 4.6}
    if iso_u == "CHN":
        return {"lon": 103.5, "lat": 35.0, "zoom": 3.1}
    if iso_u == "USA":
        return {"lon": -96.5, "lat": 39.0, "zoom": 2.7}
    if iso_u == "RUS":
        return {"lon": 88.0, "lat": 60.0, "zoom": 1.9}
    if iso_u == "BRA":
        return {"lon": -52.0, "lat": -14.2, "zoom": 3.2}
    if iso_u in ("DEU", "FRA", "GBR", "ITA", "ESP", "POL"):
        return {"lon": 10.0, "lat": 50.5, "zoom": 5.2}
    meta = COUNTRY_META.get(iso_u)
    if meta:
        lon, lat = meta["center"]
        return {"lon": float(lon), "lat": float(lat), "zoom": default_zoom}
    return dict(CAMERA_PRESETS["world"])


def interpolate_camera(c1: dict[str, float], c2: dict[str, float], t: float) -> dict[str, float]:
    """Smoothly interpolate camera lon/lat/zoom using cosine easing."""
    u = max(0.0, min(1.0, t))
    e = 0.5 - 0.5 * math.cos(math.pi * u)
    return {
        "lon": c1["lon"] + (c2["lon"] - c1["lon"]) * e,
        "lat": c1["lat"] + (c2["lat"] - c1["lat"]) * e,
        "zoom": c1["zoom"] + (c2["zoom"] - c1["zoom"]) * e,
    }
