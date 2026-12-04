"""weekly intel brief schema

Revision ID: 0001_weekly_intel_brief
Revises:
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_weekly_intel_brief"
down_revision = None
branch_labels = None
depends_on = None

COMMON = (
    sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
    sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
    sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
)


def upgrade() -> None:
    op.create_table(
        "intel_member_orgs",
        *COMMON,
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("short_name", sa.String(100), nullable=True),
        sa.Column("industry_tag", sa.String(60), nullable=True),
        sa.Column("region_code", sa.String(20), nullable=True),
        sa.Column("scale_tag", sa.String(40), nullable=True),
        sa.UniqueConstraint("org_id", "name", name="uq_member_org_name"),
    )
    op.create_index("ix_intel_member_orgs_org_id", "intel_member_orgs", ["org_id"])

    op.create_table(
        "intel_items",
        *COMMON,
        sa.Column("item_kind", sa.String(16), nullable=False, server_default="policy"),
        sa.Column("policy_type", sa.String(32), nullable=False, server_default="other"),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("publisher", sa.String(200), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("published_on", sa.Date(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("applies_to", sa.Text(), nullable=False, server_default=""),
        sa.Column("key_conditions", sa.Text(), nullable=False, server_default=""),
        sa.Column("deadline_on", sa.Date(), nullable=True),
        sa.Column("matched_org_ids", postgresql.ARRAY(sa.Uuid(as_uuid=True)), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("summary_char_limit", sa.Integer(), nullable=False, server_default="150"),
        sa.CheckConstraint("item_kind in ('policy','industry','event')", name="ck_intel_items_kind"),
    )
    op.create_index("ix_intel_items_org_id", "intel_items", ["org_id"])
    op.create_index("ix_intel_items_approved_at", "intel_items", ["org_id", "approved_at"])
    op.create_index("ix_intel_items_deadline", "intel_items", ["org_id", "deadline_on"])

    op.create_table(
        "intel_briefs",
        *COMMON,
        sa.Column("issue_no", sa.String(12), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("generated_by_job", sa.String(64), nullable=True),
        sa.Column("staff_export_path", sa.Text(), nullable=True),
        sa.Column("public_export_path", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("item_count", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("org_id", "issue_no", name="uq_intel_briefs_org_issue"),
        sa.CheckConstraint("status in ('draft','approved','published')", name="ck_intel_briefs_status"),
    )
    op.create_index("ix_intel_briefs_org_id", "intel_briefs", ["org_id"])
    op.create_index("ix_intel_briefs_period", "intel_briefs", ["org_id", "period_start"])

    op.create_table(
        "intel_brief_entries",
        *COMMON,
        sa.Column("brief_id", sa.Uuid(as_uuid=True), sa.ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("intel_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("section_code", sa.String(32), nullable=False),
        sa.Column("section_title", sa.String(60), nullable=False),
        sa.Column("section_order", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("publisher", sa.String(200), nullable=False),
        sa.Column("published_on", sa.Date(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("applies_to", sa.Text(), nullable=False, server_default=""),
        sa.Column("key_conditions", sa.Text(), nullable=False, server_default=""),
        sa.Column("deadline_on", sa.Date(), nullable=True),
        sa.Column("matched_org_ids", postgresql.ARRAY(sa.Uuid(as_uuid=True)), nullable=False),
        sa.UniqueConstraint("brief_id", "item_id", name="uq_brief_entries_item"),
        sa.UniqueConstraint("brief_id", "position", name="uq_brief_entries_position"),
    )
    op.create_index("ix_intel_brief_entries_org_id", "intel_brief_entries", ["org_id"])
    op.create_index("ix_brief_entries_section", "intel_brief_entries", ["brief_id", "section_order", "position"])

    op.create_table(
        "intel_brief_exclusions",
        *COMMON,
        sa.Column("brief_id", sa.Uuid(as_uuid=True), sa.ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("intel_items.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_key", sa.String(120), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("reason_code", sa.String(32), nullable=False),
        sa.Column("reason_text", sa.Text(), nullable=False),
    )
    op.create_index("ix_intel_brief_exclusions_org_id", "intel_brief_exclusions", ["org_id"])
    op.create_index("ix_brief_exclusions_reason", "intel_brief_exclusions", ["brief_id", "reason_code"])

    op.create_table(
        "intel_brief_reviews",
        *COMMON,
        sa.Column("brief_id", sa.Uuid(as_uuid=True), sa.ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_status", sa.String(16), nullable=False),
        sa.Column("to_status", sa.String(16), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_intel_brief_reviews_org_id", "intel_brief_reviews", ["org_id"])

    op.create_table(
        "intel_export_logs",
        *COMMON,
        sa.Column("brief_id", sa.Uuid(as_uuid=True), sa.ForeignKey("intel_briefs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("edition", sa.String(16), nullable=False),
        sa.Column("export_format", sa.String(8), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sha256", sa.String(64), nullable=False, server_default=""),
        sa.Column("requested_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint("edition in ('staff','public')", name="ck_export_logs_edition"),
        sa.CheckConstraint("export_format in ('md','pdf')", name="ck_export_logs_format"),
    )
    op.create_index("ix_intel_export_logs_org_id", "intel_export_logs", ["org_id"])

    op.create_table(
        "intel_meta",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
    )
    op.execute("INSERT INTO intel_meta (key, value) VALUES ('schema_version', '0001_weekly_intel_brief')")


def downgrade() -> None:
    for table in (
        "intel_meta",
        "intel_export_logs",
        "intel_brief_reviews",
        "intel_brief_exclusions",
        "intel_brief_entries",
        "intel_briefs",
        "intel_items",
        "intel_member_orgs",
    ):
        op.drop_table(table)
