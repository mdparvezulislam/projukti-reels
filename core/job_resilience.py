"""Resilience metadata for queued jobs: heartbeats and resumable checkpoints.

The operational SQLite database (``core.db.sqlite_store``) owns the ``jobs``,
``scripts`` and ``renders`` tables. This module deliberately keeps its own small
side table so no schema change in ``core/db.py`` is required::

    job_runtime (
        job_id          INTEGER PRIMARY KEY,
        heartbeat_at    TEXT NOT NULL DEFAULT '',
        checkpoint_json TEXT NOT NULL DEFAULT '',
        resume_count    INTEGER NOT NULL DEFAULT 0,
        updated_at      TEXT NOT NULL DEFAULT ''
    )

The table is created lazily on first use through ``store.write_conn()``. Every
public helper accepts an optional ``store`` (an instance of
``core.db.SQLiteStore``) so the worker can pass its module-level store, which is
what tests monkeypatch. When omitted, the module-level ``sqlite_store`` is used,
with a small fallback so tests that patch ``core.db.sqlite_store`` also work.

Checkpoint document shape::

    {"stage": "tts_ready", "script_id": 12, "saved_at": "..."}

Stages emitted by ``api.worker`` are, in order: ``script_generated`` ->
``tts_ready`` -> ``visuals_ready`` -> ``render_created`` -> ``qc_completed``.
Heartbeats alone create a row with an empty checkpoint.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from core import db as _db
from core.db import sqlite_store

TABLE_NAME = "job_runtime"
MAX_RESUME_ATTEMPTS = 3
HEARTBEAT_STALE_SECONDS = 60.0

# Keep a handle to the import-time singleton so we can tell whether a test
# replaced ``core.job_resilience.sqlite_store`` or ``core.db.sqlite_store``.
_IMPORTED_STORE = sqlite_store


def _resolve_store(store: Any | None = None) -> Any:
    """Resolve the store to use: explicit arg > patched module attr > core.db."""
    if store is not None:
        return store
    if sqlite_store is not _IMPORTED_STORE:
        return sqlite_store  # patched on this module
    return getattr(_db, "sqlite_store", sqlite_store)


def _timestamp(now: str | datetime | None = None) -> str:
    if isinstance(now, datetime):
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return now.isoformat()
    if now:
        return str(now)
    return datetime.now(UTC).isoformat()


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value))
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
            job_id INTEGER PRIMARY KEY,
            heartbeat_at TEXT NOT NULL DEFAULT '',
            checkpoint_json TEXT NOT NULL DEFAULT '',
            resume_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{TABLE_NAME}_heartbeat_at "
        f"ON {TABLE_NAME}(heartbeat_at)"
    )


def ensure_schema(store: Any | None = None) -> None:
    """Lazily create the ``job_runtime`` table (idempotent, safe to call often)."""
    s = _resolve_store(store)
    with s.write_conn() as conn:
        _ensure_table(conn)


ensure_job_runtime_table = ensure_schema


def _row_to_runtime(row: Any) -> dict[str, Any]:
    data = dict(row)
    raw = data.get("checkpoint_json")
    checkpoint: dict[str, Any] | None = None
    if raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict) and parsed.get("stage"):
            checkpoint = parsed
    data["checkpoint"] = checkpoint
    data["resume_count"] = int(data.get("resume_count") or 0)
    data["heartbeat_at"] = str(data.get("heartbeat_at") or "")
    data["updated_at"] = str(data.get("updated_at") or "")
    return data


def heartbeat(
    job_id: int, store: Any | None = None, now: str | datetime | None = None
) -> None:
    """Record/refresh a job heartbeat without touching its checkpoint or resume count."""
    jid = int(job_id)
    ts = _timestamp(now)
    s = _resolve_store(store)
    with s.write_conn() as conn:
        _ensure_table(conn)
        conn.execute(
            f"""
            INSERT INTO {TABLE_NAME} (job_id, heartbeat_at, checkpoint_json, resume_count, updated_at)
            VALUES (?, ?, '', 0, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                heartbeat_at = excluded.heartbeat_at,
                updated_at = excluded.updated_at
            """,
            (jid, ts, ts),
        )


record_heartbeat = heartbeat
heartbeat_job = heartbeat


def save_checkpoint(
    job_id: int,
    stage: str,
    data: dict[str, Any] | None = None,
    *,
    store: Any | None = None,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Persist a stage checkpoint (JSON) and refresh the heartbeat in one write."""
    clean_stage = str(stage or "").strip()
    if not clean_stage:
        raise ValueError("checkpoint stage must be a non-empty string")
    jid = int(job_id)
    ts = _timestamp(now)
    payload: dict[str, Any] = {"stage": clean_stage}
    if data:
        payload.update({k: v for k, v in data.items() if k != "stage"})
    payload["saved_at"] = ts
    encoded = json.dumps(payload, ensure_ascii=False, default=str)
    s = _resolve_store(store)
    with s.write_conn() as conn:
        _ensure_table(conn)
        conn.execute(
            f"""
            INSERT INTO {TABLE_NAME} (job_id, heartbeat_at, checkpoint_json, resume_count, updated_at)
            VALUES (?, ?, ?, 0, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                heartbeat_at = excluded.heartbeat_at,
                checkpoint_json = excluded.checkpoint_json,
                updated_at = excluded.updated_at
            """,
            (jid, ts, encoded, ts),
        )
    return payload


def load_checkpoint(job_id: int, store: Any | None = None) -> dict[str, Any] | None:
    """Return the parsed checkpoint document for ``job_id``, or ``None``."""
    runtime = get_job_runtime(job_id, store=store)
    return runtime.get("checkpoint") if runtime else None


def get_job_runtime(job_id: int, store: Any | None = None) -> dict[str, Any] | None:
    """Return one runtime row (with parsed ``checkpoint``) or ``None``."""
    s = _resolve_store(store)
    ensure_schema(s)
    with s.read_conn() as conn:
        try:
            row = conn.execute(
                f"SELECT * FROM {TABLE_NAME} WHERE job_id = ?", (int(job_id),)
            ).fetchone()
        except sqlite3.OperationalError:
            row = None
    return _row_to_runtime(row) if row else None


def list_job_runtime(store: Any | None = None) -> list[dict[str, Any]]:
    """Return every runtime row ordered by job id (operator/diagnostics helper)."""
    s = _resolve_store(store)
    ensure_schema(s)
    with s.read_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM {TABLE_NAME} ORDER BY job_id ASC"
        ).fetchall()
    return [_row_to_runtime(row) for row in rows]


def clear_checkpoint(job_id: int, store: Any | None = None) -> None:
    """Drop the checkpoint while keeping the heartbeat/resume count row."""
    s = _resolve_store(store)
    ts = _timestamp()
    with s.write_conn() as conn:
        _ensure_table(conn)
        conn.execute(
            f"UPDATE {TABLE_NAME} SET checkpoint_json = '', updated_at = ? WHERE job_id = ?",
            (ts, int(job_id)),
        )


def clear_job_runtime(job_id: int, store: Any | None = None) -> None:
    """Delete all heartbeat/checkpoint state for one terminal job."""
    s = _resolve_store(store)
    with s.write_conn() as conn:
        _ensure_table(conn)
        conn.execute(f"DELETE FROM {TABLE_NAME} WHERE job_id = ?", (int(job_id),))


def clear_all_job_runtime(store: Any | None = None) -> int:
    """Delete every runtime row; returns the number of rows removed."""
    s = _resolve_store(store)
    with s.write_conn() as conn:
        _ensure_table(conn)
        cur = conn.execute(f"DELETE FROM {TABLE_NAME}")
        return int(cur.rowcount or 0)


def claim_resume_attempt(
    job_id: int,
    max_attempts: int = MAX_RESUME_ATTEMPTS,
    store: Any | None = None,
    now: str | datetime | None = None,
) -> int | None:
    """Atomically consume one resume attempt.

    Returns the new ``resume_count`` or ``None`` when the row is missing or the
    job has already used up ``max_attempts``. The caller must hold a validated
    checkpoint before calling this; the guard prevents restart-loop retries.
    """
    jid = int(job_id)
    limit = max(1, int(max_attempts))
    ts = _timestamp(now)
    s = _resolve_store(store)
    with s.write_conn() as conn:
        _ensure_table(conn)
        row = conn.execute(
            f"SELECT resume_count FROM {TABLE_NAME} WHERE job_id = ?", (jid,)
        ).fetchone()
        if row is None:
            return None
        try:
            current = int(row["resume_count"] or 0)
        except (IndexError, KeyError, TypeError):
            current = int(row[0] or 0)
        if current >= limit:
            return None
        new_count = current + 1
        conn.execute(
            f"UPDATE {TABLE_NAME} SET resume_count = ?, updated_at = ? WHERE job_id = ?",
            (new_count, ts, jid),
        )
        return new_count


record_resume_attempt = claim_resume_attempt


def heartbeat_age_seconds(
    heartbeat_at: Any, now: str | datetime | None = None
) -> float | None:
    """Seconds since ``heartbeat_at``; ``None`` when missing/unparseable."""
    hb = _parse_datetime(heartbeat_at)
    if hb is None:
        return None
    if now is None:
        now_dt = datetime.now(UTC)
    else:
        now_dt = _parse_datetime(now)
        if now_dt is None:
            now_dt = datetime.now(UTC)
    return max(0.0, (now_dt - hb).total_seconds())


def _running_jobs_with_runtime(store: Any | None = None) -> list[dict[str, Any]]:
    s = _resolve_store(store)
    ensure_schema(s)
    with s.read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT j.*, r.heartbeat_at AS heartbeat_at,
                   r.checkpoint_json AS checkpoint_json,
                   r.resume_count AS resume_count,
                   r.updated_at AS runtime_updated_at
            FROM jobs j
            LEFT JOIN {TABLE_NAME} r ON r.job_id = j.id
            WHERE j.status = 'running'
            ORDER BY j.id ASC
            """
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        data = dict(row)
        raw = data.get("checkpoint_json")
        checkpoint: dict[str, Any] | None = None
        if raw:
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, dict) and parsed.get("stage"):
                checkpoint = parsed
        data["checkpoint"] = checkpoint
        data["heartbeat_at"] = str(data.get("heartbeat_at") or "")
        data["resume_count"] = int(data.get("resume_count") or 0)
        result.append(data)
    return result


def _partition_running(
    store: Any | None, stale_after_seconds: float, now: str | datetime | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    threshold = max(0.0, float(stale_after_seconds))
    active: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    for job in _running_jobs_with_runtime(store):
        age = heartbeat_age_seconds(job.get("heartbeat_at"), now=now)
        job["heartbeat_age_seconds"] = age
        if age is not None and age <= threshold:
            active.append(job)
        else:
            stale.append(job)
    return active, stale


def active_running_jobs(
    store: Any | None = None,
    stale_after_seconds: float = HEARTBEAT_STALE_SECONDS,
    now: str | datetime | None = None,
) -> list[dict[str, Any]]:
    """Running jobs with a heartbeat fresher than ``stale_after_seconds``."""
    active, _ = _partition_running(store, stale_after_seconds, now)
    return active


def stale_running_jobs(
    store: Any | None = None,
    stale_after_seconds: float = HEARTBEAT_STALE_SECONDS,
    now: str | datetime | None = None,
) -> list[dict[str, Any]]:
    """Running jobs whose heartbeat is missing, malformed or older than the lease."""
    _, stale = _partition_running(store, stale_after_seconds, now)
    return stale


find_stale_running_jobs = stale_running_jobs
get_stale_jobs = stale_running_jobs
get_active_jobs = active_running_jobs


def active_job_ids(
    store: Any | None = None,
    stale_after_seconds: float = HEARTBEAT_STALE_SECONDS,
    now: str | datetime | None = None,
) -> list[int]:
    return [
        int(job["id"])
        for job in active_running_jobs(store, stale_after_seconds, now)
    ]


def stale_job_ids(
    store: Any | None = None,
    stale_after_seconds: float = HEARTBEAT_STALE_SECONDS,
    now: str | datetime | None = None,
) -> list[int]:
    return [
        int(job["id"])
        for job in stale_running_jobs(store, stale_after_seconds, now)
    ]
