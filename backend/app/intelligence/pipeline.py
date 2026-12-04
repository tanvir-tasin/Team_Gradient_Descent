"""The scoring pipeline: roles -> fusion -> impact ranking -> crew plan -> explanations.

A pure function of its request. A role that raises is isolated: fusion carries on with the
others and the gap is shown on every affected item.
"""

import time
from collections.abc import Callable
from datetime import datetime
from functools import partial

from app.core.logging_config import get_logger
from app.intelligence import explainer
from app.intelligence.contracts import (
    QueueItem,
    RoleOutput,
    ScoringRequest,
    ScoringResponse,
    WorkOrderIn,
)
from app.intelligence.crew import plan_crews
from app.intelligence.fusion import band_for, fuse, unavailable
from app.intelligence.gazetteer import Gazetteer
from app.intelligence.policy import DEFAULT_POLICY, Policy
from app.intelligence.roles import citizen, hydraulic, impact, temporal

log = get_logger("pipeline")
ROLE_VERSIONS = {
    "temporal": temporal.VERSION,
    "hydraulic": hydraulic.VERSION,
    "citizen": citizen.VERSION,
    "impact": impact.VERSION,
}


def _guarded(
    role: str, dma_id: str, disabled: set[str], call: Callable[[], RoleOutput]
) -> RoleOutput:
    if role in disabled:
        return unavailable(role, "role_disabled")
    try:
        return call()
    except Exception as exc:  # one failing role must not take the queue down
        log.error("role.failed", role=role, dma_id=dma_id, error=type(exc).__name__)
        return unavailable(role, f"role_error_{type(exc).__name__}")


def _repair_closed_at(orders: list[WorkOrderIn], as_of: datetime) -> datetime | None:
    """When the latest leak work order was closed, if any. Drift detection restarts there."""
    closed = [
        o.closed_at
        for o in orders
        if o.type == "suspected_leak"
        and o.status == "closed"
        and o.closed_at
        and o.closed_at <= as_of
    ]
    return max(closed, default=None)


def score(request: ScoringRequest, policy: Policy = DEFAULT_POLICY) -> ScoringResponse:
    started = time.perf_counter()
    timings: dict[str, float] = {}
    disabled = set(request.disabled_roles)
    as_of = request.as_of

    # Work shared by all DMAs, each isolated so a failure costs one role, not the run.
    anomaly_model = None
    if "temporal" not in disabled:
        try:
            anomaly_model = temporal.fit_anomaly_model(request.metrics, as_of, policy.temporal)
        except Exception as exc:
            log.error("anomaly_model.failed", error=type(exc).__name__)
    timings["anomaly_model"] = (time.perf_counter() - started) * 1000

    annotated: list[citizen.AnnotatedReport] | None = None
    citizen_error = "role_disabled"
    mark = time.perf_counter()
    if "citizen" not in disabled:
        try:
            gazetteer = Gazetteer(
                request.landmarks,
                list(request.dmas),
                policy.citizen.fuzzy_match_score,
                policy.citizen.nearest_centroid_km,
            )
            annotated = citizen.annotate_reports(request.reports, gazetteer, policy.citizen)
        except Exception as exc:
            citizen_error = f"role_error_{type(exc).__name__}"
            log.error("role.failed", role="citizen", error=type(exc).__name__)
    timings["report_annotation"] = (time.perf_counter() - mark) * 1000

    mark = time.perf_counter()
    items: list[QueueItem] = []
    for dma in request.dmas:
        d = dma.dma_id
        orders = request.work_orders.get(d, [])
        repaired_at = _repair_closed_at(orders, as_of)
        t = _guarded(
            "temporal",
            d,
            disabled,
            partial(
                temporal.temporal_role,
                d,
                request.metrics.get(d, []),
                as_of,
                policy.temporal,
                overlay_flags=request.overlay_flags.get(d),
                cusum_reset_at=repaired_at,
                anomaly_model=anomaly_model,
            ),
        )
        h = _guarded(
            "hydraulic",
            d,
            disabled,
            partial(
                hydraulic.hydraulic_role,
                d,
                request.pressure_events.get(d, []),
                orders,
                request.sensors.get(d, []),
                as_of,
                policy.hydraulic,
            ),
        )
        if annotated is None:
            c = unavailable("citizen", citizen_error)
        else:
            c = _guarded(
                "citizen",
                d,
                disabled,
                partial(citizen.citizen_role, d, annotated, as_of, policy.citizen),
            )
        fused = fuse(
            t,
            h,
            c,
            policy.fusion,
            repaired=repaired_at is not None,
            global_ingest_status=request.global_ingest_status,
        )
        loss_band = t.details.get("loss_band_kl_day", [0, 0])
        i = _guarded(
            "impact",
            d,
            disabled,
            partial(
                impact.impact_role,
                dma,
                loss_band,
                [site for site in request.critical_sites if site.dma_id == d],
                orders,
                as_of,
                policy.impact,
            ),
        )
        impact_score = i.signal if i.status != "unavailable" else 0.0
        if i.status == "unavailable":
            fused.caveats.append("role_unavailable_impact")
            fused.review_required = True
            fused.review_reasons.append("role_unavailable:impact")
            fused.degraded = True
            # The rank is missing its impact half, so it cannot be trusted as "high" either.
            fused.confidence = min(fused.confidence, policy.fusion.cap_degraded)
            fused.confidence_band = band_for(fused.confidence, policy.fusion)
            if "role_unavailable" not in fused.caps_applied:
                fused.caps_applied.append("role_unavailable")
        items.append(
            QueueItem(
                dma_id=d,
                dma_name=dma.name,
                zone_code=dma.zone_code,
                priority_score=round(
                    impact.priority_score(fused.risk, impact_score, policy.impact), 1
                ),
                assessment=fused.assessment,
                patterns=fused.patterns,
                risk=round(fused.risk, 2),
                confidence=fused.confidence,
                confidence_band=fused.confidence_band,
                confidence_breakdown=fused.confidence_breakdown,
                caps_applied=fused.caps_applied,
                review_required=fused.review_required,
                review_reasons=fused.review_reasons,
                degraded=fused.degraded,
                frozen_since=fused.frozen_since,
                conflicts=fused.conflicts,
                alternatives_considered=fused.alternatives,
                human_decisions=fused.human_decisions,
                factor_breakdown={
                    **fused.factor_breakdown,
                    "impact": {
                        k: i.details.get(k) for k in ("loss", "critical_sites", "population", "sla")
                    },
                    "impact_score": round(impact_score, 3),
                },
                loss_band_kl_day=loss_band,
                next_step=fused.next_step,
                caveats=fused.caveats,
                evidence=[*t.evidence, *h.evidence, *c.evidence, *i.evidence],
                role_status={r.role: r.status for r in (t, h, c, i)},
                role_details={r.role: {**r.details, "gaps": r.gaps} for r in (t, h, c, i)},
            )
        )
    timings["roles_and_fusion"] = (time.perf_counter() - mark) * 1000

    # Highest priority first; ties go to the tighter SLA, then to a stable id order.
    def order(item: QueueItem) -> tuple[float, float, str]:
        sla = item.role_details["impact"].get("sla_hours_remaining")
        return (-item.priority_score, float("inf") if sla is None else sla, item.dma_id)

    items.sort(key=order)
    for rank, item in enumerate(items, start=1):
        item.rank = rank

    crew_plan = plan_crews(items, request.crews, as_of, policy.impact)
    for item in items:
        item.explanation = explainer.explain(item)
        log.info(
            "fusion.decision",
            dma_id=item.dma_id,
            rank=item.rank,
            priority=item.priority_score,
            assessment=item.assessment,
            risk=item.risk,
            confidence=item.confidence,
            band=item.confidence_band,
            review_required=item.review_required,
            caps=item.caps_applied,
            policy_version=policy.version,
        )
        for conflict in item.conflicts:
            log.warning("fusion.conflict", dma_id=item.dma_id, rule=conflict.code)

    needing_review = [
        {
            "report_id": r.report.report_id,
            "reason": r.resolution.method,
            "candidates": r.resolution.candidates,
            "ts": r.report.ts,
        }
        for r in (annotated or [])
        if r.resolution.needs_review
    ]
    timings["total"] = (time.perf_counter() - started) * 1000
    return ScoringResponse(
        as_of=as_of,
        policy_version=policy.version,
        items=items,
        crew_plan=crew_plan,
        reports_needing_review=needing_review,
        role_versions=ROLE_VERSIONS,
        global_ingest_status=request.global_ingest_status,
        disabled_roles=sorted(disabled),
        timings_ms={k: round(v, 1) for k, v in timings.items()},
    )
