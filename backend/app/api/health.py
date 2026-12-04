"""Liveness, readiness and per-component health for the api service."""

from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.config import get_settings
from app.core.logging_config import get_logger
from app.db import get_engine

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
        return {"status": "down", "error": type(exc).__name__}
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
    if components["database"]["status"] != "ok":
        overall = "down"
    elif components["intelligence"]["status"] != "ok":
        overall = "degraded"
    else:
        overall = "ok"
    return {
        "status": overall,
        "service": "api",
        "version": settings.app_version,
        "policy_version": settings.policy_version,
        "components": components,
    }
