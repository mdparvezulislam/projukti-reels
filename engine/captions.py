"""Word-level timestamp alignment (Edge-TTS WordBoundary + mlx-whisper M1 GPU), .ass & Playwright caption overlays."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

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
    usable = max(0.4, duration - 0.25)
    weights = [max(2, len(t)) for t in tokens]
    total_w = sum(weights)
    cursor = 0.08
    out: list[dict[str, Any]] = []
    for tok, w in zip(tokens, weights, strict=True):
        seg = usable * (w / total_w)
        out.append({"word": tok, "start": round(cursor, 3), "end": round(cursor + seg, 3)})
        cursor += seg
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

        scene_words: list[dict[str, Any]] = []
        if not use_mlx_whisper and words_json.exists():
            try:
                loaded = json.loads(words_json.read_text(encoding="utf-8"))
                orig_tokens = [t for t in re.split(r"\s+", scene["narration_text"].strip()) if t]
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
            scene_words = _proportional_fallback_words(scene["narration_text"], dur)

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


def _build_caption_chunks(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group words into 3-word active-highlight caption frames, strictly per scene."""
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

    chunk_size = 3
    for s_words in scenes_words:
        scene_end = float(s_words[0].get("scene_end", s_words[-1]["end"]))
        for i in range(0, len(s_words), chunk_size):
            chunk = s_words[i : i + chunk_size]
            if not chunk:
                continue
            chunk_start = chunk[0]["start"]
            chunk_end = min(scene_end, max(chunk[-1]["end"], chunk_start + 0.25))
            for active_idx in range(len(chunk)):
                w_start = chunk[active_idx]["start"]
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


def build_caption_overlay_concat(
    script_id: int,
    out_dir: Path,
    total_duration: float,
    font_scale: float = 1.0,
    use_mlx_whisper: bool = False,
) -> Path:
    """Render transparent 1080x260 Bangla/English PNG caption frames via Chromium & emit ffconcat."""
    words, lang = collect_timeline_words(script_id, use_mlx_whisper=use_mlx_whisper)
    chunks = _build_caption_chunks(words)
    frames_dir = out_dir / "caption_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    fonts_dir = settings.assets_dir / "fonts"
    bn_font = fonts_dir / "AnekBangla-Variable.ttf"
    if not bn_font.exists():
        bn_font = fonts_dir / "HindSiliguri-Bold.ttf"
    en_font = fonts_dir / "Inter-Variable.ttf"
    bn_src = f"file://{bn_font}" if bn_font.exists() else ""
    en_src = f"file://{en_font}" if en_font.exists() else ""
    font_px = int(round(48 * font_scale))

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
      width: 1080px; height: 260px;
      background: transparent;
      display: flex; align-items: center; justify-content: center;
      font-family: 'CapBN', 'CapEN', 'Bangla MN', sans-serif;
    }}
    .pill {{
      max-width: 890px;
      margin-right: 48px;
      padding: 20px 38px;
      border-radius: 22px;
      background: rgba(9, 13, 22, 0.88);
      border: 1.5px solid rgba(34, 211, 238, 0.45);
      font-size: {font_px}px;
      line-height: 1.32;
      font-weight: 700;
      text-align: center;
      color: #F8FAFC;
      box-shadow: 0 14px 36px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.08);
    }}
    .active {{
      color: #22D3EE;
      text-shadow: 0 0 16px rgba(34, 211, 238, 0.45);
    }}
    """

    timeline_entries: list[tuple[Path, float]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1080, "height": 260}, device_scale_factor=1)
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
                for t_idx, tok in enumerate(frame["tokens"]):
                    esc = html.escape(tok)
                    if t_idx == frame["active_idx"]:
                        spans.append(f'<span class="active">{esc}</span>')
                    else:
                        spans.append(f"<span>{esc}</span>")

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
