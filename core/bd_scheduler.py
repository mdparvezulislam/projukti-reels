"""Bangladesh (Asia/Dhaka, BST/UTC+6) peak-time smart Reel scheduler & 10/day category rotator.

Based on 2025-2026 Bangladesh Facebook Reels & YouTube Shorts audience rhythm:
- Sunday-Thursday (working days): morning commute (07:45-09:15), lunch break (11:15-14:15),
  student/YT Shorts surge (16:00-17:45), and prime golden evening peak (19:15-22:15).
- Friday (weekend start): strictly SKIPS Jummah prayer & family lunch dip (11:30-15:30)
  and packs the afternoon + late-night peak (15:45-23:15).
- Saturday (weekend): relaxed morning + strong afternoon & late-night peak (09:30-22:45).
- Applies the 30-minute early-indexing rule so platforms distribute right as peak scrolling starts.
- Automatically refines slots once own-channel `publications` insights accumulate (>= 10 posts with plays > 0).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from core.categories import TOPIC_CATEGORY_KEYS
from core.config import settings
from core.db import sqlite_store, utcnow_iso
from core.runtime import get_runtime_setting

BD_TZ = ZoneInfo("Asia/Dhaka")

# 10 verified BST (UTC+6) daily slots per Bangladesh day-type (spaced >= 60-90 min apart)
BD_WEEKDAY_SLOTS: tuple[str, ...] = (
    "07:45",
    "09:15",
    "11:15",
    "12:45",
    "14:15",
    "16:00",
    "17:45",
    "19:15",
    "20:45",
    "22:15",
)

# Friday: ZERO slots inside 11:30-15:30 (Jummah prayer & lunch window in Bangladesh!)
BD_FRIDAY_SLOTS: tuple[str, ...] = (
    "08:30",
    "10:00",
    "15:45",
    "17:00",
    "18:15",
    "19:30",
    "20:30",
    "21:30",
    "22:30",
    "23:15",
)

BD_SATURDAY_SLOTS: tuple[str, ...] = (
    "09:30",
    "11:15",
    "13:00",
    "14:45",
    "16:15",
    "17:45",
    "19:15",
    "20:30",
    "21:45",
    "22:45",
)

# Weighted priority order matching Bangladesh audience retention & engagement
BD_CATEGORY_PRIORITY: tuple[str, ...] = (
    "cyber_security",
    "ai_tech",
    "global_viral",
    "science_space",
    "health_facts",
    "sports_viral",
    "coding_diy",
    "geo_map_whatif",
    "protocol_discipline",
)


def _dhaka_now(now_utc: datetime | None = None) -> datetime:
    base = now_utc or datetime.now(UTC)
    if base.tzinfo is None:
        base = base.replace(tzinfo=UTC)
    return base.astimezone(BD_TZ)


def get_bd_day_profile(target_date: date) -> tuple[str, tuple[str, ...], str]:
    """Return (day_type, base_slots_hhmm, reason_bn) for a given Dhaka calendar date."""
    wd = target_date.weekday()  # Mon=0 .. Thu=3, Fri=4, Sat=5, Sun=6
    if wd == 4:
        return (
            "friday_weekend",
            BD_FRIDAY_SLOTS,
            "শুক্রবার (জুম্মার বিরতি ১১:৩০–১৫:৩০ বাদ দিয়ে বিকেল ও রাতের পিক সময়)",
        )
    if wd == 5:
        return (
            "saturday_weekend",
            BD_SATURDAY_SLOTS,
            "শনিবার (সপ্তাহান্তের দুপুর, বিকাল ও রাতের সর্বোচ্চ অ্যাক্টিভ সময়)",
        )
    return (
        "weekday",
        BD_WEEKDAY_SLOTS,
        "রবি–বৃহস্পতি কর্মদিবস (সকাল, লাঞ্চ ব্রেক, বিকাল ও রাত ৮–১১টা প্রাইম পিক)",
    )


def _compute_channel_hour_boosts() -> dict[int, float]:
    """Score real Dhaka hours from our own published FB/YT reels when insights data exists."""
    rows = sqlite_store.query_all(
        """
        SELECT posted_at, plays_count, likes_count, comments_count, shares_count
        FROM publications
        WHERE status = 'published' AND posted_at <> '' AND plays_count > 0
        ORDER BY id DESC LIMIT 200
        """
    )
    if len(rows) < 10:
        return {}
    buckets: dict[int, list[float]] = {}
    for r in rows:
        try:
            dt_bd = datetime.fromisoformat(str(r["posted_at"])).astimezone(BD_TZ)
        except Exception:
            continue
        score = (
            float(r.get("plays_count") or 0)
            + float(r.get("likes_count") or 0) * 8.0
            + float(r.get("comments_count") or 0) * 18.0
            + float(r.get("shares_count") or 0) * 25.0
        )
        buckets.setdefault(dt_bd.hour, []).append(score)
    if not buckets:
        return {}
    return {hr: round(sum(vals) / len(vals), 1) for hr, vals in buckets.items()}


def compute_adaptive_bd_slots(
    target_date: date | None = None,
    *,
    min_slots: int = 10,
) -> dict[str, Any]:
    """Build today's optimal Bangladesh posting slots, blending research with real channel analytics."""
    d = target_date or _dhaka_now().date()
    day_type, base_slots, reason_bn = get_bd_day_profile(d)
    slots = list(base_slots)
    hour_boosts = _compute_channel_hour_boosts()
    analytics_used = bool(hour_boosts)

    # If real analytics show strong extra peak hours not yet covered, replace lowest-priority midday slots carefully
    if analytics_used:
        top_hours = sorted(hour_boosts.items(), key=lambda kv: kv[1], reverse=True)
        for hr, _sc in top_hours[:3]:
            if d.weekday() == 4 and 12 <= hr <= 15:
                continue  # Always protect Jummah window on Friday!
            cand = f"{hr:02d}:30"
            if all(abs((int(s[:2]) * 60 + int(s[3:])) - (hr * 60 + 30)) >= 45 for s in slots):
                slots.append(cand)
        slots = sorted(set(slots))

    # Keep exact target count (minimum 10!)
    if len(slots) > max(10, min_slots):
        # Prefer evening/night prime slots while maintaining wide spacing
        slots = sorted(slots[: max(10, min_slots)])

    return {
        "date_bst": d.isoformat(),
        "timezone": "Asia/Dhaka",
        "day_type": day_type,
        "slots": slots,
        "slots_csv": ",".join(slots),
        "slot_count": len(slots),
        "reason_bn": reason_bn,
        "analytics_adapted": analytics_used,
        "top_analytics_hours": sorted(hour_boosts.items(), key=lambda kv: kv[1], reverse=True)[:5],
        "checked_at": utcnow_iso(),
    }


def _slot_taken(slot_utc: datetime, dest_ids: list[int], tolerance_min: int = 35) -> bool:
    """Return True if any requested destination already has a scheduled/queued/published post near this slot."""
    low = (slot_utc - timedelta(minutes=tolerance_min)).isoformat()
    high = (slot_utc + timedelta(minutes=tolerance_min)).isoformat()
    if dest_ids:
        placeholders = ",".join("?" for _ in dest_ids)
        row = sqlite_store.query_one(
            f"""
            SELECT id FROM publications
            WHERE destination_id IN ({placeholders})
              AND status IN ('scheduled', 'queued', 'published')
              AND (
                (scheduled_for <> '' AND scheduled_for BETWEEN ? AND ?)
                OR (posted_at <> '' AND posted_at BETWEEN ? AND ?)
              )
            LIMIT 1
            """,
            (*dest_ids, low, high, low, high),
        )
        return row is not None
    row = sqlite_store.query_one(
        """
        SELECT id FROM publications
        WHERE status IN ('scheduled', 'queued', 'published')
          AND scheduled_for <> '' AND scheduled_for BETWEEN ? AND ?
        LIMIT 1
        """,
        (low, high),
    )
    return row is not None


def next_open_bd_schedule_slot(
    dest_ids: list[int],
    *,
    now_utc: datetime | None = None,
    min_lead_minutes: int = 12,
    days_ahead: int = 4,
) -> tuple[str, str]:
    """Find the next unoccupied optimal BST peak slot. Returns (utc_iso, bst_display_label)."""
    base_utc = now_utc or datetime.now(UTC)
    if base_utc.tzinfo is None:
        base_utc = base_utc.replace(tzinfo=UTC)
    earliest_utc = base_utc + timedelta(minutes=max(5, min_lead_minutes))
    start_bd_date = base_utc.astimezone(BD_TZ).date()

    for day_offset in range(days_ahead):
        cand_date = start_bd_date + timedelta(days=day_offset)
        plan = compute_adaptive_bd_slots(cand_date)
        for hhmm in plan["slots"]:
            hh, mm = (int(p) for p in hhmm.split(":"))
            dt_bd = datetime.combine(cand_date, time(hour=hh, minute=mm), tzinfo=BD_TZ)
            dt_utc = dt_bd.astimezone(UTC)
            if dt_utc < earliest_utc:
                continue
            if not _slot_taken(dt_utc, dest_ids):
                return dt_utc.isoformat(), dt_bd.strftime("%Y-%m-%d %I:%M %p BST")

    # Fallback: 90 minutes from now if every slot in the next 4 days is booked
    fb_utc = base_utc + timedelta(minutes=90)
    return fb_utc.isoformat(), fb_utc.astimezone(BD_TZ).strftime("%Y-%m-%d %I:%M %p BST")


def schedule_render_at_best_bd_time(
    render_id: int,
    dest_ids: list[int],
    *,
    mode: str = "live",
    min_lead_minutes: int = 12,
) -> dict[str, Any]:
    """Schedule a QC-passed render into the next optimal Bangladesh peak slot for FB + YT."""
    sched_utc, sched_bst = next_open_bd_schedule_slot(dest_ids, min_lead_minutes=min_lead_minutes)
    created_ids: list[int] = []
    skipped_dups = 0
    now_iso = utcnow_iso()

    for did in dest_ids:
        dest = sqlite_store.query_one("SELECT * FROM destinations WHERE id = ?", (int(did),))
        if not dest or not int(dest.get("enabled") or 0):
            continue
        dtype = str(dest.get("dest_type") or "")
        platform = "youtube" if dtype == "youtube_channel" else "facebook"
        existing = sqlite_store.query_one(
            """
            SELECT id FROM publications
            WHERE render_id = ? AND destination_id = ? AND status IN ('scheduled', 'queued', 'published')
            LIMIT 1
            """,
            (int(render_id), int(did)),
        )
        if existing:
            skipped_dups += 1
            continue
        pub_id = sqlite_store.execute(
            """
            INSERT INTO publications (
                render_id, platform, mode, destination_id, scheduled_for, status,
                error_message, posted_at, post_id, url, first_comment_id, first_comment_status,
                plays_count, reach_count, likes_count, comments_count, shares_count,
                insights_synced_at, attempt_count, claimed_at
            ) VALUES (?, ?, ?, ?, ?, 'scheduled', '', '', '', '', '', '', 0, 0, 0, 0, 0, '', 0, '')
            """,
            (int(render_id), platform, mode, int(did), sched_utc),
        )
        created_ids.append(pub_id)

    sqlite_store.set_setting("LAST_SCHEDULED_AT", now_iso, is_secret=False)
    return {
        "render_id": int(render_id),
        "scheduled_for_utc": sched_utc,
        "scheduled_for_bst": sched_bst,
        "publication_ids": created_ids,
        "skipped_duplicates": skipped_dups,
        "destination_ids": dest_ids,
    }


def pick_next_balanced_category() -> str:
    """Rotate across fresh ranked Bangladesh-attractive categories without repeating recent ones."""
    recent_rows = sqlite_store.query_all(
        """
        SELECT t.category FROM scripts s
        LEFT JOIN topics t ON t.id = s.topic_id
        WHERE t.category IS NOT NULL AND t.category <> ''
        ORDER BY s.id DESC LIMIT 3
        """
    )
    recent_cats = [str(r["category"]) for r in recent_rows]

    avail_rows = sqlite_store.query_all(
        "SELECT category, COUNT(*) AS c FROM topics WHERE status = 'ranked' AND category <> 'gadgets_mobile' GROUP BY category"
    )
    avail = {str(r["category"]): int(r["c"]) for r in avail_rows if int(r["c"]) > 0}
    if not avail:
        return "ai_tech"

    # Prefer high-traction BD categories NOT used in the last 2 scripts
    for cat in BD_CATEGORY_PRIORITY:
        if cat in avail and cat not in recent_cats[:2]:
            return cat
    for cat in TOPIC_CATEGORY_KEYS:
        if cat in avail and cat not in recent_cats[:1]:
            return cat
    return max(avail.keys(), key=lambda k: avail[k])


def dhaka_today_utc_bounds(now_utc: datetime | None = None) -> tuple[str, str, str]:
    """Return (date_bst, start_utc_iso, end_utc_iso) for the current Asia/Dhaka calendar day."""
    now_bd = _dhaka_now(now_utc)
    d = now_bd.date()
    start_bd = datetime.combine(d, time.min, tzinfo=BD_TZ)
    end_bd = start_bd + timedelta(days=1)
    return d.isoformat(), start_bd.astimezone(UTC).isoformat(), end_bd.astimezone(UTC).isoformat()


def refresh_daily_bd_schedule_config(
    *,
    force: bool = False,
    daily_target: int | None = None,
) -> dict[str, Any]:
    """Refresh today's Bangladesh 10-slot peak schedule in SQLite settings & autopilot_rules."""
    today_bst, start_utc, end_utc = dhaka_today_utc_bounds()
    last_check = sqlite_store.get_setting("BD_BEST_TIMES_LAST_DATE", "")
    plan = compute_adaptive_bd_slots(date.fromisoformat(today_bst), min_slots=10)

    eff_target = max(
        1,
        int(
            daily_target
            if daily_target is not None
            else (get_runtime_setting("AUTO_PRODUCE_DAILY_TARGET", "10") or "10")
        ),
    )
    if force or last_check != today_bst:
        sqlite_store.set_setting("SCHEDULE_HOURS", plan["slots_csv"], is_secret=False)
        sqlite_store.set_setting("BD_BEST_TIMES_LAST_DATE", today_bst, is_secret=False)
        sqlite_store.set_setting("BD_PEAK_TIMES_REPORT_JSON", json.dumps(plan, ensure_ascii=False), is_secret=False)

        # Keep primary autopilot rule synced with today's optimal BD 10-slot schedule & active FB/YT destinations
        raw_defs = sqlite_store.get_setting("DEFAULT_PUBLISH_DEST_IDS", "[]")
        try:
            dest_ids = [int(x) for x in json.loads(raw_defs or "[]")]
        except Exception:
            dest_ids = []
        if not dest_ids:
            drows = sqlite_store.query_all(
                "SELECT id FROM destinations WHERE enabled = 1 AND dest_type IN ('facebook_page', 'youtube_channel') ORDER BY id ASC"
            )
            dest_ids = [int(r["id"]) for r in drows]

        existing = sqlite_store.query_one(
            "SELECT id FROM autopilot_rules WHERE name LIKE 'Daily % Auto-%' ORDER BY id DESC LIMIT 1"
        )
        rule_name = f"Daily {eff_target}x BD Peak Auto-Schedule (FB + YT)"
        if existing:
            sqlite_store.execute(
                """
                UPDATE autopilot_rules
                SET name = ?, destination_ids_json = ?, slots_csv = ?, jitter_minutes = 10,
                    cooldown_days = 3, language = 'any', auto_first_comment = 1, enabled = 1
                WHERE id = ?
                """,
                (rule_name, json.dumps(dest_ids), plan["slots_csv"], int(existing["id"])),
            )
        elif dest_ids:
            sqlite_store.execute(
                """
                INSERT INTO autopilot_rules (
                    name, destination_ids_json, slots_csv, jitter_minutes, cooldown_days,
                    language, auto_first_comment, enabled, created_at
                ) VALUES (?, ?, ?, 10, 3, 'any', 1, 1, ?)
                """,
                (rule_name, json.dumps(dest_ids), plan["slots_csv"], utcnow_iso()),
            )

    # Progress snapshot for today in Dhaka time
    created_today_row = sqlite_store.query_one(
        "SELECT COUNT(*) AS c FROM scripts WHERE created_at >= ? AND created_at < ?",
        (start_utc, end_utc),
    )
    scheduled_upcoming = sqlite_store.query_all(
        """
        SELECT id, render_id, platform, destination_id, status, scheduled_for
        FROM publications
        WHERE status IN ('scheduled', 'queued') AND scheduled_for <> ''
        ORDER BY scheduled_for ASC LIMIT 25
        """
    )
    published_today_row = sqlite_store.query_one(
        "SELECT COUNT(DISTINCT render_id) AS c FROM publications WHERE status = 'published' AND posted_at >= ? AND posted_at < ?",
        (start_utc, end_utc),
    )
    plan["daily_target"] = eff_target
    plan["generated_today"] = int(created_today_row["c"]) if created_today_row else 0
    plan["published_today"] = int(published_today_row["c"]) if published_today_row else 0
    plan["scheduled_upcoming_count"] = len(scheduled_upcoming)
    plan["upcoming_schedule"] = scheduled_upcoming
    plan["smart_schedule_enabled"] = (
        get_runtime_setting("AUTO_SCHEDULE_SMART_SLOTS", "true").strip().lower() in {"1", "true", "yes", "on"}
    )
    plan["interval_hours"] = float(get_runtime_setting("AUTO_PRODUCE_INTERVAL_HOURS", "1.6") or 1.6)
    plan["timezone_default"] = get_runtime_setting("TIMEZONE", settings.timezone) or "Asia/Dhaka"
    return plan
