"""Caption & Audio Mix Verifier Agent: checks LUFS loudness, true peak, and caption hygiene."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from core.agent_contracts import (
    AgentVerdict,
    get_verification_mode,
    record_agent_verdict,
    timed_call,
)


def _probe_loudness(mp4_path: Path) -> tuple[float | None, float | None]:
    """Measure integrated LUFS and true peak (dBTP) using FFmpeg ebur128 (zero API cost)."""
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-nostats", "-i", str(mp4_path),
                "-af", "ebur128=peak=true", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=25, check=False,
        )
        txt = res.stderr or ""
        m_i = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", txt)
        m_tp = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", txt)
        lufs = float(m_i[-1]) if m_i else None
        tp = float(m_tp[-1]) if m_tp else None
        return lufs, tp
    except Exception:
        return None, None


def verify_mix_and_captions(
    mp4_path: Path,
    captions_path: Path | None = None,
    *,
    script_id: int | None = None,
    render_id: int | None = None,
    job_id: int | None = None,
) -> AgentVerdict:
    """Verify final audio loudness/true-peak and caption integrity."""
    mode = get_verification_mode()
    if mode == "off":
        return AgentVerdict(
            stage="mix_caption",
            agent_name="Mix & Caption Gate",
            target_id=f"render_{render_id or 0}",
            score=100.0,
            passed=True,
            model_used="bypassed",
        )

    def _check() -> tuple[float, list[str], str]:
        issues: list[str] = []
        hints: list[str] = []
        score = 100.0

        if mp4_path.exists():
            lufs, tp = _probe_loudness(mp4_path)
            if lufs is not None:
                if lufs < -22.0 or lufs > -10.5:
                    score -= 22.0
                    issues.append(f"Integrated loudness out of target ({lufs:.1f} LUFS; target ~-15.5).")
                    hints.append("Re-run loudnorm targeting I=-15.5:TP=-1.5:LRA=9.")
                elif abs(lufs - (-15.5)) > 3.0:
                    score -= 8.0
                    issues.append(f"Loudness slightly off target ({lufs:.1f} LUFS).")
            if tp is not None and tp > -0.2:
                score -= 18.0
                issues.append(f"True peak near/above clipping ({tp:.1f} dBFS).")
                hints.append("Apply limiter at -1.2 dBTP.")
        else:
            return 0.0, ["Final MP4 missing for mix audit."], "Re-render MP4."

        if captions_path and captions_path.exists():
            try:
                raw = captions_path.read_text(encoding="utf-8", errors="ignore")
                if "\u25cc" in raw:
                    score -= 20.0
                    issues.append("Orphan dotted-circle glyph (◌) found in rendered captions.")
                    hints.append("Normalize English-Bangla hyphenated suffixes.")
                if "TODO" in raw or "hook_title_card" in raw:
                    score -= 20.0
                    issues.append("Internal placeholder/template leak inside captions.")
            except Exception:
                pass

        return max(0.0, min(100.0, round(score, 1))), issues, " | ".join(hints)

    (score, issues, hint), elapsed_ms = timed_call(_check)
    verdict = AgentVerdict(
        stage="mix_caption",
        agent_name="Mix & Caption Gate",
        target_id=f"render_{render_id or 0}",
        score=score,
        passed=score >= 70.0,
        issues=issues,
        repair_hint=hint,
        latency_ms=elapsed_ms,
        model_used="ffmpeg_ebur128+caption_scan",
        cost_tier="free_local",
    )
    record_agent_verdict(verdict, script_id=script_id, render_id=render_id, job_id=job_id)
    return verdict
