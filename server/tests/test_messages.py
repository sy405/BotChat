"""消息链路：统一服务、幂等、分页与编辑/撤回权限。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from conftest import auth, create_invite, first_server, register, setup_owner


def _base(client: TestClient):
    token, _ = setup_owner(client)
    srv = first_server(client, token)
    ch = client.get(f"/api/servers/{srv['id']}/channels", headers=auth(token)).json()[0]["id"]
    return token, srv, ch


def test_send_and_list(client: TestClient):
    token, _, ch = _base(client)
    response = client.post(f"/api/messages/channel/{ch}", headers=auth(token), json={"content": "hello"})
    assert response.status_code == 201
    assert response.json()["content"] == "hello"
    messages = client.get(f"/api/messages/channel/{ch}", headers=auth(token)).json()
    assert [m["content"] for m in messages] == ["hello"]


def test_idempotency(client: TestClient):
    token, _, ch = _base(client)
    body = {"content": "dup", "client_msg_id": "k-1"}
    first = client.post(f"/api/messages/channel/{ch}", headers=auth(token), json=body)
    second = client.post(f"/api/messages/channel/{ch}", headers=auth(token), json=body)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert len(client.get(f"/api/messages/channel/{ch}", headers=auth(token)).json()) == 1


def test_cross_channel_pagination_anchor_rejected(client: TestClient):
    token, srv, ch = _base(client)
    other = client.post(f"/api/channels/server/{srv['id']}", headers=auth(token), json={"name": "other"}).json()["id"]
    foreign = client.post(f"/api/messages/channel/{other}", headers=auth(token), json={"content": "x"}).json()
    response = client.get(
        f"/api/messages/channel/{ch}", headers=auth(token), params={"before": foreign["id"]}
    )
    assert response.status_code == 400
    # 不存在的锚点同样拒绝
    assert client.get(
        f"/api/messages/channel/{ch}", headers=auth(token), params={"before": "0" * 32}
    ).status_code == 400


def test_only_author_or_admin_can_delete(client: TestClient):
    owner_token, srv, ch = _base(client)
    code = create_invite(client, owner_token, srv["id"])
    member_token, member = register(client, "member1", invite=code)

    msg = client.post(f"/api/messages/channel/{ch}", headers=auth(owner_token), json={"content": "secret"}).json()
    assert client.delete(f"/api/messages/{msg['id']}", headers=auth(member_token)).status_code == 403

    own = client.post(f"/api/messages/channel/{ch}", headers=auth(member_token), json={"content": "mine"}).json()
    assert client.delete(f"/api/messages/{own['id']}", headers=auth(member_token)).status_code == 204
    remaining = client.get(f"/api/messages/channel/{ch}", headers=auth(owner_token)).json()
    assert all(m["id"] != own["id"] for m in remaining)


def test_edit_permissions_and_edited_at(client: TestClient):
    owner_token, srv, ch = _base(client)
    code = create_invite(client, owner_token, srv["id"])
    member_token, _ = register(client, "editor", invite=code)

    msg = client.post(f"/api/messages/channel/{ch}", headers=auth(owner_token), json={"content": "v1"}).json()
    response = client.patch(
        f"/api/messages/{msg['id']}", headers=auth(owner_token), json={"content": "v2"}
    )
    assert response.status_code == 200
    assert response.json()["content"] == "v2"
    assert response.json()["edited_at"] is not None

    assert client.patch(
        f"/api/messages/{msg['id']}", headers=auth(member_token), json={"content": "hacked"}
    ).status_code == 403


def test_message_validation(client: TestClient):
    token, _, ch = _base(client)
    assert client.post(
        f"/api/messages/channel/{ch}", headers=auth(token), json={"content": "   "}
    ).status_code == 422
    assert client.post(
        f"/api/messages/channel/{ch}", headers=auth(token), json={"content": "x" * 5000}
    ).status_code == 422


def test_non_member_cannot_read_or_send(client: TestClient):
    owner_token, srv, ch = _base(client)
    # 用户只加入了另一个服务器，不是当前频道所属服务器的成员
    other = client.post("/api/servers", headers=auth(owner_token), json={"name": "other"}).json()
    outsider_token, _ = register(
        client, "nobody", invite=create_invite(client, owner_token, other["id"])
    )
    assert client.get(f"/api/messages/channel/{ch}", headers=auth(outsider_token)).status_code == 403
    assert client.post(
        f"/api/messages/channel/{ch}", headers=auth(outsider_token), json={"content": "x"}
    ).status_code == 403
