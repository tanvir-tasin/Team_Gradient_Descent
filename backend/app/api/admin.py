"""Fault switches for the resilience demo. Admin only, and only when DEMO_MODE is on."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.scenarios import require_demo_mode
from app.auth.deps import User, require_roles
from app.config import get_settings
from app.core.logging_config import get_logger
from app.db import get_session
from app.ingest import service as ingest_service
from app.ingest.files import read_rows
from app.ingest.service import get_state, touch

router = APIRouter(tags=["admin"], dependencies=[Depends(require_demo_mode)])
log = get_logger("admin")
Db = Annotated[Session, Depends(get_session)]
Admin = Annotated[User, Depends(require_roles())]
Role = Literal["temporal", "hydraulic", "citizen", "impact"]


class Faults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    disabled_roles: list[Role] = Field(default_factory=list, max_length=4)
    force_fallback: bool = False


def _view(db: Session) -> dict[str, Any]:
    state = get_state(db)
    return {
        "disabled_roles": list(state.disabled_roles or []),
        "force_fallback": state.force_fallback,
    }


@router.get("/admin/faults")
def get_faults(db: Db, _: Admin) -> dict[str, Any]:
    return _view(db)


@router.post("/admin/faults")
def set_faults(body: Faults, db: Db, user: Admin) -> dict[str, Any]:
    """Switch intelligence roles off, or force the fallback ranker, to show how the queue
    degrades. Send an empty body to clear every fault."""
    state = get_state(db)
    state.disabled_roles = sorted(set(body.disabled_roles))
    state.force_fallback = body.force_fallback
    touch(db)  # the next queue read re-scores
    db.commit()
    log.warning(
        "fault.switch_changed",
        disabled_roles=state.disabled_roles,
        force_fallback=state.force_fallback,
        actor=user.username,
    )
    return _view(db)


@router.post("/admin/run-invalid-ingest")
def run_invalid_ingest(db: Db, _: Admin) -> dict[str, Any]:
    """Run samples/invalid_ingest.csv through normal ingest, to show rejection and logging."""
    path = get_settings().data_pack_dir / "samples" / "invalid_ingest.csv"
    result = ingest_service.ingest_rows(
        db, "dma_metrics", read_rows(path), source="api", filename=path.name
    )
    db.commit()
    return result.as_dict()
