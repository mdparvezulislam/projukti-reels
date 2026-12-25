"""Performance learning loop: robust hook-framework weights + optional retention metrics.

Reads the existing DuckDB ``reach_metrics`` table (owned by ``core.db``) without changing
its schema. Optional retention metrics live in a lazily-created ``reach_retention`` side
table, so old databases and existing tests keep working untouched.

Guardrails (details and formulas: ``docs/KPI_LEARNING_LOOP.md``):

* only labelled frameworks (anything except ``auto`` / empty) are learned;
* a framework needs at least ``DEFAULT_MIN_SAMPLES`` posts before its weight moves;
* per-post weighted engagement is capped (winsorized) so one viral outlier cannot dominate;
* framework means are shrunk toward the global mean with ``prior_posts`` pseudo-posts;
* final weights are clamped to ``[DEFAULT_MIN_WEIGHT, DEFAULT_MAX_WEIGHT]``;
* retention feedback is only blended in when enough posts have retention data, otherwise
  engagement-only weights are used.

All weights are advisory: they tilt hook selection toward hooks that performed in this
studio's own data. They cannot guarantee virality.
"""

from __future__ import annotations

import logging
import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, get_args
from zoneinfo import ZoneInfo

import duckdb

from core.config import settings
from core.models import HookFramework

logger = logging.getLogger(__name__)

#: Hook frameworks the generator can select explicitly ("auto" is not a framework).
KNOWN_HOOK_FRAMEWORKS: tuple[str, ...] = tuple(
    fw for fw in get_args(HookFramework) if fw != "auto"
)

#: Values that mean "the framework was not recorded" and are excluded from learning.
UNLABELED_FRAMEWORKS: frozenset[str] = frozenset({"", "auto"})

DEFAULT_MIN_SAMPLES = 5
DEFAULT_PRIOR_POSTS = 8.0
DEFAULT_MIN_WEIGHT = 0.80
DEFAULT_MAX_WEIGHT = 1.25
DEFAULT_PREFERRED_BONUS = 1.10

#: Winsorization cap for per-post weighted engagement rate (50% weighted engagement).
ENGAGEMENT_CAP = 0.5
#: Retention feedback is only used when this share of reach rows has retention data.
RETENTION_MIN_COVERAGE = 0.5
#: Retention lift is neutral at the average retention rate and spans [0.5, 1.5].
RETENTION_LIFT_FLOOR = 0.5
RETENTION_LIFT_CEILING = 1.5
#: Retention lift is +/-50% around a ratio of 1.0 (clamped ratio [0, 2]).
RETENTION_LIFT_RANGE = 0.5

RETENTION_TABLE = "reach_retention"
REACH_TABLE = "reach_metrics"

RETENTION_SCHEMA = """
CREATE TABLE IF NOT EXISTS reach_retention (
    publication_id BIGINT PRIMARY KEY,
    avg_view_duration_sec DOUBLE,
    video_duration_sec DOUBLE,
    retention_rate DOUBLE,
    completion_rate DOUBLE,
    recorded_at TIMESTAMP NOT NULL DEFAULT current_timestamp
)
"""


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------


def _local_tz() -> ZoneInfo:
    try:
        return ZoneInfo(str(settings.timezone or "UTC"))
    except Exception:  # pragma: no cover - defensive for missing tzdata
        return ZoneInfo("UTC")


def _to_utc(value: Any, *, naive_tz: ZoneInfo | None = None) -> datetime | None:
    """Parse a database timestamp into an aware UTC datetime.

    SQLite values are UTC ISO strings (naive values are treated as UTC). DuckDB
    TIMESTAMP values are timezone-naive wall-clock values stored in the session
    timezone (Asia/Dhaka on the studio Mac), so callers reading DuckDB pass
    ``naive_tz=_local_tz()``. Date-only values are accepted as midnight UTC.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=naive_tz or UTC)
    return dt.astimezone(UTC)


def _iso_z(dt: datetime | None) -> str | None:
    """Render an aware datetime as an ISO-8601 UTC string with a trailing Z."""
    if dt is None:
        return None
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _resolve_window(
    *,
    days: int | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    now: datetime | None = None,
) -> tuple[datetime | None, datetime | None]:
    """Resolve rolling ``days`` or explicit ``since``/``until`` window in UTC."""
    if days is not None and since is not None:
        raise ValueError("use either days or since, not both")
    end: datetime | None = None
    if until is not None:
        end = _to_utc(until)
        if end is None:
            raise ValueError("until must be an ISO-8601 timestamp")
    elif now is not None:
        end = _to_utc(now)
        if end is None:
            raise ValueError("now must be a datetime or ISO-8601 timestamp")
    else:
        end = datetime.now(UTC)
    assert end is not None
    if days is not None:
        if int(days) <= 0:
            raise ValueError("days must be a positive integer")
        start: datetime | None = end - timedelta(days=int(days))
    elif since is not None:
        start = _to_utc(since)
        if start is None:
            raise ValueError("since must be an ISO-8601 timestamp")
    else:
        start = None
    return start, end


def _in_window(
    dt: datetime | None, start: datetime | None, end: datetime | None
) -> bool:
    if dt is None:
        return False
    if start is not None and dt < start:
        return False
    if end is not None and dt > end:
        return False
    return True


# ---------------------------------------------------------------------------
# Small value helpers
# ---------------------------------------------------------------------------


def _as_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _finite_nonneg(value: Any, name: str) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number") from exc
    if not math.isfinite(num) or num < 0:
        raise ValueError(f"{name} must be a finite number >= 0")
    return num


def _validate_rate(value: Any, name: str) -> float:
    num = _finite_nonneg(value, name)
    if num > 1:
        raise ValueError(f"{name} must be a fraction between 0 and 1 (got {num})")
    return num


def _round_or_none(value: float | None, digits: int) -> float | None:
    return None if value is None else round(float(value), digits)


# ---------------------------------------------------------------------------
# Retention helpers (optional metrics in a lazily-created DuckDB side table)
# ---------------------------------------------------------------------------


def compute_retention_rate(
    avg_view_duration_sec: float | None, video_duration_sec: float | None
) -> float | None:
    """Return ``avg_view_duration / video_duration`` clamped to [0, 1].

    Returns ``None`` when either input is missing. Raises ``ValueError`` for
    invalid values (negative durations, non-positive video duration).
    """
    if avg_view_duration_sec is None or video_duration_sec is None:
        return None
    avg = _finite_nonneg(avg_view_duration_sec, "avg_view_duration_sec")
    dur = _finite_nonneg(video_duration_sec, "video_duration_sec")
    if dur <= 0:
        raise ValueError("video_duration_sec must be > 0")
    return round(min(1.0, avg / dur), 6)


def effective_retention_rate(row: Mapping[str, Any] | None) -> float | None:
    """Pick the best available retention signal for a row (completion first)."""
    if not row:
        return None
    comp = _as_float(row.get("completion_rate"))
    if comp is not None:
        return max(0.0, min(1.0, comp))
    ret = _as_float(row.get("retention_rate"))
    if ret is not None:
        return max(0.0, min(1.0, ret))
    avg = _as_float(row.get("avg_view_duration_sec"))
    dur = _as_float(row.get("video_duration_sec"))
    if avg is not None and dur is not None and dur > 0:
        return max(0.0, min(1.0, avg / dur))
    return None


def _analytics_obj(analytics_db: Any | None) -> Any:
    if analytics_db is None:
        # Lazy import so importing this module (e.g. in unit tests) does not
        # instantiate the production SQLite/DuckDB stores.
        from core.db import analytics_db as default_analytics_db

        return default_analytics_db
    return analytics_db


def _analytics_path(analytics_db: Any | None) -> Path:
    obj = _analytics_obj(analytics_db)
    if isinstance(obj, (str, Path)):
        return Path(obj)
    return Path(obj.db_path)


def _lock_for(analytics_db: Any | None):
    """Reuse DuckDBAnalytics' own lock when available (optional, best effort)."""
    obj = _analytics_obj(analytics_db)
    lock = getattr(obj, "_lock", None)
    return lock if lock is not None else nullcontext()


def _fetch_duck_rows(analytics_db: Any | None, table: str) -> list[dict[str, Any]]:
    """Read all rows from a DuckDB analytics table, tolerating missing files/tables."""
    path = _analytics_path(analytics_db)
    if not path.exists():
        return []
    conn = duckdb.connect(str(path), read_only=True)
    try:
        try:
            cur = conn.execute(f'SELECT * FROM "{table}"')
        except duckdb.Error:
            return []
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row, strict=False)) for row in cur.fetchall()]
    finally:
        conn.close()


def ensure_retention_schema(analytics_db: Any | None = None) -> Path:
    """Create the optional ``reach_retention`` side table if it does not exist."""
    path = _analytics_path(analytics_db)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock_for(analytics_db):
        conn = duckdb.connect(str(path))
        try:
            conn.execute(RETENTION_SCHEMA)
        finally:
            conn.close()
    return path


def record_retention_metric(
    publication_id: int,
    *,
    avg_view_duration_sec: float | None = None,
    video_duration_sec: float | None = None,
    retention_rate: float | None = None,
    completion_rate: float | None = None,
    recorded_at: datetime | str | None = None,
    analytics_db: Any | None = None,
) -> dict[str, Any]:
    """Upsert optional retention metrics for one publication.

    Rates are fractions in [0, 1] (not percentages). If ``retention_rate`` is
    omitted but ``avg_view_duration_sec`` and ``video_duration_sec`` are given,
    it is derived. At least one of avg view duration, retention rate or
    completion rate is required. The ``reach_retention`` table is created on
    first use; ``reach_metrics`` is never altered.
    """
    try:
        pub_id = int(publication_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("publication_id must be an integer") from exc
    if pub_id <= 0:
        raise ValueError("publication_id must be a positive integer")

    avg = (
        None
        if avg_view_duration_sec is None
        else _finite_nonneg(avg_view_duration_sec, "avg_view_duration_sec")
    )
    dur = (
        None
        if video_duration_sec is None
        else _finite_nonneg(video_duration_sec, "video_duration_sec")
    )
    if dur is not None and dur <= 0:
        raise ValueError("video_duration_sec must be > 0")
    ret = (
        None
        if retention_rate is None
        else _validate_rate(retention_rate, "retention_rate")
    )
    comp = (
        None
        if completion_rate is None
        else _validate_rate(completion_rate, "completion_rate")
    )
    if ret is None and avg is not None and dur is not None:
        ret = compute_retention_rate(avg, dur)
    if avg is None and ret is None and comp is None:
        raise ValueError(
            "provide at least one retention metric (avg_view_duration_sec, "
            "retention_rate or completion_rate)"
        )

    if recorded_at is not None:
        rec_dt = _to_utc(recorded_at)
        if rec_dt is None:
            raise ValueError("recorded_at must be an ISO-8601 timestamp")
    else:
        rec_dt = datetime.now(UTC)

    path = _analytics_path(analytics_db)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock_for(analytics_db):
        conn = duckdb.connect(str(path))
        try:
            conn.execute(RETENTION_SCHEMA)
            conn.execute("BEGIN TRANSACTION")
            conn.execute(
                "DELETE FROM reach_retention WHERE publication_id = ?", [pub_id]
            )
            conn.execute(
                """
                INSERT INTO reach_retention (
                    publication_id, avg_view_duration_sec, video_duration_sec,
                    retention_rate, completion_rate, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [pub_id, avg, dur, ret, comp, rec_dt],
            )
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:  # pragma: no cover - rollback best effort
                pass
            raise
        finally:
            conn.close()

    return {
        "publication_id": pub_id,
        "avg_view_duration_sec": _round_or_none(avg, 3),
        "video_duration_sec": _round_or_none(dur, 3),
        "retention_rate": _round_or_none(ret, 6),
        "completion_rate": _round_or_none(comp, 6),
        "recorded_at": _iso_z(rec_dt),
    }


def get_retention_metrics(
    analytics_db: Any | None = None,
    *,
    days: int | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Read optional retention rows (newest last), optionally within a window."""
    start, end = _resolve_window(days=days, since=since, until=until, now=now)
    raw_rows = _fetch_duck_rows(analytics_db, RETENTION_TABLE)
    local_tz = _local_tz()
    out: list[dict[str, Any]] = []
    for raw in raw_rows:
        ts = _to_utc(raw.get("recorded_at"), naive_tz=local_tz)
        if not _in_window(ts, start, end):
            continue
        out.append(
            {
                "publication_id": _as_int(raw.get("publication_id")),
                "avg_view_duration_sec": _as_float(raw.get("avg_view_duration_sec")),
                "video_duration_sec": _as_float(raw.get("video_duration_sec")),
                "retention_rate": _as_float(raw.get("retention_rate")),
                "completion_rate": _as_float(raw.get("completion_rate")),
                "recorded_at": _iso_z(ts),
            }
        )
    out.sort(key=lambda r: (r["recorded_at"] or "", r["publication_id"]))
    return out


def summarize_retention(
    rows: Sequence[Mapping[str, Any]] | None = None,
    *,
    analytics_db: Any | None = None,
    days: int | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Aggregate optional retention metrics. Missing data is reported as ``None``."""
    if rows is None:
        try:
            rows = get_retention_metrics(
                analytics_db, days=days, since=since, until=until, now=now
            )
        except Exception as exc:  # analytics must never break the report
            logger.warning("Retention metrics unavailable: %s", exc)
            rows = []

    ret_vals: list[float] = []
    comp_vals: list[float] = []
    eff_vals: list[float] = []
    dur_vals: list[float] = []
    for row in rows:
        ret = _as_float(row.get("retention_rate"))
        if ret is not None:
            ret_vals.append(max(0.0, min(1.0, ret)))
        comp = _as_float(row.get("completion_rate"))
        if comp is not None:
            comp_vals.append(max(0.0, min(1.0, comp)))
        eff = effective_retention_rate(row)
        if eff is not None:
            eff_vals.append(eff)
        avg_dur = _as_float(row.get("avg_view_duration_sec"))
        if avg_dur is not None:
            dur_vals.append(avg_dur)

    def _avg(values: list[float], digits: int) -> float | None:
        if not values:
            return None
        return round(statistics.fmean(values), digits)

    return {
        "samples": len(rows),
        "retention_samples": len(ret_vals),
        "completion_samples": len(comp_vals),
        "view_duration_samples": len(dur_vals),
        "avg_retention_rate": _avg(ret_vals, 6),
        "avg_completion_rate": _avg(comp_vals, 6),
        "avg_effective_retention_rate": _avg(eff_vals, 6),
        "avg_view_duration_sec": _avg(dur_vals, 3),
    }


# ---------------------------------------------------------------------------
# Reach reading + engagement scoring
# ---------------------------------------------------------------------------


def _normalize_reach_row(raw: Mapping[str, Any], ts: datetime | None) -> dict[str, Any]:
    fw = str(raw.get("hook_framework") or "auto").strip() or "auto"
    return {
        "id": _as_int(raw.get("id")),
        "publication_id": _as_int(raw.get("publication_id")),
        "render_id": _as_int(raw.get("render_id")),
        "hook_framework": fw,
        "hook_variant": str(raw.get("hook_variant") or ""),
        "ingest_group": _as_int(raw.get("ingest_group")),
        "source_mode": str(raw.get("source_mode") or ""),
        "language": str(raw.get("language") or ""),
        "post_hour_local": _as_int(raw.get("post_hour_local")),
        "plays": max(0, _as_int(raw.get("plays"))),
        "reach": max(0, _as_int(raw.get("reach"))),
        "likes": max(0, _as_int(raw.get("likes"))),
        "comments": max(0, _as_int(raw.get("comments"))),
        "shares": max(0, _as_int(raw.get("shares"))),
        "recorded_at": _iso_z(ts),
    }


def load_reach_rows(
    analytics_db: Any | None = None,
    *,
    days: int | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Load reach_metrics rows as normalised dicts, optionally within a window.

    Missing DuckDB file / missing table returns ``[]``. Other DuckDB errors propagate
    so callers can surface a data-quality note (get_hook_performance catches them).
    """
    start, end = _resolve_window(days=days, since=since, until=until, now=now)
    raw_rows = _fetch_duck_rows(analytics_db, REACH_TABLE)
    local_tz = _local_tz()
    rows: list[dict[str, Any]] = []
    for raw in raw_rows:
        ts = _to_utc(raw.get("recorded_at"), naive_tz=local_tz)
        if not _in_window(ts, start, end):
            continue
        rows.append(_normalize_reach_row(raw, ts))
    rows.sort(key=lambda r: (r["recorded_at"] or "", r["id"]))
    return rows


def compute_engagement_rate(
    *,
    likes: int = 0,
    comments: int = 0,
    shares: int = 0,
    reach: int = 0,
    plays: int = 0,
) -> float:
    """Weighted engagement rate: (likes + 2*comments + 3*shares) / max(reach, plays, 1)."""
    weighted = (
        max(0, _as_int(likes))
        + 2 * max(0, _as_int(comments))
        + 3 * max(0, _as_int(shares))
    )
    denominator = max(max(0, _as_int(reach)), max(0, _as_int(plays)), 1)
    return weighted / denominator


def engagement_rate_for_row(row: Mapping[str, Any]) -> float:
    """Weighted engagement rate for one normalised reach row."""
    return compute_engagement_rate(
        likes=_as_int(row.get("likes")),
        comments=_as_int(row.get("comments")),
        shares=_as_int(row.get("shares")),
        reach=_as_int(row.get("reach")),
        plays=_as_int(row.get("plays")),
    )


def _retention_lookup(retention_rows: Iterable[Mapping[str, Any]] | None) -> dict[int, float]:
    lookup: dict[int, float] = {}
    for row in retention_rows or []:
        pub_id = _as_int(row.get("publication_id"))
        rate = effective_retention_rate(row)
        if pub_id > 0 and rate is not None:
            lookup[pub_id] = rate
    return lookup


# ---------------------------------------------------------------------------
# Hook performance weighting
# ---------------------------------------------------------------------------


def evaluate_hook_frameworks(
    rows: Sequence[Mapping[str, Any]] | None = None,
    *,
    retention_rows: Sequence[Mapping[str, Any]] | None = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    prior_posts: float = DEFAULT_PRIOR_POSTS,
    min_weight: float = DEFAULT_MIN_WEIGHT,
    max_weight: float = DEFAULT_MAX_WEIGHT,
) -> dict[str, Any]:
    """Compute conservative per-framework weights from reach rows (pure function).

    Per-post performance = min(weighted engagement rate, ENGAGEMENT_CAP), optionally
    multiplied by a relative retention lift when retention coverage is adequate.
    Framework mean performance is shrunk toward the global mean and clamped.
    Frameworks below ``min_samples`` (and every framework when there is no signal)
    receive the neutral weight ``1.0``.
    """
    min_samples = max(1, int(min_samples))
    prior_posts = max(0.0, float(prior_posts))
    min_weight = max(0.0, float(min_weight))
    max_weight = float(max_weight)
    if max_weight < min_weight:
        raise ValueError("max_weight must be >= min_weight")

    all_rows = list(rows or [])
    valid_rows = [
        r for r in all_rows if str(r.get("hook_framework") or "auto").strip() not in UNLABELED_FRAMEWORKS
    ]
    unlabeled_samples = len(all_rows) - len(valid_rows)

    lookup = _retention_lookup(retention_rows)
    covered: list[tuple[Mapping[str, Any], float]] = []
    for row in valid_rows:
        pub_id = _as_int(row.get("publication_id"))
        if pub_id in lookup:
            covered.append((row, lookup[pub_id]))
    coverage = (len(covered) / len(valid_rows)) if valid_rows else 0.0
    covered_avg = (
        statistics.fmean([rate for _, rate in covered]) if covered else None
    )
    use_retention = (
        len(covered) >= min_samples
        and coverage >= RETENTION_MIN_COVERAGE
        and covered_avg is not None
        and covered_avg > 0
    )

    scored: list[dict[str, Any]] = []
    for row in valid_rows:
        fw = str(row.get("hook_framework") or "auto").strip()
        er_raw = engagement_rate_for_row(row)
        er_capped = min(er_raw, ENGAGEMENT_CAP)
        score = er_capped
        if use_retention and covered_avg:
            pub_id = _as_int(row.get("publication_id"))
            rate = lookup.get(pub_id)
            if rate is not None:
                ratio = max(0.0, min(2.0, rate / covered_avg))
                score = er_capped * (
                    RETENTION_LIFT_FLOOR + RETENTION_LIFT_RANGE * ratio
                )
        scored.append(
            {
                "hook_framework": fw,
                "score": score,
                "engagement_rate": er_raw,
                "plays": max(0, _as_int(row.get("plays"))),
                "reach": max(0, _as_int(row.get("reach"))),
                "publication_id": _as_int(row.get("publication_id")),
            }
        )

    global_avg = (
        statistics.fmean([s["score"] for s in scored]) if scored else 0.0
    )
    global_er = (
        statistics.fmean([s["engagement_rate"] for s in scored]) if scored else None
    )

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in scored:
        groups[item["hook_framework"]].append(item)

    frameworks: dict[str, dict[str, Any]] = {}
    for fw in sorted(groups):
        items = groups[fw]
        n = len(items)
        mean_score = statistics.fmean([i["score"] for i in items])
        mean_er = statistics.fmean([i["engagement_rate"] for i in items])
        eligible = n >= min_samples
        raw_weight: float | None = None
        weight = 1.0
        if eligible and global_avg > 0:
            shrunk = (n * mean_score + prior_posts * global_avg) / (n + prior_posts)
            raw_weight = shrunk / global_avg
            weight = max(min_weight, min(max_weight, raw_weight))
        ret_vals = []
        for item in items:
            rate = lookup.get(item["publication_id"])
            if rate is not None:
                ret_vals.append(rate)
        frameworks[fw] = {
            "hook_framework": fw,
            "samples": n,
            "eligible": eligible,
            "weight": round(weight, 4),
            "raw_weight": _round_or_none(raw_weight, 4),
            "avg_performance": round(mean_score, 6),
            "avg_engagement_rate": round(mean_er, 6),
            "avg_views": round(statistics.fmean([i["plays"] for i in items]), 1),
            "avg_reach": round(statistics.fmean([i["reach"] for i in items]), 1),
            "total_views": sum(i["plays"] for i in items),
            "total_reach": sum(i["reach"] for i in items),
            "retention_samples": len(ret_vals),
            "avg_retention_rate": (
                round(statistics.fmean(ret_vals), 4) if ret_vals else None
            ),
        }

    weights: dict[str, float] = {fw: 1.0 for fw in KNOWN_HOOK_FRAMEWORKS}
    for fw in sorted(frameworks):
        weights[fw] = frameworks[fw]["weight"]

    return {
        "min_samples": min_samples,
        "prior_posts": prior_posts,
        "min_weight": min_weight,
        "max_weight": max_weight,
        "engagement_cap": ENGAGEMENT_CAP,
        "retention_signal_used": use_retention,
        "retention_coverage": round(coverage, 4) if valid_rows else 0.0,
        "retention_average": _round_or_none(covered_avg, 4),
        "global": {
            "samples": len(valid_rows),
            "avg_performance": round(global_avg, 6) if valid_rows else None,
            "avg_engagement_rate": _round_or_none(global_er, 6),
        },
        "unlabeled_samples": unlabeled_samples,
        "frameworks": frameworks,
        "weights": weights,
    }


def compute_hook_weights(
    rows: Sequence[Mapping[str, Any]] | None = None,
    *,
    retention_rows: Sequence[Mapping[str, Any]] | None = None,
    **kwargs: Any,
) -> dict[str, float]:
    """Pure convenience wrapper returning only the framework -> weight mapping."""
    return evaluate_hook_frameworks(
        rows, retention_rows=retention_rows, **kwargs
    )["weights"]


def get_hook_performance(
    analytics_db: Any | None = None,
    *,
    days: int | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    now: datetime | None = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    prior_posts: float = DEFAULT_PRIOR_POSTS,
    min_weight: float = DEFAULT_MIN_WEIGHT,
    max_weight: float = DEFAULT_MAX_WEIGHT,
    rows: Sequence[Mapping[str, Any]] | None = None,
    retention_rows: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Read reach/retention data (or use supplied rows) and evaluate hook weights.

    Never raises on analytics read failures: returns neutral weights plus a
    ``read_error`` string so callers can surface a data-quality note.
    """
    read_error: str | None = None
    if rows is None:
        try:
            rows = load_reach_rows(
                analytics_db, days=days, since=since, until=until, now=now
            )
        except Exception as exc:
            read_error = f"{type(exc).__name__}: {exc}"
            logger.warning("Reach metrics unavailable, using neutral weights: %s", exc)
            rows = []
        if retention_rows is None:
            try:
                retention_rows = get_retention_metrics(
                    analytics_db, days=days, since=since, until=until, now=now
                )
            except Exception as exc:
                if read_error is None:
                    read_error = f"{type(exc).__name__}: {exc}"
                logger.warning("Retention metrics unavailable: %s", exc)
                retention_rows = []
    evaluation = evaluate_hook_frameworks(
        rows,
        retention_rows=retention_rows or [],
        min_samples=min_samples,
        prior_posts=prior_posts,
        min_weight=min_weight,
        max_weight=max_weight,
    )
    evaluation["read_error"] = read_error
    return evaluation


def get_hook_weights(
    analytics_db: Any | None = None,
    *,
    days: int | None = None,
    since: datetime | str | None = None,
    until: datetime | str | None = None,
    now: datetime | None = None,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    prior_posts: float = DEFAULT_PRIOR_POSTS,
    min_weight: float = DEFAULT_MIN_WEIGHT,
    max_weight: float = DEFAULT_MAX_WEIGHT,
) -> dict[str, float]:
    """Return conservative hook-framework weights (all known frameworks, neutral=1.0).

    Safe to call from generation code: any analytics read error degrades to neutral
    weights instead of breaking script generation.
    """
    return get_hook_performance(
        analytics_db,
        days=days,
        since=since,
        until=until,
        now=now,
        min_samples=min_samples,
        prior_posts=prior_posts,
        min_weight=min_weight,
        max_weight=max_weight,
    )["weights"]


# ---------------------------------------------------------------------------
# Deterministic hook selection
# ---------------------------------------------------------------------------


def score_hook_frameworks(
    weights: Mapping[str, Any] | None = None,
    *,
    preferred: str | None = None,
    preferred_bonus: float = DEFAULT_PREFERRED_BONUS,
    candidates: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Score candidate frameworks deterministically (best first).

    ``score = weight * (preferred_bonus if framework == preferred else 1.0)``.
    Ties preserve the caller's candidate order (canonical framework order by default).
    The small preferred bonus keeps an editor/context recommendation authoritative
    unless learned weights favour another framework by a meaningful margin (10%).
    """
    pool = [str(c) for c in (candidates if candidates is not None else KNOWN_HOOK_FRAMEWORKS)]
    weight_map = weights or {}
    try:
        bonus = float(preferred_bonus)
    except (TypeError, ValueError):
        bonus = DEFAULT_PREFERRED_BONUS
    if not math.isfinite(bonus) or bonus <= 0:
        bonus = 1.0

    scored: list[dict[str, Any]] = []
    for fw in pool:
        try:
            weight = float(weight_map.get(fw, 1.0))
        except (TypeError, ValueError):
            weight = 1.0
        if not math.isfinite(weight) or weight <= 0:
            weight = 1.0
        score = weight * (bonus if fw == preferred else 1.0)
        scored.append(
            {
                "hook_framework": fw,
                "weight": weight,
                "preferred": fw == preferred,
                "score": score,
            }
        )
    # Stable sort keeps candidate order for exact ties.
    scored.sort(key=lambda item: item["score"], reverse=True)
    for item in scored:
        item["weight"] = round(item["weight"], 4)
        item["score"] = round(item["score"], 6)
    return scored


def pick_hook_framework(
    weights: Mapping[str, Any] | None = None,
    *,
    preferred: str | None = None,
    preferred_bonus: float = DEFAULT_PREFERRED_BONUS,
    candidates: Iterable[str] | None = None,
) -> str:
    """Pick the highest-scoring hook framework (deterministic, never raises)."""
    scored = score_hook_frameworks(
        weights,
        preferred=preferred,
        preferred_bonus=preferred_bonus,
        candidates=candidates,
    )
    if scored:
        return str(scored[0]["hook_framework"])
    if preferred:
        return str(preferred)
    return KNOWN_HOOK_FRAMEWORKS[0] if KNOWN_HOOK_FRAMEWORKS else "curiosity_secret"


__all__ = [
    "DEFAULT_MAX_WEIGHT",
    "DEFAULT_MIN_SAMPLES",
    "DEFAULT_MIN_WEIGHT",
    "DEFAULT_PREFERRED_BONUS",
    "DEFAULT_PRIOR_POSTS",
    "ENGAGEMENT_CAP",
    "KNOWN_HOOK_FRAMEWORKS",
    "RETENTION_MIN_COVERAGE",
    "RETENTION_TABLE",
    "UNLABELED_FRAMEWORKS",
    "compute_engagement_rate",
    "compute_hook_weights",
    "compute_retention_rate",
    "effective_retention_rate",
    "ensure_retention_schema",
    "evaluate_hook_frameworks",
    "get_hook_performance",
    "get_hook_weights",
    "get_retention_metrics",
    "load_reach_rows",
    "pick_hook_framework",
    "record_retention_metric",
    "score_hook_frameworks",
    "summarize_retention",
]
