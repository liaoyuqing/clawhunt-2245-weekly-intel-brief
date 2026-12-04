"""HTTP surface: compose, read, approve, publish and the export endpoint."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from weekly_intel_brief.api import create_app
from weekly_intel_brief.config import Settings

WINDOW_ISSUE = "2026-W44"


@pytest.fixture()
def client(session_factory, corpus, test_settings, output_dir):
    settings = Settings(
        database_url=test_settings.database_url,
        db_schema=test_settings.db_schema,
        redis_url=None,
        brief_timezone="Asia/Shanghai",
        output_dir=str(output_dir),
        pdf_font_path=test_settings.pdf_font_path,
        job_token=None,
        default_org_id=str(corpus.org_id),
        default_site_id=str(corpus.site_id),
    )
    app = create_app(settings=settings, session_factory=session_factory)
    with TestClient(app) as test_client:
        test_client.corpus = corpus  # type: ignore[attr-defined]
        yield test_client


def _compose(client) -> dict:
    corpus = client.corpus
    response = client.post(
        "/api/intel/briefs/compose",
        json={"issue_no": WINDOW_ISSUE},
        headers={"X-Actor-Id": str(corpus.actor_id)},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_health(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_compose_endpoint_returns_counts(client):
    payload = _compose(client)
    assert payload["brief"]["issue_no"] == WINDOW_ISSUE
    assert payload["brief"]["status"] == "draft"
    assert payload["included"] == 12
    assert payload["excluded"] == 7
    assert payload["by_reason"]["expired"] == 2


def test_duplicate_compose_returns_conflict(client):
    _compose(client)
    corpus = client.corpus
    second = client.post(
        "/api/intel/briefs/compose",
        json={"issue_no": WINDOW_ISSUE},
        headers={"X-Actor-Id": str(corpus.actor_id)},
    )
    assert second.status_code == 409


def test_list_and_detail(client):
    composed = _compose(client)
    brief_id = composed["brief"]["id"]
    listing = client.get("/api/intel/briefs").json()
    assert listing[0]["issue_no"] == WINDOW_ISSUE
    assert {row["issue_no"] for row in listing} == {"2026-S10", WINDOW_ISSUE}

    detail = client.get(f"/api/intel/briefs/{brief_id}").json()
    assert detail["item_count"] == 12
    assert len(detail["entries"]) == 12
    assert len(detail["exclusions"]) == 7
    assert detail["entries"][0]["position"] == 1


def test_export_markdown_staff(client):
    composed = _compose(client)
    brief_id = composed["brief"]["id"]
    response = client.get(f"/api/intel/briefs/{brief_id}/export?format=md&edition=staff")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["x-export-sha256"]
    body = response.text
    assert body.startswith("# ")
    assert "可能相关的会员" in body


def test_public_export_of_a_draft_is_refused(client):
    composed = _compose(client)
    brief_id = composed["brief"]["id"]
    response = client.get(f"/api/intel/briefs/{brief_id}/export?format=pdf&edition=public")
    assert response.status_code == 409
    assert "审批" in response.json()["detail"]


def test_export_pdf_public(client):
    composed = _compose(client)
    brief_id = composed["brief"]["id"]
    corpus = client.corpus
    approved = client.post(
        f"/api/intel/briefs/{brief_id}/approve",
        json={"note": "内容核对无误"},
        headers={"X-Actor-Id": str(corpus.reviewer_id)},
    )
    assert approved.status_code == 200, approved.text
    response = client.get(f"/api/intel/briefs/{brief_id}/export?format=pdf&edition=public")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-1.")
    assert b"%%EOF" in response.content[-1024:]


def test_export_rejects_bad_format(client):
    composed = _compose(client)
    brief_id = composed["brief"]["id"]
    response = client.get(f"/api/intel/briefs/{brief_id}/export?format=docx&edition=staff")
    assert response.status_code == 422


def test_approve_and_publish_flow(client):
    composed = _compose(client)
    brief_id = composed["brief"]["id"]
    corpus = client.corpus

    approved = client.post(
        f"/api/intel/briefs/{brief_id}/approve",
        json={"note": "同意发布"},
        headers={"X-Actor-Id": str(corpus.reviewer_id)},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    published = client.post(
        f"/api/intel/briefs/{brief_id}/publish",
        headers={"X-Actor-Id": str(corpus.reviewer_id)},
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"

    history = client.get(f"/api/intel/briefs/{brief_id}/reviews").json()
    assert [row["to_status"] for row in history] == ["approved", "published"]


def test_publish_before_approval_is_refused(client):
    composed = _compose(client)
    brief_id = composed["brief"]["id"]
    corpus = client.corpus
    response = client.post(
        f"/api/intel/briefs/{brief_id}/publish",
        headers={"X-Actor-Id": str(corpus.reviewer_id)},
    )
    assert response.status_code == 409
    assert "审批" in response.json()["detail"]


def test_missing_brief_is_404(client):
    assert client.get(f"/api/intel/briefs/{uuid.uuid4()}").status_code == 404
    assert client.get(f"/api/intel/briefs/{uuid.uuid4()}/export?format=md").status_code == 404
