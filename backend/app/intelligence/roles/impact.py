"""Role 4: impact and constraints. Turns "how likely" into "how much it matters right now"."""

from datetime import datetime

from app.intelligence.contracts import DmaIn, Evidence, RoleOutput, SiteIn, WorkOrderIn
from app.intelligence.gazetteer import _haversine_km
from app.intelligence.policy import ImpactPolicy

ROLE = "impact"
VERSION = "1.0.0"
_OPEN = {"open", "assigned", "in_progress", "escalated"}


def impact_role(
    dma: DmaIn,
    loss_band_kl_day: list[int],
    sites: list[SiteIn],
    work_orders: list[WorkOrderIn],
    as_of: datetime,
    policy: ImpactPolicy,
) -> RoleOutput:
    evidence: list[Evidence] = []
    gaps: list[str] = []

    loss_mid = sum(loss_band_kl_day) / 2
    loss = min(1.0, loss_mid / policy.loss_reference_kl_day)

    site_score = 0.0
    nearest: list[dict[str, object]] = []
    for site in sites:
        distance_m = round(
            _haversine_km(dma.centroid_lat, dma.centroid_lon, site.lat, site.lon) * 1000
        )
        site_score += policy.site_weight.get(site.site_type, policy.site_weight["other"])
        nearest.append(
            {
                "site_id": site.site_id,
                "name": site.name,
                "type": site.site_type,
                "distance_m": distance_m,
            }
        )
        evidence.append(
            Evidence(
                source="critical_site",
                ref=site.site_id,
                field="distance_from_dma_centroid_m",
                value=distance_m,
                unit="m",
                note=f"{site.site_type}: {site.name}",
            )
        )
    site_score = min(1.0, site_score)
    nearest.sort(key=lambda s: s["distance_m"])  # type: ignore[arg-type,return-value]

    if dma.population_est is None:
        population = 0.0
        gaps.append("population_unknown")
    else:
        population = min(1.0, dma.population_est / policy.population_reference)

    sla = 0.0
    tightest: WorkOrderIn | None = None
    for order in work_orders:
        if (
            order.status not in _OPEN
            or order.opened_at > as_of
            or order.sla_hours_remaining is None
        ):
            continue
        urgency = max(0.0, 1 - order.sla_hours_remaining / policy.sla_reference_hours)
        if tightest is None or order.sla_hours_remaining < (tightest.sla_hours_remaining or 0):
            tightest = order
        sla = max(sla, urgency)
    if tightest is not None:
        evidence.append(
            Evidence(
                source="work_order",
                ref=tightest.wo_id,
                field="sla_hours_remaining",
                value=tightest.sla_hours_remaining,
                unit="h",
                note="as recorded when the work order was loaded",
            )
        )

    impact = (
        policy.weight_loss * loss
        + policy.weight_sites * site_score
        + policy.weight_population * population
        + policy.weight_sla * sla
    )
    return RoleOutput(
        role=ROLE,
        version=VERSION,
        signal=round(impact, 4),  # for this role the "signal" is the impact score, 0 to 1
        evidence=evidence,
        gaps=gaps,
        details={
            "impact": round(impact, 3),
            "loss": round(loss, 2),
            "critical_sites": round(site_score, 2),
            "population": round(population, 2),
            "sla": round(sla, 2),
            "sla_hours_remaining": None if tightest is None else tightest.sla_hours_remaining,
            "sla_work_order": None if tightest is None else tightest.wo_id,
            "sites": nearest,
            "population_est": dma.population_est,
        },
    )


def priority_score(risk: float, impact: float, policy: ImpactPolicy) -> float:
    return 100 * risk * (policy.impact_floor + (1 - policy.impact_floor) * impact)
