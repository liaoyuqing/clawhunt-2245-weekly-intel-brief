"""Approval gate: no brief may be published without a supervisor decision."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from weekly_intel_brief.domain.calendar import window_for_issue
from weekly_intel_brief.models import BriefReview
from weekly_intel_brief.service.compose import compose_brief
from weekly_intel_brief.service.lifecycle import (
    LifecycleError,
    approve_brief,
    can_transition,
    publish_brief,
    review_history,
)

WINDOW = window_for_issue("2026-W44")
TODAY = date(2026, 11, 2)


@pytest.fixture()
def brief(session, corpus):
    result = compose_brief(
        session,
        org_id=corpus.org_id,
        site_id=corpus.site_id,
        window=WINDOW,
        today=TODAY,
        tz_name="Asia/Shanghai",
        actor_id=corpus.actor_id,
        job_id="job:weekly",
    )
    session.commit()
    return result.brief


def test_new_brief_is_draft(session, brief):
    assert brief.status == "draft"
    assert brief.published_at is None


def test_publishing_a_draft_is_refused(session, brief, corpus):
    with pytest.raises(LifecycleError) as exc:
        publish_brief(session, brief_id=brief.id, actor_id=corpus.reviewer_id)
    assert exc.value.code == "not_approved"
    session.refresh(brief)
    assert brief.status == "draft"
    assert brief.published_at is None


def test_approve_then_publish(session, brief, corpus):
    approved = approve_brief(session, brief_id=brief.id, reviewer_id=corpus.reviewer_id, note="内容核对无误")
    session.commit()
    assert approved.status == "approved"

    published = publish_brief(session, brief_id=brief.id, actor_id=corpus.reviewer_id, note="已通知渠道同事")
    session.commit()
    assert published.status == "published"
    assert published.published_at is not None
    assert published.published_by == corpus.reviewer_id

    history = review_history(session, brief.id)
    assert [(row.from_status, row.to_status) for row in history] == [
        ("draft", "approved"),
        ("approved", "published"),
    ]


def test_double_approval_is_refused(session, brief, corpus):
    approve_brief(session, brief_id=brief.id, reviewer_id=corpus.reviewer_id)
    session.commit()
    with pytest.raises(LifecycleError) as exc:
        approve_brief(session, brief_id=brief.id, reviewer_id=corpus.reviewer_id)
    assert exc.value.code == "illegal_transition"


def test_transition_table(session):
    assert can_transition("draft", "approved")
    assert not can_transition("draft", "published")
    assert can_transition("approved", "published")
    assert not can_transition("published", "approved")
    assert not can_transition("published", "published")


def test_unknown_brief_is_reported(session, corpus):
    with pytest.raises(LifecycleError) as exc:
        approve_brief(session, brief_id=uuid.uuid4(), reviewer_id=corpus.reviewer_id)
    assert exc.value.code == "brief_not_found"


def test_review_rows_record_the_reviewer(session, brief, corpus):
    approve_brief(session, brief_id=brief.id, reviewer_id=corpus.reviewer_id, note="通过")
    session.commit()
    rows = list(session.query(BriefReview).filter(BriefReview.brief_id == brief.id))
    assert len(rows) == 1
    assert rows[0].reviewer_id == corpus.reviewer_id
    assert rows[0].note == "通过"
    assert rows[0].decided_at is not None
