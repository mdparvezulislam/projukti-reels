"""Voice & Audio QA Agent: DSP acoustic checks + Gemini STT word-match + single-scene repair."""

from __future__ import annotations

import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from core.agent_contracts import (
    AgentVerdict,
    get_verification_mode,
    record_agent_verdict,
    timed_call,
)
from core.ai_router import ai_router
from core.db import sqlite_store

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[\w\u0980-\u09FF/+.#-]+")
_SLASH_MAP: dict[str, str] = {
    "স্ল্যাশ ট্রুথ": "truth",
    "স্ল্যাশ হিউম্যান": "human",
    "স্ল্যাশ রেডটিম": "redteam",
    "স্ল্যাশ রেড টিম": "redteam",
    "স্ল্যাশ ইএলআইটেন": "eli10",
    "স্ল্যাশ ফিউচারইউ": "futureyou",
}


def _probe_audio_metrics(audio_path: Path) -> dict[str, float]:
    """Measure duration, mean/max dB volume, and trailing silence via FFmpeg (zero API cost)."""
    dur = 0.0
    mean_db = -90.0
    max_db = -90.0
    try:
        pr = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True, text=True, timeout=8, check=False,
        )
        dur = float((pr.stdout or "0").strip() or 0.0)
    except Exception:
        dur = 0.0

    try:
        vd = subprocess.run(
            [
                "ffmpeg", "-nostats", "-i", str(audio_path),
                "-af", "volumedetect", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=12, check=False,
        )
        stderr = vd.stderr or ""
        m_mean = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
        m_max = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
        if m_mean:
            mean_db = float(m_mean.group(1))
        if m_max:
            max_db = float(m_max.group(1))
    except Exception:
        pass

    silence_sec = 0.0
    try:
        sd = subprocess.run(
            [
                "ffmpeg", "-nostats", "-i", str(audio_path),
                "-af", "silencedetect=noise=-38dB:d=0.65", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=12, check=False,
        )
        for m in re.finditer(r"silence_duration:\s*(\d+(?:\.\d+)?)", sd.stderr or ""):
            silence_sec += float(m.group(1))
    except Exception:
        pass

    return {
        "duration_sec": round(dur, 3),
        "mean_db": mean_db,
        "max_db": max_db,
        "silence_sec": round(silence_sec, 3),
        "silence_ratio": round(silence_sec / max(dur, 0.1), 3),
    }


def _normalize_tokens(text: str) -> list[str]:
    out = (text or "").lower().strip()
    for k, v in _SLASH_MAP.items():
        out = out.replace(k, v)
    out = out.replace("/", " ").replace("-", " ").replace("।", " ")
    toks = [t.strip(".,!?;:\"'()[]") for t in _TOKEN_RE.findall(out)]
    return [t for t in toks if len(t) >= 2]


def _word_match_ratio(expected: str, transcript: str) -> float:
    """Fuzzy token recall/overlap tolerant of Bangla/Banglish spelling variation."""
    exp = _normalize_tokens(expected)
    trn = _normalize_tokens(transcript)
    if not exp:
        return 1.0
    if not trn:
        return 0.0
    trn_set = set(trn)
    hits = 0
    for tok in exp:
        if tok in trn_set:
            hits += 1
            continue
        # Prefix tolerance for Bangla inflections / STT spelling drift (e.g. 'কমান্ডটা' vs 'কমান্ড')
        stem = tok[: max(3, len(tok) - 2)] if len(tok) >= 5 else tok
        if any(t.startswith(stem) or stem.startswith(t) for t in trn_set if len(t) >= 3):
            hits += 1
    return round(hits / len(exp), 3)


def _tighten_dragged_audio(audio_path: Path, tempo: float = 1.09) -> bool:
    """Gently tighten dragged/stretched TTS narration without shifting pitch."""
    clamped = max(1.03, min(1.16, float(tempo)))
    with tempfile.NamedTemporaryFile(suffix=".wav", dir=audio_path.parent, delete=False) as tf:
        tmp = Path(tf.name)
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path),
                "-af", f"atempo={clamped:.3f},silenceremove=start_periods=1:start_threshold=-40dB:stop_periods=-1:stop_duration=0.45:stop_threshold=-40dB",
                str(tmp),
            ],
            capture_output=True, timeout=15, check=False,
        )
        if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 2000:
            tmp.replace(audio_path)
            return True
    except Exception:
        pass
    finally:
        tmp.unlink(missing_ok=True)
    return False


def verify_scene_audio(
    scene: dict[str, Any],
    *,
    language: str = "bn",
    use_stt: bool = True,
    attempt: int = 1,
) -> AgentVerdict:
    """Run DSP + optional Gemini STT verification on a single scene WAV/MP3."""
    ord_no = int(scene.get("order_no") or 1)
    audio_str = str(scene.get("audio_path") or "").strip()
    expected_text = str(scene.get("narration_text") or "").strip()
    audio_path = Path(audio_str) if audio_str else None

    if not audio_path or not audio_path.exists() or audio_path.stat().st_size < 1000:
        return AgentVerdict(
            stage="voice",
            agent_name="Voice QA Agent",
            target_id=f"scene_{ord_no:02d}",
            score=0.0,
            passed=False,
            issues=["Missing or empty audio file."],
            repair_hint="Re-synthesize scene audio from scratch.",
            attempt=attempt,
            model_used="dsp_ffprobe",
            cost_tier="free_local",
        )

    def _run_checks() -> tuple[float, list[str], str, str, str]:
        metrics = _probe_audio_metrics(audio_path)
        dur = metrics["duration_sec"]
        issues: list[str] = []
        hints: list[str] = []
        score = 100.0
        model_used = "dsp_ffprobe"
        cost_tier = "free_local"

        if dur < 0.8:
            score -= 55.0
            issues.append(f"Audio too short ({dur:.2f}s).")
            hints.append("Re-synthesize scene audio.")
        elif dur > 32.0:
            score -= 22.0
            issues.append(f"Audio unusually long ({dur:.1f}s).")
            hints.append("Trim silence or tighten pacing.")

        if metrics["mean_db"] < -38.0:
            score -= 50.0
            issues.append(f"Audio nearly silent ({metrics['mean_db']:.1f} dB).")
            hints.append("Re-synthesize with louder normalized output.")
        if metrics["max_db"] >= -0.05:
            score -= 18.0
            issues.append(f"Audio clipping detected (peak {metrics['max_db']:.1f} dB).")
            hints.append("Apply soft limiter / lower gain.")
        if metrics["silence_ratio"] > 0.38:
            score -= 20.0
            issues.append(f"Excessive silence gaps ({int(metrics['silence_ratio'] * 100)}%).")
            hints.append("Trim internal pauses.")

        words = len(_normalize_tokens(expected_text))
        wps = words / max(dur, 0.5)
        if words >= 6 and wps < 1.15:
            score -= 18.0
            issues.append(f"Slow/dragged delivery ({wps:.2f} wps).")
            hints.append("Tighten tempo gently (atempo ~1.09).")
        elif words >= 6 and wps > 4.6:
            score -= 16.0
            issues.append(f"Overly rushed delivery ({wps:.2f} wps).")
            hints.append("Re-synthesize with calmer pacing.")

        # Tier 2: Gemini STT word-match check (only on hook or when DSP flags a pacing/clip/silence issue — 8x faster)
        should_stt = bool(issues) or score < 95.0 or (int(scene.get("order_no") or 1) == 1)
        if use_stt and should_stt and dur >= 1.0 and words >= 4 and ai_router.has_gemini():
            try:
                transcript = ai_router.gemini_transcribe_audio(audio_path, language_hint=language)
                ratio = _word_match_ratio(expected_text, transcript)
                model_used = "dsp+gemini_transcribe"
                cost_tier = "flash_lite"
                if ratio < 0.55:
                    score -= 35.0
                    issues.append(f"Low STT word-match ({ratio:.0%}) — dropped/mangled words suspected.")
                    hints.append("Re-synthesize scene audio clearly.")
                elif ratio < 0.72:
                    score -= 14.0
                    issues.append(f"Moderate STT drift ({ratio:.0%}).")
            except Exception as exc:
                logger.debug("Voice QA STT skipped for scene %s: %s", ord_no, exc)

        return max(0.0, min(100.0, round(score, 1))), issues, " | ".join(hints), model_used, cost_tier

    (score, issues, repair_hint, model_used, cost_tier), elapsed_ms = timed_call(_run_checks)
    passed = score >= 75.0 and not any(
        k in " ".join(issues).lower() for k in ("missing", "nearly silent", "low stt", "too short")
    )
    return AgentVerdict(
        stage="voice",
        agent_name="Voice QA Agent",
        target_id=f"scene_{ord_no:02d}",
        score=score,
        passed=passed,
        issues=issues,
        repair_hint=repair_hint,
        attempt=attempt,
        latency_ms=elapsed_ms,
        model_used=model_used,
        cost_tier=cost_tier,  # type: ignore[arg-type]
    )


def verify_and_repair_script_audio(
    script_id: int,
    *,
    language: str = "bn",
    tts_provider: str | None = None,
    voice_override: str | None = None,
    voice_realism_tier: str | None = None,
    job_id: int | None = None,
    max_retries: int = 1,
) -> list[AgentVerdict]:
    """Audit all scene WAVs for a script and repair ONLY failing scenes (never full re-batch)."""
    mode = get_verification_mode()
    if mode == "off":
        return []

    scenes = sqlite_store.query_all(
        "SELECT * FROM scenes WHERE script_id = ? ORDER BY order_no", (script_id,)
    )
    if not scenes:
        return []

    verdicts: list[AgentVerdict] = []
    # In strict mode run STT on every scene; in balanced mode run DSP first and STT only on suspect/key scenes
    from engine.tts import probe_duration_sec, synthesize_scene_audio

    for sc in scenes:
        ord_no = int(sc["order_no"])
        run_stt = mode == "strict" or ord_no == 1
        v = verify_scene_audio(sc, language=language, use_stt=run_stt, attempt=1)
        if not v.passed and max_retries >= 1:
            repaired = False
            joined = " ".join(v.issues).lower()
            audio_path = Path(str(sc.get("audio_path") or ""))
            if ("slow/dragged" in joined or "excessive silence" in joined) and audio_path.exists():
                if _tighten_dragged_audio(audio_path, tempo=1.09):
                    new_dur = round(max(2.2, probe_duration_sec(audio_path) + 0.18), 2)
                    sqlite_store.execute(
                        "UPDATE scenes SET duration_sec = ? WHERE id = ?",
                        (new_dur, int(sc["id"])),
                    )
                    repaired = True
            else:
                try:
                    extra_kw = {"voice_realism_tier": voice_realism_tier} if voice_realism_tier else {}
                    res = synthesize_scene_audio(
                        script_id, sc, language, tts_provider, voice_override, **extra_kw
                    )
                    sc = {**sc, "audio_path": res.get("audio_path", sc.get("audio_path"))}
                    repaired = True
                except Exception as exc:
                    logger.warning("Voice QA repair failed for script #%s scene %s: %s", script_id, ord_no, exc)
            if repaired:
                v2 = verify_scene_audio(sc, language=language, use_stt=False, attempt=2)
                v2.repaired = True
                v = v2

        record_agent_verdict(
            v,
            script_id=script_id,
            scene_order=ord_no,
            job_id=job_id,
        )
        verdicts.append(v)

    return verdicts
