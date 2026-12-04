"""The fusion policy: one place where role outputs become an assessment.

Two numbers are kept apart on purpose:

* risk       - how strong the evidence of physical loss is (from role signals);
* confidence - how far that assessment can be trusted (from role data quality).

Stale data lowers confidence and leaves risk at its last known value. A dying sensor must
never make a real leak slide down the queue.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.intelligence.contracts import Alternative, Conflict, RoleOutput
from app.intelligence.policy import FusionPolicy
from app.intelligence.roles.temporal import LOSS_PATTERNS

SIGNAL_ROLES = ("temporal", "hydraulic", "citizen")

NEXT_STEP = {
    "suspected_physical_loss": "acoustic_survey",
    "loss_plus_demand": "acoustic_survey",
    "emerging_drift": "acoustic_survey",
    "report_driven_suspicion": "field_verification",
    "hydraulic_stress_unconfirmed": "field_verification",
    "billing_artifact": "meter_billing_audit",
    "unusual_pattern_unclassified": "dma_review",
    "demand_surge": "monitor",
    "recovering": "monitor_recovery",
    "insufficient_data": "restore_data_feed",
    "fallback_ranked": "manual_review",
    "normal": "none",
}
_FIELD_STEPS = {"acoustic_survey", "field_verification"}


@dataclass
class Fused:
    assessment: str
    patterns: list[str]
    risk: float
    confidence: float
    confidence_band: str
    confidence_breakdown: dict[str, float]
    caps_applied: list[str]
    review_required: bool
    review_reasons: list[str]
    degraded: bool
    frozen_since: datetime | None
    conflicts: list[Conflict]
    alternatives: list[Alternative]
    human_decisions: list[str]
    factor_breakdown: dict[str, Any]
    next_step: str
    caveats: list[str] = field(default_factory=list)


def unavailable(role: str, reason: str) -> RoleOutput:
    return RoleOutput(
        role=role, version="-", status="unavailable", signal=0.0, quality=0.0, gaps=[reason]
    )


def band_for(confidence: float, policy: FusionPolicy) -> str:
    if confidence >= policy.band_high:
        return "high"
    return "medium" if confidence >= policy.band_medium else "low"


def _pct(value: Any) -> str:
    return "n/a" if value is None else f"{value:+.1f}%"


def _conflicts(
    t: RoleOutput, h: RoleOutput, c: RoleOutput, repaired: bool, policy: FusionPolicy
) -> list[Conflict]:
    found: list[Conflict] = []
    if not policy.enable_conflict_rules:
        return found
    td, cd = t.details, c.details
    temporal_fresh = t.status != "unavailable" and t.quality >= policy.conflict_fresh_quality
    if c.signal >= policy.conflict_citizen_min and t.signal <= 0 and temporal_fresh:
        found.append(
            Conflict(
                code="C1_reports_vs_flat_metrics",
                summary=(
                    f"{cd.get('raw_count')} citizen reports ({cd.get('distinct_signals')} distinct) "
                    f"but flow readings are flat: night flow {_pct(td.get('night_flow_uplift_pct'))} "
                    "against baseline."
                ),
            )
        )
    if "billing_batch" in td.get("flags", []) and t.primary_pattern in LOSS_PATTERNS:
        found.append(
            Conflict(
                code="C2_artifact_vs_night_flow",
                summary=(
                    "Readings carry a billing-batch flag, yet night flow is up "
                    f"{_pct(td.get('night_flow_uplift_pct'))}. Both a data artifact and a physical "
                    "loss are possible."
                ),
            )
        )
    if (
        h.details.get("pressure_component", 0) >= policy.conflict_pressure_min
        and t.signal < 0  # strictly flat; "recovering" (0) is not a contradiction
        and temporal_fresh
    ):
        found.append(
            Conflict(
                code="C3_pressure_vs_flat_flow",
                summary="A significant pressure event is recorded but flow readings are flat.",
            )
        )
    if repaired and t.primary_pattern in LOSS_PATTERNS:
        found.append(
            Conflict(
                code="C4_closed_but_still_high",
                summary="A leak work order was closed as resolved, but the loss pattern persists.",
            )
        )
    return found


def _assessment(t: RoleOutput, h: RoleOutput, c: RoleOutput, conflicts: list[Conflict]) -> str:
    if any(x.code == "C1_reports_vs_flat_metrics" for x in conflicts):
        return "report_driven_suspicion"
    if t.status == "unavailable" or t.primary_pattern is None:
        # Without flow evidence nothing can be called a loss; say what the other roles see.
        if c.signal >= 0.5:
            return "report_driven_suspicion"
        if h.signal >= 0.5:
            return "hydraulic_stress_unconfirmed"
        return "insufficient_data"
    return t.primary_pattern


def _alternatives(
    assessment: str, t: RoleOutput, h: RoleOutput, c: RoleOutput
) -> list[Alternative]:
    """Built from the rules that did and did not fire, using the same stored readings."""
    td, cd = t.details, c.details
    if t.status == "unavailable" or not td:
        return [
            Alternative(
                hypothesis="physical_loss",
                verdict="not_excluded",
                reason="Flow analysis is unavailable, so a physical loss can be neither supported nor ruled out.",
            )
        ]
    nf, cons, infl = (
        td.get("night_flow_uplift_pct"),
        td.get("consumption_change_pct"),
        td.get("inflow_change_pct"),
    )
    al = td.get("apparent_loss_kl_day")
    feed = h.details.get("feed_status", "unknown")
    flags = [f for f in td.get("flags", []) if f != "ok"]
    out: list[Alternative] = []

    loss_like = assessment in LOSS_PATTERNS
    out.append(
        Alternative(
            hypothesis="physical_loss",
            verdict="supported" if loss_like else "rejected" if t.signal < 0 else "not_excluded",
            reason=(
                f"Night flow {_pct(nf)} against baseline; apparent loss "
                f"{'n/a' if al is None else f'{al} kL/day'}."
            ),
        )
    )
    billing = assessment == "billing_artifact"
    out.append(
        Alternative(
            hypothesis="billing_or_metering_artifact",
            verdict="supported" if billing else "rejected",
            reason=(
                f"Consumption {_pct(cons)} with inflow {_pct(infl)} and night flow {_pct(nf)}: "
                + (
                    "consumption jumped alone and apparent loss went negative."
                    if billing
                    else "consumption did not jump on its own."
                )
            ),
        )
    )
    demand = assessment in ("demand_surge", "loss_plus_demand")
    out.append(
        Alternative(
            hypothesis="demand_surge",
            verdict="supported" if demand else "rejected",
            reason=(
                f"Consumption {_pct(cons)} and inflow {_pct(infl)} "
                + ("rose together." if demand else "did not rise together.")
            ),
        )
    )
    suspect = bool(flags) or feed in ("stale", "offline")
    out.append(
        Alternative(
            hypothesis="sensor_or_data_fault",
            verdict="not_excluded" if suspect else "rejected",
            reason=(
                f"Pressure feed is {feed.replace('_', ' ')}; reading flags: {', '.join(flags) or 'none'}."
            ),
        )
    )
    if cd.get("raw_count"):
        amplified = cd.get("amplification_ratio", 1) >= 2
        out.append(
            Alternative(
                hypothesis="amplified_reports",
                verdict="not_excluded" if amplified else "rejected",
                reason=(
                    f"{cd['raw_count']} reports reduce to {cd['distinct_signals']} distinct signals; "
                    f"{round(cd.get('social_share', 0) * 100)}% came from social media."
                ),
            )
        )
    if assessment == "report_driven_suspicion":
        out.append(
            Alternative(
                hypothesis="local_service_issue",
                verdict="not_excluded",
                reason="A closed valve, airlock or building pump fault would produce reports without a DMA-level flow change.",
            )
        )
    return out


def _human_decisions(assessment: str, next_step: str, review: bool) -> list[str]:
    decisions = []
    if next_step in _FIELD_STEPS:
        decisions.append("Whether to send a crew, and which one. The system only suggests.")
    if assessment in LOSS_PATTERNS:
        decisions.append("Whether to excavate. Only after a field survey confirms a location.")
        decisions.append("Whether to warn critical sites in the area about low pressure.")
    if assessment == "report_driven_suspicion":
        decisions.append(
            "Whether the reports describe one incident, and whether it is a supply fault or a loss."
        )
    if assessment == "billing_artifact":
        decisions.append("Whether to correct the billing batch. The system never changes billing.")
    if assessment in (
        "unusual_pattern_unclassified",
        "insufficient_data",
        "hydraulic_stress_unconfirmed",
    ):
        decisions.append("What this pattern is. The system does not recognise it.")
    if review:
        decisions.append(
            "Whether this assessment is sound enough to act on. Review is required first."
        )
    return decisions


def fuse(
    t: RoleOutput,
    h: RoleOutput,
    c: RoleOutput,
    policy: FusionPolicy,
    *,
    repaired: bool = False,
    global_ingest_status: str = "ok",
) -> Fused:
    conflicts = _conflicts(t, h, c, repaired, policy)
    assessment = _assessment(t, h, c, conflicts)

    # ---- risk: weighted log-odds of the role signals
    terms = {
        "prior": policy.prior_log_odds,
        "temporal": policy.weight_temporal * t.signal,
        "hydraulic": policy.weight_hydraulic * h.signal,
        "citizen": policy.weight_citizen * c.signal,
    }
    risk = 1 / (1 + math.exp(-sum(terms.values())))

    # ---- confidence: weighted role quality, then ceilings
    q_hydraulic = h.quality
    if any(x.code == "C1_reports_vs_flat_metrics" for x in conflicts):
        # Reports say "problem", flow says "nothing": trust in the hydraulic reading drops.
        q_hydraulic *= policy.conflict_hydraulic_discount
    breakdown = {"temporal": t.quality, "hydraulic": round(q_hydraulic, 4), "citizen": c.quality}
    confidence = (
        policy.confidence_weight_temporal * t.quality
        + policy.confidence_weight_hydraulic * q_hydraulic
        + policy.confidence_weight_citizen * c.quality
    )

    flags = t.details.get("flags", [])
    feed = h.details.get("feed_status")
    missing = [r.role for r in (t, h, c) if r.status == "unavailable"]
    caps: list[tuple[str, float]] = [("generated_baseline", policy.cap_global)]
    if "stale" in flags:
        caps.append(("stale_readings", policy.cap_degraded))
    if feed == "stale":
        caps.append(("stale_pressure_feed", policy.cap_degraded))
    if "thin_real_history" in t.gaps:
        caps.append(("thin_history", policy.cap_degraded))
    if missing:
        caps.append(("role_unavailable", policy.cap_degraded))
    if conflicts:
        caps.append(("unresolved_conflict", policy.cap_unsafe))
    if feed == "offline":
        caps.append(("pressure_sensor_offline", policy.cap_unsafe))
    if global_ingest_status == "down":
        caps.append(("ingest_down", policy.cap_unsafe))
    applied: list[str] = []
    if policy.enable_confidence_caps:
        raw = confidence
        confidence = min([confidence, *(ceiling for _, ceiling in caps)])
        # Every ceiling in force that keeps this item out of the high band, plus the global
        # ceiling when it is the one that binds.
        applied = [
            name
            for name, ceiling in caps
            if ceiling < policy.band_high or (raw > ceiling and ceiling == confidence)
        ]
    confidence = round(confidence, 2)
    band = band_for(confidence, policy)

    # ---- review
    reasons = [x.code for x in conflicts] + [f"role_unavailable:{role}" for role in missing]
    if band == "low":
        reasons.append("low_confidence")
    if c.quality < policy.unresolved_reports_quality and c.status != "unavailable":
        reasons.append("report_locations_unresolved")
    if assessment in ("unusual_pattern_unclassified", "insufficient_data"):
        reasons.append("pattern_not_recognised")
    review = bool(reasons)

    next_step = NEXT_STEP.get(assessment, "dma_review")
    if assessment in LOSS_PATTERNS and band == "low":
        next_step = "field_verification"  # verify the data before committing a survey crew

    # ---- caveats and degraded state
    caveats: list[str] = []
    degraded = False
    frozen_since: datetime | None = None
    if feed in ("stale", "offline"):
        degraded = True
        frozen_since = h.details.get("last_live_at")
        caveats.append(f"pressure_feed_{feed}")
    bad_flags = [f for f in flags if f in ("stale", "estimated", "interpolated")]
    if bad_flags:
        degraded = True
        caveats.append("readings_" + "_".join(sorted(bad_flags)))
        frozen_since = frozen_since or t.details.get("observed_at")
    if "thin_real_history" in t.gaps:
        caveats.append("thin_real_history")
    if "inflow_missing_apparent_loss_unknown" in t.gaps:
        caveats.append("inflow_missing")
    if "no_pressure_sensor" in h.gaps:
        caveats.append("no_pressure_sensor")
    caveats += [f"role_unavailable_{role}" for role in missing]
    if global_ingest_status != "ok":
        caveats.append(f"ingest_{global_ingest_status}")

    patterns = [p.code for r in (t, h, c) for p in r.patterns if p.code != "normal"]
    return Fused(
        assessment=assessment,
        patterns=patterns,
        risk=round(risk, 4),
        confidence=confidence,
        confidence_band=band,
        confidence_breakdown=breakdown,
        caps_applied=applied,
        review_required=review,
        review_reasons=reasons,
        degraded=degraded or bool(missing),
        frozen_since=frozen_since,
        conflicts=conflicts,
        alternatives=_alternatives(assessment, t, h, c),
        human_decisions=_human_decisions(assessment, next_step, review),
        factor_breakdown={k: round(v, 3) for k, v in terms.items()},
        next_step=next_step,
        caveats=caveats,
    )
