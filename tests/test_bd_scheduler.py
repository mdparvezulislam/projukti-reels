"""Tests for Bangladesh (Asia/Dhaka) peak-time 10-slot smart scheduler & balanced category rotator."""

from __future__ import annotations

from datetime import UTC, date, datetime

from core.bd_scheduler import (
    BD_FRIDAY_SLOTS,
    BD_SATURDAY_SLOTS,
    BD_WEEKDAY_SLOTS,
    compute_adaptive_bd_slots,
    dhaka_today_utc_bounds,
    get_bd_day_profile,
    next_open_bd_schedule_slot,
)


def _to_minutes(hhmm: str) -> int:
    hh, mm = hhmm.split(":")
    return int(hh) * 60 + int(mm)


def test_bd_slots_minimum_10_and_well_spaced() -> None:
    for slots in (BD_WEEKDAY_SLOTS, BD_FRIDAY_SLOTS, BD_SATURDAY_SLOTS):
        assert len(slots) >= 10
        mins = [_to_minutes(s) for s in slots]
        assert mins == sorted(mins)
        for a, b in zip(mins, mins[1:], strict=False):
            assert b - a >= 45, f"Slots too close: {a} vs {b}"


def test_friday_skips_jummah_prayer_window() -> None:
    # 2026-12-25 is a Friday in Bangladesh
    dtype, slots, reason = get_bd_day_profile(date(2026, 12, 25))
    assert dtype == "friday_weekend"
    assert "জুম্মার" in reason
    for s in slots:
        m = _to_minutes(s)
        assert not (11 * 60 + 30 <= m <= 15 * 60 + 30), f"Friday slot hits Jummah dip: {s}"


def test_saturday_and_weekday_profiles() -> None:
    dtype_sat, slots_sat, _ = get_bd_day_profile(date(2026, 12, 26))  # Saturday
    assert dtype_sat == "saturday_weekend"
    assert len(slots_sat) == 10

    dtype_sun, slots_sun, _ = get_bd_day_profile(date(2026, 12, 27))  # Sunday (BD workweek starts!)
    assert dtype_sun == "weekday"
    assert len(slots_sun) == 10


def test_compute_adaptive_bd_slots_returns_structured_payload() -> None:
    plan = compute_adaptive_bd_slots(date(2026, 12, 26), min_slots=10)
    assert plan["timezone"] == "Asia/Dhaka"
    assert plan["slot_count"] >= 10
    assert len(plan["slots_csv"].split(",")) >= 10


def test_dhaka_today_utc_bounds_handles_midnight_bst() -> None:
    # 2026-12-26 02:30 BST == 2026-12-25 20:30 UTC -> Dhaka date MUST be 2026-12-26!
    dt_utc = datetime(2026, 12, 25, 20, 30, tzinfo=UTC)
    d_bst, start_u, end_u = dhaka_today_utc_bounds(dt_utc)
    assert d_bst == "2026-12-26"
    assert start_u == "2026-12-25T18:00:00+00:00"
    assert end_u == "2026-12-26T18:00:00+00:00"


def test_next_open_bd_schedule_slot_is_in_future() -> None:
    now_u = datetime(2026, 12, 26, 7, 0, tzinfo=UTC)  # 1:00 PM BST
    sched_u, label = next_open_bd_schedule_slot([], now_utc=now_u, min_lead_minutes=15)
    assert datetime.fromisoformat(sched_u) > now_u
    assert "BST" in label
