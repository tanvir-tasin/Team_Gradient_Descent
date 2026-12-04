"""Fault switches, a role going down, forced fallback, and a database outage."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import db as db_module
from app.config import get_settings
from app.ingest import samples
from app.main import app
from app.scoring import client as scoring_client
from tests.conftest import sign_in

pytestmark = pytest.mark.integration
V1 = "/api/v1"


@pytest.fixture
def api(db, monkeypatch):
    samples.load_samples(db)
    db.commit()
    scoring_client.breaker.reset()
    monkeypatch.setattr(get_settings(), "intelligence_mode", "inprocess")
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    with TestClient(app) as client:
        yield sign_in(client, db, "admin")


def test_one_role_down_fuses_the_rest_and_surfaces_the_gap(api):
    before = api.get(f"{V1}/priorities").json()
    assert api.post(f"{V1}/admin/faults", json={"disabled_roles": ["citizen"]}).json() == {
        "disabled_roles": ["citizen"], "force_fallback": False,
    }  # fmt: skip
    body = api.get(f"{V1}/priorities").json()
    assert body["ranker"] == "primary"  # still the real ranker, minus one role
    assert body["disabled_roles"] == ["citizen"]
    assert any("Roles unavailable: citizen" in b for b in body["banners"])
    assert [i["dma_id"] for i in body["items"][:2]] == ["DMA-MDP-007", "DMA-GUL-014"]
    for item in body["items"]:
        assert item["role_status"]["citizen"] == "unavailable"
        assert item["role_status"]["temporal"] == "ok"
        assert item["review_required"] and item["confidence_band"] != "high"
        assert "role_unavailable_citizen" in item["caveats"]
    health = api.get("/health").json()
    assert health["status"] == "degraded" and health["roles"]["citizen"] == "unavailable"

    assert api.post(f"{V1}/admin/faults", json={}).json() == {
        "disabled_roles": [],
        "force_fallback": False,
    }
    after = api.get(f"{V1}/priorities").json()
    assert [(i["dma_id"], i["priority_score"]) for i in after["items"]] == [
        (i["dma_id"], i["priority_score"]) for i in before["items"]
    ]
    assert api.get("/health").json()["status"] == "ok"


def test_forced_fallback_and_recovery(api):
    api.post(f"{V1}/admin/faults", json={"force_fallback": True})
    body = api.get(f"{V1}/priorities").json()
    assert body["ranker"] == "fallback" and body["manual_review_required"]
    assert all(i["review_required"] and i["suggested_crew"] is None for i in body["items"])
    assert api.get("/health").json()["ranking"]["status"] == "fallback"
    api.post(f"{V1}/admin/faults", json={})
    assert api.get(f"{V1}/priorities").json()["ranker"] == "primary"


def test_fault_switches_are_admin_only_validated_and_cleared_by_reset(api, db):
    assert api.post(f"{V1}/admin/faults", json={"disabled_roles": ["made_up"]}).status_code == 422
    assert api.post(f"{V1}/admin/faults", json={"disabled_roles": ["temporal"]}).status_code == 200
    api.post(f"{V1}/scenarios/reset")
    assert api.get(f"{V1}/admin/faults").json() == {"disabled_roles": [], "force_fallback": False}
    with TestClient(app) as other:
        sign_in(other, db, "coordinator")
        assert other.post(f"{V1}/admin/faults", json={}).status_code == 403
        assert other.get(f"{V1}/admin/faults").status_code == 403


def test_database_outage_keeps_a_read_only_queue_and_refuses_writes(api, monkeypatch):
    live = api.get(f"{V1}/priorities").json()
    assert live["stale_snapshot"] is False

    dead = create_engine(
        "postgresql+psycopg://nobody@127.0.0.1:1/none", connect_args={"connect_timeout": 1}
    )

    def broken_session():
        with Session(dead) as session:
            yield session

    app.dependency_overrides[db_module.get_session] = broken_session
    try:
        stale = api.get(f"{V1}/priorities").json()
        assert stale["stale_snapshot"] is True and stale["read_only"] is True
        assert "Database unavailable" in stale["banners"][0]
        assert [i["dma_id"] for i in stale["items"]] == [i["dma_id"] for i in live["items"]]
        assert stale["items"][0]["case"] == live["items"][0]["case"]  # ownership still shown
        assert api.get(f"{V1}/priorities/DMA-GUL-014").json()["item"]["explanation"]["en"]
        assert api.get(f"{V1}/crews/plan").json()["free_slots"] == 2

        write = api.post(f"{V1}/cases", json={"dma_id": "DMA-MDP-007"})
        assert write.status_code == 503
        assert write.json()["detail"]["code"] == "database_unavailable"
        assert write.headers["Retry-After"] == "5"
        upload = api.post(
            f"{V1}/ingest/dma_metrics", files={"file": ("m.csv", b"dma_id,ts\n", "text/csv")}
        )
        assert upload.status_code == 503
    finally:
        app.dependency_overrides.clear()

    recovered = api.get(f"{V1}/priorities").json()
    assert recovered["stale_snapshot"] is False and recovered["banners"] == []


def test_logs_mask_phone_numbers_and_emails(capsys):
    from app.core.logging_config import configure_logging, get_logger

    configure_logging("api", "INFO")
    get_logger("test").info(
        "note.added", note="call 01712345678 or mail a@b.com", dma_id="DMA-GUL-014"
    )
    line = capsys.readouterr().out
    assert "01712345678" not in line and "a@b.com" not in line
    assert "<phone>" in line and "<email>" in line and "DMA-GUL-014" in line


def test_reset_keeps_accounts_and_evaluation_results(api, db):
    from app.models import AppUser, EvaluationResult

    db.merge(EvaluationResult(name="role_ablation", payload={"dedup": {"levels": {}}}))
    db.commit()
    assert api.post(f"{V1}/scenarios/reset").status_code == 200
    db.expire_all()
    assert db.get(EvaluationResult, "role_ablation") is not None
    assert db.get(AppUser, "admin") is not None


def test_invalid_ingest_can_be_run_from_the_admin_controls(api):
    body = api.post(f"{V1}/admin/run-invalid-ingest").json()
    assert (body["received"], body["accepted"], body["rejected"]) == (6, 0, 6)
    assert len(api.get(f"{V1}/ingest/rejections").json()) == 6
