"""Authentication, membership, and authorization tests."""

import pytest
from fastapi.testclient import TestClient

from api import app, auth, store
from auth_helpers import ensure_authenticated


@pytest.fixture
def client():
    return ensure_authenticated(TestClient(app))


def make_user(admin, username, password="user-password-123",
              is_admin=False, email=None):
    response = admin.post("/admin/users", json={
        "username": username,
        "display_name": username.title(),
        "password": password,
        "is_admin": is_admin,
        "email": email,
    })
    assert response.status_code == 201, response.text
    return response.json()


def login(username, password="user-password-123"):
    client = TestClient(app)
    response = client.post("/auth/login", json={
        "username": username, "password": password})
    assert response.status_code == 200, response.text
    return client


def add_member(admin, wsid, user_id, role):
    response = admin.post(f"/workspaces/{wsid}/members", json={
        "user_id": user_id, "role": role})
    assert response.status_code == 201, response.text
    return response.json()


def test_login_logout_and_protected_api(client):
    anonymous = TestClient(app)
    assert anonymous.get("/projects").status_code == 401
    assert anonymous.get("/auth/me").status_code == 401
    assert anonymous.get("/auth/status").json()["authenticated"] is False

    user = make_user(client, "logoutuser")
    session = login("logoutuser")
    me = session.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "logoutuser"

    assert session.post("/auth/logout").status_code == 200
    assert session.get("/projects").status_code == 401


def test_workspace_roles_and_isolation(client):
    workspace_a = client.post(
        "/workspaces", json={"name": "Role workspace A"}).json()
    workspace_b = client.post(
        "/workspaces", json={"name": "Role workspace B"}).json()
    project_a = client.post("/projects", json={
        "wsid": workspace_a["wsid"],
        "title": "Role project",
        "events": [],
    }).json()

    editor = make_user(client, "editoruser")
    viewer = make_user(client, "vieweruser")
    outsider = make_user(client, "outsideruser")
    add_member(client, workspace_a["wsid"], editor["id"], "editor")
    add_member(client, workspace_a["wsid"], viewer["id"], "viewer")

    editor_client = login("editoruser")
    viewer_client = login("vieweruser")
    outsider_client = login("outsideruser")

    # Editor can read/write projects but cannot manage the workspace.
    assert editor_client.get(
        f"/projects/{project_a['prid']}").status_code == 200
    assert editor_client.put(
        f"/projects/{project_a['prid']}",
        json={"title": "Edited", "version": project_a["version"]},
    ).status_code == 200
    assert editor_client.delete(
        f"/workspaces/{workspace_a['wsid']}").status_code == 403
    assert editor_client.get(
        f"/workspaces/{workspace_b['wsid']}").status_code == 403
    assert editor_client.get("/admin/users").status_code == 403

    # Viewer can read and export but cannot mutate.
    assert viewer_client.get(
        f"/projects/{project_a['prid']}").status_code == 200
    assert viewer_client.get(
        f"/projects/{project_a['prid']}/export").status_code == 200
    assert viewer_client.put(
        f"/projects/{project_a['prid']}",
        json={"title": "Denied", "version": 2},
    ).status_code == 403

    # Outsider sees neither workspace nor project.
    assert outsider_client.get(
        f"/workspaces/{workspace_a['wsid']}").status_code == 403
    assert outsider_client.get(
        f"/projects/{project_a['prid']}").status_code == 403
    visible = outsider_client.get("/workspaces").json()
    assert workspace_a["wsid"] not in {w["wsid"] for w in visible}
    assert workspace_b["wsid"] not in {w["wsid"] for w in visible}

    # Only owners/admin can see or change members.
    members = client.get(
        f"/workspaces/{workspace_a['wsid']}/members").json()
    assert {m["id"] for m in members} >= {editor["id"], viewer["id"]}
    assert viewer_client.get(
        f"/workspaces/{workspace_a['wsid']}/members").status_code == 403


def test_plan_sessions_are_user_scoped(client):
    payload = {
        "version": 1,
        "origin": "2026-11-24T09:00:00+08:00",
        "events": [{
            "eid": "A", "description": "Task", "duration": 30,
            "priority": 1,
            "start": "2026-11-24T09:00:00+08:00",
            "deadline": "2026-11-24T10:00:00+08:00",
            "dependencies": [],
        }],
    }
    make_user(client, "planowner")
    make_user(client, "planother")
    owner = login("planowner")
    other = login("planother")

    created = owner.post("/plan", json=payload)
    assert created.status_code == 200, created.text
    plan_id = created.json()["plan_id"]
    assert owner.get(f"/plan/{plan_id}").status_code == 200
    assert other.get(f"/plan/{plan_id}").status_code == 403
    assert other.delete(f"/plan/{plan_id}").status_code == 403


def test_admin_deactivate_and_reset_password(client):
    user = make_user(client, "manageduser", password="managed-pass-123")
    session = login("manageduser", "managed-pass-123")

    deactivated = client.patch(
        f"/admin/users/{user['id']}", json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text
    assert session.get("/auth/me").status_code == 401
    assert TestClient(app).post("/auth/login", json={
        "username": "manageduser",
        "password": "managed-pass-123",
    }).status_code == 401

    assert client.patch(
        f"/admin/users/{user['id']}", json={"is_active": True}
    ).status_code == 200
    again = login("manageduser", "managed-pass-123")
    assert again.get("/auth/me").status_code == 200

    reset = client.post(
        f"/admin/users/{user['id']}/reset-password", json={})
    assert reset.status_code == 200
    temp = reset.json()["password"]
    assert again.get("/auth/me").status_code == 401
    assert login("manageduser", temp).get("/auth/me").status_code == 200

    admin_id = client.get("/auth/me").json()["id"]
    assert client.patch(
        f"/admin/users/{admin_id}", json={"is_active": False}
    ).status_code == 400


def test_invitation_flow(client):
    workspace = client.post(
        "/workspaces", json={"name": "Invite workspace"}).json()
    invited = client.post("/admin/invitations", json={
        "email": "invitee@example.com",
        "workspace_ids": [workspace["wsid"]],
        "role": "viewer",
    })
    assert invited.status_code == 201, invited.text
    body = invited.json()
    token = body["link"].split("token=", 1)[1]
    assert body["delivery"] == "manual"

    public = TestClient(app).get(f"/auth/invite/{token}")
    assert public.status_code == 200
    assert public.json()["email"] == "invitee@example.com"

    accepted = TestClient(app).post("/auth/invite/accept", json={
        "token": token,
        "username": "invitee",
        "display_name": "Invitee",
        "password": "invitee-pass-123",
    })
    assert accepted.status_code == 201, accepted.text
    invitee = accepted.json()
    session = accept_client = TestClient(app)
    session.post("/auth/login", json={
        "username": "invitee", "password": "invitee-pass-123"})
    assert session.get(
        f"/workspaces/{workspace['wsid']}").status_code == 200
    assert session.get(
        f"/workspaces/{workspace['wsid']}/members").status_code == 403

    reused = TestClient(app).post("/auth/invite/accept", json={
        "token": token, "username": "invitee2",
        "password": "invitee-pass-123"})
    assert reused.status_code == 400


def test_password_reset_flow(client):
    user = make_user(client, "resetuser", password="reset-pass-123")
    session = login("resetuser", "reset-pass-123")
    generic = TestClient(app).post(
        "/auth/password-reset/request",
        json={"identifier": "resetuser"})
    assert generic.status_code == 200
    assert generic.json() == {"ok": True}

    token, token_hash = auth.new_opaque_token()
    store.create_password_reset(user["id"], token_hash, auth.reset_expiry())
    confirm = TestClient(app).post("/auth/password-reset/confirm", json={
        "token": token, "new_password": "reset-new-pass-456"})
    assert confirm.status_code == 200, confirm.text
    assert session.get("/auth/me").status_code == 401
    assert TestClient(app).post("/auth/login", json={
        "username": "resetuser", "password": "reset-pass-123",
    }).status_code == 401
    assert login("resetuser", "reset-new-pass-456").get("/auth/me").status_code == 200


def test_rate_limiter():
    from api.rate_limit import SlidingWindowLimiter
    limiter = SlidingWindowLimiter()
    assert limiter.hit("key", 2, 60) is None
    assert limiter.hit("key", 2, 60) is None
    assert limiter.hit("key", 2, 60) is not None
    limiter.reset("key")
    assert limiter.hit("key", 2, 60) is None


def test_totp_mfa_flow(client):
    make_user(client, "mfnauser", password="mfa-pass-123")
    session = login("mfnauser", "mfa-pass-123")
    setup = session.post("/auth/mfa/setup")
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")
    enabled = session.post(
        "/auth/mfa/enable", json={"code": auth.totp_code(secret)})
    assert enabled.status_code == 200, enabled.text

    fresh = TestClient(app)
    challenge = fresh.post("/auth/login", json={
        "username": "mfnauser", "password": "mfa-pass-123"})
    assert challenge.status_code == 200
    body = challenge.json()
    assert body["mfa_required"] is True
    token = body["challenge_token"]
    assert fresh.get("/projects").status_code == 401
    assert fresh.post("/auth/mfa/verify", json={
        "challenge_token": token, "code": "000000"}).status_code == 401
    verified = fresh.post("/auth/mfa/verify", json={
        "challenge_token": token, "code": auth.totp_code(secret)})
    assert verified.status_code == 200, verified.text
    assert fresh.get("/auth/me").status_code == 200
    disabled = fresh.post(
        "/auth/mfa/disable", json={"password": "mfa-pass-123"})
    assert disabled.status_code == 200
    assert TestClient(app).post("/auth/login", json={
        "username": "mfnauser", "password": "mfa-pass-123"
    }).json().get("mfa_required") is None


def test_oidc_disabled_when_unconfigured():
    anonymous = TestClient(app)
    status = anonymous.get("/auth/oidc/status")
    assert status.status_code == 200
    if not status.json()["enabled"]:
        assert anonymous.get("/auth/oidc/login").status_code == 404


def test_organization_isolation(client):
    default_ws = client.post(
        "/workspaces", json={"name": "Default tenant workspace"}).json()
    org = client.post(
        "/admin/organizations", json={"name": "Tenant B"})
    assert org.status_code == 201, org.text
    org_id = org.json()["org_id"]
    organizations = client.get("/organizations").json()
    default_org_id = next(
        item["org_id"] for item in organizations if item["org_id"] != org_id)
    switched = client.post(
        "/auth/organization", json={"org_id": org_id})
    assert switched.status_code == 200, switched.text

    created_admin = client.post("/admin/users", json={
        "username": "tenantbadmin",
        "display_name": "Tenant B Admin",
        "password": "tenantb-pass-123",
        "org_id": org_id,
        "is_admin": True,
    })
    assert created_admin.status_code == 201, created_admin.text

    tenant_ws = client.post("/workspaces", json={
        "name": "Tenant B workspace", "org_id": org_id})
    assert tenant_ws.status_code == 201, tenant_ws.text
    tenant_ws = tenant_ws.json()

    member = client.post("/admin/users", json={
        "username": "tenantbmember",
        "display_name": "Tenant B Member",
        "password": "tenantb-pass-123",
        "org_id": org_id,
    }).json()
    assert client.post(
        f"/workspaces/{tenant_ws['wsid']}/members",
        json={"user_id": member["id"], "role": "viewer"}).status_code == 201

    tenant_admin = login("tenantbadmin", "tenantb-pass-123")
    tenant_member = login("tenantbmember", "tenantb-pass-123")

    # Org admin sees only its org.
    tenant_workspaces = tenant_admin.get("/workspaces").json()
    assert [w["wsid"] for w in tenant_workspaces] == [tenant_ws["wsid"]]
    assert tenant_admin.get("/admin/users").json()[0]["org_id"] == org_id

    # Superadmin organization listing includes both organizations; workspace
    # listing follows the active organization.
    listed_orgs = {
        item["org_id"] for item in client.get("/organizations").json()}
    assert {default_org_id, org_id} <= listed_orgs
    active_workspaces = client.get("/workspaces").json()
    assert tenant_ws["wsid"] in {w["wsid"] for w in active_workspaces}
    restored = client.post(
        "/auth/organization", json={"org_id": default_org_id})
    assert restored.status_code == 200
    default_workspaces = client.get("/workspaces").json()
    assert default_ws["wsid"] in {w["wsid"] for w in default_workspaces}

    # Cross-org workspace access is denied even for an org admin.
    assert tenant_admin.get(
        f"/workspaces/{default_ws['wsid']}").status_code == 403
    assert tenant_member.get(
        f"/workspaces/{default_ws['wsid']}").status_code == 403
    assert tenant_member.get(
        f"/workspaces/{tenant_ws['wsid']}").status_code == 200

    # Cross-org user administration is hidden.
    default_users = {
        u["username"] for u in client.get("/admin/users").json()
    }
    tenant_users = {
        u["username"] for u in tenant_admin.get("/admin/users").json()
    }
    assert "testadmin" not in tenant_users
    assert "testadmin" in default_users


def test_project_level_permissions(client):
    workspace = client.post(
        "/workspaces", json={"name": "Project ACL"}).json()
    project = client.post("/projects", json={
        "wsid": workspace["wsid"],
        "title": "Shared project",
        "events": [],
    }).json()

    workspace_viewer = make_user(client, "projectviewer")
    direct_editor = make_user(client, "projectdirect")
    add_member(client, workspace["wsid"], workspace_viewer["id"], "viewer")

    viewer = login("projectviewer", "user-password-123")
    direct = login("projectdirect", "user-password-123")

    # A direct project editor can edit a project without a workspace role.
    assert client.post(
        f"/projects/{project['prid']}/members",
        json={"user_id": direct_editor["id"], "role": "editor"},
    ).status_code == 201
    assert direct.get(f"/projects/{project['prid']}").status_code == 200
    assert direct.get(f"/workspaces/{workspace['wsid']}").status_code == 403
    listed = direct.get("/projects").json()
    assert project["prid"] in {item["prid"] for item in listed}
    assert direct.put(
        f"/projects/{project['prid']}",
        json={"title": "Direct edited", "version": project["version"]},
    ).status_code == 200

    # A workspace viewer is read-only until granted project editor.
    assert viewer.put(
        f"/projects/{project['prid']}",
        json={"title": "Denied", "version": 2},
    ).status_code == 403
    assert client.post(
        f"/projects/{project['prid']}/members",
        json={"user_id": workspace_viewer["id"], "role": "editor"},
    ).status_code == 201
    assert viewer.put(
        f"/projects/{project['prid']}",
        json={"title": "Viewer elevated", "version": 2},
    ).status_code == 200

    # Workspace viewers cannot manage the project ACL.
    assert viewer.post(
        f"/projects/{project['prid']}/members",
        json={"user_id": direct_editor["id"], "role": "viewer"},
    ).status_code == 403

    members = client.get(f"/projects/{project['prid']}/members").json()
    assert {item["id"] for item in members} >= {
        direct_editor["id"], workspace_viewer["id"]}


def test_profile_display_name_and_email(client):
    me = client.get("/auth/me").json()
    updated = client.patch("/auth/profile", json={
        "display_name": "Renamed Administrator",
        "email": "admin@example.com",
    })
    assert updated.status_code == 200, updated.text
    payload = updated.json()
    assert payload["display_name"] == "Renamed Administrator"
    assert payload["email"] == "admin@example.com"
    assert payload["username"] == me["username"]
    assert client.get("/auth/me").json()["email"] == "admin@example.com"

    other = make_user(
        client, "profileother", is_admin=False, email="other@example.com")
    assert client.patch("/auth/profile", json={
        "display_name": "Duplicate Email",
        "email": "other@example.com",
    }).status_code == 409

    assert client.patch("/auth/profile", json={
        "display_name": "",
        "email": "not-an-email",
    }).status_code == 400

    cleared = client.patch("/auth/profile", json={
        "display_name": "Administrator",
        "email": None,
    })
    assert cleared.status_code == 200
    assert cleared.json()["email"] is None
    assert other["id"] != payload["id"]
