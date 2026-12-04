"""Inputs and outputs shared by every intelligence role."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

RoleStatus = Literal["ok", "degraded", "unavailable"]


class MetricPoint(BaseModel):
    ts: datetime
    metered_consumption_kl: float
    night_flow_kl_h: float
    inflow_kl: float | None = None
    flags: list[str] = Field(default_factory=lambda: ["ok"])
    is_generated: bool = False
    ref: str | None = None  # row identifier, for evidence


class PressureEventIn(BaseModel):
    event_id: str
    ts_start: datetime
    ts_end: datetime | None = None
    severity: Literal["low", "medium", "high"]
    pressure_kpa: float
    sensor_id: str | None = None


class WorkOrderIn(BaseModel):
    wo_id: str
    opened_at: datetime
    type: str
    status: str
    priority_hint: str | None = None
    sla_hours_remaining: float | None = None
    assignee_role: str | None = None
    closed_at: datetime | None = None


class SensorStatusIn(BaseModel):
    sensor_id: str
    feed_status: Literal["live", "stale", "offline"]
    last_live_at: datetime | None = None


class ReportIn(BaseModel):
    report_id: str
    ts: datetime
    channel: str
    text: str
    language: str
    landmark: str | None = None
    dma_id_hint: str | None = None
    lat: float | None = None
    lon: float | None = None
    duplicate_of: str | None = None


class LandmarkIn(BaseModel):
    landmark: str
    aliases: list[str]
    dma_id: str


class DmaGeo(BaseModel):
    dma_id: str
    centroid_lat: float
    centroid_lon: float
    polygon: list[list[list[float]]] | None = None  # GeoJSON Polygon coordinates


class Evidence(BaseModel):
    """One stored fact behind a conclusion. Explanations may only quote these."""

    source: str  # table or feed
    ref: str | None = None
    field: str
    value: Any
    unit: str | None = None
    observed_at: datetime | None = None
    is_generated: bool = False
    note: str | None = None


class Pattern(BaseModel):
    code: str
    strength: float


class RoleOutput(BaseModel):
    role: str
    version: str
    status: RoleStatus = "ok"
    # Evidence for physical loss: +1 supports, -1 contradicts, 0 says nothing.
    signal: float = 0.0
    # How far the inputs can be trusted, 0 to 1.
    quality: float = 1.0
    patterns: list[Pattern] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)

    @property
    def primary_pattern(self) -> str | None:
        return self.patterns[0].code if self.patterns else None


# ---- scoring request and response -----------------------------------------------------------


class DmaIn(DmaGeo):
    name: str
    zone_code: str
    population_est: int | None = None


class SiteIn(BaseModel):
    site_id: str
    name: str
    site_type: str
    dma_id: str
    lat: float
    lon: float


class CrewIn(BaseModel):
    crew_id: str
    crew_name: str
    crew_type: str
    assignee_role: str | None = None
    shift: str
    shift_start: datetime
    shift_end: datetime
    status: str
    base_zone_code: str | None = None
    max_jobs_per_shift: int | None = None


class ScoringRequest(BaseModel):
    """Everything the stateless scoring service needs for one point in time."""

    as_of: datetime
    dmas: list[DmaIn]
    metrics: dict[str, list[MetricPoint]] = Field(default_factory=dict)
    overlay_flags: dict[str, list[str]] = Field(default_factory=dict)
    work_orders: dict[str, list[WorkOrderIn]] = Field(default_factory=dict)
    pressure_events: dict[str, list[PressureEventIn]] = Field(default_factory=dict)
    sensors: dict[str, list[SensorStatusIn]] = Field(default_factory=dict)
    reports: list[ReportIn] = Field(default_factory=list)
    landmarks: list[LandmarkIn] = Field(default_factory=list)
    critical_sites: list[SiteIn] = Field(default_factory=list)
    crews: list[CrewIn] = Field(default_factory=list)
    global_ingest_status: str = "ok"
    disabled_roles: list[str] = Field(default_factory=list)


class Conflict(BaseModel):
    code: str
    summary: str


class Alternative(BaseModel):
    hypothesis: str
    verdict: Literal["supported", "rejected", "not_excluded"]
    reason: str


class CrewSuggestion(BaseModel):
    crew_id: str
    crew_name: str
    crew_type: str
    slot: str
    cross_zone: bool
    advisory: bool = True  # a suggestion for the coordinator; nothing is ever dispatched


class QueueItem(BaseModel):
    dma_id: str
    dma_name: str
    zone_code: str
    rank: int = 0
    priority_score: float
    assessment: str
    patterns: list[str]
    risk: float
    confidence: float
    confidence_band: Literal["high", "medium", "low"]
    confidence_breakdown: dict[str, float]
    caps_applied: list[str]
    review_required: bool
    review_reasons: list[str]
    degraded: bool
    frozen_since: datetime | None = None
    conflicts: list[Conflict]
    alternatives_considered: list[Alternative]
    human_decisions: list[str]
    factor_breakdown: dict[str, Any]
    loss_band_kl_day: list[int]
    next_step: str
    suggested_crew: CrewSuggestion | None = None
    crew_note: str | None = None
    caveats: list[str]
    evidence: list[Evidence]
    role_status: dict[str, RoleStatus]
    role_details: dict[str, dict[str, Any]]
    explanation: dict[str, str] = Field(default_factory=dict)
    ranker: Literal["primary", "fallback"] = "primary"


class ScoringResponse(BaseModel):
    as_of: datetime
    policy_version: str
    ranker: Literal["primary", "fallback"] = "primary"
    items: list[QueueItem]
    crew_plan: dict[str, Any] = Field(default_factory=dict)
    reports_needing_review: list[dict[str, Any]] = Field(default_factory=list)
    role_versions: dict[str, str] = Field(default_factory=dict)
    global_ingest_status: str = "ok"
    disabled_roles: list[str] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
