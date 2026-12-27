"""Sequential SQLite-backed async worker + APScheduler for 8GB M1 safety."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from agent.hook_extractor import analyze_ingest_for_viral_hooks
from agent.publisher import (
    _cleanup_render_if_complete,
    compute_slot_with_jitter,
    publish_render,
    run_autopilot_rule,
    sync_facebook_insights,
)
from agent.qc_agent import run_qc_for_render
from agent.ranker import rank_pending_topics
from agent.scraper import run_all_scrapers
from agent.script_gen import (
    ai_auto_perfect_script,
    generate_custom_script,
    generate_script_for_topic,
    generate_scripts_from_ingest,
)
from agent.video_ingestor import ingest_local_video_file, ingest_video_link
from core import job_resilience
from core.ai_router import get_runtime_setting
from core.categories import normalize_category_key
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from core.events import job_events
from engine.render import render_script_video
from engine.tts import synthesize_script_audio
from engine.visuals import render_scene_visuals

logger = logging.getLogger(__name__)

# A one-minute scheduler cannot assume its tick lands on an exact minute after a
# restart, wake-from-sleep, or slow DB write. Fire a slot if its effective time
# fell inside this short grace window; idempotency keys make the wider window safe.
AUTOPILOT_SLOT_GRACE_MINUTES = 15
SCHEDULED_PUBLISH_MAX_ATTEMPTS = 3

# Job heartbeats are written from a small daemon thread while the job body runs
# in a worker thread. The interval is clamped so a bad env value cannot cause a
# tight write loop or a heartbeat that looks dead almost immediately.
JOB_HEARTBEAT_INTERVAL_SECONDS = 10.0
JOB_HEARTBEAT_MIN_INTERVAL_SECONDS = 0.05
JOB_HEARTBEAT_MAX_INTERVAL_SECONDS = 300.0

# A finished render job may be restarted at most this many times. A hard crash
# (process death) leaves the runtime row intact so the count survives restarts;
# a normal completion/failure clears it.
MAX_JOB_RESUME_ATTEMPTS = 3

# Only idempotent, locally owned work may be auto-resumed. Publishing, ingests,
# autopilot runs and QC jobs have external side effects or no checkpointed stage
# and keep the Phase 11 "fail on restart" behaviour.
RESUMABLE_JOB_TYPES: frozenset[str] = frozenset(
    {"generate_script", "auto_produce_viral", "generate_custom", "render_script"}
)
_RENDER_RESUME_STAGES: frozenset[str] = frozenset(
    {"tts_ready", "visuals_ready", "render_created", "qc_completed"}
)
_SCRIPT_RESUME_STAGES: frozenset[str] = frozenset({"script_generated"} | _RENDER_RESUME_STAGES)
_RESUMABLE_STAGES_BY_JOB_TYPE: dict[str, frozenset[str]] = {
    "generate_script": _SCRIPT_RESUME_STAGES,
    "auto_produce_viral": _SCRIPT_RESUME_STAGES,
    "generate_custom": _SCRIPT_RESUME_STAGES,
    "render_script": _RENDER_RESUME_STAGES,
}


def _job_heartbeat_interval_seconds() -> float:
    """Heartbeat cadence: env override (if valid) else module constant, clamped."""
    raw = os.environ.get("JOB_HEARTBEAT_INTERVAL_SECONDS")
    try:
        value = float(raw) if raw not in (None, "") else float(JOB_HEARTBEAT_INTERVAL_SECONDS)
    except (TypeError, ValueError):
        value = float(JOB_HEARTBEAT_INTERVAL_SECONDS)
    return max(
        JOB_HEARTBEAT_MIN_INTERVAL_SECONDS,
        min(JOB_HEARTBEAT_MAX_INTERVAL_SECONDS, value),
    )


def autopilot_slot_in_grace_window(
    effective_hhmm: str, now_local: datetime, grace_minutes: int = AUTOPILOT_SLOT_GRACE_MINUTES
) -> bool:
    """Whether a deterministic daily slot is due now or within the catch-up window."""
    try:
        hour_s, minute_s = effective_hhmm.strip().split(":", 1)
        target = now_local.replace(
            hour=int(hour_s), minute=int(minute_s), second=0, microsecond=0
        )
    except (TypeError, ValueError):
        return False
    elapsed = (now_local - target).total_seconds()
    return 0 <= elapsed < max(1, int(grace_minutes)) * 60


def is_transient_publish_error(error: str) -> bool:
    """Retry only errors that plausibly happened before/around a transient transport failure."""
    text = (error or "").lower()
    if any(
        hint in text
        for hint in (
            "timed out",
            "timeout",
            "temporarily",
            "try again",
            "rate limit",
            "too many requests",
            "connection reset",
            "connection error",
            "service unavailable",
        )
    ):
        return True
    return re.search(r"\b(408|425|429|500|502|503|504)\b", text) is not None


def scheduled_publish_retry_delay_seconds(attempt_count: int) -> int:
    """Exponential 1m -> 4m backoff (capped at 15m) for transient publish failures."""
    return min(15 * 60, 60 * (4 ** max(0, int(attempt_count) - 1)))

_ALL_JOB_TYPES: tuple[str, ...] = (
    "scrape_and_rank",
    "generate_script",
    "auto_produce_viral",
    "generate_custom",
    "render_script",
    "auto_perfect_script",
    "run_qc",
    "fix_rerender",
    "fix_failed_scenes",
    "publish_due",
    "publish_reel",
    "ingest_video_link",
    "ingest_uploaded_video",
    "generate_from_ingest",
    "autopilot_run",
)


class PipelineWorker:
    """Two-track worker for M1 8GB RAM safety + throughput.

    Heavy jobs (renders/TTS/visuals/ingest) run one-at-a-time on the serial loop.
    Light jobs (publish, autopilot, scrape/rank, QC) run on a small concurrent pool
    that never overlaps the RAM-hungry heavy stages, lifting daily volume without
    risking memory spikes.
    """

    # Job types that are safe to run concurrently: pure network/DB/API work with
    # no Playwright/FFmpeg/Whisper/Ollama heavy-load stages.
    LIGHT_JOB_TYPES: tuple[str, ...] = (
        "publish_due",
        "publish_reel",
        "autopilot_run",
        "run_qc",
        "scrape_and_rank",
    )
    LIGHT_WORKERS = 2

    def __init__(self) -> None:
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._light_tasks: list[asyncio.Task[None]] = []
        self.scheduler = AsyncIOScheduler(timezone=settings.timezone)

    def _recover_interrupted_work(self) -> dict[str, int]:
        """Reconcile jobs/publications left in-flight by the previous server process.

        Resumable jobs (generate_script / auto_produce_viral / generate_custom /
        render_script) with a persisted checkpoint are re-queued once (bounded by
        MAX_JOB_RESUME_ATTEMPTS) so restart no longer wastes completed heavy work.
        Other running jobs become failed as before. A publication claimed into
        ``queued`` without an active job is completed if a newer successful row
        exists, safely returned to scheduled if the job was never enqueued, or
        marked for manual review otherwise. The last case avoids an automatic
        double-post after a crash.
        """
        resumed = 0
        running = sqlite_store.query_all(
            "SELECT * FROM jobs WHERE status = 'running' ORDER BY id ASC"
        )
        for job in running:
            r_job_id = int(job["id"])
            r_jtype = str(job["job_type"])
            if r_jtype in RESUMABLE_JOB_TYPES:
                checkpoint = job_resilience.load_checkpoint(r_job_id)
                if checkpoint and checkpoint.get("stage") in (
                    "script_generated", "tts_ready", "visuals_ready", "render_created", "qc_completed"
                ):
                    attempt = job_resilience.claim_resume_attempt(
                        r_job_id, max_attempts=MAX_JOB_RESUME_ATTEMPTS
                    )
                    if attempt is not None:
                        try:
                            resume_payload = json.loads(job.get("payload_json") or "{}")
                        except (TypeError, ValueError):
                            resume_payload = {}
                        new_job_id = sqlite_store.create_job(
                            r_jtype,
                            resume_payload,
                            dedupe_key=f"resume:{r_job_id}:{attempt}",
                        )
                        try:
                            job_resilience.save_checkpoint(
                                new_job_id,
                                str(checkpoint.get("stage") or "script_generated"),
                                {k: v for k, v in checkpoint.items() if k not in ("stage", "saved_at")},
                            )
                        except Exception:
                            pass
                        sqlite_store.execute(
                            "UPDATE jobs SET status = 'failed', logs = CASE WHEN logs = '' "
                            "THEN ? ELSE logs || char(10) || ? END, finished_at = ?, "
                            "stage_label = ?, updated_at = ? WHERE id = ?",
                            (
                                f"Interrupted by server restart - resumed as job #{new_job_id}",
                                f"Interrupted by server restart - resumed as job #{new_job_id}",
                                utcnow_iso(),
                                f"Resumed as job #{new_job_id}",
                                utcnow_iso(),
                                r_job_id,
                            ),
                        )
                        resumed += 1
                        continue

        now = utcnow_iso()
        with sqlite_store.write_conn() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    logs = CASE WHEN logs = '' THEN 'Interrupted by server restart'
                                ELSE logs || char(10) || 'Interrupted by server restart' END,
                    finished_at = CASE WHEN finished_at = '' THEN ? ELSE finished_at END,
                    updated_at = ?
                WHERE status = 'running'
                """,
                (now, now),
            )
            running_jobs = int(cur.rowcount or 0)

        queued_pubs = sqlite_store.query_all(
            "SELECT * FROM publications WHERE status = 'queued' ORDER BY id ASC"
        )
        recovered_pubs = 0
        for pub in queued_pubs:
            pub_id = int(pub["id"])
            active_job = sqlite_store.query_one(
                "SELECT id FROM jobs WHERE job_type = 'publish_due' "
                "AND status IN ('queued', 'running') "
                "AND CAST(json_extract(payload_json, '$.publication_id') AS INTEGER) = ? LIMIT 1",
                (pub_id,),
            )
            if active_job:
                continue  # the worker will claim it normally
            newer_success = sqlite_store.query_one(
                "SELECT id FROM publications WHERE id > ? AND render_id = ? AND platform = ? "
                "AND COALESCE(destination_id, 0) = COALESCE(?, 0) "
                "AND status IN ('published', 'published_sandbox') ORDER BY id DESC LIMIT 1",
                (pub_id, pub["render_id"], pub["platform"], pub.get("destination_id")),
            )
            if newer_success:
                # The external post was recorded before the crash; drop only the placeholder.
                sqlite_store.execute(
                    "DELETE FROM publications WHERE id = ? AND status = 'queued'", (pub_id,)
                )
            else:
                linked = sqlite_store.query_one(
                    "SELECT id FROM jobs WHERE job_type = 'publish_due' "
                    "AND CAST(json_extract(payload_json, '$.publication_id') AS INTEGER) = ? "
                    "ORDER BY id DESC LIMIT 1",
                    (pub_id,),
                )
                if linked is None:
                    # Claim committed before job insertion: no upload could have started.
                    sqlite_store.execute(
                        "UPDATE publications SET status = 'scheduled', claimed_at = '' "
                        "WHERE id = ? AND status = 'queued'",
                        (pub_id,),
                    )
                else:
                    sqlite_store.execute(
                        "UPDATE publications SET status = 'failed', claimed_at = '', error_message = ? "
                        "WHERE id = ? AND status = 'queued'",
                        (
                            "Interrupted by server restart while publishing — verify the platform before retrying.",
                            pub_id,
                        ),
                    )
            recovered_pubs += 1
        if recovered_pubs:
            job_events.notify()
        return {
            "running_jobs_failed": running_jobs,
            "running_jobs_resumed": resumed,
            "queued_publications_reconciled": recovered_pubs,
        }

    def start(self) -> None:
        job_events.bind_loop()
        # Recover orphaned running jobs and reconcile half-claimed scheduled publishes.
        self._recover_interrupted_work()
        if self._task is None:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())
            self._light_tasks = [
                asyncio.create_task(self._light_loop())
                for _ in range(self.LIGHT_WORKERS)
            ]
        if not self.scheduler.running:
            self.scheduler.add_job(self._check_scheduled_publications, "interval", seconds=30, id="pub_tick", replace_existing=True)
            self.scheduler.add_job(self._check_autopilot_rules, "interval", seconds=60, id="autopilot_tick", replace_existing=True)
            self.scheduler.add_job(self._sync_live_insights, "interval", hours=6, id="insights_tick", replace_existing=True)
            self.scheduler.add_job(self._check_backup_due, "interval", minutes=30, id="backup_tick", replace_existing=True)
            self.scheduler.add_job(self._check_facebook_health, "interval", hours=6, id="fb_health_tick", replace_existing=True)
            self.scheduler.start()
        # Automatically refresh Google Trends & viral category news on startup if stale
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            self._maybe_enqueue_trends_sync()

    async def _sync_live_insights(self) -> None:
        """Periodic 6h Facebook Reels + YouTube Analytics sync so Ranker learns from real performance."""
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            await asyncio.to_thread(sync_facebook_insights, 25)
        except Exception:
            pass

    async def _check_backup_due(self) -> None:
        """Nightly consistent SQLite + DuckDB backup with verify + retention prune."""
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            from scripts.backup import run_backup_if_due

            raw = get_runtime_setting("BACKUP_INTERVAL_HOURS", "24")
            try:
                interval_hours = max(1.0, float(raw))
            except (TypeError, ValueError):
                interval_hours = 24.0
            await asyncio.to_thread(
                run_backup_if_due,
                interval_hours=interval_hours,
                record_status=True,
            )
        except Exception:
            logger.exception("Scheduled backup check failed")

    async def _check_facebook_health(self) -> None:
        """Read-only Facebook page token health scan persisted for the dashboard."""
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            from agent.facebook_permissions import scan_facebook_pages

            await asyncio.to_thread(scan_facebook_pages, persist=True, include_disabled=False)
        except Exception:
            logger.exception("Facebook permission scan failed")

    def _maybe_auto_publish_after_qc(
        self, job_id: int, render_id: int, qc_res: dict[str, Any]
    ) -> None:
        auto_pub = get_runtime_setting("AUTO_PUBLISH_AFTER_QC", "false").strip().lower() in {
            "1", "true", "yes", "on"
        }
        if not auto_pub or not qc_res.get("qc_passed") or os.environ.get("PYTEST_CURRENT_TEST"):
            return
        raw_defs = sqlite_store.get_setting("DEFAULT_PUBLISH_DEST_IDS", "[]")
        try:
            dest_ids = [int(x) for x in json.loads(raw_defs or "[]")]
        except Exception:
            dest_ids = []
        if not dest_ids:
            dest_rows = sqlite_store.query_all(
                "SELECT id FROM destinations WHERE enabled = 1 AND dest_type IN ('facebook_page', 'youtube_channel')"
            )
            dest_ids = [int(d["id"]) for d in dest_rows]
        if dest_ids:
            use_smart_schedule = get_runtime_setting("AUTO_SCHEDULE_SMART_SLOTS", "true").strip().lower() in {
                "1", "true", "yes", "on"
            }
            if use_smart_schedule:
                from core.bd_scheduler import schedule_render_at_best_bd_time

                sched_res = schedule_render_at_best_bd_time(
                    int(render_id),
                    dest_ids,
                    mode=get_runtime_setting("PUBLISH_MODE", settings.publish_mode),
                    min_lead_minutes=12,
                )
                sqlite_store.append_job_log(
                    job_id,
                    f"Smart BD Peak Schedule → booked {len(sched_res['publication_ids'])} post(s) "
                    f"at {sched_res['scheduled_for_bst']} (destinations={dest_ids})",
                )
            else:
                pub_job_id = sqlite_store.create_job(
                    "publish_reel",
                    {
                        "render_id": int(render_id),
                        "destination_ids": dest_ids,
                        "mode": get_runtime_setting("PUBLISH_MODE", settings.publish_mode),
                        "spin_captions": True,
                        "create_group_shares": True,
                    },
                )
                sqlite_store.append_job_log(
                    job_id,
                    f"Auto-Publish enabled → queued Publish Job #{pub_job_id} for {len(dest_ids)} destination(s)",
                )

    def _maybe_enqueue_trends_sync(self) -> None:
        """Auto-enqueue light Google Trends + News refresh on startup and periodic interval."""
        raw_hrs = get_runtime_setting(
            "TRENDS_AUTO_REFRESH_HOURS", settings.trends_auto_refresh_hours
        ).strip()
        try:
            refresh_hrs = float(raw_hrs)
        except ValueError:
            refresh_hrs = 3.0
        if refresh_hrs <= 0:
            return
        last_sync = sqlite_store.get_setting("TRENDS_LAST_SYNC_AT", "")
        needs_sync = not bool(last_sync)
        if last_sync:
            try:
                elapsed_h = (datetime.now(UTC) - datetime.fromisoformat(last_sync)).total_seconds() / 3600.0
                needs_sync = elapsed_h >= refresh_hrs
            except Exception:
                needs_sync = True
        if not needs_sync:
            return
        pending_sync = sqlite_store.query_one(
            "SELECT id FROM jobs WHERE job_type = 'scrape_and_rank' AND status IN ('queued', 'running')"
        )
        if not pending_sync:
            sqlite_store.create_job(
                "scrape_and_rank",
                {"include_youtube": False, "limit": 50, "trigger": "auto_trends_sync"},
                dedupe_key=f"trends_sync:{last_sync or 'bootstrap'}",
            )

    async def stop(self) -> None:
        self._stop_event.set()
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
        if self._task:
            for t in [self._task, *self._light_tasks]:
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
            self._task = None
            self._light_tasks = []

    async def _check_scheduled_publications(self) -> None:
        now_iso = datetime.now(UTC).isoformat()
        due = sqlite_store.query_all(
            "SELECT id FROM publications WHERE status = 'scheduled' "
            "AND scheduled_for <> '' AND scheduled_for <= ? ORDER BY scheduled_for ASC, id ASC LIMIT 100",
            (now_iso,),
        )
        for due_row in due:
            pub_id = int(due_row["id"])
            # Atomically claim: only the caller that flips scheduled->queued may enqueue it.
            with sqlite_store.write_conn() as conn:
                cur = conn.execute(
                    "UPDATE publications SET status = 'queued', claimed_at = ?, "
                    "attempt_count = attempt_count + 1 "
                    "WHERE id = ? AND status = 'scheduled' AND scheduled_for <> '' "
                    "AND scheduled_for <= ?",
                    (now_iso, pub_id, now_iso),
                )
                if not cur.rowcount:
                    continue
                claimed = dict(conn.execute("SELECT * FROM publications WHERE id = ?", (pub_id,)).fetchone())
            attempt = int(claimed.get("attempt_count") or 1)
            payload = {
                "publication_id": pub_id,
                "render_id": claimed["render_id"],
                "platform": claimed["platform"],
                "destination_id": claimed.get("destination_id"),
                "mode": claimed["mode"],
            }
            try:
                sqlite_store.create_job(
                    "publish_due",
                    payload,
                    dedupe_key=f"scheduled_publish:{pub_id}:attempt:{attempt}",
                )
            except Exception:
                # Never leave a claimed row without a job: release it for the next tick.
                sqlite_store.execute(
                    "UPDATE publications SET status = 'scheduled', claimed_at = '' "
                    "WHERE id = ? AND status = 'queued'",
                    (pub_id,),
                )
                logger.exception("Could not enqueue scheduled publication %s", pub_id)
                continue

    async def _check_autopilot_rules(self) -> None:
        self._maybe_enqueue_trends_sync()

        from core.bd_scheduler import (
            dhaka_today_utc_bounds,
            pick_next_balanced_category,
            refresh_daily_bd_schedule_config,
        )

        # Daily refresh of optimal Bangladesh (BST/UTC+6) 10-slot peak posting schedule
        try:
            refresh_daily_bd_schedule_config(force=False)
        except Exception:
            logger.exception("BD peak-time daily refresh failed")

        tz_name = get_runtime_setting("TIMEZONE", settings.timezone) or "Asia/Dhaka"
        try:
            now_local = datetime.now(ZoneInfo(tz_name))
        except Exception:
            now_local = datetime.now(UTC)
        date_str, start_utc_iso, end_utc_iso = dhaka_today_utc_bounds()

        rules = sqlite_store.query_all("SELECT * FROM autopilot_rules WHERE enabled = 1")
        for rule in rules:
            rule_id = int(rule["id"])
            jitter = int(rule.get("jitter_minutes") or 0)
            slots = [s.strip() for s in str(rule.get("slots_csv") or "").split(",") if ":" in s]
            for slot in slots:
                try:
                    eff_hhmm = compute_slot_with_jitter(rule_id, slot, date_str, jitter)
                except Exception:
                    continue
                # Tick lateness must not silently skip a slot. The dedupe key and the
                # fired marker below make every re-check inside the window harmless.
                if not autopilot_slot_in_grace_window(eff_hhmm, now_local):
                    continue
                slot_key = f"AUTOPILOT_FIRED_{rule_id}_{date_str}_{slot}"
                if sqlite_store.get_setting(slot_key, ""):
                    continue
                sqlite_store.create_job(
                    "autopilot_run",
                    {"rule_id": rule_id, "slot": slot},
                    dedupe_key=f"autopilot:{rule_id}:{date_str}:{slot}",
                )
                # Set the marker only after the job insert succeeds; a crash before
                # this point is recovered by the active dedupe key, never a lost slot.
                sqlite_store.set_setting(slot_key, utcnow_iso(), is_secret=False)

        interval_hours_raw = get_runtime_setting("AUTO_PRODUCE_INTERVAL_HOURS", "0").strip()
        try:
            interval_hours = float(interval_hours_raw)
        except ValueError:
            interval_hours = 0.0
        if interval_hours > 0:
            daily_target_raw = get_runtime_setting("AUTO_PRODUCE_DAILY_TARGET", "10").strip()
            try:
                daily_target = max(1, int(daily_target_raw))
            except ValueError:
                daily_target = 10
            # Compare against true UTC bounds of the Asia/Dhaka calendar day (fixes midnight-6AM BST drift!)
            today_count_row = sqlite_store.query_one(
                "SELECT COUNT(*) AS c FROM scripts WHERE created_at >= ? AND created_at < ?",
                (start_utc_iso, end_utc_iso),
            )
            today_count = int(today_count_row["c"]) if today_count_row else 0
            last_auto = sqlite_store.get_setting("LAST_AUTO_PRODUCE_TS", "")
            due_auto = True
            if last_auto:
                try:
                    elapsed_h = (datetime.now(UTC) - datetime.fromisoformat(last_auto)).total_seconds() / 3600.0
                    due_auto = elapsed_h >= interval_hours
                except Exception:
                    due_auto = True
            has_pending_auto = bool(
                sqlite_store.query_one(
                    "SELECT id FROM jobs WHERE job_type = 'auto_produce_viral' AND status IN ('queued', 'running')"
                )
            )
            if due_auto and not has_pending_auto and today_count < daily_target:
                pref_cat = normalize_category_key(
                    get_runtime_setting("DEFAULT_CONTENT_CATEGORY", settings.default_content_category)
                )
                chosen_cat = pick_next_balanced_category() if pref_cat == "all" else pref_cat
                sqlite_store.set_setting("LAST_AUTO_PRODUCE_TS", datetime.now(UTC).isoformat(), is_secret=False)
                sqlite_store.create_job(
                    "auto_produce_viral",
                    {
                        "language": get_runtime_setting("DEFAULT_LANGUAGE", settings.default_language) or "bn",
                        "genre": "news" if chosen_cat in {"cyber_security", "global_viral", "sports_viral"} else "tech",
                        "category": chosen_cat,
                        "visual_style": get_runtime_setting("DEFAULT_VISUAL_STYLE", settings.default_visual_style),
                        "video_realism_tier": get_runtime_setting("VIDEO_REALISM_TIER", settings.video_realism_tier),
                        "auto_render": True,
                    },
                    dedupe_key=f"auto_produce:{last_auto or 'bootstrap'}",
                )

        # Separate daily auto-scheduler for helpful 90-150s Deep-Dive Long Reels (1-2/day)
        long_target_raw = get_runtime_setting("AUTO_LONG_DAILY_TARGET", settings.auto_long_daily_target).strip()
        long_interval_raw = get_runtime_setting("AUTO_LONG_INTERVAL_HOURS", settings.auto_long_interval_hours).strip()
        try:
            long_target = max(0, int(long_target_raw))
        except ValueError:
            long_target = 1
        try:
            long_interval_h = max(1.0, float(long_interval_raw))
        except ValueError:
            long_interval_h = 12.0
        if long_target > 0:
            today_long_row = sqlite_store.query_one(
                "SELECT COUNT(*) AS c FROM scripts WHERE created_at LIKE ? AND visual_style = 'deep_dive_long'",
                (f"{date_str}%",),
            )
            today_long_count = int(today_long_row["c"]) if today_long_row else 0
            last_long_ts = sqlite_store.get_setting("LAST_AUTO_LONG_TS", "")
            due_long = True
            if last_long_ts:
                try:
                    elapsed_lh = (datetime.now(UTC) - datetime.fromisoformat(last_long_ts)).total_seconds() / 3600.0
                    due_long = elapsed_lh >= long_interval_h
                except Exception:
                    due_long = True
            has_pending_long = bool(
                sqlite_store.query_one(
                    "SELECT id FROM jobs WHERE job_type = 'auto_produce_viral' AND status IN ('queued', 'running') AND payload_json LIKE '%deep_dive_long%'"
                )
            )
            if due_long and not has_pending_long and today_long_count < long_target:
                sqlite_store.set_setting("LAST_AUTO_LONG_TS", datetime.now(UTC).isoformat(), is_secret=False)
                sqlite_store.create_job(
                    "auto_produce_viral",
                    {
                        "language": get_runtime_setting("DEFAULT_LANGUAGE", settings.default_language) or "bn",
                        "genre": "tutorial",
                        "category": normalize_category_key(
                            get_runtime_setting("DEFAULT_CONTENT_CATEGORY", settings.default_content_category)
                        ),
                        "visual_style": "deep_dive_long",
                        "scene_count": 10,
                        "video_realism_tier": get_runtime_setting("VIDEO_REALISM_TIER", settings.video_realism_tier),
                        "auto_render": True,
                    },
                    dedupe_key=f"auto_long:{last_long_ts or 'bootstrap'}",
                )

    async def _loop(self) -> None:
        """Serial track: heavy jobs (renders, TTS, visuals, ingests) run one-at-a-time."""
        while not self._stop_event.is_set():
            job = sqlite_store.claim_next_job(
                tuple(t for t in _ALL_JOB_TYPES if t not in self.LIGHT_JOB_TYPES)
            )
            if job:
                job_events.notify()
                await asyncio.to_thread(self._execute_job, job)
            else:
                await asyncio.sleep(1.2)

    async def _light_loop(self) -> None:
        """Concurrent track: light jobs (publish/autopilot/scrape/QC) run in a small pool."""
        while not self._stop_event.is_set():
            job = sqlite_store.claim_next_job(self.LIGHT_JOB_TYPES)
            if job:
                job_events.notify()
                await asyncio.to_thread(self._execute_job, job)
            else:
                await asyncio.sleep(0.8)

    def _execute_render_stage(
        self,
        job_id: int,
        script_id: int,
        payload: dict[str, Any],
        voice_start: int = 16,
    ) -> dict[str, Any]:
        only_missing = not bool(payload.get("regenerate_voices", False))
        voice_span = max(8, 40 - voice_start)
        sqlite_store.set_job_progress(
            job_id, voice_start, f"Synthesizing human voice (Script #{script_id})"
        )
        synthesize_script_audio(
            script_id,
            tts_provider=payload.get("tts_provider"),
            voice_override=payload.get("voice"),
            only_missing=only_missing,
            progress_cb=lambda done, total, lbl: sqlite_store.set_job_progress(
                job_id, voice_start + int((done / max(1, total)) * voice_span), lbl
            ),
            voice_realism_tier=payload.get("voice_realism_tier"),
        )
        try:
            job_resilience.save_checkpoint(job_id, "tts_ready", {"script_id": script_id})
        except Exception:
            pass
        # Agent 3: Voice & Audio QA Verifier (DSP + STT word-match + single-scene repair)
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                from agent.voice_qa_agent import verify_and_repair_script_audio

                s_row = sqlite_store.query_one("SELECT language FROM scripts WHERE id = ?", (script_id,))
                v_verdicts = verify_and_repair_script_audio(
                    script_id,
                    language=str((s_row or {}).get("language") or "bn"),
                    tts_provider=payload.get("tts_provider"),
                    voice_override=payload.get("voice"),
                    voice_realism_tier=payload.get("voice_realism_tier"),
                    job_id=job_id,
                )
                v_ok = sum(1 for v in v_verdicts if v.passed)
                v_rep = sum(1 for v in v_verdicts if v.repaired)
                if v_verdicts:
                    sqlite_store.append_job_log(
                        job_id,
                        f"Voice QA Agent: {v_ok}/{len(v_verdicts)} passed ({v_rep} repaired)",
                    )
            except Exception as exc:
                sqlite_store.append_job_log(job_id, f"Voice QA skipped: {exc}")
        # Evict local 4.2 GB Ollama model before launching Playwright Chromium + FFmpeg on 8 GB M1
        try:
            from core.ai_router import ai_router as _ar

            _ar.unload_ollama(force=True)
        except Exception:
            pass
        sqlite_store.set_job_progress(
            job_id,
            42,
            f"Rendering dynamic visuals & cover poster (#{script_id})",
            f"TTS audio ready for all scenes of script #{script_id}",
        )
        scenes = sqlite_store.query_all(
            "SELECT visual_path FROM scenes WHERE script_id = ?", (script_id,)
        )
        need_visuals = bool(payload.get("regenerate_visuals", True)) or any(
            not s.get("visual_path") for s in scenes
        )
        if need_visuals:
            realism_tier = payload.get("video_realism_tier")
            render_scene_visuals(
                script_id,
                progress_cb=lambda done, total, lbl: sqlite_store.set_job_progress(
                    job_id, 42 + int((done / max(1, total)) * 30), lbl
                ),
                video_realism_tier=realism_tier,
            )
            try:
                job_resilience.save_checkpoint(job_id, "visuals_ready", {"script_id": script_id})
            except Exception:
                pass
            sqlite_store.append_job_log(
                job_id,
                f"Playwright + Real Stock visuals rendered for script #{script_id} (tier={realism_tier or 'default'})",
            )
            # Agent 5: Visual, Stock & VFX VQA (brightness/motion/leak + Vision VQA)
            if not os.environ.get("PYTEST_CURRENT_TEST"):
                try:
                    from agent.visual_qa_agent import verify_script_visuals

                    vis_verdicts = verify_script_visuals(script_id, job_id=job_id)
                    vis_ok = sum(1 for v in vis_verdicts if v.passed)
                    vis_rep = sum(1 for v in vis_verdicts if v.repaired)
                    if vis_verdicts:
                        sqlite_store.append_job_log(
                            job_id,
                            f"Visual VQA Agent: {vis_ok}/{len(vis_verdicts)} scenes passed ({vis_rep} auto-repaired)",
                        )
                except Exception as exc:
                    sqlite_store.append_job_log(job_id, f"Visual VQA skipped: {exc}")
        quality = str(payload.get("quality") or "high")
        sqlite_store.set_job_progress(job_id, 74, f"Assembling VideoToolbox ({quality}) clips")
        r_res = render_script_video(
            script_id,
            font_scale=float(payload.get("font_scale", 1.0)),
            margin_v=int(payload.get("margin_v", 380)),
            use_mlx_whisper=bool(payload.get("use_mlx_whisper", False)),
            quality=quality,  # type: ignore[arg-type]
            burn_captions=payload.get("burn_captions"),
            progress_cb=lambda pct, lbl: sqlite_store.set_job_progress(job_id, pct, lbl),
        )
        try:
            job_resilience.save_checkpoint(
                job_id,
                "render_created",
                {"script_id": script_id, "render_id": int(r_res["render_id"])},
            )
        except Exception:
            pass
        # Agent 6: Mix & Caption Gate (LUFS/peak/conjunct hygiene)
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                from pathlib import Path as _Path

                from agent.verifier_council import verify_render_mix

                mv = verify_render_mix(
                    _Path(str(r_res.get("final_mp4") or "")),
                    _Path(str(r_res.get("captions_ass_path") or "")) if r_res.get("captions_ass_path") else None,
                    script_id=script_id,
                    render_id=int(r_res["render_id"]),
                    job_id=job_id,
                )
                sqlite_store.append_job_log(
                    job_id,
                    f"Mix & Caption Gate: {mv.score}/100 ({'passed' if mv.passed else 'warning'})",
                )
            except Exception as exc:
                sqlite_store.append_job_log(job_id, f"Mix gate skipped: {exc}")
        sqlite_store.set_job_progress(
            job_id,
            94,
            "Running Gemini QC & pHash Guard",
            f"FFmpeg VideoToolbox ({quality}) render #{r_res['render_id']} complete",
        )
        qc_res = run_qc_for_render(int(r_res["render_id"]))
        try:
            job_resilience.save_checkpoint(
                job_id,
                "qc_completed",
                {"script_id": script_id, "render_id": int(r_res["render_id"])},
            )
        except Exception:
            pass
        # Agent 7: Executive Producer QC ledger record + Daily Resource Bank Harvester
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                from agent.resource_harvester import harvest_resources_from_script
                from agent.verifier_council import record_executive_qc_verdict

                record_executive_qc_verdict(
                    render_id=int(r_res["render_id"]),
                    script_id=script_id,
                    qc_res=qc_res,
                    job_id=job_id,
                )
                h_res = harvest_resources_from_script(script_id)
                if h_res.get("added"):
                    sqlite_store.append_job_log(
                        job_id,
                        f"Resource Bank updated (+{h_res['added']} ideas -> docs/DAILY_RESOURCE_BANK.md)",
                    )
                from engine.vfx_assets import cleanup_stale_media_cache

                c_res = cleanup_stale_media_cache()
                if c_res.get("dirs_removed") or c_res.get("files_removed"):
                    mb = round(c_res["bytes_freed"] / (1024 * 1024), 1)
                    sqlite_store.append_job_log(
                        job_id,
                        f"Auto cache cleanup: removed {c_res['dirs_removed']} old stock dir(s), {c_res['files_removed']} temp icon(s) ({mb} MB freed)",
                    )
            except Exception:
                pass
        sqlite_store.set_job_progress(
            job_id,
            99,
            f"QC {qc_res['status']} ({qc_res['qc_score']}) • Render #{r_res['render_id']}",
            f"QC finished: {qc_res['status']} ({qc_res['qc_score']})",
        )
        self._maybe_auto_publish_after_qc(job_id, int(r_res["render_id"]), qc_res)
        return {"render": r_res, "qc": qc_res}

    def _settle_scheduled_publish_failure(
        self, job_id: int, pub_id: int, attempt_count: int, error_message: str
    ) -> bool:
        """Requeue a transient scheduled-publish failure, or stop with a clear error.

        Returns True when the publication was returned to the scheduler for another
        attempt. Permanent errors (permissions, missing auth, missing files) are not
        retried blindly; they surface as failed with an actionable error message.
        """
        clean_error = (error_message or "Unknown publishing failure").strip()[:500]
        retryable = (
            is_transient_publish_error(clean_error)
            and attempt_count < SCHEDULED_PUBLISH_MAX_ATTEMPTS
        )
        if retryable:
            delay = scheduled_publish_retry_delay_seconds(attempt_count)
            next_at = (datetime.now(UTC) + timedelta(seconds=delay)).isoformat()
            sqlite_store.execute(
                "UPDATE publications SET status = 'scheduled', scheduled_for = ?, "
                "error_message = ?, claimed_at = '' WHERE id = ? AND status = 'queued'",
                (next_at, clean_error, pub_id),
            )
            sqlite_store.append_job_log(
                job_id,
                f"Scheduled publication #{pub_id} transient failure "
                f"(attempt {attempt_count}/{SCHEDULED_PUBLISH_MAX_ATTEMPTS}): "
                f"{clean_error[:200]} — auto-retry at {next_at}",
            )
            return True

        exhausted = (
            is_transient_publish_error(clean_error)
            and attempt_count >= SCHEDULED_PUBLISH_MAX_ATTEMPTS
        )
        sqlite_store.execute(
            "UPDATE publications SET status = 'failed', error_message = ?, claimed_at = '' "
            "WHERE id = ? AND status = 'queued'",
            (clean_error, pub_id),
        )
        reason = "retry budget exhausted" if exhausted else "non-transient error"
        sqlite_store.append_job_log(
            job_id,
            f"Scheduled publication #{pub_id} failed ({reason}): {clean_error[:240]}",
        )
        try:
            from core.alerting import notify_publish_failure

            notify_publish_failure(
                publication_id=pub_id,
                attempts=attempt_count,
                error=clean_error,
                max_attempts=SCHEDULED_PUBLISH_MAX_ATTEMPTS,
            )
        except Exception:
            logger.exception("Publish failure alert failed for publication %s", pub_id)
        return False

    def _execute_scheduled_publish(self, job_id: int, payload: dict[str, Any]) -> None:
        """Publish a claimed scheduled row without losing its history on failure."""
        pub_id = int(payload["publication_id"])
        row = sqlite_store.query_one("SELECT * FROM publications WHERE id = ?", (pub_id,))
        if not row:
            sqlite_store.append_job_log(
                job_id, f"Scheduled publication #{pub_id} no longer exists — skipped."
            )
            return
        if str(row.get("status")) != "queued":
            sqlite_store.append_job_log(
                job_id,
                f"Scheduled publication #{pub_id} is already '{row.get('status')}' — duplicate execution skipped.",
            )
            return

        attempt_count = int(row.get("attempt_count") or 1)
        dest_id = row.get("destination_id")
        mode = "live" if row.get("mode") == "live" else "sandbox"
        sqlite_store.set_job_progress(
            job_id,
            10,
            f"Preparing scheduled {row['platform']} post "
            f"(attempt {attempt_count}/{SCHEDULED_PUBLISH_MAX_ATTEMPTS})",
        )
        try:
            res = publish_render(
                render_id=int(row["render_id"]),
                platforms=[row["platform"]],
                destination_ids=[int(dest_id)] if dest_id else None,
                mode=mode,
                spin_captions=True,
                create_group_shares=True,
                auto_cleanup=False,
                progress_cb=lambda pct, lbl: sqlite_store.set_job_progress(job_id, pct, lbl),
            )
        except Exception as exc:
            self._settle_scheduled_publish_failure(job_id, pub_id, attempt_count, str(exc))
            raise

        results = res if isinstance(res, list) else []
        failures = [
            x for x in results if x.get("status") in {"failed", "skipped_quota"}
        ]
        successes = [
            x for x in results if x.get("status") not in {"failed", "skipped_quota"}
        ]
        if not results:
            error_text = "Publishing returned no destination result."
            self._settle_scheduled_publish_failure(job_id, pub_id, attempt_count, error_text)
            raise RuntimeError(error_text)

        if successes:
            # Remove the scheduling placeholder only after a result was recorded.
            sqlite_store.execute(
                "DELETE FROM publications WHERE id = ? AND status = 'queued'", (pub_id,)
            )
            sqlite_store.append_job_log(
                job_id,
                f"Scheduled publish complete: {json.dumps(successes, ensure_ascii=False)}",
            )
            render = sqlite_store.query_one(
                "SELECT script_id FROM renders WHERE id = ?", (int(row["render_id"]),)
            )
            if mode == "live" and render:
                try:
                    if _cleanup_render_if_complete(int(row["render_id"]), int(render["script_id"])):
                        sqlite_store.append_job_log(
                            job_id, "All targets complete — auto cleanup removed heavy media."
                        )
                except Exception:
                    logger.exception("Post-publish cleanup failed for render %s", row["render_id"])
            top_url = next(
                (str(x.get("url") or "") for x in successes if str(x.get("url") or "").startswith("http")),
                "",
            )
            sqlite_store.set_job_progress(
                job_id,
                100,
                f"Scheduled post published ({len(successes)} target(s))"
                + (f" • {top_url}" if top_url else ""),
            )

        if failures:
            error_summary = " | ".join(
                f"{x.get('destination_name') or x.get('platform')}: "
                f"{x.get('error') or x.get('status')}"
                for x in failures
            )[:500]
            if not successes:
                self._settle_scheduled_publish_failure(
                    job_id, pub_id, attempt_count, error_summary
                )
                # The publisher records a failed attempt row of its own. Keep only the
                # scheduling placeholder (now scheduled or failed) so the dashboard
                # shows one clear retryable item rather than duplicate failures.
                for item in failures:
                    failed_pub_id = int(item.get("publication_id") or 0)
                    if failed_pub_id and failed_pub_id != pub_id:
                        sqlite_store.execute(
                            "DELETE FROM publications WHERE id = ? AND render_id = ? "
                            "AND status IN ('failed', 'skipped_quota')",
                            (failed_pub_id, int(row["render_id"])),
                        )
            raise RuntimeError(error_summary[:240])

    def _execute_job(self, job: dict[str, Any]) -> None:
        job_id = int(job["id"])
        jtype = str(job["job_type"])
        payload = json.loads(job.get("payload_json") or "{}")
        _stop_beat = threading.Event()

        def _heartbeat_loop() -> None:
            interval = _job_heartbeat_interval_seconds()
            while not _stop_beat.wait(interval):
                try:
                    job_resilience.heartbeat(job_id)
                except Exception:
                    pass

        _beat_t = threading.Thread(target=_heartbeat_loop, daemon=True, name=f"hb-{job_id}")
        _beat_t.start()
        # Resume: a checkpointed job that already finished its work completes
        # immediately instead of re-running side effects.
        done_early = self._resume_done_stage_mark(job_id, jtype)
        start_now = utcnow_iso()
        sqlite_store.execute(
            """
            UPDATE jobs
            SET status = 'running', attempts = attempts + 1, progress_pct = 5,
                stage_label = ?, started_at = ?, finished_at = '', updated_at = ?
            WHERE id = ?
            """,
            (f"Starting {jtype.replace('_', ' ')}", start_now, start_now, job_id),
        )
        job_events.notify()
        sqlite_store.append_job_log(job_id, f"Started {jtype}: {json.dumps(payload)}")
        if done_early:
            sqlite_store.append_job_log(
                job_id, f"Resumed: work already completed at '{done_early}' - marking finished."
            )
            sqlite_store.set_job_progress(job_id, 100, "Completed (already finished before restart)")
            sqlite_store.execute(
                "UPDATE jobs SET status = 'completed', finished_at = ?, updated_at = ? WHERE id = ?",
                (utcnow_iso(), utcnow_iso(), job_id),
            )
            job_events.notify()
            _stop_beat.set()
            _beat_t.join(timeout=2.0)
            return

        try:
            if jtype == "scrape_and_rank":
                sqlite_store.set_job_progress(job_id, 15, "Starting Google Trends & News sync")
                s_res = run_all_scrapers(
                    include_youtube=bool(payload.get("include_youtube", True)),
                    progress_cb=lambda pct, lbl: sqlite_store.set_job_progress(job_id, pct, lbl),
                )
                sqlite_store.set_job_progress(job_id, 66, "Ranking candidates with AI", f"Scraped: {json.dumps(s_res)}")
                r_res = rank_pending_topics(limit=int(payload.get("limit", 45)))
                sqlite_store.set_job_progress(job_id, 96, f"Ranked {len(r_res)} topics", f"Ranked {len(r_res)} topics")

            elif jtype in {"generate_script", "auto_produce_viral"}:
                resume_script_id = self._checkpointed_script_id(job_id, jtype)
                if resume_script_id:
                    scene_row = sqlite_store.query_one(
                        "SELECT COUNT(*) AS c FROM scenes WHERE script_id = ?", (resume_script_id,)
                    )
                    res = {
                        "script_id": resume_script_id,
                        "provider": "resumed",
                        "scene_count": int((scene_row or {}).get("c") or 0),
                    }
                    sqlite_store.append_job_log(
                        job_id, f"Resumed: continuing existing script #{resume_script_id}"
                    )
                    sqlite_store.set_job_progress(
                        job_id, 10, f"Resuming script #{resume_script_id} render"
                    )
                    if payload.get("auto_render", True):
                        self._execute_render_stage(
                            job_id, resume_script_id, payload, voice_start=16
                        )
                    else:
                        sqlite_store.set_job_progress(job_id, 98, f"Script #{resume_script_id} ready (resumed, no render)")
                    sqlite_store.set_job_progress(job_id, 100, f"Resumed script #{resume_script_id} finished")
                    sqlite_store.execute(
                        "UPDATE jobs SET status = 'completed', finished_at = ?, updated_at = ? WHERE id = ?",
                        (utcnow_iso(), utcnow_iso(), job_id),
                    )
                    job_events.notify()
                    return
                active_cat = normalize_category_key(
                    payload.get("category")
                    or get_runtime_setting("DEFAULT_CONTENT_CATEGORY", settings.default_content_category)
                )
                if active_cat != "all":
                    eligible_row = sqlite_store.query_one(
                        "SELECT COUNT(*) AS c FROM topics WHERE status IN ('ranked', 'new') AND category = ? AND (viral_score - copyright_risk) >= 60",
                        (active_cat,),
                    )
                else:
                    eligible_row = sqlite_store.query_one(
                        "SELECT COUNT(*) AS c FROM topics WHERE status IN ('ranked', 'new') AND (viral_score - copyright_risk) >= 60"
                    )
                eligible_count = int((eligible_row or {"c": 0})["c"])
                # Skip redundant synchronous 23-feed scrape when trends were already synced within 90m
                # AND this category has >= 5 ready topics (saves 1-3 min per reel click!).
                from datetime import UTC, datetime

                sync_fresh = False
                last_sync_s = str(get_runtime_setting("TRENDS_LAST_SYNC_AT", "") or "").strip()
                if last_sync_s:
                    try:
                        age_min = (datetime.now(UTC) - datetime.fromisoformat(last_sync_s.replace("Z", "+00:00"))).total_seconds() / 60.0
                        sync_fresh = age_min < 90.0
                    except Exception:
                        sync_fresh = False
                needs_scrape_now = (not sync_fresh) or (eligible_count < 5)
                wants_scrape = (jtype == "auto_produce_viral" and needs_scrape_now) or (
                    payload.get("topic_id") is None
                    and ((payload.get("auto_scrape") is True and needs_scrape_now) or eligible_count < 2)
                )
                if wants_scrape:
                    sqlite_store.set_job_progress(job_id, 3, "Fetching latest Google Trends & viral news")
                    run_all_scrapers(include_youtube=False)
                    sqlite_store.set_job_progress(job_id, 6, "Ranking top viral topics with AI")
                    rank_pending_topics(limit=30)
                elif eligible_count < 5:
                    rank_pending_topics(limit=20)
                sqlite_store.set_job_progress(job_id, 10, f"Enriching {active_cat} news specs & generating 40-80s storyboard")
                res = generate_script_for_topic(
                    topic_id=payload.get("topic_id"),
                    language=payload.get("language", "bn"),
                    genre=payload.get("genre", "tech"),
                    scene_count=payload.get("scene_count"),
                    visual_style=payload.get("visual_style"),
                    category=active_cat,
                )
                try:
                    job_resilience.save_checkpoint(
                        job_id, "script_generated", {"script_id": int(res["script_id"])}
                    )
                except Exception:
                    pass
                sqlite_store.set_job_progress(
                    job_id,
                    15 if payload.get("auto_render", True) else 98,
                    f"Script #{res['script_id']} ready ({res.get('scene_count', '?')} scenes)",
                    f"Generated script #{res['script_id']} via {res['provider']}",
                )
                if payload.get("auto_render", True):
                    if res.get("provider") == "fallback_template":
                        raise RuntimeError(
                            f"AI script generation returned fallback boilerplate for script #{res['script_id']} — auto-render & publish skipped to protect quality."
                        )
                    self._execute_render_stage(
                        job_id, int(res["script_id"]), payload, voice_start=16
                    )

            elif jtype == "generate_custom":
                resume_script_id = self._checkpointed_script_id(job_id, jtype)
                if resume_script_id:
                    scene_row = sqlite_store.query_one(
                        "SELECT COUNT(*) AS c FROM scenes WHERE script_id = ?", (resume_script_id,)
                    )
                    res = {
                        "script_id": resume_script_id,
                        "provider": "resumed",
                        "scene_count": int((scene_row or {}).get("c") or 0),
                    }
                    sqlite_store.append_job_log(
                        job_id, f"Resumed: continuing existing script #{resume_script_id}"
                    )
                    sqlite_store.set_job_progress(
                        job_id, 8, f"Resuming script #{resume_script_id} render"
                    )
                    if payload.get("auto_render", True):
                        self._execute_render_stage(
                            job_id, resume_script_id, payload, voice_start=16
                        )
                    else:
                        sqlite_store.set_job_progress(job_id, 98, f"Script #{resume_script_id} ready (resumed, no render)")
                    sqlite_store.set_job_progress(job_id, 100, f"Resumed script #{resume_script_id} finished")
                    sqlite_store.execute(
                        "UPDATE jobs SET status = 'completed', finished_at = ?, updated_at = ? WHERE id = ?",
                        (utcnow_iso(), utcnow_iso(), job_id),
                    )
                    job_events.notify()
                    return
                sc_raw = payload.get("scene_count")
                ai_eng = str(payload.get("ai_engine") or "auto")
                sqlite_store.set_job_progress(
                    job_id, 8, f"Crafting AI storyboard ({ai_eng})"
                )
                res = generate_custom_script(
                    title=payload["title"],
                    details=payload.get("details", ""),
                    genre=payload.get("genre", "story"),
                    language=payload.get("language", "bn"),
                    scene_count=int(sc_raw) if sc_raw else None,
                    input_mode=payload.get("input_mode", "brief"),
                    ai_engine=ai_eng,  # type: ignore[arg-type]
                    visual_style=payload.get("visual_style"),
                )
                try:
                    job_resilience.save_checkpoint(
                        job_id, "script_generated", {"script_id": int(res["script_id"])}
                    )
                except Exception:
                    pass
                sqlite_store.set_job_progress(
                    job_id,
                    15 if payload.get("auto_render", True) else 98,
                    f"Custom {res['genre']} script #{res['script_id']} ready ({res['provider']})",
                    f"Generated custom {res['genre']} script #{res['script_id']} via {res['provider']}",
                )
                if payload.get("auto_render", True):
                    if res.get("provider") == "fallback_template":
                        raise RuntimeError(
                            f"AI script generation returned fallback boilerplate for script #{res['script_id']} — auto-render & publish skipped to protect quality."
                        )
                    self._execute_render_stage(
                        job_id, int(res["script_id"]), payload, voice_start=16
                    )

            elif jtype == "render_script":
                script_id = int(payload["script_id"])
                self._execute_render_stage(job_id, script_id, payload, voice_start=10)

            elif jtype == "fix_failed_scenes":
                render_id = int(payload["render_id"])
                r_row = sqlite_store.query_one("SELECT * FROM renders WHERE id = ?", (render_id,))
                if not r_row:
                    raise ValueError(f"Render #{render_id} not found")
                script_id = int(r_row["script_id"])
                s_row = sqlite_store.query_one("SELECT language FROM scripts WHERE id = ?", (script_id,))
                lang = str((s_row or {}).get("language") or "bn")
                fail_vis = set(int(x) for x in (payload.get("failing_visual_scenes") or []))
                fail_voi = set(int(x) for x in (payload.get("failing_voice_scenes") or []))
                sqlite_store.set_job_progress(job_id, 18, f"Repairing {len(fail_vis) + len(fail_voi)} failing scene(s)")
                if fail_voi:
                    from agent.voice_qa_agent import verify_and_repair_script_audio

                    verify_and_repair_script_audio(script_id, language=lang, job_id=job_id, max_retries=2)
                if fail_vis:
                    from agent.visual_qa_agent import verify_and_repair_script_visuals

                    vv = verify_and_repair_script_visuals(
                        script_id,
                        job_id=job_id,
                        max_retries=2,
                        only_scene_orders=fail_vis,
                    )
                    sqlite_store.append_job_log(
                        job_id,
                        f"Repaired {sum(1 for v in vv if v.repaired)}/{len(vv)} visual scene(s): {sorted(fail_vis)}",
                    )
                sqlite_store.set_job_progress(job_id, 62, f"Re-rendering MP4 for Script #{script_id}")
                new_r = render_script_video(
                    script_id,
                    use_mlx_whisper=False,
                    quality="high",
                    progress_cb=lambda pct, lbl: sqlite_store.set_job_progress(
                        job_id, 62 + int((pct / 100.0) * 28), lbl
                    ),
                )
                from pathlib import Path as _Path

                from agent.verifier_council import record_executive_qc_verdict, verify_render_mix

                verify_render_mix(
                    _Path(str(new_r.get("final_mp4") or "")),
                    _Path(str(new_r.get("captions_ass_path") or "")) if new_r.get("captions_ass_path") else None,
                    script_id=script_id,
                    render_id=int(new_r["render_id"]),
                    job_id=job_id,
                )
                qc_res = run_qc_for_render(int(new_r["render_id"]))
                record_executive_qc_verdict(
                    render_id=int(new_r["render_id"]),
                    script_id=script_id,
                    qc_res=qc_res,
                    job_id=job_id,
                )
                sqlite_store.set_job_progress(
                    job_id,
                    99,
                    f"Fixed failed scenes • Render #{new_r['render_id']} ({qc_res['qc_score']})",
                    f"Completed selective scene repair -> Render #{new_r['render_id']}",
                )

            elif jtype == "auto_perfect_script":
                script_id = int(payload["script_id"])
                sqlite_store.set_job_progress(job_id, 12, "Polishing script pacing & flow")
                perf = ai_auto_perfect_script(script_id)
                sqlite_store.set_job_progress(
                    job_id,
                    25,
                    f"AI Auto-Perfect updated {perf['scene_count']} scenes",
                    f"AI Auto-Perfect updated {perf['scene_count']} scenes (upgraded={perf['upgraded']})",
                )
                if payload.get("regenerate_voices", True):
                    synthesize_script_audio(
                        script_id,
                        tts_provider=payload.get("tts_provider"),
                        voice_override=payload.get("voice"),
                        only_missing=False,
                        progress_cb=lambda done, total, lbl: sqlite_store.set_job_progress(
                            job_id, 26 + int((done / max(1, total)) * 20), lbl
                        ),
                    )
                    sqlite_store.append_job_log(job_id, "Synthesized fresh human voices for all scenes")
                if payload.get("auto_render", True):
                    render_scene_visuals(
                        script_id,
                        progress_cb=lambda done, total, lbl: sqlite_store.set_job_progress(
                            job_id, 48 + int((done / max(1, total)) * 24), lbl
                        ),
                    )
                    quality = str(payload.get("quality") or "ultra")
                    r_res = render_script_video(
                        script_id,
                        quality=quality,  # type: ignore[arg-type]
                        progress_cb=lambda pct, lbl: sqlite_store.set_job_progress(job_id, pct, lbl),
                    )
                    sqlite_store.set_job_progress(
                        job_id, 94, "Running Gemini QC & pHash Guard", f"Upgraded {quality} render #{r_res['render_id']} complete"
                    )
                    qc_res = run_qc_for_render(int(r_res["render_id"]))
                    sqlite_store.set_job_progress(
                        job_id, 99, f"QC {qc_res['status']} ({qc_res['qc_score']})", f"QC finished: {qc_res['status']} ({qc_res['qc_score']})"
                    )
                    self._maybe_auto_publish_after_qc(job_id, int(r_res["render_id"]), qc_res)

            elif jtype == "run_qc":
                qc_res = run_qc_for_render(int(payload["render_id"]))
                sqlite_store.append_job_log(job_id, f"QC result: {json.dumps(qc_res)}")

            elif jtype == "fix_rerender":
                render = sqlite_store.query_one("SELECT * FROM renders WHERE id = ?", (int(payload["render_id"]),))
                if not render:
                    raise ValueError("Render not found")
                fix_sh = render.get("fix_script_path")
                if fix_sh and fix_sh.endswith(".sh"):
                    subprocess.run(["bash", fix_sh], check=True)
                    sqlite_store.append_job_log(job_id, f"Executed fix script: {fix_sh}")
                else:
                    r_res = render_script_video(int(render["script_id"]), font_scale=0.90, margin_v=405)
                    qc_res = run_qc_for_render(int(r_res["render_id"]))
                    sqlite_store.append_job_log(job_id, f"Re-rendered script #{render['script_id']}")
                    self._maybe_auto_publish_after_qc(job_id, int(r_res["render_id"]), qc_res)

            elif jtype == "publish_due":
                self._execute_scheduled_publish(job_id, payload)

            elif jtype == "publish_reel":
                res = publish_render(
                    render_id=int(payload["render_id"]),
                    platforms=payload.get("platforms") or None,
                    destination_ids=payload.get("destination_ids") or None,
                    mode=payload.get("mode"),
                    scheduled_for=payload.get("scheduled_for"),
                    title_override=payload.get("title_override"),
                    description_override=payload.get("description_override"),
                    first_comment=payload.get("first_comment"),
                    spin_captions=bool(payload.get("spin_captions", True)),
                    create_group_shares=bool(payload.get("create_group_shares", True)),
                    progress_cb=lambda pct, lbl: sqlite_store.set_job_progress(job_id, pct, lbl),
                )
                ok_items = [x for x in res if x.get("status") not in {"failed", "skipped_quota"}]
                fail_items = [x for x in res if x.get("status") in {"failed", "skipped_quota"}]
                for item in ok_items:
                    sqlite_store.append_job_log(
                        job_id,
                        f"Published -> {item.get('destination_name') or item.get('platform')}: {item.get('url') or item.get('status')}",
                    )
                for item in fail_items:
                    sqlite_store.append_job_log(
                        job_id,
                        f"ERROR [{item.get('destination_name') or item.get('platform')}]: {item.get('error') or item.get('status')}",
                    )
                if not ok_items and fail_items:
                    err_summary = " | ".join(
                        f"{x.get('destination_name') or x.get('platform')}: {x.get('error') or x.get('status')}"
                        for x in fail_items
                    )
                    raise RuntimeError(err_summary[:240])
                top_url = next((str(x.get("url") or "") for x in ok_items if str(x.get("url") or "").startswith("http")), "")
                sqlite_store.set_job_progress(
                    job_id,
                    100,
                    f"Published to {len(ok_items)} target(s)" + (f" • {top_url}" if top_url else ""),
                )

            elif jtype == "ingest_video_link":
                ingest = ingest_video_link(
                    url=str(payload["url"]),
                    use_mlx_whisper=bool(payload.get("use_mlx_whisper", False)),
                    ingest_id=payload.get("ingest_id"),
                )
                sqlite_store.append_job_log(
                    job_id, f"Ingested {ingest['platform']} video #{ingest['id']}: {ingest['title']}"
                )
                analyzed = analyze_ingest_for_viral_hooks(
                    ingest_id=int(ingest["id"]),
                    product_id=payload.get("product_id"),
                )
                moments = json.loads(analyzed.get("viral_moments_json") or "[]")
                sqlite_store.append_job_log(
                    job_id, f"Extracted {len(moments)} viral hook moment(s) for ingest #{ingest['id']}"
                )

            elif jtype == "ingest_uploaded_video":
                from pathlib import Path as _Path

                ingest = ingest_local_video_file(
                    video_path=_Path(str(payload["video_path"])),
                    title=str(payload.get("title") or ""),
                    use_mlx_whisper=bool(payload.get("use_mlx_whisper", False)),
                    ingest_id=payload.get("ingest_id"),
                )
                sqlite_store.append_job_log(
                    job_id, f"Ingested uploaded video #{ingest['id']}: {ingest['title']}"
                )
                analyzed = analyze_ingest_for_viral_hooks(
                    ingest_id=int(ingest["id"]),
                    product_id=payload.get("product_id"),
                )
                moments = json.loads(analyzed.get("viral_moments_json") or "[]")
                sqlite_store.append_job_log(
                    job_id, f"Extracted {len(moments)} viral hook moment(s) for upload #{ingest['id']}"
                )

            elif jtype == "generate_from_ingest":
                scripts_created = generate_scripts_from_ingest(
                    ingest_id=int(payload["ingest_id"]),
                    mode=payload.get("mode", "pro_video_edit"),
                    hook_framework=payload.get("hook_framework", "auto"),
                    framing_mode=payload.get("framing_mode", "auto_fill"),
                    audio_mix_mode=payload.get("audio_mix_mode", "source_original"),
                    product_id=payload.get("product_id"),
                    language=payload.get("language", "bn"),
                    generate_ab_variants=int(payload.get("generate_ab_variants", 1)),
                    moment_index=int(payload.get("moment_index", 0)),
                    scene_count=int(payload.get("scene_count", 4)),
                    use_gemini_omni=bool(payload.get("use_gemini_omni", False)),
                    trim_silence=bool(payload.get("trim_silence", True)),
                    enhance_quality=bool(payload.get("enhance_quality", True)),
                    pace_speed=float(payload.get("pace_speed", 1.04)),
                    include_cta_outro=bool(payload.get("include_cta_outro", True)),
                    burn_captions=payload.get("burn_captions"),
                )
                sqlite_store.append_job_log(
                    job_id,
                    f"Created {len(scripts_created)} viral hook script(s): {[s['script_id'] for s in scripts_created]}",
                )
                if payload.get("auto_render", True):
                    for s_item in scripts_created:
                        sqlite_store.create_job(
                            "render_script",
                            {
                                "script_id": s_item["script_id"],
                                "tts_provider": payload.get("tts_provider"),
                                "voice": payload.get("voice"),
                                "burn_captions": payload.get("burn_captions"),
                                "use_mlx_whisper": bool(
                                    payload.get("audio_mix_mode", "source_original") == "source_original"
                                ),
                            },
                        )

            elif jtype == "autopilot_run":
                res = run_autopilot_rule(int(payload["rule_id"]))
                sqlite_store.append_job_log(job_id, f"Autopilot run result: {json.dumps(res)}")

            end_now = utcnow_iso()
            sqlite_store.execute(
                "UPDATE jobs SET status = 'completed', progress_pct = 100, stage_label = CASE WHEN stage_label = '' THEN 'Completed' ELSE stage_label END, finished_at = ?, updated_at = ? WHERE id = ?",
                (end_now, end_now, job_id),
            )
            job_events.notify()
        except Exception as exc:
            end_now = utcnow_iso()
            sqlite_store.append_job_log(job_id, f"ERROR: {exc}")
            sqlite_store.execute(
                "UPDATE jobs SET status = 'failed', stage_label = ?, finished_at = ?, updated_at = ? WHERE id = ?",
                (f"Failed: {str(exc)[:110]}", end_now, end_now, job_id),
            )
            job_events.notify()
        finally:
            _stop_beat.set()
            try:
                _beat_t.join(timeout=2.0)
            except Exception:
                pass

    def _resume_done_stage_mark(self, job_id: int, jtype: str) -> str | None:
        """Return the checkpoint stage if this resumable job already finished."""
        if jtype not in RESUMABLE_JOB_TYPES:
            return None
        try:
            checkpoint = job_resilience.load_checkpoint(job_id)
        except Exception:
            return None
        if not checkpoint:
            return None
        stage = str(checkpoint.get("stage") or "")
        if stage in {"render_created", "qc_completed"}:
            return stage
        return None

    def _checkpointed_script_id(self, job_id: int, jtype: str) -> int | None:
        """Return a script_id from the copied checkpoint when a resume can continue."""
        if jtype not in RESUMABLE_JOB_TYPES:
            return None
        try:
            checkpoint = job_resilience.load_checkpoint(job_id)
        except Exception:
            return None
        if not checkpoint:
            return None
        stage = str(checkpoint.get("stage") or "")
        if stage not in {"script_generated", "tts_ready", "visuals_ready"}:
            return None
        try:
            script_id = int(checkpoint.get("script_id") or 0)
        except (TypeError, ValueError):
            return None
        if script_id <= 0:
            return None
        row = sqlite_store.query_one("SELECT id FROM scripts WHERE id = ?", (script_id,))
        return script_id if row else None


worker = PipelineWorker()
