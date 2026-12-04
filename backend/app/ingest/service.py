"""Stores validated rows, records rejections and moves the replay clock."""

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.logging_config import get_logger
from app.core.metrics import INGEST_BATCH_SECONDS, INGEST_REJECTIONS, INGEST_ROWS, REPLAY_CLOCK
from app.core.redaction import redact_row
from app.ingest.history import generate_baseline
from app.ingest.validation import Accepted, Rejected, validate_document, validate_rows
from app.models import (
    CitizenReport,
    Crew,
    CriticalSite,
    Dma,
    DmaBoundary,
    DmaMetric,
    DmaQualityOverlay,
    IngestBatch,
    IngestRejection,
    Landmark,
    LandmarkAlias,
    PressureEvent,
    SensorFeedStatus,
    SystemState,
    ValidationLabel,
    WorkOrder,
    WorkOrderEvent,
)

log = get_logger("ingest")


@dataclass
class BatchResult:
    batch_id: int
    entity: str
    received: int = 0
    accepted: int = 0
    skipped_duplicate: int = 0
    rejected: int = 0
    rejections: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "entity": self.entity,
            "received": self.received,
            "accepted": self.accepted,
            "skipped_duplicate": self.skipped_duplicate,
            "rejected": self.rejected,
            "rejections": self.rejections,
        }


class IngestError(Exception):
    """The request as a whole cannot be processed (unknown entity, missing target)."""

    def __init__(self, code: str, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.code, self.detail, self.status_code = code, detail, status_code


# ---- helpers -----------------------------------------------------------------------------


def known_dma_ids(session: Session) -> set[str]:
    return set(session.scalars(select(Dma.dma_id)))


def get_state(session: Session) -> SystemState:
    state = session.get(SystemState, 1)
    if state is None:
        state = SystemState(id=1)
        session.add(state)
        session.flush()
    return state


def advance_clock(session: Session, candidate: datetime | None) -> None:
    """The replay clock is the latest event time ingested so far. It never moves back here."""
    if candidate is None:
        return
    state = get_state(session)
    if state.as_of is None or candidate > state.as_of:
        state.as_of = candidate
        REPLAY_CLOCK.set(candidate.timestamp())


def touch(session: Session) -> None:
    """Mark the data as changed so the next queue read re-scores."""
    state = get_state(session)
    state.data_version = (state.data_version or 0) + 1


def _open_batch(session: Session, entity: str, source: str, filename: str | None) -> IngestBatch:
    batch = IngestBatch(entity=entity, source=source, filename=filename)
    session.add(batch)
    session.flush()
    return batch


def _record_rejections(
    session: Session, batch: IngestBatch, result: BatchResult, rejected: list[Rejected]
) -> None:
    for item in rejected:
        session.add(
            IngestRejection(
                batch_id=batch.id,
                entity=batch.entity,
                row_number=item.row_number,
                reasons=item.reasons,
                raw_redacted=redact_row(item.raw),
            )
        )
        result.rejections.append({"row_number": item.row_number, "reasons": item.reasons})
        for reason in item.reasons:
            INGEST_REJECTIONS.labels(batch.entity, reason).inc()
        # Reason codes and position only: rejected values never reach the log.
        log.warning(
            "ingest.rejected",
            entity=batch.entity,
            batch_id=batch.id,
            row_number=item.row_number,
            reasons=item.reasons,
        )
    result.rejected = len(rejected)


def _close_batch(batch: IngestBatch, result: BatchResult) -> None:
    batch.received, batch.accepted = result.received, result.accepted
    batch.skipped_duplicate, batch.rejected = result.skipped_duplicate, result.rejected
    INGEST_ROWS.labels(result.entity, "accepted").inc(result.accepted)
    INGEST_ROWS.labels(result.entity, "skipped_duplicate").inc(result.skipped_duplicate)
    INGEST_ROWS.labels(result.entity, "rejected").inc(result.rejected)
    log.info(
        "ingest.batch_completed",
        entity=result.entity,
        batch_id=result.batch_id,
        received=result.received,
        accepted=result.accepted,
        skipped_duplicate=result.skipped_duplicate,
        rejected=result.rejected,
    )


# ---- per-entity persistence --------------------------------------------------------------
# Each function stores one validated record and returns False when it was a duplicate.

Persist = Callable[[Session, dict[str, Any], IngestBatch, list[str]], bool]


def _upsert(session: Session, model: Any, key: str, record: dict[str, Any]) -> bool:
    """Master data is replaced on reload."""
    session.merge(model(**record))
    return True


def _persist_dma(session: Session, r: dict[str, Any], b: IngestBatch, _: list[str]) -> bool:
    return _upsert(session, Dma, "dma_id", r)


def _persist_site(session: Session, r: dict[str, Any], b: IngestBatch, _: list[str]) -> bool:
    return _upsert(session, CriticalSite, "site_id", r)


def _persist_crew(session: Session, r: dict[str, Any], b: IngestBatch, _: list[str]) -> bool:
    return _upsert(session, Crew, "crew_id", r)


def _persist_landmark(session: Session, r: dict[str, Any], b: IngestBatch, _: list[str]) -> bool:
    session.merge(Landmark(**r))
    session.flush()
    session.execute(delete(LandmarkAlias).where(LandmarkAlias.landmark_id == r["landmark_id"]))
    names = dict.fromkeys([r["landmark"], *(a.strip() for a in r["aliases"].split("|"))])
    for alias in names:
        if alias:
            session.add(
                LandmarkAlias(landmark_id=r["landmark_id"], alias=alias, dma_id=r["dma_id"])
            )
    return True


def _persist_metric(session: Session, r: dict[str, Any], b: IngestBatch, _: list[str]) -> bool:
    record = dict(r)
    tag = record.pop("ground_truth_tag", None)
    exists = session.scalar(
        select(DmaMetric.id).where(
            DmaMetric.dma_id == record["dma_id"], DmaMetric.ts == record["ts"]
        )
    )
    if exists is not None:
        return False  # readings are immutable
    session.add(DmaMetric(**record, source=b.source, is_generated=False, batch_id=b.id))
    if tag:
        # Kept apart from the readings so the scoring path cannot reach it.
        labelled = session.scalar(
            select(ValidationLabel.id).where(
                ValidationLabel.dma_id == record["dma_id"], ValidationLabel.ts == record["ts"]
            )
        )
        if labelled is None:
            session.add(
                ValidationLabel(
                    dma_id=record["dma_id"], ts=record["ts"], tag=tag, source=b.filename or b.source
                )
            )
    return True


def _persist_work_order(session: Session, r: dict[str, Any], b: IngestBatch, _: list[str]) -> bool:
    if session.get(WorkOrder, r["wo_id"]) is not None:
        return False  # changes go through the work-order update path, which keeps an audit trail
    session.add(WorkOrder(**r))
    session.flush()
    session.add(
        WorkOrderEvent(
            wo_id=r["wo_id"],
            event_type="created",
            changes={"status": [None, r["status"]]},
            actor="system:ingest",
            source=b.filename or b.source,
            occurred_at=r["opened_at"],
        )
    )
    return True


def _persist_pressure_event(
    session: Session, r: dict[str, Any], b: IngestBatch, _: list[str]
) -> bool:
    if session.get(PressureEvent, r["event_id"]) is not None:
        return False
    session.add(PressureEvent(**r))
    sensor_id = r.get("sensor_id")
    if sensor_id and session.get(SensorFeedStatus, sensor_id) is None:
        session.add(
            SensorFeedStatus(
                sensor_id=sensor_id,
                dma_id=r["dma_id"],
                feed_status=r.get("feed_status") or "live",
                reported_at=r["ts_start"],
            )
        )
        session.flush()
    return True


def _persist_report(session: Session, r: dict[str, Any], b: IngestBatch, review: list[str]) -> bool:
    if session.get(CitizenReport, r["report_id"]) is not None:
        return False
    session.add(CitizenReport(**r, needs_review=bool(review), review_reasons=review, batch_id=b.id))
    return True


# entity -> (persist function, fields that carry event time for the replay clock)
_ROW_ENTITIES: dict[str, tuple[Persist, tuple[str, ...]]] = {
    "dma_master": (_persist_dma, ()),
    "critical_sites": (_persist_site, ()),
    "crews": (_persist_crew, ()),
    "landmark_gazetteer": (_persist_landmark, ()),
    "dma_metrics": (_persist_metric, ("ts",)),
    "work_orders": (_persist_work_order, ("opened_at",)),
    "pressure_events": (_persist_pressure_event, ("ts_start", "ts_end")),
    "citizen_reports": (_persist_report, ("ts",)),
}


def ingest_rows(
    session: Session,
    entity: str,
    rows: Iterable[dict[str, Any]],
    *,
    source: str,
    filename: str | None = None,
) -> BatchResult:
    """Validate and store rows of one entity. Bad rows are rejected; good rows still load."""
    if entity not in _ROW_ENTITIES:
        raise IngestError("unknown_entity", f"Unknown entity '{entity}'.", 404)
    persist, clock_fields = _ROW_ENTITIES[entity]
    started = time.perf_counter()
    batch = _open_batch(session, entity, source, filename)
    result = BatchResult(batch_id=batch.id, entity=entity)

    accepted, rejected = validate_rows(entity, rows, known_dma_ids(session))
    result.received = len(accepted) + len(rejected)
    latest: datetime | None = None
    item: Accepted
    for item in accepted:
        if persist(session, item.record, batch, item.review_reasons):
            result.accepted += 1
            for name in clock_fields:
                value = item.record.get(name)
                if value is not None and (latest is None or value > latest):
                    latest = value
        else:
            result.skipped_duplicate += 1
    _record_rejections(session, batch, result, rejected)
    advance_clock(session, latest)
    if result.accepted:
        touch(session)
    _close_batch(batch, result)
    session.flush()
    INGEST_BATCH_SECONDS.labels(entity).observe(time.perf_counter() - started)
    return result


# ---- documents ---------------------------------------------------------------------------


def _valid_ring(ring: Any) -> bool:
    return (
        isinstance(ring, list)
        and len(ring) >= 4
        and ring[0] == ring[-1]
        and all(
            isinstance(p, list)
            and len(p) >= 2
            and all(isinstance(c, int | float) for c in p[:2])
            and -180 <= p[0] <= 180
            and -90 <= p[1] <= 90
            for p in ring
        )
    )


def _geometry_errors(geometry: Any) -> list[str]:
    if not isinstance(geometry, dict) or geometry.get("type") not in ("Polygon", "MultiPolygon"):
        return ["unsupported_geometry:geometry"]
    polygons = geometry.get("coordinates")
    if geometry["type"] == "Polygon":
        polygons = [polygons]
    ok = isinstance(polygons, list) and all(
        isinstance(poly, list) and poly and all(_valid_ring(ring) for ring in poly)
        for poly in polygons
    )
    return [] if ok else ["invalid_coordinates:geometry"]


def ingest_boundaries(
    session: Session, document: Any, *, source: str, filename: str | None = None
) -> BatchResult:
    """Load DMA polygons from a GeoJSON FeatureCollection."""
    if not isinstance(document, dict) or document.get("type") != "FeatureCollection":
        raise IngestError("invalid_document", "Expected a GeoJSON FeatureCollection.")
    features = document.get("features")
    if not isinstance(features, list):
        raise IngestError("invalid_document", "FeatureCollection has no feature list.")
    batch = _open_batch(session, "dma_boundaries", source, filename)
    result = BatchResult(batch_id=batch.id, entity="dma_boundaries", received=len(features))
    known = known_dma_ids(session)
    rejected: list[Rejected] = []
    for number, feature in enumerate(features, start=1):
        props = feature.get("properties") if isinstance(feature, dict) else None
        dma_id = props.get("dma_id") if isinstance(props, dict) else None
        reasons = [] if dma_id in known else ["not_in_master:dma_id"]
        reasons += _geometry_errors(feature.get("geometry") if isinstance(feature, dict) else None)
        if reasons:
            rejected.append(Rejected(number, reasons, {"dma_id": dma_id}))
            continue
        name = props.get("name") if isinstance(props, dict) else None
        session.merge(DmaBoundary(dma_id=dma_id, name=name, geometry=feature["geometry"]))
        result.accepted += 1
    _record_rejections(session, batch, result, rejected)
    if result.accepted:
        touch(session)
    _close_batch(batch, result)
    session.flush()
    return result


def ingest_pressure_feed_status(
    session: Session, document: Any, *, source: str, filename: str | None = None
) -> BatchResult:
    """Scenario C. Apply each sensor's status and store flag overlays.

    No reading is created or changed: the last known values keep their original observation
    timestamps, and the overlay timestamp records when the flags start to apply.
    """
    errors = validate_document("pressure_feed_status", document)
    if errors:
        raise IngestError("schema_violation", ", ".join(errors), 422)
    batch = _open_batch(session, "pressure_feed_status", source, filename)
    result = BatchResult(batch_id=batch.id, entity="pressure_feed_status")
    known = known_dma_ids(session)
    overlays, sensors = document["dma_metric_overlay"], document["sensors"]
    result.received = len(overlays) + len(sensors)
    rejected: list[Rejected] = []
    latest: datetime | None = None

    overlay_times: list[datetime] = []
    for number, item in enumerate(overlays, start=1):
        if item["dma_id"] not in known:
            rejected.append(Rejected(number, ["not_in_master:dma_id"], dict(item)))
            continue
        applies_at = datetime.fromisoformat(item["ts"].replace("Z", "+00:00"))
        overlay_times.append(applies_at)
        session.add(
            DmaQualityOverlay(
                dma_id=item["dma_id"],
                data_quality_flags=item["data_quality_flags"],
                applies_at=applies_at,
                batch_id=batch.id,
            )
        )
        result.accepted += 1
    reported_at = max(overlay_times) if overlay_times else get_state(session).as_of

    for number, item in enumerate(sensors, start=len(overlays) + 1):
        if item["dma_id"] not in known:
            rejected.append(Rejected(number, ["not_in_master:dma_id"], dict(item)))
            continue
        last_live = datetime.fromisoformat(item["last_live_at"].replace("Z", "+00:00"))
        session.merge(
            SensorFeedStatus(
                sensor_id=item["sensor_id"],
                dma_id=item["dma_id"],
                feed_status=item["feed_status"],
                last_live_at=last_live,
                reported_at=reported_at,
            )
        )
        result.accepted += 1
        latest = max(latest, last_live) if latest else last_live

    get_state(session).global_ingest_status = document["global_ingest_status"]
    touch(session)
    _record_rejections(session, batch, result, rejected)
    advance_clock(session, max([t for t in (*overlay_times, latest) if t], default=None))
    _close_batch(batch, result)
    session.flush()
    log.info(
        "feed.status_applied", batch_id=batch.id, global_status=document["global_ingest_status"]
    )
    return result


def apply_work_order_update(
    session: Session, document: Any, *, source: str, actor: str = "system:ingest"
) -> dict[str, Any]:
    """Scenario E. Merge a partial update into a work order and append the audit event.

    Only the fields present in the update change. Ownership (assignee_role) is preserved.
    """
    errors = validate_document("work_order_update", document)
    if errors:
        raise IngestError("schema_violation", ", ".join(errors), 422)
    order = session.get(WorkOrder, document["wo_id"])
    if order is None:
        raise IngestError("not_found", f"Work order {document['wo_id']} does not exist.", 404)

    changes: dict[str, list[Any]] = {}
    closed_at: datetime | None = None
    for name in ("status", "closed_at", "resolution_code", "notes"):
        if name not in document:
            continue
        new: Any = document[name]
        if name == "closed_at" and new is not None:
            new = closed_at = datetime.fromisoformat(new.replace("Z", "+00:00"))
        old = getattr(order, name)
        if old != new:
            setattr(order, name, new)
            changes[name] = [
                old.isoformat() if isinstance(old, datetime) else old,
                new.isoformat() if isinstance(new, datetime) else new,
            ]
    if changes:
        session.add(
            WorkOrderEvent(
                wo_id=order.wo_id,
                event_type="updated",
                changes=changes,
                actor=actor,
                source=source,
                occurred_at=closed_at or get_state(session).as_of,
            )
        )
        advance_clock(session, closed_at)
        touch(session)
        log.info(
            "work_order.updated", wo_id=order.wo_id, fields=sorted(changes), status=order.status
        )
    session.flush()
    case_closed = None
    if "status" in changes and order.status == "closed":
        from app.cases.service import close_for_work_order  # imported here to avoid a cycle

        case_closed = close_for_work_order(session, order, changes, source)
    return {
        "wo_id": order.wo_id,
        "status": order.status,
        "assignee_role": order.assignee_role,
        "changed": sorted(changes),
        "case_closed": case_closed,
    }


# ---- history extension -------------------------------------------------------------------


def extend_history(session: Session) -> int:
    """Add the generated baseline for every DMA that has readings but no generated rows yet."""
    created = 0
    already = set(
        session.scalars(select(DmaMetric.dma_id).where(DmaMetric.is_generated).distinct())
    )
    dma_ids = session.scalars(select(DmaMetric.dma_id).distinct().order_by(DmaMetric.dma_id)).all()
    for dma_id in dma_ids:
        if dma_id in already:
            continue
        anchor = session.scalars(
            select(DmaMetric).where(DmaMetric.dma_id == dma_id).order_by(DmaMetric.ts).limit(1)
        ).one()
        rows = generate_baseline(
            dma_id,
            {
                "ts": anchor.ts,
                "metered_consumption_kl": anchor.metered_consumption_kl,
                "night_flow_kl_h": anchor.night_flow_kl_h,
                "inflow_kl": anchor.inflow_kl,
            },
        )
        session.add_all(DmaMetric(**row, source="generated", is_generated=True) for row in rows)
        created += len(rows)
    if created:
        touch(session)
    session.flush()
    log.info("history.extended", generated_rows=created)
    return created


def metric_counts(session: Session) -> dict[str, int]:
    rows = session.execute(select(DmaMetric.source, func.count()).group_by(DmaMetric.source)).all()
    return {source: count for source, count in rows}
