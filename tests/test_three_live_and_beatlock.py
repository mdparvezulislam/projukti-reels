"""Tests for Google three-live-cli Python bridge and SciPy STFT vocal beat-lock."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from engine.beatlock import extract_vocal_beats, snap_times_to_beats
from engine.three_live_bridge import (
    build_props_validation_script,
    export_three_js_glb,
    three_live_available,
    validate_three_js_scene,
)


def _write_pulsed_speech_wav(path: Path, pulse_times: list[float], dur_sec: float = 3.0, sr: int = 16000) -> None:
    total = int(dur_sec * sr)
    samples: list[int] = []
    for i in range(total):
        t = i / sr
        env = 0.04
        for pt in pulse_times:
            if pt <= t <= pt + 0.14:
                env = 0.85
                break
        val = env * (0.6 * math.sin(2 * math.pi * 620 * t) + 0.4 * math.sin(2 * math.pi * 1450 * t))
        samples.append(max(-32767, min(32767, int(val * 32767))))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def test_beatlock_detects_vocal_onsets_and_snaps_cues(tmp_path: Path) -> None:
    wav = tmp_path / "beats.wav"
    _write_pulsed_speech_wav(wav, pulse_times=[0.55, 1.32, 2.15], dur_sec=3.0)
    beats = extract_vocal_beats(wav, duration_sec=3.0, max_beats=6, min_gap_sec=0.4)
    assert len(beats) >= 2
    assert any(abs(b - 0.55) <= 0.15 for b in beats)
    assert any(abs(b - 1.32) <= 0.15 for b in beats)

    snapped = snap_times_to_beats([0.62, 1.40, 2.80], beats, tolerance_sec=0.22)
    assert abs(snapped[0] - 0.55) <= 0.15
    assert abs(snapped[1] - 1.32) <= 0.15
    assert snapped[2] == 2.80


def test_three_live_bridge_validates_and_exports_glb(tmp_path: Path) -> None:
    js = build_props_validation_script(
        [
            {"kind": "octahedron", "pos": [1.2, 0.9, -1.5], "scale": [0.5, 0.5, 0.5], "color": "#22D3EE"},
            {"kind": "torus", "pos": [-1.2, 0.5, -1.8], "scale": [0.6, 0.6, 0.6], "color": "#A78BFA"},
        ],
        accent="#22D3EE",
        accent2="#A78BFA",
    )
    assert "AmbientLight" in js
    assert "OctahedronGeometry" in js

    if not three_live_available():
        rep = validate_three_js_scene(js)
        assert rep.available is False
        assert rep.ok is True
        return

    rep = validate_three_js_scene(js)
    assert rep.available is True
    assert rep.ok is True
    assert rep.meshes == 2
    assert rep.vertices > 0

    out_glb = tmp_path / "props.glb"
    assert export_three_js_glb(js, out_glb) is True
    assert out_glb.exists() and out_glb.stat().st_size > 1000
