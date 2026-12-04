"""Request/response models for the brief API."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ComposeRequest(BaseModel):
    issue_no: str | None = Field(default=None, description="ISO issue number such as 2026-W45")
    org_id: uuid.UUID | None = None
    site_id: uuid.UUID | None = None


class EntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    section_code: str
    section_title: str
    title: str
    publisher: str
    published_on: date
    source_url: str
    summary: str
    applies_to: str
    key_conditions: str
    deadline_on: date | None
    matched_org_ids: list[uuid.UUID] = []


class ExclusionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_key: str
    title: str
    reason_code: str
    reason_text: str


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str
    to_status: str
    reviewer_id: uuid.UUID
    note: str | None
    decided_at: datetime


class BriefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    issue_no: str
    title: str
    status: str
    period_start: date
    period_end: date
    item_count: int
    generated_at: datetime
    generated_by_job: str | None
    staff_export_path: str | None
    public_export_path: str | None
    published_at: datetime | None
    entries: list[EntryOut] = []
    exclusions: list[ExclusionOut] = []


class BriefSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    issue_no: str
    title: str
    status: str
    period_start: date
    period_end: date
    item_count: int
    generated_at: datetime


class ComposeResponse(BaseModel):
    brief: BriefSummaryOut
    candidates: int
    included: int
    excluded: int
    by_reason: dict[str, int]


class ApprovalRequest(BaseModel):
    reviewer_id: uuid.UUID | None = None
    note: str | None = None


class ExportMeta(BaseModel):
    brief_id: uuid.UUID
    issue_no: str
    edition: str
    export_format: str
    path: str
    byte_size: int
    sha256: str
    entry_count: int
    pages: int | None = None


class JobRunOut(BaseModel):
    issue_no: str
    brief_id: uuid.UUID
    included: int
    excluded: int
    by_reason: dict[str, int]
    staff_md: str
    staff_pdf: str
    public_md: str
    public_pdf: str
