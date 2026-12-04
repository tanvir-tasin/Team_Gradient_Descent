"""Public API service: ingest, queue, cases. Owns the database."""

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import admin, auth, cases, context, health, ingest, priorities, scenarios
from app.auth.deps import current_user
from app.cases.service import refresh_gauges
from app.core.app_factory import create_app
from app.core.logging_config import get_logger
from app.core.metrics import DATABASE_UP, REPLAY_CLOCK
from app.db import get_engine
from app.intelligence.contracts import ScoringResponse
from app.models import RankingSnapshot, SystemState
from app.scoring.service import publish_queue_gauges


def _publish_startup_metrics() -> None:
    """Seeding runs in a separate process, so publish what is already stored: the replay
    clock, the current queue's gauges and the case counts. Dashboards are then correct from
    the first scrape instead of after the first request."""
    try:
        with Session(get_engine()) as session:
            state = session.get(SystemState, 1)
            if state is not None and state.as_of is not None:
                REPLAY_CLOCK.set(state.as_of.timestamp())
            latest = session.scalars(
                select(RankingSnapshot).order_by(RankingSnapshot.id.desc()).limit(1)
            ).first()
            if latest is not None:
                publish_queue_gauges(ScoringResponse.model_validate(latest.payload))
            refresh_gauges(session)
        DATABASE_UP.set(1)
    except SQLAlchemyError as exc:
        DATABASE_UP.set(0)
        get_logger("startup").warning("startup.database_unavailable", error=type(exc).__name__)


app = create_app("api", "NRW Command Platform API", on_startup=_publish_startup_metrics)
app.state.limiter = auth.limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]


@app.exception_handler(OperationalError)
def database_unavailable(_: Request, exc: OperationalError) -> JSONResponse:
    """The database cannot be reached. Say so plainly and tell the client when to retry;
    nothing is written and nothing is lost."""
    DATABASE_UP.set(0)
    get_logger("database").error("database.unavailable", error=type(exc.orig).__name__)
    return JSONResponse(
        {
            "detail": {
                "code": "database_unavailable",
                "message": "The database is unavailable. Nothing was changed. Try again shortly.",
            }
        },
        status_code=503,
        headers={"Retry-After": "5"},
    )


# Health and metrics stay open for probes and Prometheus. Everything under /api/v1 except
# sign-in needs a valid token; each router adds its own role rules on top.
signed_in = [Depends(current_user)]
app.include_router(health.router)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(ingest.router, prefix="/api/v1", dependencies=signed_in)
app.include_router(priorities.router, prefix="/api/v1", dependencies=signed_in)
app.include_router(scenarios.router, prefix="/api/v1", dependencies=signed_in)
app.include_router(cases.router, prefix="/api/v1", dependencies=signed_in)
app.include_router(admin.router, prefix="/api/v1", dependencies=signed_in)
app.include_router(context.router, prefix="/api/v1", dependencies=signed_in)
