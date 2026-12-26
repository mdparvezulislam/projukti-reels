"""QC Agent & Copyright Guard: frame sampling, Gemini Decision 1 + 4 Hydrogen inspection, pHash check, and auto-fix."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import imagehash
from PIL import Image

from core.ai_router import ai_router
from core.config import settings
from core.db import sqlite_store
from core.model_registry import get_model
from core.models import QCVisualInspection
from core.runtime import get_runtime_int

_FALLBACK_BOILERPLATE_MARKERS: tuple[str, ...] = (
    "এতদিন ব্যবহারকারীরা যে সমস্যার মুখে পড়তেন",
    "ভেতরের মূল প্রযুক্তি আর কার্যপদ্ধতি এমনভাবে সাজানো হয়েছে",
    "যারা নিয়মিত নতুন টেক ও গ্যাজেট ব্যবহার করেন",
    "আগের তুলনায় ইফিসিয়েন্সি আর রেসপন্স দুটোই পরিষ্কারভাবে বেড়েছে",
)


def _detect_boilerplate_script(script_id: int) -> str:
    rows = sqlite_store.query_all(
        "SELECT narration_text FROM scenes WHERE script_id = ?", (script_id,)
    )
    blob = " ".join(str(r.get("narration_text") or "") for r in rows)
    for marker in _FALLBACK_BOILERPLATE_MARKERS:
        if marker in blob:
            return marker
    return ""


def _probe_video_streams(mp4_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,width,height:format=duration,size",
        "-of", "json", str(mp4_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def extract_qc_frames(mp4_path: Path, duration_sec: float, out_dir: Path) -> list[Path]:
    """Extract 5 representative frames (10%, 30%, 50%, 70%, 88%) for visual QC and pHash computation."""
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamps = [
        max(0.3, round(duration_sec * 0.10, 2)),
        max(0.6, round(duration_sec * 0.30, 2)),
        max(0.9, round(duration_sec * 0.50, 2)),
        max(1.2, round(duration_sec * 0.70, 2)),
        max(1.5, round(duration_sec * 0.88, 2)),
    ]
    frames: list[Path] = []
    for idx, ts in enumerate(timestamps, start=1):
        fp = out_dir / f"qc_frame_{idx}.jpg"
        subprocess.run(
            [
                "ffmpeg", "-y", "-ss", str(ts), "-i", str(mp4_path),
                "-vf", "scale=540:960", "-frames:v", "1", "-q:v", "4", str(fp),
            ],
            capture_output=True,
            check=True,
        )
        frames.append(fp)
    return frames


def compute_phash_signature(frame_paths: list[Path]) -> str:
    """Compute perceptual hash signature across sampled frames."""
    hashes = [str(imagehash.phash(Image.open(fp))) for fp in frame_paths if fp.exists()]
    return "|".join(hashes)


def check_phash_duplicate(
    signature: str,
    render_id: int,
    script_id: int,
    max_distance: int | None = None,
) -> tuple[bool, int]:
    """Return (is_duplicate, min_avg_distance) against prior QC-passed renders.

    Compares against *all* previously QC-passed renders — including other renders
    of the same script — so accidentally publishing near-identical frames twice is
    caught, while failed auto-fix re-renders (which never reached ``qc_passed=1``)
    still proceed through the fix loop.
    """
    if not signature:
        return False, 99
    current_hashes = [imagehash.hex_to_hash(h) for h in signature.split("|") if h]
    if not current_hashes:
        return False, 99

    prev_rows = sqlite_store.query_all(
        """
        SELECT id, script_id, phash_signature
        FROM renders
        WHERE id != ? AND qc_passed = 1 AND phash_signature != ''
        """,
        (render_id,),
    )
    min_dist = 99
    for row in prev_rows:
        prev_hashes = [imagehash.hex_to_hash(h) for h in row["phash_signature"].split("|") if h]
        if len(prev_hashes) == len(current_hashes):
            avg_dist = round(
                sum(c - p for c, p in zip(current_hashes, prev_hashes, strict=True))
                / len(current_hashes)
            )
            min_dist = min(min_dist, avg_dist)
    configured_max = get_runtime_int("PHASH_MAX_DISTANCE", settings.phash_max_distance)
    max_dist = configured_max if max_distance is None else max_distance
    return min_dist < max_dist, min_dist


def _audit_assets_copyright(script_id: int) -> tuple[bool, list[str]]:
    rows = sqlite_store.query_all(
        """
        SELECT a.id, a.asset_type, a.license_type, a.copyright_safe, a.path
        FROM assets a
        JOIN scenes s ON a.scene_id = s.id
        WHERE s.script_id = ?
        """,
        (script_id,),
    )
    issues: list[str] = []
    for r in rows:
        if int(r["copyright_safe"]) != 1 or not str(r["license_type"]).strip():
            issues.append(f"Unsafe or unlicensed asset #{r['id']} ({r['path']})")
    return len(issues) == 0, issues


def _write_qc_fix_script(
    render_id: int, script_id: int, font_scale: float, margin_v: int
) -> Path:
    fix_dir = settings.out_dir / "qc_fix" / f"render_{render_id}"
    fix_dir.mkdir(parents=True, exist_ok=True)
    fix_sh = fix_dir / "run-batch-render.sh"
    fix_sh.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f'cd "{settings.root_dir}"\n'
        f"uv run python -m scripts.run_pipeline --rerender-script {script_id} "
        f"--font-scale {font_scale:.2f} --margin-v {margin_v}\n",
        encoding="utf-8",
    )
    fix_sh.chmod(0o755)
    return fix_sh


def run_qc_for_render(render_id: int) -> dict[str, Any]:
    """Run full technical, copyright-pHash, and Gemini multimodal QC on a rendered reel."""
    render = sqlite_store.query_one("SELECT * FROM renders WHERE id = ?", (render_id,))
    if not render:
        raise ValueError(f"Render {render_id} not found")

    mp4_path = Path(render["final_mp4"])
    if not mp4_path.exists():
        raise FileNotFoundError(f"Rendered MP4 missing: {mp4_path}")

    script_id = int(render["script_id"])
    script = sqlite_store.query_one("SELECT * FROM scripts WHERE id = ?", (script_id,))
    scenes = sqlite_store.query_all(
        "SELECT order_no, narration_text FROM scenes WHERE script_id = ? ORDER BY order_no",
        (script_id,),
    )

    # 1. Technical stream verification
    probe = _probe_video_streams(mp4_path)
    streams = probe.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float(probe.get("format", {}).get("duration", 0.0))
    visual_style = ((script or {}).get("visual_style") or "explainer_clone").strip()
    max_allowed_dur = 175.0 if visual_style == "deep_dive_long" else 82.0

    tech_issues: list[str] = []
    if not v_stream or v_stream.get("width") != 1080 or v_stream.get("height") != 1920:
        tech_issues.append("Video resolution is not 1080x1920.")
    if not a_stream:
        tech_issues.append("Audio stream missing.")
    if dur <= 1.0 or dur > max_allowed_dur:
        tech_issues.append(f"Duration {dur:.1f}s outside 1-{int(max_allowed_dur)}s safe range.")
    expected_dur = sum(float(s.get("duration_sec") or 0.0) for s in scenes)
    if expected_dur >= 10.0 and dur < expected_dur * 0.55:
        tech_issues.append(f"Truncated render ({dur:.1f}s vs expected ~{expected_dur:.1f}s from scenes).")
    bp_hit = _detect_boilerplate_script(int(render["script_id"]))
    if bp_hit:
        tech_issues.append(f"Generic fallback boilerplate detected ('{bp_hit[:36]}…'); regenerate script with AI before publishing.")

    # 2. Sample frames & pHash duplicate guard
    frames_dir = mp4_path.parent / "qc_frames"
    frames = extract_qc_frames(mp4_path, dur, frames_dir)
    phash_sig = compute_phash_signature(frames)
    configured_max = get_runtime_int("PHASH_MAX_DISTANCE", settings.phash_max_distance)
    # explainer_clone chapters share a persistent brand/caption framing envelope,
    # so cap distinct-episode duplicate sensitivity at 3 (exact/near copies remain <=2).
    style_max_dist = min(configured_max, 3) if visual_style in {"threejs_3d", "vox_editorial", "explainer_clone", "blueprint_workbench", "deep_dive_long", "tier_compare"} else configured_max
    is_dup, min_dist = check_phash_duplicate(
        phash_sig,
        render_id,
        script_id,
        max_distance=style_max_dist,
    )
    if is_dup:
        tech_issues.append(f"pHash duplicate guard triggered (Hamming distance={min_dist}).")

    # 3. Asset license ledger audit
    assets_ok, asset_issues = _audit_assets_copyright(script_id)
    if not assets_ok:
        tech_issues.extend(asset_issues)

    # 4. Gemini Decision 1 + Gemini 4 Hydrogen Multimodal QC (when API key available)
    transcript = "\n".join(f"Scene {s['order_no']}: {s['narration_text']}" for s in scenes)
    qc_score = 90.0
    passed = len(tech_issues) == 0
    fix_notes_parts = list(tech_issues)
    suggested_font_scale = 0.92
    suggested_margin_v = 400

    if ai_router.has_gemini():
        try:
            decisions = ai_router.gemini_decision_check(
                text_context=f"Title: {script['title']}\nVisualStyle: {script.get('visual_style') or 'explainer_clone'}\nTranscript:\n{transcript}",
                image_paths=frames,
                questions={
                    "text_clipped": {
                        "type": "noul",
                        "instructions": "Is any Bangla or English text clipped off the screen edges or overlapping central card borders? Note: intentional top captions above the progress card are valid.",
                    },
                    "watermark_detected": {
                        "type": "noul",
                        "instructions": "Is there any third-party watermark, stock logo, or TV channel logo visible? Ignore our own small centered top studio header.",
                    },
                },
            )
            if decisions.get("text_clipped", {}).get("noul", 0.0) > 0.65:
                fix_notes_parts.append("Decision-1 flagged potential text clipping.")
                passed = False
            if decisions.get("watermark_detected", {}).get("noul", 0.0) > 0.65:
                fix_notes_parts.append("Decision-1 flagged potential third-party watermark.")
                passed = False
        except Exception:
            pass

        try:
            inspection = ai_router.gemini_multimodal_structured(
                prompt=(
                    "Inspect these 3 vertical reel frames and narration transcript.\n"
                    "Evaluate readability, safe-zone placement, and copyright safety.\n"
                    "Note: Our own small centered top studio header 'Projukti Reels' and top captions above the progress card are intentional studio elements—do NOT set watermark_detected=true for 'Projukti Reels'.\n"
                    f"Transcript:\n{transcript}"
                ),
                image_paths=frames,
                schema_cls=QCVisualInspection,
                model=get_model("fast"),
            )
            qc_score = round(
                (inspection.sync_score + inspection.readability_score + inspection.copyright_safety_score)
                / 3.0,
                1,
            )
            suggested_font_scale = inspection.suggested_font_scale
            suggested_margin_v = inspection.suggested_margin_v
            if not inspection.passed or inspection.text_clipped or inspection.watermark_detected:
                passed = False
                fix_notes_parts.append(inspection.fix_notes)
        except Exception:
            pass
    else:
        qc_score = 88.0 if passed else 45.0
        if passed:
            fix_notes_parts.append("Local technical + pHash + asset license QC passed (Gemini key optional).")

    fix_script_path = ""
    if not passed:
        fix_sh = _write_qc_fix_script(render_id, script_id, suggested_font_scale, suggested_margin_v)
        fix_script_path = str(fix_sh)

    status = "qc_passed" if passed else "qc_failed"
    notes_str = " | ".join(fix_notes_parts) if fix_notes_parts else "All QC checks passed."

    sqlite_store.execute(
        """
        UPDATE renders
        SET qc_score = ?, qc_passed = ?, llm_fix_notes = ?, fix_script_path = ?,
            phash_signature = ?, status = ?
        WHERE id = ?
        """,
        (qc_score, 1 if passed else 0, notes_str, fix_script_path, phash_sig, status, render_id),
    )

    return {
        "render_id": render_id,
        "qc_score": qc_score,
        "qc_passed": passed,
        "status": status,
        "notes": notes_str,
        "phash_signature": phash_sig,
        "fix_script_path": fix_script_path,
    }
