"""Regression tests for closed-loop QC self-healing, 12 kHz auto-notch & chroma-green guards."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image

from agent.qc_agent import (
    _audit_scene_diversity,
    _auto_heal_12k_chirp,
    _measure_12k_chirp,
    _record_quality_alert,
)
from agent.visual_qa_agent import chroma_green_ratio
from core.config import settings
from core.db import sqlite_store


def test_auto_heal_12k_chirp_obliterates_ringing_tone(tmp_path: Path) -> None:
    mp4 = tmp_path / "chirp_test.mp4"
    # Generate 2s video + 400 Hz speech-like tone mixed with loud 12,000 Hz Nyquist ringing spike
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "color=c=black:s=320x320:d=2:r=30",
            "-f", "lavfi", "-i", "sine=frequency=400:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=12000:duration=2",
            "-filter_complex", "[1:a]volume=0.35[v];[2:a]volume=0.45[c];[v][c]amix=inputs=2:duration=first[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2",
            str(mp4),
        ],
        check=True,
    )

    voice_before, spike_before = _measure_12k_chirp(mp4)
    assert voice_before > 2.0
    assert spike_before > 100.0

    healed, before_val, after_val = _auto_heal_12k_chirp(mp4)
    assert healed is True
    assert before_val > 100.0
    assert after_val < 2.0


def test_chroma_green_ratio_detects_green_screen_and_ignores_dark_cinema(tmp_path: Path) -> None:
    green_img = tmp_path / "green.png"
    dark_img = tmp_path / "dark.png"
    Image.new("RGB", (128, 128), (12, 235, 18)).save(green_img)
    Image.new("RGB", (128, 128), (18, 32, 64)).save(dark_img)

    assert chroma_green_ratio(green_img) > 0.90
    assert chroma_green_ratio(dark_img) < 0.05


def test_scene_diversity_audit_flags_consecutive_repeats(monkeypatch) -> None:
    fake_rows = [
        {"order_no": 1, "stage_data_json": json.dumps({"visual_mode": "cinema_live_bleed", "transition_fx": "dissolve"})},
        {"order_no": 2, "stage_data_json": json.dumps({"visual_mode": "cinema_live_bleed", "transition_fx": "circleopen"})},
        {"order_no": 3, "stage_data_json": json.dumps({"visual_mode": "split_editorial", "transition_fx": "circleopen"})},
    ]
    monkeypatch.setattr(sqlite_store, "query_all", lambda *args, **kwargs: fake_rows)
    issues = _audit_scene_diversity(999, "threejs_3d")
    assert any("visual_mode='cinema_live_bleed'" in m for m in issues)
    assert any("transition_fx='circleopen'" in m for m in issues)


def test_record_quality_alert_writes_valid_jsonl(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "out_dir", tmp_path)
    _record_quality_alert(
        render_id=189,
        script_id=147,
        severity="info",
        code="AUDIO_12K_AUTO_HEALED",
        detail="Test auto-heal event",
        auto_fixed=True,
    )
    alert_file = tmp_path / "logs" / "agent_quality_alerts.jsonl"
    assert alert_file.exists()
    row = json.loads(alert_file.read_text(encoding="utf-8").strip())
    assert row["code"] == "AUDIO_12K_AUTO_HEALED"
    assert row["auto_fixed"] is True
    assert row["render_id"] == 189
