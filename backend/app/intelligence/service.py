"""Stateless scoring service. It has no database access."""

from app.config import get_settings
from app.core.app_factory import create_app
from app.intelligence.contracts import ScoringRequest, ScoringResponse
from app.intelligence.pipeline import score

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


@app.post("/internal/score", response_model=ScoringResponse, tags=["scoring"])
def score_request(request: ScoringRequest) -> ScoringResponse:
    """Score one point in time. Stateless: everything needed is in the request."""
    return score(request)
