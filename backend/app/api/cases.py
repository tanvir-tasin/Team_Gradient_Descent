"""Case workflow endpoints: open, assign, act, resolve or escalate, with an audit trail."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, User, require_roles
from app.cases import service
from app.db import get_session
from app.models import Case
from app.scoring.builder import NoDataError
from app.scoring.service import current_ranking

router = APIRouter(tags=["cases"])
Db = Annotated[Session, Depends(get_session)]
Coordinator = Annotated[User, Depends(require_roles("coordinator"))]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateCase(_Body):
    dma_id: str = Field(max_length=32)
    note: str | None = Field(default=None, max_length=2000)
    assignee_role: str | None = Field(default=None, max_length=64)
    crew_id: str | None = Field(default=None, max_length=32)


class Transition(_Body):
    action: str = Field(max_length=32)
    version: int = Field(ge=0, description="The case version you last saw")
    note: str | None = Field(default=None, max_length=2000)
    assignee_role: str | None = Field(default=None, max_length=64)
    crew_id: str | None = Field(default=None, max_length=32)
    reason_code: str | None = Field(default=None, max_length=64)


class Note(_Body):
    note: str = Field(min_length=1, max_length=2000)
    kind: str = Field(default="note", max_length=32)


def _fail(exc: service.CaseError) -> HTTPException:
    return HTTPException(exc.status_code, {"code": exc.code, "message": exc.message})


def _queue_item(db: Session, dma_id: str) -> tuple[dict[str, Any] | None, int | None]:
    try:
        ranking = current_ranking(db)
    except NoDataError:
        return None, None
    item = next((i for i in ranking["items"] if i["dma_id"] == dma_id), None)
    return item, ranking["snapshot_id"]


def _load(db: Session, case_id: int) -> Case:
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(404, {"code": "not_found", "message": "Case not found."})
    return case


def _full(db: Session, case: Case, user: User) -> dict[str, Any]:
    return {
        **service.case_view(case, user.role),
        "events": [service.event_view(e) for e in service.events_of(db, case.id)],
    }


@router.get("/cases/workflow")
def workflow(_: CurrentUser) -> dict[str, Any]:
    """The state machine: which action moves a case from where to where, and who may do it."""
    return {
        "open_statuses": service.OPEN_STATUSES,
        "closed_statuses": service.CLOSED_STATUSES,
        "false_positive_reasons": service.FALSE_POSITIVE_REASONS,
        "note_kinds": service.NOTE_KINDS,
        "actions": {
            name: {
                "from": sorted(a.from_statuses),
                "to": a.to_status,
                "roles": sorted(a.roles),
                "note_required": a.note_required,
            }
            for name, a in service.ACTIONS.items()
        },
    }


@router.post("/cases", status_code=201)
def create_case(body: CreateCase, db: Db, user: Coordinator) -> dict[str, Any]:
    """Open a case from the DMA's current queue item. Naming an assignee also assigns it."""
    item, snapshot_id = _queue_item(db, body.dma_id)
    try:
        case = service.create_case(
            db, user, body.dma_id, queue_item=item, snapshot_id=snapshot_id, note=body.note,
            assignee_role=body.assignee_role, crew_id=body.crew_id,
        )  # fmt: skip
    except service.CaseError as exc:
        db.rollback()
        raise _fail(exc) from exc
    db.commit()
    return _full(db, case, user)


@router.get("/cases")
def list_cases(
    db: Db,
    user: CurrentUser,
    status: Annotated[str | None, Query(max_length=32)] = None,
    open_only: bool = False,
    dma_id: Annotated[str | None, Query(max_length=32)] = None,
) -> list[dict[str, Any]]:
    query = select(Case).order_by(Case.id.desc())
    if status:
        query = query.where(Case.status == status)
    if open_only:
        query = query.where(Case.status.in_(service.OPEN_STATUSES))
    if dma_id:
        query = query.where(Case.dma_id == dma_id)
    return [service.case_view(c, user.role) for c in db.scalars(query)]


@router.get("/cases/{case_id}")
def get_case(case_id: int, db: Db, user: CurrentUser) -> dict[str, Any]:
    return _full(db, _load(db, case_id), user)


@router.post("/cases/{case_id}/transitions")
def transition(case_id: int, body: Transition, db: Db, user: CurrentUser) -> dict[str, Any]:
    """Move a case along the workflow. Send the version you last saw; a stale one is refused."""
    review_required = False
    if body.action == "assign":
        existing = db.get(Case, case_id)
        if existing is not None:
            item, _ = _queue_item(db, existing.dma_id)
            review_required = bool(item and item.get("review_required"))
    try:
        case = service.transition(
            db, user, case_id, body.action, version=body.version, note=body.note,
            assignee_role=body.assignee_role, crew_id=body.crew_id, reason_code=body.reason_code,
            review_required=review_required,
        )  # fmt: skip
    except service.CaseError as exc:
        db.rollback()
        raise _fail(exc) from exc
    db.commit()
    return _full(db, case, user)


@router.post("/cases/{case_id}/notes")
def add_note(case_id: int, body: Note, db: Db, user: CurrentUser) -> dict[str, Any]:
    """Add a note, a field update, or an analyst's validation of a signal."""
    try:
        case = service.add_note(db, user, case_id, body.note, body.kind)
    except service.CaseError as exc:
        db.rollback()
        raise _fail(exc) from exc
    db.commit()
    return _full(db, case, user)


@router.get("/cases/{case_id}/audit")
def audit(case_id: int, db: Db, _: CurrentUser) -> dict[str, Any]:
    case = _load(db, case_id)
    return {
        "case_ref": case.case_ref,
        "chain": service.verify_chain(db, case),
        "events": [service.event_view(e) for e in service.events_of(db, case.id)],
    }


@router.get("/cases/{case_id}/audit/verify")
def verify(case_id: int, db: Db, _: CurrentUser) -> dict[str, Any]:
    """Recompute the hash chain. A changed, removed or reordered event makes it invalid."""
    case = _load(db, case_id)
    return {"case_ref": case.case_ref, **service.verify_chain(db, case)}


@router.get("/cases/{case_id}/audit/export")
def export(
    case_id: int,
    db: Db,
    user: CurrentUser,
    format: Annotated[str, Query(pattern="^(json|csv)$")] = "json",
) -> Response:
    """Download the audit trail as JSON or CSV."""
    case = _load(db, case_id)
    events = service.events_of(db, case.id)
    name = f"{case.case_ref}-audit"
    if format == "csv":
        return Response(
            service.audit_csv(case, events),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
        )
    from fastapi.encoders import jsonable_encoder
    from fastapi.responses import JSONResponse

    body = {
        "case": service.case_view(case),
        "chain": service.verify_chain(db, case),
        "events": [service.event_view(e) for e in events],
        "exported_by": user.username,
    }
    return JSONResponse(
        jsonable_encoder(body),
        headers={"Content-Disposition": f'attachment; filename="{name}.json"'},
    )
