"""Map and time-series context for the operator UI."""

from datetime import timedelta
from statistics import median
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.priorities import _ranking
from app.db import get_session
from app.ingest.service import get_state
from app.intelligence.policy import DEFAULT_POLICY
from app.models import CriticalSite, Dma, DmaBoundary, DmaMetric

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
