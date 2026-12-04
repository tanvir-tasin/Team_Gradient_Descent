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
