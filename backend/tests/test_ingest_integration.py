"""End-to-end ingest against PostgreSQL."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import get_settings
from app.ingest import samples, service
from app.ingest.files import read_document, read_rows
from app.main import app
from app.models import (
    CitizenReport,
    DmaBoundary,
    DmaMetric,
    DmaQualityOverlay,
    IngestRejection,
    LandmarkAlias,
    SensorFeedStatus,
    SystemState,
    ValidationLabel,
    WorkOrder,
    WorkOrderEvent,
)
from tests.conftest import sign_in

pytestmark = pytest.mark.integration
PACK = get_settings().data_pack_dir
SCENARIOS = PACK / "scenarios"


def count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where))


@pytest.fixture
def loaded(db):
    summary = samples.load_samples(db)
    db.commit()
    return summary


def test_baseline_loads_cleanly(db, loaded):
    assert all(batch["rejected"] == 0 for batch in loaded["batches"])
    assert count(db, DmaMetric, DmaMetric.source == "starter") == 17
    assert count(db, CitizenReport) == 5
    assert count(db, WorkOrder) == 4
    assert count(db, DmaBoundary) == 2
    assert count(db, SensorFeedStatus, SensorFeedStatus.feed_status == "live") == 3
    assert count(db, LandmarkAlias, LandmarkAlias.dma_id == "DMA-GUL-014") == 7


def test_replay_clock_is_the_latest_event_time(db, loaded):
    assert loaded["as_of"] == "2025-12-01T16:14:00+00:00"
    assert db.get(SystemState, 1).as_of == datetime(2025, 12, 1, 16, 14, tzinfo=UTC)


def test_history_is_extended_and_labelled_and_originals_are_untouched(db, loaded):
    assert loaded["generated_rows"] == 8 * 28
    assert count(db, DmaMetric, DmaMetric.is_generated) == 224
    assert count(db, DmaMetric, DmaMetric.is_generated, DmaMetric.source != "generated") == 0
    original = db.scalars(
        select(DmaMetric).where(
            DmaMetric.dma_id == "DMA-GUL-014", DmaMetric.ts == datetime(2025, 12, 1, tzinfo=UTC)
        )
    ).one()
    assert (original.night_flow_kl_h, original.inflow_kl, original.is_generated) == (
        21.5,
        778.0,
        False,
    )
    latest_generated = db.scalar(
        select(func.max(DmaMetric.ts)).where(
            DmaMetric.is_generated, DmaMetric.dma_id == "DMA-GUL-014"
        )
    )
    assert latest_generated == datetime(2025, 11, 27, tzinfo=UTC)


def test_ground_truth_tags_are_kept_out_of_the_metric_table(db, loaded):
    assert "ground_truth_tag" not in DmaMetric.__table__.columns
    assert count(db, ValidationLabel) == 5


def test_reloading_is_idempotent(db, loaded):
    again = samples.load_samples(db)
    db.commit()
    assert again["generated_rows"] == 0
    assert count(db, DmaMetric) == 17 + 224
    metrics = next(b for b in again["batches"] if b["entity"] == "dma_metrics")
    assert (metrics["accepted"], metrics["skipped_duplicate"]) == (0, 17)


def test_invalid_ingest_is_rejected_logged_and_redacted(db, loaded):
    rows = read_rows(PACK / "samples" / "invalid_ingest.csv")
    result = service.ingest_rows(
        db, "dma_metrics", rows, source="cli", filename="invalid_ingest.csv"
    )
    db.commit()
    assert (result.received, result.accepted, result.rejected) == (6, 0, 6)
    stored = db.scalars(select(IngestRejection).order_by(IngestRejection.row_number)).all()
    assert [r.reasons for r in stored] == [
        ["minimum:metered_consumption_kl"],
        ["format:ts"],
        ["not_in_master:dma_id"],
        ["enum:data_quality_flags"],
        ["not_a_number:metered_consumption_kl"],
        ["required:dma_id"],
    ]
    assert count(db, DmaMetric) == 17 + 224


def test_a_bad_row_does_not_block_good_rows_in_the_same_file(db, loaded):
    good = read_rows(SCENARIOS / "scenario_a_billing_spike" / "dma_metrics_overlay.csv")
    bad = read_rows(PACK / "samples" / "invalid_ingest.csv")[:1]
    result = service.ingest_rows(db, "dma_metrics", good + bad, source="api")
    assert (result.accepted, result.rejected) == (1, 1)


def test_scenario_c_keeps_readings_and_their_timestamps(db, loaded):
    before = [
        (m.id, m.ts, m.night_flow_kl_h, m.data_quality_flags)
        for m in db.scalars(select(DmaMetric).order_by(DmaMetric.id))
    ]
    document = read_document(SCENARIOS / "scenario_c_stale_pressure" / "pressure_feed_status.json")
    result = service.ingest_pressure_feed_status(db, document, source="scenario")
    db.commit()
    after = [
        (m.id, m.ts, m.night_flow_kl_h, m.data_quality_flags)
        for m in db.scalars(select(DmaMetric).order_by(DmaMetric.id))
    ]
    assert before == after
    assert result.rejected == 0
    sensors = {s.dma_id: s for s in db.scalars(select(SensorFeedStatus))}
    assert sensors["DMA-GUL-014"].feed_status == "stale"
    assert sensors["DMA-GUL-014"].last_live_at == datetime(2025, 12, 1, 14, 32, tzinfo=UTC)
    assert sensors["DMA-MDP-007"].feed_status == "offline"
    assert sensors["DMA-DHN-003"].feed_status == "live"
    overlays = {o.dma_id: o for o in db.scalars(select(DmaQualityOverlay))}
    assert overlays["DMA-GUL-014"].data_quality_flags == ["stale", "estimated"]
    assert overlays["DMA-MDP-007"].applies_at == datetime(2025, 12, 1, 18, 0, tzinfo=UTC)
    state = db.get(SystemState, 1)
    assert state.global_ingest_status == "degraded"
    assert state.as_of == datetime(2025, 12, 1, 18, 0, tzinfo=UTC)


def test_scenario_e_merges_update_keeps_owner_and_writes_audit(db, loaded):
    document = read_document(SCENARIOS / "scenario_e_case_closure" / "work_order_update.json")
    result = service.apply_work_order_update(db, document, source="scenario_e")
    db.commit()
    order = db.get(WorkOrder, "WO-8831")
    assert order.status == "closed"
    assert order.assignee_role == "crew_lead_night"  # owner preserved
    assert order.closed_at == datetime(2025, 12, 1, 20, 15, tzinfo=UTC)
    assert order.resolution_code == "leak_repaired"
    assert order.sla_hours_remaining == 36  # untouched field
    assert result["changed"] == ["closed_at", "notes", "resolution_code", "status"]
    events = db.scalars(
        select(WorkOrderEvent).where(WorkOrderEvent.wo_id == "WO-8831").order_by(WorkOrderEvent.id)
    ).all()
    assert [e.event_type for e in events] == ["created", "updated"]
    assert events[1].changes["status"] == ["open", "closed"]
    assert events[1].occurred_at == order.closed_at


def test_work_order_update_for_unknown_order_is_refused(db, loaded):
    with pytest.raises(service.IngestError) as raised:
        service.apply_work_order_update(db, {"wo_id": "WO-0000", "status": "closed"}, source="api")
    assert raised.value.status_code == 404


def test_api_upload_reports_rejections(db, loaded):
    payload = (PACK / "samples" / "invalid_ingest.csv").read_bytes()
    with TestClient(app) as client:
        sign_in(client, db)
        reply = client.post(
            "/api/v1/ingest/dma_metrics",
            files={"file": ("invalid_ingest.csv", payload, "text/csv")},
        )
        assert reply.status_code == 200
        body = reply.json()
        assert (body["accepted"], body["rejected"]) == (0, 6)
        log = client.get("/api/v1/ingest/rejections", params={"batch_id": body["batch_id"]}).json()
        assert len(log) == 6
        assert (
            client.post("/api/v1/ingest/nope", files={"file": ("a.csv", b"a\n1\n")}).status_code
            == 404
        )
        mismatch = client.patch(
            "/api/v1/work-orders/WO-8831", json={"wo_id": "WO-9012", "status": "closed"}
        )
        assert mismatch.status_code == 422
        bad = client.patch("/api/v1/work-orders/WO-8831", json={"status": "teleported"})
        assert bad.status_code == 422
        ready = client.get("/readyz")
        assert ready.status_code == 200
