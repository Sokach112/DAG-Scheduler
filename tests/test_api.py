import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from auth_helpers import ensure_authenticated

from api import app
from api import store


TZ = ZoneInfo("Asia/Shanghai")
ORIGIN = datetime.datetime(2026, 1, 1, 9, 0, tzinfo=TZ)


def dt(minutes):
    return (ORIGIN + datetime.timedelta(minutes=minutes)).isoformat()


@pytest.fixture(autouse=True)
def clear_store():
    """Clear in-memory store between tests."""
    store._sessions.clear()
    yield
    store._sessions.clear()


@pytest.fixture
def client():
    return ensure_authenticated(TestClient(app))


def plan_payload():
    return {
        "version": 1,
        "origin": ORIGIN.isoformat(),
        "events": [
            {"eid": "A", "description": "Design", "duration": 30,
             "priority": 1, "start": dt(0), "deadline": dt(45),
             "dependencies": []},
            {"eid": "B", "description": "Impl", "duration": 15,
             "priority": 2, "start": dt(0), "deadline": dt(45),
             "dependencies": ["A"]},
        ],
    }


# ---------- create ----------
def test_create_plan(client):
    r = client.post("/plan", json=plan_payload())
    assert r.status_code == 200
    body = r.json()
    assert "plan_id" in body
    assert body["cpm"]["makespan"] == 45
    assert body["cpm"]["critical_path"] == ["A", "B"]


def test_create_plan_bad_payload(client):
    r = client.post("/plan", json={"version": 1, "origin": "bad",
                                   "events": []})
    assert r.status_code == 400


def test_create_plan_business_error(client):
    payload = plan_payload()
    payload["events"][0]["start"] = dt(-10)   # before origin
    r = client.post("/plan", json=payload)
    assert r.status_code == 400


# ---------- get ----------
def test_get_plan_roundtrip(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}")
    assert r.status_code == 200
    data = r.json()
    assert data["version"] == 1
    assert len(data["events"]) == 2


def test_get_plan_404(client):
    r = client.get("/plan/nonexistent")
    assert r.status_code == 404


# ---------- gantt / report ----------
def test_gantt(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}/gantt")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 2
    assert all("status" in row for row in rows)


def test_report(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}/report")
    assert r.status_code == 200
    body = r.json()
    assert body["is_feasible"] is True
    assert body["overdue_count"] == 0


# ---------- schedule ----------
def test_schedule_workers_1(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}/schedule", params={"workers": 1})
    assert r.status_code == 200
    body = r.json()
    assert body["makespan"] == 45
    assert body["workers"] == 1


def test_schedule_bad_workers(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}/schedule", params={"workers": 0})
    assert r.status_code == 400


# ---------- graph ----------
def test_graph_mermaid(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}/graph", params={"format": "mermaid"})
    assert r.status_code == 200
    assert r.json()["format"] == "mermaid"
    assert "flowchart" in r.json()["content"]


def test_graph_dot(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}/graph", params={"format": "dot"})
    assert r.status_code == 200
    assert "digraph" in r.json()["content"]


def test_graph_bad_format(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.get(f"/plan/{pid}/graph", params={"format": "svg"})
    assert r.status_code == 400


# ---------- list / delete ----------
def test_list_plans(client):
    client.post("/plan", json=plan_payload())
    client.post("/plan", json=plan_payload())
    r = client.get("/plans")
    assert r.status_code == 200
    assert len(r.json()) == 2


def test_delete_plan(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.delete(f"/plan/{pid}")
    assert r.status_code == 204
    assert client.get(f"/plan/{pid}").status_code == 404


def test_delete_missing(client):
    r = client.delete("/plan/nonexistent")
    assert r.status_code == 404


# ---------- error format ----------
def test_error_format_404(client):
    r = client.get("/plan/nonexistent")
    assert r.status_code == 404
    body = r.json()
    assert "error" in body
    assert body["error"]["status"] == 404


def test_error_format_400(client):
    r = client.post("/plan", json={"version": 1,
                    "origin": "bad", "events": []})
    assert r.status_code == 400
    body = r.json()
    assert "error" in body
    assert body["error"]["status"] == 400


def test_error_format_422(client):
    r = client.post("/plan", json={"version": 1})   # missing origin, events
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["status"] == 422
    assert isinstance(body["error"]["detail"], list)


# ---------- CORS ----------
def test_cors_preflight(client):
    r = client.options(
        "/plan",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_what_if_endpoint(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.post(f"/plan/{pid}/what-if",
                    json={"eid": "A", "new_duration": 60})
    assert r.status_code == 200
    body = r.json()
    assert body["old_makespan"] == 45
    assert body["new_makespan"] == 75
    assert body["delta"] == 30


def test_what_if_endpoint_unknown_eid(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.post(f"/plan/{pid}/what-if",
                    json={"eid": "GHOST", "new_duration": 10})
    assert r.status_code == 404


def test_what_if_endpoint_negative_duration(client):
    pid = client.post("/plan", json=plan_payload()).json()["plan_id"]
    r = client.post(f"/plan/{pid}/what-if",
                    json={"eid": "A", "new_duration": -1})
    assert r.status_code == 400


def test_health_is_public_and_database_backed():
    from fastapi.testclient import TestClient
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"


def test_render_database_url_normalization(monkeypatch):
    from api.db import _normalize_database_url
    monkeypatch.delenv("DAG_DATABASE_URL", raising=False)
    monkeypatch.delenv("DAG_SCHEDULER_DB", raising=False)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgres://user:pass@example.render.com:5432/db?sslmode=require",
    )
    url, _, is_sqlite = _normalize_database_url()
    assert url.startswith("postgresql+psycopg2://")
    assert is_sqlite is False


def test_sqlite_path_normalization(monkeypatch):
    from api.db import _normalize_database_url
    monkeypatch.delenv("DAG_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DAG_SCHEDULER_DB", "/tmp/dag_render_path_test.db")
    url, path, is_sqlite = _normalize_database_url()
    assert url.startswith("sqlite:///")
    assert path.endswith("dag_render_path_test.db")
    assert is_sqlite is True
