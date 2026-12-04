"""Shared test authentication helpers."""

TEST_ADMIN = {
    "username": "testadmin",
    "display_name": "Test Admin",
    "password": "test-password-123",
}


def ensure_authenticated(client):
    status = client.get("/auth/status")
    assert status.status_code == 200, status.text
    body = status.json()
    if body.get("needs_setup"):
        response = client.post("/auth/bootstrap", json=TEST_ADMIN)
    else:
        response = client.post("/auth/login", json={
            "username": TEST_ADMIN["username"],
            "password": TEST_ADMIN["password"],
        })
    assert response.status_code in (200, 201), response.text
    return client
