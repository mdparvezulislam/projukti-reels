"""P1 Automation Health API: read-only operational status for the dashboard.

This module deliberately performs NO network calls and NO writes. It only reads the
local SQLite store (and, when explicitly supplied, the local DuckDB analytics store),
so it is safe to poll from ``GET /api/automation-health``.

Integration (lead) in ``api/main.py``::

    from api.automation_status import router as automation_status_router
    app.include_router(automation_status_router)

The router owns the ``/api`` prefix and exposes ``GET /api/automation-health``.

Scale gate (P3 advisory)
------------------------
The formal gate lives in ``docs/SCALE_GATE.md``. This endpoint reports a lightweight,
explainable recommendation from the last 7 days plus the current queue. Thresholds
(also returned in every response under ``scale_gate.thresholds``):

* oldest queued job > 30 minutes -> queue-age pressure (watch on its own);
* queued jobs > 10 -> queue-depth pressure (watch on its own);
* heavy jobs > 100 per day (7-day average) -> review managed queue;
* finished QC-passed renders > 25 per day (7-day average) -> review managed queue;
* queue-age pressure AND queue-depth pressure -> review managed queue.

Only ``review_managed_queue`` recommends evaluating a managed queue. Any lesser signal
is ``watch`` or ``stay_on_sqlite``. The recommendation is advisory: the formal P3 gate
requires a trigger to persist for two consecutive weeks before migrating.

Other thresholds: a queued job is a warning at 15 minutes and a danger at 30 minutes;
3 failed jobs in 24h is a warning and 10 is a danger; any failed publication record is a
warning and 5 (or 3 dated failures in 24h) is a danger; a backup older than 36 hours is
stale. Failure messages are sanitized and truncated before leaving the API.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends

from core.config import settings
from core.db import analytics_db, sqlite_store

router = APIRouter(prefix="/api", tags=["automation"])

# --- Health thresholds (documented in the module docstring) -----------------
HEALTH_WINDOW_HOURS = 24
TREND_WINDOW_DAYS = 7
QUEUE_AGE_WARN_MINUTES = 15.0
QUEUE_AGE_DANGER_MINUTES = 30.0
FAILED_JOBS_WARN_24H = 3
FAILED_JOBS_DANGER_24H = 10
PUBLISH_FAILURES_DANGER_TOTAL = 5
BACKUP_STALE_HOURS = 36.0
RECENT_FAILURE_LIMIT = 10
RECENT_FAILURE_PER_KIND = 6
MAX_ERROR_TEXT_LENGTH = 240

# --- P3 scale gate thresholds (advisory, mirrors docs/SCALE_GATE.md) --------
SCALE_WINDOW_DAYS = 7
SCALE_QUEUE_AGE_MINUTES = 30.0
SCALE_QUEUE_DEPTH_JOBS = 10
SCALE_HEAVY_JOBS_PER_DAY = 100.0
SCALE_FINISHED_REELS_PER_DAY = 25.0
SCALE_WATCH_RATIO = 0.6

# Mirrors PipelineWorker.LIGHT_JOB_TYPES in api/worker.py (kept local so this
# read-only module does not import the worker, APScheduler or any network stack).
LIGHT_JOB_TYPES = frozenset(
    {"publish_due", "publish_reel", "autopilot_run", "run_qc", "scrape_and_rank"}
)

JOB_TYPE_LABELS = {
    "scrape_and_rank": "Trends & News Sync",
    "generate_script": "Generate Script",
    "auto_produce_viral": "Auto-Produce Reel",
    "generate_custom": "Generate Custom Script",
    "render_script": "Render Reel",
    "auto_perfect_script": "Auto-Perfect Script",
    "run_qc": "Run QC",
    "fix_rerender": "Fix & Re-render",
    "fix_failed_scenes": "Fix Failed Scenes",
    "publish_due": "Scheduled Publish",
    "publish_reel": "Publish Reel",
    "ingest_video_link": "Ingest Video Link",
    "ingest_uploaded_video": "Ingest Uploaded Video",
    "generate_from_ingest": "Generate from Ingest",
    "autopilot_run": "Autopilot Run",
}

ERROR_TYPE_LABELS = {
    "permission": "Permission / auth",
    "rate_limit": "Rate limit",
    "transient": "Network / transient",
    "media_missing": "Missing media / data",
    "validation": "Validation",
    "other": "Other",
}

PLATFORM_LABELS = {"facebook": "Facebook", "youtube": "YouTube"}

# --- Secret / failure-text sanitization -------------------------------------

_URL_TOKEN_RE = re.compile(
    r"([?&](?:access_token|token|api_key|apikey|key|secret|sig)=)([^&\s\"']+)"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}")
_SECRET_KV_RE = re.compile(
    r"(?i)\b(access_token|refresh_token|api_key|apikey|client_secret|authorization|token|secret|password|passwd|pwd|key)\b"
    r"(\s*[\"']?\s*[:=]\s*[\"']?)([^\s&\"',;}]+)"
)
_TOKEN_SHAPE_RE = re.compile(
    r"\b(?:EAAB[A-Za-z0-9_-]{6,}|EAA[A-Za-z0-9_-]{12,}|ya29\.[A-Za-z0-9._-]+|AIza[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b"
)


def sanitize_failure_text(text: Any, max_length: int = MAX_ERROR_TEXT_LENGTH) -> str:
    """Mask tokens/secrets and collapse a failure message for safe display."""
    raw = str(text or "")
    if not raw.strip():
        return ""
    cleaned = _URL_TOKEN_RE.sub(r"\1[redacted]", raw)
    cleaned = _BEARER_RE.sub("Bearer [redacted]", cleaned)
    cleaned = _SECRET_KV_RE.sub(r"\1\2[redacted]", cleaned)
    cleaned = _TOKEN_SHAPE_RE.sub("[redacted]", cleaned)
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_length:
        cleaned = cleaned[: max_length - 1].rstrip() + "…"
    return cleaned


def _last_error_line(logs: Any) -> str:
    """Return the most useful (last) error line from a job log blob."""
    lines = [line.strip() for line in str(logs or "").splitlines() if line.strip()]
    if not lines:
        return ""
    error_lines = [line for line in lines if line.upper().startswith("ERROR:")]
    line = error_lines[-1] if error_lines else lines[-1]
    if line.upper().startswith("ERROR:"):
        line = line.split(":", 1)[1].strip()
    return line


def _has_http_code(text: str, codes: set[str]) -> bool:
    return any(re.search(rf"\b{re.escape(code)}\b", text) for code in codes)


def _categorize_publish_error(error: Any) -> str:
    """Map a raw publish error to a small, stable breakdown bucket."""
    text = str(error or "").lower()
    if (
        _has_http_code(text, {"401", "403"})
        or any(
            hint in text
            for hint in (
                "permission",
                "pages_read_engagement",
                "pages_manage_posts",
                "oauth",
                "unauthorized",
                "forbidden",
                "access token",
                "token expired",
                "invalid token",
                "missing auth",
            )
        )
    ):
        return "permission"
    if _has_http_code(text, {"429"}) or any(
        hint in text for hint in ("rate limit", "too many requests", "quota")
    ):
        return "rate_limit"
    if _has_http_code(text, {"408", "500", "502", "503", "504"}) or any(
        hint in text
        for hint in (
            "timeout",
            "timed out",
            "connection",
            "temporarily",
            "service unavailable",
            "network",
        )
    ):
        return "transient"
    if any(
        hint in text
        for hint in (
            "no such file",
            "file not found",
            "missing file",
            "not found",
            "foreign key",
            "does not exist",
        )
    ):
        return "media_missing"
    if _has_http_code(text, {"400", "422"}) or any(
        hint in text for hint in ("invalid", "bad request", "unsupported", "validation")
    ):
        return "validation"
    return "other"

# --- Time / number helpers ---------------------------------------------------


def _as_utc(value: datetime | None) -> datetime:
    """Normalize a datetime to aware UTC. Naive values are treated as UTC."""
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_iso(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp defensively; return aware UTC or None."""
    if isinstance(value, datetime):
        return _as_utc(value)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _age_seconds(since: datetime, now: datetime) -> float:
    return round(max(0.0, (now - since).total_seconds()), 1)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _round(value: float, digits: int = 2) -> float:
    if not math.isfinite(value):
        return 0.0
    return round(float(value), digits)


def _clamp_progress(value: Any) -> int:
    return max(0, min(100, _safe_int(value, 0)))


def _resolve_tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


def _setting(settings_map: dict[str, str] | None, key: str, default: str = "") -> str:
    """Resolve a setting from the supplied store first, then env/config, then default."""
    if settings_map is not None:
        raw = settings_map.get(key)
        if raw is not None and str(raw).strip() != "":
            return str(raw).strip()
    env_val = getattr(settings, key.lower(), None)
    if env_val is not None and not isinstance(env_val, (dict, list, tuple, set)):
        text = ("true" if env_val else "false") if isinstance(env_val, bool) else str(env_val)
        if text.strip() != "":
            return text.strip()
    return default


# --- Defensive reader --------------------------------------------------------


class _Reader:
    """Read helper: missing tables or failing queries become warnings, never 500s."""

    def __init__(self, store: Any) -> None:
        self.store = store
        self.warnings: list[str] = []
        self._warned: set[str] = set()
        self._tables: set[str] | None = None
        self._tables_loaded = False

    def warn(self, message: str) -> None:
        if message not in self._warned:
            self._warned.add(message)
            self.warnings.append(message)

    def tables(self) -> set[str] | None:
        if self._tables_loaded:
            return self._tables
        self._tables_loaded = True
        try:
            rows = self.store.query_all(
                "SELECT name FROM sqlite_master WHERE type IN (?, ?)", ("table", "view")
            )
            names: set[str] = set()
            for row in rows or []:
                name = row.get("name") if isinstance(row, dict) else None
                if name:
                    names.add(str(name))
            self._tables = names
        except Exception:
            self._tables = None
        return self._tables

    def _missing(self, table: str, label: str) -> bool:
        tables = self.tables()
        if tables is not None and table not in tables:
            self.warn(f"{label} data unavailable (table missing).")
            return True
        return False

    def all(
        self,
        sql: str,
        *,
        table: str,
        label: str,
        params: tuple[Any, ...] = (),
    ) -> list[dict[str, Any]] | None:
        if self._missing(table, label):
            return None
        try:
            rows = self.store.query_all(sql, params)
        except Exception:
            self.warn(f"{label} data unavailable (query failed).")
            return None
        out: list[dict[str, Any]] = []
        for row in rows or []:
            if isinstance(row, dict):
                out.append(row)
            else:
                try:
                    out.append(dict(row))
                except Exception:
                    continue
        return out

    def count(
        self,
        sql: str,
        params: tuple[Any, ...],
        *,
        table: str,
        label: str,
    ) -> int | None:
        if self._missing(table, label):
            return None
        try:
            rows = self.store.query_all(sql, params)
        except Exception:
            self.warn(f"{label} data unavailable (query failed).")
            return None
        if not rows:
            return 0
        row = rows[0]
        value = row.get("c") if isinstance(row, dict) else None
        if value is None and not isinstance(row, dict):
            try:
                value = row[0]
            except Exception:
                value = None
        return _safe_int(value, 0)

    def settings(self) -> dict[str, str] | None:
        rows = self.all("SELECT key, value FROM settings", table="settings", label="Settings")
        if rows is None:
            return None
        out: dict[str, str] = {}
        for row in rows:
            key = row.get("key")
            if key is None:
                continue
            out[str(key)] = "" if row.get("value") is None else str(row.get("value"))
        return out


# --- Queue -------------------------------------------------------------------


def _job_end_ts(job: dict[str, Any]) -> datetime | None:
    for field in ("finished_at", "updated_at", "created_at"):
        parsed = _parse_iso(job.get(field))
        if parsed is not None:
            return parsed
    return None


def _build_queue(jobs: list[dict[str, Any]] | None, now_utc: datetime) -> dict[str, Any]:
    available = jobs is not None
    rows = jobs or []
    queued_rows = [row for row in rows if str(row.get("status") or "") == "queued"]
    running_rows = [row for row in rows if str(row.get("status") or "") == "running"]
    failed_rows = [row for row in rows if str(row.get("status") or "") == "failed"]

    cutoff_24h = now_utc - timedelta(hours=HEALTH_WINDOW_HOURS)
    failed_24h = 0
    for row in failed_rows:
        ended = _job_end_ts(row)
        if ended is not None and cutoff_24h <= ended <= now_utc:
            failed_24h += 1

    oldest_queued_job: dict[str, Any] | None = None
    oldest_age_seconds: float | None = None
    for row in queued_rows:
        created = _parse_iso(row.get("created_at"))
        if created is None:
            continue
        age = _age_seconds(created, now_utc)
        if oldest_age_seconds is None or age > oldest_age_seconds:
            oldest_age_seconds = age
            oldest_queued_job = {
                "id": _safe_int(row.get("id"), 0),
                "job_type": str(row.get("job_type") or "unknown"),
                "created_at": created.isoformat(),
                "age_seconds": age,
                "age_minutes": _round(age / 60.0, 2),
            }

    running_jobs: list[dict[str, Any]] = []
    for row in running_rows:
        started = (
            _parse_iso(row.get("started_at"))
            or _parse_iso(row.get("updated_at"))
            or _parse_iso(row.get("created_at"))
        )
        age = _age_seconds(started, now_utc) if started is not None else None
        running_jobs.append(
            {
                "id": _safe_int(row.get("id"), 0),
                "job_type": str(row.get("job_type") or "unknown"),
                "stage_label": sanitize_failure_text(row.get("stage_label"), 120),
                "progress_pct": _clamp_progress(row.get("progress_pct")),
                "started_at": started.isoformat() if started is not None else "",
                "age_seconds": age,
                "age_minutes": _round(age / 60.0, 2) if age is not None else None,
            }
        )
    running_jobs.sort(
        key=lambda item: (item["age_seconds"] is not None, item["age_seconds"] or 0.0, item["id"]),
        reverse=True,
    )
    running_ages = [item["age_seconds"] for item in running_jobs if item["age_seconds"] is not None]
    queued_by_type = Counter(str(row.get("job_type") or "unknown") for row in queued_rows)
    oldest_minutes = _round(oldest_age_seconds / 60.0, 2) if oldest_age_seconds is not None else None

    if not available:
        status = "unknown"
    elif (oldest_minutes is not None and oldest_minutes >= QUEUE_AGE_DANGER_MINUTES) or (
        failed_24h >= FAILED_JOBS_DANGER_24H
    ):
        status = "danger"
    elif (oldest_minutes is not None and oldest_minutes >= QUEUE_AGE_WARN_MINUTES) or (
        failed_24h >= FAILED_JOBS_WARN_24H
    ):
        status = "warn"
    elif not queued_rows and not running_rows:
        status = "idle"
    else:
        status = "ok"

    return {
        "available": available,
        "status": status,
        "queued": len(queued_rows),
        "running": len(running_rows),
        "failed_24h": failed_24h,
        "oldest_queued_age_seconds": oldest_age_seconds,
        "oldest_queued_age_minutes": oldest_minutes,
        "oldest_queued_job": oldest_queued_job,
        "running_ages_seconds": running_ages,
        "running_jobs": running_jobs,
        "max_running_age_seconds": running_ages[0] if running_ages else None,
        "queued_by_type": [
            {"job_type": key, "count": count}
            for key, count in sorted(queued_by_type.items(), key=lambda item: (-item[1], item[0]))
        ],
    }

# --- Scheduler: autopilot slots + scheduled publications ---------------------


def _parse_slots(slots_csv: Any) -> list[str]:
    slots: list[str] = []
    for piece in str(slots_csv or "").split(","):
        text = piece.strip()
        if ":" not in text:
            continue
        hour_text, _, minute_text = text.partition(":")
        try:
            hour, minute = int(hour_text), int(minute_text)
        except ValueError:
            continue
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            slots.append(text)
    return slots


def _slot_with_jitter(rule_id: int, slot_hhmm: str, date_str: str, jitter_min: int) -> str:
    """Deterministic daily slot jitter; mirrors agent.publisher.compute_slot_with_jitter."""
    hh_s, mm_s = slot_hhmm.strip().split(":", 1)
    base_min = int(hh_s) * 60 + int(mm_s)
    if jitter_min > 0:
        digest = hashlib.sha256(f"{rule_id}:{date_str}:{slot_hhmm}".encode()).digest()
        offset = (digest[0] % (2 * jitter_min + 1)) - jitter_min
        base_min = max(0, min(23 * 60 + 59, base_min + offset))
    return f"{base_min // 60:02d}:{base_min % 60:02d}"


def _next_autopilot_slot(
    enabled_rules: list[dict[str, Any]],
    *,
    now_local: datetime,
    tz: ZoneInfo,
    fired_keys: set[str],
) -> dict[str, Any] | None:
    """Find the next enabled autopilot slot, accounting for deterministic jitter."""
    candidates: list[tuple[datetime, dict[str, Any]]] = []
    for day_offset in range(0, 8):
        day = (now_local + timedelta(days=day_offset)).date()
        date_str = day.isoformat()
        for rule in enabled_rules:
            rule_id = _safe_int(rule.get("id"), 0)
            jitter = max(0, _safe_int(rule.get("jitter_minutes"), 0))
            for slot in rule.get("slots", []):
                effective = _slot_with_jitter(rule_id, slot, date_str, jitter)
                try:
                    hour_text, minute_text = effective.split(":", 1)
                    candidate = datetime(
                        day.year, day.month, day.day, int(hour_text), int(minute_text), tzinfo=tz
                    )
                except (TypeError, ValueError):
                    continue
                if candidate < now_local:
                    continue
                if day_offset == 0 and f"AUTOPILOT_FIRED_{rule_id}_{date_str}_{slot}" in fired_keys:
                    continue
                candidates.append(
                    (
                        candidate,
                        {
                            "rule_id": rule_id,
                            "rule_name": str(rule.get("name") or f"Rule {rule_id}"),
                            "slot": slot,
                            "effective_hhmm": effective,
                            "date_local": date_str,
                        },
                    )
                )
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]["rule_id"], item[1]["slot"]))
    candidate_dt, payload = candidates[0]
    payload["at"] = candidate_dt.isoformat()
    payload["in_seconds"] = max(0, int(round((candidate_dt - now_local).total_seconds())))
    return payload


def _build_scheduler(
    rules: list[dict[str, Any]] | None,
    publications: list[dict[str, Any]] | None,
    settings_map: dict[str, str] | None,
    now_local: datetime,
    tz: ZoneInfo,
) -> dict[str, Any]:
    autopilot_available = rules is not None
    enabled_rules_raw: list[dict[str, Any]] = []
    total_rules = len(rules) if rules is not None else 0
    if rules is not None:
        for row in rules:
            if _safe_int(row.get("enabled"), 0) != 1:
                continue
            enabled_rules_raw.append(
                {
                    "id": _safe_int(row.get("id"), 0),
                    "name": str(row.get("name") or f"Rule {row.get('id') or 0}"),
                    "slots": _parse_slots(row.get("slots_csv")),
                    "jitter_minutes": max(0, _safe_int(row.get("jitter_minutes"), 0)),
                    "last_run_at": str(row.get("last_run_at") or ""),
                }
            )
    fired_keys = {key for key in (settings_map or {}) if key.startswith("AUTOPILOT_FIRED_")}
    next_slot = (
        _next_autopilot_slot(enabled_rules_raw, now_local=now_local, tz=tz, fired_keys=fired_keys)
        if enabled_rules_raw
        else None
    )
    autopilot = {
        "available": autopilot_available,
        "enabled_rules": len(enabled_rules_raw),
        "total_rules": total_rules,
        "enabled_slots": sum(len(rule["slots"]) for rule in enabled_rules_raw),
        "rules": enabled_rules_raw,
        "next_slot": next_slot,
    }

    scheduled_available = publications is not None
    scheduled_rows = [
        row for row in (publications or []) if str(row.get("status") or "") == "scheduled"
    ]
    queued_rows = [row for row in (publications or []) if str(row.get("status") or "") == "queued"]
    timed: list[tuple[datetime, dict[str, Any]]] = []
    for row in scheduled_rows:
        due = _parse_iso(row.get("scheduled_for"))
        if due is not None:
            timed.append((due, row))
    timed.sort(key=lambda item: (item[0], _safe_int(item[1].get("id"), 0)))
    next_due_at: str | None = None
    next_due_in_seconds: int | None = None
    next_publication: dict[str, Any] | None = None
    if timed:
        next_dt, next_row = timed[0]
        next_due_at = next_dt.isoformat()
        next_due_in_seconds = int(round((next_dt - now_local).total_seconds()))
        next_publication = {
            "id": _safe_int(next_row.get("id"), 0),
            "platform": str(next_row.get("platform") or "unknown"),
            "mode": str(next_row.get("mode") or ""),
            "scheduled_for": next_due_at,
        }
    overdue_count = sum(1 for due, _ in timed if due <= now_local)
    scheduled_publications = {
        "available": scheduled_available,
        "count": len(scheduled_rows),
        "queued": len(queued_rows),
        "overdue_count": overdue_count,
        "untimed_count": len(scheduled_rows) - len(timed),
        "next_due_at": next_due_at,
        "next_due_in_seconds": next_due_in_seconds,
        "overdue": overdue_count > 0,
        "next_publication": next_publication,
    }
    return {
        "timezone": str(tz),
        "autopilot": autopilot,
        "scheduled_publications": scheduled_publications,
    }

# --- Auto-produce, trends, backup -------------------------------------------


def _window_state(
    *,
    interval_hours: float,
    daily_target: int,
    today_count: int | None,
    last_run_at: str,
    pending_jobs: int,
    now_utc: datetime,
) -> dict[str, Any]:
    enabled = interval_hours > 0 and daily_target > 0
    remaining = max(0, daily_target - today_count) if today_count is not None else None
    last_dt = _parse_iso(last_run_at)
    next_due_at: str | None = None
    due_now = False
    if enabled and (remaining is None or remaining > 0) and pending_jobs == 0:
        if last_dt is None:
            next_due_at = now_utc.isoformat()
            due_now = True
        else:
            due_dt = last_dt + timedelta(hours=interval_hours)
            next_due_at = due_dt.isoformat()
            due_now = due_dt <= now_utc
    return {
        "enabled": enabled,
        "interval_hours": _round(interval_hours, 2),
        "daily_target": daily_target,
        "today_script_count": today_count,
        "remaining_today": remaining,
        "last_run_at": last_dt.isoformat() if last_dt is not None else "",
        "next_due_at": next_due_at,
        "due_now": due_now,
        "pending_jobs": pending_jobs,
    }


def _build_auto_produce(
    reader: _Reader,
    jobs: list[dict[str, Any]] | None,
    settings_map: dict[str, str] | None,
    now_utc: datetime,
    now_local: datetime,
) -> dict[str, Any]:
    today_prefix = now_local.strftime("%Y-%m-%d")
    today_count = reader.count(
        "SELECT COUNT(*) AS c FROM scripts WHERE created_at LIKE ?",
        (f"{today_prefix}%",),
        table="scripts",
        label="Today script count",
    )
    long_today_count = reader.count(
        "SELECT COUNT(*) AS c FROM scripts WHERE created_at LIKE ? AND visual_style = ?",
        (f"{today_prefix}%", "deep_dive_long"),
        table="scripts",
        label="Today long-form script count",
    )
    pending_auto = [
        row
        for row in (jobs or [])
        if str(row.get("status") or "") in {"queued", "running"}
        and str(row.get("job_type") or "") == "auto_produce_viral"
    ]
    pending_long = sum(
        1 for row in pending_auto if "deep_dive_long" in str(row.get("payload_json") or "")
    )
    interval_hours = max(
        0.0, _safe_float(_setting(settings_map, "AUTO_PRODUCE_INTERVAL_HOURS", "0"), 0.0)
    )
    daily_target = max(1, _safe_int(_setting(settings_map, "AUTO_PRODUCE_DAILY_TARGET", "5"), 5))
    short = _window_state(
        interval_hours=interval_hours,
        daily_target=daily_target,
        today_count=today_count,
        last_run_at=_setting(settings_map, "LAST_AUTO_PRODUCE_TS", ""),
        pending_jobs=len(pending_auto),
        now_utc=now_utc,
    )
    long_interval = max(
        1.0,
        _safe_float(
            _setting(
                settings_map,
                "AUTO_LONG_INTERVAL_HOURS",
                str(getattr(settings, "auto_long_interval_hours", "12") or "12"),
            ),
            12.0,
        ),
    )
    long_target = max(
        0,
        _safe_int(
            _setting(
                settings_map,
                "AUTO_LONG_DAILY_TARGET",
                str(getattr(settings, "auto_long_daily_target", "1") or "1"),
            ),
            1,
        ),
    )
    long_form = _window_state(
        interval_hours=long_interval,
        daily_target=long_target,
        today_count=long_today_count,
        last_run_at=_setting(settings_map, "LAST_AUTO_LONG_TS", ""),
        pending_jobs=pending_long,
        now_utc=now_utc,
    )
    scripts_available = today_count is not None
    if not scripts_available:
        status = "unknown"
    elif short["enabled"]:
        status = "ok"
    else:
        status = "idle"
    return {
        "available": scripts_available,
        "status": status,
        **short,
        "long_form": long_form,
    }


def _build_trends(
    jobs: list[dict[str, Any]] | None,
    settings_map: dict[str, str] | None,
    now_utc: datetime,
) -> dict[str, Any]:
    available = settings_map is not None
    refresh_hours = max(
        0.0,
        _safe_float(
            _setting(
                settings_map,
                "TRENDS_AUTO_REFRESH_HOURS",
                str(getattr(settings, "trends_auto_refresh_hours", "3") or "3"),
            ),
            3.0,
        ),
    )
    auto_refresh_enabled = refresh_hours > 0
    last_sync_raw = _setting(settings_map, "TRENDS_LAST_SYNC_AT", "")
    last_dt = _parse_iso(last_sync_raw)
    age_hours = (
        _round(_age_seconds(last_dt, now_utc) / 3600.0, 2) if last_dt is not None else None
    )
    stale: bool | None
    if not available or not auto_refresh_enabled:
        stale = None
    elif last_dt is None:
        stale = True
    else:
        stale = age_hours is not None and age_hours >= refresh_hours
    next_expected_at = (
        (last_dt + timedelta(hours=refresh_hours)).isoformat()
        if last_dt is not None and auto_refresh_enabled
        else None
    )
    pending = sum(
        1
        for row in (jobs or [])
        if str(row.get("status") or "") in {"queued", "running"}
        and str(row.get("job_type") or "") == "scrape_and_rank"
    )
    if not available:
        status = "unknown"
    elif stale is True:
        status = "warn"
    elif auto_refresh_enabled:
        status = "ok"
    else:
        status = "idle"
    last_sync_display = last_dt.isoformat() if last_dt is not None else last_sync_raw.strip()
    return {
        "available": available,
        "status": status,
        "last_sync_at": last_sync_display,
        "age_hours": age_hours,
        "refresh_hours": _round(refresh_hours, 2),
        "auto_refresh_enabled": auto_refresh_enabled,
        "never_synced": available and not last_sync_raw.strip(),
        "stale": stale,
        "next_expected_at": next_expected_at,
        "pending_jobs": pending,
    }


def _build_backup(settings_map: dict[str, str] | None, now_utc: datetime) -> dict[str, Any]:
    if settings_map is None:
        return {
            "available": False,
            "outcome": "unknown",
            "status": "unknown",
            "last_run_at": "",
            "last_success_at": "",
            "backup_id": "",
            "duckdb_status": "",
            "duration_seconds": None,
            "error": "",
            "age_hours": None,
            "stale": None,
        }
    raw_status = _setting(settings_map, "BACKUP_LAST_STATUS", "").strip().lower()
    last_run_raw = _setting(settings_map, "BACKUP_LAST_RUN_AT", "").strip()
    last_success_raw = _setting(settings_map, "BACKUP_LAST_SUCCESS_AT", "").strip()
    backup_id = _setting(settings_map, "BACKUP_LAST_BACKUP_ID", "").strip()[:80]
    duckdb_status = _setting(settings_map, "BACKUP_LAST_DUCKDB_STATUS", "").strip()[:30]
    duration_raw = _setting(settings_map, "BACKUP_LAST_DURATION_SEC", "").strip()
    duration: float | None = None
    if duration_raw:
        parsed_duration = _safe_float(duration_raw, -1.0)
        if parsed_duration >= 0:
            duration = _round(parsed_duration, 2)
    error = sanitize_failure_text(_setting(settings_map, "BACKUP_LAST_ERROR", ""))
    last_run_dt = _parse_iso(last_run_raw)
    last_success_dt = _parse_iso(last_success_raw)
    if raw_status in {"success", "ok", "completed", "healthy"}:
        outcome = "success"
    elif raw_status in {"failed", "error", "failure"}:
        outcome = "failed"
    elif raw_status:
        outcome = "unknown"
    elif last_run_dt is not None or last_success_dt is not None or backup_id:
        outcome = "unknown"
    else:
        outcome = "never"
    age_hours = (
        _round(_age_seconds(last_success_dt, now_utc) / 3600.0, 2)
        if last_success_dt is not None
        else None
    )
    stale = (age_hours > BACKUP_STALE_HOURS) if age_hours is not None else None
    if outcome == "failed":
        status = "danger"
    elif outcome == "success":
        status = "warn" if stale is not False else "ok"
    elif outcome == "never":
        status = "warn"
    else:
        status = "unknown"
    return {
        "available": True,
        "outcome": outcome,
        "status": status,
        "last_run_at": last_run_dt.isoformat() if last_run_dt is not None else last_run_raw,
        "last_success_at": last_success_dt.isoformat() if last_success_dt is not None else last_success_raw,
        "backup_id": backup_id,
        "duckdb_status": duckdb_status,
        "duration_seconds": duration,
        "error": error,
        "age_hours": age_hours,
        "stale": stale,
    }

# --- Publish failures + recent failures -------------------------------------


def _build_publish_failures(
    publications: list[dict[str, Any]] | None, now_utc: datetime
) -> dict[str, Any]:
    if publications is None:
        return {
            "available": False,
            "status": "unknown",
            "total": 0,
            "failed_24h": 0,
            "failed_7d": 0,
            "undated": 0,
            "by_platform": [],
            "by_error_type": [],
            "window_days": TREND_WINDOW_DAYS,
        }
    failed = [row for row in publications if str(row.get("status") or "") == "failed"]
    cutoff_24h = now_utc - timedelta(hours=HEALTH_WINDOW_HOURS)
    cutoff_7d = now_utc - timedelta(days=TREND_WINDOW_DAYS)
    failed_24h = 0
    failed_7d = 0
    undated = 0
    platform_counts: Counter[str] = Counter()
    type_counts: Counter[str] = Counter()
    for row in failed:
        due = _parse_iso(row.get("posted_at")) or _parse_iso(row.get("scheduled_for"))
        if due is None:
            undated += 1
        else:
            if cutoff_24h <= due <= now_utc:
                failed_24h += 1
            if cutoff_7d <= due <= now_utc:
                failed_7d += 1
        platform_counts[str(row.get("platform") or "unknown").lower()] += 1
        type_counts[_categorize_publish_error(row.get("error_message"))] += 1
    total = len(failed)
    if total == 0:
        status = "ok"
    elif total >= PUBLISH_FAILURES_DANGER_TOTAL or failed_24h >= 3:
        status = "danger"
    else:
        status = "warn"
    return {
        "available": True,
        "status": status,
        "total": total,
        "failed_24h": failed_24h,
        "failed_7d": failed_7d,
        "undated": undated,
        "by_platform": [
            {"platform": key, "count": count}
            for key, count in sorted(platform_counts.items(), key=lambda item: (-item[1], item[0]))
        ],
        "by_error_type": [
            {"key": key, "label": ERROR_TYPE_LABELS.get(key, key), "count": count}
            for key, count in sorted(type_counts.items(), key=lambda item: (-item[1], item[0]))
        ],
        "window_days": TREND_WINDOW_DAYS,
    }


def _build_recent_failures(
    jobs: list[dict[str, Any]] | None,
    publications: list[dict[str, Any]] | None,
    now_utc: datetime,
) -> list[dict[str, Any]]:
    job_entries: list[dict[str, Any]] = []
    for row in jobs or []:
        if str(row.get("status") or "") != "failed":
            continue
        job_type = str(row.get("job_type") or "unknown")
        ended = _job_end_ts(row)
        error_line = _last_error_line(row.get("logs"))
        job_entries.append(
            {
                "kind": "job",
                "id": _safe_int(row.get("id"), 0),
                "label": JOB_TYPE_LABELS.get(job_type, job_type.replace("_", " ").title()),
                "job_type": job_type,
                "platform": "",
                "mode": "",
                "stage_label": sanitize_failure_text(row.get("stage_label"), 120),
                "error": sanitize_failure_text(error_line) or "No error detail recorded.",
                "failed_at": ended.isoformat() if ended is not None else "",
                "age_seconds": _age_seconds(ended, now_utc) if ended is not None else None,
                "attempts": _safe_int(row.get("attempts"), 0),
                "undated": ended is None,
            }
        )
    pub_entries: list[dict[str, Any]] = []
    for row in publications or []:
        if str(row.get("status") or "") != "failed":
            continue
        platform = str(row.get("platform") or "unknown").lower()
        mode = str(row.get("mode") or "")
        ended = _parse_iso(row.get("posted_at")) or _parse_iso(row.get("scheduled_for"))
        pub_entries.append(
            {
                "kind": "publication",
                "id": _safe_int(row.get("id"), 0),
                "label": f"{PLATFORM_LABELS.get(platform, platform.title())} {mode or 'live'} publish",
                "job_type": "",
                "platform": platform,
                "mode": mode,
                "stage_label": "",
                "error": sanitize_failure_text(row.get("error_message")) or "No error detail recorded.",
                "failed_at": ended.isoformat() if ended is not None else "",
                "age_seconds": _age_seconds(ended, now_utc) if ended is not None else None,
                "attempts": _safe_int(row.get("attempt_count"), 0),
                "undated": ended is None,
            }
        )
    epoch = datetime(1970, 1, 1, tzinfo=UTC)

    def _sort_key(entry: dict[str, Any]) -> tuple[bool, datetime, int]:
        parsed = _parse_iso(entry["failed_at"])
        return (parsed is not None, parsed or epoch, entry["id"])

    job_entries.sort(key=_sort_key, reverse=True)
    pub_entries.sort(key=_sort_key, reverse=True)
    combined = job_entries[:RECENT_FAILURE_PER_KIND] + pub_entries[:RECENT_FAILURE_PER_KIND]
    combined.sort(key=_sort_key, reverse=True)
    return combined[:RECENT_FAILURE_LIMIT]

# --- P3 scale gate -----------------------------------------------------------


def _build_scale_gate(
    reader: _Reader,
    jobs: list[dict[str, Any]] | None,
    queue: dict[str, Any],
    now_utc: datetime,
) -> dict[str, Any]:
    start = now_utc - timedelta(days=SCALE_WINDOW_DAYS)

    def _in_window(ts: datetime | None) -> bool:
        return ts is not None and start <= ts <= now_utc

    jobs_7d = 0
    heavy_jobs_7d = 0
    failed_jobs_7d = 0
    completed_jobs_7d = 0
    if jobs is not None:
        for row in jobs:
            created = _parse_iso(row.get("created_at"))
            if _in_window(created):
                jobs_7d += 1
                if str(row.get("job_type") or "") not in LIGHT_JOB_TYPES:
                    heavy_jobs_7d += 1
            status = str(row.get("status") or "")
            if status in {"failed", "completed"}:
                ended = _job_end_ts(row)
                if _in_window(ended):
                    if status == "failed":
                        failed_jobs_7d += 1
                    else:
                        completed_jobs_7d += 1
    renders = reader.all(
        "SELECT id, qc_passed, created_at FROM renders",
        table="renders",
        label="Render history",
    )
    finished_reels_7d = 0
    if renders is not None:
        for row in renders:
            created = _parse_iso(row.get("created_at"))
            if _in_window(created) and _safe_int(row.get("qc_passed"), 0) == 1:
                finished_reels_7d += 1
    jobs_per_day = _round(jobs_7d / SCALE_WINDOW_DAYS, 2)
    heavy_per_day = _round(heavy_jobs_7d / SCALE_WINDOW_DAYS, 2)
    reels_per_day = _round(finished_reels_7d / SCALE_WINDOW_DAYS, 2)
    terminal_jobs = completed_jobs_7d + failed_jobs_7d
    failure_rate = _round(failed_jobs_7d / terminal_jobs, 4) if terminal_jobs else None
    age_minutes = queue.get("oldest_queued_age_minutes")
    queued = _safe_int(queue.get("queued"), 0)
    signals = [
        {
            "key": "queue_age",
            "label": "Oldest queued job",
            "value": age_minutes,
            "threshold": SCALE_QUEUE_AGE_MINUTES,
            "unit": "minutes",
            "triggered": age_minutes is not None and age_minutes > SCALE_QUEUE_AGE_MINUTES,
            "watch": (
                age_minutes is not None
                and age_minutes >= SCALE_QUEUE_AGE_MINUTES * SCALE_WATCH_RATIO
            ),
            "detail": (
                f"{age_minutes:.1f} min vs >{SCALE_QUEUE_AGE_MINUTES:g} min trigger"
                if age_minutes is not None
                else "No queued jobs with a timestamp"
            ),
        },
        {
            "key": "queue_depth",
            "label": "Queued jobs",
            "value": queued,
            "threshold": SCALE_QUEUE_DEPTH_JOBS,
            "unit": "jobs",
            "triggered": queued > SCALE_QUEUE_DEPTH_JOBS,
            "watch": queued >= SCALE_QUEUE_DEPTH_JOBS * SCALE_WATCH_RATIO,
            "detail": f"{queued} queued vs >{SCALE_QUEUE_DEPTH_JOBS} trigger",
        },
        {
            "key": "heavy_volume",
            "label": "Heavy job volume (7-day average)",
            "value": heavy_per_day,
            "threshold": SCALE_HEAVY_JOBS_PER_DAY,
            "unit": "jobs/day",
            "triggered": heavy_per_day > SCALE_HEAVY_JOBS_PER_DAY,
            "watch": heavy_per_day >= SCALE_HEAVY_JOBS_PER_DAY * SCALE_WATCH_RATIO,
            "detail": f"{heavy_per_day:g} heavy jobs/day vs >{SCALE_HEAVY_JOBS_PER_DAY:g} trigger",
        },
        {
            "key": "reel_volume",
            "label": "Finished reel volume (7-day average)",
            "value": reels_per_day,
            "threshold": SCALE_FINISHED_REELS_PER_DAY,
            "unit": "reels/day",
            "triggered": reels_per_day > SCALE_FINISHED_REELS_PER_DAY,
            "watch": reels_per_day >= SCALE_FINISHED_REELS_PER_DAY * SCALE_WATCH_RATIO,
            "detail": f"{reels_per_day:g} finished reels/day vs >{SCALE_FINISHED_REELS_PER_DAY:g} trigger",
        },
    ]
    by_key = {signal["key"]: signal for signal in signals}
    review = bool(
        by_key["heavy_volume"]["triggered"]
        or by_key["reel_volume"]["triggered"]
        or (by_key["queue_age"]["triggered"] and by_key["queue_depth"]["triggered"])
    )
    watch = bool(review or any(signal["watch"] for signal in signals))
    if review:
        recommendation = "review_managed_queue"
        label = "Review managed queue"
        triggered_labels = [signal["label"] for signal in signals if signal["triggered"]]
        summary = (
            f"P3 scale gate crossed: {', '.join(triggered_labels)}. "
            "Review a managed queue per docs/SCALE_GATE.md before migrating."
        )
        status = "warn"
    elif watch:
        recommendation = "watch"
        label = "Watch — no migration yet"
        summary = (
            "Scale signals are approaching the P3 thresholds. Stay on SQLite WAL and keep "
            "watching; no migration is recommended yet."
        )
        status = "warn"
    else:
        recommendation = "stay_on_sqlite"
        label = "Stay on SQLite WAL"
        age_text = f"{age_minutes:.1f} min" if age_minutes is not None else "—"
        summary = (
            f"Below the P3 scale gate: {heavy_per_day:g} heavy jobs/day and "
            f"{reels_per_day:g} finished reels/day over {SCALE_WINDOW_DAYS} days; "
            f"oldest queued {age_text}. Stay on SQLite WAL."
        )
        status = "ok"
    return {
        "status": status,
        "recommendation": recommendation,
        "recommend_managed_queue": review,
        "label": label,
        "summary": summary,
        "window_days": SCALE_WINDOW_DAYS,
        "measured": {
            "jobs_7d": jobs_7d,
            "jobs_per_day_7d": jobs_per_day,
            "heavy_jobs_7d": heavy_jobs_7d,
            "heavy_jobs_per_day_7d": heavy_per_day,
            "finished_reels_7d": finished_reels_7d,
            "finished_reels_per_day_7d": reels_per_day,
            "failed_jobs_7d": failed_jobs_7d,
            "completed_jobs_7d": completed_jobs_7d,
            "failure_rate_7d": failure_rate,
            "oldest_queued_age_minutes": age_minutes,
            "queued": queued,
            "jobs_available": jobs is not None,
            "renders_available": renders is not None,
        },
        "thresholds": {
            "queue_age_minutes": SCALE_QUEUE_AGE_MINUTES,
            "queue_depth_jobs": SCALE_QUEUE_DEPTH_JOBS,
            "heavy_jobs_per_day_7d": SCALE_HEAVY_JOBS_PER_DAY,
            "finished_reels_per_day_7d": SCALE_FINISHED_REELS_PER_DAY,
            "watch_ratio": SCALE_WATCH_RATIO,
            "window_days": SCALE_WINDOW_DAYS,
        },
        "signals": signals,
        "note": (
            "Advisory snapshot from the last 7 days plus current queue age. The formal P3 "
            "gate (docs/SCALE_GATE.md) requires a trigger to persist for two consecutive "
            "weeks before migrating."
        ),
    }

# --- Analytics + status roll-up + collector ---------------------------------


def _build_analytics(reader: _Reader, analytics: Any | None) -> dict[str, Any]:
    base: dict[str, Any] = {
        "available": False,
        "subtitles": None,
        "word_candidates": None,
        "reach_metrics": None,
        "reason": "not_provided",
    }
    if analytics is None:
        return base
    try:
        stats = analytics.corpus_stats()
    except Exception:
        reader.warn("Analytics corpus stats unavailable (DuckDB read failed).")
        base["reason"] = "error"
        return base
    if not isinstance(stats, dict):
        base["reason"] = "invalid_response"
        return base
    return {
        "available": True,
        "subtitles": _safe_int(stats.get("subtitles"), 0),
        "word_candidates": _safe_int(stats.get("word_candidates"), 0),
        "reach_metrics": _safe_int(stats.get("reach_metrics"), 0),
        "reason": "",
    }


def _scheduler_status(
    scheduler: dict[str, Any],
    auto_produce: dict[str, Any],
    trends: dict[str, Any],
) -> str:
    autopilot = scheduler["autopilot"]
    scheduled = scheduler["scheduled_publications"]
    if not any(
        (
            autopilot["available"],
            scheduled["available"],
            trends["available"],
            auto_produce["available"],
        )
    ):
        return "unknown"
    if scheduled["available"] and scheduled["overdue_count"] > 0:
        return "warn"
    if trends["available"] and trends["stale"] is True:
        return "warn"
    any_enabled = bool(
        autopilot["enabled_rules"] > 0
        or scheduled["count"] > 0
        or auto_produce["enabled"]
        or trends["auto_refresh_enabled"]
    )
    return "ok" if any_enabled else "idle"


def _build_issues(
    queue: dict[str, Any],
    scheduler: dict[str, Any],
    trends: dict[str, Any],
    backup: dict[str, Any],
    publish_failures: dict[str, Any],
    scale_gate: dict[str, Any],
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    age = queue.get("oldest_queued_age_minutes")
    if age is not None and age >= QUEUE_AGE_DANGER_MINUTES:
        issues.append(
            {
                "key": "queue_age",
                "severity": "danger",
                "message": f"Oldest queued job has waited {age:.1f} min.",
            }
        )
    elif age is not None and age >= QUEUE_AGE_WARN_MINUTES:
        issues.append(
            {
                "key": "queue_age",
                "severity": "warn",
                "message": f"Oldest queued job has waited {age:.1f} min.",
            }
        )
    failed_24h = _safe_int(queue.get("failed_24h"), 0)
    if failed_24h >= FAILED_JOBS_DANGER_24H:
        issues.append(
            {
                "key": "failed_jobs",
                "severity": "danger",
                "message": f"{failed_24h} jobs failed in the last 24 hours.",
            }
        )
    elif failed_24h >= FAILED_JOBS_WARN_24H:
        issues.append(
            {
                "key": "failed_jobs",
                "severity": "warn",
                "message": f"{failed_24h} jobs failed in the last 24 hours.",
            }
        )
    scheduled = scheduler["scheduled_publications"]
    if scheduled["available"] and scheduled["overdue_count"] > 0:
        issues.append(
            {
                "key": "scheduled_publish",
                "severity": "warn",
                "message": f"{scheduled['overdue_count']} scheduled publication(s) are past due.",
            }
        )
    if trends["available"] and trends["stale"] is True:
        if trends["never_synced"]:
            issues.append(
                {"key": "trends", "severity": "warn", "message": "Trends have never been synced."}
            )
        elif trends.get("age_hours") is not None:
            issues.append(
                {
                    "key": "trends",
                    "severity": "warn",
                    "message": (
                        f"Trends last synced {trends['age_hours']:.1f}h ago "
                        f"(auto-refresh every {trends['refresh_hours']:g}h)."
                    ),
                }
            )
        else:
            issues.append(
                {"key": "trends", "severity": "warn", "message": "Trends sync timestamp is invalid."}
            )
    if backup["outcome"] == "never":
        issues.append(
            {"key": "backup", "severity": "warn", "message": "No backup has been recorded yet."}
        )
    elif backup["outcome"] == "failed":
        message = "The last backup failed."
        if backup["error"]:
            message = f"The last backup failed: {backup['error']}"
        issues.append({"key": "backup", "severity": "danger", "message": message})
    elif backup["stale"] is True:
        issues.append(
            {
                "key": "backup",
                "severity": "warn",
                "message": f"Last successful backup was {backup['age_hours']:.1f}h ago.",
            }
        )
    total = _safe_int(publish_failures.get("total"), 0)
    if total > 0:
        severity = "danger" if publish_failures.get("status") == "danger" else "warn"
        message = f"{total} failed publication record(s) need review."
        if publish_failures.get("undated"):
            message += f" {publish_failures['undated']} have no timestamp."
        issues.append({"key": "publish_failures", "severity": severity, "message": message})
    if scale_gate["recommend_managed_queue"]:
        issues.append(
            {"key": "scale_gate", "severity": "warn", "message": scale_gate["summary"]}
        )
    return issues


def _overall_status(
    levels: list[str], issues: list[dict[str, str]], warnings: list[str]
) -> str:
    if "danger" in levels or any(issue.get("severity") == "danger" for issue in issues):
        return "danger"
    if "warn" in levels or issues or warnings:
        return "warn"
    return "ok"


def collect_automation_health(
    store: Any | None = None,
    analytics: Any | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a read-only, JSON-safe Automation Health snapshot.

    ``store`` defaults to the shared SQLite store; ``analytics`` is optional and is
    only read when explicitly supplied (the HTTP endpoint passes the local DuckDB
    analytics store). ``now`` is injectable for deterministic age math in tests.
    No network calls and no writes are performed.
    """
    active_store = store if store is not None else sqlite_store
    now_utc = _as_utc(now)
    reader = _Reader(active_store)
    settings_map = reader.settings()
    tz_name = (
        _setting(
            settings_map,
            "TIMEZONE",
            str(getattr(settings, "timezone", "Asia/Dhaka") or "Asia/Dhaka"),
        ).strip()
        or "Asia/Dhaka"
    )
    tz = _resolve_tz(tz_name)
    now_local = now_utc.astimezone(tz)

    jobs = reader.all("SELECT * FROM jobs", table="jobs", label="Queue")
    publications = reader.all(
        "SELECT * FROM publications", table="publications", label="Publish history"
    )
    rules = reader.all(
        "SELECT * FROM autopilot_rules", table="autopilot_rules", label="Autopilot rules"
    )

    analytics_block = _build_analytics(reader, analytics)
    queue = _build_queue(jobs, now_utc)
    scheduler = _build_scheduler(rules, publications, settings_map, now_local, tz)
    auto_produce = _build_auto_produce(reader, jobs, settings_map, now_utc, now_local)
    trends = _build_trends(jobs, settings_map, now_utc)
    backup = _build_backup(settings_map, now_utc)
    publish_failures = _build_publish_failures(publications, now_utc)
    recent_failures = _build_recent_failures(jobs, publications, now_utc)
    scale_gate = _build_scale_gate(reader, jobs, queue, now_utc)
    scheduler["status"] = _scheduler_status(scheduler, auto_produce, trends)
    issues = _build_issues(
        queue, scheduler, trends, backup, publish_failures, scale_gate
    )
    warnings = list(reader.warnings)
    status = _overall_status(
        [
            queue["status"],
            scheduler["status"],
            backup["status"],
            publish_failures["status"],
            scale_gate["status"],
        ],
        issues,
        warnings,
    )
    return {
        "generated_at": now_utc.isoformat(),
        "timezone": str(tz),
        "status": status,
        "issues": issues,
        "warnings": warnings,
        "queue": queue,
        "scheduler": scheduler,
        "auto_produce": auto_produce,
        "trends": trends,
        "backup": backup,
        "publish_failures": publish_failures,
        "recent_failures": recent_failures,
        "scale_gate": scale_gate,
        "analytics": analytics_block,
    }

# --- FastAPI wiring ----------------------------------------------------------


def get_store() -> Any:
    """FastAPI dependency returning the operational SQLite store."""
    return sqlite_store


def get_analytics() -> Any:
    """FastAPI dependency returning the local DuckDB analytics store."""
    return analytics_db


@router.get("/automation-health")
def automation_health(
    store: Annotated[Any, Depends(get_store)],
    analytics: Annotated[Any, Depends(get_analytics)],
) -> dict[str, Any]:
    """GET /api/automation-health: read-only P1 Automation Health snapshot."""
    return collect_automation_health(store=store, analytics=analytics)

