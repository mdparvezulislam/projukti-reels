"""Queue resilience tests: heartbeats, checkpoints, bounded resume."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from core.db import SQLiteStore, utcnow_iso


def _seed_script(store: SQLiteStore) -> int:
    now = utcnow_iso()
    return store.execute(
        "INSERT INTO scripts (title, language, hook, body_json, status, created_at, updated_at) "
        "VALUES ('Q test', 'bn', 'h', '{}', 'draft', ?, ?)",
        (now, now),
    )


def test_heartbeat_and_checkpoint_roundtrip(tmp_path: Path) -> None:
    from core import job_resilience

    store = SQLiteStore(tmp_path / "q.db")
    jid = store.create_job("render_script", {"script_id": 1})
    job_resilience.heartbeat(jid, store=store)
    runtime = job_resilience.get_job_runtime(jid, store=store)
    assert runtime is not None
    assert runtime["heartbeat_at"]
    assert job_resilience.heartbeat_age_seconds(runtime["heartbeat_at"]) is not None
    cp = job_resilience.save_checkpoint(jid, "tts_ready", {"script_id": 7}, store=store)
    assert cp["stage"] == "tts_ready" and cp["script_id"] == 7
    loaded = job_resilience.load_checkpoint(jid, store=store)
    assert loaded is not None
    assert loaded["stage"] == "tts_ready" and loaded["script_id"] == 7
    job_resilience.clear_job_runtime(jid, store=store)
    assert job_resilience.get_job_runtime(jid, store=store) is None


def test_resume_attempt_block_after_cap(tmp_path: Path) -> None:
    from core import job_resilience

    store = SQLiteStore(tmp_path / "cap.db")
    jid = store.create_job("render_script", {"script_id": 1})
    job_resilience.save_checkpoint(jid, "tts_ready", {"script_id": 1}, store=store)
    attempts = [job_resilience.claim_resume_attempt(jid, max_attempts=2, store=store) for _ in range(3)]
    assert attempts == [1, 2, None]


def test_recovery_resumes_only_checkpointed_resumable_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api import worker as worker_module
    from api.worker import PipelineWorker
    from core import job_resilience
    from core.db import sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "re.db")
    sqlite_store.init_schema()
    monkeypatch.setattr(worker_module, "sqlite_store", sqlite_store)

    script_id = _seed_script(sqlite_store)
    jid_ck = sqlite_store.create_job("generate_script", {"auto_render": True}, dedupe_key=None)
    sqlite_store.execute("UPDATE jobs SET status = 'running' WHERE id = ?", (jid_ck,))
    job_resilience.save_checkpoint(jid_ck, "script_generated", {"script_id": script_id})
    jid_nocp = sqlite_store.create_job("render_script", {"script_id": script_id}, dedupe_key=None)
    sqlite_store.execute("UPDATE jobs SET status = 'running' WHERE id = ?", (jid_nocp,))
    jid_pub = sqlite_store.create_job("publish_reel", {"render_id": 1}, dedupe_key=None)
    sqlite_store.execute("UPDATE jobs SET status = 'running' WHERE id = ?", (jid_pub,))

    worker = PipelineWorker()
    result = worker._recover_interrupted_work()
    assert result["running_jobs_resumed"] == 1
    assert result["running_jobs_failed"] == 2

    old = sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (jid_ck,))
    assert old["status"] == "failed"
    assert "resumed as job #" in old["logs"]
    resumed = sqlite_store.query_one(
        "SELECT * FROM jobs WHERE job_type = 'generate_script' AND status = 'queued' AND id != ?",
        (jid_ck,),
    )
    assert resumed is not None
    assert resumed["dedupe_key"].startswith("resume:")
    cp = job_resilience.load_checkpoint(resumed["id"])
    assert cp and cp["stage"] == "script_generated" and int(cp["script_id"]) == script_id

    result2 = worker._recover_interrupted_work()
    assert result2 == {"running_jobs_failed": 0, "running_jobs_resumed": 0, "queued_publications_reconciled": 0}


def test_done_stage_resume_marks_job_completed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from api import worker as worker_module
    from api.worker import PipelineWorker
    from core import job_resilience
    from core.db import sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "done.db")
    sqlite_store.init_schema()
    monkeypatch.setattr(worker_module, "sqlite_store", sqlite_store)

    script_id = _seed_script(sqlite_store)
    jid = sqlite_store.create_job("render_script", {"script_id": script_id}, dedupe_key=None)
    job_resilience.save_checkpoint(jid, "qc_completed", {"script_id": script_id, "render_id": 5})
    worker = PipelineWorker()
    worker._execute_job(sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (jid,)))
    done = sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (jid,))
    assert done["status"] == "completed"
    assert "already completed" in done["logs"]


def test_executor_heartbeats_while_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from api import worker as worker_module
    from api.worker import PipelineWorker
    from core import job_resilience
    from core.db import sqlite_store

    monkeypatch.setattr(sqlite_store, "db_path", tmp_path / "hb.db")
    sqlite_store.init_schema()
    monkeypatch.setattr(worker_module, "sqlite_store", sqlite_store)
    monkeypatch.setenv("JOB_HEARTBEAT_INTERVAL_SECONDS", "0.05")

    _seed_script(sqlite_store)
    jid = sqlite_store.create_job("scrape_and_rank", {"include_youtube": False}, dedupe_key=None)
    job_row = sqlite_store.query_one("SELECT * FROM jobs WHERE id = ?", (jid,))
    worker = PipelineWorker()

    def fake_scrape(**kwargs):
        time.sleep(0.35)
        return {"ok": True}

    monkeypatch.setattr(worker_module, "run_all_scrapers", fake_scrape)
    worker._execute_job(job_row)
    runtime = job_resilience.get_job_runtime(jid)
    assert runtime is not None and runtime["heartbeat_at"]
    assert job_resilience.heartbeat_age_seconds(runtime["heartbeat_at"]) < 10
    done = sqlite_store.query_one("SELECT status FROM jobs WHERE id = ?", (jid,))
    assert done["status"] == "completed"
