"""Ingest endpoints: file uploads per entity, the two scenario documents, and the rejection log."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import require_roles
from app.config import get_settings
from app.db import get_session
from app.ingest import service
from app.ingest.files import FileFormatError, decode, json_document, rows_from_bytes
from app.ingest.validation import ROW_ENTITIES
from app.models import IngestBatch, IngestRejection

router = APIRouter(tags=["ingest"])
Db = Annotated[Session, Depends(get_session)]
# Loading data changes the queue for everyone, so it is limited to these roles.
Writer = Depends(require_roles("coordinator", "analyst"))


def _fail(exc: service.IngestError) -> HTTPException:
    return HTTPException(exc.status_code, {"code": exc.code, "message": exc.detail})


async def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_bytes
    payload = await file.read(limit + 1)
    if len(payload) > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            {"code": "file_too_large", "message": f"Upload limit is {limit} bytes."},
        )
    return payload


@router.post("/ingest/pressure-feed-status", dependencies=[Writer])
def ingest_pressure_feed_status(db: Db, document: Annotated[Any, Body()]) -> dict[str, Any]:
    """Apply a pressure_feed_status document (scenario C format)."""
    try:
        result = service.ingest_pressure_feed_status(db, document, source="api")
    except service.IngestError as exc:
        raise _fail(exc) from exc
    db.commit()
    return result.as_dict()


@router.post("/ingest/{entity}", dependencies=[Writer])
async def ingest_file(entity: str, db: Db, file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    """Upload a CSV or JSON file for one entity. Invalid rows are rejected and logged;
    valid rows in the same file are still loaded."""
    if entity not in (*ROW_ENTITIES, "dma_boundaries"):
        raise HTTPException(
            404, {"code": "unknown_entity", "message": f"Unknown entity '{entity}'."}
        )
    payload = await _read_upload(file)
    filename = (file.filename or "upload.csv")[:200]
    try:
        if entity == "dma_boundaries":
            result = service.ingest_boundaries(
                db, json_document(decode(payload)), source="api", filename=filename
            )
        else:
            rows = rows_from_bytes(payload, filename)
            if len(rows) > get_settings().max_upload_rows:
                raise HTTPException(
                    status.HTTP_413_CONTENT_TOO_LARGE,
                    {"code": "too_many_rows", "message": "Row limit exceeded."},
                )
            result = service.ingest_rows(db, entity, rows, source="api", filename=filename)
    except FileFormatError as exc:
        raise HTTPException(400, {"code": "unreadable_file", "message": str(exc)}) from exc
    except service.IngestError as exc:
        raise _fail(exc) from exc
    db.commit()
    return result.as_dict()


@router.patch("/work-orders/{wo_id}", dependencies=[Writer])
def update_work_order(wo_id: str, db: Db, document: Annotated[Any, Body()]) -> dict[str, Any]:
    """Merge a work_order_update document into an existing work order (scenario E format)."""
    if not isinstance(document, dict) or document.get("wo_id", wo_id) != wo_id:
        raise HTTPException(
            422, {"code": "wo_id_mismatch", "message": "Body wo_id must match the URL."}
        )
    try:
        result = service.apply_work_order_update(db, {**document, "wo_id": wo_id}, source="api")
    except service.IngestError as exc:
        raise _fail(exc) from exc
    db.commit()
    return result


@router.get("/ingest/batches")
def list_batches(db: Db, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
    batches = db.scalars(select(IngestBatch).order_by(IngestBatch.id.desc()).limit(limit)).all()
    return [
        {
            "batch_id": b.id,
            "entity": b.entity,
            "source": b.source,
            "filename": b.filename,
            "received": b.received,
            "accepted": b.accepted,
            "skipped_duplicate": b.skipped_duplicate,
            "rejected": b.rejected,
            "created_at": b.created_at,
        }
        for b in batches
    ]


@router.get("/ingest/rejections")
def list_rejections(
    db: Db,
    batch_id: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, Any]]:
    """The rejection log. Stored rows are redacted: no report text, no phone numbers."""
    query = select(IngestRejection).order_by(IngestRejection.id.desc()).limit(limit)
    if batch_id is not None:
        query = query.where(IngestRejection.batch_id == batch_id)
    return [
        {
            "batch_id": r.batch_id,
            "entity": r.entity,
            "row_number": r.row_number,
            "reasons": r.reasons,
            "row": r.raw_redacted,
            "created_at": r.created_at,
        }
        for r in db.scalars(query).all()
    ]
