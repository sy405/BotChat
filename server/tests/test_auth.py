"""注册、登录、令牌撤销。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from conftest import auth, create_invite, first_server, register, setup_owner


def test_register_requires_invite_after_setup(client: TestClient):
    owner_token, _ = setup_owner(client)
    response = client.post(
        "/api/auth/register",
        json={"username": "noinvite", "password": "Passw0rd!123"},
    )
    assert response.status_code == 403

    srv = first_server(client, owner_token)
    code = create_invite(client, owner_token, srv["id"])
    token, user = register(client, "withinvite", invite=code)
    assert user["account_type"] == "user"
    servers = client.get("/api/servers", headers=auth(token)).json()
    assert any(s["id"] == srv["id"] for s in servers)


def test_invite_max_uses_enforced(client: TestClient):
    owner_token, _ = setup_owner(client)
    srv = first_server(client, owner_token)
    code = create_invite(client, owner_token, srv["id"], max_uses=1)

    register(client, "first", invite=code)
    response = client.post(
        "/api/auth/register",
        json={"username": "second", "password": "Passw0rd!123", "invite_code": code},
    )
    assert response.status_code == 410


def test_login_wrong_password(client: TestClient):
    owner_token, _ = setup_owner(client)
    response = client.post("/api/auth/login", json={"username": "owner", "password": "wrong-password"})
    assert response.status_code == 401
    assert client.post("/api/auth/login", json={"username": "owner", "password": "Passw0rd!123"}).status_code == 200


def test_logout_all_revokes_token(client: TestClient):
    token, _ = setup_owner(client)
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 200
    assert client.post("/api/auth/logout-all", headers=auth(token)).status_code == 204
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401


def test_change_password_revokes_old_token(client: TestClient):
    token, _ = setup_owner(client)
    response = client.post(
        "/api/auth/password",
        headers=auth(token),
        json={"old_password": "Passw0rd!123", "new_password": "NewPassw0rd!456"},
    )
    assert response.status_code == 200, response.text
    new_token = response.json()["access_token"]
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401
    assert client.get("/api/auth/me", headers=auth(new_token)).status_code == 200
    assert client.post(
        "/api/auth/login", json={"username": "owner", "password": "NewPassw0rd!456"}
    ).status_code == 200


def test_disabled_account_cannot_login(client: TestClient):
    owner_token, _ = setup_owner(client)
    srv = first_server(client, owner_token)
    code = create_invite(client, owner_token, srv["id"])
    _, user = register(client, "disabled_user", invite=code)

    members = client.get(f"/api/servers/{srv['id']}/members", headers=auth(owner_token)).json()
    target = next(m for m in members if m["username"] == "disabled_user")
    assert target["user_id"] == user["id"]
    response = client.patch(
        f"/api/servers/{srv['id']}/members/{user['id']}",
        headers=auth(owner_token),
        json={"is_active": False},
    )
    assert response.status_code == 200, response.text
    assert client.post(
        "/api/auth/login", json={"username": "disabled_user", "password": "Passw0rd!123"}
    ).status_code == 403
