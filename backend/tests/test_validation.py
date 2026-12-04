"""Layered validation against the real Data_Pack files. No database needed."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.config import get_settings
from app.ingest.files import read_rows
from app.ingest.validation import ROW_ENTITIES, coerce_row, validate_rows

PACK: Path = get_settings().data_pack_dir
MASTER = {row["dma_id"] for row in read_rows(PACK / "samples" / "dma_master.csv")}
SAMPLE_FILES = {
    "dma_master": "dma_master.csv",
    "dma_metrics": "dma_metrics.csv",
    "citizen_reports": "citizen_reports.csv",
    "work_orders": "work_orders.csv",
    "pressure_events": "pressure_events.csv",
    "critical_sites": "critical_sites.csv",
    "crews": "crews.csv",
    "landmark_gazetteer": "landmark_gazetteer.csv",
}
SCENARIO_FILES = [
    ("dma_metrics", "scenario_a_billing_spike/dma_metrics_overlay.csv"),
    ("dma_metrics", "scenario_b_report_flood/dma_metrics_overlay.csv"),
    ("citizen_reports", "scenario_b_report_flood/citizen_reports_burst.csv"),
    ("dma_metrics", "scenario_d_combined_stress/dma_metrics_overlay.csv"),
    ("dma_metrics", "scenario_e_case_closure/dma_metrics_normalize.csv"),
]


def test_every_schema_entity_has_a_sample_file():
    assert set(SAMPLE_FILES) == set(ROW_ENTITIES)


@pytest.mark.parametrize("entity", sorted(SAMPLE_FILES))
def test_sample_files_load_without_rejections(entity):
    rows = read_rows(PACK / "samples" / SAMPLE_FILES[entity])
    accepted, rejected = validate_rows(entity, rows, MASTER)
    assert rejected == []
    assert len(accepted) == len(rows) > 0


@pytest.mark.parametrize(("entity", "relative"), SCENARIO_FILES)
def test_scenario_files_load_without_rejections(entity, relative):
    rows = read_rows(PACK / "scenarios" / relative)
    accepted, rejected = validate_rows(entity, rows, MASTER)
    assert rejected == []
    assert len(accepted) == len(rows) > 0


def test_invalid_ingest_rejects_all_six_rows_with_reasons():
    rows = read_rows(PACK / "samples" / "invalid_ingest.csv")
    accepted, rejected = validate_rows("dma_metrics", rows, MASTER)
    assert accepted == []
    assert {r.row_number: r.reasons for r in rejected} == {
        2: ["minimum:metered_consumption_kl"],  # -50.0
        3: ["format:ts"],  # not-a-timestamp
        4: ["not_in_master:dma_id"],  # DMA-XXX-999
        5: ["enum:data_quality_flags"],  # unknown_flag
        6: ["not_a_number:metered_consumption_kl"],  # abc
        7: ["required:dma_id"],  # empty id
    }


def test_flags_are_split_on_pipe_into_an_array():
    record, errors = coerce_row("dma_metrics", {"data_quality_flags": "stale|estimated"})
    assert errors == []
    assert record["data_quality_flags"] == ["stale", "estimated"]


def test_literal_null_assignee_role_becomes_none():
    rows = read_rows(PACK / "samples" / "work_orders.csv")
    accepted, _ = validate_rows("work_orders", rows, MASTER)
    roles = {a.record["wo_id"]: a.record["assignee_role"] for a in accepted}
    assert roles["WO-9100"] is None
    assert roles["WO-9155"] is None
    assert roles["WO-8831"] == "crew_lead_night"


def test_timestamps_become_utc_datetimes():
    rows = read_rows(PACK / "samples" / "dma_metrics.csv")
    accepted, _ = validate_rows("dma_metrics", rows, MASTER)
    assert accepted[0].record["ts"] == datetime(2025, 11, 28, tzinfo=UTC)


def test_inflow_is_optional():
    row = {
        "dma_id": "DMA-BRD-005",
        "ts": "2025-12-02T00:00:00Z",
        "metered_consumption_kl": "378.0",
        "night_flow_kl_h": "14.2",
        "data_quality_flags": "estimated",
    }
    accepted, rejected = validate_rows("dma_metrics", [row], MASTER)
    assert rejected == []
    assert "inflow_kl" not in accepted[0].record


def test_infinite_and_nan_numbers_are_rejected():
    base = {"dma_id": "DMA-GUL-014", "ts": "2025-12-02T00:00:00Z", "data_quality_flags": "ok"}
    rows = [
        {**base, "metered_consumption_kl": "inf", "night_flow_kl_h": "1"},
        {**base, "metered_consumption_kl": "1", "night_flow_kl_h": "nan"},
    ]
    _, rejected = validate_rows("dma_metrics", rows, MASTER)
    assert [r.reasons for r in rejected] == [
        ["not_a_number:metered_consumption_kl"],
        ["not_a_number:night_flow_kl_h"],
    ]


def test_report_with_unknown_hint_is_kept_for_review_not_rejected():
    row = {
        "report_id": "RPT-X",
        "ts": "2025-12-01T16:05:00Z",
        "channel": "app",
        "text": "pani nai",
        "language": "en",
        "dma_id_hint": "DMA-XXX-999",
    }
    accepted, rejected = validate_rows("citizen_reports", [row], MASTER)
    assert rejected == []
    assert accepted[0].review_reasons == ["unknown_dma_id_hint"]


def test_reports_without_hint_or_coordinates_are_accepted():
    rows = read_rows(PACK / "scenarios" / "scenario_b_report_flood" / "citizen_reports_burst.csv")
    accepted, _ = validate_rows("citizen_reports", rows, MASTER)
    by_id = {a.record["report_id"]: a.record for a in accepted}
    assert by_id["RPT-B-0005"]["dma_id_hint"] is None
    assert by_id["RPT-B-0005"]["lat"] is None
    assert by_id["RPT-B-0003"]["duplicate_of"] == "RPT-B-0001"


def test_out_of_range_coordinates_are_rejected():
    row = {
        "site_id": "S",
        "name": "n",
        "site_type": "clinic",
        "dma_id": "DMA-GUL-014",
        "lat": "123.0",
        "lon": "90.0",
    }
    _, rejected = validate_rows("critical_sites", [row], MASTER)
    assert rejected[0].reasons == ["out_of_range:lat"]
