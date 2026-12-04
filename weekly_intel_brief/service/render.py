"""Markdown and PDF rendering for the two brief editions.

The staff edition carries the matched member enterprises; the public edition must
never contain any member identifier, so it is rendered from an allow-list of
fields instead of by filtering an already rendered document.
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain.policy import Edition
from ..models import BriefEntry, IntelBrief, MemberOrg

PUBLIC_EDITION_NOTICE = "本刊为对外公开版，仅收录公开政策与行业信息。"
STAFF_EDITION_NOTICE = "本刊为员工版，含内部匹配信息，仅限内部使用，不得外发。"

# Field allow-lists. The public edition is built from this tuple only, so a new
# internal-only field can never leak by accident.
PUBLIC_FIELDS: tuple[str, ...] = (
    "title",
    "publisher",
    "published_on",
    "source_url",
    "summary",
    "applies_to",
    "conditions",
)
STAFF_FIELDS: tuple[str, ...] = (*PUBLIC_FIELDS, "matched_orgs")

FIELD_LABELS: dict[str, str] = {
    "title": "标题",
    "publisher": "发布机构",
    "published_on": "发布日期",
    "source_url": "原文链接",
    "summary": "摘要",
    "applies_to": "适用对象",
    "conditions": "关键条件与截止日期",
    "matched_orgs": "可能相关的会员",
}


class ExportError(RuntimeError):
    """Raised when an export cannot be produced (missing font, unknown format...)."""


@dataclass(frozen=True)
class SectionView:
    code: str
    title: str
    order: int
    entries: tuple[BriefEntry, ...]


@dataclass(frozen=True)
class BriefView:
    """Edition-specific projection of a brief, ready for both renderers."""

    issue_no: str
    title: str
    edition: Edition
    period_start: date
    period_end: date
    status: str
    sections: tuple[SectionView, ...]

    @property
    def entry_count(self) -> int:
        return sum(len(section.entries) for section in self.sections)

    @property
    def edition_label(self) -> str:
        return "员工版" if self.edition is Edition.STAFF else "对外版"


def group_sections(entries: Sequence[BriefEntry]) -> tuple[SectionView, ...]:
    buckets: dict[str, list[BriefEntry]] = {}
    meta: dict[str, tuple[str, int]] = {}
    for entry in entries:
        buckets.setdefault(entry.section_code, []).append(entry)
        meta.setdefault(entry.section_code, (entry.section_title, entry.section_order))
    ordered = sorted(buckets.items(), key=lambda item: meta[item[0]][1])
    return tuple(
        SectionView(
            code=code,
            title=meta[code][0],
            order=meta[code][1],
            entries=tuple(sorted(rows, key=lambda row: row.position)),
        )
        for code, rows in ordered
    )


def org_lookup(session: Session, org_id: object) -> dict[str, str]:
    """Map member uuid -> display name for one tenant."""
    stmt = select(MemberOrg).where(MemberOrg.org_id == org_id, MemberOrg.deleted_at.is_(None))
    return {str(member.id): member.name for member in session.scalars(stmt)}


def org_names(member_ids: Iterable[object], lookup: dict[str, str]) -> list[str]:
    names: list[str] = []
    for member_id in member_ids:
        key = str(member_id)
        name = lookup.get(key)
        if name and name not in names:
            names.append(name)
    return names


def build_view(
    brief: IntelBrief,
    entries: Sequence[BriefEntry],
    *,
    edition: Edition,
    org_lookup: dict[str, str],
) -> BriefView:
    """Build the render view. Member names are resolved only for the staff edition."""
    view = BriefView(
        issue_no=brief.issue_no,
        title=brief.title,
        edition=edition,
        period_start=brief.period_start,
        period_end=brief.period_end,
        status=brief.status,
        sections=group_sections(entries),
    )
    return view


def entry_values(entry: BriefEntry, edition: Edition, org_lookup: dict[str, str]) -> list[tuple[str, str]]:
    """Return the (label, value) pairs this edition may display for one entry."""
    names = org_names(entry.matched_org_ids or [], org_lookup)
    conditions = entry.key_conditions.strip()
    if entry.deadline_on is not None:
        deadline = f"截止日期 {entry.deadline_on.isoformat()}"
        conditions = f"{conditions}；{deadline}" if conditions else deadline
    raw = {
        "title": entry.title,
        "publisher": entry.publisher,
        "published_on": entry.published_on.isoformat(),
        "source_url": entry.source_url,
        "summary": entry.summary,
        "applies_to": entry.applies_to,
        "conditions": conditions,
        "matched_orgs": "、".join(names) if names else "暂无匹配会员",
    }
    fields = STAFF_FIELDS if edition is Edition.STAFF else PUBLIC_FIELDS
    return [(FIELD_LABELS[key], str(raw[key])) for key in fields]


def render_markdown(view: BriefView, *, org_lookup: dict[str, str]) -> str:
    notice = STAFF_EDITION_NOTICE if view.edition is Edition.STAFF else PUBLIC_EDITION_NOTICE
    lines: list[str] = []
    lines.append(f"# {view.title}（{view.edition_label}）")
    lines.append("")
    lines.append(f"> 期号：{view.issue_no}")
    lines.append(f"> 收录周期：{view.period_start.isoformat()} 至 {view.period_end.isoformat()}")
    lines.append(f"> 条目数：{view.entry_count}")
    lines.append(f"> 版本：{view.edition_label}｜状态：{view.status}")
    lines.append("")
    lines.append(notice)
    lines.append("")
    if view.entry_count == 0:
        lines.append("本期没有符合收录条件的条目。")
        lines.append("")
    cn_numbers = "一二三四五六七八九十"
    for index, section in enumerate(view.sections):
        marker = cn_numbers[index] if index < len(cn_numbers) else str(index + 1)
        lines.append(f"## {marker}、{section.title}（{len(section.entries)} 条）")
        lines.append("")
        for order, entry in enumerate(section.entries, start=1):
            lines.append(f"### {order}. {entry.title}")
            lines.append("")
            for label, value in entry_values(entry, view.edition, org_lookup):
                if label == "原文链接":
                    lines.append(f"- {label}：<{value}>")
                else:
                    lines.append(f"- {label}：{value}")
            lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("本期简报由情报编排任务生成，经主管审批后方可使用；系统不直接向会员推送。")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- PDF


FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/SourceHanSansCN-Normal.ttf",
    "C:/Windows/Fonts/NotoSansSC-VF.ttf",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/Deng.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
)


def resolve_font(explicit: str | None = None) -> str:
    """Locate an embeddable CJK TrueType font; raise when none is installed."""
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    env_font = os.environ.get("WIB_PDF_FONT")
    if env_font:
        candidates.append(env_font)
    candidates.extend(FONT_CANDIDATES)
    for path in candidates:
        if path and Path(path).is_file():
            return path
    raise ExportError(
        "no CJK font found; set WIB_PDF_FONT to an absolute .ttf/.ttc path "
        "(for example a Source Han Sans or Noto Sans CJK file)"
    )


def _escape(text: str) -> str:
    """Escape the four characters ReportLab's mini-markup treats specially."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def render_pdf(
    view: BriefView,
    *,
    org_lookup: dict[str, str],
    font_path: str | None = None,
    generated_at: str | None = None,
) -> bytes:
    """Render the brief to PDF bytes using ReportLab (offline, no remote service)."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import (
            KeepTogether,
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
        )
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise ExportError("reportlab is required for PDF export") from exc

    resolved = resolve_font(font_path)
    font_name = "BriefCJK"
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font_name, resolved))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"{view.issue_no} {view.edition_label}",
        author="intel-brief-service",
        subject="weekly intelligence brief",
    )
    base = getSampleStyleSheet()
    styles = {
        "h1": ParagraphStyle("h1", parent=base["Title"], fontName=font_name, fontSize=18, leading=24),
        "meta": ParagraphStyle("meta", parent=base["Normal"], fontName=font_name, fontSize=9, leading=13, textColor=colors.HexColor("#444444")),
        "section": ParagraphStyle("section", parent=base["Heading2"], fontName=font_name, fontSize=13, leading=18, spaceBefore=10, spaceAfter=6, textColor=colors.HexColor("#1a3d6d")),
        "entry": ParagraphStyle("entry", parent=base["Heading3"], fontName=font_name, fontSize=11, leading=15, spaceBefore=8, spaceAfter=2),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName=font_name, fontSize=9.5, leading=14, alignment=TA_LEFT),
    }

    story: list[object] = []
    story.append(Paragraph(_escape(f"{view.title}（{view.edition_label}）"), styles["h1"]))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_escape(f"期号：{view.issue_no}"), styles["meta"]))
    story.append(
        Paragraph(
            _escape(f"收录周期：{view.period_start.isoformat()} 至 {view.period_end.isoformat()}｜条目数：{view.entry_count}"),
            styles["meta"],
        )
    )
    story.append(Paragraph(_escape(f"版本：{view.edition_label}｜状态：{view.status}"), styles["meta"]))
    if generated_at:
        story.append(Paragraph(_escape(f"生成时间（UTC）：{generated_at}"), styles["meta"]))
    story.append(Spacer(1, 8))
    notice = STAFF_EDITION_NOTICE if view.edition is Edition.STAFF else PUBLIC_EDITION_NOTICE
    story.append(Paragraph(_escape(notice), styles["body"]))
    story.append(Spacer(1, 6))

    if view.entry_count == 0:
        story.append(Paragraph(_escape("本期没有符合收录条件的条目。"), styles["body"]))

    for section in view.sections:
        story.append(Paragraph(_escape(f"{section.title}（{len(section.entries)} 条）"), styles["section"]))
        for order, entry in enumerate(section.entries, start=1):
            block: list[object] = [Paragraph(_escape(f"{order}. {entry.title}"), styles["entry"])]
            for label, value in entry_values(entry, view.edition, org_lookup):
                block.append(Paragraph(_escape(f"{label}：{value}"), styles["body"]))
            block.append(Spacer(1, 6))
            story.append(KeepTogether(block))

    def _footer(canvas, document) -> None:
        canvas.saveState()
        canvas.setFont(font_name, 8)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(20 * mm, 12 * mm, f"{view.issue_no} {view.edition_label}")
        canvas.drawRightString(A4[0] - 20 * mm, 12 * mm, f"第 {document.page} 页")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


def pdf_page_count(data: bytes) -> int:
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(data)).pages)


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)
