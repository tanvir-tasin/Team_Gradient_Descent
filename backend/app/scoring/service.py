"""Keeps one current, stored ranking: re-scores when data changed, falls back when it must."""

import time
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.logging_config import get_logger
from app.core.metrics import (
    CONFIDENCE_CAPS,
    DEGRADED_DMAS,
    FALLBACK_ACTIVE,
    FUSION_CONFLICTS,
    QUEUE_ITEMS,
    REVIEW_REQUIRED_ITEMS,
    ROLE_STATUS,
    SCORING_RUNS,
    SCORING_SECONDS,
    SCORING_STAGE_SECONDS,
)
from app.ingest.service import get_state
from app.intelligence.contracts import ScoringResponse
from app.models import RankingSnapshot
from app.scoring import client, fallback
from app.scoring.builder import build_request

log = get_logger("scoring")
_LOCK_KEY = 7461001
_STATUS_VALUE = {"ok": 1.0, "degraded": 0.5, "unavailable": 0.0}


def _latest(session: Session) -> RankingSnapshot | None:
    return session.scalars(
        select(RankingSnapshot).order_by(RankingSnapshot.id.desc()).limit(1)
    ).first()


def publish_queue_gauges(response: ScoringResponse) -> None:
    """Gauges describe the queue as it stands, so they can be set from any stored ranking."""
    FALLBACK_ACTIVE.set(1 if response.ranker == "fallback" else 0)
    for band in ("high", "medium", "low"):
        QUEUE_ITEMS.labels(band).set(sum(i.confidence_band == band for i in response.items))
    REVIEW_REQUIRED_ITEMS.set(sum(i.review_required for i in response.items))
    DEGRADED_DMAS.set(sum(i.degraded for i in response.items))
    for role in ("temporal", "hydraulic", "citizen", "impact"):
        worst = min(
            (_STATUS_VALUE[i.role_status.get(role, "unavailable")] for i in response.items),
            default=0.0,
        )
        ROLE_STATUS.labels(role).set(worst)


def _publish_metrics(response: ScoringResponse) -> None:
    publish_queue_gauges(response)
    # Counters record what happened in this run.
    for item in response.items:
        for conflict in item.conflicts:
            FUSION_CONFLICTS.labels(conflict.code).inc()
        for cap in item.caps_applied:
            CONFIDENCE_CAPS.labels(cap).inc()
    for stage, ms in response.timings_ms.items():
        SCORING_STAGE_SECONDS.labels(stage).observe(ms / 1000)


def _compute(session: Session, trigger: str) -> ScoringResponse:
    started = time.perf_counter()
    request = build_request(session)
    try:
        if get_state(session).force_fallback:
            raise client.IntelligenceUnavailable("forced_by_fault_switch")
        response = client.score(request)
    except client.IntelligenceUnavailable as exc:
        log.warning("scoring.fallback_activated", reason=str(exc), trigger=trigger)
        response = fallback.rank(request, reason=str(exc))
    SCORING_SECONDS.observe(time.perf_counter() - started)
    SCORING_RUNS.labels(response.ranker, trigger).inc()
    _publish_metrics(response)
    return response


def _envelope(snapshot: RankingSnapshot) -> dict[str, Any]:
    return {
        **snapshot.payload,
        "snapshot_id": snapshot.id,
        "generated_at": snapshot.created_at,
        "data_version": snapshot.data_version,
    }


def current_ranking(session: Session, trigger: str = "read") -> dict[str, Any]:
    """Return the stored ranking, re-scoring first if the data moved on since it was made.

    A fallback ranking is retried against the intelligence service once the circuit breaker's
    cool-down has passed, so the queue recovers by itself when the service returns.
    """
    state = get_state(session)
    latest = _latest(session)

    def fresh(snapshot: RankingSnapshot | None) -> bool:
        return (
            snapshot is not None
            and snapshot.data_version == state.data_version
            and snapshot.as_of == state.as_of
            # A fallback ranking is retried once the breaker allows, unless fallback is forced.
            and not (
                snapshot.ranker == "fallback"
                and client.breaker.allows()
                and not state.force_fallback
            )
        )

    if fresh(latest):
        assert latest is not None
        return _envelope(latest)

    # One scorer at a time; the others wait here and then find the fresh snapshot.
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
    session.expire_all()
    state = get_state(session)
    latest = _latest(session)
    if fresh(latest):
        assert latest is not None
        return _envelope(latest)

    response = _compute(session, trigger)
    unchanged_fallback = (
        latest is not None
        and latest.ranker == "fallback"
        and response.ranker == "fallback"
        and latest.data_version == state.data_version
    )
    if unchanged_fallback:
        assert latest is not None
        session.commit()
        return _envelope(latest)  # still down, nothing new to record

    snapshot = RankingSnapshot(
        as_of=response.as_of,
        data_version=state.data_version,
        policy_version=response.policy_version,
        ranker=response.ranker,
        trigger=trigger,
        payload=response.model_dump(mode="json"),
    )
    session.add(snapshot)
    session.commit()
    log.info(
        "scoring.snapshot_stored",
        snapshot_id=snapshot.id,
        ranker=snapshot.ranker,
        trigger=trigger,
        as_of=snapshot.as_of.isoformat(),
        items=len(response.items),
    )
    return _envelope(snapshot)


def history(session: Session, limit: int = 20) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(RankingSnapshot).order_by(RankingSnapshot.id.desc()).limit(limit)
    ).all()
    return [
        {
            "snapshot_id": s.id,
            "as_of": s.as_of,
            "generated_at": s.created_at,
            "ranker": s.ranker,
            "trigger": s.trigger,
            "policy_version": s.policy_version,
            "top": [
                {
                    "rank": i["rank"],
                    "dma_id": i["dma_id"],
                    "priority_score": i["priority_score"],
                    "confidence_band": i["confidence_band"],
                }
                for i in s.payload["items"][:3]
            ],
        }
        for s in rows
    ]


def as_local(ts: datetime) -> str:
    from app.intelligence.explainer import BST

    return (ts + BST).strftime("%Y-%m-%d %H:%M") + " BST"
