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
        return _file_to_uri(vp)
    out_jpg = cache_dir / f"{vp.stem}_{tag}.jpg"
    if not out_jpg.exists() or out_jpg.stat().st_size < 2000:
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{max(0.0, seek_sec):.2f}",
            "-i", str(vp),
            "-frames:v", "1",
            "-vf", "scale=1080:-2:force_original_aspect_ratio=decrease",
            "-q:v", "3",
            str(out_jpg),
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=15)
            if res.returncode != 0 or not out_jpg.exists() or out_jpg.stat().st_size < 2000:
                # Retry from 0.1s for very short clips
                cmd_retry = list(cmd)
                cmd_retry[5] = "0.10"
                subprocess.run(cmd_retry, capture_output=True, timeout=15)
        except Exception:
            return ""
    return _file_to_uri(out_jpg)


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
    norm = blob.translate(EN_DIGITS)
    patterns = [
        r"(\d+(?:\.\d+)?\s*(?:%|শতাংশ))",
        r"((?:20\d{2}|19\d{2}))",
        r"(\$\s*\d+(?:\.\d+)?\s*[MBKmbk]?)",
        r"(\d+(?:\.\d+)?\s*(?:মিলিয়ন|বিলিয়ন|কোটি|লাখ|হাজার|গুণ|দিন|মাস|বছর|ঘণ্টা|মিনিট|সেকেন্ড))",
        r"(\d+(?:,\d+)*(?:\.\d+)?\+?\s*(?:mg|g|km|MB|GB|TB|Hz|mAh|x|X)?)",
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


def _extract_concise_points(narration: str, headline: str, subtext: str, max_items: int = 3) -> list[str]:
    """Distill 2-3 crisp editorial points (3-6 words each) from real narration without walls of text."""
    raw_chunks = [
        p.strip(" .।,;:—-")
        for p in re.split(r"[।.!?;\n]+", str(narration or ""))
        if p.strip(" .।,;:—-")
    ]
    points: list[str] = []
    for ch in raw_chunks:
        ws = ch.split()
        if len(ws) < 3:
            continue
        snippet = " ".join(ws[:7]).strip(" ,;—-")
        if snippet and snippet.lower() not in {p.lower() for p in points}:
            points.append(snippet)
        if len(points) >= max_items:
            break
    if len(points) < max_items and subtext.strip():
        sub_clean = subtext.strip(" .।,")
        if sub_clean.lower() not in {p.lower() for p in points}:
            points.append(" ".join(sub_clean.split()[:6]))
    if len(points) < max_items and headline.strip():
        h_clean = headline.strip(" .।,")
        if h_clean.lower() not in {p.lower() for p in points}:
            points.insert(0, " ".join(h_clean.split()[:6]))
    return points[:max_items]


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
) -> tuple[str, int]:
    """Select hybrid Demo 2 (cinema) + Demo 1 (Vox paper) mode with zero adjacent repeats."""
    tpl = str(scene.get("template_type") or "")
    if idx == 0:
        return "cinema_hook", paper_cursor
    if idx == total - 1 and total >= 3:
        return "paper_cta", paper_cursor
    if total >= 5 and idx == total // 2:
        return "cinema_peak", paper_cursor

    # Semantic hints first (only if it does not repeat previous layout)
    preferred = ""
    head_low = f"{scene.get('on_screen_headline') or ''} {scene.get('on_screen_subtext') or ''}".lower()
    if tpl == "comparison_split_card" or any(w in head_low for w in ("বনাম", "vs", "ঝুঁকি", "সতর্ক", "চ্যালেঞ্জ", "আগে")):
        preferred = "paper_split"
    elif tpl == "metric_counter_card" or re.search(r"[\d০-৯]{2,}|%", head_low):
        preferred = "paper_stat"
    elif idx == 1:
        preferred = "paper_lead"

    if preferred and preferred != prev_mode:
        return preferred, paper_cursor

    for _ in range(len(PAPER_ROTATION)):
        cand = PAPER_ROTATION[paper_cursor % len(PAPER_ROTATION)]
        paper_cursor += 1
        if cand != prev_mode:
            return cand, paper_cursor
    return "paper_lead", paper_cursor + 1


def direct_vox_editorial_scenes(
    scenes: list[dict[str, Any]],
    title: str,
    genre: str = "tech",
    language: str = "bn",
    *,
    studio_name: str = "PROJUKTI REELS",
    issue_no: int = 1,
    photo_cache_dir: Path | None = None,
) -> dict[int, dict[str, Any]]:
    """Build complete scene-by-scene stage payloads for `vox_editorial` hybrid reels."""
    total = len(scenes)
    cat_map = CATEGORY_LABELS_BN if language == "bn" else CATEGORY_LABELS_EN
    category_label = cat_map.get(genre, "টেক ব্রিফিং" if language == "bn" else "TECH BRIEFING")

    plan: dict[int, dict[str, Any]] = {}
    prev_mode = ""
    paper_cursor = 0
    trans_cycle = ("smoothleft", "dissolve", "wiperight", "smoothup", "smoothleft")

    for idx, sc in enumerate(scenes):
        order_no = int(sc["order_no"])
        dur = max(3.2, float(sc.get("duration_sec") or 6.0))
        head = re.sub(r"#\w+", "", str(sc.get("on_screen_headline") or title)).strip()
        sub = re.sub(r"#\w+", "", str(sc.get("on_screen_subtext") or "")).strip()
        narr = str(sc.get("narration_text") or "").strip()
        audio_p = Path(str(sc["audio_path"])) if sc.get("audio_path") else None
        word_events = _align_words_energy_aware(narr, audio_p, dur)

        mode, paper_cursor = _choose_scene_mode(idx, total, sc, prev_mode, paper_cursor)
        prev_mode = mode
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
            "lead_line": points[0] if points else (sub or head),
            "quote_line": " ".join((narr.split("।")[0] if "।" in narr else narr).split()[:12]).strip(),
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
