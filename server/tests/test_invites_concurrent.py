"""邀请码并发：max_uses 不会被并发请求突破。"""
from __future__ import annotations

import threading

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.models.base import Invite, Member, User
from app.schemas import JoinRequest
from app.api.invites import join_by_invite
from conftest import auth, create_invite, first_server, register, setup_owner


def _register_user_with_own_server(client: TestClient, owner_token: str, name: str):
    srv = client.post("/api/servers", headers=auth(owner_token), json={"name": f"srv-{name}"}).json()
    token, user = register(client, name, invite=create_invite(client, owner_token, srv["id"]))
    return token, user


def test_concurrent_join_respects_max_uses(client: TestClient):
    owner_token, _ = setup_owner(client)
    target = client.post("/api/servers", headers=auth(owner_token), json={"name": "target"}).json()
    code = create_invite(client, owner_token, target["id"], max_uses=1)

    _, user_a = _register_user_with_own_server(client, owner_token, "usera")
    _, user_b = _register_user_with_own_server(client, owner_token, "userb")

    results: list[object] = []
    barrier = threading.Barrier(2)

    def worker(user_id: str) -> None:
        db = SessionLocal()
        try:
            barrier.wait(timeout=5)
            user = db.get(User, user_id)
            join_by_invite(JoinRequest(code=code), user, db)
            results.append("ok")
        except HTTPException as exc:
            db.rollback()
            results.append(exc.status_code)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            results.append(type(exc).__name__)
        finally:
            db.close()

    threads = [threading.Thread(target=worker, args=(u["id"],)) for u in (user_a, user_b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    assert results.count("ok") == 1, results

    db = SessionLocal()
    try:
        invite = db.query(Invite).filter(Invite.code == code).first()
        assert invite.uses == 1
        members = db.query(Member).filter(Member.server_id == target["id"]).count()
        assert members == 2  # owner + 一个成功加入者
    finally:
        db.close()
