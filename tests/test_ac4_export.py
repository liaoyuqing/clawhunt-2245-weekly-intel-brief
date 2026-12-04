"""AC4: both export formats succeed and produce inspectable artefacts on disk."""

from __future__ import annotations

import io
import uuid
from datetime import date

import pytest
from pypdf import PdfReader

from weekly_intel_brief.domain.calendar import window_for_issue
from weekly_intel_brief.models import ExportLog
from weekly_intel_brief.service.compose import compose_brief
from weekly_intel_brief.service.export import ExportFailure, build_export, parse_edition, parse_format
from weekly_intel_brief.service.render import ExportError, resolve_font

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
        job_id="test:ac4",
    )
    session.commit()
    return result.brief


@pytest.mark.parametrize("edition", ["staff", "public"])
def test_markdown_export_writes_file(session, brief, output_dir, edition):
    result = build_export(
        session, brief_id=brief.id, export_format="md", edition=edition, output_dir=output_dir
    )
    assert result.path.is_file()
    data = result.path.read_bytes()
    assert data == result.payload
    assert data.decode("utf-8").startswith(f"# {brief.title}")
    assert result.path.name == f"2026-W44-{edition}.md"
    assert result.media_type.startswith("text/markdown")
    assert len(data) > 2000


@pytest.mark.parametrize("edition", ["staff", "public"])
def test_pdf_export_writes_file(session, brief, output_dir, edition):
    result = build_export(
        session, brief_id=brief.id, export_format="pdf", edition=edition, output_dir=output_dir
    )
    assert result.path.is_file()
    data = result.path.read_bytes()
    assert data.startswith(b"%PDF-1.")
    assert data.rstrip().endswith(b"%%EOF")
    reader = PdfReader(io.BytesIO(data))
    assert len(reader.pages) >= 2
    text = "".join(page.extract_text() or "" for page in reader.pages)
    assert "情报简报" in text
    assert "2026-W44" in text
    assert result.media_type == "application/pdf"


def test_pdf_contains_the_section_headings(session, brief, output_dir):
    result = build_export(
        session, brief_id=brief.id, export_format="pdf", edition="staff", output_dir=output_dir
    )
    text = "".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(result.payload)).pages)
    flat = text.replace("\n", "")
    for heading in ("补贴申报", "资质认定", "税收优惠", "行业动态", "活动通知"):
        assert heading in flat


def test_export_is_logged_with_size_and_digest(session, brief, output_dir):
    build_export(session, brief_id=brief.id, export_format="md", edition="staff", output_dir=output_dir)
    build_export(session, brief_id=brief.id, export_format="pdf", edition="public", output_dir=output_dir)
    session.commit()
    logs = list(session.query(ExportLog).filter(ExportLog.brief_id == brief.id))
    assert len(logs) == 2
    assert {log.edition for log in logs} == {"staff", "public"}
    assert {log.export_format for log in logs} == {"md", "pdf"}
    for log in logs:
        assert log.byte_size > 500
        assert len(log.sha256) == 64


def test_brief_records_both_export_paths(session, brief, output_dir):
    build_export(session, brief_id=brief.id, export_format="md", edition="staff", output_dir=output_dir)
    build_export(session, brief_id=brief.id, export_format="pdf", edition="public", output_dir=output_dir)
    session.refresh(brief)
    assert brief.staff_export_path and brief.staff_export_path.endswith("2026-W44-staff.md")
    assert brief.public_export_path and brief.public_export_path.endswith("2026-W44-public.pdf")


def test_unknown_format_and_edition_are_rejected(session, brief, output_dir):
    with pytest.raises(ExportFailure) as fmt_error:
        build_export(session, brief_id=brief.id, export_format="docx", edition="staff", output_dir=output_dir)
    assert fmt_error.value.code == "unsupported_format"

    with pytest.raises(ExportFailure) as ed_error:
        build_export(session, brief_id=brief.id, export_format="md", edition="member", output_dir=output_dir)
    assert ed_error.value.code == "unsupported_edition"

    with pytest.raises(ExportFailure) as missing:
        build_export(session, brief_id=uuid.uuid4(), export_format="md", edition="staff", output_dir=output_dir)
    assert missing.value.code == "brief_not_found"


def test_missing_font_raises_a_clear_error(monkeypatch, tmp_path):
    """With no usable font anywhere, the error must name the environment variable."""
    import weekly_intel_brief.service.render as render_module

    monkeypatch.delenv("WIB_PDF_FONT", raising=False)
    monkeypatch.setattr(render_module, "FONT_CANDIDATES", ())
    with pytest.raises(ExportError) as exc:
        render_module.resolve_font(str(tmp_path / "absent-font.ttf"))
    assert "WIB_PDF_FONT" in str(exc.value)

    assert parse_format("PDF").value == "pdf"
    assert parse_edition("STAFF").value == "staff"


def test_export_of_a_draft_brief_leaves_status_untouched(session, brief, output_dir):
    build_export(session, brief_id=brief.id, export_format="pdf", edition="public", output_dir=output_dir)
    session.refresh(brief)
    assert brief.status == "draft"
