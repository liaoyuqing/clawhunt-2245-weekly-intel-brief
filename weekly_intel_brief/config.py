"""Configuration is read from environment variables only (no config files, no embedded secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


class ConfigError(RuntimeError):
    """Raised when a required environment variable is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    """Runtime settings resolved from the process environment."""

    database_url: str
    db_schema: str | None
    redis_url: str | None
    brief_timezone: str
    output_dir: str
    pdf_font_path: str | None
    job_token: str | None
    default_org_id: str | None
    default_site_id: str | None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        source = os.environ if env is None else env
        database_url = (source.get("WIB_DATABASE_URL") or "").strip()
        if not database_url:
            raise ConfigError("WIB_DATABASE_URL is required (SQLAlchemy PostgreSQL DSN)")
        schema = (source.get("WIB_DB_SCHEMA") or "").strip() or None
        if schema is not None and not schema.replace("_", "").isalnum():
            raise ConfigError("WIB_DB_SCHEMA must be a simple identifier")
        return cls(
            database_url=database_url,
            db_schema=schema,
            redis_url=(source.get("WIB_REDIS_URL") or "").strip() or None,
            brief_timezone=(source.get("WIB_BRIEF_TIMEZONE") or "Asia/Shanghai").strip(),
            output_dir=(source.get("WIB_OUTPUT_DIR") or "./var/exports").strip(),
            pdf_font_path=(source.get("WIB_PDF_FONT") or "").strip() or None,
            job_token=(source.get("WIB_JOB_TOKEN") or "").strip() or None,
            default_org_id=(source.get("WIB_ORG_ID") or "").strip() or None,
            default_site_id=(source.get("WIB_SITE_ID") or "").strip() or None,
        )


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    return Settings.from_env(env)
