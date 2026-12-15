"""Multimodal Viral Hook Extractor: analyzes ingested YouTube/Facebook videos via Gemini 4 Hydrogen + FFmpeg frames."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from core.ai_router import ai_router
from core.config import settings
from core.db import sqlite_store
from core.models import ViralIngestAnalysis, ViralMomentCandidate


def _sample_video_frames(video_path: Path, duration_sec: float, out_dir: Path, count: int = 6) -> list[Path]:
    """Sample evenly spaced JPG keyframes for multimodal hook & subject-center analysis."""
    if not video_path.exists():
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = max(4.0, duration_sec)
    frames: list[Path] = []
    for idx in range(count):
        ts = round(max(0.5, min(dur - 0.5, (dur * (idx + 0.5)) / count)), 2)
        fp = out_dir / f"probe_{idx + 1:02d}.jpg"
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-ss",
                    str(ts),
                    "-i",
                    str(video_path),
                    "-vf",
                    "scale=640:-2",
                    "-frames:v",
                    "1",
                    "-q:v",
                    "5",
                    str(fp),
                ],
                capture_output=True,
                check=True,
            )
            if fp.exists():
                frames.append(fp)
        except Exception:
            continue
    return frames


def _fallback_viral_analysis(ingest: dict[str, Any]) -> ViralIngestAnalysis:
    """Offline heuristic hook selection using audio energy peaks & transcript segments."""
    dur = max(6.0, float(ingest.get("duration_sec") or 20.0))
    title = str(ingest.get("title") or "Trending Product Video")
    transcript = str(ingest.get("transcript_text") or "")
    meta = json.loads(ingest.get("analysis_json") or "{}")
    peaks = meta.get("audio_peaks") or []
    segments = json.loads(ingest.get("transcript_segments_json") or "[]")

    moments: list[ViralMomentCandidate] = []
    for idx, pk in enumerate(peaks[:3]):
        s_t = max(0.0, float(pk.get("start_sec", 0.0)))
        e_t = min(dur, max(s_t + 6.0, min(s_t + 14.0, float(pk.get("end_sec", s_t + 10.0)))))
        moments.append(
            ViralMomentCandidate(
                start_sec=round(s_t, 2),
                end_sec=round(e_t, 2),
                viral_score=round(88.0 - idx * 4.5, 1),
                hook_type="Audio Energy Peak",
                focus_x_pct=50.0,
                why_it_hooks="High vocal/audio intensity peak ideal for scroll-stopping retention.",
                suggested_hook_bn=f"দেখুন আসল চমক! {title[:45]}",
                suggested_hook_en=f"Wait for this part — {title[:50]}",
            )
        )

    if not moments:
        win = min(14.0, max(5.0, dur * 0.45))
        s1 = round(min(max(0.0, dur * 0.1), max(0.0, dur - win)), 2)
        moments.append(
            ViralMomentCandidate(
                start_sec=s1,
                end_sec=round(min(dur, s1 + win), 2),
                viral_score=84.0,
                hook_type="Opening Highlight",
                focus_x_pct=50.0,
                why_it_hooks="Strongest opening demonstration segment.",
                suggested_hook_bn=f"৯০% মানুষ এটা জানে না — {title[:42]}!",
                suggested_hook_en=f"Stop scrolling — look at {title[:48]}!",
            )
        )

    key_lines = [s.get("text", "")[:140] for s in segments[:4] if s.get("text")]
    if not key_lines and transcript:
        key_lines = [p.strip()[:140] for p in transcript.split(".") if p.strip()][:4]

    return ViralIngestAnalysis(
        summary=transcript[:600] or title,
        product_or_topic=title[:200],
        key_details=key_lines or [title],
        emotional_tone="excited",
        recommended_framework="curiosity_secret",
        viral_moments=moments,
    )


def analyze_ingest_for_viral_hooks(
    ingest_id: int,
    product_id: int | None = None,
) -> dict[str, Any]:
    """Analyze an ingested video with Gemini 4 Hydrogen (or fallback) and rank top 3 viral moments."""
    ingest = sqlite_store.query_one("SELECT * FROM source_ingests WHERE id = ?", (ingest_id,))
    if not ingest:
        raise ValueError(f"Ingest #{ingest_id} not found")

    video_path = Path(str(ingest.get("local_video_path") or ""))
    audio_path = Path(str(ingest.get("local_audio_path") or ""))
    duration_sec = float(ingest.get("duration_sec") or 0.0)
    transcript = str(ingest.get("transcript_text") or "")
    segments = json.loads(ingest.get("transcript_segments_json") or "[]")
    meta = json.loads(ingest.get("analysis_json") or "{}")

    product_ctx = ""
    if product_id is not None:
        prod = sqlite_store.query_one("SELECT * FROM products WHERE id = ?", (product_id,))
        if prod:
            product_ctx = (
                f"\nAttached E-Commerce Product:\n"
                f"- Name: {prod['name']}\n"
                f"- Regular Price: {prod['regular_price']} {prod['currency']}, Offer Price: {prod['offer_price']} {prod['currency']}\n"
                f"- Benefits: {prod['benefits_json']}\n"
                f"- CTA Keyword: {prod['cta_keyword']}\n"
            )

    seg_preview = "\n".join(
        f"[{s['start']:.1f}s - {s['end']:.1f}s] {s['text']}" for s in segments[:80]
    )
    peaks_preview = json.dumps(meta.get("audio_peaks") or [])

    analysis: ViralIngestAnalysis | None = None
    if ai_router.has_gemini():
        frames_dir = settings.out_dir / "ingests" / f"ingest_{ingest_id}" / "frames"
        frames = _sample_video_frames(video_path, duration_sec, frames_dir, count=6)
        prompt = (
            f"Analyze this {ingest['platform']} video to extract the BEST viral hook segments & product/story details "
            f"for a high-reach Facebook Reel (9:16 vertical, e-commerce growth focus).\n"
            f"Title: {ingest['title']}\n"
            f"Duration: {duration_sec:.1f}s\n"
            f"Description: {meta.get('description', '')[:800]}\n"
            f"Audio Energy Peaks: {peaks_preview}\n"
            f"Timestamped Transcript:\n{seg_preview or transcript[:4500]}\n"
            f"{product_ctx}\n"
            f"Instructions:\n"
            f"1. Identify 1 to 3 highest-retention moments (each 6 to 18 seconds long, strictly within 0..{max(10.0, duration_sec):.1f}s) "
            f"that demonstrate the biggest reveal, problem-solution, shock value, or product proof.\n"
            f"2. Estimate focus_x_pct (15..85) where the main subject/product is horizontally centered in the frames.\n"
            f"3. Provide both a punchy Dhaka-Bangla 3-second hook (suggested_hook_bn) and English hook (suggested_hook_en) for each moment.\n"
            f"4. Pick the strongest recommended_framework for Facebook Reels reach."
        )
        try:
            # Upload short videos directly (<= 35 MB) for full temporal motion understanding; otherwise audio + frames
            use_video = video_path.exists() and video_path.stat().st_size <= 35 * 1024 * 1024
            analysis = ai_router.gemini_analyze_media_structured(
                prompt=prompt,
                schema_cls=ViralIngestAnalysis,
                video_path=video_path if use_video else None,
                audio_path=audio_path if (not use_video and audio_path.exists()) else None,
                image_paths=frames,
                model=settings.gemini_vision_model,
            )
        except Exception:
            analysis = None

    if analysis is None:
        analysis = _fallback_viral_analysis(ingest)

    # Clamp timestamps cleanly inside video duration
    max_dur = max(6.0, duration_sec)
    clamped: list[dict[str, Any]] = []
    for m in analysis.viral_moments:
        st = max(0.0, min(max_dur - 3.0, m.start_sec))
        en = max(st + 3.5, min(max_dur, m.end_sec))
        if en - st > 24.0:
            en = st + 24.0
        item = m.model_dump()
        item["start_sec"] = round(st, 2)
        item["end_sec"] = round(en, 2)
        clamped.append(item)

    merged_meta = {
        **meta,
        "summary": analysis.summary,
        "product_or_topic": analysis.product_or_topic,
        "key_details": analysis.key_details,
        "emotional_tone": analysis.emotional_tone,
        "recommended_framework": analysis.recommended_framework,
    }
    sqlite_store.execute(
        """
        UPDATE source_ingests
        SET viral_moments_json = ?, analysis_json = ?, status = 'analyzed'
        WHERE id = ?
        """,
        (
            json.dumps(clamped, ensure_ascii=False),
            json.dumps(merged_meta, ensure_ascii=False),
            ingest_id,
        ),
    )
    return sqlite_store.query_one("SELECT * FROM source_ingests WHERE id = ?", (ingest_id,)) or {}
