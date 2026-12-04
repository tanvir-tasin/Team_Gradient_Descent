"""Builds role inputs straight from Data_Pack files. Used by tests and offline evaluation;
the running service builds the same inputs from the database."""

from collections import defaultdict
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.ingest.files import read_document, read_rows
from app.ingest.history import generate_baseline
from app.ingest.validation import validate_rows
from app.intelligence.contracts import (
    DmaGeo,
    LandmarkIn,
    MetricPoint,
    PressureEventIn,
    ReportIn,
    SensorStatusIn,
    WorkOrderIn,
)


def _pack() -> Path:
    return get_settings().data_pack_dir


def _records(entity: str, path: Path, master: set[str]) -> list[dict[str, Any]]:
    accepted, rejected = validate_rows(entity, read_rows(path), master)
    if rejected:
        raise ValueError(f"{path.name}: unexpected rejections {[r.reasons for r in rejected]}")
    return [a.record for a in accepted]


def master_ids() -> set[str]:
    return {r["dma_id"] for r in read_rows(_pack() / "samples" / "dma_master.csv")}


def load_metrics(*extra: str, seed_offset: int = 0, with_labels: bool = False) -> Any:
    """Starter rows plus the generated baseline, plus any scenario overlay files (paths
    relative to Data_Pack/scenarios). Labels are returned only on request, for validation."""
    master = master_ids()
    paths = [_pack() / "samples" / "dma_metrics.csv", *(_pack() / "scenarios" / e for e in extra)]
    by_dma: dict[str, list[MetricPoint]] = defaultdict(list)
    labels: dict[tuple[str, Any], str] = {}
    starter: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for index, path in enumerate(paths):
        for r in _records("dma_metrics", path, master):
            if r.get("ground_truth_tag"):
                labels[(r["dma_id"], r["ts"])] = r["ground_truth_tag"]
            if index == 0:
                starter[r["dma_id"]].append(r)
            by_dma[r["dma_id"]].append(
                MetricPoint(
                    ts=r["ts"],
                    metered_consumption_kl=r["metered_consumption_kl"],
                    night_flow_kl_h=r["night_flow_kl_h"],
                    inflow_kl=r.get("inflow_kl"),
                    flags=r["data_quality_flags"],
                    ref=f"{r['dma_id']}@{r['ts']:%Y-%m-%dT%H:%MZ}",
                )
            )
    for dma_id, rows in starter.items():
        anchor = min(rows, key=lambda r: r["ts"])
        for g in generate_baseline(dma_id, anchor, seed_offset=seed_offset):
            by_dma[dma_id].append(
                MetricPoint(
                    ts=g["ts"],
                    metered_consumption_kl=g["metered_consumption_kl"],
                    night_flow_kl_h=g["night_flow_kl_h"],
                    inflow_kl=g["inflow_kl"],
                    is_generated=True,
                )
            )
    result = {d: sorted(rows, key=lambda m: m.ts) for d, rows in by_dma.items()}
    return (result, labels) if with_labels else result


def load_reports(*extra: str) -> list[ReportIn]:
    master = master_ids()
    paths = [
        _pack() / "samples" / "citizen_reports.csv",
        *(_pack() / "scenarios" / e for e in extra),
    ]
    return [ReportIn(**r) for path in paths for r in _records("citizen_reports", path, master)]


def load_work_orders() -> dict[str, list[WorkOrderIn]]:
    out: dict[str, list[WorkOrderIn]] = defaultdict(list)
    for r in _records("work_orders", _pack() / "samples" / "work_orders.csv", master_ids()):
        out[r["dma_id"]].append(WorkOrderIn(**{k: v for k, v in r.items() if k != "dma_id"}))
    return out


def load_pressure() -> tuple[dict[str, list[PressureEventIn]], dict[str, list[SensorStatusIn]]]:
    events: dict[str, list[PressureEventIn]] = defaultdict(list)
    sensors: dict[str, list[SensorStatusIn]] = defaultdict(list)
    for r in _records("pressure_events", _pack() / "samples" / "pressure_events.csv", master_ids()):
        events[r["dma_id"]].append(
            PressureEventIn(
                event_id=r["event_id"],
                ts_start=r["ts_start"],
                ts_end=r.get("ts_end"),
                severity=r["severity"],
                pressure_kpa=r["pressure_kpa"],
                sensor_id=r.get("sensor_id"),
            )
        )
        if r.get("sensor_id"):
            sensors[r["dma_id"]].append(
                SensorStatusIn(sensor_id=r["sensor_id"], feed_status=r.get("feed_status") or "live")
            )
    return events, sensors


def load_gazetteer_inputs() -> tuple[list[LandmarkIn], list[DmaGeo]]:
    master = master_ids()
    landmarks = [
        LandmarkIn(landmark=r["landmark"], aliases=r["aliases"].split("|"), dma_id=r["dma_id"])
        for r in _records(
            "landmark_gazetteer", _pack() / "samples" / "landmark_gazetteer.csv", master
        )
    ]
    polygons = {
        f["properties"]["dma_id"]: f["geometry"]["coordinates"]
        for f in read_document(_pack() / "samples" / "dma_boundaries.geojson")["features"]
    }
    geos = [
        DmaGeo(
            dma_id=r["dma_id"],
            centroid_lat=r["centroid_lat"],
            centroid_lon=r["centroid_lon"],
            polygon=polygons.get(r["dma_id"]),
        )
        for r in _records("dma_master", _pack() / "samples" / "dma_master.csv", master)
    ]
    return landmarks, geos
