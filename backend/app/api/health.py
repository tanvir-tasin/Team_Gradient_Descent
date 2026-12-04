"""Liveness, readiness and per-component health for the api service."""

from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Response, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging_config import get_logger
from app.core.metrics import DATABASE_UP
from app.db import get_engine
from app.models import RankingSnapshot, SensorFeedStatus, SystemState

router = APIRouter(tags=["health"])
log = get_logger("health")
_BACKEND_ROOT = Path(__file__).resolve().parents[2]


@lru_cache
def expected_schema_revision() -> str | None:
    config = Config(str(_BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_ROOT / "alembic"))
    return ScriptDirectory.from_config(config).get_current_head()


def check_database() -> dict[str, Any]:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
            revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception as exc:  # any failure means "not ready"; the type is the useful part
        log.warning("health.database_unreachable", error=type(exc).__name__)
        DATABASE_UP.set(0)
        return {"status": "down", "error": type(exc).__name__}
    DATABASE_UP.set(1)  # the readiness probe keeps this gauge current
    if revision != expected_schema_revision():
        return {"status": "down", "error": "schema_out_of_date", "revision": revision}
    return {"status": "ok", "revision": revision}


def check_intelligence() -> dict[str, Any]:
    settings = get_settings()
    if settings.intelligence_mode == "inprocess":
        return {"status": "ok", "mode": "inprocess"}
    try:
        reply = httpx.get(f"{settings.intelligence_url}/healthz", timeout=1.0)
        reply.raise_for_status()
    except httpx.HTTPError as exc:
        return {"status": "down", "mode": "service", "error": type(exc).__name__}
    return {"status": "ok", "mode": "service", "version": reply.json().get("version")}


def check_operations() -> dict[str, Any]:
    """Ingest status, sensor feeds and the roles behind the current ranking."""
    with Session(get_engine()) as session:
        state = session.get(SystemState, 1)
        as_of = state.as_of if state else None
        feeds = [
            {
                "sensor_id": s.sensor_id,
                "dma_id": s.dma_id,
                "feed_status": s.feed_status,
                "last_live_at": s.last_live_at,
                "age_minutes": (
                    round((as_of - s.last_live_at).total_seconds() / 60)
                    if as_of and s.last_live_at
                    else None
                ),
            }
            for s in session.scalars(select(SensorFeedStatus).order_by(SensorFeedStatus.sensor_id))
        ]
        latest = session.scalars(
            select(RankingSnapshot).order_by(RankingSnapshot.id.desc()).limit(1)
        ).first()
        roles: dict[str, str] = {}
        ranking: dict[str, Any] = {"status": "none_yet"}
        if latest is not None:
            order = {"unavailable": 0, "degraded": 1, "ok": 2}
            for item in latest.payload["items"]:
                for role, status in item["role_status"].items():
                    if role not in roles or order[status] < order[roles[role]]:
                        roles[role] = status
            ranking = {
                "status": "ok" if latest.ranker == "primary" else "fallback",
                "ranker": latest.ranker,
                "snapshot_id": latest.id,
                "generated_at": latest.created_at,
                "degraded_dmas": sum(1 for i in latest.payload["items"] if i["degraded"]),
                "review_required": sum(1 for i in latest.payload["items"] if i["review_required"]),
            }
        return {
            "as_of": as_of,
            "ingest": {"status": state.global_ingest_status if state else "unknown"},
            "fault_switches": {
                "disabled_roles": list(state.disabled_roles or []) if state else [],
                "force_fallback": bool(state and state.force_fallback),
            },
            "feeds": feeds,
            "roles": roles,
            "ranking": ranking,
        }


@router.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness: the process is up."""
    return {"status": "ok", "service": "api", "version": get_settings().app_version}


@router.get("/readyz")
def readyz(response: Response) -> dict[str, Any]:
    """Readiness: the database is reachable and migrated."""
    database = check_database()
    if database["status"] != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": database["status"], "database": database}


@router.get("/health")
def health() -> dict[str, Any]:
    """Per-component detail. The api stays usable (fallback ranker) when intelligence is down."""
    settings = get_settings()
    components = {"database": check_database(), "intelligence": check_intelligence()}
    operations: dict[str, Any] = {}
    if components["database"]["status"] == "ok":
        try:
            operations = check_operations()
        except Exception as exc:  # health must answer even when a detail query fails
            log.warning("health.operations_unavailable", error=type(exc).__name__)
    degraded = (
        components["intelligence"]["status"] != "ok"
        or operations.get("ingest", {}).get("status", "ok") != "ok"
        or operations.get("ranking", {}).get("status") == "fallback"
        or any(status != "ok" for status in operations.get("roles", {}).values())
    )
    if components["database"]["status"] != "ok":
        overall = "down"
    else:
        overall = "degraded" if degraded else "ok"
    return {
        "status": overall,
        "service": "api",
        "version": settings.app_version,
        "policy_version": settings.policy_version,
        "components": components,
        **operations,
    }
