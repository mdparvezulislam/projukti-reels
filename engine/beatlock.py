"""Zero-dependency SciPy STFT Spectral-Flux Beat-Lock for frame-accurate Reels editing.

Inspired by `gemini-beatlock` onset tracking: detects exact speech/syllable punch
moments inside the 250-4000 Hz vocal band so Premiere Pro entrances, SVG pops,
metric counters, and micro-SFX snap cleanly to the real spoken voice.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
from scipy.signal import stft


def extract_vocal_beats(
    wav_path: Path | None,
    *,
    duration_sec: float = 6.0,
    max_beats: int = 6,
    min_gap_sec: float = 0.48,
) -> list[float]:
    """Return sorted onset beat timestamps (seconds) inside a scene narration WAV."""
    if wav_path is None or not Path(wav_path).exists():
        return []
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            n_frames = wf.getnframes()
            if sr <= 0 or n_frames < sr // 4:
                return []
            raw = wf.readframes(n_frames)
        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            pcm = pcm.reshape(-1, ch).mean(axis=1)
        if pcm.size < 1024:
            return []

        nperseg = min(1024, max(256, (sr // 30) * 2))
        noverlap = nperseg // 2
        freqs, times, zxx = stft(pcm, fs=sr, nperseg=nperseg, noverlap=noverlap)
        mag = np.abs(zxx)
        band = (freqs >= 250.0) & (freqs <= 4000.0)
        if not np.any(band):
            return []
        band_mag = mag[band, :]
        # Half-wave rectified spectral flux captures crisp syllable/word onsets
        diff = np.diff(band_mag, axis=1, prepend=band_mag[:, :1])
        flux = np.maximum(0.0, diff).mean(axis=0)
        if flux.size < 3 or float(flux.max()) < 1e-5:
            return []

        norm = flux / float(flux.max())
        thresh = max(0.32, float(np.percentile(norm, 78)))
        # Collect candidate local maxima above threshold inside safe scene window
        hi_limit = max(0.6, float(duration_sec) - 0.55)
        cands: list[tuple[float, float]] = []
        for i in range(1, len(norm) - 1):
            t_sec = float(times[i])
            if t_sec < 0.14 or t_sec > hi_limit:
                continue
            if norm[i] >= thresh and norm[i] >= norm[i - 1] and norm[i] >= norm[i + 1]:
                cands.append((float(norm[i]), t_sec))

        # Greedy strongest-first selection enforcing min_gap_sec
        cands.sort(key=lambda x: x[0], reverse=True)
        picked: list[float] = []
        for _, t_sec in cands:
            if all(abs(t_sec - p) >= min_gap_sec for p in picked):
                picked.append(round(t_sec, 2))
                if len(picked) >= max_beats:
                    break
        picked.sort()
        return picked
    except Exception:
        return []


def snap_times_to_beats(
    target_times: list[float],
    beats: list[float],
    *,
    tolerance_sec: float = 0.24,
) -> list[float]:
    """Snap planned visual reveal timestamps onto nearby real STFT vocal onset beats."""
    if not beats:
        return [round(float(t), 2) for t in target_times]
    out: list[float] = []
    for t in target_times:
        tf = float(t)
        nearest = min(beats, key=lambda b: abs(b - tf))
        if abs(nearest - tf) <= tolerance_sec:
            out.append(round(nearest, 2))
        else:
            out.append(round(tf, 2))
    return out
