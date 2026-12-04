"""The queue API against PostgreSQL: snapshots, re-scoring on change, fallback and recovery."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import get_settings
from app.ingest import samples, service
from app.ingest.files import read_document, read_rows
from app.main import app
from app.models import RankingSnapshot
from app.scoring import client as scoring_client
from tests.conftest import sign_in

pytestmark = pytest.mark.integration
SCENARIOS = get_settings().data_pack_dir / "scenarios"


@pytest.fixture
def loaded(db):
    samples.load_samples(db)
    db.commit()
    scoring_client.breaker.reset()


@pytest.fixture
def in_process(monkeypatch):
    """Run the scoring library inside the api process, as INTELLIGENCE_MODE=inprocess does."""
    monkeypatch.setattr(get_settings(), "intelligence_mode", "inprocess")


@pytest.fixture
def api(db):
    with TestClient(app) as client:
        yield sign_in(client, db)


def snapshots(db):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(RankingSnapshot))


def by_dma(body):
    return {i["dma_id"]: i for i in body["items"]}


def test_queue_matches_the_golden_baseline_and_is_stored_once(db, loaded, in_process, api):
    body = api.get("/api/v1/priorities").json()
    assert body["ranker"] == "primary"
    assert body["policy_version"] == "1.0.0"
    assert body["as_of"].startswith("2025-12-01T16:14")
    assert body["banners"] == []
    top = [
        (i["rank"], i["dma_id"], i["priority_score"], i["confidence_band"])
        for i in body["items"][:2]
    ]
    assert top == [(1, "DMA-GUL-014", 78.7, "high"), (2, "DMA-MDP-007", 78.4, "high")]
    assert "evidence" not in body["items"][0]  # the list stays light
    api.get("/api/v1/priorities")
    assert snapshots(db) == 1  # a second read reuses the stored ranking


def test_item_endpoint_has_the_full_card(db, loaded, in_process, api):
    body = api.get("/api/v1/priorities/DMA-GUL-014").json()["item"]
    assert set(body["explanation"]) == {"en", "bn", "banglish"}
    assert body["evidence"] and body["alternatives_considered"] and body["human_decisions"]
    assert any(e["ref"] == "WO-8831" for e in body["evidence"])
    assert body["evidence"][0]["ref"].startswith("dma_metric:")  # traceable to a stored row
    assert api.get("/api/v1/priorities/DMA-NOPE-000").status_code == 404


def test_scenario_b_then_c_rescore_through_normal_ingest(db, loaded, in_process, api):
    api.get("/api/v1/priorities")
    burst = SCENARIOS / "scenario_b_report_flood"
    service.ingest_rows(
        db, "citizen_reports", read_rows(burst / "citizen_reports_burst.csv"), source="scenario"
    )
    service.ingest_rows(
        db, "dma_metrics", read_rows(burst / "dma_metrics_overlay.csv"), source="scenario"
    )
    db.commit()
    dhn = by_dma(api.get("/api/v1/priorities").json())["DMA-DHN-003"]
    assert (dhn["rank"], dhn["confidence_band"], dhn["review_required"]) == (3, "low", True)
    assert dhn["next_step"] == "field_verification"

    reply = api.post(
        "/api/v1/ingest/pressure-feed-status",
        json=read_document(SCENARIOS / "scenario_c_stale_pressure" / "pressure_feed_status.json"),
    )
    assert reply.status_code == 200
    body = api.get("/api/v1/priorities").json()
    items = by_dma(body)
    assert (items["DMA-GUL-014"]["confidence"], items["DMA-GUL-014"]["confidence_band"]) == (
        0.64,
        "medium",
    )
    assert (items["DMA-MDP-007"]["confidence"], items["DMA-MDP-007"]["review_required"]) == (
        0.54,
        True,
    )
    assert items["DMA-DHN-003"]["confidence_band"] == "low"  # still the report flood
    assert any("ingest is degraded" in b for b in body["banners"])
    assert snapshots(db) == 3
    history = api.get("/api/v1/priorities/history").json()
    assert [h["trigger"] for h in history] == ["read", "read", "read"]


def test_scenario_e_closure_refreshes_the_rank(db, loaded, in_process, api):
    bundle = SCENARIOS / "scenario_e_case_closure"
    update = read_document(bundle / "work_order_update.json")
    assert api.patch(f"/api/v1/work-orders/{update['wo_id']}", json=update).status_code == 200
    service.ingest_rows(
        db, "dma_metrics", read_rows(bundle / "dma_metrics_normalize.csv"), source="scenario"
    )
    db.commit()
    gul = by_dma(api.get("/api/v1/priorities").json())["DMA-GUL-014"]
    assert (gul["rank"], gul["priority_score"], gul["assessment"]) == (2, 25.0, "recovering")


def test_fallback_when_intelligence_is_down_then_recovery(db, loaded, api, monkeypatch):
    # conftest points the service URL at a closed port, so this is a real connection failure.
    body = api.get("/api/v1/priorities").json()
    assert body["ranker"] == "fallback"
    assert body["manual_review_required"] is True
    assert "fallback rules" in body["banners"][0]
    assert all(i["review_required"] and i["confidence_band"] == "low" for i in body["items"])
    assert all(i["suggested_crew"] is None for i in body["items"])
    assert api.get("/api/v1/crews/plan").json()["suggested"] == []
    assert snapshots(db) == 1
    api.get("/api/v1/priorities")
    assert snapshots(db) == 1  # still down: nothing new to record

    # The service comes back. Once the breaker's cool-down has passed, the queue recovers.
    monkeypatch.setattr(get_settings(), "intelligence_mode", "inprocess")
    scoring_client.breaker.reset()
    body = api.get("/api/v1/priorities").json()
    assert body["ranker"] == "primary" and body["banners"] == []
    assert snapshots(db) == 2


def test_crew_plan_policy_and_review_endpoints(db, loaded, in_process, api):
    plan = api.get("/api/v1/crews/plan").json()
    assert plan["advisory"] is True and plan["free_slots"] == 2
    assert [s["dma_id"] for s in plan["suggested"]] == ["DMA-GUL-014", "DMA-MDP-007"]
    policy = api.get("/api/v1/policy").json()
    assert policy["version"] == "1.0.0" and policy["fusion"]["cap_unsafe"] == 0.54
    service.ingest_rows(
        db,
        "citizen_reports",
        [
            {
                "report_id": "RPT-AMB",
                "ts": "2025-12-01T16:10:00Z",
                "channel": "app",
                "text": "Mirpur e pani nai",
                "language": "en",
            }
        ],
        source="api",
    )
    db.commit()
    review = api.get("/api/v1/reports/review").json()["reports"]
    assert [(r["report_id"], r["candidates"]) for r in review] == [
        ("RPT-AMB", ["DMA-MDP-007", "DMA-MDP-019"])
    ]


def test_no_data_is_a_clear_503(db, in_process, api):
    reply = api.get("/api/v1/priorities")
    assert reply.status_code == 503
    assert reply.json()["detail"]["code"] == "no_data"


def test_map_and_timeseries_for_the_ui(db, loaded, in_process, api):
    body = api.get("/api/v1/map").json()
    dmas = {d["dma_id"]: d for d in body["dmas"]}
    assert len(dmas) == 8 and len(body["sites"]) == 5
    assert (
        dmas["DMA-GUL-014"]["geometry"]["type"] == "Polygon"
        and not dmas["DMA-GUL-014"]["approximate"]
    )
    assert dmas["DMA-UTT-011"]["geometry"] is None and dmas["DMA-UTT-011"]["approximate"]
    assert (dmas["DMA-GUL-014"]["rank"], dmas["DMA-GUL-014"]["confidence_band"]) == (1, "high")
    assert "synthetic" in body["note"]

    series = api.get("/api/v1/dmas/DMA-GUL-014/timeseries").json()
    assert len(series["points"]) == 32
    assert sum(p["is_generated"] for p in series["points"]) == 28
    assert (
        series["points"][-1]["night_flow_kl_h"] == 21.5
        and series["points"][-1]["apparent_loss_kl"] == 72.0
    )
    assert series["baseline"]["days"] == 28 and 18.0 < series["baseline"]["night_flow_kl_h"] < 18.4
    assert api.get("/api/v1/dmas/DMA-NOPE-000/timeseries").status_code == 404


def test_overview_summary_for_the_dashboard(db, loaded, in_process, api):
    from app.cases.service import seed_demo_case

    seed_demo_case(db)
    db.commit()
    api.get("/api/v1/priorities")
    payload = (get_settings().data_pack_dir / "samples" / "invalid_ingest.csv").read_bytes()
    api.post(
        "/api/v1/ingest/dma_metrics", files={"file": ("invalid_ingest.csv", payload, "text/csv")}
    )

    body = api.get("/api/v1/overview").json()
    latest = body["trend"][-1]
    assert (
        latest["high"],
        latest["medium"],
        latest["low"],
        latest["review"],
        latest["unusual"],
    ) == (3, 5, 0, 0, 2)
    assert latest["top_priority"] == 78.7
    assert body["alerts"] == {
        "available": False,
        "items": [],
    }  # no Prometheus in tests: said plainly
    assert body["cases"]["by_status"] == {"assigned": 1}
    assert [e["event_type"] for e in body["cases"]["recent"]] == ["assign", "created"]
    assert body["ingest"]["recent"][0]["rejected"] == 6
    assert {r["reason"] for r in body["ingest"]["rejections_by_reason"]} >= {
        "format:ts",
        "required:dma_id",
    }
    assert body["reports"]["by_channel"] == {"app": 1, "social": 2}
    assert body["reports"]["by_dma"] == [{"dma_id": "DMA-GUL-014", "raw": 3, "distinct": 1}]


def test_asset_graph_and_weather_are_context_only(db, loaded, in_process, api):
    before = api.get("/api/v1/priorities").json()["items"]
    body = api.get("/api/v1/dmas/DMA-GUL-014/context").json()
    kinds = {}
    for node in body["graph"]["nodes"]:
        kinds.setdefault(node["kind"], []).append(node["label"])
    assert kinds["sensor"] == ["SNS-GUL-14A"]
    assert sorted(kinds["site"]) == ["Beribadh Govt Primary School", "Mohammadpur Community Clinic"]
    assert kinds["work_order"] == ["WO-8831"] and kinds["pressure_event"] == ["PE-4401"]
    assert sorted(kinds["crew"]) == ["Night Acoustic Crew 1", "Night Repair Crew 1"]
    assert "neighbour" not in kinds  # no other DMA shares zone GUL
    weather = body["weather"]
    assert weather["date"] == "2025-12-01" and weather["context_only"] is True
    assert "Open-Meteo" in weather["source"] and weather["temp_max_c"] is not None

    mirpur = api.get("/api/v1/dmas/DMA-MDP-007/context").json()
    neighbours = [n for n in mirpur["graph"]["nodes"] if n["kind"] == "neighbour"]
    assert [(n["label"], n["status"]) for n in neighbours] == [("Mirpur-12 Pallabi", "normal")]
    assert (
        mirpur["neighbour_hint"] is None
    )  # the neighbour is quiet, so there is nothing to hint at

    series = api.get("/api/v1/dmas/DMA-GUL-014/timeseries").json()
    assert len(series["weather"]) == 32 and series["weather"][-1]["date"] == "2025-12-01"
    assert api.get("/api/v1/dmas/DMA-NOPE-000/context").status_code == 404
    # Reading context changes nothing in the queue.
    assert api.get("/api/v1/priorities").json()["items"] == before
