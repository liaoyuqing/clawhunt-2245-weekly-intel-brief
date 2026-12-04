"""AC2: the public edition never contains a member enterprise name.

The check is two-sided: the staff edition must show the names (otherwise the
assertion proves nothing), and the public edition must not show any of them.
"""

from __future__ import annotations

from datetime import date

import pytest

from weekly_intel_brief.domain.calendar import window_for_issue
from weekly_intel_brief.domain.policy import Edition
from weekly_intel_brief.service.compose import compose_brief
from weekly_intel_brief.service.export import build_export
from weekly_intel_brief.service.render import (
    PUBLIC_FIELDS,
    STAFF_FIELDS,
    build_view,
    entry_values,
    org_lookup,
    render_markdown,
    render_pdf,
    pdf_text,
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
        job_id="test:ac2",
    )
    session.commit()
    return result.brief


def _assert_no_member(corpus, text: str, where: str) -> None:
    for member in corpus.members:
        assert member.name not in text, f"{where} leaked full name of a member enterprise"
        assert member.short_name not in text, f"{where} leaked short name of a member enterprise"
    for member in corpus.members:
        assert str(member.id) not in text, f"{where} leaked member id"


def test_staff_markdown_does_show_member_names(session, corpus, brief):
    lookup = org_lookup(session, brief.org_id)
    from weekly_intel_brief.models import BriefEntry
    from sqlalchemy import select

    entries = list(session.scalars(select(BriefEntry).where(BriefEntry.brief_id == brief.id)))
    view = build_view(brief, entries, edition=Edition.STAFF, org_lookup=lookup)
    text = render_markdown(view, org_lookup=lookup)
    hits = [member.name for member in corpus.members if member.name in text]
    assert len(hits) >= 5, "staff edition must actually carry member names for the negative test to mean something"
    assert "可能相关的会员" in text


def test_public_markdown_has_no_member_identity(session, corpus, brief, output_dir):
    result = build_export(
        session,
        brief_id=brief.id,
        export_format="md",
        edition="public",
        output_dir=output_dir,
    )
    text = result.payload.decode("utf-8")
    _assert_no_member(corpus, text, "public markdown")
    assert "可能相关的会员" not in text
    assert "员工版" not in text
    assert "对外公开版" in text
    assert result.entry_count == 12


def test_public_pdf_has_no_member_identity(session, corpus, brief, output_dir):
    result = build_export(
        session, brief_id=brief.id, export_format="pdf", edition="public", output_dir=output_dir
    )
    text = pdf_text(result.payload)
    _assert_no_member(corpus, text, "public pdf")
    assert "可能相关的会员" not in text
    assert result.payload.startswith(b"%PDF-")


def test_staff_pdf_does_show_member_names(session, corpus, brief, output_dir):
    result = build_export(
        session, brief_id=brief.id, export_format="pdf", edition="staff", output_dir=output_dir
    )
    text = pdf_text(result.payload)
    hits = [member.name for member in corpus.members if member.name in text.replace("\n", "")]
    assert len(hits) >= 5
    assert "可能相关的会员" in text.replace("\n", "")


def test_field_allow_lists_differ_only_by_matched_orgs():
    assert set(PUBLIC_FIELDS).isdisjoint({"matched_orgs"})
    assert set(PUBLIC_FIELDS) | {"matched_orgs"} == set(STAFF_FIELDS)


def test_public_entry_values_expose_exactly_the_public_fields(session, corpus, brief):
    from sqlalchemy import select
    from weekly_intel_brief.models import BriefEntry

    entry = session.scalars(select(BriefEntry).where(BriefEntry.brief_id == brief.id)).first()
    lookup = org_lookup(session, brief.org_id)
    public_labels = [label for label, _ in entry_values(entry, Edition.PUBLIC, lookup)]
    staff_labels = [label for label, _ in entry_values(entry, Edition.STAFF, lookup)]
    assert "可能相关的会员" not in public_labels
    assert "可能相关的会员" in staff_labels
    assert public_labels == staff_labels[: len(public_labels)]


def test_member_identifiers_are_absent_from_the_raw_entry_snapshot(session, corpus, brief):
    """The public view is built from an allow-list, so extra internal fields never render."""
    from sqlalchemy import select
    from weekly_intel_brief.models import BriefEntry

    entries = list(session.scalars(select(BriefEntry).where(BriefEntry.brief_id == brief.id)))
    lookup = org_lookup(session, brief.org_id)
    view = build_view(brief, entries, edition=Edition.PUBLIC, org_lookup=lookup)
    rendered = render_markdown(view, org_lookup=lookup)
    _assert_no_member(corpus, rendered, "public view")

    # Reverse control: the same view rendered as staff does contain them.
    staff_view = build_view(brief, entries, edition=Edition.STAFF, org_lookup=lookup)
    staff_text = render_markdown(staff_view, org_lookup=lookup)
    assert any(member.name in staff_text for member in corpus.members)
