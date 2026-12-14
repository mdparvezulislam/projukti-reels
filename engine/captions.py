"""Word-level timestamp alignment (Edge-TTS WordBoundary + mlx-whisper M1 GPU) & .ass subtitle builder."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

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
    tokens = [t for t in re.split(r"\s+", text.strip()) if t]
    if not tokens:
        return []
    step = max(0.15, (duration - 0.15) / len(tokens))
    return [
        {"word": tok, "start": round(i * step, 3), "end": round((i + 1) * step, 3)}
        for i, tok in enumerate(tokens)
    ]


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
                scene_words = json.loads(words_json.read_text(encoding="utf-8"))
            except Exception:
                scene_words = []

        if not scene_words and use_mlx_whisper and audio_path and audio_path.exists():
            try:
                scene_words = _transcribe_mlx_whisper(audio_path, lang)
            except Exception:
                scene_words = []

        if not scene_words:
            scene_words = _proportional_fallback_words(scene["narration_text"], dur)

        for w in scene_words:
            all_words.append(
                {
                    "word": w["word"],
                    "start": round(cursor_sec + float(w["start"]), 3),
                    "end": round(cursor_sec + float(w["end"]), 3),
                }
            )
        cursor_sec += dur

    return all_words, lang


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
    chunk_size = 3
    for i in range(0, len(words), chunk_size):
        chunk = words[i : i + chunk_size]
        if not chunk:
            continue
        chunk_start = chunk[0]["start"]
        chunk_end = max(chunk[-1]["end"], chunk_start + 0.35)
        for active_idx in range(len(chunk)):
            w_start = chunk[active_idx]["start"]
            w_end = chunk[active_idx + 1]["start"] if active_idx + 1 < len(chunk) else chunk_end
            w_end = max(w_end, w_start + 0.12)
            styled_tokens = []
            for j, tok in enumerate(chunk):
                safe_tok = tok["word"].replace("{", "").replace("}", "")
                if j == active_idx:
                    styled_tokens.append(f"{{\\c&H00D4FF&}}{safe_tok}{{\\c&HFFFFFF&}}")
                else:
                    styled_tokens.append(safe_tok)
            line_text = " ".join(styled_tokens)
            events.append(
                f"Dialogue: 0,{_ass_timestamp(w_start)},{_ass_timestamp(w_end)},Projukti,,0,0,0,,{line_text}"
            )

    target.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return target
