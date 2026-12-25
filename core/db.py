"""Dual-database manager: SQLite (WAL) for operational state & DuckDB for analytics."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from core.config import settings
from core.events import job_events


def utcnow_iso() -> str:
    """Return ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


SQLITE_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT UNIQUE NOT NULL,
    raw_text TEXT NOT NULL DEFAULT '',
    viral_score REAL NOT NULL DEFAULT 0.0,
    copyright_risk REAL NOT NULL DEFAULT 0.0,
    recommended_angle TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER REFERENCES topics(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'bn',
    genre TEXT NOT NULL DEFAULT 'tech',
    hook TEXT NOT NULL,
    seo_description TEXT NOT NULL DEFAULT '',
    hashtags_json TEXT NOT NULL DEFAULT '[]',
    body_json TEXT NOT NULL,
    scene_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scenes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    script_id INTEGER NOT NULL REFERENCES scripts(id) ON DELETE CASCADE,
    order_no INTEGER NOT NULL,
    narration_text TEXT NOT NULL,
    on_screen_headline TEXT NOT NULL DEFAULT '',
    on_screen_subtext TEXT NOT NULL DEFAULT '',
    visual_prompt TEXT NOT NULL,
    template_type TEXT NOT NULL,
    motion TEXT NOT NULL DEFAULT 'zoom_in_slow',
    emotion TEXT NOT NULL DEFAULT 'neutral',
    use_broll INTEGER NOT NULL DEFAULT 0,
    duration_sec REAL NOT NULL DEFAULT 4.0,
    audio_path TEXT NOT NULL DEFAULT '',
    visual_path TEXT NOT NULL DEFAULT '',
    UNIQUE(script_id, order_no)
);

CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scene_id INTEGER REFERENCES scenes(id) ON DELETE CASCADE,
    asset_type TEXT NOT NULL,
    path TEXT NOT NULL,
    license_type TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    copyright_safe INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS renders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    script_id INTEGER NOT NULL REFERENCES scripts(id) ON DELETE CASCADE,
    final_mp4 TEXT NOT NULL DEFAULT '',
    thumbnail_path TEXT NOT NULL DEFAULT '',
    captions_ass_path TEXT NOT NULL DEFAULT '',
    duration_sec REAL NOT NULL DEFAULT 0.0,
    resolution TEXT NOT NULL DEFAULT '1080x1920',
    qc_score REAL NOT NULL DEFAULT 0.0,
    qc_passed INTEGER NOT NULL DEFAULT 0,
    llm_fix_notes TEXT NOT NULL DEFAULT '',
    fix_script_path TEXT NOT NULL DEFAULT '',
    phash_signature TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    render_id INTEGER NOT NULL REFERENCES renders(id) ON DELETE CASCADE,
    platform TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'sandbox',
    post_id TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    scheduled_for TEXT NOT NULL DEFAULT '',
    posted_at TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT NOT NULL DEFAULT '',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    claimed_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_type TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    progress_pct INTEGER NOT NULL DEFAULT 0,
    stage_label TEXT NOT NULL DEFAULT '',
    logs TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT '',
    finished_at TEXT NOT NULL DEFAULT '',
    dedupe_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    is_secret INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voice_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voice_id TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    profile_type TEXT NOT NULL DEFAULT 'prompted',
    language_code TEXT NOT NULL DEFAULT 'bn-IN',
    gender TEXT NOT NULL DEFAULT 'male',
    source_url TEXT NOT NULL DEFAULT '',
    style_prompt TEXT NOT NULL DEFAULT '',
    sample_audio_path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Tech & Gadgets',
    regular_price TEXT NOT NULL DEFAULT '',
    offer_price TEXT NOT NULL DEFAULT '',
    currency TEXT NOT NULL DEFAULT 'BDT',
    benefits_json TEXT NOT NULL DEFAULT '[]',
    cta_keyword TEXT NOT NULL DEFAULT 'DAM',
    order_url TEXT NOT NULL DEFAULT '',
    brand_name TEXT NOT NULL DEFAULT '',
    image_path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_ingests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_url TEXT NOT NULL,
    platform TEXT NOT NULL,
    video_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    duration_sec REAL NOT NULL DEFAULT 0.0,
    local_video_path TEXT NOT NULL DEFAULT '',
    local_audio_path TEXT NOT NULL DEFAULT '',
    transcript_text TEXT NOT NULL DEFAULT '',
    transcript_segments_json TEXT NOT NULL DEFAULT '[]',
    viral_moments_json TEXT NOT NULL DEFAULT '[]',
    analysis_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS destinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dest_type TEXT NOT NULL,
    name TEXT NOT NULL,
    external_id TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    access_token TEXT NOT NULL DEFAULT '',
    niche TEXT NOT NULL DEFAULT 'ecommerce',
    language TEXT NOT NULL DEFAULT 'bn',
    daily_limit INTEGER NOT NULL DEFAULT 5,
    default_hashtags TEXT NOT NULL DEFAULT '#Reels #Bangladesh #Viral #Offer',
    default_cta TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS autopilot_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    destination_ids_json TEXT NOT NULL DEFAULT '[]',
    slots_csv TEXT NOT NULL DEFAULT '09:30,13:00,18:30,21:30',
    jitter_minutes INTEGER NOT NULL DEFAULT 10,
    cooldown_days INTEGER NOT NULL DEFAULT 3,
    language TEXT NOT NULL DEFAULT 'any',
    auto_first_comment INTEGER NOT NULL DEFAULT 1,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS group_share_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    render_id INTEGER NOT NULL REFERENCES renders(id) ON DELETE CASCADE,
    destination_id INTEGER NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
    page_post_url TEXT NOT NULL DEFAULT '',
    spun_caption TEXT NOT NULL DEFAULT '',
    hashtags TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    shared_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stage TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    topic_id INTEGER,
    script_id INTEGER,
    scene_order INTEGER,
    render_id INTEGER,
    job_id INTEGER,
    target_id TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 0.0,
    passed INTEGER NOT NULL DEFAULT 0,
    issues_json TEXT NOT NULL DEFAULT '[]',
    repair_hint TEXT NOT NULL DEFAULT '',
    repaired INTEGER NOT NULL DEFAULT 0,
    attempt INTEGER NOT NULL DEFAULT 1,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    model_used TEXT NOT NULL DEFAULT 'deterministic',
    cost_tier TEXT NOT NULL DEFAULT 'free_local',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_reports_script_stage ON agent_reports(script_id, stage);
CREATE INDEX IF NOT EXISTS idx_agent_reports_render_stage ON agent_reports(render_id, stage);
CREATE INDEX IF NOT EXISTS idx_jobs_status_id ON jobs(status, id);
CREATE INDEX IF NOT EXISTS idx_jobs_type_status_id ON jobs(job_type, status, id);
CREATE INDEX IF NOT EXISTS idx_publications_status_scheduled ON publications(status, scheduled_for);
CREATE INDEX IF NOT EXISTS idx_publications_render_id ON publications(render_id);
CREATE INDEX IF NOT EXISTS idx_renders_script_id ON renders(script_id, id);
CREATE INDEX IF NOT EXISTS idx_scenes_script_order ON scenes(script_id, order_no);
CREATE INDEX IF NOT EXISTS idx_scripts_created_at ON scripts(created_at);
"""


DUCKDB_SCHEMA = """
CREATE SEQUENCE IF NOT EXISTS seq_subtitle_id START 1;
CREATE SEQUENCE IF NOT EXISTS seq_word_candidate_id START 1;
CREATE SEQUENCE IF NOT EXISTS seq_reach_metric_id START 1;

CREATE TABLE IF NOT EXISTS subtitle_corpus (
    id BIGINT PRIMARY KEY DEFAULT nextval('seq_subtitle_id'),
    video_id VARCHAR NOT NULL,
    channel VARCHAR NOT NULL DEFAULT '',
    title VARCHAR NOT NULL,
    language VARCHAR NOT NULL DEFAULT 'en',
    transcript_text VARCHAR NOT NULL,
    fetched_at TIMESTAMP NOT NULL DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS word_candidates (
    id BIGINT PRIMARY KEY DEFAULT nextval('seq_word_candidate_id'),
    topic_id BIGINT,
    phrase VARCHAR NOT NULL,
    ngram_size INTEGER NOT NULL DEFAULT 2,
    frequency INTEGER NOT NULL DEFAULT 1,
    hook_strength DOUBLE NOT NULL DEFAULT 0.0,
    timestamp_sec DOUBLE NOT NULL DEFAULT 0.0,
    source_subtitle_id BIGINT,
    created_at TIMESTAMP NOT NULL DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS reach_metrics (
    id BIGINT PRIMARY KEY DEFAULT nextval('seq_reach_metric_id'),
    publication_id BIGINT NOT NULL,
    render_id BIGINT NOT NULL,
    hook_framework VARCHAR NOT NULL DEFAULT 'auto',
    source_mode VARCHAR NOT NULL DEFAULT 'ai_original',
    language VARCHAR NOT NULL DEFAULT 'bn',
    post_hour_local INTEGER NOT NULL DEFAULT 12,
    plays INTEGER NOT NULL DEFAULT 0,
    reach INTEGER NOT NULL DEFAULT 0,
    likes INTEGER NOT NULL DEFAULT 0,
    comments INTEGER NOT NULL DEFAULT 0,
    shares INTEGER NOT NULL DEFAULT 0,
    recorded_at TIMESTAMP NOT NULL DEFAULT current_timestamp
);

ALTER TABLE reach_metrics ADD COLUMN IF NOT EXISTS hook_variant VARCHAR DEFAULT '';
ALTER TABLE reach_metrics ADD COLUMN IF NOT EXISTS ingest_group BIGINT DEFAULT 0;
"""


class SQLiteStore:
    """Thread-safe SQLite WAL operational datastore."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path or settings.db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def init_schema(self) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.executescript(SQLITE_SCHEMA)
                cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(scripts)").fetchall()
                }
                if "genre" not in cols:
                    conn.execute(
                        "ALTER TABLE scripts ADD COLUMN genre TEXT NOT NULL DEFAULT 'tech'"
                    )
                if "product_id" not in cols:
                    conn.execute("ALTER TABLE scripts ADD COLUMN product_id INTEGER")
                if "source_ingest_id" not in cols:
                    conn.execute("ALTER TABLE scripts ADD COLUMN source_ingest_id INTEGER")
                if "hook_framework" not in cols:
                    conn.execute(
                        "ALTER TABLE scripts ADD COLUMN hook_framework TEXT NOT NULL DEFAULT 'auto'"
                    )
                if "source_mode" not in cols:
                    conn.execute(
                        "ALTER TABLE scripts ADD COLUMN source_mode TEXT NOT NULL DEFAULT 'ai_original'"
                    )
                if "burn_captions" not in cols:
                    conn.execute("ALTER TABLE scripts ADD COLUMN burn_captions INTEGER")
                if "visual_style" not in cols:
                    conn.execute(
                        "ALTER TABLE scripts ADD COLUMN visual_style TEXT NOT NULL DEFAULT 'cinematic_cards'"
                    )

                scene_cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(scenes)").fetchall()
                }
                if "stage_data_json" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN stage_data_json TEXT NOT NULL DEFAULT '{}'"
                    )
                if "emotion" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN emotion TEXT NOT NULL DEFAULT 'neutral'"
                    )
                if "source_clip_path" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN source_clip_path TEXT NOT NULL DEFAULT ''"
                    )
                if "source_start_sec" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN source_start_sec REAL NOT NULL DEFAULT 0.0"
                    )
                if "source_end_sec" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN source_end_sec REAL NOT NULL DEFAULT 0.0"
                    )
                if "framing_mode" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN framing_mode TEXT NOT NULL DEFAULT 'blur_pad'"
                    )
                if "focus_x_pct" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN focus_x_pct REAL NOT NULL DEFAULT 50.0"
                    )
                if "audio_mix_mode" not in scene_cols:
                    conn.execute(
                        "ALTER TABLE scenes ADD COLUMN audio_mix_mode TEXT NOT NULL DEFAULT 'tts_only'"
                    )

                pub_cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(publications)").fetchall()
                }
                for col_sql in (
                    "destination_id INTEGER",
                    "first_comment_id TEXT NOT NULL DEFAULT ''",
                    "first_comment_status TEXT NOT NULL DEFAULT ''",
                    "plays_count INTEGER NOT NULL DEFAULT 0",
                    "reach_count INTEGER NOT NULL DEFAULT 0",
                    "likes_count INTEGER NOT NULL DEFAULT 0",
                    "comments_count INTEGER NOT NULL DEFAULT 0",
                    "shares_count INTEGER NOT NULL DEFAULT 0",
                    "insights_synced_at TEXT NOT NULL DEFAULT ''",
                    "attempt_count INTEGER NOT NULL DEFAULT 0",
                    "claimed_at TEXT NOT NULL DEFAULT ''",
                ):
                    col_name = col_sql.split()[0]
                    if col_name not in pub_cols:
                        conn.execute(f"ALTER TABLE publications ADD COLUMN {col_sql}")

                topic_cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(topics)").fetchall()
                }
                if "category" not in topic_cols:
                    conn.execute(
                        "ALTER TABLE topics ADD COLUMN category TEXT NOT NULL DEFAULT 'ai_tech'"
                    )
                    from core.categories import classify_topic_category

                    existing_topics = conn.execute(
                        "SELECT id, source, title, raw_text FROM topics"
                    ).fetchall()
                    for t_row in existing_topics:
                        cat = classify_topic_category(
                            str(t_row["title"] or ""),
                            str(t_row["raw_text"] or ""),
                            str(t_row["source"] or ""),
                        )
                        conn.execute(
                            "UPDATE topics SET category = ? WHERE id = ?",
                            (cat, int(t_row["id"])),
                        )

                # category is added by the migration above for older databases.
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_topics_status_category_score "
                    "ON topics(status, category, viral_score)"
                )

                job_cols = {
                    row["name"]
                    for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
                }
                for col_sql in (
                    "progress_pct INTEGER NOT NULL DEFAULT 0",
                    "stage_label TEXT NOT NULL DEFAULT ''",
                    "started_at TEXT NOT NULL DEFAULT ''",
                    "finished_at TEXT NOT NULL DEFAULT ''",
                    "dedupe_key TEXT",
                ):
                    col_name = col_sql.split()[0]
                    if col_name not in job_cols:
                        conn.execute(f"ALTER TABLE jobs ADD COLUMN {col_sql}")
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_dedupe_key "
                    "ON jobs(dedupe_key) WHERE dedupe_key IS NOT NULL AND dedupe_key <> '' "
                    "AND status IN ('queued', 'running')"
                )
                conn.commit()
            finally:
                conn.close()

    @contextmanager
    def read_conn(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def write_conn(self) -> Iterator[sqlite3.Connection]:
        with self._write_lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.write_conn() as conn:
            cur = conn.execute(sql, params)
            return int(cur.lastrowid or 0)

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.query_one(
            "SELECT value, is_secret FROM settings WHERE key = ?", (key,)
        )
        if not row or row["value"] is None:
            return default
        raw = str(row["value"])
        if row["is_secret"] and raw:
            from core.secrets import decrypt_value

            raw = decrypt_value(raw, default)
        return raw

    def set_setting(self, key: str, value: str, is_secret: bool = False) -> None:
        now = utcnow_iso()
        stored = value
        if is_secret and stored:
            from core.secrets import encrypt_value

            stored = encrypt_value(stored)
        with self.write_conn() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value, is_secret, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    is_secret = excluded.is_secret,
                    updated_at = excluded.updated_at
                """,
                (key, stored, 1 if is_secret else 0, now),
            )

    def get_all_settings(self, mask_secrets: bool = True) -> dict[str, Any]:
        rows = self.query_all("SELECT key, value, is_secret, updated_at FROM settings ORDER BY key")
        result: dict[str, Any] = {}
        for row in rows:
            val = row["value"]
            if row["is_secret"] and val:
                from core.secrets import decrypt_value

                val = decrypt_value(val, "")
            if mask_secrets and row["is_secret"] and val:
                val = f"{val[:4]}...{val[-4:]}" if len(val) > 8 else "••••••••"
            result[row["key"]] = {
                "value": str(val),
                "is_secret": bool(row["is_secret"]),
                "updated_at": row["updated_at"],
            }
        return result

    def create_job(
        self,
        job_type: str,
        payload: dict[str, Any] | None = None,
        *,
        dedupe_key: str | None = None,
    ) -> int:
        """Create a queued job, optionally at-most-once while a ``dedupe_key`` is active.

        Schedulers call this repeatedly (for example every minute inside a catch-up
        window). A partial unique index makes the insert race-safe across worker
        threads: the first caller wins and later callers receive the existing job id.
        Pass a key that identifies the occurrence (rule + date + slot, publication +
        attempt), never a bare job type. The same key can be queued again after the
        previous job reaches a terminal state or is deleted.
        """
        now = utcnow_iso()
        key = (dedupe_key or "").strip() or None
        created = False
        with self.write_conn() as conn:
            if key is None:
                cur = conn.execute(
                    "INSERT INTO jobs (job_type, payload_json, status, attempts, logs, created_at, updated_at) "
                    "VALUES (?, ?, 'queued', 0, '', ?, ?)",
                    (job_type, json.dumps(payload or {}), now, now),
                )
                job_id = int(cur.lastrowid)
                created = True
            else:
                cur = conn.execute(
                    "INSERT INTO jobs (job_type, payload_json, status, attempts, logs, dedupe_key, created_at, updated_at) "
                    "VALUES (?, ?, 'queued', 0, '', ?, ?, ?) ON CONFLICT DO NOTHING",
                    (job_type, json.dumps(payload or {}), key, now, now),
                )
                if cur.rowcount:
                    job_id = int(cur.lastrowid)
                    created = True
                else:
                    row = conn.execute(
                        "SELECT id FROM jobs WHERE dedupe_key = ? "
                        "AND status IN ('queued', 'running')",
                        (key,),
                    ).fetchone()
                    if row is None:
                        raise RuntimeError(f"dedupe job insert conflicted without a row: {key}")
                    job_id = int(row["id"])
        if created:
            job_events.notify()
        return job_id

    def claim_next_job(self, job_types: tuple[str, ...] | None = None) -> dict[str, Any] | None:
        """Atomically claim the oldest queued job (optionally restricted to ``job_types``).

        Uses a guarded UPDATE ... WHERE status='queued' inside a single write transaction
        so concurrent worker tracks can poll for work without ever double-claiming.
        """
        with self.write_conn() as conn:
            if job_types:
                placeholders = ",".join("?" for _ in job_types)
                sel_sql = (
                    f"SELECT id FROM jobs WHERE status = 'queued' "
                    f"AND job_type IN ({placeholders}) ORDER BY id ASC LIMIT 1"
                )
                row = conn.execute(sel_sql, tuple(job_types)).fetchone()
            else:
                row = conn.execute(
                    "SELECT id FROM jobs WHERE status = 'queued' ORDER BY id ASC LIMIT 1"
                ).fetchone()
            if not row:
                return None
            job_id = int(row["id"])
            cur = conn.execute(
                "UPDATE jobs SET status = 'running' WHERE id = ? AND status = 'queued'",
                (job_id,),
            )
            if cur.rowcount == 0:
                return None
            claimed = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return dict(claimed) if claimed else None

    def append_job_log(self, job_id: int, line: str) -> None:
        now = utcnow_iso()
        with self.write_conn() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET logs = CASE WHEN logs = '' THEN ? ELSE logs || char(10) || ? END,
                    updated_at = ?
                WHERE id = ?
                """,
                (line, line, now, job_id),
            )
        job_events.notify()

    def set_job_progress(
        self,
        job_id: int,
        progress_pct: int,
        stage_label: str = "",
        log_line: str | None = None,
    ) -> None:
        pct = max(0, min(100, int(progress_pct)))
        now = utcnow_iso()
        with self.write_conn() as conn:
            if log_line:
                conn.execute(
                    """
                    UPDATE jobs
                    SET progress_pct = ?,
                        stage_label = ?,
                        logs = CASE WHEN logs = '' THEN ? ELSE logs || char(10) || ? END,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (pct, stage_label[:120], log_line, log_line, now, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE jobs
                    SET progress_pct = ?,
                        stage_label = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (pct, stage_label[:120], now, job_id),
                )
        job_events.notify()


class DuckDBAnalytics:
    """Thread-serialized DuckDB engine for fast word-candidate & subtitle corpus mining."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path or settings.duckdb_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.init_schema()

    def init_schema(self) -> None:
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                conn.execute(DUCKDB_SCHEMA)
            finally:
                conn.close()

    def insert_subtitle(
        self, video_id: str, channel: str, title: str, language: str, transcript_text: str
    ) -> int:
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                existing = conn.execute(
                    "SELECT id FROM subtitle_corpus WHERE video_id = ?", [video_id]
                ).fetchone()
                if existing:
                    return int(existing[0])
                row = conn.execute(
                    """
                    INSERT INTO subtitle_corpus (video_id, channel, title, language, transcript_text)
                    VALUES (?, ?, ?, ?, ?)
                    RETURNING id
                    """,
                    [video_id, channel, title, language, transcript_text],
                ).fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()

    def insert_word_candidates(self, rows: list[tuple[Any, ...]]) -> int:
        if not rows:
            return 0
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                conn.executemany(
                    """
                    INSERT INTO word_candidates (
                        topic_id, phrase, ngram_size, frequency,
                        hook_strength, timestamp_sec, source_subtitle_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                return len(rows)
            finally:
                conn.close()

    def top_hook_candidates(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                rows = conn.execute(
                    """
                    SELECT
                        phrase,
                        ngram_size,
                        SUM(frequency) AS total_freq,
                        AVG(hook_strength) AS avg_hook_strength,
                        COUNT(*) AS occurrences
                    FROM word_candidates
                    GROUP BY phrase, ngram_size
                    ORDER BY (AVG(hook_strength) * LOG(1 + SUM(frequency))) DESC
                    LIMIT ?
                    """,
                    [limit],
                ).fetchall()
                return [
                    {
                        "phrase": r[0],
                        "ngram_size": int(r[1]),
                        "total_freq": int(r[2]),
                        "avg_hook_strength": round(float(r[3]), 2),
                        "occurrences": int(r[4]),
                    }
                    for r in rows
                ]
            finally:
                conn.close()

    def corpus_stats(self) -> dict[str, int]:
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                sub_count = conn.execute("SELECT COUNT(*) FROM subtitle_corpus").fetchone()[0]
                word_count = conn.execute("SELECT COUNT(*) FROM word_candidates").fetchone()[0]
                reach_count = conn.execute("SELECT COUNT(*) FROM reach_metrics").fetchone()[0]
                return {
                    "subtitles": int(sub_count),
                    "word_candidates": int(word_count),
                    "reach_metrics": int(reach_count),
                }
            finally:
                conn.close()

    def record_reach_metric(
        self,
        publication_id: int,
        render_id: int,
        hook_framework: str,
        hook_variant: str,
        ingest_group: int,
        source_mode: str,
        language: str,
        post_hour_local: int,
        plays: int,
        reach: int,
        likes: int,
        comments: int,
        shares: int,
    ) -> None:
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                conn.execute(
                    "DELETE FROM reach_metrics WHERE publication_id = ?",
                    [publication_id],
                )
                conn.execute(
                    """
                    INSERT INTO reach_metrics (
                        publication_id, render_id, hook_framework, hook_variant,
                        ingest_group, source_mode, language, post_hour_local,
                        plays, reach, likes, comments, shares
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        publication_id,
                        render_id,
                        hook_framework,
                        hook_variant,
                        ingest_group,
                        source_mode,
                        language,
                        post_hour_local,
                        plays,
                        reach,
                        likes,
                        comments,
                        shares,
                    ],
                )
            finally:
                conn.close()

    def reach_summary(self) -> dict[str, Any]:
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                by_hook = conn.execute(
                    """
                    SELECT
                        hook_framework,
                        COUNT(*) AS posts,
                        SUM(plays) AS total_plays,
                        AVG(reach) AS avg_reach,
                        SUM(comments) AS total_comments,
                        SUM(shares) AS total_shares
                    FROM reach_metrics
                    GROUP BY hook_framework
                    ORDER BY avg_reach DESC, total_plays DESC
                    """
                ).fetchall()
                by_hour = conn.execute(
                    """
                    SELECT
                        post_hour_local,
                        COUNT(*) AS posts,
                        AVG(reach) AS avg_reach,
                        SUM(plays) AS total_plays
                    FROM reach_metrics
                    GROUP BY post_hour_local
                    ORDER BY avg_reach DESC
                    """
                ).fetchall()
                by_variant = conn.execute(
                    """
                    SELECT
                        ingest_group,
                        hook_variant,
                        COUNT(*) AS posts,
                        SUM(plays) AS total_plays,
                        AVG(reach) AS avg_reach,
                        SUM(likes) AS total_likes,
                        SUM(comments) AS total_comments,
                        SUM(shares) AS total_shares
                    FROM reach_metrics
                    WHERE hook_variant != ''
                    GROUP BY ingest_group, hook_variant
                    ORDER BY ingest_group DESC, avg_reach DESC
                    """
                ).fetchall()
                return {
                    "by_hook": [
                        {
                            "hook_framework": r[0],
                            "posts": int(r[1]),
                            "total_plays": int(r[2] or 0),
                            "avg_reach": round(float(r[3] or 0.0), 1),
                            "total_comments": int(r[4] or 0),
                            "total_shares": int(r[5] or 0),
                        }
                        for r in by_hook
                    ],
                    "by_hour": [
                        {
                            "hour": int(r[0]),
                            "posts": int(r[1]),
                            "avg_reach": round(float(r[2] or 0.0), 1),
                            "total_plays": int(r[3] or 0),
                        }
                        for r in by_hour
                    ],
                    "by_variant": [
                        {
                            "ingest_group": int(r[0]),
                            "hook_variant": r[1],
                            "posts": int(r[2]),
                            "total_plays": int(r[3] or 0),
                            "avg_reach": round(float(r[4] or 0.0), 1),
                            "total_likes": int(r[5] or 0),
                            "total_comments": int(r[6] or 0),
                            "total_shares": int(r[7] or 0),
                        }
                        for r in by_variant
                    ],
                }
            finally:
                conn.close()


sqlite_store = SQLiteStore()
analytics_db = DuckDBAnalytics()
