"""Word-level timestamp alignment (Edge-TTS WordBoundary + mlx-whisper M1 GPU), .ass & Playwright caption overlays."""

from __future__ import annotations

import html
import json
import math
import re
import struct
import wave
from pathlib import Path
from typing import Any, Literal

from playwright.sync_api import sync_playwright

from core.ai_router import heavy_stage_lock
from core.config import settings
from core.db import sqlite_store


def _ass_timestamp(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centis = int(round((seconds - int(seconds)) * 100))
    if centis >= 100:
        secs += 1
        centis = 0
    return f"{hrs}:{mins:02d}:{secs:02d}.{centis:02d}"


def _transcribe_mlx_whisper(audio_path: Path, language: str) -> list[dict[str, Any]]:
    """Run local Apple Silicon Metal GPU transcription via mlx-whisper."""
    import mlx_whisper

    with heavy_stage_lock:
        result = mlx_whisper.transcribe(
            str(audio_path),
            path_or_hf_repo="mlx-community/whisper-large-v3-turbo",
            language=language,
            word_timestamps=True,
        )
    words: list[dict[str, Any]] = []
    for seg in result.get("segments", []):
        for w in seg.get("words", []):
            txt = str(w.get("word", "")).strip()
            if txt:
                words.append(
                    {
                        "word": txt,
                        "start": float(w.get("start", 0.0)),
                        "end": float(w.get("end", 0.2)),
                    }
                )
    return words


def _proportional_fallback_words(text: str, duration: float) -> list[dict[str, Any]]:
    """Weight word timing by character length so captions track natural speech cadence."""
    tokens = [t for t in re.split(r"\s+", text.strip()) if t]
    if not tokens:
        return []
    usable = max(0.4, duration - 0.20)
    weights = [max(2, len(t)) for t in tokens]
    total_w = sum(weights)
    cursor = 0.05
    out: list[dict[str, Any]] = []
    for tok, w in zip(tokens, weights, strict=True):
        seg = usable * (w / total_w)
        out.append({"word": tok, "start": round(cursor, 3), "end": round(cursor + seg, 3)})
        cursor += seg
    return out


def _align_words_energy_aware(
    text: str, audio_path: Path | None, duration: float
) -> list[dict[str, Any]]:
    """Align words to voiced WAV energy regions so pauses match Gemini TTS breaths naturally."""
    tokens = [t for t in re.split(r"\s+", text.strip()) if t]
    if not tokens or not audio_path or not audio_path.exists() or audio_path.suffix.lower() != ".wav":
        return _proportional_fallback_words(text, duration)

    try:
        with wave.open(str(audio_path), "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            if sw != 2 or sr <= 0 or n_frames < int(sr * 0.25):
                return _proportional_fallback_words(text, duration)
            pcm = wf.readframes(n_frames)
    except Exception:
        return _proportional_fallback_words(text, duration)

    step = max(1, int(sr * 0.025))  # 25ms energy frames
    total_samples = len(pcm) // (2 * n_ch)
    energies: list[float] = []
    for i in range(0, total_samples, step):
        end_i = min(total_samples, i + step)
        if end_i <= i:
            break
        acc = 0.0
        cnt = end_i - i
        for s in range(i, end_i):
            val = struct.unpack_from("<h", pcm, s * 2 * n_ch)[0] / 32768.0
            acc += val * val
        energies.append(math.sqrt(acc / max(1, cnt)))

    if not energies:
        return _proportional_fallback_words(text, duration)

    peak = max(energies)
    if peak < 0.015:
        return _proportional_fallback_words(text, duration)

    thresh = max(0.012, peak * 0.075)
    frame_sec = step / sr
    # Merge short dips (< 150ms) inside active speech regions
    active = [e >= thresh for e in energies]
    min_gap_frames = max(4, int(0.15 / frame_sec))
    i = 0
    while i < len(active):
        if not active[i]:
            j = i
            while j < len(active) and not active[j]:
                j += 1
            if i > 0 and j < len(active) and (j - i) < min_gap_frames:
                for k in range(i, j):
                    active[k] = True
            i = j
        else:
            i += 1

    # Collect monotonic active timestamps normalized over total voiced frames
    voiced_indices = [idx for idx, flag in enumerate(active) if flag]
    if len(voiced_indices) < max(6, len(tokens)):
        return _proportional_fallback_words(text, duration)

    weights = [max(2, len(re.sub(r"[।,.?!—\-]", "", t))) for t in tokens]
    total_w = sum(weights)
    out: list[dict[str, Any]] = []
    w_cursor = 0.0
    n_voiced = len(voiced_indices)
    for idx_t, (tok, w) in enumerate(zip(tokens, weights, strict=True)):
        frac_start = w_cursor / total_w
        w_cursor += w
        frac_end = w_cursor / total_w
        v_start_pos = min(n_voiced - 1, int(frac_start * n_voiced))
        v_end_pos = min(n_voiced - 1, max(v_start_pos, int(frac_end * n_voiced) - 1))
        st = max(0.0, min(duration - 0.08, voiced_indices[v_start_pos] * frame_sec))
        en = min(duration - 0.02, (voiced_indices[v_end_pos] + 1) * frame_sec)
        if idx_t == 0 and st < 0.25:
            st = 0.04
        out.append({"word": tok, "start": round(st, 3), "end": round(max(st + 0.09, en), 3)})
    return out


def collect_timeline_words(
    script_id: int, use_mlx_whisper: bool = False
) -> tuple[list[dict[str, Any]], str]:
    """Assemble global timeline word list across all scenes of a script."""
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    if not script:
        raise ValueError(f"Script {script_id} not found")
    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no ASC", (script_id,)
    )
    lang = "en" if script["language"] == "en" else "bn"

    all_words: list[dict[str, Any]] = []
    cursor_sec = 0.0
    scene_dir = settings.out_dir / "audio" / f"script_{script_id}"

    for scene in scenes:
        order_no = int(scene["order_no"])
        dur = float(scene["duration_sec"])
        audio_path = Path(scene["audio_path"]) if scene.get("audio_path") else None
        words_json = scene_dir / f"scene_{order_no:02d}_words.json"

        clean_narr = re.sub(r"<[^>]{1,32}>", " ", str(scene["narration_text"] or ""))
        clean_narr = re.sub(r"\s+", " ", clean_narr).strip()

        scene_words: list[dict[str, Any]] = []
        if not use_mlx_whisper and words_json.exists():
            try:
                loaded = json.loads(words_json.read_text(encoding="utf-8"))
                orig_tokens = [t for t in re.split(r"\s+", clean_narr) if t]
                if len(loaded) == len(orig_tokens):
                    scene_words = loaded
            except Exception:
                scene_words = []

        if not scene_words and use_mlx_whisper:
            src_clip = Path(scene["source_clip_path"]) if scene.get("source_clip_path") else None
            src_wav = src_clip.with_suffix(".wav") if src_clip else None
            stt_target = (
                src_wav
                if (scene.get("audio_mix_mode") == "source_original" and src_wav and src_wav.exists())
                else audio_path
            )
            if stt_target and stt_target.exists():
                try:
                    scene_words = _transcribe_mlx_whisper(stt_target, lang)
                except Exception:
                    scene_words = []

        if not scene_words:
            scene_words = _align_words_energy_aware(clean_narr, audio_path, dur)

        scene_words = [
            w for w in scene_words
            if not re.match(r"^<[^>]*>$", str(w.get("word") or "").strip())
        ]

        for w in scene_words:
            start_t = cursor_sec + float(w["start"])
            end_t = min(cursor_sec + dur - 0.04, cursor_sec + float(w["end"]))
            all_words.append(
                {
                    "word": w["word"],
                    "start": round(start_t, 3),
                    "end": round(max(start_t + 0.08, end_t), 3),
                    "scene_order": order_no,
                    "scene_end": round(cursor_sec + dur - 0.04, 3),
                }
            )
        cursor_sec += dur

    return all_words, lang


def _build_caption_chunks(
    words: list[dict[str, Any]],
    style_mode: Literal["classic_bottom", "explainer_top"] = "classic_bottom",
) -> list[dict[str, Any]]:
    """Group words into active-highlight caption frames (3 words bottom OR 5-7 word top phrase)."""
    chunks: list[dict[str, Any]] = []
    if not words:
        return chunks

    # Partition strictly by scene_order so words never bleed across scene transitions
    scenes_words: list[list[dict[str, Any]]] = []
    current_group: list[dict[str, Any]] = []
    current_order = words[0].get("scene_order")
    for w in words:
        if w.get("scene_order") != current_order and current_group:
            scenes_words.append(current_group)
            current_group = [w]
            current_order = w.get("scene_order")
        else:
            current_group.append(w)
    if current_group:
        scenes_words.append(current_group)

    for s_idx, s_words in enumerate(scenes_words):
        scene_end = float(s_words[0].get("scene_end", s_words[-1]["end"]))
        if style_mode == "explainer_top":
            # Build crisp 5-6 word phrases breaking naturally on clause punctuation
            phrases: list[list[dict[str, Any]]] = []
            buf: list[dict[str, Any]] = []
            for w in s_words:
                buf.append(w)
                tok = str(w["word"])
                char_len = sum(len(x["word"]) + 1 for x in buf)
                clause_end = tok.endswith(("।", ",", "?", "!", "—", ";"))
                if len(buf) >= 6 or char_len >= 34 or (clause_end and len(buf) >= 3):
                    phrases.append(buf)
                    buf = []
            if buf:
                if phrases and len(buf) == 1 and len(phrases[-1]) <= 6:
                    phrases[-1].extend(buf)
                else:
                    phrases.append(buf)
            grouped = phrases
        else:
            grouped = [s_words[i : i + 3] for i in range(0, len(s_words), 3)]

        for p_idx, chunk in enumerate(grouped):
            if not chunk:
                continue
            chunk_start = chunk[0]["start"]
            if style_mode == "explainer_top" and s_idx == 0 and p_idx == 0:
                chunk_start = 0.0
            next_phrase_start = (
                grouped[p_idx + 1][0]["start"]
                if (style_mode == "explainer_top" and p_idx + 1 < len(grouped))
                else scene_end
            )
            chunk_end = min(scene_end, max(chunk[-1]["end"], next_phrase_start, chunk_start + 0.25))
            for active_idx in range(len(chunk)):
                w_start = chunk_start if active_idx == 0 else chunk[active_idx]["start"]
                w_end = (
                    chunk[active_idx + 1]["start"]
                    if active_idx + 1 < len(chunk)
                    else chunk_end
                )
                w_end = min(scene_end, max(w_end, w_start + 0.10))
                if w_end <= w_start:
                    w_end = w_start + 0.08
                chunks.append(
                    {
                        "start": w_start,
                        "end": w_end,
                        "tokens": [w["word"] for w in chunk],
                        "active_idx": active_idx,
                    }
                )
    return chunks


def build_ass_subtitles(
    script_id: int,
    out_ass: Path | None = None,
    font_scale: float = 1.0,
    margin_v: int = 380,
    use_mlx_whisper: bool = False,
) -> Path:
    """Create Reels/Shorts safe-zone .ass subtitle file with active-word highlight."""
    words, lang = collect_timeline_words(script_id, use_mlx_whisper=use_mlx_whisper)
    target = out_ass or (settings.out_dir / "audio" / f"script_{script_id}" / "captions.ass")
    target.parent.mkdir(parents=True, exist_ok=True)

    font_name = "Noto Sans Bengali" if lang == "bn" else "Inter"
    font_size = int(round(60 * font_scale))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Projukti,{font_name},{font_size},&H00FFFFFF,&H0000E5FF,&H00090D16,&H80090D16,-1,0,0,0,100,100,0,0,1,4,2,2,90,150,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for frame in _build_caption_chunks(words):
        styled = []
        for idx, tok in enumerate(frame["tokens"]):
            safe_tok = tok.replace("{", "").replace("}", "")
            if idx == frame["active_idx"]:
                styled.append(f"{{\\c&H00D4FF&}}{safe_tok}{{\\c&HFFFFFF&}}")
            else:
                styled.append(safe_tok)
        events.append(
            f"Dialogue: 0,{_ass_timestamp(frame['start'])},{_ass_timestamp(frame['end'])},Projukti,,0,0,0,,{' '.join(styled)}"
        )

    target.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return target


def _select_caption_theme(script_id: int) -> dict[str, str]:
    """Choose content-wise caption colors, glow, and pill framing so every video's captions match its topic."""
    script = sqlite_store.query_one("SELECT title, genre, visual_style FROM scripts WHERE id = ?", (script_id,)) or {}
    title_low = str(script.get("title") or "").lower()
    genre = str(script.get("genre") or "tech").lower()
    vstyle = str(script.get("visual_style") or "explainer_clone")

    if vstyle == "deep_dive_long":
        return {
            "active": "#EF4444",
            "glow": "rgba(239, 68, 68, 0.72)",
            "pill_bg": "rgba(12, 5, 7, 0.90)",
            "pill_border": "2px solid rgba(239, 68, 68, 0.50)",
            "stroke": "0px transparent",
            "italic": "normal",
        }
    if vstyle == "blueprint_workbench":
        return {
            "active": "#FF5722",
            "glow": "rgba(255, 87, 34, 0.60)",
            "pill_bg": "transparent",
            "pill_border": "none",
            "stroke": "8px #090D16",
            "italic": "italic",
        }
    if any(k in title_low for k in ("hack", "breach", "suspend", "banned", "warning", "alert", "crash", "হ্যাক", "সতর্ক")):
        return {
            "active": "#FB7185",
            "glow": "rgba(244, 63, 94, 0.65)",
            "pill_bg": "rgba(20, 6, 12, 0.56)",
            "pill_border": "1px solid rgba(251, 113, 133, 0.35)",
            "stroke": "0px transparent",
            "italic": "normal",
        }
    if any(k in title_low for k in ("science", "nasa", "space", "quantum", "bio", "battery", "মহাকাশ", "বিজ্ঞান")):
        return {
            "active": "#34D399",
            "glow": "rgba(16, 185, 129, 0.58)",
            "pill_bg": "rgba(4, 18, 15, 0.50)",
            "pill_border": "1px solid rgba(52, 211, 153, 0.28)",
            "stroke": "0px transparent",
            "italic": "normal",
        }
    if any(k in title_low for k in ("ai", "gpt", "claude", "gemini", "code", "api", "mac", "linux", "এআই", "কোড")):
        return {
            "active": "#22D3EE",
            "glow": "rgba(6, 182, 212, 0.62)",
            "pill_bg": "rgba(6, 16, 28, 0.52)",
            "pill_border": "1px solid rgba(34, 211, 238, 0.28)",
            "stroke": "0px transparent",
            "italic": "normal",
        }
    if genre == "story" or any(k in title_low for k in ("story", "গল্প", "রহস্য")):
        return {
            "active": "#FDE68A",
            "glow": "rgba(245, 158, 11, 0.55)",
            "pill_bg": "rgba(18, 12, 6, 0.52)",
            "pill_border": "1px solid rgba(253, 230, 138, 0.25)",
            "stroke": "0px transparent",
            "italic": "normal",
        }
    return {
        "active": "#F6C851",
        "glow": "rgba(246, 200, 81, 0.58)",
        "pill_bg": "transparent",
        "pill_border": "none",
        "stroke": "0px transparent",
        "italic": "normal",
    }


_PHONETIC_COMMAND_MAP: list[tuple[str, str]] = [
    (r"প্রজেক্টি\s+রিলস", "প্রযুক্তি রিলস"),
    (r"স্ল্যাশ\s+ট্রুথ", "/truth"),
    (r"স্ল্যাশ\s+হিউম্যান", "/human"),
    (r"স্ল্যাশ\s+রেড[-\s]*টিম", "/redteam"),
    (r"স্ল্যাশ\s+ই[-\s]*এল[-\s]*আই[-\s]*টেন", "/eli10"),
    (r"স্ল্যাশ\s+ফিউচার[-\s]*ইউ", "/futureyou"),
    (r"ই[-\s]*এল[-\s]*আই[-\s]*টেন", "/eli10"),
    (r"ফিউচার[-\s]*ইউ", "/futureyou"),
    (r"স্ল্যাশ\s+([a-zA-Z][a-zA-Z0-9_-]{1,20})", r"/\1"),
]

_CMD_TOKEN_RE = re.compile(r"^(?:[`'\"(\[]*)((?:/|--|-)[a-zA-Z][a-zA-Z0-9_.:/-]{1,22})(?:[`'\"),.!?;:\]]*)$")
_EN_TECH_TOKEN_RE = re.compile(r"^(?:[`'\"(\[]*)([A-Za-z][A-Za-z0-9_+.#-]{1,22}|\$\d+(?:\.\d+)?[KMB]?|\d+(?:\.\d+)?(?:Hz|kHz|MHz|GHz|GB|TB|MB|mAh|W|ms|nm|K|x|X))(?:[`'\"),.!?;:\]]*)$")
_COMMON_EN_STOP = {"the", "and", "for", "with", "that", "this", "from", "your", "have", "will", "into", "just", "like", "what", "when", "here", "you", "are", "not", "all", "can", "was", "but", "our", "out", "new", "one", "how", "why", "who", "its", "use", "get", "now"}


def normalize_spoken_commands_in_text(text: str) -> str:
    """Restore phonetic Bangla slash-command spellings back to literal English `/command` text for display."""
    out = text or ""
    for pat, repl in _PHONETIC_COMMAND_MAP:
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    return out


_INLINE_MIXED_RE = re.compile(
    r"(?P<cmd>(?<!\w)(?:/|--)[a-zA-Z][a-zA-Z0-9_.:/-]{1,22})|(?P<en>\b[A-Za-z][A-Za-z0-9_+.#]{1,22}\b|\$\d+(?:\.\d+)?[KMB]?|\d+(?:\.\d+)?(?:Hz|kHz|MHz|GHz|GB|TB|MB|mAh|W|ms|nm|x|X)\b)"
)


def _highlight_token_parts(tok: str, base_cls: str, cmd_cls: str, en_cls: str, is_bilingual_bn: bool) -> str:
    """Highlight `/commands` & English tech words even when attached to Bangla suffixes (e.g. `ChatGPT-তে`)."""
    raw = str(tok or "")
    if not raw:
        return ""
    if _CMD_TOKEN_RE.match(raw):
        return f'<span class="{base_cls} {cmd_cls}">{html.escape(raw)}</span>'.replace('class=" ', 'class="')
    if not is_bilingual_bn:
        return f'<span class="{base_cls}">{html.escape(raw)}</span>' if base_cls else html.escape(raw)

    # Tighten stray space before hyphenated Bangla suffix (e.g. "ElevenLabs -এ" -> "ElevenLabs-এ")
    raw = re.sub(r"([A-Za-z0-9])\s+-([\u0980-\u09FF])", r"\1-\2", raw)
    # Avoid HarfBuzz orphan dotted-circle (◌ে) when a Bengali vowel sign follows '-' right after English text
    raw = re.sub(r"([A-Za-z0-9])-(?=[\u09BE-\u09CC\u09D7])", r"\1-ত", raw)

    parts: list[str] = []
    pos = 0
    for m in _INLINE_MIXED_RE.finditer(raw):
        if m.start() > pos:
            parts.append(html.escape(raw[pos : m.start()]))
        matched = m.group(0)
        if m.group("cmd"):
            parts.append(f'<span class="{cmd_cls}">{html.escape(matched)}</span>')
        elif matched.lower() not in _COMMON_EN_STOP:
            parts.append(f'<span class="{en_cls}">{html.escape(matched)}</span>')
        else:
            parts.append(html.escape(matched))
        pos = m.end()
    if pos < len(raw):
        parts.append(html.escape(raw[pos:]))
    inner = "".join(parts)
    if base_cls:
        return f'<span class="{base_cls}">{inner}</span>'
    return inner


def _format_caption_token_html(tok: str, cls: str, is_bilingual_bn: bool) -> str:
    """Render slash commands & English tech keywords as distinct glowing inline pill badges inside captions."""
    return _highlight_token_parts(tok, cls, "cmd-chip", "en-kw", is_bilingual_bn)


def highlight_inline_keywords_html(text: str, is_bilingual_bn: bool = True) -> str:
    """Highlight `/commands`, CLI flags, and key English tech terms inside card headlines & subtexts."""
    norm = normalize_spoken_commands_in_text(str(text or ""))
    if not norm:
        return ""
    norm = re.sub(r"([A-Za-z0-9])\s+-([\u0980-\u09FF])", r"\1-\2", norm)
    return " ".join(
        _highlight_token_parts(tok, "", "inline-cmd", "inline-en", is_bilingual_bn)
        for tok in norm.split(" ")
    )


def build_caption_overlay_concat(
    script_id: int,
    out_dir: Path,
    total_duration: float,
    font_scale: float = 1.0,
    use_mlx_whisper: bool = False,
    style_mode: Literal["classic_bottom", "explainer_top", "crimson_deepdive_bottom", "vox_editorial_bottom", "threejs_3d_cinema_bottom"] = "classic_bottom",
) -> Path:
    """Render transparent PNG caption frames via Chromium & emit ffconcat."""
    words, lang = collect_timeline_words(script_id, use_mlx_whisper=use_mlx_whisper)
    # Restore literal `/command` chips in Bangla captions when narration used phonetic spellings
    if lang == "bn" and words:
        i = 0
        merged_words: list[dict[str, Any]] = []
        while i < len(words):
            w_cur = dict(words[i])
            if i + 1 < len(words):
                pair = f"{w_cur['word']} {words[i + 1]['word']}"
                norm_pair = normalize_spoken_commands_in_text(pair)
                if norm_pair != pair and norm_pair.startswith("/"):
                    w_cur["word"] = norm_pair
                    w_cur["end"] = words[i + 1]["end"]
                    merged_words.append(w_cur)
                    i += 2
                    continue
            w_cur["word"] = normalize_spoken_commands_in_text(str(w_cur["word"]))
            merged_words.append(w_cur)
            i += 1
        words = merged_words
    chunks = _build_caption_chunks(words, style_mode="explainer_top" if style_mode in {"crimson_deepdive_bottom", "vox_editorial_bottom", "threejs_3d_cinema_bottom"} else style_mode)
    cap_theme = _select_caption_theme(script_id)
    frames_dir = out_dir / "caption_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    fonts_dir = settings.assets_dir / "fonts"
    bn_font = fonts_dir / "HindSiliguri-Bold.ttf" if style_mode in {"explainer_top", "crimson_deepdive_bottom", "vox_editorial_bottom", "threejs_3d_cinema_bottom"} else fonts_dir / "AnekBangla-Variable.ttf"
    if not bn_font.exists():
        bn_font = fonts_dir / "HindSiliguri-Bold.ttf"
    en_font = fonts_dir / "Inter-Variable.ttf"
    bn_src = f"file://{bn_font}" if bn_font.exists() else ""
    en_src = f"file://{en_font}" if en_font.exists() else ""
    is_top = style_mode == "explainer_top"
    is_deepdive = style_mode == "crimson_deepdive_bottom"
    is_vox_cap = style_mode == "vox_editorial_bottom"
    is_three_cap = style_mode == "threejs_3d_cinema_bottom"
    canvas_h = 380 if is_deepdive else (290 if is_top else (330 if is_three_cap else (320 if is_vox_cap else 260)))
    font_px = int(round((58 if is_deepdive else (54 if is_three_cap else (52 if is_vox_cap else (50 if is_top else 54)))) * font_scale))

    # Pull category-matched style pack accent so every reel's caption pill matches its topic & style!
    cap_script = sqlite_store.query_one("SELECT id, title, genre, topic_id FROM scripts WHERE id = ?", (script_id,)) or {}
    cap_cat = ""
    if cap_script.get("topic_id"):
        _trow = sqlite_store.query_one("SELECT category FROM topics WHERE id = ?", (cap_script["topic_id"],))
        cap_cat = str((_trow or {}).get("category") or "")
    try:
        from engine.three_director import resolve_style_pack, resolve_three_world_key

        _wkey = resolve_three_world_key(str(cap_script.get("title") or ""), genre=str(cap_script.get("genre") or "tech"), category=cap_cat)
        _spack = resolve_style_pack(_wkey, issue_no=int(script_id))
        t3_acc = str(_spack.get("caption_accent") or "#F4B400")
        t3_fg = str(_spack.get("caption_text_on_active") or "#141414")
        t3_bg = str(_spack.get("caption_pill_bg") or "rgba(16, 16, 20, 0.92)")
    except Exception:
        t3_acc, t3_fg, t3_bg = "#F4B400", "#141414", "rgba(16, 16, 20, 0.92)"

    if is_three_cap:
        base_css = f"""
        @font-face {{
          font-family: 'CapBN';
          src: url('{bn_src}') format('truetype');
          font-weight: 400 800;
        }}
        @font-face {{
          font-family: 'CapEN';
          src: url('{en_src}') format('truetype');
          font-weight: 400 800;
        }}
        html, body {{
          margin: 0; padding: 0;
          width: 1080px; height: {canvas_h}px;
          background: transparent;
          display: flex; align-items: center; justify-content: center;
          font-family: 'CapBN', 'CapEN', 'Bangla MN', sans-serif;
        }}
        .pill {{
          max-width: 948px;
          padding: 20px 34px;
          background: {t3_bg};
          border: 2px solid color-mix(in srgb, {t3_acc} 38%, rgba(255,255,255,0.16));
          border-radius: 22px;
          box-shadow: 0 16px 42px rgba(0, 0, 0, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.14);
          display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 8px 14px;
          font-size: {font_px}px;
          line-height: 1.32;
          font-weight: 800;
          color: #FFFFFF;
          text-align: center;
        }}
        .spoken {{
          color: #FFFFFF;
        }}
        .active {{
          display: inline-block;
          background: {t3_acc};
          color: {t3_fg};
          padding: 2px 14px 4px;
          border-radius: 10px;
          transform: scale(1.05);
          box-shadow: 0 4px 16px color-mix(in srgb, {t3_acc} 42%, transparent);
        }}
        .upcoming {{
          color: rgba(255, 255, 255, 0.58);
        }}
        .cmd-chip {{
          display: inline-block;
          font-family: ui-monospace, 'SF Mono', 'CapEN', monospace;
          font-size: 0.88em;
          font-weight: 800;
          color: {t3_acc};
          background: color-mix(in srgb, {t3_acc} 16%, transparent);
          border: 1.5px solid {t3_acc};
          border-radius: 10px;
          padding: 0 10px 2px;
        }}
        .cmd-chip.active {{
          background: {t3_acc};
          color: {t3_fg};
        }}
        .en-kw {{
          display: inline-block;
          font-family: 'CapEN', sans-serif;
          font-size: 0.90em;
          font-weight: 800;
          color: {t3_acc};
        }}
        .en-kw.active {{
          color: {t3_fg};
          background: {t3_acc};
          padding: 0 10px 2px;
          border-radius: 10px;
        }}
        """
    elif is_vox_cap:
        base_css = f"""
        @font-face {{
          font-family: 'CapBN';
          src: url('{bn_src}') format('truetype');
          font-weight: 400 800;
        }}
        @font-face {{
          font-family: 'CapEN';
          src: url('{en_src}') format('truetype');
          font-weight: 400 800;
        }}
        html, body {{
          margin: 0; padding: 0;
          width: 1080px; height: {canvas_h}px;
          background: transparent;
          display: flex; align-items: center; justify-content: center;
          font-family: 'CapBN', 'CapEN', 'Bangla MN', sans-serif;
        }}
        .pill {{
          max-width: 960px;
          padding: 10px 18px;
          background: transparent;
          border: none;
          box-shadow: none;
          display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 10px 16px;
          font-size: {font_px}px;
          line-height: 1.32;
          font-weight: 900;
          color: #FFFFFF;
          text-align: center;
          -webkit-text-stroke: 9px rgba(16, 15, 13, 0.95);
          paint-order: stroke fill;
          text-shadow: 0 6px 22px rgba(0, 0, 0, 0.72), 0 2px 6px rgba(0, 0, 0, 0.85);
        }}
        .spoken {{ color: #FFFFFF; }}
        .active {{
          display: inline-block;
          background: transparent;
          color: #FFE033;
          padding: 0 4px;
          border: none;
          transform: scale(1.12) translateY(-2px);
          text-shadow: 0 0 24px rgba(255, 224, 51, 0.72), 0 6px 20px rgba(0, 0, 0, 0.92);
        }}
        .upcoming {{ color: rgba(255, 255, 255, 0.74); }}
        .cmd-chip {{
          display: inline-block;
          font-family: ui-monospace, 'SF Mono', 'CapEN', monospace;
          font-size: 0.92em;
          font-weight: 900;
          color: #FFE033;
          background: transparent;
          border: none;
          padding: 0 4px;
        }}
        .cmd-chip.active {{
          background: transparent;
          color: #FF5A36;
        }}
        .en-kw {{
          display: inline-block;
          font-family: 'CapEN', sans-serif;
          font-size: 0.92em;
          font-weight: 900;
          color: #FFE033;
          background: transparent;
        }}
        .en-kw.active {{
          color: #FFE033;
          background: transparent;
          padding: 0 4px;
          transform: scale(1.12) translateY(-2px);
        }}
        """
    elif is_deepdive:
        base_css = f"""
        @font-face {{
          font-family: 'CapBN';
          src: url('{bn_src}') format('truetype');
          font-weight: 400 800;
        }}
        @font-face {{
          font-family: 'CapEN';
          src: url('{en_src}') format('truetype');
          font-weight: 400 800;
        }}
        html, body {{
          margin: 0; padding: 0;
          width: 1080px; height: {canvas_h}px;
          background: transparent;
          display: flex; align-items: center; justify-content: center;
          font-family: 'CapBN', 'CapEN', 'Bangla MN', sans-serif;
        }}
        .pill {{
          width: 960px;
          min-height: 180px;
          padding: 12px 20px;
          background: transparent;
          border: none;
          box-shadow: none;
          display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 10px 18px;
          font-size: {font_px}px;
          line-height: 1.36;
          font-weight: 900;
          color: #FFFFFF;
          text-align: center;
          -webkit-text-stroke: 9px rgba(6, 9, 16, 0.94);
          paint-order: stroke fill;
          text-shadow: 0 6px 26px rgba(0, 0, 0, 0.92), 0 2px 6px rgba(0, 0, 0, 0.94);
        }}
        .spoken {{ color: #FFFFFF; }}
        .active {{
          display: inline-block;
          transform: scale(1.12) translateY(-2px);
          color: {cap_theme['active']};
          background: transparent;
          text-shadow: 0 0 30px {cap_theme['glow']}, 0 6px 22px rgba(0, 0, 0, 0.95);
        }}
        .upcoming {{ color: rgba(255, 255, 255, 0.72); }}
        .cmd-chip {{
          display: inline-block;
          font-family: ui-monospace, 'SF Mono', 'CapEN', monospace;
          font-size: 0.92em;
          font-weight: 900;
          color: #FDE047;
          background: transparent;
          border: none;
          padding: 0 4px;
        }}
        .cmd-chip.active {{
          background: transparent;
          color: #FF5A36;
          text-shadow: 0 0 30px rgba(255, 90, 54, 0.9), 0 6px 22px rgba(0, 0, 0, 0.95);
        }}
        .en-kw {{
          display: inline-block;
          font-family: 'CapEN', sans-serif;
          font-size: 0.92em;
          font-weight: 900;
          color: #67E8F9;
          background: transparent;
          border: none;
          padding: 0 4px;
        }}
        .en-kw.active {{
          color: {cap_theme['active']};
          background: transparent;
          text-shadow: 0 0 28px {cap_theme['glow']}, 0 6px 22px rgba(0, 0, 0, 0.95);
        }}
        """
    elif is_top:
        base_css = f"""
        @font-face {{
          font-family: 'CapBN';
          src: url('{bn_src}') format('truetype');
          font-weight: 400 800;
        }}
        @font-face {{
          font-family: 'CapEN';
          src: url('{en_src}') format('truetype');
          font-weight: 400 800;
        }}
        html, body {{
          margin: 0; padding: 0;
          width: 1080px; height: {canvas_h}px;
          background: transparent;
          display: flex; align-items: center; justify-content: center;
          font-family: 'CapBN', 'CapEN', 'Bangla MN', sans-serif;
        }}
        .pill {{
          max-width: 960px;
          padding: 10px 18px;
          background: transparent;
          border: none;
          box-shadow: none;
          font-size: {font_px}px;
          line-height: 1.36;
          font-weight: 900;
          text-align: center;
          -webkit-text-stroke: 8px rgba(6, 9, 16, 0.94);
          paint-order: stroke fill;
          text-shadow: 0 5px 20px rgba(0, 0, 0, 0.92), 0 2px 4px rgba(0, 0, 0, 0.92);
          word-spacing: 0.04em;
        }}
        .spoken {{
          color: #F8FAFC;
        }}
        .active {{
          display: inline-block;
          transform: scale(1.06);
          color: {cap_theme['active']};
          text-shadow: 0 0 24px {cap_theme['glow']}, 0 4px 16px rgba(0, 0, 0, 0.92);
        }}
        .upcoming {{
          color: rgba(248, 250, 252, 0.44);
        }}
        .cmd-chip {{
          display: inline-block;
          font-family: ui-monospace, 'SF Mono', 'CapEN', monospace;
          font-size: 0.90em;
          font-weight: 800;
          color: #FDE68A;
          background: rgba(245, 158, 11, 0.22);
          border: 2px solid rgba(251, 191, 36, 0.72);
          border-radius: 12px;
          padding: 0 12px 2px;
          text-shadow: none;
        }}
        .cmd-chip.active {{
          background: #F59E0B;
          color: #090D16;
          border-color: #FEF3C7;
          box-shadow: 0 0 26px rgba(245, 158, 11, 0.75);
        }}
        .en-kw {{
          display: inline-block;
          font-family: 'CapEN', sans-serif;
          font-size: 0.92em;
          font-weight: 800;
          color: #67E8F9;
          background: rgba(6, 182, 212, 0.16);
          border: 1.5px solid rgba(34, 211, 238, 0.44);
          border-radius: 10px;
          padding: 0 9px 1px;
        }}
        .en-kw.active {{
          color: #090D16;
          background: #22D3EE;
          border-color: #A5F3FC;
          text-shadow: none;
        }}
        """
    else:
        base_css = f"""
        @font-face {{
          font-family: 'CapBN';
          src: url('{bn_src}') format('truetype');
          font-weight: 400 800;
        }}
        @font-face {{
          font-family: 'CapEN';
          src: url('{en_src}') format('truetype');
          font-weight: 400 800;
        }}
        html, body {{
          margin: 0; padding: 0;
          width: 1080px; height: {canvas_h}px;
          background: transparent;
          display: flex; align-items: center; justify-content: center;
          font-family: 'CapBN', 'CapEN', 'Bangla MN', sans-serif;
        }}
        .pill {{
          max-width: 900px;
          margin-right: 40px;
          padding: 8px 18px;
          background: transparent;
          border: none;
          font-size: {font_px}px;
          font-style: {cap_theme['italic']};
          line-height: 1.24;
          font-weight: 900;
          text-align: center;
          color: #FFFFFF;
          -webkit-text-stroke: 8px #090D16;
          paint-order: stroke fill;
          text-shadow: 0 6px 22px rgba(0, 0, 0, 0.95);
        }}
        .active {{
          display: inline-block;
          transform: scale(1.06);
          color: {cap_theme['active']};
          text-shadow: 0 0 20px {cap_theme['glow']};
        }}
        """

    timeline_entries: list[tuple[Path, float]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1080, "height": canvas_h}, device_scale_factor=1)
        try:
            blank_png = frames_dir / "cap_blank.png"
            page.set_content(f"<html><style>{base_css}</style><body></body></html>")
            page.screenshot(path=str(blank_png), omit_background=True)

            cursor = 0.0
            for idx, frame in enumerate(chunks, start=1):
                start = max(cursor, float(frame["start"]))
                end = max(start + 0.08, float(frame["end"]))
                if start - cursor > 0.05:
                    timeline_entries.append((blank_png, round(start - cursor, 3)))

                spans = []
                is_bn_cap = lang == "bn"
                for t_idx, tok in enumerate(frame["tokens"]):
                    if t_idx == frame["active_idx"]:
                        spans.append(_format_caption_token_html(tok, "active", is_bn_cap))
                    elif is_top or is_deepdive or is_vox_cap:
                        cls = "spoken" if t_idx < frame["active_idx"] else "upcoming"
                        spans.append(_format_caption_token_html(tok, cls, is_bn_cap))
                    else:
                        spans.append(_format_caption_token_html(tok, "", is_bn_cap))

                png_path = frames_dir / f"cap_{idx:04d}.png"
                page.set_content(
                    f'<html lang="{lang}"><style>{base_css}</style>'
                    f'<body><div class="pill">{" ".join(spans)}</div></body></html>'
                )
                page.evaluate("() => document.fonts.ready")
                page.screenshot(path=str(png_path), omit_background=True)
                timeline_entries.append((png_path, round(end - start, 3)))
                cursor = end

            if total_duration - cursor > 0.05:
                timeline_entries.append((blank_png, round(total_duration - cursor, 3)))
            elif not timeline_entries:
                timeline_entries.append((blank_png, round(total_duration, 3)))
        finally:
            browser.close()

    concat_path = out_dir / "captions_concat.txt"
    lines = ["ffconcat version 1.0"]
    for fp, dur in timeline_entries:
        lines.append(f"file '{fp.resolve()}'")
        lines.append(f"duration {max(0.04, dur):.3f}")
    lines.append(f"file '{timeline_entries[-1][0].resolve()}'")
    concat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return concat_path
