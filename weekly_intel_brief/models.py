"""SQLAlchemy 2.0 ORM models.

Every business table carries the platform-wide columns: id (UUID), org_id, site_id,
created_at, created_by, updated_at, deleted_at (soft delete).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .domain.policy import BriefStatus, Edition, ItemKind, PolicyType


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class OrgScopedMixin:
    """Columns shared by every business table in this service."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), default=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MemberOrg(Base, OrgScopedMixin):
    """A member enterprise (fictional in this repository)."""

    __tablename__ = "intel_member_orgs"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    industry_tag: Mapped[str | None] = mapped_column(String(60), nullable=True)
    region_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    scale_tag: Mapped[str | None] = mapped_column(String(40), nullable=True)

    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_member_org_name"),)


class IntelItem(Base, OrgScopedMixin):
    """An approved intel item: a policy notice, an industry update or an event notice."""

    __tablename__ = "intel_items"

    item_kind: Mapped[str] = mapped_column(String(16), nullable=False, default=ItemKind.POLICY.value)
    policy_type: Mapped[str] = mapped_column(String(32), nullable=False, default=PolicyType.OTHER.value)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_on: Mapped[date] = mapped_column(Date, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    applies_to: Mapped[str] = mapped_column(Text, nullable=False, default="")
    key_conditions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    deadline_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    matched_org_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid(as_uuid=True)), nullable=False, default=list
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    # 150 characters is the hard cap for the brief summary column rendered downstream.
    summary_char_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=150)

    entries: Mapped[list["BriefEntry"]] = relationship(back_populates="item")

    __table_args__ = (
        CheckConstraint(
            "item_kind in ('policy','industry','event')", name="ck_intel_items_kind"
        ),
        Index("ix_intel_items_approved_at", "org_id", "approved_at"),
        Index("ix_intel_items_deadline", "org_id", "deadline_on"),
    )


class IntelBrief(Base, OrgScopedMixin):
    """One weekly brief edition (issue_no such as 2026-W45)."""

    __tablename__ = "intel_briefs"

    issue_no: Mapped[str] = mapped_column(String(12), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=BriefStatus.DRAFT.value)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    generated_by_job: Mapped[str | None] = mapped_column(String(64), nullable=True)
    staff_export_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    public_export_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    entries: Mapped[list["BriefEntry"]] = relationship(
        back_populates="brief", cascade="all, delete-orphan", order_by="BriefEntry.position"
    )
    exclusions: Mapped[list["BriefExclusion"]] = relationship(
        back_populates="brief", cascade="all, delete-orphan", order_by="BriefExclusion.source_key"
    )
    reviews: Mapped[list["BriefReview"]] = relationship(
        back_populates="brief", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("org_id", "issue_no", name="uq_intel_briefs_org_issue"),
        CheckConstraint(
            "status in ('draft','approved','published')", name="ck_intel_briefs_status"
        ),
        Index("ix_intel_briefs_period", "org_id", "period_start"),
    )


class BriefEntry(Base, OrgScopedMixin):
    """A briefing entry: a snapshot of one intel item placed in a section slot."""

    __tablename__ = "intel_brief_entries"

    brief_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("intel_items.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    section_code: Mapped[str] = mapped_column(String(32), nullable=False)
    section_title: Mapped[str] = mapped_column(String(60), nullable=False)
    section_order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    published_on: Mapped[date] = mapped_column(Date, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    applies_to: Mapped[str] = mapped_column(Text, nullable=False, default="")
    key_conditions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    deadline_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    matched_org_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid(as_uuid=True)), nullable=False, default=list
    )

    brief: Mapped[IntelBrief] = relationship(back_populates="entries")
    item: Mapped[IntelItem] = relationship(back_populates="entries")

    __table_args__ = (
        UniqueConstraint("brief_id", "item_id", name="uq_brief_entries_item"),
        UniqueConstraint("brief_id", "position", name="uq_brief_entries_position"),
        Index("ix_brief_entries_section", "brief_id", "section_order", "position"),
    )


class BriefExclusion(Base, OrgScopedMixin):
    """A rejected candidate plus the machine-readable reason it was dropped."""

    __tablename__ = "intel_brief_exclusions"

    brief_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("intel_items.id", ondelete="SET NULL"), nullable=True
    )
    source_key: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_text: Mapped[str] = mapped_column(Text, nullable=False)

    brief: Mapped[IntelBrief] = relationship(back_populates="exclusions")

    __table_args__ = (Index("ix_brief_exclusions_reason", "brief_id", "reason_code"),)


class BriefReview(Base, OrgScopedMixin):
    """Approval ledger: draft -> approved -> published, with the reviewer recorded."""

    __tablename__ = "intel_brief_reviews"

    brief_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[str] = mapped_column(String(16), nullable=False)
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    brief: Mapped[IntelBrief] = relationship(back_populates="reviews")


class ExportLog(Base, OrgScopedMixin):
    """One export call: which edition/format, which file, how many bytes."""

    __tablename__ = "intel_export_logs"

    brief_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False
    )
    edition: Mapped[str] = mapped_column(String(16), nullable=False)
    export_format: Mapped[str] = mapped_column(String(8), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    requested_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    __table_args__ = (
        CheckConstraint("edition in ('staff','public')", name="ck_export_logs_edition"),
        CheckConstraint("export_format in ('md','pdf')", name="ck_export_logs_format"),
    )


class BriefAuditMeta(Base):
    """Small key/value table used by operational checks (schema/version probes)."""

    __tablename__ = "intel_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
