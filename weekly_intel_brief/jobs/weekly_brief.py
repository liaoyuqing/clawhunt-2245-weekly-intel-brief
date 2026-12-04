"""The Monday 08:00 job that composes the weekly brief and pre-renders both editions.

Scheduling is expressed as pure functions over a clock (next_run_at / run_date_to_window)
so the rule is testable without waiting for a real Monday. A thin runner wires it to
APScheduler-compatible `CronTrigger` semantics: day_of_week="mon", hour=8, minute=0.
"""

from __future__ import annotations

import dataclasses
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..domain.calendar import local_now, next_run_at, previous_week, run_date_to_window
from ..service.compose import ComposeResult, compose_brief
from ..service.export import build_export

JOB_ID = "weekly-intel-brief"


@dataclass
class JobResult:
    issue_no: str
    brief_id: uuid.UUID
    included: int
    excluded: int
    by_reason: dict[str, int]
    exports: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return dataclasses.asdict(self)


def scheduled_window(now: datetime, tz_name: str) -> tuple[date, date]:
    """The Monday..Sunday window a run at *now* covers."""
    window = run_date_to_window(now, tz_name)
    return window.start, window.end


def compose_now(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    tz_name: str,
    output_dir: str | Path,
    now: datetime | None = None,
    font_path: str | None = None,
    job_id: str = JOB_ID,
) -> JobResult:
    """Run one composition pass and pre-render staff/public x md/pdf."""
    current = local_now(tz_name, now=now)
    window = previous_week(current.date())
    result: ComposeResult = compose_brief(
        session,
        org_id=org_id,
        site_id=site_id,
        window=window,
        today=current.date(),
        tz_name=tz_name,
        job_id=job_id,
    )
    exports: dict[str, str] = {}
    for edition in ("staff", "public"):
        for fmt in ("md", "pdf"):
            artefact = build_export(
                session,
                brief_id=result.brief.id,
                export_format=fmt,
                edition=edition,
                output_dir=output_dir,
                font_path=font_path,
            )
            exports[f"{edition}.{fmt}"] = str(artefact.path)
    return JobResult(
        issue_no=result.brief.issue_no,
        brief_id=result.brief.id,
        included=result.stats.included,
        excluded=result.stats.excluded,
        by_reason=result.stats.by_reason,
        exports=exports,
    )


def schedule_plan(now: datetime, tz_name: str) -> dict[str, object]:
    """Machine-readable description of the schedule, used by README checks."""
    upcoming = next_run_at(now, tz_name)
    return {
        "cron": "mon 08:00",
        "timezone": tz_name,
        "next_run_at": upcoming.isoformat(),
        "covers": previous_week(upcoming.date()).issue_no,
    }
