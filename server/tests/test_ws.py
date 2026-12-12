"""WebSocket：Header/ticket 认证、广播、撤权与限制。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from conftest import auth, create_invite, first_server, register, setup_owner


def _base(client: TestClient):
    token, _ = setup_owner(client)
    srv = first_server(client, token)
    ch = client.get(f"/api/servers/{srv['id']}/channels", headers=auth(token)).json()[0]["id"]
    return token, srv, ch


def test_ws_header_ready_ping_and_broadcast(client: TestClient):
    token, srv, ch = _base(client)
    code = create_invite(client, token, srv["id"])
    member_token, _ = register(client, "wsuser", invite=code)

    with client.websocket_connect(
        f"/ws/channel/{ch}", headers={"Authorization": f"Bearer {member_token}"}
    ) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"

        sent = client.post(f"/api/messages/channel/{ch}", headers=auth(token), json={"content": "live"})
        assert sent.status_code == 201
        event = ws.receive_json()
        assert event["type"] == "message"
        assert event["content"] == "live"
        assert event["id"] == sent.json()["id"]


def test_ws_query_jwt_rejected(client: TestClient):
    token, _, ch = _base(client)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/ws/channel/{ch}?token={token}") as ws:
            ws.receive_json()
    assert exc.value.code == 4401


def test_ws_ticket_single_use(client: TestClient):
    token, _, ch = _base(client)
    ticket = client.post("/api/ws/ticket", headers=auth(token), json={"channel_id": ch}).json()["ticket"]
    with client.websocket_connect(f"/ws/channel/{ch}?ticket={ticket}") as ws:
        assert ws.receive_json()["type"] == "ready"
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/ws/channel/{ch}?ticket={ticket}") as ws:
            ws.receive_json()
    assert exc.value.code == 4401


def test_ws_non_member_rejected(client: TestClient):
    owner_token, srv, ch = _base(client)
    # 创建另一个 server，用户只加入那边
    other = client.post("/api/servers", headers=auth(owner_token), json={"name": "other"}).json()
    other_ch = client.get(f"/api/servers/{other['id']}/channels", headers=auth(owner_token)).json()[0]["id"]
    code = create_invite(client, owner_token, other["id"])
    outsider_token, _ = register(client, "outsider", invite=code)
    assert client.post(
        "/api/ws/ticket", headers=auth(outsider_token), json={"channel_id": ch}
    ).status_code == 403
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(
            f"/ws/channel/{ch}", headers={"Authorization": f"Bearer {outsider_token}"}
        ) as ws:
            ws.receive_json()
    assert exc.value.code == 4403
    assert other_ch != ch


def test_ws_disabled_user_connection_closed(client: TestClient):
    owner_token, srv, ch = _base(client)
    code = create_invite(client, owner_token, srv["id"])
    member_token, member = register(client, "to_disable", invite=code)

    with client.websocket_connect(
        f"/ws/channel/{ch}", headers={"Authorization": f"Bearer {member_token}"}
    ) as ws:
        assert ws.receive_json()["type"] == "ready"
        response = client.patch(
            f"/api/servers/{srv['id']}/members/{member['id']}",
            headers=auth(owner_token),
            json={"is_active": False},
        )
        assert response.status_code == 200
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4401


def test_ws_connection_limit(client: TestClient, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "max_ws_connections_per_user", 1)
    token, _, ch = _base(client)
    with client.websocket_connect(
        f"/ws/channel/{ch}", headers={"Authorization": f"Bearer {token}"}
    ) as ws:
        assert ws.receive_json()["type"] == "ready"
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(
                f"/ws/channel/{ch}", headers={"Authorization": f"Bearer {token}"}
            ) as second:
                second.receive_json()
        assert exc.value.code == 4429
