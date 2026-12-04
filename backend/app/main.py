"""Public API service: ingest, queue, cases. Owns the database."""

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import health, ingest, priorities, scenarios
from app.core.app_factory import create_app
from app.core.logging_config import get_logger
from app.core.metrics import REPLAY_CLOCK
from app.db import get_engine
from app.models import SystemState


def _publish_replay_clock() -> None:
    """Seeding runs in a separate process, so read the clock once at start for /metrics."""
    try:
        with Session(get_engine()) as session:
            state = session.get(SystemState, 1)
            if state is not None and state.as_of is not None:
                REPLAY_CLOCK.set(state.as_of.timestamp())
    except SQLAlchemyError as exc:
        get_logger("startup").warning("startup.database_unavailable", error=type(exc).__name__)


app = create_app("api", "NRW Command Platform API", on_startup=_publish_replay_clock)
app.include_router(health.router)
app.include_router(ingest.router, prefix="/api/v1")
app.include_router(priorities.router, prefix="/api/v1")
app.include_router(scenarios.router, prefix="/api/v1")
