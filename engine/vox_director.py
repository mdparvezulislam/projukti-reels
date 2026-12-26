"""Dynamic Vox Warm Paper Editorial + MagnatesMedia Cinema Hook Hybrid director.

Alternates between:
- Full-bleed graded live HD cinema scenes (Scene 1 hook + midpoint dramatic peak)
- Warm tactile cream newspaper editorial scenes (paper_lead, paper_stat, paper_split,
  paper_timeline, paper_quote, paper_cta) with real extracted photo clippings,
  animated yellow highlighter sweeps, and audio-synced sequential reveals.

Zero cartoon/toy emojis, zero generic dark boxes, zero consecutive duplicate layouts.
"""

from __future__ import annotations

import base64
import re
import subprocess
from pathlib import Path
from typing import Any

import httpx

from core.config import settings
from core.runtime import get_runtime_setting
from engine.captions import _align_words_energy_aware

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
EN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

CATEGORY_LABELS_BN: dict[str, str] = {
    "tech": "টেক ব্রিফিং",
    "news": "বিশ্ব সংবাদ",
    "story": "স্পেশাল স্টোরি",
    "tutorial": "প্রো গাইড",
    "health": "স্বাস্থ্য তথ্য",
    "science": "বিজ্ঞান আপডেট",
    "sports": "স্পোর্টস ফ্যাক্ট",
    "cyber": "সাইবার অ্যালার্ট",
}

CATEGORY_LABELS_EN: dict[str, str] = {
    "tech": "TECH BRIEFING",
    "news": "WORLD REPORT",
    "story": "DEEP STORY",
    "tutorial": "PRO GUIDE",
    "health": "HEALTH FACT",
    "science": "SCIENCE DESK",
    "sports": "SPORTS DESK",
    "cyber": "CYBER ALERT",
}

PAPER_ROTATION: tuple[str, ...] = (
    "paper_lead",
    "paper_stat",
    "paper_split",
    "paper_timeline",
    "paper_quote",
)


def _fmt_num(val: int, language: str) -> str:
    s = f"{val:02d}"
    return s.translate(BN_DIGITS) if language == "bn" else s


def _file_to_uri(path: Path) -> str:
    if not path.exists() or path.stat().st_size < 500:
        return ""
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


_PHOTO_STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "showing", "show", "scene", "image",
    "photo", "view", "close", "closeup", "shot", "dark", "light", "bright", "screen", "graphic",
    "person", "people", "using", "into", "over", "under", "very", "new", "modern", "while",
    "inside", "outside", "outdoors", "indoors", "section", "bubble", "notification", "alert",
    "locked", "securely", "flashing", "long", "heavy", "digital", "error", "loss",
}

_TOPIC_PHOTO_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("bank", "branch", "queue", "counter", "ব্যাংক", "শাখা", "নগদ", "বিকাশ", "রকেট"), "modern office building finance"),
    (("atm", "cash", "card", "এটিএম", "টাকা", "বুথ", "লেনদেন"), "atm cash machine"),
    (("webb", "telescope", "galaxy", "nebula", "cosmos", "nasa", "spacex", "rocket", "orbit", "mars", "moon", "জেমস ওয়েব", "টেলিস্কোপ", "মহাকাশ", "মহাবিশ্ব", "গ্যালাক্সি", "নক্ষত্র", "নাসা", "গ্রহ", "তারা"), "deep space galaxy nebula stars"),
    (("quantum", "physics", "atom", "fusion", "কোয়ান্টাম", "বিজ্ঞান", "গবেষণা"), "science laboratory physics"),
    (("server", "data center", "cloud", "rack", "সার্ভার", "ক্লাউড"), "server room data center"),
    (("vault", "lock", "door", "security", "cyber", "hack", "phishing", "malware", "সাইবার", "হ্যাকার", "হামলা", "পাসওয়ার্ড", "তালা", "প্রতারণা"), "cybersecurity digital lock"),
    (("image search", "vision", "camera", "lens", "ছবি", "সার্চ", "ক্যামেরা", "ভিশন"), "camera lens macro photography"),
    (("coding", "code", "developer", "python", "javascript", "linux", "esp32", "arduino", "chip", "pcb", "কোডিং", "প্রোগ্রাম", "সার্কিট", "চিপ"), "software coding screen"),
    (("smartphone", "mobile", "phone", "app", "মোবাইল", "ফোন", "অ্যাপ"), "smartphone technology"),
    (("ai", "robot", "neural", "artificial", "gemini", "claude", "openai", "deepseek", "llm", "এআই", "রোবট", "বুদ্ধিমত্তা", "মডেল"), "futuristic artificial intelligence"),
    (("health", "food", "vitamin", "nutrition", "protein", "doctor", "স্বাস্থ্য", "পুষ্টি", "খাবার", "ভিটামিন"), "healthy food nutrition"),
    (("cricket", "football", "sport", "match", "goal", "ক্রিকেট", "ফুটবল", "খেলা", "ম্যাচ"), "stadium sports match"),
    (("map", "globe", "world", "country", "border", "মানচিত্র", "পৃথিবী", "দেশ"), "world map earth globe"),
    (("discipline", "focus", "habit", "workout", "gym", "ডিসিপ্লিন", "ফোকাস", "অভ্যাস", "ব্যায়াম"), "running sunrise motivation"),
)

_NATURE_MISMATCH_TAGS = {
    "river", "lake", "boat", "forest", "nature", "pond", "marsh", "canoe", "duck", "grass", "meadow",
    "love", "couple", "bridge", "wedding", "heart", "romance", "romantic", "valentine", "flower",
    "chroma", "chromakey", "greenscreen", "green-screen",
}


def _is_chroma_green_video(video_path: Path) -> bool:
    """Reject bright chroma-key / solid neon-green screen stock clips."""
    try:
        res = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", "1.0", "-i", str(video_path), "-frames:v", "1", "-vf", "scale=64:64", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            capture_output=True,
            timeout=6,
        )
        raw = res.stdout
        if len(raw) < 64 * 64 * 3:
            return False
        pixels = [raw[i : i + 3] for i in range(0, len(raw) - 2, 3)]
        green_hits = sum(1 for r, g, b in pixels if g > 145 and g > r * 1.45 and g > b * 1.45)
        return (green_hits / max(1, len(pixels))) > 0.22
    except Exception:
        return False


def _photo_queries_from_prompt(prompt: str, narration: str = "") -> list[str]:
    """Build concise, high-precision Pixabay photo search queries from a scene prompt."""
    clean = re.sub(r"[^A-Za-z0-9\s]", " ", str(prompt or "")).lower()
    words = [w for w in clean.split() if len(w) >= 3 and w not in _PHOTO_STOP_WORDS]
    queries: list[str] = []
    blob = f"{prompt} {narration}".lower()
    for keys, fallback_q in _TOPIC_PHOTO_HINTS:
        if any(k in blob for k in keys) and fallback_q not in queries:
            queries.append(fallback_q)
    if len(words) >= 2:
        q_raw = " ".join(words[:3])
        if q_raw not in queries and not (words[0] == "bank" or "bank" in words):
            queries.append(q_raw)
    elif words and words[0] != "bank":
        queries.append(words[0])
    if "technology office" not in queries:
        queries.append("technology office")
    return queries[:4]


def fetch_editorial_photo_uri(
    visual_prompt: str,
    narration: str,
    cache_dir: Path,
    *,
    tag: str = "s01",
    used_urls: set[str] | None = None,
) -> str:
    """Fetch a unique, razor-sharp, topic-accurate real photograph from Pixabay for Vox paper clippings."""
    api_key = get_runtime_setting("PIXABAY_API_KEY", settings.pixabay_api_key).strip()
    if not api_key:
        return ""
    cache_dir.mkdir(parents=True, exist_ok=True)
    seen = used_urls if used_urls is not None else set()
    queries = _photo_queries_from_prompt(visual_prompt, narration)
    try:
        with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=True) as client:
            for q in queries:
                resp = client.get(
                    "https://pixabay.com/api/",
                    params={
                        "key": api_key,
                        "q": q,
                        "image_type": "photo",
                        "per_page": 12,
                        "safesearch": "true",
                        "editors_choice": "false",
                    },
                )
                if resp.status_code != 200:
                    continue
                hits = (resp.json() or {}).get("hits") or []
                for hit in hits:
                    img_url = str(hit.get("largeImageURL") or hit.get("webformatURL") or "").strip()
                    if not img_url or img_url in seen:
                        continue
                    # Avoid tiny thumbnails or illustrations/vectors that look cartoonish
                    if str(hit.get("type") or "photo") not in {"photo", ""}:
                        continue
                    if int(hit.get("imageWidth") or 0) < 640:
                        continue
                    tags_set = {t.strip().lower() for t in str(hit.get("tags") or "").split(",")}
                    if tags_set & _NATURE_MISMATCH_TAGS and any(k in q for k in ("finance", "bank", "office", "atm", "cyber", "server")):
                        continue
                    out_jpg = cache_dir / f"pixphoto_{hit.get('id')}_{tag}.jpg"
                    if not out_jpg.exists() or out_jpg.stat().st_size < 4000:
                        img_r = client.get(img_url)
                        if img_r.status_code != 200 or len(img_r.content) < 4000:
                            continue
                        out_jpg.write_bytes(img_r.content)
                    if _is_bad_clip_frame(out_jpg):
                        out_jpg.unlink(missing_ok=True)
                        continue
                    seen.add(img_url)
                    return _file_to_uri(out_jpg)
    except Exception:
        return ""
    return ""


def _is_bad_clip_frame(img_path: Path) -> bool:
    """Reject chroma-key green screens, flat single-color graphics, or near-blank frames."""
    try:
        from PIL import Image, ImageStat

        with Image.open(img_path) as im:
            rgb = im.convert("RGB").resize((96, 96))
            stat = ImageStat.Stat(rgb)
            stddev = sum(stat.stddev) / 3.0
            if stddev < 16.0:
                return True
            pixels = list(rgb.get_flattened_data() if hasattr(rgb, "get_flattened_data") else rgb.getdata())
            total = len(pixels)
            green_screen = sum(
                1 for r, g, b in pixels if g > 145 and g - r > 55 and g - b > 55
            )
            if green_screen / total > 0.22:
                return True
            # Reject overly flat dominant single-color vectors (e.g., solid red/white slides)
            bins: dict[tuple[int, int, int], int] = {}
            for r, g, b in pixels:
                k = (r // 24, g // 24, b // 24)
                bins[k] = bins.get(k, 0) + 1
            if max(bins.values()) / total > 0.68:
                return True
    except Exception:
        return False
    return False


def extract_clip_photo_uri(
    video_path: str | Path | None,
    cache_dir: Path,
    *,
    tag: str = "frame",
    seek_sec: float = 0.85,
) -> str:
    """Extract a crisp single high-res JPEG frame from a real stock video for paper clippings."""
    if not video_path:
        return ""
    vp = Path(str(video_path))
    if not vp.exists():
        return ""
    cache_dir.mkdir(parents=True, exist_ok=True)
    if vp.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
        return "" if _is_bad_clip_frame(vp) else _file_to_uri(vp)
    out_jpg = cache_dir / f"{vp.stem}_{tag}.jpg"
    for candidate_seek in (max(0.0, seek_sec), 2.1, 0.12):
        if out_jpg.exists() and out_jpg.stat().st_size >= 2000 and candidate_seek == max(0.0, seek_sec):
            if not _is_bad_clip_frame(out_jpg):
                return _file_to_uri(out_jpg)
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{candidate_seek:.2f}",
            "-i", str(vp),
            "-frames:v", "1",
            "-vf", "scale=1080:-2:force_original_aspect_ratio=decrease",
            "-q:v", "3",
            str(out_jpg),
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=15)
            if res.returncode == 0 and out_jpg.exists() and out_jpg.stat().st_size >= 2000:
                if not _is_bad_clip_frame(out_jpg):
                    return _file_to_uri(out_jpg)
        except Exception:
            continue
    return ""


def _split_highlight_headline(headline: str) -> dict[str, str]:
    """Split a crisp editorial headline into (lead, highlight, tail) for yellow marker sweep."""
    cleaned = re.sub(r"#\w+", "", str(headline or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    words = cleaned.split()
    if not words:
        return {"lead": "", "mark": "", "tail": ""}
    if len(words) <= 2:
        return {"lead": "", "mark": cleaned, "tail": ""}
    if len(words) == 3:
        return {"lead": words[0], "mark": f"{words[1]} {words[2]}", "tail": ""}
    if len(words) == 4:
        return {"lead": f"{words[0]} {words[1]}", "mark": f"{words[2]} {words[3]}", "tail": ""}
    # Keep highlighter band focused on the core 2-3 punchy words
    mid_end = min(len(words), 4)
    return {
        "lead": " ".join(words[:1]),
        "mark": " ".join(words[1:mid_end]),
        "tail": " ".join(words[mid_end:]),
    }


def _extract_stat_token(headline: str, subtext: str, narration: str, order_no: int, language: str) -> dict[str, str]:
    """Pull a genuine numeric stat from the scene text, or fall back to an editorial chapter number."""
    blob = f"{headline} {subtext} {narration}"
    # Strip news channel brand names containing '24' / '২৪' so they are never treated as statistics
    blob = re.sub(r"(?:নিউজ\s*২৪|News\s*24|24\s*Live)", " ", blob, flags=re.IGNORECASE)
    norm = blob.translate(EN_DIGITS)
    patterns = [
        r"(\d+(?:\.\d+)?\s*(?:%|শতাংশ))",
        r"((?:20\d{2}|19\d{2}))",
        r"(\$\s*\d+(?:\.\d+)?\s*[MBKmbk]?)",
        r"(\d+(?:\.\d+)?\s*(?:মিলিয়ন|বিলিয়ন|কোটি|লাখ|হাজার|গুণ|দিন|মাস|বছর|ঘণ্টা|মিনিট|সেকেন্ড))",
        r"(\d+(?:,\d+)*(?:\.\d+)?\+?\s*(?:mg|g|km|MB|GB|TB|Hz|mAh|x|X))",
    ]
    for pat in patterns:
        m = re.search(pat, norm)
        if m:
            raw = m.group(1).strip()
            if len(raw) <= 12:
                disp = raw.translate(BN_DIGITS) if (language == "bn" and not re.search(r"[A-Za-z$]", raw)) else raw
                unit_lbl = "মূল পরিসংখ্যান" if language == "bn" else "KEY FIGURE"
                return {"value": disp, "label": unit_lbl, "is_real_stat": "1"}
    return {
        "value": _fmt_num(order_no, language),
        "label": "মূল পয়েন্ট" if language == "bn" else "KEY POINT",
        "is_real_stat": "0",
    }


_BN_DANGLING_TAIL = {
    "ও", "এবং", "আর", "কিন্তু", "তবে", "যে", "যা", "যার", "যাকে", "যারা", "তাক", "আজ", "একটি", "একটা",
    "এই", "সেই", "ওই", "তার", "তাদের", "আমাদের", "আপনার", "থেকে", "দিয়ে", "দিয়ে", "করে", "করা", "হবে",
    "হয়", "হয়", "হলো", "হচ্ছে", "জন্য", "সাথে", "শুরু", "নিয়ে", "নিয়ে", "পর", "আগে", "মধ্যে", "উপর",
    "কে", "তে", "এর", "এখন", "ঠিক", "খুব", "অনেক", "and", "or", "the", "a", "an", "to", "of", "for",
    "with", "from", "in", "on", "at", "by", "as", "is", "are", "was", "that", "this",
}


def _clean_phrase_tail(text: str) -> str:
    words = [w.strip(" ,;—-") for w in str(text or "").split() if w.strip(" ,;—-")]
    while len(words) > 3 and words[-1].lower() in _BN_DANGLING_TAIL:
        words.pop()
    return " ".join(words).strip(" ,;—-")


def _token_overlap(a: str, b: str) -> float:
    ta = {w.lower().strip(".,!?।;:") for w in str(a or "").split() if len(w.strip(".,!?।;:")) >= 2}
    tb = {w.lower().strip(".,!?।;:") for w in str(b or "").split() if len(w.strip(".,!?।;:")) >= 2}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(1, min(len(ta), len(tb)))


def _extract_concise_points(narration: str, headline: str, subtext: str, max_items: int = 3) -> list[str]:
    """Distill 2-3 crisp editorial points without duplicating the headline or truncating mid-clause."""
    raw_chunks = [
        p.strip(" .।,;:—-")
        for p in re.split(r"[।.!?;\n]+", str(narration or ""))
        if p.strip(" .।,;:—-")
    ]
    head_clean = re.sub(r"#\w+", "", str(headline or "")).strip(" .।,")
    sub_clean = re.sub(r"#\w+", "", str(subtext or "")).strip(" .।,")
    points: list[str] = []

    def _is_dup(cand: str) -> bool:
        if not cand or len(cand.split()) < 2:
            return True
        if _token_overlap(cand, head_clean) >= 0.65:
            return True
        return any(_token_overlap(cand, existing) >= 0.72 for existing in points)

    for ch in raw_chunks:
        ws = ch.split()
        if len(ws) < 3:
            continue
        snippet = _clean_phrase_tail(ch if len(ws) <= 9 else " ".join(ws[:9]))
        if _is_dup(snippet):
            # Try a secondary clause split on commas before discarding
            for sub_part in ch.split(","):
                sp = _clean_phrase_tail(sub_part.strip(" .।,;:—-"))
                if 3 <= len(sp.split()) <= 9 and not _is_dup(sp):
                    points.append(sp)
                    break
            continue
        points.append(snippet)
        if len(points) >= max_items:
            break

    if len(points) < max_items and sub_clean and not _is_dup(sub_clean):
        sp = _clean_phrase_tail(" ".join(sub_clean.split()[:9]))
        if sp and not _is_dup(sp):
            points.append(sp)
    return points[:max_items]


def fetch_editorial_video_clip(
    visual_prompt: str,
    narration: str,
    cache_dir: Path,
    *,
    tag: str = "s01",
    used_urls: set[str] | None = None,
    min_duration: int = 5,
) -> Path | None:
    """Fetch a unique, topic-accurate real HD video clip from Pixabay Video API."""
    api_key = get_runtime_setting("PIXABAY_API_KEY", settings.pixabay_api_key).strip()
    if not api_key:
        return None
    cache_dir.mkdir(parents=True, exist_ok=True)
    seen = used_urls if used_urls is not None else set()
    queries = _photo_queries_from_prompt(visual_prompt, narration)
    try:
        with httpx.Client(timeout=18.0, follow_redirects=True) as client:
            for q in queries:
                try:
                    resp = client.get(
                        "https://pixabay.com/api/videos/",
                        params={
                            "key": api_key,
                            "q": q,
                            "video_type": "film",
                            "per_page": 10,
                            "safesearch": "true",
                        },
                    )
                    if resp.status_code != 200:
                        continue
                    hits = resp.json().get("hits") or []
                    is_finance_query = any(w in q for w in ("office", "finance", "atm", "cyber", "server", "technology", "ai", "computer"))
                    for hit in hits:
                        tags = str(hit.get("tags") or "").lower()
                        tag_words = {t.strip() for t in tags.split(",")}
                        if "green screen" in tags or "chroma" in tags or "chromakey" in tags:
                            continue
                        if is_finance_query and (tag_words & _NATURE_MISMATCH_TAGS):
                            continue
                        dur_h = int(hit.get("duration") or 0)
                        if dur_h < min_duration:
                            continue
                        vids = hit.get("videos") or {}
                        cand = vids.get("medium") or vids.get("large") or vids.get("small") or {}
                        vurl = str(cand.get("url") or "").strip()
                        if not vurl or vurl in seen:
                            continue
                        # Avoid huge 40MB+ raw downloads; prefer crisp 720p/1080p stream
                        sz = int(cand.get("size") or 0)
                        if sz > 18_000_000 and (vids.get("small") or {}).get("url"):
                            cand = vids["small"]
                            vurl = str(cand.get("url") or "").strip()
                        vid_r = client.get(vurl, timeout=22.0)
                        if vid_r.status_code != 200 or len(vid_r.content) < 40_000:
                            continue
                        out_p = cache_dir / f"{tag}_{hit.get('id')}.mp4"
                        out_p.write_bytes(vid_r.content)
                        if _is_chroma_green_video(out_p):
                            out_p.unlink(missing_ok=True)
                            seen.add(vurl)
                            continue
                        seen.add(vurl)
                        return out_p
                except Exception:
                    continue
    except Exception:
        return None
    return None


def _pick_split_pair(headline: str, subtext: str, narration: str, language: str) -> tuple[dict[str, str], dict[str, str]]:
    """Build concise Left/Right editorial comparison cards from real scene text."""
    pts = _extract_concise_points(narration, headline, subtext, max_items=2)
    left_txt = pts[0] if len(pts) >= 1 else (subtext or headline)
    right_txt = pts[1] if len(pts) >= 2 else (headline if headline != left_txt else subtext)
    low = f"{headline} {subtext} {narration}".lower()
    is_risk_pair = any(
        w in low for w in ("সতর্ক", "ঝুঁকি", "হুমকি", "ক্ষতি", "সমস্যা", "ফাঁদ", "উদ্বেগ", "risk", "warn", "threat", "danger")
    )
    if is_risk_pair:
        left_tag = "ঝুঁকি / উদ্বেগ" if language == "bn" else "THE CONCERN"
        right_tag = "সমাধান / পদক্ষেপ" if language == "bn" else "WHAT MATTERS"
        left_tone, right_tone = "danger", "highlight"
    else:
        left_tag = "পটভূমি" if language == "bn" else "CONTEXT"
        right_tag = "মূল প্রভাব" if language == "bn" else "KEY IMPACT"
        left_tone, right_tone = "ink", "highlight"
    return (
        {"tag": left_tag, "text": left_txt[:72], "tone": left_tone},
        {"tag": right_tag, "text": right_txt[:72], "tone": right_tone},
    )


def _short_eyebrow(subtext: str, category_label: str) -> str:
    s = str(subtext or "").strip(" .।,")
    if s and len(s.split()) <= 4 and len(s) <= 28:
        return s
    return category_label


def _build_vox_sub_cues(mode: str, scene_dur: float, n_items: int, word_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute audio-synced subtle animation timestamps & whisper-soft SFX cues."""
    safe_dur = max(2.8, float(scene_dur))
    cues: list[dict[str, Any]] = []
    if mode in {"cinema_hook", "cinema_peak"}:
        cues.append({"at": 0.08, "t": 0.08, "sfx": "woosh", "role": "chapter"})
        cues.append({"at": round(min(1.4, safe_dur * 0.25), 2), "t": round(min(1.4, safe_dur * 0.25), 2), "sfx": "tick", "role": "headline"})
        return cues

    cues.append({"at": 0.06, "t": 0.06, "sfx": "page_flip", "role": "enter"})
    cues.append({"at": 0.42, "t": 0.42, "sfx": "pop", "role": "highlight"})
    if n_items >= 2:
        # Spread remaining reveals evenly along real spoken audio duration
        span_start = min(safe_dur * 0.24, 1.35)
        span_end = max(span_start + 1.0, safe_dur * 0.78)
        for idx in range(n_items):
            t_val = span_start + ((span_end - span_start) * idx / max(1, n_items - 1))
            if word_events and len(word_events) >= n_items * 2:
                ev_i = min(len(word_events) - 1, int(round((idx + 0.35) * len(word_events) / n_items)))
                ev_t = float(word_events[ev_i].get("start") or t_val)
                if 0.65 <= ev_t <= safe_dur - 0.6:
                    t_val = ev_t
            cues.append({"at": round(t_val, 2), "t": round(t_val, 2), "sfx": "tick" if idx > 0 else "pop", "role": f"item_{idx}"})
    return cues


def _choose_scene_mode(
    idx: int,
    total: int,
    scene: dict[str, Any],
    prev_mode: str,
    paper_cursor: int,
    used_modes: set[str] | None = None,
) -> tuple[str, int]:
    """Select hybrid Demo 2 (cinema) + Demo 1 (Vox paper) mode with maximum variety & zero adjacent repeats."""
    tpl = str(scene.get("template_type") or "")
    used = used_modes if used_modes is not None else set()
    if idx == 0:
        return "cinema_hook", paper_cursor
    if idx == total - 1 and total >= 3:
        return "paper_cta", paper_cursor
    if total >= 5 and idx == total // 2:
        return "cinema_peak", paper_cursor

    # Semantic hints first (prefer layouts not already used in this Reel!)
    preferred = ""
    head_low = f"{scene.get('on_screen_headline') or ''} {scene.get('on_screen_subtext') or ''}".lower()
    if idx == 1:
        preferred = "paper_lead"
    elif idx == total - 2 and total >= 6:
        preferred = "paper_timeline" if "paper_timeline" not in used else "paper_quote"
    elif tpl == "comparison_split_card" or any(w in head_low for w in ("বনাম", "vs", "ঝুঁকি", "সতর্ক", "চ্যালেঞ্জ", "আগে")):
        preferred = "paper_split"
    elif tpl == "metric_counter_card" or re.search(r"[\d০-৯]{2,}|%", head_low):
        preferred = "paper_stat"

    if preferred and preferred != prev_mode and preferred not in used:
        return preferred, paper_cursor

    # Prefer unused paper modes first so an 8-scene reel uses ALL distinct editorial layouts!
    for cand in PAPER_ROTATION:
        if cand != prev_mode and cand not in used:
            return cand, paper_cursor + 1

    for _ in range(len(PAPER_ROTATION)):
        cand = PAPER_ROTATION[paper_cursor % len(PAPER_ROTATION)]
        paper_cursor += 1
        if cand != prev_mode:
            return cand, paper_cursor
    return "paper_lead", paper_cursor + 1


def _resolve_smart_category_label(title: str, genre: str, language: str) -> str:
    """Pick an accurate editorial desk badge from the actual story subject."""
    low = str(title or "").lower()
    if any(k in low for k in ("সাইবার", "হ্যাকার", "হামলা", "তথ্য ফাঁস", "পাসওয়ার্ড", "cyber", "hack", "breach", "backdoor")):
        return "সাইবার অ্যালার্ট" if language == "bn" else "CYBER ALERT"
    if any(k in low for k in ("নাসা", "মহাকাশ", "স্পেসএক্স", "গ্রহাণু", "nasa", "space", "webb", "roman")):
        return "বিজ্ঞান ও মহাকাশ" if language == "bn" else "SPACE DESK"
    if any(k in low for k in ("ব্যাংক", "নগদ", "বিকাশ", "অর্থনীতি", "bank", "economy", "payment")):
        return "অর্থ ও সাইবার" if language == "bn" else "FINANCE DESK"
    if any(k in low for k in ("ক্রিকেট", "ফুটবল", "খেলা", "cricket", "football", "sports")):
        return "স্পোর্টস ডেস্ক" if language == "bn" else "SPORTS DESK"
    if any(k in low for k in ("এআই", "জেমিনি", "চ্যাটজিপিটি", "ক্লড", "gemini", "claude", "openai", "chatgpt")):
        return "এআই ও প্রযুক্তি" if language == "bn" else "AI BRIEFING"
    cat_map = CATEGORY_LABELS_BN if language == "bn" else CATEGORY_LABELS_EN
    return cat_map.get(genre, "টেক ব্রিফিং" if language == "bn" else "TECH BRIEFING")


def direct_vox_editorial_scenes(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str = "tech",
    language: str = "bn",
    *,
    studio_name: str = "PROJUKTI REELS",
    issue_no: int = 1,
    photo_cache_dir: Path | None = None,
    fetch_photos: bool = False,
) -> dict[int, dict[str, Any]]:
    """Build complete scene-by-scene stage payloads for `vox_editorial` hybrid reels."""
    total = len(scenes)
    category_label = _resolve_smart_category_label(title, genre, language)

    plan: dict[int, dict[str, Any]] = {}
    prev_mode = ""
    paper_cursor = 0
    used_modes: set[str] = set()
    used_photo_urls: set[str] = set()
    trans_cycle = ("smoothleft", "dissolve", "wiperight", "smoothup", "smoothleft")

    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        dur = max(3.2, float(sc.get("duration_sec") or 6.0))
        head = re.sub(r"#\w+", "", str(sc.get("on_screen_headline") or title)).strip()
        sub = re.sub(r"#\w+", "", str(sc.get("on_screen_subtext") or "")).strip()
        narr = str(sc.get("narration_text") or "").strip()
        audio_p = Path(str(sc["audio_path"])) if sc.get("audio_path") else None
        word_events = _align_words_energy_aware(narr, audio_p, dur)

        mode, paper_cursor = _choose_scene_mode(idx, total, sc, prev_mode, paper_cursor, used_modes=used_modes)
        prev_mode = mode
        used_modes.add(mode)
        is_cinema = mode in {"cinema_hook", "cinema_peak"}
        hl_parts = _split_highlight_headline(head or title)
        eyebrow = _short_eyebrow(sub, category_label)

        stat = _extract_stat_token(head, sub, narr, order_no, language)
        points = _extract_concise_points(narr, head, sub, max_items=3)
        split_left, split_right = _pick_split_pair(head, sub, narr, language)

        # Bar chart percentage visually varies by position/context (grounded 48..92 range)
        bar_pct = 58 + ((order_no * 13 + idx * 7) % 34)
        photo_tilt = -2.4 if order_no % 2 == 0 else 2.2
        photo_uri = ""
        if photo_cache_dir is not None and not is_cinema:
            if fetch_photos:
                photo_uri = fetch_editorial_photo_uri(
                    str(sc.get("visual_prompt") or head or title),
                    narr,
                    photo_cache_dir,
                    tag=f"s{order_no:02d}",
                    used_urls=used_photo_urls,
                )
            if not photo_uri:
                seek_a = 0.65 + (idx % 3) * 0.75
                src_vis = sc.get("source_clip_path") or sc.get("visual_path")
                if src_vis and str(src_vis).endswith((".mp4", ".mov", ".jpg", ".jpeg", ".png")):
                    photo_uri = extract_clip_photo_uri(src_vis, photo_cache_dir, tag=f"s{order_no:02d}", seek_sec=seek_a)

        n_items = 3 if mode == "paper_timeline" else (2 if mode == "paper_split" else 1)
        sub_cues = _build_vox_sub_cues(mode, dur, n_items, word_events)
        reveal_times = [float(c["at"]) for c in sub_cues if str(c.get("role", "")).startswith("item_")]
        while len(reveal_times) < max(3, n_items):
            reveal_times.append(round(0.65 + len(reveal_times) * 1.15, 2))

        cta_prompt = (
            "আপনার মতামত কমেন্টে লিখুন"
            if language == "bn"
            else "Drop your thoughts in the comments"
        )
        cta_sub = (
            "এমন আরও তথ্যবহুল ভিডিও পেতে ফলো করুন"
            if language == "bn"
            else "Follow for more clear, verified breakdowns"
        )
        progress_pct = int(round(((idx + 1) / max(1, total)) * 100))
        prev_pct = int(round((idx / max(1, total)) * 100))

        # Slight editorial accent variation across scenes (stays inside cohesive Vox palette!)
        accent_hex = "#D93829" if idx % 3 != 2 else "#1D4ED8"
        if is_cinema:
            accent_hex = "#F5B841" if mode == "cinema_hook" else "#F2543D"

        # Build a clean non-duplicate lead line for paper_lead / paper_stat
        lead_line = next(
            (p for p in points if p.strip().lower() != (head or "").strip().lower()),
            sub if (sub and sub.strip().lower() != (head or "").strip().lower()) else "",
        )
        if not lead_line:
            lead_line = " ".join(narr.split()[:8]).strip(" .।,")

        # Clean complete clause for pull-quote (never leave hanging word like "সবচেয়ে")
        first_sent = (narr.split("।")[0] if "।" in narr else narr).strip(" .।,")
        sent_words = first_sent.split()
        if len(sent_words) <= 13:
            quote_clean = first_sent
        elif "," in first_sent and 4 <= len(first_sent.split(",")[0].split()) <= 12:
            quote_clean = first_sent.split(",")[0].strip()
        else:
            quote_clean = " ".join(sent_words[:10]).rstrip(",") + "…"

        plan[order_no] = {
            "stage_mode": mode,
            "is_cinema": is_cinema,
            "duration_sec": dur,
            "order_no": order_no,
            "order_label": _fmt_num(order_no, language),
            "total_scenes": total,
            "total_label": _fmt_num(total, language),
            "issue_label": f"#{issue_no}",
            "studio_name": studio_name.upper(),
            "category_label": category_label,
            "eyebrow": eyebrow,
            "headline": head or title,
            "hl_lead": hl_parts["lead"],
            "hl_mark": hl_parts["mark"],
            "hl_tail": hl_parts["tail"],
            "subtext": sub if sub and sub != head else "",
            "lead_line": lead_line,
            "quote_line": quote_clean,
            "stat": stat,
            "bar_pct": bar_pct,
            "points": points,
            "split_left": split_left,
            "split_right": split_right,
            "reveal_times": reveal_times,
            "photo_uri": photo_uri,
            "photo_tilt": photo_tilt,
            "photo_caption": eyebrow,
            "cta_prompt": cta_prompt,
            "cta_sub": cta_sub,
            "progress_pct": progress_pct,
            "prev_progress_pct": prev_pct,
            "accent_hex": accent_hex,
            "visual_pack": "keynote_editorial",
            "transition_fx": trans_cycle[idx % len(trans_cycle)],
            "sub_cues": sub_cues,
            "punch_zoom": mode == "cinema_hook",
        }
    return plan
