"""独立实例架构：一个实例只有一个服务器、一套账号。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from conftest import auth, create_invite, register, setup_owner


def test_single_instance_rejects_second_server(client: TestClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "single_server_mode", True)
    token, _ = setup_owner(client)

    servers = client.get("/api/servers", headers=auth(token)).json()
    assert len(servers) == 1
    status = client.get("/api/setup/status").json()
    assert status["single_server_mode"] is True
    assert client.get("/connect").json()["features"]["architecture"] == "single-instance"

    second = client.post("/api/servers", headers=auth(token), json={"name": "another"})
    assert second.status_code == 409, second.text

    delete = client.delete(f"/api/servers/{servers[0]['id']}", headers=auth(token))
    assert delete.status_code == 409, delete.text


def test_single_instance_members_share_one_server(client: TestClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "single_server_mode", True)
    token, _ = setup_owner(client)
    srv = client.get("/api/servers", headers=auth(token)).json()[0]
    code = create_invite(client, token, srv["id"])
    member_token, _ = register(client, "member_single", invite=code)

    servers = client.get("/api/servers", headers=auth(member_token)).json()
    assert len(servers) == 1
    assert servers[0]["id"] == srv["id"]
    # 成员无法绕过单实例约束
    assert client.post(
        "/api/servers", headers=auth(member_token), json={"name": "x"}
    ).status_code == 409
