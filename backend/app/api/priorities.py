"""The ranked queue, the full card for one DMA, the crew plan and the policy in force."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.cases.service import OPEN_STATUSES
from app.core.logging_config import get_logger
from app.core.metrics import DATABASE_UP, STALE_SNAPSHOTS_SERVED
from app.db import get_session
from app.intelligence.policy import DEFAULT_POLICY
from app.models import Case
from app.scoring import service
from app.scoring.builder import NoDataError

router = APIRouter(tags=["priorities"])
Db = Annotated[Session, Depends(get_session)]
log = get_logger("priorities")

# Fields shown in the queue list. Evidence and per-role detail are on the item endpoint.
_SUMMARY_FIELDS = (
    "rank", "dma_id", "dma_name", "zone_code", "priority_score", "assessment", "patterns", "risk",
    "confidence", "confidence_band", "caps_applied", "review_required", "review_reasons",
    "degraded", "frozen_since", "conflicts", "factor_breakdown", "loss_band_kl_day", "next_step",
    "suggested_crew", "crew_note", "caveats", "role_status", "ranker",
)  # fmt: skip


# The last ranking and open cases that were read successfully. Served, clearly marked, while
# the database is unreachable, so operators keep a read-only queue.
_last_good: dict[str, Any] = {}


def _ranking(db: Session) -> dict[str, Any]:
    try:
        ranking = service.current_ranking(db)
        cases = _open_cases(db)
    except NoDataError as exc:
        raise HTTPException(
            503, {"code": "no_data", "message": "No data has been ingested yet."}
        ) from exc
    except OperationalError as exc:
        db.rollback()
        DATABASE_UP.set(0)
        if not _last_good:
            raise  # nothing to show; the global handler answers 503
        STALE_SNAPSHOTS_SERVED.inc()
        log.warning("database.unavailable_serving_last_snapshot", error=type(exc.orig).__name__)
        return {**_last_good["ranking"], "_cases": _last_good["cases"], "_stale": True}
    DATABASE_UP.set(1)
    _last_good.update(ranking=ranking, cases=cases)
    return {**ranking, "_cases": cases, "_stale": False}


def _open_cases(db: Session) -> dict[str, dict[str, Any]]:
    """Ownership at a glance: the open case for each DMA, if there is one."""
    return {
        c.dma_id: {
            "id": c.id,
            "case_ref": c.case_ref,
            "status": c.status,
            "owner": c.owner,
            "sent_to": c.assignee_role,
            "assigned_crew_id": c.assigned_crew_id,
            "next_step": c.next_step,
        }
        for c in db.scalars(select(Case).where(Case.status.in_(OPEN_STATUSES)))
    }


def _meta(ranking: dict[str, Any]) -> dict[str, Any]:
    fallback = ranking["ranker"] == "fallback"
    banners = []
    if ranking.get("_stale"):
        banners.append(
            "Database unavailable. Showing the last ranking that was read; it is read-only and may be out of date."
        )
    if fallback:
        banners.append(
            "Intelligence service unavailable. The queue is ordered by fallback rules and every item needs manual review."
        )
    if ranking["global_ingest_status"] != "ok":
        banners.append(
            f"Data ingest is {ranking['global_ingest_status']}. Affected DMAs show lower confidence."
        )
    if ranking["disabled_roles"]:
        banners.append(
            "Roles unavailable: "
            + ", ".join(ranking["disabled_roles"])
            + ". Remaining roles were fused."
        )
    return {
        "as_of": ranking["as_of"],
        "generated_at": ranking["generated_at"],
        "snapshot_id": ranking["snapshot_id"],
        "policy_version": ranking["policy_version"],
        "role_versions": ranking["role_versions"],
        "ranker": ranking["ranker"],
        "manual_review_required": fallback,
        "stale_snapshot": bool(ranking.get("_stale")),
        "read_only": bool(ranking.get("_stale")),
        "global_ingest_status": ranking["global_ingest_status"],
        "disabled_roles": ranking["disabled_roles"],
        "banners": banners,
    }


@router.get("/priorities")
def list_priorities(db: Db) -> dict[str, Any]:
    """The ranked queue with every ranking factor, confidence and review flag."""
    ranking = _ranking(db)
    cases = ranking["_cases"]
    return {
        **_meta(ranking),
        "items": [
            {**{k: item.get(k) for k in _SUMMARY_FIELDS}, "case": cases.get(item["dma_id"])}
            for item in ranking["items"]
        ],
    }


@router.get("/priorities/history")
def priorities_history(
    db: Db, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[dict[str, Any]]:
    """Earlier rankings, newest first."""
    return service.history(db, limit)


@router.get("/priorities/{dma_id}")
def get_priority(dma_id: str, db: Db) -> dict[str, Any]:
    """The full decision card for one DMA: evidence, per-role detail, conflicts, alternatives,
    what a person must decide, and the explanation in English, Bangla and Banglish."""
    ranking = _ranking(db)
    for item in ranking["items"]:
        if item["dma_id"] == dma_id:
            return {**_meta(ranking), "item": {**item, "case": ranking["_cases"].get(dma_id)}}
    raise HTTPException(404, {"code": "not_found", "message": f"No DMA '{dma_id}' in the queue."})


@router.get("/crews/plan")
def crew_plan(db: Db) -> dict[str, Any]:
    """Suggested use of free crew slots. Advisory only; nothing is dispatched."""
    ranking = _ranking(db)
    return {**_meta(ranking), **ranking["crew_plan"]}


@router.get("/reports/review")
def reports_needing_review(db: Db) -> dict[str, Any]:
    """Citizen reports whose location could not be resolved to exactly one DMA."""
    ranking = _ranking(db)
    return {"as_of": ranking["as_of"], "reports": ranking["reports_needing_review"]}


@router.get("/policy")
def policy() -> dict[str, Any]:
    """The policy parameters in force. They are design choices, versioned, not learned."""
    return DEFAULT_POLICY.model_dump()
