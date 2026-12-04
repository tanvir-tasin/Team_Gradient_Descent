"""Builds the scoring request from the database.

This module deliberately does not import ValidationLabel: ground-truth tags are for offline
validation only and must never reach the scoring path. A test enforces that.
"""

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.service import get_state
from app.intelligence.contracts import (
    CrewIn,
    DmaIn,
    LandmarkIn,
    MetricPoint,
    PressureEventIn,
    ReportIn,
    ScoringRequest,
    SensorStatusIn,
    SiteIn,
    WorkOrderIn,
)
from app.models import (
    CitizenReport,
    Crew,
    CriticalSite,
    Dma,
    DmaBoundary,
    DmaMetric,
    DmaQualityOverlay,
    Landmark,
    PressureEvent,
    SensorFeedStatus,
    WorkOrder,
)

METRIC_LOOKBACK = timedelta(days=45)
REPORT_LOOKBACK = timedelta(hours=48)


class NoDataError(Exception):
    """Nothing has been ingested yet, so there is no replay clock to score at."""


def build_request(session: Session, disabled_roles: list[str] | None = None) -> ScoringRequest:
    state = get_state(session)
    if state.as_of is None:
        raise NoDataError
    as_of = state.as_of

    polygons = {
        b.dma_id: b.geometry["coordinates"]
        for b in session.scalars(select(DmaBoundary))
        if b.geometry.get("type") == "Polygon"
    }
    dmas = [
        DmaIn(
            dma_id=d.dma_id,
            name=d.name,
            zone_code=d.zone_code,
            centroid_lat=d.centroid_lat,
            centroid_lon=d.centroid_lon,
            population_est=d.population_est,
            polygon=polygons.get(d.dma_id),
        )
        for d in session.scalars(select(Dma).order_by(Dma.dma_id))
    ]

    metrics: dict[str, list[MetricPoint]] = defaultdict(list)
    rows = session.scalars(
        select(DmaMetric)
        .where(DmaMetric.ts > as_of - METRIC_LOOKBACK, DmaMetric.ts <= as_of)
        .order_by(DmaMetric.ts)
    )
    for m in rows:
        metrics[m.dma_id].append(
            MetricPoint(
                ts=m.ts,
                metered_consumption_kl=m.metered_consumption_kl,
                night_flow_kl_h=m.night_flow_kl_h,
                inflow_kl=m.inflow_kl,
                flags=list(m.data_quality_flags),
                is_generated=m.is_generated,
                ref=f"dma_metric:{m.id}",
            )
        )

    # The newest overlay per DMA decides which flags are in force.
    overlay_flags: dict[str, list[str]] = {}
    overlays = session.scalars(
        select(DmaQualityOverlay)
        .where(DmaQualityOverlay.applies_at <= as_of)
        .order_by(DmaQualityOverlay.applies_at, DmaQualityOverlay.id)
    )
    for o in overlays:
        overlay_flags[o.dma_id] = list(o.data_quality_flags)

    work_orders: dict[str, list[WorkOrderIn]] = defaultdict(list)
    for w in session.scalars(select(WorkOrder).order_by(WorkOrder.wo_id)):
        work_orders[w.dma_id].append(
            WorkOrderIn(
                wo_id=w.wo_id,
                opened_at=w.opened_at,
                type=w.type,
                status=w.status,
                priority_hint=w.priority_hint,
                sla_hours_remaining=w.sla_hours_remaining,
                assignee_role=w.assignee_role,
                closed_at=w.closed_at,
            )
        )

    events: dict[str, list[PressureEventIn]] = defaultdict(list)
    for e in session.scalars(select(PressureEvent).where(PressureEvent.ts_start <= as_of)):
        events[e.dma_id].append(
            PressureEventIn(
                event_id=e.event_id,
                ts_start=e.ts_start,
                ts_end=e.ts_end,
                severity=e.severity,
                pressure_kpa=e.pressure_kpa,
                sensor_id=e.sensor_id,
            )
        )

    sensors: dict[str, list[SensorStatusIn]] = defaultdict(list)
    for s in session.scalars(select(SensorFeedStatus).order_by(SensorFeedStatus.sensor_id)):
        sensors[s.dma_id].append(
            SensorStatusIn(
                sensor_id=s.sensor_id,
                feed_status=s.feed_status,
                last_live_at=s.last_live_at,
            )
        )

    reports = [
        ReportIn(
            report_id=r.report_id,
            ts=r.ts,
            channel=r.channel,
            text=r.text,
            language=r.language,
            landmark=r.landmark,
            dma_id_hint=r.dma_id_hint,
            lat=r.lat,
            lon=r.lon,
            duplicate_of=r.duplicate_of,
        )
        for r in session.scalars(
            select(CitizenReport)
            .where(CitizenReport.ts > as_of - REPORT_LOOKBACK, CitizenReport.ts <= as_of)
            .order_by(CitizenReport.ts, CitizenReport.report_id)
        )
    ]

    return ScoringRequest(
        as_of=as_of,
        dmas=dmas,
        metrics=dict(metrics),
        overlay_flags=overlay_flags,
        work_orders=dict(work_orders),
        pressure_events=dict(events),
        sensors=dict(sensors),
        reports=reports,
        landmarks=[
            LandmarkIn(landmark=x.landmark, aliases=x.aliases.split("|"), dma_id=x.dma_id)
            for x in session.scalars(select(Landmark).order_by(Landmark.landmark_id))
        ],
        critical_sites=[
            SiteIn(
                site_id=s.site_id,
                name=s.name,
                site_type=s.site_type,
                dma_id=s.dma_id,
                lat=s.lat,
                lon=s.lon,
            )
            for s in session.scalars(select(CriticalSite).order_by(CriticalSite.site_id))
        ],
        crews=[
            CrewIn(
                crew_id=c.crew_id,
                crew_name=c.crew_name,
                crew_type=c.crew_type,
                assignee_role=c.assignee_role,
                shift=c.shift,
                shift_start=c.shift_start,
                shift_end=c.shift_end,
                status=c.status,
                base_zone_code=c.base_zone_code,
                max_jobs_per_shift=c.max_jobs_per_shift,
            )
            for c in session.scalars(select(Crew).order_by(Crew.crew_id))
        ],
        global_ingest_status=state.global_ingest_status,
        disabled_roles=sorted({*(disabled_roles or []), *(state.disabled_roles or [])}),
    )
