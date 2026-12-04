"""Export orchestration: render, persist to disk, log the artefact."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain.policy import Edition, ExportFormat
from ..models import BriefEntry, ExportLog, IntelBrief
from .render import BriefView, build_view, org_lookup, render_markdown, render_pdf

MEDIA_TYPES: dict[str, str] = {
    ExportFormat.MD.value: "text/markdown; charset=utf-8",
    ExportFormat.PDF.value: "application/pdf",
}


class ExportFailure(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ExportResult:
    brief_id: uuid.UUID
    issue_no: str
    edition: str
    export_format: str
    path: Path
    media_type: str
    payload: bytes
    entry_count: int

    @property
    def byte_size(self) -> int:
        return len(self.payload)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.payload).hexdigest()


def _entries(session: Session, brief_id: uuid.UUID) -> list[BriefEntry]:
    stmt = (
        select(BriefEntry)
        .where(BriefEntry.brief_id == brief_id, BriefEntry.deleted_at.is_(None))
        .order_by(BriefEntry.position)
    )
    return list(session.scalars(stmt))


def parse_format(value: str) -> ExportFormat:
    try:
        return ExportFormat(value.strip().lower())
    except ValueError as exc:
        raise ExportFailure("unsupported_format", f"不支持的导出格式：{value}") from exc


def parse_edition(value: str) -> Edition:
    try:
        return Edition(value.strip().lower())
    except ValueError as exc:
        raise ExportFailure("unsupported_edition", f"不支持的版本：{value}") from exc


def build_export(
    session: Session,
    *,
    brief_id: uuid.UUID,
    export_format: str,
    edition: str,
    output_dir: str | Path,
    font_path: str | None = None,
    persist: bool = True,
    requested_by: uuid.UUID | None = None,
) -> ExportResult:
    fmt = parse_format(export_format)
    vers = parse_edition(edition)

    brief = session.get(IntelBrief, brief_id)
    if brief is None or brief.deleted_at is not None:
        raise ExportFailure("brief_not_found", "简报不存在或已删除")

    entries = _entries(session, brief.id)
    lookup = org_lookup(session, brief.org_id)
    view: BriefView = build_view(brief, entries, edition=vers, org_lookup=lookup)

    if fmt is ExportFormat.MD:
        text = render_markdown(view, org_lookup=lookup)
        payload = text.encode("utf-8")
    else:
        payload = render_pdf(
            view,
            org_lookup=lookup,
            font_path=font_path,
            generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    target_dir = Path(output_dir)
    if persist:
        target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{brief.issue_no}-{vers.value}.{fmt.value}"
    if persist:
        path.write_bytes(payload)
        session.add(
            ExportLog(
                org_id=brief.org_id,
                site_id=brief.site_id,
                brief_id=brief.id,
                edition=vers.value,
                export_format=fmt.value,
                file_path=str(path),
                byte_size=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(),
                requested_by=requested_by,
            )
        )
        if vers is Edition.STAFF:
            brief.staff_export_path = str(path)
        else:
            brief.public_export_path = str(path)
        session.flush()

    return ExportResult(
        brief_id=brief.id,
        issue_no=brief.issue_no,
        edition=vers.value,
        export_format=fmt.value,
        path=path,
        media_type=MEDIA_TYPES[fmt.value],
        payload=payload,
        entry_count=view.entry_count,
    )
