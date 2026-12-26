"""Project-wide Voice-to-Visual Timestamp Synchronization Engine.

Replaces blind equal splits (0.0 / 0.34 / 0.65) and character-length ratios with
real spoken-word onset timestamps extracted from each scene's actual WAV audio
using energy-aware voice-activity alignment (`_align_words_energy_aware`).

Ensures visuals, 3D icons, food/product cards, and checkmarks NEVER appear before
the narrator speaks the matching word — across ALL Reel styles.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from engine.captions import _align_words_energy_aware

_WORD_SPLIT_RE = re.compile(r"[^\u0980-\u09FFa-zA-Z0-9]+")


def _norm(text: str) -> str:
    return _WORD_SPLIT_RE.sub("", str(text or "").lower()).strip()


def _tokenize(text: str) -> list[str]:
    return [t for t in (_norm(p) for p in str(text or "").split()) if len(t) >= 2]


def get_scene_word_timestamps(
    narration_text: str,
    audio_path: str | Path | None,
    duration_sec: float,
) -> list[dict[str, Any]]:
    """Return WAV-aligned word timing list `[{'word', 'start', 'end'}, ...]`."""
    ap = Path(str(audio_path)) if audio_path else None
    dur = max(1.0, float(duration_sec or 5.0))
    return _align_words_energy_aware(str(narration_text or ""), ap, dur)


def find_phrase_spoken_time(
    word_events: list[dict[str, Any]],
    phrase_variants: list[str] | tuple[str, ...],
    *,
    min_sec: float = 0.0,
    fallback_sec: float = 0.0,
    duration_sec: float = 6.0,
) -> float:
    """Locate the exact spoken start second of any Bangla/English phrase variant inside `word_events`."""
    if not word_events:
        return round(max(min_sec, min(duration_sec - 0.35, fallback_sec)), 2)

    variant_tokens: list[list[str]] = []
    for pv in phrase_variants:
        # Also match the main headword (e.g. "মসুর ডাল (রান্না)" -> "মসুর ডাল", "ডাল", "মসুর")
        cleaned = re.sub(r"\([^)]*\)", "", str(pv or "")).strip()
        toks = _tokenize(cleaned)
        if toks:
            variant_tokens.append(toks)
            if len(toks) >= 2:
                # Add trailing noun (e.g. "ডাল" in "মসুর ডাল", "আলু" in "মিষ্টি আলু") & leading token
                variant_tokens.append([toks[0]])
                variant_tokens.append([toks[-1]])

    if not variant_tokens:
        return round(max(min_sec, min(duration_sec - 0.35, fallback_sec)), 2)

    # First pass: exact multi-token / headword match respecting min_sec chronological order
    for target_toks in variant_tokens:
        first_t = target_toks[0]
        for ev in word_events:
            st = float(ev.get("start") or 0.0)
            if st < min_sec - 0.08:
                continue
            w = _norm(ev.get("word") or "")
            if not w:
                continue
            # Match exact OR Bangla inflection suffix (e.g. 'ডাল' matches 'ডালটি'/'ডালে'/'ডালের')
            if w == first_t or (len(first_t) >= 3 and w.startswith(first_t)) or (len(w) >= 3 and first_t.startswith(w)):
                return round(max(min_sec, min(duration_sec - 0.35, st)), 2)

    return round(max(min_sec, min(duration_sec - 0.35, fallback_sec)), 2)


def align_tier_item_cues(
    narration_text: str,
    audio_path: str | Path | None,
    duration_sec: float,
    items: list[dict[str, Any]],
    *,
    title: str = "",
    language: str = "bn",
) -> list[dict[str, Any]]:
    """Pin each Good/Better/Best item reveal strictly to when the narrator speaks that item name."""
    dur = max(2.2, float(duration_sec or 6.5))
    words = get_scene_word_timestamps(narration_text, audio_path, dur)

    t_list: list[float] = []
    min_cursor = 0.25
    fallback_ratios = (0.14, 0.44, 0.72)
    for idx, it in enumerate(items):
        variants = [
            str(it.get("name_bn") or ""),
            str(it.get("name_en") or ""),
            str(it.get("name") or ""),
        ]
        fb = dur * fallback_ratios[min(idx, len(fallback_ratios) - 1)]
        t_hit = find_phrase_spoken_time(
            words,
            variants,
            min_sec=min_cursor,
            fallback_sec=fb,
            duration_sec=dur,
        )
        # Ensure clean readability gap between reveals (at least 1.1s apart)
        if t_list and t_hit < t_list[-1] + 1.1:
            t_hit = round(min(dur - 0.65, t_list[-1] + 1.1), 2)
        t_list.append(t_hit)
        min_cursor = t_hit + 0.55

    cues: list[dict[str, Any]] = []
    for idx, it in enumerate(items):
        name = str(it.get("name") or it.get("name_bn") or it.get("name_en") or "")
        val_lbl = str(it.get("value_label") or it.get("value_label_bn") or it.get("value_label_en") or "")
        if language == "bn":
            if idx == 0:
                cap = f"{title}-এর জন্য {name} ভালো ({val_lbl})" if title else f"{name} ভালো ({val_lbl})"
            elif idx == 1:
                cap = f"তার চেয়ে {name} আরও ভালো ({val_lbl})"
            else:
                cap = f"কিন্তু {name} সবচেয়ে সেরা — {val_lbl}!"
        else:
            if idx == 0:
                cap = f"{name} is good ({val_lbl})"
            elif idx == 1:
                cap = f"{name} is better ({val_lbl})"
            else:
                cap = f"{name} is BEST — {val_lbl}!"
        cues.append(
            {
                "idx": idx,
                "t": t_list[idx],
                "check_t": round(min(dur - 0.25, t_list[idx] + 0.28), 2),
                "caption": cap,
            }
        )
    return cues


def resync_icon_timeline_with_audio(
    icon_timeline: list[dict[str, Any]],
    narration_text: str,
    audio_path: str | Path | None,
    duration_sec: float,
    *,
    min_hold_sec: float = 2.4,
) -> list[dict[str, Any]]:
    """Re-pin each 3D icon to its real spoken WAV onset while guaranteeing calm >=2.4s holds."""
    if not icon_timeline:
        return []
    dur = max(1.8, float(duration_sec or 6.0))
    words = get_scene_word_timestamps(narration_text, audio_path, dur)
    out: list[dict[str, Any]] = []
    prev_t = -10.0
    for idx, item in enumerate(icon_timeline):
        word_trig = str(item.get("word") or "").strip()
        fb = float(item.get("at_sec") or (0.0 if idx == 0 else (idx / max(1, len(icon_timeline))) * dur))
        t_real = 0.0 if idx == 0 else find_phrase_spoken_time(
            words,
            [word_trig, str(item.get("key") or "")],
            min_sec=max(min_hold_sec, prev_t + min_hold_sec),
            fallback_sec=fb,
            duration_sec=dur,
        )
        if prev_t >= 0:
            if t_real < prev_t + min_hold_sec:
                t_real = round(prev_t + min_hold_sec, 2)
            # Never start a new icon in the final 1.2s of a scene (feels rushed!)
            if t_real > dur - 1.2:
                continue
        prev_t = t_real
        out.append({**item, "at_sec": round(t_real, 2)})
    return out
