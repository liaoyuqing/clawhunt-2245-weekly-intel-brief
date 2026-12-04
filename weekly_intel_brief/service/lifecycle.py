"""Brief lifecycle: draft -> approved -> published.

The system never pushes anything to members; publishing only marks the brief as
cleared for staff to distribute through their own channels, and only a supervisor
approval can move a brief out of draft.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain.policy import BriefStatus
from ..models import BriefReview, IntelBrief

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    BriefStatus.DRAFT.value: frozenset({BriefStatus.APPROVED.value}),
    BriefStatus.APPROVED.value: frozenset({BriefStatus.PUBLISHED.value}),
    BriefStatus.PUBLISHED.value: frozenset(),
}


class LifecycleError(RuntimeError):
    """Raised on an illegal status transition or an unmet precondition."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def can_transition(current: str, target: str) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def approve_brief(
    session: Session,
    *,
    brief_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    note: str | None = None,
) -> IntelBrief:
    brief = session.get(IntelBrief, brief_id)
    if brief is None or brief.deleted_at is not None:
        raise LifecycleError("brief_not_found", "简报不存在或已删除")
    if not can_transition(brief.status, BriefStatus.APPROVED.value):
        raise LifecycleError(
            "illegal_transition",
            f"当前状态 {brief.status} 不能审批通过，只有草稿可以审批",
        )
    if brief.item_count <= 0:
        raise LifecycleError("empty_brief", "空简报不能提交审批")
    if brief.generated_by_job is None and brief.created_by == reviewer_id:
        raise LifecycleError("self_review", "起草人不能审批自己起草的简报")

    session.add(
        BriefReview(
            org_id=brief.org_id,
            site_id=brief.site_id,
            brief_id=brief.id,
            from_status=brief.status,
            to_status=BriefStatus.APPROVED.value,
            reviewer_id=reviewer_id,
            note=note,
            created_by=reviewer_id,
        )
    )
    brief.status = BriefStatus.APPROVED.value
    brief.review_note = note
    brief.updated_at = datetime.now(timezone.utc)
    session.flush()
    return brief


def publish_brief(
    session: Session,
    *,
    brief_id: uuid.UUID,
    actor_id: uuid.UUID,
    note: str | None = None,
) -> IntelBrief:
    brief = session.get(IntelBrief, brief_id)
    if brief is None or brief.deleted_at is not None:
        raise LifecycleError("brief_not_found", "简报不存在或已删除")
    if brief.status == BriefStatus.DRAFT.value:
        raise LifecycleError("not_approved", "简报必须经主管审批后才能标记发布")
    if not can_transition(brief.status, BriefStatus.PUBLISHED.value):
        raise LifecycleError("illegal_transition", f"当前状态 {brief.status} 不能标记发布")

    session.add(
        BriefReview(
            org_id=brief.org_id,
            site_id=brief.site_id,
            brief_id=brief.id,
            from_status=brief.status,
            to_status=BriefStatus.PUBLISHED.value,
            reviewer_id=actor_id,
            note=note,
            created_by=actor_id,
        )
    )
    brief.status = BriefStatus.PUBLISHED.value
    brief.published_at = datetime.now(timezone.utc)
    brief.published_by = actor_id
    brief.updated_at = brief.published_at
    session.flush()
    return brief


def review_history(session: Session, brief_id: uuid.UUID) -> list[BriefReview]:
    stmt = (
        select(BriefReview)
        .where(BriefReview.brief_id == brief_id)
        .order_by(BriefReview.decided_at, BriefReview.from_status)
    )
    return list(session.scalars(stmt))
