"""Shared helpers: load the fictional fixture corpus into PostgreSQL."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from weekly_intel_brief.models import (
    BriefEntry,
    BriefExclusion,
    BriefReview,
    ExportLog,
    IntelBrief,
    IntelItem,
    MemberOrg,
)

ROOT = Path(__file__).resolve().parents[1]
SEED_PATH = ROOT / "fixtures" / "seed.json"


def load_seed() -> dict[str, Any]:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


@dataclass
class Corpus:
    seed: dict[str, Any]
    org_id: uuid.UUID
    site_id: uuid.UUID
    actor_id: uuid.UUID
    reviewer_id: uuid.UUID
    members: list[MemberOrg]
    items: list[IntelItem]

    @property
    def member_names(self) -> list[str]:
        return [member.name for member in self.members]

    @property
    def approved_items(self) -> list[IntelItem]:
        return [item for item in self.items if item.approved_at is not None and item.deleted_at is None]


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def clear_all(session: Session) -> None:
    for model in (ExportLog, BriefReview, BriefExclusion, BriefEntry, IntelBrief, IntelItem, MemberOrg):
        session.execute(delete(model))
    session.flush()


def seed_corpus(session: Session) -> Corpus:
    seed = load_seed()
    org_id = uuid.UUID(seed["org_id"])
    site_id = uuid.UUID(seed["site_id"])
    actor_id = uuid.UUID(seed["actor_id"])
    reviewer_id = uuid.UUID(seed["reviewer_id"])

    members: list[MemberOrg] = []
    for row in seed["members"]:
        member = MemberOrg(
            id=uuid.UUID(row["id"]),
            org_id=org_id,
            site_id=site_id,
            name=row["name"],
            short_name=row["short_name"],
            industry_tag=row["industry_tag"],
            region_code=row["region_code"],
            scale_tag=row["scale_tag"],
            created_by=actor_id,
        )
        session.add(member)
        members.append(member)

    items: list[IntelItem] = []
    for row in seed["items"]:
        item = IntelItem(
            id=uuid.UUID(row["id"]),
            org_id=org_id,
            site_id=site_id,
            item_kind=row["item_kind"],
            policy_type=row["policy_type"],
            title=row["title"],
            publisher=row["publisher"],
            source_url=row["source_url"],
            published_on=date.fromisoformat(row["published_on"]),
            summary=row["summary"],
            applies_to=row["applies_to"],
            key_conditions=row["key_conditions"],
            deadline_on=date.fromisoformat(row["deadline_on"]) if row["deadline_on"] else None,
            matched_org_ids=[uuid.UUID(value) for value in row["matched_org_ids"]],
            approved_at=_dt(row["approved_at"]),
            approved_by=uuid.UUID(row["approved_by"]) if row["approved_by"] else None,
            deleted_at=_dt(row.get("deleted_at")),
            created_by=actor_id,
        )
        session.add(item)
        items.append(item)

    prior = seed.get("prior_brief")
    if prior:
        brief = IntelBrief(
            org_id=org_id,
            site_id=site_id,
            issue_no=prior["issue_no"],
            period_start=date.fromisoformat(prior["period_start"]),
            period_end=date.fromisoformat(prior["period_end"]),
            status=prior["status"],
            title=prior["title"],
            generated_by_job="fixture:prior",
            created_by=actor_id,
            item_count=len(prior["item_ids"]),
        )
        session.add(brief)
        session.flush()
        by_id = {str(item.id): item for item in items}
        for position, item_id in enumerate(prior["item_ids"], start=1):
            item = by_id[item_id]
            session.add(
                BriefEntry(
                    org_id=org_id,
                    site_id=site_id,
                    brief_id=brief.id,
                    item_id=item.id,
                    position=position,
                    section_code=item.policy_type,
                    section_title=item.policy_type,
                    section_order=1,
                    title=item.title,
                    publisher=item.publisher,
                    published_on=item.published_on,
                    source_url=item.source_url or "",
                    summary=item.summary[:150],
                    applies_to=item.applies_to,
                    key_conditions=item.key_conditions,
                    deadline_on=item.deadline_on,
                    matched_org_ids=list(item.matched_org_ids or []),
                    created_by=actor_id,
                )
            )

    session.flush()
    return Corpus(
        seed=seed,
        org_id=org_id,
        site_id=site_id,
        actor_id=actor_id,
        reviewer_id=reviewer_id,
        members=members,
        items=items,
    )
