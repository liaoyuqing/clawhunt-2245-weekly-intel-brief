"""Week windows, issue numbers and the Monday 08:00 schedule rule."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

ISSUE_TIME = time(hour=8, minute=0)


@dataclass(frozen=True)
class WeekWindow:
    """Inclusive Monday..Sunday window that a brief covers."""

    start: date
    end: date

    @property
    def issue_no(self) -> str:
        iso = self.start.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"

    def contains(self, value: date) -> bool:
        return self.start <= value <= self.end


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception as exc:  # pragma: no cover - defensive
        raise ValueError(f"unknown timezone: {name}") from exc


def local_now(tz_name: str, *, now: datetime | None = None) -> datetime:
    tz = zone(tz_name)
    if now is None:
        return datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def previous_week(today: date) -> WeekWindow:
    """Monday..Sunday of the week before the week containing *today*."""
    monday = today - timedelta(days=today.weekday())
    start = monday - timedelta(days=7)
    return WeekWindow(start=start, end=start + timedelta(days=6))


def window_for_issue(issue_no: str) -> WeekWindow:
    """Reconstruct the covered window from an issue number such as 2026-W45."""
    year_part, week_part = issue_no.split("-W", 1)
    year, week = int(year_part), int(week_part)
    if not 1 <= week <= 53:
        raise ValueError(f"invalid ISO week in issue number: {issue_no}")
    monday = date.fromisocalendar(year, week, 1)
    window = WeekWindow(start=monday, end=monday + timedelta(days=6))
    if window.issue_no != issue_no:
        raise ValueError(f"issue number does not round-trip: {issue_no}")
    return window


def next_run_at(now: datetime, tz_name: str) -> datetime:
    """Next Monday 08:00 local time strictly after *now*."""
    tz = zone(tz_name)
    current = local_now(tz_name, now=now)
    candidate = current
    for _ in range(8):
        candidate = datetime.combine(candidate.date(), ISSUE_TIME, tzinfo=tz)
        if candidate > current and candidate.weekday() == 0:
            return candidate
        candidate = datetime.combine(candidate.date() + timedelta(days=1), ISSUE_TIME, tzinfo=tz)
    raise RuntimeError("could not resolve next scheduled run")  # pragma: no cover


def run_date_to_window(run_at: datetime, tz_name: str) -> WeekWindow:
    """A run scheduled for Monday 08:00 covers the week that just ended."""
    return previous_week(local_now(tz_name, now=run_at).date())


def utc_bounds(window: WeekWindow, tz_name: str) -> tuple[datetime, datetime]:
    """Half-open UTC bounds covering the local Monday..Sunday week."""
    tz = zone(tz_name)
    start_local = datetime.combine(window.start, time(0, 0), tzinfo=tz)
    end_local = datetime.combine(window.end + timedelta(days=1), time(0, 0), tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
