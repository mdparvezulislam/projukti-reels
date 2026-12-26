"""Tests for Publication Ledger Publish Now & Edit Schedule endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from core.db import SQLiteStore


def _seed_scheduled_pub(store: SQLiteStore, mp4_path: Path, status: str = "scheduled") -> int:
    store.init_schema()
    now = "2026-12-26T00:00:00+00:00"
    script_id = store.execute(
        "INSERT INTO scripts (title, hook, body_json, genre, language, status, visual_style, created_at, updated_at) "
        "VALUES ('Test Reel', 'Hook', '{}', 'tech', 'bn', 'rendered', 'threejs_3d', ?, ?)",
        (now, now),
    )
    render_id = store.execute(
        "INSERT INTO renders (script_id, final_mp4, duration_sec, resolution, qc_score, qc_passed, status, created_at) "
        "VALUES (?, ?, 30.0, '1080x1920', 96.0, 1, 'qc_passed', ?)",
        (script_id, str(mp4_path), now),
    )
    return store.execute(
        "INSERT INTO publications (render_id, platform, mode, status, scheduled_for) "
        "VALUES (?, 'youtube', 'live', ?, '2026-12-26T10:15:00+00:00')",
        (render_id, status),
    )


def test_reschedule_and_publish_now_atomic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = SQLiteStore(tmp_path / "pub_ctrl.db")
    mp4 = tmp_path / "reel.mp4"
    mp4.write_bytes(b"fake-mp4-data")
    pub_id = _seed_scheduled_pub(store, mp4, status="scheduled")

    monkeypatch.setattr(api_main, "sqlite_store", store)
    from api.security import ensure_token_available

    token = ensure_token_available()
    client = TestClient(api_main.app, headers={"X-Studio-Token": token})

    # 1. Invalid timestamp -> 422
    bad = client.patch(f"/api/publish/{pub_id}/schedule", json={"scheduled_for": "not-a-date"})
    assert bad.status_code == 422

    # 2. Valid timestamp updates cleanly to normalized UTC ISO
    ok = client.patch(
        f"/api/publish/{pub_id}/schedule",
        json={"scheduled_for": "2026-12-27T14:30:00+06:00"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["updated"] is True
    assert body["scheduled_for"] == "2026-12-27T08:30:00+00:00"

    # 3. Publish Now atomically claims scheduled -> queued and creates publish_due job
    pub_now = client.post(f"/api/publish/{pub_id}/publish-now")
    assert pub_now.status_code == 200
    pbody = pub_now.json()
    assert pbody["status"] == "queued"
    assert isinstance(pbody["job_id"], int)

    row = store.query_one("SELECT status FROM publications WHERE id = ?", (pub_id,))
    assert row is not None and row["status"] == "queued"

    # 4. Double-click Publish Now or Reschedule after claim -> 409 Conflict
    assert client.post(f"/api/publish/{pub_id}/publish-now").status_code == 409
    assert (
        client.patch(
            f"/api/publish/{pub_id}/schedule",
            json={"scheduled_for": "2026-12-28T10:00:00Z"},
        ).status_code
        == 409
    )


def test_parse_cloud_schedule_utc_bounds() -> None:
    from datetime import UTC, datetime, timedelta

    from agent.publisher import _parse_cloud_schedule_utc

    now = datetime.now(UTC)
    # Too soon (< 10 min) -> ineligible for Meta cloud schedule
    yt, fb, reason = _parse_cloud_schedule_utc((now + timedelta(minutes=3)).isoformat())
    assert yt is None and fb is None and reason == "less_than_10m_ahead"

    # Too far (> 29 days) -> ineligible for Meta cloud schedule
    yt, fb, reason = _parse_cloud_schedule_utc((now + timedelta(days=31)).isoformat())
    assert yt is None and fb is None and reason == "more_than_29d_ahead"

    # Valid future time (+2 hours) -> exact ISO Z + Unix timestamp
    target = now + timedelta(hours=2)
    yt, fb, reason = _parse_cloud_schedule_utc(target.isoformat())
    assert reason == ""
    assert yt is not None and yt.endswith("Z")
    assert fb == int(target.timestamp())
