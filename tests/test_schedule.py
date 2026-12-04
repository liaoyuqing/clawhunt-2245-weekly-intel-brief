"""Schedule rules: Monday 08:00, previous week window, issue numbering."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from weekly_intel_brief.domain.calendar import (
    next_run_at,
    previous_week,
    run_date_to_window,
    utc_bounds,
    window_for_issue,
)

TZ = "Asia/Shanghai"
CST = timezone(timedelta(hours=8))


def test_previous_week_covers_monday_to_sunday():
    window = previous_week(date(2026, 11, 2))  # a Monday
    assert window.start == date(2026, 10, 26)
    assert window.end == date(2026, 11, 1)
    assert window.issue_no == "2026-W44"


def test_previous_week_is_stable_inside_the_week():
    for day in range(2, 9):
        window = previous_week(date(2026, 11, day))
        assert window.issue_no == "2026-W44"


def test_issue_number_round_trips():
    window = window_for_issue("2026-W44")
    assert window.start == date(2026, 10, 26)
    assert window.end == date(2026, 11, 1)
    assert window.issue_no == "2026-W44"


def test_invalid_issue_numbers_are_rejected():
    for bad in ("2026-W99", "2026-44", "W44-2026", "2026-W00"):
        with pytest.raises(ValueError):
            window_for_issue(bad)


def test_next_run_is_monday_at_eight():
    now = datetime(2026, 11, 2, 7, 30, tzinfo=CST)
    run_at = next_run_at(now, TZ)
    assert run_at == datetime(2026, 11, 2, 8, 0, tzinfo=CST)
    assert run_at.weekday() == 0


def test_next_run_rolls_to_the_following_monday_after_the_run():
    now = datetime(2026, 11, 2, 8, 0, 1, tzinfo=CST)
    run_at = next_run_at(now, TZ)
    assert run_at == datetime(2026, 11, 9, 8, 0, tzinfo=CST)


def test_next_run_from_midweek():
    now = datetime(2026, 11, 5, 15, 0, tzinfo=CST)
    run_at = next_run_at(now, TZ)
    assert run_at == datetime(2026, 11, 9, 8, 0, tzinfo=CST)


def test_run_window_matches_the_week_that_just_ended():
    run_at = datetime(2026, 11, 2, 8, 0, tzinfo=CST)
    window = run_date_to_window(run_at, TZ)
    assert window.issue_no == "2026-W44"
    assert window.start == date(2026, 10, 26)


def test_utc_bounds_cover_the_local_week():
    window = window_for_issue("2026-W44")
    start, end = utc_bounds(window, TZ)
    assert start == datetime(2026, 10, 25, 16, 0, tzinfo=timezone.utc)
    assert end == datetime(2026, 11, 1, 16, 0, tzinfo=timezone.utc)


def test_iso_year_boundary_week():
    window = previous_week(date(2026, 1, 1))
    assert window.issue_no == "2025-W52"
