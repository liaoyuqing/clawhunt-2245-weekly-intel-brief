"""FastAPI application for weekly intelligence briefs.

Authentication is out of scope for this ticket: the caller identity arrives in the
X-Actor-Id header, which the platform gateway is expected to fill in from the
signed-in employee. This is the documented integration stub.
"""

import uuid
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings, load_settings
from .domain.calendar import local_now, previous_week, window_for_issue
from .domain.policy import BriefStatus, Edition
from .models import BriefEntry, BriefExclusion, IntelBrief
from .schemas import (
    ApprovalRequest,
    BriefOut,
    BriefSummaryOut,
    ComposeRequest,
    ComposeResponse,
    EntryOut,
    ExclusionOut,
    ReviewOut,
)
from .service import export as export_service
from .service.compose import BriefAlreadyExists, ComposeResult, compose_brief
from .service.lifecycle import LifecycleError, approve_brief, publish_brief, review_history
from .service.render import ExportError

ACTOR_HEADER = "X-Actor-Id"


def create_app(settings: Settings | None = None, session_factory: sessionmaker[Session] | None = None) -> FastAPI:
    app = FastAPI(title="Weekly Intelligence Brief", version="1.0.0")
    resolved = settings or load_settings()
    app.state.settings = resolved
    if session_factory is None:
        from .db import build_engine, build_session_factory

        session_factory = build_session_factory(build_engine(resolved))
    app.state.session_factory = session_factory

    def get_session(request: Request):
        factory: sessionmaker[Session] = request.app.state.session_factory
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    SessionDep = Annotated[Session, Depends(get_session)]

    def actor(x_actor_id: Annotated[str | None, Header(alias=ACTOR_HEADER)] = None) -> uuid.UUID | None:
        if not x_actor_id:
            return None
        try:
            return uuid.UUID(x_actor_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="X-Actor-Id must be a UUID") from exc

    ActorDep = Annotated[uuid.UUID | None, Depends(actor)]

    def org_defaults(session: Session) -> tuple[uuid.UUID, uuid.UUID]:
        org = resolved.default_org_id
        site = resolved.default_site_id
        if not org or not site:
            raise HTTPException(status_code=500, detail="WIB_ORG_ID and WIB_SITE_ID must be configured")
        return uuid.UUID(org), uuid.UUID(site)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/intel/briefs/compose", response_model=ComposeResponse, status_code=201)
    def compose(payload: ComposeRequest, session: SessionDep, who: ActorDep) -> ComposeResponse:
        org_id, site_id = org_defaults(session)
        if payload.org_id:
            org_id = payload.org_id
        if payload.site_id:
            site_id = payload.site_id
        try:
            window = (
                window_for_issue(payload.issue_no)
                if payload.issue_no
                else previous_week(local_now(resolved.brief_timezone).date())
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            result: ComposeResult = compose_brief(
                session,
                org_id=org_id,
                site_id=site_id,
                window=window,
                today=local_now(resolved.brief_timezone).date(),
                tz_name=resolved.brief_timezone,
                actor_id=who,
                job_id="api:compose",
            )
        except BriefAlreadyExists as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return ComposeResponse(
            brief=BriefSummaryOut.model_validate(result.brief),
            candidates=result.stats.candidates,
            included=result.stats.included,
            excluded=result.stats.excluded,
            by_reason=result.stats.by_reason,
        )

    @app.get("/api/intel/briefs", response_model=list[BriefSummaryOut])
    def list_briefs(session: SessionDep, limit: int = Query(default=20, ge=1, le=100)) -> list[BriefSummaryOut]:
        org_id, _ = org_defaults(session)
        stmt = (
            select(IntelBrief)
            .where(IntelBrief.org_id == org_id, IntelBrief.deleted_at.is_(None))
            .order_by(IntelBrief.period_start.desc())
            .limit(limit)
        )
        return [BriefSummaryOut.model_validate(row) for row in session.scalars(stmt)]

    def _load(session: Session, brief_id: uuid.UUID) -> IntelBrief:
        org_id, _ = org_defaults(session)
        brief = session.get(IntelBrief, brief_id)
        if brief is None or brief.deleted_at is not None:
            raise HTTPException(status_code=404, detail="brief not found")
        if brief.org_id != org_id:
            raise HTTPException(status_code=404, detail="brief not found")
        return brief

    @app.get("/api/intel/briefs/{brief_id}", response_model=BriefOut)
    def get_brief(brief_id: uuid.UUID, session: SessionDep) -> BriefOut:
        brief = _load(session, brief_id)
        payload = BriefOut.model_validate(brief)
        payload.entries = [
            EntryOut.model_validate(row)
            for row in session.scalars(
                select(BriefEntry).where(BriefEntry.brief_id == brief.id).order_by(BriefEntry.position)
            )
        ]
        payload.exclusions = [
            ExclusionOut.model_validate(row)
            for row in session.scalars(
                select(BriefExclusion).where(BriefExclusion.brief_id == brief.id).order_by(BriefExclusion.reason_code)
            )
        ]
        return payload

    @app.get("/api/intel/briefs/{brief_id}/entries", response_model=list[EntryOut])
    def get_entries(brief_id: uuid.UUID, session: SessionDep) -> list[EntryOut]:
        brief = _load(session, brief_id)
        rows = session.scalars(
            select(BriefEntry).where(BriefEntry.brief_id == brief.id).order_by(BriefEntry.position)
        )
        return [EntryOut.model_validate(row) for row in rows]

    @app.post("/api/intel/briefs/{brief_id}/approve", response_model=BriefOut)
    def approve(brief_id: uuid.UUID, payload: ApprovalRequest, session: SessionDep, who: ActorDep) -> BriefOut:
        reviewer = payload.reviewer_id or who
        if reviewer is None:
            raise HTTPException(status_code=400, detail="reviewer id required")
        try:
            brief = approve_brief(session, brief_id=brief_id, reviewer_id=reviewer, note=payload.note)
        except LifecycleError as exc:
            code = 404 if exc.code == "brief_not_found" else 409
            raise HTTPException(status_code=code, detail=exc.message) from exc
        return BriefOut.model_validate(brief)

    @app.post("/api/intel/briefs/{brief_id}/publish", response_model=BriefOut)
    def publish(brief_id: uuid.UUID, session: SessionDep, who: ActorDep, note: str | None = None) -> BriefOut:
        if who is None:
            raise HTTPException(status_code=400, detail="actor id required")
        try:
            brief = publish_brief(session, brief_id=brief_id, actor_id=who, note=note)
        except LifecycleError as exc:
            code = 404 if exc.code == "brief_not_found" else 409
            raise HTTPException(status_code=code, detail=exc.message) from exc
        return BriefOut.model_validate(brief)

    @app.get("/api/intel/briefs/{brief_id}/reviews", response_model=list[ReviewOut])
    def reviews(brief_id: uuid.UUID, session: SessionDep) -> list[ReviewOut]:
        _load(session, brief_id)
        return [ReviewOut.model_validate(row) for row in review_history(session, brief_id)]

    @app.get("/api/intel/briefs/{brief_id}/export")
    def export(
        brief_id: uuid.UUID,
        session: SessionDep,
        who: ActorDep,
        format: str = Query(default="md", pattern="^(md|pdf)$"),
        edition: str = Query(default="staff", pattern="^(staff|public)$"),
    ) -> Response:
        brief = _load(session, brief_id)
        if edition == Edition.PUBLIC.value and brief.status == BriefStatus.DRAFT.value:
            raise HTTPException(status_code=409, detail="对外版必须经主管审批后才能导出")
        try:
            result = export_service.build_export(
                session,
                brief_id=brief_id,
                export_format=format,
                edition=edition,
                output_dir=resolved.output_dir,
                font_path=resolved.pdf_font_path,
                requested_by=who,
            )
        except export_service.ExportFailure as exc:
            code = 404 if exc.code == "brief_not_found" else 400
            raise HTTPException(status_code=code, detail=exc.message) from exc
        except ExportError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        filename = f"{result.issue_no}-{result.edition}.{result.export_format}"
        headers = {
            "Content-Disposition": f'inline; filename="{filename}"',
            "X-Export-Sha256": result.sha256,
            "X-Export-Bytes": str(result.byte_size),
            "X-Export-Path": str(result.path),
        }
        return Response(content=result.payload, media_type=result.media_type, headers=headers)

    return app
