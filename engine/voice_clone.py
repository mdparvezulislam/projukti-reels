"""Local Apple M1 Seed-VC neural voice conversion bridge with broadcast EQ polish."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from core.ai_router import ai_router, heavy_stage_lock
from core.config import settings

SEED_VC_DIR = settings.root_dir / "vendor" / "seed-vc"
SEED_VC_PYTHON = SEED_VC_DIR / ".venv" / "bin" / "python"
SEED_VC_WORKER = settings.root_dir / "engine" / "seed_vc_worker.py"
DEFAULT_REF_CLONE_WAV = settings.assets_dir / "voices" / "ref_clone_clean.wav"


def is_seed_vc_ready(target_wav: Path | None = None) -> bool:
    """Return True if local Seed-VC sidecar venv, worker, and reference vocal WAV exist."""
    ref = target_wav or (settings.assets_dir / "voices" / "ref_clone_clean.wav")
    return SEED_VC_PYTHON.exists() and SEED_VC_WORKER.exists() and ref.exists()


def _apply_broadcast_presence_eq(wav_path: Path) -> None:
    """Apply reference-calibrated vocal EQ & crispness (~1.8 kHz presence, clean sub rolloff)."""
    if not wav_path.exists():
        return
    tmp = wav_path.with_suffix(".pre_eq.wav")
    res = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(wav_path),
            "-af",
            "highpass=f=85,equalizer=f=1850:t=q:w=1.4:g=2.4,equalizer=f=220:t=q:w=1.2:g=1.0,acompressor=threshold=-17dB:ratio=2.3:attack=12:release=140,aresample=44100",
            "-c:a",
            "pcm_s16le",
            str(tmp),
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1000:
        os.replace(tmp, wav_path)
    else:
        tmp.unlink(missing_ok=True)


def clone_scenes_with_seed_vc(
    items: list[dict[str, str]],
    target_wav: Path | None = None,
    diffusion_steps: int = 16,
    cfg_rate: float = 0.72,
    timeout_sec: int = 240,
) -> bool:
    """Batch-convert source speech files into the reference speaker's voice once per model load.

    Each item maps ``{"source_wav": "...", "out_wav": "..."}``.
    Returns True if all items converted cleanly.
    """
    ref = target_wav or (settings.assets_dir / "voices" / "ref_clone_clean.wav")
    if not items or not is_seed_vc_ready(ref):
        return False

    # Convert non-WAV inputs (like Edge-TTS .mp3) to 44.1kHz PCM WAV cleanly before Seed-VC
    prepared: list[dict[str, str]] = []
    temp_sources: list[Path] = []
    try:
        for idx, it in enumerate(items):
            src = Path(it["source_wav"])
            dst = Path(it["out_wav"])
            if not src.exists():
                continue
            if src.suffix.lower() != ".wav":
                wav_src = dst.with_name(f"_seed_src_{idx}_{dst.stem}.wav")
                ff_res = subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-i",
                        str(src),
                        "-ar",
                        "44100",
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(wav_src),
                    ],
                    capture_output=True,
                    text=True,
                )
                if ff_res.returncode != 0 or not wav_src.exists() or wav_src.stat().st_size < 1000:
                    wav_src.unlink(missing_ok=True)
                    return False
                temp_sources.append(wav_src)
                src_for_vc = wav_src
            else:
                src_for_vc = src
            prepared.append({"source_wav": str(src_for_vc), "out_wav": str(dst)})

        if not prepared:
            return False

        ai_router.unload_ollama()
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            job_path = Path(tf.name)
            json.dump(
                {
                    "target_wav": str(ref),
                    "diffusion_steps": diffusion_steps,
                    "inference_cfg_rate": cfg_rate,
                    "items": prepared,
                },
                tf,
                indent=2,
            )

        try:
            with heavy_stage_lock:
                res = subprocess.run(
                    [
                        str(SEED_VC_PYTHON),
                        str(SEED_VC_WORKER),
                        "--job",
                        str(job_path),
                        "--seed-vc-dir",
                        str(SEED_VC_DIR),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
        finally:
            job_path.unlink(missing_ok=True)

        if res.returncode != 0:
            return False

        all_ok = True
        for p_item in prepared:
            out_p = Path(p_item["out_wav"])
            if out_p.exists() and out_p.stat().st_size > 2000:
                _apply_broadcast_presence_eq(out_p)
            else:
                all_ok = False
        return all_ok
    finally:
        for ts in temp_sources:
            ts.unlink(missing_ok=True)
