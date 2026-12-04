"""Public API service: ingest, queue, cases. Owns the database."""

from app.api import health
from app.core.app_factory import create_app

app = create_app("api", "NRW Command Platform API")
app.include_router(health.router)
