"""Fallback ranker, used when the intelligence service cannot be reached.

Plain arithmetic on stored fields: no models, no text analysis, no fusion. It keeps a usable
order on screen, marks every item for manual review, and never claims more than low confidence.
"""

from statistics import median

from app.intelligence import explainer
from app.intelligence.contracts import QueueItem, ScoringRequest, ScoringResponse
from app.intelligence.crew import plan_crews
from app.intelligence.policy import DEFAULT_POLICY, Policy

FALLBACK_CONFIDENCE = 0.40
_OPEN = {"open", "assigned", "in_progress", "escalated"}
_HINT = {"low": 0.3, "medium": 0.6, "high": 1.0}
_WEIGHTS = {
    "night_flow": 0.30,
    "sla": 0.20,
    "sites": 0.15,
    "reports": 0.15,
    "hint": 0.10,
    "age": 0.10,
}


def rank(request: ScoringRequest, reason: str, policy: Policy = DEFAULT_POLICY) -> ScoringResponse:
    as_of = request.as_of
    items: list[QueueItem] = []
    for dma in request.dmas:
        d = dma.dma_id
        rows = sorted((m for m in request.metrics.get(d, []) if m.ts <= as_of), key=lambda m: m.ts)
        uplift = None
        if len(rows) >= 8:
            base = median(m.night_flow_kl_h for m in rows[:-3] or rows[:-1])
            uplift = rows[-1].night_flow_kl_h / base - 1
        orders = [o for o in request.work_orders.get(d, []) if o.status in _OPEN]
        sla_hours = min(
            (o.sla_hours_remaining for o in orders if o.sla_hours_remaining is not None),
            default=None,
        )
        raw_reports = sum(
            1
            for r in request.reports
            if r.dma_id_hint == d and (as_of - r.ts).total_seconds() <= 86400
        )
        sites = [s for s in request.critical_sites if s.dma_id == d]
        factors = {
            "night_flow": 0.0 if uplift is None else min(1.0, max(0.0, uplift / 0.15)),
            "sla": 0.0 if sla_hours is None else max(0.0, 1 - sla_hours / 168),
            "sites": min(1.0, sum(policy.impact.site_weight.get(s.site_type, 0.3) for s in sites)),
            "reports": min(1.0, raw_reports / 10),
            "hint": max((_HINT.get(o.priority_hint or "", 0.0) for o in orders), default=0.0),
            "age": max((min(1.0, (as_of - o.opened_at).days / 14) for o in orders), default=0.0),
        }
        score = 100 * sum(_WEIGHTS[k] * v for k, v in factors.items())
        items.append(
            QueueItem(
                dma_id=d,
                dma_name=dma.name,
                zone_code=dma.zone_code,
                priority_score=round(score, 1),
                assessment="fallback_ranked",
                patterns=[],
                risk=0.0,
                confidence=FALLBACK_CONFIDENCE,
                confidence_band="low",
                confidence_breakdown={},
                caps_applied=["fallback_ranker"],
                review_required=True,
                review_reasons=["fallback_ranker"],
                degraded=True,
                conflicts=[],
                alternatives_considered=[],
                human_decisions=[
                    "Everything. The intelligence service is unavailable, so this order comes from simple rules and has not been checked against the evidence."
                ],
                factor_breakdown={
                    "fallback": {k: round(v, 3) for k, v in factors.items()},
                    "weights": _WEIGHTS,
                },
                loss_band_kl_day=[0, 0],
                next_step="manual_review",
                caveats=["intelligence_unavailable"],
                evidence=[],
                role_status={
                    r: "unavailable" for r in ("temporal", "hydraulic", "citizen", "impact")
                },
                role_details={
                    "temporal": {
                        "night_flow_uplift_pct": None if uplift is None else round(uplift * 100, 1)
                    },
                    "citizen": {
                        "raw_count": raw_reports,
                        "distinct_signals": None,  # the fallback does not deduplicate
                        "window_hours": 24.0,
                    },
                    "impact": {"sla_hours_remaining": sla_hours},
                },
                ranker="fallback",
            )
        )
    items.sort(key=lambda i: (-i.priority_score, i.dma_id))
    for position, item in enumerate(items, start=1):
        item.rank = position
        item.explanation = explainer.explain(item)
    plan = plan_crews(
        items, request.crews, as_of, policy.impact
    )  # review_required: suggests nobody
    plan["note"] = (
        "Fallback ranking in use: no crew is suggested until a person has reviewed the queue."
    )
    return ScoringResponse(
        as_of=as_of,
        policy_version=policy.version,
        ranker="fallback",
        items=items,
        crew_plan={**plan, "fallback_reason": reason},
        global_ingest_status=request.global_ingest_status,
        disabled_roles=request.disabled_roles,
    )
