import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.api import health
from app.api.health import expected_schema_revision
from app.intelligence.service import app as intelligence_app
from app.main import app as api_app


def test_api_liveness_and_headers():
    with TestClient(api_app) as client:
        reply = client.get("/healthz", headers={"X-Request-ID": "abc-123"})
    assert reply.status_code == 200
    assert reply.json()["status"] == "ok"
    assert reply.headers["X-Request-ID"] == "abc-123"
    assert reply.headers["X-Content-Type-Options"] == "nosniff"


def test_unsafe_request_id_is_replaced():
    with TestClient(api_app) as client:
        reply = client.get("/healthz", headers={"X-Request-ID": "bad id\twith spaces"})
    assert reply.headers["X-Request-ID"] != "bad id\twith spaces"


@pytest.fixture
def no_database(monkeypatch):
    dead = create_engine(
        "postgresql+psycopg://nobody@127.0.0.1:1/none", connect_args={"connect_timeout": 1}
    )
    monkeypatch.setattr(health, "get_engine", lambda: dead)
    monkeypatch.setattr(health, "check_intelligence", lambda: {"status": "down"})


def test_readiness_fails_closed_without_database(no_database):
    with TestClient(api_app) as client:
        reply = client.get("/readyz")
    assert reply.status_code == 503
    assert reply.json()["database"]["status"] == "down"


def test_health_reports_each_component(no_database):
    with TestClient(api_app) as client:
        body = client.get("/health").json()
    assert body["status"] == "down"
    assert set(body["components"]) == {"database", "intelligence"}
    assert body["policy_version"]


def test_intelligence_liveness_and_metrics():
    with TestClient(intelligence_app) as client:
        assert client.get("/healthz").json()["service"] == "intelligence"
        assert "http_request" in client.get("/metrics").text


def test_migrations_have_a_single_head():
    assert expected_schema_revision() is not None


def test_logs_are_json(capsys):
    import json

    with TestClient(api_app) as client:
        client.get("/health")
    lines = [line for line in capsys.readouterr().out.splitlines() if "request.completed" in line]
    record = json.loads(lines[-1])
    # Both apps live in this one test process, so the service name is whichever configured last.
    assert record["service"] in ("api", "intelligence")
    assert record["component"] == "http"
    assert record["request_id"]


def test_oversized_requests_are_refused_before_they_are_read():
    with TestClient(api_app) as client:
        reply = client.post(
            "/api/v1/auth/token", content=b"x", headers={"Content-Length": str(50 * 1024 * 1024)}
        )
    assert reply.status_code == 413
    assert reply.json()["detail"]["code"] == "request_too_large"
