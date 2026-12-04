"""Weekly brief composition: candidate selection, exclusion reasons and ordering.

Rules implemented here (from the order description):

1. The window is last Monday..Sunday in the configured timezone; only items whose
   `approved_at` falls inside that window are candidates.
2. Items without a usable source link, already expired, or already carried by a
   previous brief are dropped and the reason is persisted.
3. Sections follow the declared policy order, then industry news, then events.
   Inside a section, items with a deadline sort ascending by deadline; items
   without a deadline sort after them, by publication date descending.
4. Summaries are clipped to 150 characters.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain.calendar import WeekWindow, utc_bounds
from ..domain.policy import (
    BriefStatus,
    ExclusionReason,
    ItemKind,
    all_sections,
    section_for,
)
from ..models import BriefEntry, BriefExclusion, IntelBrief, IntelItem

SUMMARY_LIMIT = 150

# Deterministic precedence: a row with several defects reports the first code here and
# lists every defect in reason_text.
REASON_PRECEDENCE: tuple[ExclusionReason, ...] = (
    ExclusionReason.SOFT_DELETED,
    ExclusionReason.EXPIRED,
    ExclusionReason.MISSING_SOURCE_URL,
    ExclusionReason.ALREADY_INCLUDED,
)

REASON_TEXT: dict[ExclusionReason, str] = {
    ExclusionReason.SOFT_DELETED: "条目已软删除",
    ExclusionReason.EXPIRED: "截止日期已过，本期不再收录",
    ExclusionReason.MISSING_SOURCE_URL: "缺少可用的原文链接",
    ExclusionReason.ALREADY_INCLUDED: "已被往期简报收录",
}


class BriefAlreadyExists(RuntimeError):
    """Raised when the org already has a brief for that issue number."""


@dataclass
class ComposeStats:
    candidates: int = 0
    included: int = 0
    excluded: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "candidates": self.candidates,
            "included": self.included,
            "excluded": self.excluded,
            "by_reason": dict(sorted(self.by_reason.items())),
        }


@dataclass
class ComposeResult:
    brief: IntelBrief
    stats: ComposeStats


def clip_summary(text: str, limit: int = SUMMARY_LIMIT) -> str:
    """Clip a summary to *limit* characters, marking the cut with an ellipsis."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def usable_source_url(url: str | None) -> bool:
    if not url:
        return False
    candidate = url.strip()
    return candidate.startswith("http://") or candidate.startswith("https://")


def sort_entries(items: list[IntelItem]) -> list[IntelItem]:
    """Order one section: deadline ascending (undated last), then published desc, then title."""
    dated = [row for row in items if row.deadline_on is not None]
    undated = [row for row in items if row.deadline_on is None]
    dated.sort(key=lambda row: (row.deadline_on, -row.published_on.toordinal(), row.title))
    undated.sort(key=lambda row: (-row.published_on.toordinal(), row.title))
    return [*dated, *undated]


def _defects(item: IntelItem, *, today: date, included_item_ids: set[uuid.UUID]) -> list[ExclusionReason]:
    found: list[ExclusionReason] = []
    if item.deleted_at is not None:
        found.append(ExclusionReason.SOFT_DELETED)
    if item.deadline_on is not None and item.deadline_on < today:
        found.append(ExclusionReason.EXPIRED)
    if not usable_source_url(item.source_url):
        found.append(ExclusionReason.MISSING_SOURCE_URL)
    if item.id in included_item_ids:
        found.append(ExclusionReason.ALREADY_INCLUDED)
    return found


def _candidates(session: Session, *, org_id: uuid.UUID, window: WeekWindow, tz_name: str) -> list[IntelItem]:
    start_utc, end_utc = utc_bounds(window, tz_name)
    stmt = (
        select(IntelItem)
        .where(IntelItem.org_id == org_id)
        .where(IntelItem.approved_at.is_not(None))
        .where(IntelItem.approved_at >= start_utc)
        .where(IntelItem.approved_at < end_utc)
        .order_by(IntelItem.title)
    )
    return list(session.scalars(stmt))


def _carried_item_ids(session: Session, *, org_id: uuid.UUID, exclude_brief_id: uuid.UUID | None) -> set[uuid.UUID]:
    stmt = select(BriefEntry.item_id).join(IntelBrief, IntelBrief.id == BriefEntry.brief_id).where(
        IntelBrief.org_id == org_id
    )
    if exclude_brief_id is not None:
        stmt = stmt.where(IntelBrief.id != exclude_brief_id)
    return set(session.scalars(stmt))


def compose_brief(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    window: WeekWindow,
    today: date,
    tz_name: str,
    actor_id: uuid.UUID | None = None,
    job_id: str | None = None,
    title: str | None = None,
    regenerate: bool = False,
) -> ComposeResult:
    """Compose (and persist) the weekly brief for *window*."""
    issue_no = window.issue_no
    existing = session.scalar(
        select(IntelBrief).where(IntelBrief.org_id == org_id, IntelBrief.issue_no == issue_no)
    )
    if existing is not None and not regenerate:
        raise BriefAlreadyExists(f"brief for {issue_no} already exists: {existing.id}")
    if existing is not None:
        raise BriefAlreadyExists(f"brief for {issue_no} exists and is immutable once written: {existing.id}")

    # Expiry is evaluated against the day after the covered week, so re-generating an
    # older issue stays idempotent instead of dropping items that expired since then.
    reference_day = min(today, window.end + timedelta(days=1))
    stats = ComposeStats()
    carried = _carried_item_ids(session, org_id=org_id, exclude_brief_id=None)
    rows = _candidates(session, org_id=org_id, window=window, tz_name=tz_name)
    stats.candidates = len(rows)

    brief = IntelBrief(
        org_id=org_id,
        site_id=site_id,
        issue_no=issue_no,
        period_start=window.start,
        period_end=window.end,
        status=BriefStatus.DRAFT.value,
        title=title or f"情报简报 {issue_no}",
        generated_by_job=job_id,
        created_by=actor_id,
    )
    session.add(brief)
    session.flush()

    accepted: list[IntelItem] = []
    for item in rows:
        reasons = _defects(item, today=reference_day, included_item_ids=carried)
        if not reasons:
            accepted.append(item)
            continue
        ordered = sorted(reasons, key=REASON_PRECEDENCE.index)
        code = ordered[0]
        detail = "；".join(REASON_TEXT[reason] for reason in ordered)
        session.add(
            BriefExclusion(
                org_id=org_id,
                site_id=site_id,
                brief_id=brief.id,
                item_id=item.id,
                source_key=str(item.id),
                title=item.title,
                reason_code=code.value,
                reason_text=detail,
                created_by=actor_id,
            )
        )
        stats.excluded += 1
        stats.by_reason[code.value] = stats.by_reason.get(code.value, 0) + 1

    ordered_sections = all_sections()
    position = 0
    for section in ordered_sections:
        bucket = [item for item in accepted if section_for(item.item_kind, item.policy_type).code == section.code]
        for item in sort_entries(bucket):
            position += 1
            session.add(
                BriefEntry(
                    org_id=org_id,
                    site_id=site_id,
                    brief_id=brief.id,
                    item_id=item.id,
                    position=position,
                    section_code=section.code,
                    section_title=section.title,
                    section_order=section.order,
                    title=item.title,
                    publisher=item.publisher,
                    published_on=item.published_on,
                    source_url=(item.source_url or "").strip(),
                    summary=clip_summary(item.summary),
                    applies_to=item.applies_to,
                    key_conditions=item.key_conditions,
                    deadline_on=item.deadline_on,
                    matched_org_ids=list(item.matched_org_ids or []),
                    created_by=actor_id,
                )
            )
            stats.included += 1

    brief.item_count = stats.included
    session.flush()
    return ComposeResult(brief=brief, stats=stats)


def compose_for_issue(
    session: Session,
    *,
    issue_no: str,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    today: date,
    tz_name: str,
    actor_id: uuid.UUID | None = None,
    job_id: str | None = None,
) -> ComposeResult:
    from ..domain.calendar import window_for_issue

    window = window_for_issue(issue_no)
    return compose_brief(
        session,
        org_id=org_id,
        site_id=site_id,
        window=window,
        today=today,
        tz_name=tz_name,
        actor_id=actor_id,
        job_id=job_id,
    )
