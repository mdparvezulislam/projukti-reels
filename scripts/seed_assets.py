"""Seed royalty-free procedural ambient BGM tracks & verify/download Bangla + UI fonts."""

from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

import httpx

from core.config import settings


FONT_SOURCES = {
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


def generate_ambient_bgm(out_path: Path, base_freq: float, bpm: int, duration_sec: int = 65) -> None:
    """Synthesize a clean, royalty-free warm tech ambient pad + subtle pulse WAV track."""
    if out_path.exists() and out_path.stat().st_size > 100_000:
        return

    sample_rate = 44100
    total_samples = sample_rate * duration_sec
    beat_sec = 60.0 / bpm

    # Minor pentatonic tech chord progression (Am -> F -> C -> G intervals)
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

        # Smooth crossfade envelope across beats
        beat_pos = (t % beat_sec) / beat_sec
        pulse = 0.55 + 0.45 * math.exp(-3.5 * beat_pos)

        val = 0.0
        for idx, ratio in enumerate(ratios):
            freq = base_freq * ratio
            # Soft sine + subtle harmonic
            val += math.sin(2.0 * math.pi * freq * t) * (0.28 / (idx + 1))
            val += 0.06 * math.sin(4.0 * math.pi * freq * t)

        # Gentle sub-bass pulse on downbeat
        sub = 0.16 * math.sin(2.0 * math.pi * (base_freq * 0.5) * t) * math.exp(-5.0 * beat_pos)
        sample = (val * pulse + sub) * 0.22

        # Fade in / out 1.5s
        if t < 1.5:
            sample *= t / 1.5
        elif t > duration_sec - 1.5:
            sample *= (duration_sec - t) / 1.5

        clamped = max(-0.95, min(0.95, sample))
        frames.extend(struct.pack("<h", int(clamped * 32767)))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))


def seed_bgm_library() -> list[dict[str, str]]:
    bgm_dir = settings.assets_dir / "bgm"
    tracks = [
        {"file": "tech_pulse_118.wav", "freq": 220.0, "bpm": 118, "mood": "energetic_tech"},
        {"file": "ambient_horizon_96.wav", "freq": 196.0, "bpm": 96, "mood": "calm_explainer"},
        {"file": "cyber_focus_124.wav", "freq": 246.94, "bpm": 124, "mood": "coding_fast"},
    ]
    manifest = []
    for item in tracks:
        p = bgm_dir / str(item["file"])
        generate_ambient_bgm(p, float(item["freq"]), int(item["bpm"]))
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
    bgm = seed_bgm_library()
    fonts = seed_fonts()
    print(f"BGM tracks seeded: {len(bgm)}")
    for fname, status in fonts.items():
        print(f"Font {fname}: {status}")


if __name__ == "__main__":
    main()
