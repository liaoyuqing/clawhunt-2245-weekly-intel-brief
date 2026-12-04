"""AC3: expired items and items without a source link are dropped, with a recorded reason."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from weekly_intel_brief.domain.calendar import window_for_issue
from weekly_intel_brief.domain.policy import ExclusionReason
from weekly_intel_brief.models import BriefExclusion, IntelItem
from weekly_intel_brief.service.compose import compose_brief

WINDOW = window_for_issue("2026-W44")
TODAY = date(2026, 11, 2)


@pytest.fixture()
def composed(session, corpus):
    result = compose_brief(
        session,
        org_id=corpus.org_id,
        site_id=corpus.site_id,
        window=WINDOW,
        today=TODAY,
        tz_name="Asia/Shanghai",
        actor_id=corpus.actor_id,
        job_id="test:ac3",
    )
    session.commit()
    return result


def test_every_rejected_fixture_is_excluded_with_its_reason(composed, session, corpus):
    exclusions = {row.title: row for row in session.scalars(
        select(BriefExclusion).where(BriefExclusion.brief_id == composed.brief.id)
    )}
    rejected = [row for row in corpus.seed["items"] if row["corpus"] == "rejected"]
    for row in rejected:
        expected = row["expected_reason"]
        if expected == "not_a_candidate":
            assert row["title"] not in exclusions
            continue
        assert row["title"] in exclusions, f"{row['title']} should have been excluded"
        assert exclusions[row["title"]].reason_code == expected


def test_expired_item_is_dropped(composed, session, corpus):
    title = "上一批次技改补贴申报（已截止）"
    entry_titles = {entry.title for entry in composed.brief.entries}
    assert title not in entry_titles
    row = session.scalar(
        select(BriefExclusion).where(
            BriefExclusion.brief_id == composed.brief.id, BriefExclusion.title == title
        )
    )
    assert row is not None
    assert row.reason_code == ExclusionReason.EXPIRED.value
    assert "截止日期已过" in row.reason_text
    assert row.item_id is not None


def test_missing_link_items_are_dropped(composed, session):
    titles = {row.title for row in session.scalars(
        select(BriefExclusion).where(
            BriefExclusion.brief_id == composed.brief.id,
            BriefExclusion.reason_code == ExclusionReason.MISSING_SOURCE_URL.value,
        )
    )}
    assert "服务型制造示范企业申报（缺原文链接）" in titles
    assert "空链接的税收政策解读（原文链接为空串）" in titles
    assert "无协议头的行业链接（不可用原文链接）" in titles


def test_multi_defect_item_records_primary_and_secondary_reasons(composed, session):
    row = session.scalar(
        select(BriefExclusion).where(
            BriefExclusion.brief_id == composed.brief.id,
            BriefExclusion.title == "同时过期且缺少链接的融资担保通知",
        )
    )
    assert row.reason_code == ExclusionReason.EXPIRED.value
    assert "缺少可用的原文链接" in row.reason_text


def test_already_included_item_is_skipped(composed, session):
    row = session.scalar(
        select(BriefExclusion).where(
            BriefExclusion.brief_id == composed.brief.id,
            BriefExclusion.title == "已被上期简报收录的展会补贴通知",
        )
    )
    assert row.reason_code == ExclusionReason.ALREADY_INCLUDED.value


def test_soft_deleted_item_is_skipped(composed, session):
    row = session.scalar(
        select(BriefExclusion).where(
            BriefExclusion.brief_id == composed.brief.id,
            BriefExclusion.title == "已撤销的对接会通知（软删除）",
        )
    )
    assert row.reason_code == ExclusionReason.SOFT_DELETED.value


def test_unapproved_item_never_enters_the_candidate_pool(composed):
    titles = {entry.title for entry in composed.brief.entries}
    assert "尚未审批通过的外观设计资助通知" not in titles
    assert composed.stats.candidates == 19


def test_exclusion_rows_are_persisted_with_reason_text_and_counts(composed, session):
    rows = list(session.scalars(select(BriefExclusion).where(BriefExclusion.brief_id == composed.brief.id)))
    assert len(rows) == 7
    assert composed.stats.excluded == 7
    assert composed.stats.by_reason == {
        "already_included": 1,
        "expired": 2,
        "missing_source_url": 3,
        "soft_deleted": 1,
    }
    for row in rows:
        assert row.reason_text.strip()
        assert row.source_key


def test_empty_and_whitespace_links_and_past_deadlines_are_rejected(composed, session):
    allowed = {entry.item_id for entry in composed.brief.entries}
    for item in session.scalars(select(IntelItem).where(IntelItem.id.in_(allowed))):
        assert item.source_url and item.source_url.strip().startswith("https://")
        assert item.deadline_on is None or item.deadline_on >= TODAY
