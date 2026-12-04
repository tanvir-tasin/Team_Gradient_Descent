"""Scenario replay through the API, against the golden table in the plan."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import get_settings
from app.ingest import samples
from app.main import app
from app.models import CitizenReport, DmaMetric, RankingSnapshot, WorkOrder, WorkOrderEvent
from app.scoring import client as scoring_client
from tests.conftest import sign_in

pytestmark = pytest.mark.integration


@pytest.fixture
def api(db, monkeypatch):
    samples.load_samples(db)
    db.commit()
    scoring_client.breaker.reset()
    monkeypatch.setattr(get_settings(), "intelligence_mode", "inprocess")
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    with TestClient(app) as client:
        yield sign_in(client, db)


def watch(body):
    return {
        w["dma_id"]: (
            w["rank"],
            w["priority_score"],
            w["confidence"],
            w["confidence_band"],
            w["review_required"],
        )
        for w in body["watch"]
    }


def replay(api, *ids, reset=True):
    if len(ids) == 1:
        reply = api.post(f"/api/v1/scenarios/{ids[0]}/replay", params={"reset": reset})
    else:
        reply = api.post("/api/v1/scenarios/replay", json={"ids": list(ids), "reset": reset})
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_the_five_scenarios_are_described(api):
    listed = api.get("/api/v1/scenarios").json()
    assert [s["id"] for s in listed] == ["a", "b", "c", "d", "e"]
    assert all(s["expected_behaviour"] and s["watch"] for s in listed)


def test_scenario_b(api):
    body = replay(api, "b")
    assert body["as_of"].startswith("2025-12-01T18:00")
    assert watch(body) == {"DMA-DHN-003": (3, 8.5, 0.54, "low", True)}
    assert [s["rejected"] for s in body["steps"]] == [0, 0]
    assert body["watch"][0]["assessment"] == "report_driven_suspicion"
    assert body["watch"][0]["next_step"] == "field_verification"
    assert [t["dma_id"] for t in body["top"]] == ["DMA-GUL-014", "DMA-MDP-007", "DMA-DHN-003"]


def test_scenario_c(api):
    body = replay(api, "c")
    assert body["global_ingest_status"] == "degraded"
    assert watch(body) == {
        "DMA-GUL-014": (1, 78.7, 0.64, "medium", False),
        "DMA-MDP-007": (2, 78.4, 0.54, "low", True),
        "DMA-DHN-003": (4, 3.5, 0.90, "high", False),
    }
    gul = next(w for w in body["watch"] if w["dma_id"] == "DMA-GUL-014")
    assert gul["degraded"] and gul["frozen_since"].startswith("2025-12-01T14:32")


def test_b_and_c_together_on_one_baseline(api):
    body = replay(api, "b", "c")
    assert body["scenarios"] == ["b", "c"]
    assert watch(body) == {
        "DMA-DHN-003": (3, 8.5, 0.54, "low", True),
        "DMA-GUL-014": (1, 78.7, 0.64, "medium", False),
        "DMA-MDP-007": (2, 78.4, 0.54, "low", True),
    }
    # Order does not matter, and stacking C on a replayed B gives the same queue.
    assert watch(replay(api, "c", "b")) == watch(body)
    replay(api, "b")
    assert watch(replay(api, "c", reset=False)) | {
        "DMA-DHN-003": (3, 8.5, 0.54, "low", True)
    } == watch(body)


def test_scenario_a(api):
    body = replay(api, "a")
    row = body["watch"][0]
    assert (row["assessment"], row["risk"], row["next_step"]) == (
        "billing_artifact",
        0.05,
        "meter_billing_audit",
    )


def test_scenario_d(api):
    body = replay(api, "d")
    assert body["as_of"].startswith("2025-12-03")
    assert watch(body)["DMA-MDP-007"][:2] == (1, 77.8)
    card = api.get("/api/v1/priorities/DMA-MDP-007").json()["item"]["explanation"]["en"]
    assert "demand" in card and "loss" in card


def test_scenario_e(api, db):
    body = replay(api, "e")
    assert watch(body) == {"DMA-GUL-014": (2, 25.0, 0.90, "high", False)}
    assert body["watch"][0]["assessment"] == "recovering"
    db.expire_all()
    order = db.get(WorkOrder, "WO-8831")
    assert (order.status, order.assignee_role) == ("closed", "crew_lead_night")
    assert order.closed_at == datetime(2025, 12, 1, 20, 15, tzinfo=UTC)
    events = db.scalars(select(WorkOrderEvent).where(WorkOrderEvent.wo_id == "WO-8831")).all()
    assert [e.event_type for e in events] == ["created", "updated"]
    assert events[1].source == "scenario:work_order_update.json"


def test_replay_is_repeatable_and_reset_restores_the_baseline(api, db):
    first = replay(api, "b")
    second = replay(api, "b")
    assert watch(first) == watch(second)
    assert first["snapshot_id"] == second["snapshot_id"] == 1  # each replay starts clean

    reset = api.post("/api/v1/scenarios/reset").json()
    assert reset["as_of"].startswith("2025-12-01T16:14")
    db.expire_all()
    count = lambda model: db.scalar(select(func.count()).select_from(model))  # noqa: E731
    assert (count(CitizenReport), count(DmaMetric), count(RankingSnapshot)) == (5, 17 + 224, 0)
    top = api.get("/api/v1/priorities").json()["items"][:2]
    assert [(i["dma_id"], i["priority_score"]) for i in top] == [
        ("DMA-GUL-014", 78.7),
        ("DMA-MDP-007", 78.4),
    ]


def test_unknown_scenario_and_demo_gate(api, monkeypatch):
    assert api.post("/api/v1/scenarios/z/replay").status_code == 404
    assert api.post("/api/v1/scenarios/replay", json={"ids": []}).status_code == 422
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    assert api.post("/api/v1/scenarios/b/replay").status_code == 403
    assert api.post("/api/v1/scenarios/reset").status_code == 403
    assert api.get("/api/v1/scenarios").status_code == 200
