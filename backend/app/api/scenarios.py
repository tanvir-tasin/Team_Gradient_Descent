"""Scenario replay and reset. Demo controls: available only when DEMO_MODE is on."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.deps import require_roles
from app.config import get_settings
from app.db import get_session
from app.scenarios import engine


def require_demo_mode() -> None:
    if not get_settings().demo_mode:
        raise HTTPException(
            403, {"code": "demo_mode_off", "message": "Replay and reset need DEMO_MODE=true."}
        )


router = APIRouter(tags=["scenarios"])
Db = Annotated[Session, Depends(get_session)]
Demo = Depends(require_demo_mode)
Admin = Depends(require_roles())  # no extra roles: admin only


class ReplayRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5, examples=[["b", "c"]])
    reset: bool = True


def _replay(db: Session, ids: list[str], reset: bool) -> dict[str, Any]:
    try:
        return engine.replay(db, ids, reset_first=reset)
    except engine.UnknownScenario as exc:
        raise HTTPException(
            404,
            {
                "code": "unknown_scenario",
                "message": f"Unknown scenario: {exc.args[0]}. Use a to e.",
            },
        ) from exc


@router.get("/scenarios")
def list_scenarios() -> list[dict[str, Any]]:
    """The five replay bundles and what each one should show."""
    return engine.describe()


@router.post("/scenarios/reset", dependencies=[Demo, Admin])
def reset(db: Db) -> dict[str, Any]:
    """Wipe operational data and reload the baseline from Data_Pack/samples."""
    return engine.reset(db)


@router.post("/scenarios/replay", dependencies=[Demo, Admin])
def replay_many(body: ReplayRequest, db: Db) -> dict[str, Any]:
    """Replay several scenarios together on one baseline, for example B and C."""
    return _replay(db, body.ids, body.reset)


@router.post("/scenarios/{scenario_id}/replay", dependencies=[Demo, Admin])
def replay_one(
    scenario_id: str,
    db: Db,
    reset: Annotated[bool, Query(description="Start from the clean baseline")] = True,
) -> dict[str, Any]:
    """Replay one scenario. By default the baseline is restored first."""
    return _replay(db, [scenario_id], reset)
