"""Calls the intelligence service, with a timeout, retries and a small circuit breaker."""

import time

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_fixed

from app.config import get_settings
from app.core.logging_config import get_logger
from app.core.metrics import INTELLIGENCE_UP
from app.intelligence.contracts import ScoringRequest, ScoringResponse

log = get_logger("scoring")
COOLDOWN_SECONDS = 15.0


class IntelligenceUnavailable(Exception):
    pass


class _Breaker:
    """After a failure, skip the service for a cool-down instead of waiting on every request."""

    def __init__(self) -> None:
        self.open_until = 0.0

    def allows(self) -> bool:
        return time.monotonic() >= self.open_until

    def trip(self) -> None:
        self.open_until = time.monotonic() + COOLDOWN_SECONDS

    def reset(self) -> None:
        self.open_until = 0.0


breaker = _Breaker()


@retry(
    retry=retry_if_exception_type(httpx.TransportError),
    stop=stop_after_attempt(2),
    wait=wait_fixed(0.2),
    reraise=True,
)
def _post(url: str, body: str, timeout: float) -> httpx.Response:
    reply = httpx.post(
        url, content=body, headers={"Content-Type": "application/json"}, timeout=timeout
    )
    reply.raise_for_status()
    return reply


def score(request: ScoringRequest) -> ScoringResponse:
    settings = get_settings()
    if settings.intelligence_mode == "inprocess":
        from app.intelligence.pipeline import score as score_in_process

        return score_in_process(request)
    if not breaker.allows():
        raise IntelligenceUnavailable("circuit_open")
    try:
        reply = _post(
            f"{settings.intelligence_url}/internal/score",
            request.model_dump_json(),
            settings.intelligence_timeout_s,
        )
        response = ScoringResponse.model_validate_json(reply.content)
    except (httpx.HTTPError, ValueError) as exc:
        breaker.trip()
        INTELLIGENCE_UP.set(0)
        log.error("scoring.intelligence_unavailable", error=type(exc).__name__)
        raise IntelligenceUnavailable(type(exc).__name__) from exc
    breaker.reset()
    INTELLIGENCE_UP.set(1)
    return response
