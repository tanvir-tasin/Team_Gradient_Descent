"""Row validation in three layers. Pure functions: no database, no side effects.

1. Parse and coerce CSV strings using the types declared in the organizer schema.
2. Validate against the organizer JSON schema, with format checking switched on.
3. Referential and business rules (for example, the DMA must exist in dma_master).
"""

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from app.config import get_settings

ROW_ENTITIES = (
    "dma_master",
    "dma_metrics",
    "citizen_reports",
    "work_orders",
    "pressure_events",
    "critical_sites",
    "crews",
    "landmark_gazetteer",
)
DOCUMENT_ENTITIES = ("pressure_feed_status", "work_order_update")

# Entities whose dma_id must exist in dma_master. Reports are excluded on purpose:
# dma_id_hint is only a hint, so a bad one sends the report to review instead.
_REQUIRES_KNOWN_DMA = {
    "dma_metrics",
    "work_orders",
    "pressure_events",
    "critical_sites",
    "landmark_gazetteer",
}


@dataclass
class Accepted:
    row_number: int
    record: dict[str, Any]
    review_reasons: list[str] = field(default_factory=list)


@dataclass
class Rejected:
    row_number: int
    reasons: list[str]
    raw: dict[str, Any]


@lru_cache
def load_schema(entity: str) -> dict[str, Any]:
    path = get_settings().data_pack_dir / "schemas" / f"{entity}.schema.json"
    with path.open(encoding="utf-8") as handle:
        schema: dict[str, Any] = json.load(handle)
    return schema


@lru_cache
def _validator(entity: str) -> Draft202012Validator:
    # Without a FormatChecker, jsonschema accepts "not-a-timestamp" as a date-time.
    return Draft202012Validator(load_schema(entity), format_checker=FormatChecker())


def _types(prop: dict[str, Any]) -> set[str]:
    declared = prop.get("type", "string")
    return {declared} if isinstance(declared, str) else set(declared)


def coerce_row(entity: str, raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Layer 1. Turn CSV strings into the types the schema declares."""
    props: dict[str, dict[str, Any]] = load_schema(entity)["properties"]
    record: dict[str, Any] = {}
    errors: list[str] = []
    for key, value in raw.items():
        if key not in props:
            continue  # columns outside the schema are ignored, never stored
        types = _types(props[key])
        if not isinstance(value, str):
            record[key] = value
            continue
        text = value.strip()
        nullable = "null" in types
        if text == "" or (nullable and text.lower() == "null"):
            if nullable:
                record[key] = None
            continue  # left out: the schema reports it if the field is required
        if "array" in types:
            record[key] = [token.strip() for token in text.split("|") if token.strip()]
        elif "number" in types or "integer" in types:
            try:
                number = int(text) if "integer" in types else float(text)
            except ValueError:
                errors.append(f"not_a_number:{key}")
                continue
            if isinstance(number, float) and not math.isfinite(number):
                errors.append(f"not_a_number:{key}")
                continue
            record[key] = number
        else:
            record[key] = text
    return record, errors


def schema_errors(entity: str, record: dict[str, Any]) -> list[str]:
    """Layer 2. Reason codes look like 'minimum:night_flow_kl_h' or 'required:dma_id'."""
    reasons: list[str] = []
    for error in _validator(entity).iter_errors(record):
        if error.validator == "required":
            missing = [name for name in error.validator_value if name not in error.instance]
            reasons.extend(f"required:{name}" for name in missing)
        else:
            location = str(error.path[0]) if error.path else "row"
            reasons.append(f"{error.validator}:{location}")
    return sorted(set(reasons))


def parse_timestamps(entity: str, record: dict[str, Any]) -> None:
    """Replace validated RFC 3339 strings with timezone-aware UTC datetimes, in place."""
    for key, prop in load_schema(entity)["properties"].items():
        if prop.get("format") == "date-time" and isinstance(record.get(key), str):
            parsed = datetime.fromisoformat(record[key].replace("Z", "+00:00"))
            record[key] = parsed.astimezone(UTC)


def _business_errors(entity: str, record: dict[str, Any], known_dma_ids: set[str]) -> list[str]:
    """Layer 3. Checks the schema cannot express."""
    reasons: list[str] = []
    if entity in _REQUIRES_KNOWN_DMA and record.get("dma_id") not in known_dma_ids:
        reasons.append("not_in_master:dma_id")
    for name, low, high in (
        ("lat", -90, 90),
        ("lon", -180, 180),
        ("centroid_lat", -90, 90),
        ("centroid_lon", -180, 180),
    ):
        value = record.get(name)
        if isinstance(value, int | float) and not low <= value <= high:
            reasons.append(f"out_of_range:{name}")
    if entity == "crews" and record["shift_end"] <= record["shift_start"]:
        reasons.append("shift_end_before_start:shift_end")
    if (
        entity == "pressure_events"
        and record.get("ts_end")
        and record["ts_end"] < record["ts_start"]
    ):
        reasons.append("ends_before_start:ts_end")
    return reasons


def _report_review_reasons(record: dict[str, Any], known_dma_ids: set[str]) -> list[str]:
    reasons = []
    hint = record.get("dma_id_hint")
    if hint is not None and hint not in known_dma_ids:
        reasons.append("unknown_dma_id_hint")
    if record.get("duplicate_of") == record.get("report_id"):
        reasons.append("duplicate_of_self")
    return reasons


def validate_rows(
    entity: str, rows: Iterable[dict[str, Any]], known_dma_ids: set[str], first_row_number: int = 2
) -> tuple[list[Accepted], list[Rejected]]:
    """Validate rows of one entity. Row numbers match file lines (the header is line 1)."""
    accepted: list[Accepted] = []
    rejected: list[Rejected] = []
    for row_number, raw in enumerate(rows, start=first_row_number):
        if not isinstance(raw, dict):
            rejected.append(Rejected(row_number, ["not_an_object:row"], {"value": repr(raw)[:200]}))
            continue
        record, reasons = coerce_row(entity, raw)
        # A field that failed coercion is absent from the record; do not also report it missing.
        failed = {reason.split(":", 1)[1] for reason in reasons}
        reasons += [r for r in schema_errors(entity, record) if r.split(":", 1)[1] not in failed]
        if not reasons:
            parse_timestamps(entity, record)
            reasons = _business_errors(entity, record, known_dma_ids)
        if reasons:
            rejected.append(Rejected(row_number, reasons, raw))
            continue
        review = (
            _report_review_reasons(record, known_dma_ids) if entity == "citizen_reports" else []
        )
        accepted.append(Accepted(row_number, record, review))
    return accepted, rejected


def validate_document(entity: str, document: Any) -> list[str]:
    """Validate a whole JSON document (scenario C and E files)."""
    if not isinstance(document, dict):
        return ["not_an_object:document"]
    return schema_errors(entity, document)
