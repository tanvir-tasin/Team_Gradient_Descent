"""Role 2: hydraulic and asset stress.

The data pack has no pressure time series, only events with a severity label, so this role
scores event severity and recency, open work-order age, and how fresh the sensor feed is.
"""

from datetime import datetime

from app.intelligence.contracts import (
    Evidence,
    Pattern,
    PressureEventIn,
    RoleOutput,
    SensorStatusIn,
    WorkOrderIn,
)
from app.intelligence.policy import HydraulicPolicy

ROLE = "hydraulic"
VERSION = "1.0.0"
_OPEN = {"open", "assigned", "in_progress", "escalated"}


def _hours(later: datetime, earlier: datetime) -> float:
    return (later - earlier).total_seconds() / 3600


def hydraulic_role(
    dma_id: str,
    events: list[PressureEventIn],
    work_orders: list[WorkOrderIn],
    sensors: list[SensorStatusIn],
    as_of: datetime,
    policy: HydraulicPolicy,
) -> RoleOutput:
    evidence: list[Evidence] = []
    patterns: list[Pattern] = []
    gaps: list[str] = []

    pressure = 0.0
    for event in events:
        if event.ts_start > as_of:
            continue
        ongoing = event.ts_end is None or event.ts_end > as_of
        if ongoing:
            recency = policy.recency_ongoing
        else:
            age = _hours(as_of, event.ts_end)  # type: ignore[arg-type]
            recency = policy.recency_24h if age <= 24 else policy.recency_72h if age <= 72 else 0.0
        score = policy.severity[event.severity] * recency
        if score > 0:
            evidence.append(
                Evidence(
                    source="pressure_event",
                    ref=event.event_id,
                    field="pressure_kpa",
                    value=event.pressure_kpa,
                    unit="kPa",
                    observed_at=event.ts_start,
                    note=f"{event.severity} severity, {'ongoing' if ongoing else 'ended'}",
                )
            )
        pressure = max(pressure, score)

    backlog = 0.0
    for order in work_orders:
        if order.status not in _OPEN or order.opened_at > as_of:
            continue
        age_days = _hours(as_of, order.opened_at) / 24
        weight = policy.work_order_type.get(order.type, 0.0)
        backlog = max(backlog, min(1.0, age_days / policy.work_order_full_age_days) * weight)
        evidence.append(
            Evidence(
                source="work_order",
                ref=order.wo_id,
                field="age_days",
                value=round(age_days, 1),
                unit="days",
                observed_at=order.opened_at,
                note=f"{order.type}, {order.status}",
            )
        )

    # The worst feed decides: one dead sensor is enough to lose sight of the DMA.
    rank = {"offline": 0, "stale": 1, "live": 2}
    feed = min((s.feed_status for s in sensors), key=rank.__getitem__, default=None)
    for sensor in sensors:
        evidence.append(
            Evidence(
                source="sensor_feed_status",
                ref=sensor.sensor_id,
                field="feed_status",
                value=sensor.feed_status,
                observed_at=sensor.last_live_at,
                note="observed_at is the last live reading" if sensor.last_live_at else None,
            )
        )

    signal = policy.pressure_weight * pressure + policy.work_order_weight * backlog
    if feed == "live" and signal < policy.quiet_threshold:
        signal = policy.quiet_live_sensor_signal  # a live sensor with nothing to report

    status = "ok"
    if feed is None:
        quality = policy.no_sensor_quality
        gaps.append("no_pressure_sensor")
    else:
        quality = policy.feed_quality[feed]
        if feed != "live":
            status = "degraded"
            gaps.append(f"pressure_feed_{feed}")

    if pressure >= policy.severity["medium"] * policy.recency_72h:
        patterns.append(Pattern(code="pressure_stress", strength=round(pressure, 3)))
    if backlog >= 0.5:
        patterns.append(Pattern(code="aged_work_order", strength=round(backlog, 3)))

    last_live = max((s.last_live_at for s in sensors if s.last_live_at), default=None)
    return RoleOutput(
        role=ROLE,
        version=VERSION,
        status=status,
        signal=round(signal, 3),
        quality=quality,
        patterns=patterns,
        evidence=evidence,
        gaps=gaps,
        details={
            "dma_id": dma_id,
            "pressure_component": round(pressure, 3),
            "work_order_component": round(backlog, 3),
            "feed_status": feed or "no_sensor",
            "last_live_at": last_live,
            "feed_age_minutes": (
                None if last_live is None else round(_hours(as_of, last_live) * 60)
            ),
        },
    )
