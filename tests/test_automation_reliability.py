"""Regression tests for the Phase 11 automation reliability upgrade."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException

from api.worker import PipelineWorker, autopilot_slot_in_grace_window
from core.db import SQLiteStore, sqlite_store, utcnow_iso


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "automation.db")
    sqlite_store.init_schema()
    return sqlite_store


def _seed_script(store: SQLiteStore) -> int:
    now = utcnow_iso()
    return store.execute(
        "INSERT INTO scripts (title, language, hook, body_json, status, created_at, updated_at) "
        "VALUES ('Reliability test', 'bn', 'hook', '{}', 'draft', ?, ?)",
        (now, now),
    )


def _seed_render(store: SQLiteStore, script_id: int, *, final_mp4: str = "") -> int:
    return store.execute(
        "INSERT INTO renders (script_id, final_mp4, duration_sec, resolution, qc_score, qc_passed, status, created_at) "
        "VALUES (?, ?, 10.0, '1080x1920', 95.0, 1, 'qc_passed', ?)",
        (script_id, final_mp4, utcnow_iso()),
    )


def _seed_destination(store: SQLiteStore) -> int:
    return store.execute(
        "INSERT INTO destinations (dest_type, name, external_id, created_at) "
        "VALUES ('facebook_page', 'Reliability Page', 'page-1', ?)",
        (utcnow_iso(),),
    )


def _seed_scheduled_pub(
    store: SQLiteStore,
    render_id: int,
    destination_id: int | None,
    *,
    mode: str = "sandbox",
    scheduled_for: str,
    platform: str = "facebook",
    attempt_count: int = 0,
) -> int:
    return store.execute(
        "INSERT INTO publications (render_id, destination_id, platform, mode, scheduled_for, status, attempt_count) "
        "VALUES (?, ?, ?, ?, ?, 'scheduled', ?)",
        (render_id, destination_id, platform, mode, scheduled_for, attempt_count),
    )


def _seed_queued_pub(store: SQLiteStore, render_id: int) -> int:
    now = utcnow_iso()
    return store.execute(
        "INSERT INTO publications (render_id, platform, mode, scheduled_for, status, attempt_count, claimed_at) "
        "VALUES (?, 'facebook', 'sandbox', ?, 'queued', 1, ?)",
        (render_id, now, now),
    )


def _seed_publish_due_job(
    store: SQLiteStore, pub_id: int, render_id: int, *, status: str = "running"
) -> int:
    job_id = store.create_job(
        "publish_due",
        {
            "publication_id": pub_id,
            "render_id": render_id,
            "platform": "facebook",
            "destination_id": None,
            "mode": "sandbox",
        },
    )
    store.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))
    return job_id


def _latest_publish_job(store: SQLiteStore) -> dict:
    job = store.query_one(
        "SELECT * FROM jobs WHERE job_type = 'publish_due' ORDER BY id DESC LIMIT 1"
    )
    assert job is not None
    return job


def test_job_dedupe_is_active_only_and_claim_is_atomic(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "dedupe.db")
    first = store.create_job("scrape_and_rank", {"v": 1}, dedupe_key="trends:bootstrap")
    duplicate = store.create_job("scrape_and_rank", {"v": 2}, dedupe_key="trends:bootstrap")
    assert duplicate == first
    rows = store.query_all("SELECT * FROM jobs WHERE job_type = 'scrape_and_rank'")
    assert len(rows) == 1
    assert '"v": 1' in rows[0]["payload_json"]

    # Terminal jobs release the occurrence key so the next scheduled cycle can enqueue.
    store.execute("UPDATE jobs SET status = 'completed' WHERE id = ?", (first,))
    second = store.create_job("scrape_and_rank", {"v": 3}, dedupe_key="trends:bootstrap")
    assert second != first
    plain_one = store.create_job("manual_plain", {})
    plain_two = store.create_job("manual_plain", {})
    assert plain_one != plain_two

    index_row = store.query_one(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_jobs_dedupe_key'"
    )
    assert index_row and "WHERE" in index_row["sql"]

    ids = [store.create_job("atomic_claim", {"seq": i}) for i in range(24)]

    def claim(_: int) -> dict | None:
        return store.claim_next_job(("atomic_claim",))

    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = [row for row in pool.map(claim, range(40)) if row]
    assert len(claimed) == len(ids)
    assert {int(row["id"]) for row in claimed} == set(ids)


def test_prune_keeps_publication_history_and_active_job_renders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import storage

    store = SQLiteStore(tmp_path / "retention.db")
    monkeypatch.setattr(storage, "sqlite_store", store)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setattr(storage.settings, "out_dir", out_dir)
    monkeypatch.setattr(storage.settings, "assets_dir", tmp_path / "assets")

    script_id = _seed_script(store)
    render_ids = []
    paths = {}
    for name in ("published", "active", "plain", "latest"):
        path = out_dir / f"{name}.mp4"
        path.write_bytes(b"mp4data")
        paths[name] = path
        render_ids.append(_seed_render(store, script_id, final_mp4=str(path)))
    published_id, active_id, plain_id, latest_id = render_ids
    store.execute(
        "INSERT INTO publications (render_id, platform, mode, status, posted_at) "
        "VALUES (?, 'facebook', 'sandbox', 'published_sandbox', ?)",
        (published_id, utcnow_iso()),
    )
    store.create_job("publish_reel", {"render_id": active_id})

    removed = storage.prune_duplicate_renders(script_id, keep_latest=1)
    assert removed == 1
    assert store.query_one("SELECT id FROM renders WHERE id = ?", (plain_id,)) is None
    assert not paths["plain"].exists()
    for kept_id, name in ((published_id, "published"), (active_id, "active"), (latest_id, "latest")):
        assert store.query_one("SELECT id FROM renders WHERE id = ?", (kept_id,)) is not None
        assert paths[name].exists()
    assert store.query_one(
        "SELECT id FROM publications WHERE render_id = ?", (published_id,)
    ) is not None


def test_scheduled_publish_claims_once_and_completes(db, monkeypatch: pytest.MonkeyPatch) -> None:
    script_id = _seed_script(db)
    render_id = _seed_render(db, script_id)
    destination_id = _seed_destination(db)
    pub_id = _seed_scheduled_pub(
        db,
        render_id,
        destination_id,
        scheduled_for=(datetime.now(UTC) - timedelta(seconds=30)).isoformat(),
    )
    worker = PipelineWorker()
    calls: list[dict] = []

    def fake_publish_render(**kwargs):
        calls.append(kwargs)
        result_id = db.execute(
            "INSERT INTO publications (render_id, destination_id, platform, mode, post_id, url, posted_at, status) "
            "VALUES (?, ?, 'facebook', 'sandbox', 'sbx_test', 'sandbox://fb/test', ?, 'published_sandbox')",
            (render_id, destination_id, utcnow_iso()),
        )
        return [
            {
                "publication_id": result_id,
                "destination_id": destination_id,
                "platform": "facebook",
                "status": "published_sandbox",
                "url": "sandbox://fb/test",
            }
        ]

    monkeypatch.setattr("api.worker.publish_render", fake_publish_render)
    asyncio.run(worker._check_scheduled_publications())
    claimed = db.query_one("SELECT * FROM publications WHERE id = ?", (pub_id,))
    assert claimed is not None and claimed["status"] == "queued"
    assert claimed["attempt_count"] == 1 and claimed["claimed_at"]
    job = _latest_publish_job(db)
    assert job["dedupe_key"] == f"scheduled_publish:{pub_id}:attempt:1"

    # A duplicate scheduler tick cannot enqueue the same claim twice.
    asyncio.run(worker._check_scheduled_publications())
    assert db.query_one("SELECT COUNT(*) AS c FROM jobs WHERE job_type = 'publish_due'")["c"] == 1

    worker._execute_job(job)
    done = db.query_one("SELECT * FROM jobs WHERE id = ?", (job["id"],))
    assert done["status"] == "completed" and done["progress_pct"] == 100
    assert calls and calls[0]["mode"] == "sandbox"
    assert calls[0]["destination_ids"] == [destination_id]
    assert calls[0]["auto_cleanup"] is False
    assert db.query_one("SELECT id FROM publications WHERE id = ?", (pub_id,)) is None
    pubs = db.query_all("SELECT status FROM publications WHERE render_id = ?", (render_id,))
    assert [p["status"] for p in pubs] == ["published_sandbox"]


def test_scheduled_publish_transient_retry_exhausts_after_three_attempts(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    script_id = _seed_script(db)
    render_id = _seed_render(db, script_id)
    pub_id = _seed_scheduled_pub(
        db,
        render_id,
        None,
        scheduled_for=(datetime.now(UTC) - timedelta(seconds=30)).isoformat(),
    )
    worker = PipelineWorker()
    calls = 0

    def fake_publish_render(**kwargs):
        nonlocal calls
        calls += 1
        return [{"platform": "facebook", "status": "failed", "error": "The write operation timed out"}]

    monkeypatch.setattr("api.worker.publish_render", fake_publish_render)
    for expected_attempt in (1, 2, 3):
        if expected_attempt > 1:
            db.execute(
                "UPDATE publications SET scheduled_for = ? WHERE id = ?",
                ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), pub_id),
            )
        asyncio.run(worker._check_scheduled_publications())
        job = _latest_publish_job(db)
        worker._execute_job(job)
        pub = db.query_one("SELECT * FROM publications WHERE id = ?", (pub_id,))
        assert pub["attempt_count"] == expected_attempt
        assert "timed out" in pub["error_message"]
        if expected_attempt < 3:
            assert pub["status"] == "scheduled"
            assert pub["scheduled_for"] > datetime.now(UTC).isoformat()
            assert db.query_one("SELECT status FROM jobs WHERE id = ?", (job["id"],))["status"] == "failed"
        else:
            assert pub["status"] == "failed"

    assert calls == 3
    assert db.query_one("SELECT COUNT(*) AS c FROM jobs WHERE job_type = 'publish_due'")["c"] == 3
    # A terminal publication must never be picked up again by the scheduler.
    asyncio.run(worker._check_scheduled_publications())
    assert db.query_one("SELECT COUNT(*) AS c FROM jobs WHERE job_type = 'publish_due'")["c"] == 3


def test_scheduled_publish_permanent_error_is_not_retried(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    script_id = _seed_script(db)
    render_id = _seed_render(db, script_id)
    pub_id = _seed_scheduled_pub(
        db,
        render_id,
        None,
        scheduled_for=(datetime.now(UTC) - timedelta(seconds=30)).isoformat(),
    )
    worker = PipelineWorker()
    calls = 0

    def fake_publish_render(**kwargs):
        nonlocal calls
        calls += 1
        failed_id = db.execute(
            "INSERT INTO publications (render_id, platform, mode, status, error_message) "
            "VALUES (?, 'facebook', 'sandbox', 'failed', "
            "'Facebook Reels init failed (403): permission denied')",
            (render_id,),
        )
        return [
            {
                "publication_id": failed_id,
                "platform": "facebook",
                "status": "failed",
                "error": "Facebook Reels init failed (403): permission denied",
            }
        ]

    monkeypatch.setattr("api.worker.publish_render", fake_publish_render)
    asyncio.run(worker._check_scheduled_publications())
    worker._execute_job(_latest_publish_job(db))
    pub = db.query_one("SELECT * FROM publications WHERE id = ?", (pub_id,))
    assert pub["status"] == "failed" and pub["attempt_count"] == 1
    assert "403" in pub["error_message"]
    assert calls == 1
    assert db.query_all("SELECT id FROM publications WHERE render_id = ?", (render_id,)) == [
        {"id": pub_id}
    ]
    assert db.query_one("SELECT COUNT(*) AS c FROM jobs WHERE job_type = 'publish_due'")["c"] == 1


def test_recovery_reconciles_inflight_publications_without_double_post(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    script_id = _seed_script(db)
    render_a = _seed_render(db, script_id)
    render_b = _seed_render(db, script_id)
    render_c = _seed_render(db, script_id)
    render_d = _seed_render(db, script_id)
    pub_a = _seed_queued_pub(db, render_a)
    pub_b = _seed_queued_pub(db, render_b)
    pub_c = _seed_queued_pub(db, render_c)
    pub_d = _seed_queued_pub(db, render_d)
    job_a = _seed_publish_due_job(db, pub_a, render_a, status="running")
    job_c = _seed_publish_due_job(db, pub_c, render_c, status="running")
    job_d = _seed_publish_due_job(db, pub_d, render_d, status="queued")
    success_c = db.execute(
        "INSERT INTO publications (render_id, platform, mode, status, posted_at) "
        "VALUES (?, 'facebook', 'sandbox', 'published_sandbox', ?)",
        (render_c, utcnow_iso()),
    )
    worker = PipelineWorker()

    result = worker._recover_interrupted_work()
    assert result == {
        "running_jobs_failed": 2,
        "running_jobs_resumed": 0,
        "queued_publications_reconciled": 3,
    }
    failed_a = db.query_one("SELECT * FROM jobs WHERE id = ?", (job_a,))
    failed_c = db.query_one("SELECT * FROM jobs WHERE id = ?", (job_c,))
    assert failed_a["status"] == "failed" and "Interrupted by server restart" in failed_a["logs"]
    assert failed_c["status"] == "failed"
    assert db.query_one("SELECT * FROM publications WHERE id = ?", (pub_a,))["status"] == "failed"
    assert "verify the platform" in db.query_one(
        "SELECT * FROM publications WHERE id = ?", (pub_a,)
    )["error_message"]
    pub_b_row = db.query_one("SELECT * FROM publications WHERE id = ?", (pub_b,))
    assert pub_b_row["status"] == "scheduled" and pub_b_row["claimed_at"] == ""
    assert db.query_one("SELECT id FROM publications WHERE id = ?", (pub_c,)) is None
    assert db.query_one("SELECT id FROM publications WHERE id = ?", (success_c,)) is not None
    assert db.query_one("SELECT status FROM publications WHERE id = ?", (pub_d,))["status"] == "queued"
    assert db.query_one("SELECT status FROM jobs WHERE id = ?", (job_d,))["status"] == "queued"

    # Recovery is idempotent and leaves the still-queued job alone.
    before_logs = failed_a["logs"]
    assert worker._recover_interrupted_work() == {
        "running_jobs_failed": 0,
        "running_jobs_resumed": 0,
        "queued_publications_reconciled": 0,
    }
    assert db.query_one("SELECT logs FROM jobs WHERE id = ?", (job_a,))["logs"] == before_logs


def test_autopilot_slot_grace_window() -> None:
    now = datetime(2026, 1, 1, 10, 7, tzinfo=UTC)
    assert autopilot_slot_in_grace_window("10:05", now) is True
    assert autopilot_slot_in_grace_window("10:07", now) is True
    assert autopilot_slot_in_grace_window("10:22", now) is False
    assert autopilot_slot_in_grace_window("22:22", now) is False
    assert autopilot_slot_in_grace_window("not-a-time", now) is False


def test_autopilot_catches_late_tick_and_dedupes(db, monkeypatch: pytest.MonkeyPatch) -> None:
    db.set_setting("TIMEZONE", "UTC")
    db.set_setting("TRENDS_AUTO_REFRESH_HOURS", "0")
    db.set_setting("AUTO_PRODUCE_INTERVAL_HOURS", "0")
    db.set_setting("AUTO_LONG_DAILY_TARGET", "0")
    db.execute(
        "INSERT INTO autopilot_rules (name, slots_csv, jitter_minutes, enabled, created_at) "
        "VALUES ('catchup', '09:30', 0, 1, ?)",
        (utcnow_iso(),),
    )

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            fixed = datetime(2026, 1, 1, 10, 7, 30, tzinfo=UTC)
            return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)

    monkeypatch.setattr("api.worker.datetime", FrozenDateTime)
    monkeypatch.setattr("api.worker.compute_slot_with_jitter", lambda *args, **kwargs: "10:05")
    worker = PipelineWorker()
    asyncio.run(worker._check_autopilot_rules())
    jobs = db.query_all("SELECT * FROM jobs WHERE job_type = 'autopilot_run'")
    assert len(jobs) == 1
    assert db.query_all("SELECT * FROM settings WHERE key LIKE 'AUTOPILOT_FIRED_%'")

    # Simulate losing the marker after job insertion: the active dedupe key still wins.
    db.execute("DELETE FROM settings WHERE key LIKE 'AUTOPILOT_FIRED_%'")
    asyncio.run(worker._check_autopilot_rules())
    assert len(db.query_all("SELECT * FROM jobs WHERE job_type = 'autopilot_run'")) == 1


def test_retry_endpoint_refuses_active_job(db) -> None:
    from api.main import retry_job

    job_id = db.create_job("render_script", {"script_id": 1})
    with pytest.raises(HTTPException) as exc_info:
        retry_job(job_id)
    assert exc_info.value.status_code == 409
    db.execute("UPDATE jobs SET status = 'failed' WHERE id = ?", (job_id,))
    retry = retry_job(job_id)
    assert retry["retried"] is True and retry["job_id"] != job_id
