"""ORM models for master data, observations, ingest bookkeeping and system state."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

TS = DateTime(timezone=True)
BigId = BigInteger


class SystemState(Base):
    """Single-row table holding the replay clock and the global ingest status."""

    __tablename__ = "system_state"
    __table_args__ = (CheckConstraint("id = 1", name="system_state_single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    as_of: Mapped[datetime | None] = mapped_column(TS)
    global_ingest_status: Mapped[str] = mapped_column(String(16), default="ok")
    # Bumped on every accepted change, so a stored ranking can be checked for freshness.
    data_version: Mapped[int] = mapped_column(BigId, default=0, server_default="0")
    # Demo fault switches (admin only, DEMO_MODE only).
    disabled_roles: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), default=list, server_default="{}"
    )
    force_fallback: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


# ---- master data -------------------------------------------------------------------------


class Dma(Base):
    __tablename__ = "dma"

    dma_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    zone_code: Mapped[str] = mapped_column(String(16), index=True)
    centroid_lat: Mapped[float] = mapped_column(Float)
    centroid_lon: Mapped[float] = mapped_column(Float)
    population_est: Mapped[int | None] = mapped_column(Integer)
    pipe_km_est: Mapped[float | None] = mapped_column(Float)
    parent_dma_id: Mapped[str | None] = mapped_column(String(32))


class DmaBoundary(Base):
    __tablename__ = "dma_boundary"

    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(200))
    geometry: Mapped[dict[str, Any]] = mapped_column(JSONB)


class CriticalSite(Base):
    __tablename__ = "critical_site"

    site_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    site_type: Mapped[str] = mapped_column(String(16))
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)


class Crew(Base):
    __tablename__ = "crew"

    crew_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    crew_name: Mapped[str] = mapped_column(String(200))
    crew_type: Mapped[str] = mapped_column(String(32))
    assignee_role: Mapped[str | None] = mapped_column(String(64))
    shift: Mapped[str] = mapped_column(String(8))
    shift_start: Mapped[datetime] = mapped_column(TS)
    shift_end: Mapped[datetime] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(16))
    base_zone_code: Mapped[str | None] = mapped_column(String(16))
    max_jobs_per_shift: Mapped[int | None] = mapped_column(Integer)


class Landmark(Base):
    __tablename__ = "landmark"

    landmark_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    landmark: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[str] = mapped_column(Text)
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)


class LandmarkAlias(Base):
    __tablename__ = "landmark_alias"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    landmark_id: Mapped[str] = mapped_column(
        ForeignKey("landmark.landmark_id", ondelete="CASCADE"), index=True
    )
    alias: Mapped[str] = mapped_column(String(200))
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"))


# ---- observations ------------------------------------------------------------------------


class DmaMetric(Base):
    """One daily (or point-in-time) reading. Rows are immutable once written."""

    __tablename__ = "dma_metric"
    __table_args__ = (UniqueConstraint("dma_id", "ts", name="dma_metric_dma_ts_key"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    ts: Mapped[datetime] = mapped_column(TS)
    metered_consumption_kl: Mapped[float] = mapped_column(Float)
    night_flow_kl_h: Mapped[float] = mapped_column(Float)
    inflow_kl: Mapped[float | None] = mapped_column(Float)
    data_quality_flags: Mapped[list[str]] = mapped_column(ARRAY(String(32)))
    source: Mapped[str] = mapped_column(String(16))  # starter | generated | scenario | api
    is_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_batch.id"))
    ingested_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class ValidationLabel(Base):
    """ground_truth_tag values. Offline validation only; scoring never reads this table."""

    __tablename__ = "validation_label"
    __table_args__ = (UniqueConstraint("dma_id", "ts", name="validation_label_dma_ts_key"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    dma_id: Mapped[str] = mapped_column(String(32))
    ts: Mapped[datetime] = mapped_column(TS)
    tag: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(200))


class SensorFeedStatus(Base):
    __tablename__ = "sensor_feed_status"

    sensor_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    feed_status: Mapped[str] = mapped_column(String(16))
    last_live_at: Mapped[datetime | None] = mapped_column(TS)
    reported_at: Mapped[datetime | None] = mapped_column(TS)


class DmaQualityOverlay(Base):
    """Flags that apply to a DMA from a point in time, without new readings (scenario C)."""

    __tablename__ = "dma_quality_overlay"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    data_quality_flags: Mapped[list[str]] = mapped_column(ARRAY(String(32)))
    applies_at: Mapped[datetime] = mapped_column(TS)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_batch.id"))


class PressureEvent(Base):
    __tablename__ = "pressure_event"

    event_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    ts_start: Mapped[datetime] = mapped_column(TS)
    ts_end: Mapped[datetime | None] = mapped_column(TS)
    severity: Mapped[str] = mapped_column(String(8))
    pressure_kpa: Mapped[float] = mapped_column(Float)
    sensor_id: Mapped[str | None] = mapped_column(String(32))
    feed_status: Mapped[str | None] = mapped_column(String(16))


class WorkOrder(Base):
    __tablename__ = "work_order"

    wo_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    opened_at: Mapped[datetime] = mapped_column(TS)
    type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    priority_hint: Mapped[str | None] = mapped_column(String(8))
    sla_hours_remaining: Mapped[float | None] = mapped_column(Float)
    assignee_role: Mapped[str | None] = mapped_column(String(64))
    closed_at: Mapped[datetime | None] = mapped_column(TS)
    resolution_code: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(Text)


class WorkOrderEvent(Base):
    """Append-only audit history of work-order changes."""

    __tablename__ = "work_order_event"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    wo_id: Mapped[str] = mapped_column(ForeignKey("work_order.wo_id"), index=True)
    event_type: Mapped[str] = mapped_column(String(32))
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB)
    actor: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(64))
    occurred_at: Mapped[datetime | None] = mapped_column(TS)
    recorded_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class CitizenReport(Base):
    __tablename__ = "citizen_report"

    report_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS, index=True)
    channel: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(8))
    landmark: Mapped[str | None] = mapped_column(String(200))
    dma_id_hint: Mapped[str | None] = mapped_column(String(32))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    duplicate_of: Mapped[str | None] = mapped_column(String(32))
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    review_reasons: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_batch.id"))


# ---- ingest bookkeeping ------------------------------------------------------------------


class IngestBatch(Base):
    __tablename__ = "ingest_batch"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(16))
    filename: Mapped[str | None] = mapped_column(String(200))
    received: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    skipped_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class IngestRejection(Base):
    __tablename__ = "ingest_rejection"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("ingest_batch.id"), index=True)
    entity: Mapped[str] = mapped_column(String(32))
    row_number: Mapped[int] = mapped_column(Integer)
    reasons: Mapped[list[str]] = mapped_column(ARRAY(String(100)))
    raw_redacted: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


# ---- scoring -----------------------------------------------------------------------------


class RankingSnapshot(Base):
    """One scored queue. Kept for audit: what was rank 2 at 14:32, and why."""

    __tablename__ = "ranking_snapshot"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    as_of: Mapped[datetime] = mapped_column(TS, index=True)
    data_version: Mapped[int] = mapped_column(BigId)
    policy_version: Mapped[str] = mapped_column(String(16))
    ranker: Mapped[str] = mapped_column(String(16))  # primary | fallback
    trigger: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


# ---- users and cases ---------------------------------------------------------------------


class AppUser(Base):
    __tablename__ = "app_user"

    username: Mapped[str] = mapped_column(String(64), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(32))  # coordinator | crew_lead | analyst | admin
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Case(Base):
    """A piece of investigation work that a person owns."""

    __tablename__ = "case_file"  # "case" is an SQL reserved word

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    case_ref: Mapped[str | None] = mapped_column(String(16), unique=True)
    dma_id: Mapped[str] = mapped_column(ForeignKey("dma.dma_id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), index=True)
    owner: Mapped[str] = mapped_column(String(64))  # the coordinator accountable for the case
    assignee_role: Mapped[str | None] = mapped_column(String(64))  # who it was sent to
    assigned_crew_id: Mapped[str | None] = mapped_column(String(32))
    next_step: Mapped[str] = mapped_column(String(64))
    work_order_id: Mapped[str | None] = mapped_column(String(32), index=True)
    snapshot_id: Mapped[int | None] = mapped_column(BigId)
    opened_context: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    closure_reason: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)  # optimistic locking
    opened_as_of: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


class CaseEvent(Base):
    """Append-only audit trail. Each event carries the hash of the one before it."""

    __tablename__ = "case_event"
    __table_args__ = (UniqueConstraint("case_id", "seq", name="case_event_case_seq_key"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("case_file.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(48))
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str | None] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    occurred_as_of: Mapped[datetime | None] = mapped_column(TS)  # replay clock
    recorded_at: Mapped[datetime] = mapped_column(TS)  # wall clock
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class EvaluationResult(Base):
    """Offline evaluation output (the ablation study), stored so Grafana can chart it."""

    __tablename__ = "evaluation_result"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())
