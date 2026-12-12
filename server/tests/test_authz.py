"""授权边界：角色、成员管理与 IDOR。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from conftest import auth, create_invite, first_server, register, setup_owner


def _base(client: TestClient):
    owner_token, _ = setup_owner(client)
    srv = first_server(client, owner_token)
    ch = client.get(f"/api/servers/{srv['id']}/channels", headers=auth(owner_token)).json()[0]["id"]
    code = create_invite(client, owner_token, srv["id"], max_uses=0)
    member_token, member = register(client, "member", invite=code)
    return owner_token, member_token, member, srv, ch


def test_member_cannot_create_channel_or_invite(client: TestClient):
    owner_token, member_token, member, srv, _ = _base(client)
    assert client.post(
        f"/api/channels/server/{srv['id']}", headers=auth(member_token), json={"name": "x"}
    ).status_code == 403
    assert client.post(
        f"/api/invites/server/{srv['id']}", headers=auth(member_token)
    ).status_code == 403
    channels = client.get(f"/api/servers/{srv['id']}/channels", headers=auth(member_token)).json()
    assert client.delete(
        f"/api/channels/{channels[0]['id']}", headers=auth(member_token)
    ).status_code == 403


def test_owner_promotes_admin_and_admin_permissions(client: TestClient):
    owner_token, member_token, member, srv, _ = _base(client)
    response = client.patch(
        f"/api/servers/{srv['id']}/members/{member['id']}",
        headers=auth(owner_token),
        json={"role": "admin"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "admin"

    # 新管理员可以创建频道、邀请码
    assert client.post(
        f"/api/channels/server/{srv['id']}", headers=auth(member_token), json={"name": "admin-ch"}
    ).status_code == 201
    assert client.post(
        f"/api/invites/server/{srv['id']}", headers=auth(member_token)
    ).status_code == 201

    # 但只有 owner 能停用账号或再设置管理员
    code = create_invite(client, owner_token, srv["id"])
    third_token, third = register(client, "third", invite=code)
    assert client.patch(
        f"/api/servers/{srv['id']}/members/{third['id']}",
        headers=auth(member_token),
        json={"is_active": False},
    ).status_code == 403
    assert client.patch(
        f"/api/servers/{srv['id']}/members/{third['id']}",
        headers=auth(member_token),
        json={"role": "admin"},
    ).status_code == 403


def test_cannot_modify_owner_or_self(client: TestClient):
    owner_token, member_token, member, srv, _ = _base(client)
    owner = client.get("/api/auth/me", headers=auth(owner_token)).json()
    assert client.patch(
        f"/api/servers/{srv['id']}/members/{owner['id']}",
        headers=auth(owner_token),
        json={"role": "admin"},
    ).status_code == 403
    assert client.patch(
        f"/api/servers/{srv['id']}/members/{member['id']}",
        headers=auth(member_token),
        json={"is_active": False},
    ).status_code == 403


def test_member_cannot_kick_admin(client: TestClient):
    owner_token, member_token, member, srv, _ = _base(client)
    client.patch(
        f"/api/servers/{srv['id']}/members/{member['id']}",
        headers=auth(owner_token),
        json={"role": "admin"},
    )
    code = create_invite(client, owner_token, srv["id"], max_uses=0)
    other_token, other = register(client, "other", invite=code)
    assert client.delete(
        f"/api/servers/{srv['id']}/members/{member['id']}", headers=auth(other_token)
    ).status_code == 403
    # 管理员可以踢普通成员
    assert client.delete(
        f"/api/servers/{srv['id']}/members/{other['id']}", headers=auth(member_token)
    ).status_code == 204
    assert client.get(f"/api/servers/{srv['id']}", headers=auth(other_token)).status_code == 403


def test_kicked_user_loses_access(client: TestClient):
    owner_token, member_token, member, srv, ch = _base(client)
    assert client.delete(
        f"/api/servers/{srv['id']}/members/{member['id']}", headers=auth(owner_token)
    ).status_code == 204
    assert client.get(f"/api/servers/{srv['id']}", headers=auth(member_token)).status_code == 403
    assert client.get(f"/api/messages/channel/{ch}", headers=auth(member_token)).status_code == 403
    assert client.post(
        f"/api/messages/channel/{ch}", headers=auth(member_token), json={"content": "x"}
    ).status_code == 403


def test_idor_channel_and_message(client: TestClient):
    owner_token, _, _, srv, ch = _base(client)
    other = client.post("/api/servers", headers=auth(owner_token), json={"name": "second"}).json()
    other_ch = client.get(f"/api/servers/{other['id']}/channels", headers=auth(owner_token)).json()[0]["id"]
    outsider_token, _ = register(
        client, "idor", invite=create_invite(client, owner_token, other["id"])
    )
    assert client.get(f"/api/channels/{other_ch}", headers=auth(outsider_token)).status_code == 200
    assert client.get(f"/api/channels/{ch}", headers=auth(outsider_token)).status_code == 403
    msg = client.post(f"/api/messages/channel/{ch}", headers=auth(owner_token), json={"content": "x"}).json()
    assert client.delete(f"/api/messages/{msg['id']}", headers=auth(outsider_token)).status_code == 403
