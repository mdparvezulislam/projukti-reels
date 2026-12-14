"""Seed royalty-free stereo ambient BGM, broadcast transition SFX, and Bangla/UI fonts."""

from __future__ import annotations

import json
import math
import random
import struct
import wave
from pathlib import Path

import httpx

from core.config import settings

FONT_SOURCES = {
    "AnekBangla-Variable.ttf": (
        "https://github.com/google/fonts/raw/main/ofl/anekbangla/AnekBangla%5Bwdth%2Cwght%5D.ttf"
    ),
    "NotoSansBengali-Bold.ttf": (
        "https://github.com/google/fonts/raw/main/ofl/notosansbengali/NotoSansBengali%5Bwdth%2Cwght%5D.ttf"
    ),
    "HindSiliguri-SemiBold.ttf": (
        "https://github.com/google/fonts/raw/main/ofl/hindsiliguri/HindSiliguri-SemiBold.ttf"
    ),
    "HindSiliguri-Bold.ttf": (
        "https://github.com/google/fonts/raw/main/ofl/hindsiliguri/HindSiliguri-Bold.ttf"
    ),
    "Inter-Variable.ttf": (
        "https://github.com/google/fonts/raw/main/ofl/inter/Inter%5Bopsz%2Cwght%5D.ttf"
    ),
    "JetBrainsMono-Medium.ttf": (
        "https://github.com/google/fonts/raw/main/ofl/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf"
    ),
}


def generate_ambient_bgm(
    out_path: Path, base_freq: float, bpm: int, duration_sec: int = 65, force: bool = False
) -> None:
    """Synthesize a clean, royalty-free stereo warm tech ambient pad + pulse WAV track."""
    if not force and out_path.exists() and out_path.stat().st_size > 100_000:
        return

    sample_rate = 44100
    total_samples = sample_rate * duration_sec
    beat_sec = 60.0 / bpm

    chord_ratios = [
        [1.0, 1.1892, 1.4983, 2.0],
        [0.7937, 1.0, 1.1892, 1.5874],
        [1.1892, 1.4983, 1.7818, 2.3784],
        [0.8909, 1.1225, 1.3348, 1.7818],
    ]

    frames = bytearray()
    for i in range(total_samples):
        t = i / sample_rate
        bar_idx = int(t / (beat_sec * 4)) % len(chord_ratios)
        ratios = chord_ratios[bar_idx]

        beat_pos = (t % beat_sec) / beat_sec
        pulse = 0.60 + 0.40 * math.exp(-3.2 * beat_pos)

        left_val = 0.0
        right_val = 0.0
        for idx, ratio in enumerate(ratios):
            freq = base_freq * ratio
            detune = 0.35 * (idx + 1)
            left_val += math.sin(2.0 * math.pi * freq * t) * (0.28 / (idx + 1))
            right_val += math.sin(2.0 * math.pi * (freq + detune) * t) * (0.28 / (idx + 1))
            left_val += 0.05 * math.sin(4.0 * math.pi * freq * t)
            right_val += 0.05 * math.sin(4.0 * math.pi * (freq + detune) * t)

        sub = 0.17 * math.sin(2.0 * math.pi * (base_freq * 0.5) * t) * math.exp(-4.8 * beat_pos)
        env = 1.0
        if t < 1.5:
            env = t / 1.5
        elif t > duration_sec - 1.5:
            env = (duration_sec - t) / 1.5

        s_l = max(-0.95, min(0.95, (left_val * pulse + sub) * 0.22 * env))
        s_r = max(-0.95, min(0.95, (right_val * pulse + sub) * 0.22 * env))
        frames.extend(struct.pack("<hh", int(s_l * 32767), int(s_r * 32767)))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))


def generate_sfx_library() -> list[str]:
    """Synthesize subtle stereo broadcast transition whoosh & pop SFX."""
    sfx_dir = settings.assets_dir / "sfx"
    sfx_dir.mkdir(parents=True, exist_ok=True)
    sr = 44100

    # 1. Soft air whoosh (0.36s)
    whoosh_path = sfx_dir / "whoosh_transition.wav"
    rng = random.Random(42)
    lp = 0.0
    frames = bytearray()
    dur = 0.36
    for i in range(int(sr * dur)):
        t = i / sr
        env = math.sin(math.pi * (t / dur)) ** 1.4
        noise = rng.uniform(-1.0, 1.0)
        cutoff = 0.04 + 0.14 * math.sin(math.pi * (t / dur))
        lp = lp + cutoff * (noise - lp)
        tone = 0.15 * math.sin(2.0 * math.pi * (110.0 + 180.0 * (t / dur)) * t)
        val = max(-0.9, min(0.9, (lp * 0.65 + tone) * env * 0.35))
        sample = int(val * 32767)
        frames.extend(struct.pack("<hh", sample, sample))
    with wave.open(str(whoosh_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))

    # 2. Crisp UI pop (0.12s)
    pop_path = sfx_dir / "pop_reveal.wav"
    p_frames = bytearray()
    p_dur = 0.12
    for i in range(int(sr * p_dur)):
        t = i / sr
        env = math.exp(-32.0 * t)
        freq = 540.0 * math.exp(-10.0 * t) + 180.0
        val = max(-0.9, min(0.9, math.sin(2.0 * math.pi * freq * t) * env * 0.30))
        sample = int(val * 32767)
        p_frames.extend(struct.pack("<hh", sample, sample))
    with wave.open(str(pop_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(p_frames))

    return [str(whoosh_path), str(pop_path)]


def seed_bgm_library(force: bool = False) -> list[dict[str, str]]:
    bgm_dir = settings.assets_dir / "bgm"
    tracks = [
        {"file": "tech_pulse_118.wav", "freq": 220.0, "bpm": 118, "mood": "energetic_tech"},
        {"file": "ambient_horizon_96.wav", "freq": 196.0, "bpm": 96, "mood": "calm_explainer"},
        {"file": "cyber_focus_124.wav", "freq": 246.94, "bpm": 124, "mood": "coding_fast"},
    ]
    manifest = []
    for item in tracks:
        p = bgm_dir / str(item["file"])
        generate_ambient_bgm(p, float(item["freq"]), int(item["bpm"]), force=force)
        manifest.append(
            {
                "filename": str(item["file"]),
                "path": str(p),
                "mood": str(item["mood"]),
                "license_type": "procedural_cc0_original",
                "source_url": "local://generated-ambient-synth",
            }
        )
    (bgm_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def seed_fonts() -> dict[str, str]:
    fonts_dir = settings.assets_dir / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        for filename, url in FONT_SOURCES.items():
            dest = fonts_dir / filename
            if dest.exists() and dest.stat().st_size > 10_000:
                results[filename] = "cached"
                continue
            try:
                resp = client.get(url)
                resp.raise_for_status()
                dest.write_bytes(resp.content)
                results[filename] = f"downloaded ({len(resp.content)} bytes)"
            except Exception as exc:
                results[filename] = f"fallback_system ({exc})"
    return results


def main() -> None:
    bgm = seed_bgm_library(force=True)
    sfx = generate_sfx_library()
    fonts = seed_fonts()
    print(f"BGM tracks seeded: {len(bgm)}")
    print(f"SFX tracks seeded: {len(sfx)}")
    for fname, status in fonts.items():
        print(f"Font {fname}: {status}")


if __name__ == "__main__":
    main()
