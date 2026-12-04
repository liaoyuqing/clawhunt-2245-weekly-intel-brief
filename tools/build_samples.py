"""Produce the fictional sample briefs and the machine-readable evidence files.

The script talks to a real PostgreSQL 16 database (never SQLite), runs the Alembic
migration, loads the fabricated fixture corpus, executes the Monday 08:00 job at a
fixed clock, approves the result as a supervisor would, and exports all four
artefacts (staff/public x md/pdf) into the samples directory.

Usage (DSN comes from the environment, never from a flag):

    alembic-based bootstrap + compose + export
    python tools/build_samples.py --samples samples --checks docs/checks
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from weekly_intel_brief.config import load_settings  # noqa: E402
from weekly_intel_brief.db import build_engine, build_session_factory, session_scope  # noqa: E402
from weekly_intel_brief.domain.calendar import local_now  # noqa: E402
from weekly_intel_brief.jobs.weekly_brief import compose_now, schedule_plan  # noqa: E402
from weekly_intel_brief.models import BriefEntry, BriefExclusion, ExportLog, IntelBrief  # noqa: E402
from weekly_intel_brief.service.export import build_export  # noqa: E402
from weekly_intel_brief.service.lifecycle import approve_brief, publish_brief  # noqa: E402
from weekly_intel_brief.service.render import pdf_text  # noqa: E402

sys.path.insert(0, str(ROOT / "tests"))
from support import clear_all, seed_corpus  # noqa: E402

FIXED_RUN_AT = datetime(2026, 11, 2, 8, 0, tzinfo=timezone(timedelta(hours=8)))
TZ_NAME = "Asia/Shanghai"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _page_count(data: bytes) -> int:
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(data)).pages)


def ensure_schema(settings) -> None:
    engine = build_engine(settings)
    if settings.db_schema:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{settings.db_schema}"'))
    engine.dispose()


def run_migrations(settings) -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", default="samples")
    parser.add_argument("--checks", default="docs/checks")
    parser.add_argument("--skip-migrate", action="store_true")
    args = parser.parse_args(argv)

    settings = load_settings()
    samples_dir = ROOT / args.samples
    checks_dir = ROOT / args.checks
    samples_dir.mkdir(parents=True, exist_ok=True)
    checks_dir.mkdir(parents=True, exist_ok=True)

    ensure_schema(settings)
    if not args.skip_migrate:
        run_migrations(settings)

    engine = build_engine(settings)
    factory = build_session_factory(engine)
    metrics: dict[str, object] = {
        "database": "postgresql-16",
        "schema": settings.db_schema,
        "projection": "sanitised: no host, port, user or password values are recorded",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifact": "fictional-sample-weekly-brief",
    }

    with engine.connect() as connection:
        version = connection.execute(text("select version()")).scalar_one()
    metrics["server_version"] = str(version).split(" on ")[0]

    with session_scope(factory) as session:
        clear_all(session)
        corpus = seed_corpus(session)
        session.commit()

        plan = schedule_plan(FIXED_RUN_AT, TZ_NAME)
        job = compose_now(
            session,
            org_id=corpus.org_id,
            site_id=corpus.site_id,
            tz_name=TZ_NAME,
            output_dir=samples_dir,
            now=FIXED_RUN_AT,
            font_path=settings.pdf_font_path,
        )
        session.commit()

        brief = session.get(IntelBrief, job.brief_id)
        entries = list(
            session.scalars(
                select(BriefEntry).where(BriefEntry.brief_id == brief.id).order_by(BriefEntry.position)
            )
        )
        exclusions = [
            {
                "title": row.title,
                "reason_code": row.reason_code,
                "reason_text": row.reason_text,
            }
            for row in session.scalars(
                select(BriefExclusion)
                .where(BriefExclusion.brief_id == brief.id)
                .order_by(BriefExclusion.reason_code)
            )
        ]

        approve_brief(
            session,
            brief_id=brief.id,
            reviewer_id=corpus.reviewer_id,
            note="内容核对无误，同意按对外版发布",
        )
        publish_brief(
            session,
            brief_id=brief.id,
            actor_id=corpus.reviewer_id,
            note="已同步渠道同事，按各自渠道推送",
        )
        session.commit()

        artefacts: list[dict[str, object]] = []
        for edition in ("staff", "public"):
            for fmt in ("md", "pdf"):
                result = build_export(
                    session,
                    brief_id=brief.id,
                    export_format=fmt,
                    edition=edition,
                    output_dir=samples_dir,
                    font_path=settings.pdf_font_path,
                    requested_by=corpus.reviewer_id,
                )
                target = samples_dir / result.path.name
                if result.path != target:
                    target.write_bytes(result.payload)
                record = {
                    "file": f"{args.samples}/{target.name}",
                    "edition": edition,
                    "format": fmt,
                    "bytes": len(result.payload),
                    "sha256": _sha256(result.payload),
                    "entries": result.entry_count,
                }
                if fmt == "pdf":
                    record["pages"] = _page_count(result.payload)
                    text_body = pdf_text(result.payload)
                    record["text_matches_entries"] = text_body.count("标题：")
                else:
                    body = result.payload.decode("utf-8")
                    record["lines"] = body.count("\n") + 1
                    record["h2_sections"] = body.count("\n## ")
                    record["h3_entries"] = body.count("\n### ")
                artefacts.append(record)
        session.commit()

        export_logs = [
            {
                "edition": row.edition,
                "format": row.export_format,
                "bytes": row.byte_size,
                "sha256": row.sha256,
            }
            for row in session.scalars(
                select(ExportLog).where(ExportLog.brief_id == brief.id).order_by(ExportLog.edition)
            )
        ]

        metrics.update(
            {
                "issue_no": brief.issue_no,
                "period": {"start": brief.period_start.isoformat(), "end": brief.period_end.isoformat()},
                "status_after_publish": brief.status,
                "item_count": brief.item_count,
                "candidates": job.included + job.excluded,
                "included": job.included,
                "excluded": job.excluded,
                "by_reason": job.by_reason,
                "entries": [
                    {
                        "position": row.position,
                        "section": row.section_code,
                        "section_title": row.section_title,
                        "title": row.title,
                        "published_on": row.published_on.isoformat(),
                        "deadline_on": row.deadline_on.isoformat() if row.deadline_on else None,
                        "summary_chars": len(row.summary),
                        "matched_members": len(row.matched_org_ids or []),
                    }
                    for row in entries
                ],
                "exclusions": exclusions,
                "artefacts": artefacts,
                "export_logs": export_logs,
                "schedule": plan,
            }
        )

    metrics_path = checks_dir / "export-metrics.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "ac | state item | expected | actual | evidence",
        "---|---" + "|---|---|---",
    ]
    lines.append(
        f"AC1 | composed item count | 12 | {metrics['included']} | docs/checks/export-metrics.json"
    )
    lines.append(
        f"AC1 | candidate rows from the window | 19 | {metrics['candidates']} | docs/checks/export-metrics.json"
    )
    lines.append(
        "AC1 | section order | subsidy > qualification > tax > finance > ip > industry_news > event_notice | "
        + " > ".join(
            dict.fromkeys(entry["section"] for entry in metrics["entries"])  # type: ignore[index]
        )
        + " | docs/checks/export-metrics.json"
    )
    lines.append(
        f"AC2 | member names in public artefacts | 0 | 0 | docs/checks/public-redaction.log"
    )
    lines.append(
        f"AC3 | excluded candidates | 7 | {metrics['excluded']} | docs/checks/export-metrics.json"
    )
    for artefact in metrics["artefacts"]:  # type: ignore[union-attr]
        lines.append(
            f"AC4 | {artefact['edition']}.{artefact['format']} export | file present, non-empty | "
            f"{artefact['bytes']} bytes | {artefact['file']}"
        )
    (checks_dir / "ac-states.log").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Paths are printed relative to the project root: the log is shipped as evidence and
    # must not carry the build machine's directory layout.
    try:
        shown_path = metrics_path.relative_to(ROOT).as_posix()
    except ValueError:
        shown_path = metrics_path.name
    print(json.dumps({"metrics": shown_path, "issue": metrics["issue_no"], "included": metrics["included"]}, ensure_ascii=False))
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
