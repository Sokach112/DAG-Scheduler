"""Tests for persistent project CRUD and project-scoped scheduling."""

import datetime
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from auth_helpers import ensure_authenticated

from api import app, store
from api.db import ProjectModel, SessionLocal, WorkspaceModel, engine


TZ = datetime.timezone(datetime.timedelta(hours=8))
ORIGIN = datetime.datetime(2026, 11, 19, 9, 0, tzinfo=TZ)


def iso(minutes: int = 0) -> str:
    return (ORIGIN + datetime.timedelta(minutes=minutes)).isoformat()


def event(eid="A", description="Task", duration=60, priority=1,
          start=0, deadline=180, dependencies=None, capable_workers=None,
          capable_workers_generic=None):
    return {
        "eid": eid,
        "description": description,
        "details": "",
        "duration": duration,
        "priority": priority,
        "start": iso(start),
        "deadline": iso(deadline),
        "dependencies": dependencies or [],
        "capable_workers": capable_workers or [],
        "capable_workers_generic": capable_workers_generic or [],
    }


@pytest.fixture(autouse=True)
def clear_projects():
    store._sessions.clear()

    def clear_tables():
        with SessionLocal() as session:
            session.query(ProjectModel).delete()
            session.query(WorkspaceModel).delete()
            session.commit()

    clear_tables()
    yield
    clear_tables()


@pytest.fixture
def client():
    return ensure_authenticated(TestClient(app))


def create_project(client, **overrides):
    payload = {
        "title": "Alpha",
        "description": "First project",
        "events": [
            event("A", duration=60),
            event("B", duration=30, dependencies=["A"]),
        ],
    }
    payload.update(overrides)
    response = client.post("/projects", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


# ---------- create / read / list ----------
def test_create_project_auto_origin_and_report(client):
    body = create_project(client)

    assert body["prid"]
    assert body["title"] == "Alpha"
    assert body["description"] == "First project"
    assert body["origin"] == iso(0)
    assert body["ddl"] is None
    assert len(body["events"]) == 2
    report = body["report"]
    assert report["event_count"] == 2
    assert report["makespan"] == 90
    assert report["makespan_human"] == "1h 30m"
    assert report["max_concurrency"] == 1


def test_get_project_roundtrip(client):
    created = create_project(client)

    response = client.get(f"/projects/{created['prid']}")

    assert response.status_code == 200
    body = response.json()
    assert body["prid"] == created["prid"]
    assert [e["eid"] for e in body["events"]] == ["A", "B"]
    assert body["events"][1]["dependencies"] == ["A"]
    assert body["report"]["makespan"] == 90


def test_list_projects(client):
    first = create_project(client, title="First")
    second = create_project(client, title="Second")

    response = client.get("/projects")

    assert response.status_code == 200
    body = response.json()
    assert {p["prid"] for p in body} == {first["prid"], second["prid"]}
    assert all("event_count" in p and "makespan" in p for p in body)


def test_project_survives_engine_restart(client):
    created = create_project(client)

    engine.dispose()

    response = client.get(f"/projects/{created['prid']}")
    assert response.status_code == 200
    assert response.json()["report"]["makespan"] == 90


def test_empty_project(client):
    response = client.post("/projects", json={"title": "Empty"})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["events"] == []
    assert body["report"]["event_count"] == 0
    assert body["report"]["makespan"] == 0
    assert body["report"]["max_concurrency"] == 0
    assert body["origin"]


def test_ddl_is_persisted(client):
    created = create_project(client, ddl=iso(600))
    assert created["ddl"] == iso(600)

    body = client.get(f"/projects/{created['prid']}").json()
    assert body["ddl"] == iso(600)


# ---------- update ----------
def test_update_metadata_only_keeps_events(client):
    created = create_project(client)

    response = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"title": "Renamed", "description": "Updated"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == "Renamed"
    assert body["description"] == "Updated"
    assert len(body["events"]) == 2
    assert body["report"]["makespan"] == 90


def test_update_events(client):
    created = create_project(client)

    response = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"events": [event("A", duration=120)]},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["events"]) == 1
    assert body["report"]["makespan"] == 120


def test_update_rebases_origin_when_events_move_earlier(client):
    created = create_project(client)
    assert created["origin"] == iso(0)

    response = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"events": [event("A", start=-60)]},
    )

    assert response.status_code == 200, response.text
    assert response.json()["origin"] == iso(-60)


def test_update_explicit_origin_before_events(client):
    created = create_project(client)

    response = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"origin": iso(60)},
    )

    assert response.status_code == 400


def test_update_empty_events(client):
    created = create_project(client)

    response = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"events": []},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["events"] == []
    assert body["report"]["makespan"] == 0


def test_ddl_before_origin_rejected(client):
    response = client.post(
        "/projects",
        json={"title": "Bad", "ddl": iso(-60), "events": [event("A")]},
    )
    assert response.status_code == 400


# ---------- validation ----------
def test_cycle_rejected(client):
    response = client.post("/projects", json={
        "title": "Cycle",
        "events": [
            event("A", dependencies=["B"]),
            event("B", dependencies=["A"]),
        ],
    })
    assert response.status_code == 400


def test_duplicate_eid_rejected(client):
    response = client.post("/projects", json={
        "title": "Dup",
        "events": [event("A"), event("A")],
    })
    assert response.status_code == 400


def test_unknown_dependency_rejected(client):
    response = client.post("/projects", json={
        "title": "Bad dep",
        "events": [event("A", dependencies=["GHOST"])],
    })
    assert response.status_code == 400


def test_naive_datetime_rejected(client):
    bad = event("A")
    bad["start"] = "2026-11-19T09:00:00"
    response = client.post(
        "/projects", json={"title": "Naive", "events": [bad]})
    assert response.status_code == 400


# ---------- delete ----------
def test_delete_project(client):
    created = create_project(client)

    assert client.delete(f"/projects/{created['prid']}").status_code == 204
    assert client.get(f"/projects/{created['prid']}").status_code == 404
    assert client.delete(f"/projects/{created['prid']}").status_code == 404
    assert client.get("/projects").json() == []


def test_missing_project_404(client):
    assert client.get("/projects/nope").status_code == 404
    assert client.put("/projects/nope", json={"title": "x", "version": 1}).status_code == 404
    assert client.delete("/projects/nope").status_code == 404


# ---------- project-scoped scheduling ----------
def test_project_scoped_endpoints(client):
    created = create_project(client)
    prid = created["prid"]

    report = client.get(f"/projects/{prid}/report")
    assert report.status_code == 200
    assert report.json()["makespan"] == 90

    gantt = client.get(f"/projects/{prid}/gantt")
    assert gantt.status_code == 200
    assert len(gantt.json()) == 2

    schedule = client.get(
        f"/projects/{prid}/schedule", params={"workers": 1})
    assert schedule.status_code == 200
    body = schedule.json()
    assert body["workers"] == 1
    assert body["makespan"] == 90
    assert body["tasks"]["A"]["description"] == "Task"

    graph = client.get(
        f"/projects/{prid}/graph", params={"format": "mermaid"})
    assert graph.status_code == 200
    assert "flowchart" in graph.json()["content"]

    bad_workers = client.get(
        f"/projects/{prid}/schedule", params={"workers": 0})
    assert bad_workers.status_code == 400

    bad_format = client.get(
        f"/projects/{prid}/graph", params={"format": "svg"})
    assert bad_format.status_code == 400


# ---------- legacy database migration ----------
def test_legacy_integer_prid_schema_is_migrated(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from api.db import _migrate_legacy_projects

    legacy_engine = create_engine(f"sqlite:///{tmp_path}/legacy.db")
    with legacy_engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE projects (
                prid INTEGER PRIMARY KEY,
                title VARCHAR,
                description VARCHAR,
                origin VARCHAR,
                ddl VARCHAR,
                events_json TEXT,
                updated_at DATETIME
            )
        """))
        conn.execute(text(
            "CREATE INDEX ix_projects_prid ON projects (prid)"))
        conn.execute(text(
            "CREATE INDEX ix_projects_title ON projects (title)"))
        conn.execute(text("""
            INSERT INTO projects
                (prid, title, description, origin, ddl, events_json, updated_at)
            VALUES
                (1, 'Legacy', 'old', '2026-01-01T09:00:00+08:00',
                 NULL, '[]', '2026-01-01 00:00:00')
        """))

        _migrate_legacy_projects(conn)

        row = conn.execute(text(
            "SELECT prid, wsid, title, description, origin FROM projects"
        )).mappings().one()
        assert row["prid"] == "p1"
        assert row["wsid"]
        assert row["title"] == "Legacy"
        assert row["origin"] == "2026-01-01T09:00:00+08:00"
        assert conn.execute(text(
            "SELECT COUNT(*) FROM workspaces")).scalar_one() == 1

        columns = {c["name"] for c in inspect(conn).get_columns("projects")}
        assert {"created_at", "updated_at", "events_json"} <= columns

        indexes = {i["name"] for i in inspect(conn).get_indexes("projects")}
        assert {"ix_projects_prid", "ix_projects_title"} <= indexes
    legacy_engine.dispose()


# ---------- named workers / capabilities ----------
def test_worker_settings_roundtrip_and_defaults(client):
    default = create_project(client)
    assert default["worker_mode"] == "infinite"
    assert default["worker_count"] == 2
    assert default["single_worker_id"] is None
    assert default["active_worker_ids"] == []

    created = create_project(
        client,
        title="Team mode",
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        worker_mode="team",
        worker_count=3,
        single_worker_id="alice",
        active_worker_ids=["alice", "bob"],
        events=[event("A")],
    )
    assert created["worker_mode"] == "team"
    assert created["worker_count"] == 3
    assert created["single_worker_id"] == "alice"
    assert created["active_worker_ids"] == ["alice", "bob"]

    fetched = client.get(f"/projects/{created['prid']}").json()
    assert fetched["worker_mode"] == "team"
    assert fetched["active_worker_ids"] == ["alice", "bob"]

    updated = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"worker_mode": "1", "single_worker_id": "bob"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["worker_mode"] == "1"
    assert body["single_worker_id"] == "bob"
    assert body["active_worker_ids"] == ["alice", "bob"]
    assert body["worker_count"] == 3


def test_invalid_worker_settings_rejected(client):
    created = create_project(client, events=[event("A")])

    bad_mode = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"worker_mode": "matrix"},
    )
    assert bad_mode.status_code == 400

    bad_count = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"worker_count": 0},
    )
    assert bad_count.status_code == 400

    duplicate = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"active_worker_ids": ["alice", "alice"]},
    )
    assert duplicate.status_code == 400


def test_team_and_generic_capabilities_are_independent(client):
    created = create_project(
        client,
        title="Dual capabilities",
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        worker_mode="team",
        events=[event(
            "A",
            capable_workers=["alice"],
            capable_workers_generic=[1],
        )],
    )

    team = client.get(
        f"/projects/{created['prid']}/schedule"
        "?workers=2&worker_ids=alice,bob")
    assert team.status_code == 200, team.text
    assert team.json()["assignments"] == {"A": "alice"}

    generic = client.get(
        f"/projects/{created['prid']}/schedule?workers=2")
    assert generic.status_code == 200, generic.text
    assert generic.json()["assignments"] == {"A": 1}
    assert generic.json()["capability_fallbacks"] == []


def test_generic_capability_fallback(client):
    created = create_project(
        client,
        title="Generic fallback",
        events=[event("A", capable_workers_generic=[2])],
    )
    response = client.get(
        f"/projects/{created['prid']}/schedule?workers=2")
    assert response.status_code == 200
    body = response.json()
    assert body["assignments"]["A"] in {0, 1}
    assert body["capability_fallbacks"] == ["A"]


def test_list_projects_includes_workers(client):
    created = create_project(
        client,
        workers=[{"wid": "alice", "name": "Alice"}],
        events=[event("A")],
    )
    response = client.get("/projects")
    assert response.status_code == 200
    project = next(p for p in response.json() if p["prid"] == created["prid"])
    assert project["workers"] == [{"wid": "alice", "name": "Alice"}]


def test_project_workers_and_capabilities_roundtrip(client):
    body = create_project(
        client,
        title="Team",
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        events=[event("A", duration=60, capable_workers=["alice"])],
    )

    assert body["workers"] == [
        {"wid": "alice", "name": "Alice"},
        {"wid": "bob", "name": "Bob"},
    ]
    assert body["events"][0]["capable_workers"] == ["alice"]

    fetched = client.get(f"/projects/{body['prid']}").json()
    assert fetched["workers"] == body["workers"]
    assert fetched["events"][0]["capable_workers"] == ["alice"]


def test_schedule_uses_active_named_workers(client):
    created = create_project(
        client,
        title="Team",
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        events=[
            event("A", duration=60, capable_workers=["alice"]),
            event("B", duration=30, capable_workers=["bob"]),
        ],
    )

    response = client.get(
        f"/projects/{created['prid']}/schedule"
        "?workers=2&worker_ids=alice,bob")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["workers"] == 2
    assert body["worker_ids"] == ["alice", "bob"]
    assert body["assignments"] == {"A": "alice", "B": "bob"}
    assert body["capability_fallbacks"] == []


def test_schedule_falls_back_when_no_capable_active_worker(client):
    created = create_project(
        client,
        title="Team",
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        events=[event("A", duration=60, capable_workers=["alice"])],
    )

    response = client.get(
        f"/projects/{created['prid']}/schedule"
        "?workers=1&worker_ids=bob")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assignments"] == {"A": "bob"}
    assert body["capability_fallbacks"] == ["A"]


def test_schedule_without_ids_uses_generic_workers(client):
    created = create_project(
        client,
        title="Team",
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        events=[event("A", duration=60)],
    )

    response = client.get(f"/projects/{created['prid']}/schedule?workers=2")
    assert response.status_code == 200, response.text
    assert response.json()["worker_ids"] == [0, 1]


def test_schedule_rejects_unknown_named_worker(client):
    created = create_project(
        client,
        title="Team",
        workers=[{"wid": "alice", "name": "Alice"}],
        events=[event("A", duration=60)],
    )

    response = client.get(
        f"/projects/{created['prid']}/schedule?worker_ids=ghost")
    assert response.status_code == 400
    assert "unknown worker" in response.json()["error"]["detail"]


def test_schedule_rejects_invalid_worker_count(client):
    created = create_project(
        client,
        workers=[{"wid": "alice", "name": "Alice"}],
        events=[event("A")],
    )
    response = client.get(
        f"/projects/{created['prid']}/schedule?workers=0")
    assert response.status_code == 400
    assert "workers must be" in response.json()["error"]["detail"]


def test_schedule_rejects_worker_ids_without_roster(client):
    created = create_project(client, events=[event("A")])

    response = client.get(
        f"/projects/{created['prid']}/schedule?worker_ids=alice")
    assert response.status_code == 400
    assert "no named workers" in response.json()["error"]["detail"]


def test_update_project_workers(client):
    created = create_project(
        client,
        workers=[{"wid": "alice", "name": "Alice"}],
        events=[event("A", capable_workers=["alice"])],
    )

    response = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"workers": [
            {"wid": "alice", "name": "Alice A."},
            {"wid": "carol", "name": "Carol"},
        ]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [w["name"] for w in body["workers"]] == ["Alice A.", "Carol"]
    assert body["events"][0]["capable_workers"] == ["alice"]

    no_capable = client.get(
        f"/projects/{created['prid']}/schedule?worker_ids=carol")
    assert no_capable.status_code == 200
    assert no_capable.json()["capability_fallbacks"] == ["A"]
    assert no_capable.json()["assignments"] == {"A": "carol"}


def test_project_deadline_overdue_evaluation(client):
    created = create_project(
        client,
        ddl=iso(60),
        deadline_mode="hard",
        events=[event("A", duration=120, deadline=180)],
    )
    report = created["report"]
    assert report["overdue_count"] == 1
    assert report["project_overdue"] is True
    assert report["project_late_minutes"] == 60
    assert report["project_late_human"] == "1h"
    assert report["deadline_mode"] == "hard"
    assert report["is_feasible"] is False

    gantt = client.get(f"/projects/{created['prid']}/gantt").json()
    assert gantt[0]["status"] == "overdue"

    schedule = client.get(
        f"/projects/{created['prid']}/schedule?workers=1").json()
    assert schedule["project_overdue"] is True
    assert schedule["project_late_minutes"] == 60
    assert schedule["deadline_mode"] == "hard"
    assert schedule["hard_deadline_violated"] is True
    assert schedule["is_feasible"] is False
    assert schedule["tasks"]["A"]["status"] == "overdue"


def test_project_deadline_not_set_keeps_task_deadline_result(client):
    created = create_project(
        client,
        events=[event("A", duration=120, deadline=180)],
    )
    assert created["report"]["project_overdue"] is False
    assert created["report"]["project_ddl"] is None


def test_strict_capability_rejects_unassignable_task(client):
    created = create_project(
        client,
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        worker_mode="team",
        capability_mode="strict",
        events=[event("A", capable_workers=["alice"])],
    )

    response = client.get(
        f"/projects/{created['prid']}/schedule"
        "?workers=1&worker_ids=bob")
    assert response.status_code == 409
    assert "strict capability mode" in response.json()["error"]["detail"]
    assert "A" in response.json()["error"]["detail"]


def test_fallback_capability_still_schedules(client):
    created = create_project(
        client,
        workers=[
            {"wid": "alice", "name": "Alice"},
            {"wid": "bob", "name": "Bob"},
        ],
        worker_mode="team",
        events=[event("A", capable_workers=["alice"])],
    )

    response = client.get(
        f"/projects/{created['prid']}/schedule"
        "?workers=1&worker_ids=bob")
    assert response.status_code == 200
    assert response.json()["capability_fallbacks"] == ["A"]


def test_strict_generic_capability_rejects_out_of_range(client):
    created = create_project(
        client,
        worker_mode="workers",
        worker_count=2,
        capability_mode="strict",
        events=[event("A", capable_workers_generic=[2])],
    )
    response = client.get(
        f"/projects/{created['prid']}/schedule?workers=2")
    assert response.status_code == 409
    assert "strict capability mode" in response.json()["error"]["detail"]


def test_hard_deadline_requires_target_date(client):
    response = client.post(
        "/projects",
        json={"title": "Hard", "deadline_mode": "hard"},
    )
    assert response.status_code == 400
    assert "hard deadline requires" in response.json()["error"]["detail"]


def test_soft_project_lateness_is_a_warning_not_infeasible(client):
    created = create_project(
        client,
        ddl=iso(60),
        events=[event("A", duration=120, deadline=180)],
    )
    report = created["report"]
    assert report["project_overdue"] is True
    assert report["deadline_mode"] == "soft"
    assert report["is_feasible"] is True


def test_skip_weekends_and_holidays(client):
    origin = "2026-11-20T09:00:00+08:00"  # Friday
    ev = {
        "eid": "A", "description": "Long task", "details": "",
        "duration": 2880, "priority": 1,
        "start": origin,
        "deadline": "2026-11-30T23:59:00+08:00",
        "dependencies": [],
        "capable_workers": [],
        "capable_workers_generic": [],
    }
    created = create_project(
        client,
        origin=origin,
        ddl="2026-11-30T23:59:00+08:00",
        skip_weekends=True,
        holidays=["2026-11-23"],
        events=[ev],
    )
    assert created["skip_weekends"] is True
    assert created["holidays"] == ["2026-11-23"]
    # Friday + 2 working days: Mon holiday, so finish Wednesday 09:00.
    assert created["report"]["project_finish"] == "2026-11-25T09:00:00+08:00"

    gantt = client.get(f"/projects/{created['prid']}/gantt").json()
    assert gantt[0]["end"] == "2026-11-25T09:00:00+08:00"

    schedule = client.get(
        f"/projects/{created['prid']}/schedule?workers=1").json()
    assert schedule["project_finish"] == "2026-11-25T09:00:00+08:00"


def test_invalid_holiday_rejected(client):
    response = client.post(
        "/projects",
        json={"title": "Bad holiday", "holidays": ["not-a-date"]},
    )
    assert response.status_code == 400
    assert "invalid holiday" in response.json()["error"]["detail"]


def test_holiday_range_and_default_holidays(client):
    origin = "2026-01-01T09:00:00+08:00"
    ev = {
        "eid": "A", "description": "New year task", "details": "",
        "duration": 60, "priority": 1,
        "start": origin,
        "deadline": "2026-01-10T23:59:00+08:00",
        "dependencies": [],
        "capable_workers": [],
        "capable_workers_generic": [],
    }
    created = create_project(
        client,
        origin=origin,
        ddl="2026-01-10T23:59:00+08:00",
        skip_weekends=True,
        default_holidays=True,
        holiday_ranges=[
            {"start": "2026-01-02", "end": "2026-01-03"},
        ],
        events=[ev],
    )
    assert created["default_holidays"] is True
    assert created["holiday_ranges"] == [
        {"start": "2026-01-02", "end": "2026-01-03"}
    ]
    # Jan 1-3 official holidays; Jan 4 is a make-up workday.
    assert created["report"]["project_finish"] == "2026-01-04T10:00:00+08:00"


def test_invalid_holiday_range_rejected(client):
    response = client.post(
        "/projects",
        json={
            "title": "Bad range",
            "holiday_ranges": [
                {"start": "2026-01-05", "end": "2026-01-01"}
            ],
        },
    )
    assert response.status_code == 400
    assert "ends before start" in response.json()["error"]["detail"]


def test_holiday_coverage_metadata(client):
    response = client.get("/holidays/coverage")
    assert response.status_code == 200
    coverage = response.json()
    assert coverage["region"] == "CN"
    assert coverage["years"] == [2025, 2026, 2027]
    assert coverage["updated_at"] == "2026-11-05"
    assert "2026" in coverage["sources"]

    created = create_project(client)
    assert created["holiday_coverage"]["years"] == [2025, 2026, 2027]


def test_project_timezone_iana_and_fixed(client):
    ev = {
        "eid": "A", "description": "DST task", "details": "",
        "duration": 2880, "priority": 1,
        "start": "2026-03-07T09:00:00-05:00",
        "deadline": "2026-03-20T23:59:00-04:00",
        "dependencies": [],
        "capable_workers": [],
        "capable_workers_generic": [],
    }
    created = create_project(
        client,
        origin="2026-03-07T09:00:00-05:00",
        ddl="2026-03-20T23:59:00-04:00",
        timezone_mode="iana",
        timezone="America/New_York",
        events=[ev],
    )
    assert created["timezone_mode"] == "iana"
    assert created["timezone"] == "America/New_York"
    assert created["report"]["project_finish"] == "2026-03-09T10:00:00-04:00"

    fixed = create_project(
        client,
        origin="2026-01-01T09:00:00-05:00",
        timezone_mode="fixed",
        utc_offset_minutes=-300,
        events=[event("A")],
    )
    assert fixed["timezone_mode"] == "fixed"
    assert fixed["utc_offset_minutes"] == -300


def test_update_timezone_reinterprets_wall_times(client):
    ev = {
        "eid": "A", "description": "Wall time", "details": "",
        "duration": 60, "priority": 1,
        "start": "2026-11-23T10:00:00+08:00",
        "deadline": "2026-11-23T14:00:00+08:00",
        "dependencies": [],
        "capable_workers": [],
        "capable_workers_generic": [],
    }
    created = create_project(
        client,
        origin="2026-11-23T09:00:00+08:00",
        ddl="2026-11-30T23:59:00+08:00",
        timezone_mode="iana",
        timezone="Asia/Shanghai",
        events=[ev],
    )
    updated = client.put(
        f"/projects/{created['prid']}",
        json={
            "version": created["version"],"timezone": "America/New_York"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["timezone"] == "America/New_York"
    assert body["origin"] == "2026-11-23T09:00:00-05:00"
    assert body["events"][0]["start"] == "2026-11-23T10:00:00-05:00"
    assert body["events"][0]["deadline"] == "2026-11-23T14:00:00-05:00"


def test_invalid_timezone_rejected(client):
    bad_iana = client.post(
        "/projects",
        json={"title": "Bad TZ", "timezone": "Mars/Olympus"},
    )
    assert bad_iana.status_code == 400

    bad_fixed = client.post(
        "/projects",
        json={
            "title": "Bad offset",
            "timezone_mode": "fixed",
            "utc_offset_minutes": 900,
        },
    )
    assert bad_fixed.status_code == 400

    bad_step = client.post(
        "/projects",
        json={
            "title": "Bad step",
            "timezone_mode": "fixed",
            "utc_offset_minutes": 481,
        },
    )
    assert bad_step.status_code == 400


def test_project_version_conflict(client):
    created = create_project(client)
    assert created["version"] == 1

    first = client.put(
        f"/projects/{created['prid']}",
        json={"title": "First update", "version": 1},
    )
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 2

    stale = client.put(
        f"/projects/{created['prid']}",
        json={"title": "Stale update", "version": 1},
    )
    assert stale.status_code == 409
    assert "version conflict" in stale.json()["error"]["detail"]

    latest = client.get(f"/projects/{created['prid']}").json()
    assert latest["title"] == "First update"
    assert latest["version"] == 2

    retry = client.put(
        f"/projects/{created['prid']}",
        json={"title": "Second update", "version": 2},
    )
    assert retry.status_code == 200
    assert retry.json()["version"] == 3


def test_project_revisions_and_restore(client):
    created = create_project(client, title="Revision one")
    assert client.get(
        f"/projects/{created['prid']}/revisions").json() == []

    first = client.post(
        f"/projects/{created['prid']}/revisions",
        json={"label": "Initial"},
    )
    assert first.status_code == 201
    first_revision = first.json()
    assert first_revision["label"] == "Initial"
    assert "version" not in first_revision
    initial_id = first_revision["id"]

    updated = client.put(
        f"/projects/{created['prid']}",
        json={"title": "Revision two", "version": 1},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    # Updates do not create automatic versions.
    revisions = client.get(
        f"/projects/{created['prid']}/revisions").json()
    assert [r["id"] for r in revisions] == [initial_id]

    client.post(
        f"/projects/{created['prid']}/revisions",
        json={"label": "Renamed project"},
    )
    revisions = client.get(
        f"/projects/{created['prid']}/revisions").json()
    assert len(revisions) == 2
    assert revisions[0]["label"] == "Renamed project"
    assert revisions[0]["title"] == "Revision two"
    assert revisions[0]["event_count"] == 2
    assert all("version" not in item for item in revisions)

    restored = client.post(
        f"/projects/{created['prid']}/restore",
        json={"version": 2, "revision_id": initial_id},
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["title"] == "Revision one"
    assert body["version"] == 3
    assert [e["eid"] for e in body["events"]] == ["A", "B"]

    # Restore is an edit, not an automatic saved version.
    revisions = client.get(
        f"/projects/{created['prid']}/revisions").json()
    assert len(revisions) == 2

    renamed = client.patch(
        f"/projects/{created['prid']}/revisions/{initial_id}",
        json={"label": "Original"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["label"] == "Original"

    second_id = revisions[0]["id"]
    deleted = client.delete(
        f"/projects/{created['prid']}/revisions/{second_id}")
    assert deleted.status_code == 204
    revisions = client.get(
        f"/projects/{created['prid']}/revisions").json()
    assert [r["id"] for r in revisions] == [initial_id]
    assert revisions[0]["label"] == "Original"

    stale = client.post(
        f"/projects/{created['prid']}/restore",
        json={"version": 2, "revision_id": initial_id},
    )
    assert stale.status_code == 409


def test_revision_limit_is_ten(client):
    created = create_project(client)
    version = created["version"]
    for index in range(12):
        if index:
            updated = client.put(
                f"/projects/{created['prid']}",
                json={"title": f"Checkpoint {index}",
                      "version": version},
            )
            assert updated.status_code == 200, updated.text
            version = updated.json()["version"]
        saved = client.post(
            f"/projects/{created['prid']}/revisions",
            json={"label": f"Checkpoint {index}"},
        )
        assert saved.status_code == 201, saved.text

    revisions = client.get(
        f"/projects/{created['prid']}/revisions").json()
    assert len(revisions) == 10
    labels = [r["label"] for r in revisions]
    assert labels[0] == "Checkpoint 11"
    assert labels[-1] == "Checkpoint 2"
    assert "Checkpoint 0" not in labels
    assert "Checkpoint 1" not in labels


def test_project_export_and_import(client):
    created = create_project(
        client,
        title="Portable project",
        description="Export me",
        timezone_mode="iana",
        timezone="America/New_York",
        skip_weekends=True,
        holiday_ranges=[{"start": "2026-11-19", "end": "2026-11-20"}],
        events=[event("A", duration=90)],
    )
    exported = client.get(f"/projects/{created['prid']}/export")
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    payload = exported.json()
    assert payload["format"] == "dag-scheduler-project"
    assert payload["project"]["title"] == "Portable project"
    assert payload["project"]["prid"] == created["prid"]
    assert "wsid" not in payload["project"]

    # Free the original ID so the import can prove it is preserved.
    assert client.delete(f"/projects/{created['prid']}").status_code == 204

    target = client.post(
        "/workspaces", json={"name": "Import target"}).json()
    imported = client.post(
        f"/projects/import?wsid={target['wsid']}",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    assert body["prid"] == created["prid"]
    assert body["wsid"] == target["wsid"]
    assert body["title"] == "Portable project"
    assert body["description"] == "Export me"
    assert body["timezone"] == "America/New_York"
    assert body["skip_weekends"] is True
    assert body["events"][0]["duration"] == 90

    duplicate = client.post(
        f"/projects/import?wsid={target['wsid']}",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )
    assert duplicate.status_code == 409
    duplicate_body = duplicate.json()["error"]
    assert duplicate_body["kind"] == "project"
    assert duplicate_body["duplicates"]["projects"] == [created["prid"]]

    rebuilt = client.post(
        f"/projects/import?wsid={target['wsid']}&on_duplicate=new",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )
    assert rebuilt.status_code == 201
    rebuilt_body = rebuilt.json()
    assert rebuilt_body["prid"] != created["prid"]
    assert rebuilt_body["wsid"] == target["wsid"]

    payload["project"]["title"] = "Replaced title"
    replaced = client.post(
        f"/projects/import?wsid={target['wsid']}&on_duplicate=replace",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )
    assert replaced.status_code == 201, replaced.text
    replaced_body = replaced.json()
    assert replaced_body["prid"] == created["prid"]
    assert replaced_body["title"] == "Replaced title"
    assert replaced_body["version"] > body["version"]


def test_workspace_export_and_import_zip(client):
    workspace = client.post(
        "/workspaces",
        json={"name": "Portable workspace", "description": "Zip me"},
    ).json()
    first = create_project(
        client, wsid=workspace["wsid"], title="First project")
    create_project(client, wsid=workspace["wsid"], title="Second project")

    exported = client.get(f"/workspaces/{workspace['wsid']}/export")
    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(exported.content))
    names = archive.namelist()
    assert "workspace.json" in names
    project_files = [
        name for name in names
        if name.startswith("projects/") and name.endswith(".json")
    ]
    assert len(project_files) == 2
    manifest = json.loads(archive.read("workspace.json"))
    assert manifest["workspace"]["wsid"] == workspace["wsid"]
    assert manifest["workspace"]["name"] == "Portable workspace"
    assert sorted(manifest["projects"]) == sorted(project_files)
    project_payloads = [
        json.loads(archive.read(name))["project"]
        for name in project_files
    ]
    assert all(item["prid"] for item in project_payloads)
    assert all("wsid" not in item for item in project_payloads)
    file_ids = sorted(item["prid"] for item in project_payloads)
    assert len(file_ids) == 2
    assert first["prid"] in file_ids

    duplicate = client.post(
        "/workspaces/import",
        content=exported.content,
        headers={"Content-Type": "application/zip"},
    )
    assert duplicate.status_code == 409
    duplicate_body = duplicate.json()["error"]
    assert duplicate_body["kind"] == "workspace"
    assert duplicate_body["duplicates"]["workspace"] == [workspace["wsid"]]
    assert first["prid"] in duplicate_body["duplicates"]["projects"]

    rebuilt = client.post(
        "/workspaces/import?on_duplicate=new",
        content=exported.content,
        headers={"Content-Type": "application/zip"},
    )
    assert rebuilt.status_code == 201, rebuilt.text
    rebuilt_body = rebuilt.json()
    assert rebuilt_body["workspace"]["wsid"] != workspace["wsid"]
    assert len(rebuilt_body["projects"]) == 2
    assert first["prid"] not in {
        project["prid"] for project in rebuilt_body["projects"]}

    # Adding an unrelated project demonstrates that replace is a full
    # workspace replacement, not a merge.
    create_project(client, wsid=workspace["wsid"], title="Extra old project")
    replaced = client.post(
        "/workspaces/import?on_duplicate=replace",
        content=exported.content,
        headers={"Content-Type": "application/zip"},
    )
    assert replaced.status_code == 201, replaced.text
    replaced_body = replaced.json()
    assert replaced_body["workspace"]["wsid"] == workspace["wsid"]
    assert len(replaced_body["projects"]) == 2
    assert {
        project["prid"] for project in replaced_body["projects"]
    } == set(file_ids)
    assert client.get(
        f"/workspaces/{workspace['wsid']}").json()["project_count"] == 2


def test_workspace_import_preserves_ids_when_free(client):
    workspace = client.post(
        "/workspaces", json={"name": "ID preserving"}).json()
    project = create_project(
        client, wsid=workspace["wsid"], title="Keep my ID")
    exported = client.get(f"/workspaces/{workspace['wsid']}/export")

    assert client.delete(
        f"/workspaces/{workspace['wsid']}").status_code == 204
    imported = client.post(
        "/workspaces/import",
        content=exported.content,
        headers={"Content-Type": "application/zip"},
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    assert body["workspace"]["wsid"] == workspace["wsid"]
    assert [p["prid"] for p in body["projects"]] == [project["prid"]]


def test_import_rejects_invalid_files(client):
    assert client.post(
        "/workspaces/import",
        content=b"not a zip",
    ).status_code == 400
    assert client.post(
        "/projects/import",
        content=b"{not json",
    ).status_code == 400


def test_project_task_categories_persist_and_validate(client):
    workspace = client.post(
        "/workspaces", json={"name": "Renovation"}).json()
    created = client.post("/projects", json={
        "wsid": workspace["wsid"],
        "title": "Apartment",
        "categories": [
            {"id": "floors", "name": "Flooring"},
            {"id": "furniture", "name": "Furniture"},
        ],
        "events": [
            {
                "eid": "T1", "description": "Kitchen tiles", "duration": 60,
                "priority": 1, "start": "2026-01-01T09:00:00+08:00",
                "deadline": "2026-01-01T10:00:00+08:00",
                "dependencies": [], "category_id": "floors",
            },
            {
                "eid": "T2", "description": "Bedroom chair", "duration": 60,
                "priority": 1, "start": "2026-01-01T09:00:00+08:00",
                "deadline": "2026-01-01T10:00:00+08:00",
                "dependencies": [], "category_id": "furniture",
            },
        ],
    })
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["categories"] == [
        {"id": "floors", "name": "Flooring"},
        {"id": "furniture", "name": "Furniture"},
    ]
    assert {event["eid"]: event["category_id"] for event in project["events"]} == {
        "T1": "floors", "T2": "furniture"}

    # Categories do not affect scheduling: both tasks are parallel.
    assert project["report"]["makespan"] == 60

    renamed = client.put(f"/projects/{project['prid']}", json={
        "version": project["version"],
        "categories": [
            {"id": "floors", "name": "Floor works"},
            {"id": "furniture", "name": "Furniture works"},
        ],
    })
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["categories"][0]["name"] == "Floor works"

    invalid = client.put(f"/projects/{project['prid']}", json={
        "version": renamed.json()["version"],
        "events": [{
            "eid": "T3", "description": "Bad category", "duration": 30,
            "priority": 1, "start": "2026-01-01T09:00:00+08:00",
            "deadline": "2026-01-01T09:30:00+08:00",
            "dependencies": [], "category_id": "missing",
        }],
    })
    assert invalid.status_code == 400
