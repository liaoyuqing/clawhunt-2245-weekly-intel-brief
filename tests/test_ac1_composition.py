"""AC1: compose a brief from 12 approved fictional items with rule-correct sections and ordering."""

from __future__ import annotations

from datetime import date

import pytest

from weekly_intel_brief.domain.calendar import window_for_issue
from weekly_intel_brief.service.compose import compose_brief

WINDOW = window_for_issue("2026-W44")
TODAY = date(2026, 11, 2)

SECTION_ORDER = [
    "subsidy",
    "qualification",
    "tax",
    "finance",
    "ip",
    "talent",
    "other",
    "industry_news",
    "event_notice",
]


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
        job_id="test:ac1",
    )
    session.commit()
    entries = sorted(result.brief.entries, key=lambda row: row.position)
    return result, entries


def test_candidate_pool_is_nineteen_rows(composed):
    result, _ = composed
    # 12 approved + 7 rejected that carry an approval timestamp inside the window.
    # The 8th rejected fixture has no approval timestamp at all, so it never becomes a candidate.
    assert result.stats.candidates == 19
    assert result.stats.excluded == 7


def test_twelve_approved_items_are_all_included(composed):
    result, entries = composed
    assert len(entries) == 12
    assert result.brief.item_count == 12
    assert len({entry.item_id for entry in entries}) == 12
    assert len({entry.title for entry in entries}) == 12


def test_sections_follow_declared_order(composed):
    _, entries = composed
    seen: list[str] = []
    for entry in entries:
        if not seen or seen[-1] != entry.section_code:
            seen.append(entry.section_code)
    assert seen == ["subsidy", "qualification", "tax", "finance", "ip", "industry_news", "event_notice"]
    assert seen == [code for code in SECTION_ORDER if code in seen]


def test_sections_have_expected_titles_and_counts(composed):
    _, entries = composed
    counts: dict[str, int] = {}
    titles: dict[str, str] = {}
    for entry in entries:
        counts[entry.section_code] = counts.get(entry.section_code, 0) + 1
        titles[entry.section_code] = entry.section_title
    assert counts == {
        "subsidy": 3,
        "qualification": 2,
        "tax": 2,
        "finance": 1,
        "ip": 1,
        "industry_news": 2,
        "event_notice": 1,
    }
    assert titles["subsidy"] == "补贴申报"
    assert titles["qualification"] == "资质认定"
    assert titles["tax"] == "税收优惠"
    assert titles["industry_news"] == "行业动态"
    assert titles["event_notice"] == "活动通知"


def test_subsidy_section_sorts_by_deadline_ascending(composed):
    _, entries = composed
    subsidy = [entry for entry in entries if entry.section_code == "subsidy"]
    assert [entry.deadline_on for entry in subsidy] == [date(2026, 11, 12), date(2026, 11, 18), None]


def test_undated_items_come_last_and_sort_by_published_desc(composed):
    _, entries = composed
    qualification = [entry for entry in entries if entry.section_code == "qualification"]
    assert [entry.deadline_on for entry in qualification] == [date(2026, 12, 15), None]
    assert qualification[-1].published_on == date(2026, 10, 30)

    industry = [entry for entry in entries if entry.section_code == "industry_news"]
    assert all(entry.deadline_on is None for entry in industry)
    published = [entry.published_on for entry in industry]
    assert published == sorted(published, reverse=True)


def test_positions_are_contiguous_and_section_orders_ascend(composed):
    _, entries = composed
    assert [entry.position for entry in entries] == list(range(1, 13))
    orders = [entry.section_order for entry in entries]
    assert orders == sorted(orders)


def test_entry_structure_is_complete(composed):
    _, entries = composed
    for entry in entries:
        assert entry.title
        assert entry.publisher
        assert entry.published_on
        assert entry.source_url.startswith("https://")
        assert 0 < len(entry.summary) <= 150
        assert entry.applies_to
        assert entry.key_conditions
        assert isinstance(entry.matched_org_ids, list)


def test_summary_is_clipped_to_150_characters(composed, corpus):
    _, entries = composed
    by_id = {item.id: item for item in corpus.items}
    for entry in entries:
        assert len(entry.summary) <= 150
        if len(by_id[entry.item_id].summary) > 150:
            assert entry.summary.endswith("…")
            assert len(entry.summary) == 150


def test_brief_window_and_issue_number(composed):
    result, _ = composed
    assert result.brief.issue_no == "2026-W44"
    assert result.brief.period_start == date(2026, 10, 26)
    assert result.brief.period_end == date(2026, 11, 1)
    assert result.brief.status == "draft"
