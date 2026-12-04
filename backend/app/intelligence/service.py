"""Stateless scoring service. It has no database access; roles and fusion arrive in phases 2-3."""

from app.config import get_settings
from app.core.app_factory import create_app

app = create_app("intelligence", "NRW Command Platform Intelligence")


@app.get("/healthz", tags=["health"])
def healthz() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "intelligence",
        "version": settings.app_version,
        "policy_version": settings.policy_version,
    }
