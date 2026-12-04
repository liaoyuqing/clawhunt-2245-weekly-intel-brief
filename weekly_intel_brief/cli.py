"""Command line entry points: compose, export, schedule preview."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path

from .config import Settings, load_settings
from .db import build_engine, build_session_factory, session_scope
from .domain.calendar import local_now, window_for_issue
from .jobs.weekly_brief import compose_now, schedule_plan
from .service.compose import compose_brief
from .service.export import build_export


def _settings(args: argparse.Namespace) -> Settings:
    settings = load_settings()
    if getattr(args, "output_dir", None):
        settings = type(settings)(**{**settings.__dict__, "output_dir": args.output_dir})
    return settings


def cmd_schedule(args: argparse.Namespace) -> int:
    settings = _settings(args)
    plan = schedule_plan(local_now(settings.brief_timezone), settings.brief_timezone)
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


def cmd_compose(args: argparse.Namespace) -> int:
    settings = _settings(args)
    if not settings.default_org_id or not settings.default_site_id:
        print("WIB_ORG_ID and WIB_SITE_ID must be set", file=sys.stderr)
        return 2
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    org_id = uuid.UUID(settings.default_org_id)
    site_id = uuid.UUID(settings.default_site_id)
    with session_scope(factory) as session:
        if args.issue:
            window = window_for_issue(args.issue)
            result = compose_brief(
                session,
                org_id=org_id,
                site_id=site_id,
                window=window,
                today=local_now(settings.brief_timezone).date(),
                tz_name=settings.brief_timezone,
                job_id="cli:compose",
            )
            payload = {
                "issue_no": result.brief.issue_no,
                "brief_id": str(result.brief.id),
                "included": result.stats.included,
                "excluded": result.stats.excluded,
                "by_reason": result.stats.by_reason,
            }
        else:
            job = compose_now(
                session,
                org_id=org_id,
                site_id=site_id,
                tz_name=settings.brief_timezone,
                output_dir=settings.output_dir,
                now=datetime.fromisoformat(args.now) if args.now else None,
                font_path=settings.pdf_font_path,
            )
            payload = job.as_dict()
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    settings = _settings(args)
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    with session_scope(factory) as session:
        result = build_export(
            session,
            brief_id=uuid.UUID(args.brief_id),
            export_format=args.format,
            edition=args.edition,
            output_dir=settings.output_dir,
            font_path=settings.pdf_font_path,
        )
    print(
        json.dumps(
            {
                "path": str(result.path),
                "bytes": result.byte_size,
                "sha256": result.sha256,
                "entries": result.entry_count,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="weekly-intel-brief", description="Weekly intelligence brief")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sched = sub.add_parser("schedule", help="print the next scheduled run")
    p_sched.add_argument("--output-dir")
    p_sched.set_defaults(func=cmd_schedule)

    p_compose = sub.add_parser("compose", help="compose a brief and pre-render exports")
    p_compose.add_argument("--issue", help="issue number such as 2026-W45")
    p_compose.add_argument("--now", help="ISO timestamp used instead of the wall clock")
    p_compose.add_argument("--output-dir")
    p_compose.set_defaults(func=cmd_compose)

    p_export = sub.add_parser("export", help="export one brief")
    p_export.add_argument("--brief-id", required=True)
    p_export.add_argument("--format", choices=["md", "pdf"], default="md")
    p_export.add_argument("--edition", choices=["staff", "public"], default="staff")
    p_export.add_argument("--output-dir")
    p_export.set_defaults(func=cmd_export)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
