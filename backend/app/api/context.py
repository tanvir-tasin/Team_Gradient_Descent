"""Map and time-series context for the operator UI."""

from datetime import date, timedelta
from statistics import median
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.priorities import _ranking
from app.config import get_settings
from app.context_data import weather
from app.db import get_session
from app.ingest.service import get_state
from app.intelligence.policy import DEFAULT_POLICY
from app.models import (
    Case,
    CaseEvent,
    CitizenReport,
    Crew,
    CriticalSite,
    Dma,
    DmaBoundary,
    DmaMetric,
    IngestBatch,
    IngestRejection,
    Landmark,
    PressureEvent,
    RankingSnapshot,
    SensorFeedStatus,
    WorkOrder,
)

router = APIRouter(tags=["context"])
Db = Annotated[Session, Depends(get_session)]
_ITEM_FIELDS = (
    "rank", "priority_score", "assessment", "risk", "confidence", "confidence_band",
    "review_required", "degraded", "next_step",
)  # fmt: skip


@router.get("/map")
def map_data(db: Db) -> dict[str, Any]:
    """DMAs with their queue status, and critical sites. Only 2 of 8 DMAs have a polygon in
    the data pack; the rest are returned as a centroid and marked approximate."""
    ranking = _ranking(db)
    items = {i["dma_id"]: i for i in ranking["items"]}
    polygons = {b.dma_id: b.geometry for b in db.scalars(select(DmaBoundary))}
    return {
        "as_of": ranking["as_of"],
        "note": "Locations in the data pack are synthetic and do not map to real utility assets.",
        "dmas": [
            {
                "dma_id": d.dma_id,
                "name": d.name,
                "zone_code": d.zone_code,
                "centroid": [d.centroid_lat, d.centroid_lon],
                "geometry": polygons.get(d.dma_id),
                "approximate": d.dma_id not in polygons,
                **{k: items.get(d.dma_id, {}).get(k) for k in _ITEM_FIELDS},
            }
            for d in db.scalars(select(Dma).order_by(Dma.dma_id))
        ],
        "sites": [
            {
                "site_id": s.site_id,
                "name": s.name,
                "site_type": s.site_type,
                "dma_id": s.dma_id,
                "position": [s.lat, s.lon],
            }
            for s in db.scalars(select(CriticalSite).order_by(CriticalSite.site_id))
        ],
    }


@router.get("/dmas/{dma_id}/timeseries")
def timeseries(dma_id: str, db: Db) -> dict[str, Any]:
    """Readings for one DMA up to the replay clock, generated rows marked, with the baseline
    the temporal role compares against."""
    if db.get(Dma, dma_id) is None:
        raise HTTPException(404, {"code": "not_found", "message": f"No DMA '{dma_id}'."})
    as_of = get_state(db).as_of
    query = select(DmaMetric).where(DmaMetric.dma_id == dma_id).order_by(DmaMetric.ts)
    if as_of is not None:
        query = query.where(DmaMetric.ts <= as_of, DmaMetric.ts > as_of - timedelta(days=45))
    rows = list(db.scalars(query))
    policy = DEFAULT_POLICY.temporal
    baseline = None
    if rows:
        day = rows[-1].ts.replace(hour=0, minute=0, second=0, microsecond=0)
        window = [
            r
            for r in rows
            if day - timedelta(days=policy.baseline_window_days + policy.baseline_gap_days)
            <= r.ts
            < day - timedelta(days=policy.baseline_gap_days)
        ]
        if window:
            baseline = {
                "night_flow_kl_h": round(median(r.night_flow_kl_h for r in window), 2),
                "days": len(window),
                "from": window[0].ts,
                "to": window[-1].ts,
            }
    return {
        "dma_id": dma_id,
        "as_of": as_of,
        "baseline": baseline,
        "weather": weather.series(rows[0].ts.date(), rows[-1].ts.date()) if rows else [],
        "weather_source": weather.SOURCE,
        "points": [
            {
                "ts": r.ts,
                "night_flow_kl_h": r.night_flow_kl_h,
                "metered_consumption_kl": r.metered_consumption_kl,
                "inflow_kl": r.inflow_kl,
                "apparent_loss_kl": (
                    None
                    if r.inflow_kl is None
                    else round(r.inflow_kl - r.metered_consumption_kl, 1)
                ),
                "is_generated": r.is_generated,
                "flags": list(r.data_quality_flags),
            }
            for r in rows
        ],
    }


def _firing_alerts() -> dict[str, Any]:
    """Alerts from Prometheus, fetched server-side so the browser never talks to it directly.
    If Prometheus cannot be reached the page says so instead of showing an empty, calm list."""
    try:
        reply = httpx.get(f"{get_settings().prometheus_url}/api/v1/alerts", timeout=1.5)
        reply.raise_for_status()
        alerts = reply.json()["data"]["alerts"]
    except (httpx.HTTPError, KeyError, ValueError):
        return {"available": False, "items": []}
    order = {"critical": 0, "warning": 1, "info": 2}
    items = [
        {
            "name": a["labels"].get("alertname", "alert"),
            "severity": a["labels"].get("severity", "info"),
            "state": a.get("state", "firing"),
            "summary": a.get("annotations", {}).get("summary", ""),
            "since": a.get("activeAt"),
        }
        for a in alerts
    ]
    items.sort(key=lambda a: (order.get(a["severity"], 3), a["name"]))
    return {"available": True, "items": items}


@router.get("/overview")
def overview(db: Db) -> dict[str, Any]:
    """Everything the Overview dashboard needs in one call: trends across stored rankings,
    firing alerts, case and ingest activity, and report channels."""
    ranking = _ranking(db)
    as_of = get_state(db).as_of

    snapshots = list(
        db.scalars(select(RankingSnapshot).order_by(RankingSnapshot.id.desc()).limit(20))
    )[::-1]
    trend = []
    for snap in snapshots:
        items = snap.payload["items"]
        trend.append(
            {
                "snapshot_id": snap.id,
                "generated_at": snap.created_at,
                "trigger": snap.trigger,
                "ranker": snap.ranker,
                "high": sum(i["confidence_band"] == "high" for i in items),
                "medium": sum(i["confidence_band"] == "medium" for i in items),
                "low": sum(i["confidence_band"] == "low" for i in items),
                "review": sum(bool(i["review_required"]) for i in items),
                "degraded": sum(bool(i["degraded"]) for i in items),
                "unusual": sum(i["assessment"] != "normal" for i in items),
                "top_priority": max((i["priority_score"] for i in items), default=0),
            }
        )

    case_counts = dict(db.execute(select(Case.status, func.count()).group_by(Case.status)).all())
    events = db.execute(
        select(CaseEvent, Case.case_ref, Case.dma_id)
        .join(Case, Case.id == CaseEvent.case_id)
        .order_by(CaseEvent.id.desc())
        .limit(8)
    ).all()
    batches = db.scalars(select(IngestBatch).order_by(IngestBatch.id.desc()).limit(8)).all()
    reasons = db.execute(
        select(func.unnest(IngestRejection.reasons).label("reason"), func.count())
        .group_by("reason")
        .order_by(func.count().desc())
    ).all()
    channels: dict[str, int] = {}
    if as_of is not None:
        channels = dict(
            db.execute(
                select(CitizenReport.channel, func.count())
                .where(CitizenReport.ts > as_of - timedelta(hours=24), CitizenReport.ts <= as_of)
                .group_by(CitizenReport.channel)
            ).all()
        )

    return {
        "as_of": ranking["as_of"],
        "trend": trend,
        "alerts": _firing_alerts(),
        "cases": {
            "by_status": case_counts,
            "recent": [
                {
                    "case_ref": ref,
                    "dma_id": dma_id,
                    "event_type": e.event_type,
                    "to_status": e.to_status,
                    "actor_role": e.actor_role,
                    "recorded_at": e.recorded_at,
                }
                for e, ref, dma_id in events
            ],
        },
        "ingest": {
            "recent": [
                {
                    "batch_id": b.id,
                    "entity": b.entity,
                    "source": b.source,
                    "accepted": b.accepted,
                    "rejected": b.rejected,
                    "skipped_duplicate": b.skipped_duplicate,
                    "created_at": b.created_at,
                }
                for b in batches
            ],
            "rejections_by_reason": [{"reason": r, "count": n} for r, n in reasons],
        },
        "reports": {
            "by_channel": channels,
            "by_dma": [
                {
                    "dma_id": i["dma_id"],
                    "raw": i["role_details"].get("citizen", {}).get("raw_count") or 0,
                    "distinct": i["role_details"].get("citizen", {}).get("distinct_signals") or 0,
                }
                for i in ranking["items"]
                if (i["role_details"].get("citizen", {}).get("raw_count") or 0) > 0
            ],
        },
        "scoring_ms": ranking.get("timings_ms", {}),
    }


@router.get("/dmas/{dma_id}/context")
def dma_context(dma_id: str, db: Db) -> dict[str, Any]:
    """What surrounds a DMA: its asset graph and the weather on its latest reading.

    Both are context for the operator. Neither feeds a role, fusion or the rank.
    """
    dma = db.get(Dma, dma_id)
    if dma is None:
        raise HTTPException(404, {"code": "not_found", "message": f"No DMA '{dma_id}'."})
    ranking = _ranking(db)
    items = {i["dma_id"]: i for i in ranking["items"]}

    def node(kind: str, node_id: str, label: str, **extra: Any) -> dict[str, Any]:
        return {"id": f"{kind}:{node_id}", "kind": kind, "label": label, **extra}

    nodes: list[dict[str, Any]] = []
    for s in db.scalars(select(SensorFeedStatus).where(SensorFeedStatus.dma_id == dma_id)):
        nodes.append(node("sensor", s.sensor_id, s.sensor_id, status=s.feed_status))
    for site in db.scalars(select(CriticalSite).where(CriticalSite.dma_id == dma_id)):
        nodes.append(node("site", site.site_id, site.name, status=site.site_type))
    for w in db.scalars(select(WorkOrder).where(WorkOrder.dma_id == dma_id)):
        nodes.append(node("work_order", w.wo_id, w.wo_id, status=w.status, detail=w.type))
    for e in db.scalars(select(PressureEvent).where(PressureEvent.dma_id == dma_id)):
        nodes.append(node("pressure_event", e.event_id, e.event_id, status=e.severity))
    for crew in db.scalars(select(Crew).where(Crew.base_zone_code == dma.zone_code)):
        nodes.append(node("crew", crew.crew_id, crew.crew_name, status=crew.status))
    for mark in db.scalars(select(Landmark).where(Landmark.dma_id == dma_id)):
        nodes.append(node("landmark", mark.landmark_id, mark.landmark))
    # The data pack has no parent links between DMAs, so "neighbour" means same zone code.
    neighbours = db.scalars(select(Dma).where(Dma.zone_code == dma.zone_code, Dma.dma_id != dma_id))
    unusual_neighbours = []
    for other in neighbours:
        assessment = items.get(other.dma_id, {}).get("assessment")
        nodes.append(node("neighbour", other.dma_id, other.name, status=assessment or "unknown"))
        if assessment and assessment != "normal":
            unusual_neighbours.append(other.dma_id)

    observed = items.get(dma_id, {}).get("role_details", {}).get("temporal", {}).get("observed_at")
    day = date.fromisoformat(str(observed)[:10]) if observed else None
    mine = items.get(dma_id, {}).get("assessment")
    hint = None
    if unusual_neighbours and mine and mine != "normal":
        hint = (
            f"{', '.join(unusual_neighbours)} in the same zone also shows an unusual pattern. "
            "A shared cause such as a boundary valve or a zone-wide supply change is worth checking."
        )
    return {
        "dma_id": dma_id,
        "zone_code": dma.zone_code,
        "graph": {
            "center": {"id": f"dma:{dma_id}", "kind": "dma", "label": dma.name},
            "nodes": nodes,
            "note": "Neighbours are DMAs with the same zone code; the data pack gives no pipe links.",
        },
        "neighbour_hint": hint,
        "weather": weather.context_for(day) if day else None,
    }
