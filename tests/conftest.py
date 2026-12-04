"""Pytest fixtures bound to a real PostgreSQL 16 instance.

The DSN is read from WIB_TEST_DATABASE_URL (never hard-coded). Tests fail loudly
when it is missing instead of silently falling back to a fake engine.
"""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import text

from weekly_intel_brief.db import build_session_factory
from weekly_intel_brief.models import Base
from weekly_intel_brief.db import build_engine

from .support import Corpus, clear_all, seed_corpus

TEST_DSN_ENV = "WIB_TEST_DATABASE_URL"
# Every run gets its own schema so parallel runs (or a rerun next to a stale one) never
# drop tables under each other. Override with WIB_TEST_SCHEMA when a fixed name is wanted.
TEST_SCHEMA = os.environ.get("WIB_TEST_SCHEMA") or f"wib_test_t2245_{os.getpid()}"


@pytest.fixture(scope="session")
def test_settings():
    dsn = os.environ.get(TEST_DSN_ENV)
    if not dsn:
        pytest.fail(
            f"{TEST_DSN_ENV} is not set; point it at a PostgreSQL 16 database "
            "(this suite never falls back to SQLite or a stub)"
        , pytrace=False)
    from weekly_intel_brief.config import Settings

    return Settings(
        database_url=dsn,
        db_schema=TEST_SCHEMA,
        redis_url=os.environ.get("WIB_REDIS_URL"),
        brief_timezone="Asia/Shanghai",
        output_dir=os.environ.get("WIB_OUTPUT_DIR", "var/exports"),
        pdf_font_path=os.environ.get("WIB_PDF_FONT"),
        job_token=None,
        default_org_id=None,
        default_site_id=None,
    )


@pytest.fixture(scope="session")
def engine(test_settings):
    eng = build_engine(test_settings)
    with eng.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{TEST_SCHEMA}"'))
        connection.execute(text(f'SET search_path TO "{TEST_SCHEMA}", public'))
        Base.metadata.drop_all(bind=connection)
        Base.metadata.create_all(bind=connection)
    yield eng
    with eng.begin() as connection:
        connection.execute(text(f'DROP SCHEMA IF EXISTS "{TEST_SCHEMA}" CASCADE'))
    eng.dispose()


@pytest.fixture(scope="session")
def session_factory(engine):
    return build_session_factory(engine)


@pytest.fixture()
def session(session_factory):
    db = session_factory()
    try:
        clear_all(db)
        db.commit()
        yield db
    finally:
        db.rollback()
        db.close()


@pytest.fixture()
def corpus(session) -> Corpus:
    data = seed_corpus(session)
    session.commit()
    return data


@pytest.fixture()
def output_dir(tmp_path):
    target = tmp_path / "exports"
    target.mkdir(parents=True, exist_ok=True)
    return target
