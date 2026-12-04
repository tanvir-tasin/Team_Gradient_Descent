"""Sign-in, role permissions and the case workflow, against PostgreSQL."""

import csv
import io
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.api.auth import limiter
from app.auth.security import ALGORITHM
from app.cases.service import seed_demo_case
from app.config import get_settings
from app.ingest import samples
from app.main import app
from app.models import AppUser, Case, CaseEvent
from app.scoring import client as scoring_client
from tests.conftest import sign_in

pytestmark = pytest.mark.integration
V1 = "/api/v1"


@pytest.fixture
def loaded(db, monkeypatch):
    samples.load_samples(db)
    db.commit()
    scoring_client.breaker.reset()
    monkeypatch.setattr(get_settings(), "intelligence_mode", "inprocess")
    monkeypatch.setattr(get_settings(), "demo_mode", True)


@pytest.fixture
def clients(db, loaded):
    """One signed-in client per role."""
    opened = {}
    for role in ("coordinator", "crew_lead", "analyst", "admin"):
        opened[role] = sign_in(TestClient(app), db, role)
    yield opened
    for client in opened.values():
        client.close()


def act(client, case, action, **body):
    return client.post(
        f"{V1}/cases/{case['id']}/transitions",
        json={"action": action, "version": case["version"], **body},
    )


# ---- authentication -------------------------------------------------------------------------


def test_everything_under_api_needs_a_token_but_probes_do_not(db, loaded):
    with TestClient(app) as anonymous:
        for method, path in (
            ("get", "/priorities"), ("get", "/priorities/DMA-GUL-014"), ("get", "/cases"),
            ("get", "/policy"), ("get", "/ingest/rejections"), ("get", "/scenarios"),
            ("post", "/scenarios/reset"), ("post", "/cases"), ("get", "/auth/me"),
        ):  # fmt: skip
            reply = getattr(anonymous, method)(V1 + path)
            assert reply.status_code == 401, path
            assert reply.headers["WWW-Authenticate"] == "Bearer"
        assert anonymous.get("/healthz").status_code == 200
        assert anonymous.get("/readyz").status_code == 200
        assert anonymous.get("/metrics").status_code == 200


def test_sign_in_and_wrong_credentials_look_the_same(db, loaded):
    with TestClient(app) as client:
        sign_in(client, db, "analyst")
        assert client.get(f"{V1}/auth/me").json() == {
            "username": "analyst",
            "full_name": "NRW Analyst",
            "role": "analyst",
        }
        wrong_password = client.post(
            f"{V1}/auth/token", data={"username": "analyst", "password": "nope"}
        )
        unknown_user = client.post(
            f"{V1}/auth/token", data={"username": "ghost", "password": "nope"}
        )
        assert wrong_password.status_code == unknown_user.status_code == 401
        assert wrong_password.json() == unknown_user.json()


def test_forged_expired_and_deactivated_tokens_are_refused(db, loaded):
    secret = get_settings().jwt_secret.get_secret_value()
    now = datetime.now(UTC)
    expired = jwt.encode(
        {"sub": "admin", "role": "admin", "exp": now - timedelta(minutes=1)}, secret, ALGORITHM
    )
    forged = jwt.encode(
        {"sub": "admin", "role": "admin", "exp": now + timedelta(hours=1)}, "x" * 40, ALGORITHM
    )
    unsigned = jwt.encode(
        {"sub": "admin", "role": "admin", "exp": now + timedelta(hours=1)}, None, algorithm="none"
    )
    with TestClient(app) as client:
        sign_in(client, db, "admin")
        good = client.headers["Authorization"]
        for token in (expired, forged, unsigned, "garbage"):
            assert (
                client.get(
                    f"{V1}/priorities", headers={"Authorization": f"Bearer {token}"}
                ).status_code
                == 401
            )
        db.get(AppUser, "admin").is_active = False
        db.commit()
        assert client.get(f"{V1}/priorities", headers={"Authorization": good}).status_code == 401


def test_a_role_change_applies_without_a_new_token(db, loaded):
    with TestClient(app) as client:
        sign_in(client, db, "admin")
        assert client.post(f"{V1}/scenarios/reset").status_code == 200
        sign_in(client, db, "admin")  # reset keeps users; sign in again for a clean header
        db.get(AppUser, "admin").role = "analyst"
        db.commit()
        assert client.post(f"{V1}/scenarios/reset").status_code == 403


def test_login_is_rate_limited(db, loaded, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_rate_limit", "3/minute")
    limiter.reset()
    with TestClient(app) as client:
        codes = [
            client.post(f"{V1}/auth/token", data={"username": "x", "password": "y"}).status_code
            for _ in range(5)
        ]
    limiter.reset()
    assert codes == [401, 401, 401, 429, 429]


# ---- role permissions -----------------------------------------------------------------------


def test_who_may_load_data_replay_scenarios_and_read(clients):
    csv_file = {"file": ("m.csv", b"dma_id,ts\n", "text/csv")}
    assert clients["crew_lead"].post(f"{V1}/ingest/dma_metrics", files=csv_file).status_code == 403
    assert clients["analyst"].post(f"{V1}/ingest/dma_metrics", files=csv_file).status_code == 200
    assert (
        clients["coordinator"]
        .patch(f"{V1}/work-orders/WO-9100", json={"status": "assigned"})
        .status_code
        == 200
    )
    for role in ("coordinator", "crew_lead", "analyst"):
        assert clients[role].post(f"{V1}/scenarios/b/replay").status_code == 403
        assert clients[role].get(f"{V1}/priorities").status_code == 200
        assert clients[role].get(f"{V1}/cases").status_code == 200
    assert clients["admin"].post(f"{V1}/scenarios/b/replay").status_code == 200


# ---- case workflow --------------------------------------------------------------------------


def test_full_flow_assign_act_resolve_close_with_audit(clients, db):
    coordinator, crew, analyst = clients["coordinator"], clients["crew_lead"], clients["analyst"]
    reply = coordinator.post(f"{V1}/cases", json={"dma_id": "DMA-MDP-007"})
    assert reply.status_code == 201, reply.text
    case = reply.json()
    assert (case["status"], case["owner"], case["sent_to"]) == ("new", "coordinator", None)
    assert case["work_order_id"] == "WO-9012"
    assert (
        case["opened_context"]["rank"] == 2
        and case["opened_context"]["assessment"] == "loss_plus_demand"
    )
    assert case["next_step"] == "acoustic_survey"
    assert case["available_actions"] == ["assign", "false_positive"]

    case = act(coordinator, case, "assign", crew_id="CREW-N1").json()
    assert (case["status"], case["sent_to"], case["assigned_crew_id"]) == (
        "assigned",
        "crew_lead_night",
        "CREW-N1",
    )
    # Ownership is visible on the queue: who owns it, who it was sent to, next step, status.
    queued = next(
        i for i in crew.get(f"{V1}/priorities").json()["items"] if i["dma_id"] == "DMA-MDP-007"
    )
    assert queued["case"] == {
        "id": case["id"], "case_ref": case["case_ref"], "status": "assigned", "owner": "coordinator",
        "sent_to": "crew_lead_night", "assigned_crew_id": "CREW-N1", "next_step": "acoustic_survey",
    }  # fmt: skip

    case = act(crew, case, "acknowledge").json()
    case = act(crew, case, "start").json()
    case = crew.post(
        f"{V1}/cases/{case['id']}/notes",
        json={"note": "Acoustic survey under way on Block A.", "kind": "field_update"},
    ).json()
    case = analyst.post(
        f"{V1}/cases/{case['id']}/notes",
        json={"note": "Night-flow signal checked against two meters.", "kind": "signal_validation"},
    ).json()
    assert act(crew, case, "resolve").status_code == 422  # a note is required
    case = act(crew, case, "resolve", note="Joint leak found and clamped.").json()
    case = act(coordinator, case, "close", note="Confirmed with crew lead.").json()
    assert (case["status"], case["is_open"], case["closure_reason"]) == (
        "closed",
        False,
        "resolved",
    )
    assert case["available_actions"] == []

    trail = [
        (e["event_type"], e["from_status"], e["to_status"], e["actor"]) for e in case["events"]
    ]
    assert trail == [
        ("created", None, "new", "coordinator"),
        ("assign", "new", "assigned", "coordinator"),
        ("acknowledge", "assigned", "acknowledged", "crew_lead"),
        ("start", "acknowledged", "in_progress", "crew_lead"),
        ("field_update", "in_progress", "in_progress", "crew_lead"),
        ("signal_validation", "in_progress", "in_progress", "analyst"),
        ("resolve", "in_progress", "resolved", "crew_lead"),
        ("close", "resolved", "closed", "coordinator"),
    ]
    assert all(
        e["occurred_as_of"].startswith("2025-12-01T16:14") for e in case["events"]
    )  # replay clock
    assert coordinator.get(f"{V1}/cases/{case['id']}/audit/verify").json()["valid"] is True
    assert (
        queued["case"]
        and next(
            i for i in crew.get(f"{V1}/priorities").json()["items"] if i["dma_id"] == "DMA-MDP-007"
        )["case"]
        is None
    )  # closed cases leave the queue


def test_roles_and_order_are_enforced(clients):
    coordinator, crew, analyst = clients["coordinator"], clients["crew_lead"], clients["analyst"]
    assert crew.post(f"{V1}/cases", json={"dma_id": "DMA-MDP-007"}).status_code == 403
    case = coordinator.post(f"{V1}/cases", json={"dma_id": "DMA-MDP-007"}).json()
    assert act(crew, case, "assign", assignee_role="crew_lead_night").status_code == 403
    assert act(coordinator, case, "assign").json()["detail"]["code"] == "assignee_required"
    assert (
        act(coordinator, case, "assign", crew_id="CREW-XX").json()["detail"]["code"]
        == "unknown_crew"
    )
    assert (
        act(coordinator, case, "start").status_code == 403
    )  # only the crew lead acts in the field
    assert (
        act(crew, case, "start").json()["detail"]["code"] == "invalid_transition"
    )  # not assigned yet
    assert act(coordinator, case, "teleport").json()["detail"]["code"] == "unknown_action"
    assert (
        coordinator.post(f"{V1}/cases", json={"dma_id": "DMA-MDP-007"}).json()["detail"]["code"]
        == "case_already_open"
    )
    assert coordinator.post(f"{V1}/cases", json={"dma_id": "DMA-NOPE-000"}).status_code == 404
    assert (
        coordinator.post(f"{V1}/cases", json={"dma_id": "DMA-MDP-007", "hack": 1}).status_code
        == 422
    )
    assert analyst.get(f"{V1}/cases/999999").status_code == 404


def test_stale_version_is_refused(clients):
    coordinator = clients["coordinator"]
    case = coordinator.post(f"{V1}/cases", json={"dma_id": "DMA-MDP-007"}).json()
    first = act(coordinator, case, "assign", assignee_role="crew_lead_night")
    assert first.status_code == 200
    second = act(
        coordinator, case, "assign", assignee_role="zone_engineer_mirpur"
    )  # same old version
    assert second.status_code == 409 and second.json()["detail"]["code"] == "version_conflict"
    assert clients["admin"].get(f"{V1}/cases/{case['id']}").json()["sent_to"] == "crew_lead_night"


def test_escalate_and_reassign(clients):
    coordinator, crew = clients["coordinator"], clients["crew_lead"]
    case = coordinator.post(
        f"{V1}/cases", json={"dma_id": "DMA-MDP-007", "crew_id": "CREW-N1"}
    ).json()
    assert case["status"] == "assigned"  # naming an assignee at creation assigns at once
    case = act(crew, case, "acknowledge").json()
    assert act(crew, case, "escalate").json()["detail"]["code"] == "note_required"
    case = act(crew, case, "escalate", note="Needs excavation approval and a repair crew.").json()
    assert case["status"] == "escalated" and case["available_actions"] == []
    case = act(
        coordinator,
        case,
        "assign",
        assignee_role="zone_engineer_mirpur",
        note="Escalated to the zone engineer.",
    ).json()
    assert (case["status"], case["sent_to"]) == ("assigned", "zone_engineer_mirpur")
    assert case["events"][-1]["details"]["previous_assignee_role"] == "crew_lead_night"


def test_review_required_items_need_a_note_before_a_case_or_a_crew(clients):
    admin, coordinator, analyst = clients["admin"], clients["coordinator"], clients["analyst"]
    assert admin.post(f"{V1}/scenarios/b/replay").status_code == 200
    blocked = coordinator.post(f"{V1}/cases", json={"dma_id": "DMA-DHN-003"})
    assert blocked.status_code == 422 and blocked.json()["detail"]["code"] == "review_note_required"
    case = coordinator.post(
        f"{V1}/cases",
        json={
            "dma_id": "DMA-DHN-003",
            "note": "Called two reporters; both confirm no water since 17:00.",
        },
    ).json()
    assert case["opened_context"]["review_required"] is True
    assert case["next_step"] == "field_verification"
    assert (
        act(coordinator, case, "assign", crew_id="CREW-N1").json()["detail"]["code"]
        == "review_note_required"
    )
    case = act(
        coordinator,
        case,
        "assign",
        crew_id="CREW-N1",
        note="Verification visit only; no excavation.",
    ).json()
    # The analyst documents the false positive.
    assert (
        act(analyst, case, "false_positive", note="Building pump fault.").json()["detail"]["code"]
        == "reason_required"
    )
    case = act(
        analyst,
        case,
        "false_positive",
        note="Building pump fault, not a network loss.",
        reason_code="duplicate_reports",
    ).json()
    assert (case["status"], case["closure_reason"]) == (
        "closed_false_positive",
        "duplicate_reports",
    )


def test_seeded_case_shows_ownership_and_scenario_e_closes_it(clients, db):
    admin = clients["admin"]
    assert admin.post(f"{V1}/scenarios/reset").json()["seeded_case"] == "CASE-0001"
    seeded = admin.get(f"{V1}/cases", params={"open_only": True}).json()[0]
    assert (seeded["dma_id"], seeded["status"], seeded["owner"], seeded["sent_to"]) == (
        "DMA-GUL-014", "assigned", "coordinator", "crew_lead_night",
    )  # fmt: skip
    assert (seeded["work_order_id"], seeded["assigned_crew_id"], seeded["next_step"]) == (
        "WO-8831",
        "CREW-N1",
        "acoustic_survey",
    )

    body = admin.post(f"{V1}/scenarios/e/replay").json()
    assert body["steps"][0]["case_closed"] == "CASE-0001"
    case = admin.get(f"{V1}/cases/1").json()
    assert (case["status"], case["owner"], case["sent_to"]) == (
        "closed",
        "coordinator",
        "crew_lead_night",
    )
    closing = case["events"][-1]
    assert closing["event_type"] == "closed_by_work_order_update"
    assert closing["actor"] == "system:work-order-sync"
    assert closing["note"] == "Acoustic survey confirmed joint leak; clamped."
    assert closing["details"]["resolution_code"] == "leak_repaired"
    assert closing["details"]["closed_at"].startswith("2025-12-01T20:15")
    assert closing["details"]["owner_preserved"] == "coordinator"
    assert admin.get(f"{V1}/cases/1/audit/verify").json()["valid"] is True
    assert (
        next(
            i for i in admin.get(f"{V1}/priorities").json()["items"] if i["dma_id"] == "DMA-GUL-014"
        )["case"]
        is None
    )


def test_audit_chain_detects_tampering(clients, db):
    coordinator = clients["coordinator"]
    case = coordinator.post(
        f"{V1}/cases", json={"dma_id": "DMA-MDP-007", "crew_id": "CREW-N1"}
    ).json()
    assert coordinator.get(f"{V1}/cases/{case['id']}/audit").json()["chain"] == {
        "valid": True, "events": 2, "head": case["events"][-1]["hash"],
    }  # fmt: skip
    db.execute(
        text("UPDATE case_event SET actor = 'someone_else' WHERE case_id = :id AND seq = 1"),
        {"id": case["id"]},
    )
    db.commit()
    broken = coordinator.get(f"{V1}/cases/{case['id']}/audit/verify").json()
    assert (broken["valid"], broken["broken_at_seq"]) == (False, 1)


def test_export_json_and_csv_and_formula_cells_are_neutralised(clients):
    coordinator = clients["coordinator"]
    case = coordinator.post(
        f"{V1}/cases", json={"dma_id": "DMA-MDP-007", "note": '=HYPERLINK("http://evil","x")'}
    ).json()
    as_json = coordinator.get(f"{V1}/cases/{case['id']}/audit/export")
    assert (
        as_json.headers["content-disposition"]
        == f'attachment; filename="{case["case_ref"]}-audit.json"'
    )
    assert as_json.json()["chain"]["valid"] and as_json.json()["exported_by"] == "coordinator"
    as_csv = coordinator.get(f"{V1}/cases/{case['id']}/audit/export", params={"format": "csv"})
    assert as_csv.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(as_csv.text)))
    assert rows[0]["event_type"] == "created" and rows[0]["note"].startswith("'=")
    assert (
        coordinator.get(
            f"{V1}/cases/{case['id']}/audit/export", params={"format": "xml"}
        ).status_code
        == 422
    )


def test_workflow_description_and_seed_is_idempotent(clients, db):
    flow = clients["analyst"].get(f"{V1}/cases/workflow").json()
    assert flow["actions"]["resolve"] == {
        "from": ["in_progress"],
        "to": "resolved",
        "roles": ["crew_lead"],
        "note_required": True,
    }
    assert seed_demo_case(db) is not None
    assert seed_demo_case(db) is None
    db.commit()
    assert db.scalar(select(Case.case_ref)) == "CASE-0001"
    assert [e.actor for e in db.scalars(select(CaseEvent).order_by(CaseEvent.seq))] == [
        "system:seed",
        "system:seed",
    ]
