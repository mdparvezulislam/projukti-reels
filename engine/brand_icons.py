"""Voice-synced Brand & Tool Icon engine using Simple Icons CDN (3,200+ free official SVGs, locally cached).

When narration or on-screen cards mention ChatGPT, Gemini, GitHub, Python, Roblox, NVIDIA, Linux,
Apple, Docker, ElevenLabs, etc., this module resolves crisp official monochrome/colored SVGs,
caches them under `assets/vfx/brands/`, and returns inline-ready data URIs for HTML templates.
"""

from __future__ import annotations

import base64
import re
import threading
from pathlib import Path
from typing import Any

import httpx

from core.config import settings

BRAND_DIR = settings.assets_dir / "vfx" / "brands"
_LOCK = threading.Lock()
_MISS_SET: set[str] = set()

# Curated alias -> (simple_icons_slug, display_label, accent_hex)
BRAND_CATALOG: list[tuple[tuple[str, ...], str, str, str]] = [
    (("chatgpt", "gpt-4", "gpt-5", "gpt4", "gpt5", "openai", "চ্যাটজিপিটি", "চ্যাট জিপিটি", "ওপেনএআই"), "openai", "ChatGPT", "#10A37F"),
    (("gemini", "জেমিনি", "জেমিনাই"), "googlegemini", "Gemini", "#4285F4"),
    (("claude", "anthropic", "ক্লড", "অ্যানথ্রপিক"), "anthropic", "Claude", "#D97757"),
    (("deepseek", "ডিপসিক"), "deepseek", "DeepSeek", "#4D6BFE"),
    (("perplexity", "পারপ্লেক্সিটি"), "perplexity", "Perplexity", "#20B2AA"),
    (("elevenlabs", "eleven labs", "ইলেভেনল্যাবস", "ইলেভেন ল্যাবস"), "elevenlabs", "ElevenLabs", "#FFFFFF"),
    (("huggingface", "hugging face", "হাগিংফেস"), "huggingface", "HuggingFace", "#FFD21E"),
    (("ollama", "ওলামা"), "ollama", "Ollama", "#FFFFFF"),
    (("pytorch", "পাইটর্চ"), "pytorch", "PyTorch", "#EE4C2C"),
    (("github", "গিটহাব"), "github", "GitHub", "#FFFFFF"),
    (("git ", "git\n", "git-", "গিট "), "git", "Git", "#F05032"),
    (("python", "পাইথন"), "python", "Python", "#3776AB"),
    (("javascript", "জাভাস্ক্রিপ্ট"), "javascript", "JavaScript", "#F7DF1E"),
    (("typescript", "টাইপস্ক্রিপ্ট"), "typescript", "TypeScript", "#3178C6"),
    (("react", "রিঅ্যাক্ট"), "react", "React", "#61DAFB"),
    (("next.js", "nextjs", "নেক্সট জেএস"), "nextdotjs", "Next.js", "#FFFFFF"),
    (("node.js", "nodejs", "নোড জেএস"), "nodedotjs", "Node.js", "#5FA04E"),
    (("rust", "রাস্ট"), "rust", "Rust", "#FFFFFF"),
    (("docker", "ডকার"), "docker", "Docker", "#2496ED"),
    (("cursor", "কার্সর"), "cursor", "Cursor", "#FFFFFF"),
    (("vs code", "vscode", "visual studio code"), "visualstudiocode", "VS Code", "#007ACC"),
    (("linux", "লিনাক্স"), "linux", "Linux", "#FCC624"),
    (("ubuntu", "উবুন্টু"), "ubuntu", "Ubuntu", "#E95420"),
    (("windows", "উইন্ডোজ"), "windows", "Windows", "#0078D4"),
    (("macos", "macbook", "iphone", "ipad", "apple", "অ্যাপল", "আইফোন", "ম্যাকবুক", "ম্যাকওএস"), "apple", "Apple", "#FFFFFF"),
    (("android", "অ্যান্ড্রয়েড"), "android", "Android", "#3DDC84"),
    (("nvidia", "cuda", "এনভিডিয়া", "এনভিডিয়া"), "nvidia", "NVIDIA", "#76B900"),
    (("amd", "রাইজেন", "ryzen"), "amd", "AMD", "#ED1C24"),
    (("intel", "ইন্টেল"), "intel", "Intel", "#0071C5"),
    (("roblox", "রবলক্স"), "roblox", "Roblox", "#FFFFFF"),
    (("google", "গুগল"), "google", "Google", "#4285F4"),
    (("youtube", "ইউটিউব"), "youtube", "YouTube", "#FF0000"),
    (("facebook", "ফেসবুক"), "facebook", "#0866FF", "#0866FF"),
    (("instagram", "ইনস্টাগ্রাম"), "instagram", "Instagram", "#E4405F"),
    (("tiktok", "টিকটক"), "tiktok", "TikTok", "#FFFFFF"),
    (("whatsapp", "হোয়াটসঅ্যাপ", "হোয়াটসঅ্যাপ"), "whatsapp", "WhatsApp", "#25D366"),
    (("telegram", "টেলিগ্রাম"), "telegram", "Telegram", "#26A5E4"),
    (("discord", "ডিসকর্ড"), "discord", "Discord", "#5865F2"),
    (("meta ", "মেটা "), "meta", "Meta", "#0467DF"),
    (("notion", "নোশন"), "notion", "Notion", "#FFFFFF"),
    (("cloudflare", "ক্লাউডফ্লেয়ার"), "cloudflare", "Cloudflare", "#F38020"),
    (("supabase", "সুপাবেস"), "supabase", "Supabase", "#3FCF8E"),
    (("vercel", "ভার্সেল"), "vercel", "Vercel", "#FFFFFF"),
    (("firebase", "ফায়ারবেস"), "firebase", "Firebase", "#DD2C00"),
    (("arduino", "আর্ডুইনো"), "arduino", "Arduino", "#00878F"),
    (("esp32", "espressif"), "espressif", "ESP32", "#E7352C"),
    (("nasa", "নাসা"), "nasa", "NASA", "#E03C31"),
    (("spacex", "স্পেসএক্স", "starship"), "spacex", "SpaceX", "#FFFFFF"),
    (("chrome", "ক্রোম"), "googlechrome", "Chrome", "#4285F4"),
    (("ffmpeg",), "ffmpeg", "FFmpeg", "#007808"),
    (("wordpress",), "wordpress", "WordPress", "#21759B"),
]
# Fix Facebook tuple label typo cleanly
BRAND_CATALOG = [
    (aliases, slug, ("Facebook" if slug == "facebook" else label), color)
    for aliases, slug, label, color in BRAND_CATALOG
]


def _svg_to_data_uri(svg_path: Path) -> str:
    try:
        raw = svg_path.read_bytes()
        if b"<svg" not in raw:
            return ""
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:image/svg+xml;base64,{b64}"
    except Exception:
        return ""


def ensure_brand_icon_svg(slug: str, color_hex: str = "#FFFFFF", allow_download: bool = True) -> Path | None:
    """Return local cached Simple Icons SVG path, downloading on demand (free, zero API key)."""
    clean_slug = re.sub(r"[^a-z0-9]", "", (slug or "").lower())
    clean_col = re.sub(r"[^a-fA-F0-9]", "", (color_hex or "FFFFFF")).upper() or "FFFFFF"
    if not clean_slug:
        return None
    BRAND_DIR.mkdir(parents=True, exist_ok=True)
    out_svg = BRAND_DIR / f"{clean_slug}_{clean_col}.svg"
    if out_svg.exists() and out_svg.stat().st_size > 80:
        return out_svg
    if not allow_download:
        return None
    cache_key = f"{clean_slug}_{clean_col}"
    with _LOCK:
        if cache_key in _MISS_SET:
            return None
        url = f"https://cdn.simpleicons.org/{clean_slug}/{clean_col}"
        try:
            with httpx.Client(timeout=5.0, follow_redirects=True) as client:
                resp = client.get(url, headers={"User-Agent": "ProjuktiReels/1.0"})
            if resp.status_code == 200 and b"<svg" in resp.content[:400]:
                out_svg.write_bytes(resp.content)
                return out_svg
            _MISS_SET.add(cache_key)
        except Exception:
            pass
    return None


def detect_scene_brands(
    text: str,
    max_icons: int = 3,
    allow_download: bool = True,
) -> list[dict[str, Any]]:
    """Detect brand/tool mentions in a scene's text & return ready-to-render SVG badge dicts."""
    hay = f" {(text or '').lower()} "
    if not hay.strip():
        return []
    found: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    for aliases, slug, label, color in BRAND_CATALOG:
        if slug in seen_slugs:
            continue
        matched = False
        for alias in aliases:
            a_low = alias.lower()
            if a_low.isascii() and a_low.strip().isalpha() and len(a_low.strip()) <= 5:
                if re.search(rf"(?<![a-z0-9]){re.escape(a_low.strip())}(?![a-z0-9])", hay):
                    matched = True
                    break
            elif a_low in hay:
                matched = True
                break
        if not matched:
            continue
        seen_slugs.add(slug)
        svg_path = ensure_brand_icon_svg(slug, color_hex=color, allow_download=allow_download)
        data_uri = _svg_to_data_uri(svg_path) if svg_path else ""
        found.append(
            {
                "slug": slug,
                "label": label,
                "color": color,
                "svg_path": str(svg_path) if svg_path else "",
                "data_uri": data_uri,
            }
        )
        if len(found) >= max_icons:
            break
    return found
