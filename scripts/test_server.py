"""Bot Chat 0.2.0 服务端端到端测试（真打 HTTP + WebSocket）。

用法:
    python scripts/test_server.py --base http://127.0.0.1:8765 \
        --setup-token-file server/.setup-token

要求：目标服务器尚未初始化（或提供已初始化的 clean 数据库）。
返回码：全部通过 0，有失败 1。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import secrets
import sys
import time

import httpx
import websockets

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -> {detail}" if detail else ""), flush=True)
    return ok


def uniq(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def main(base: str, token_file: pathlib.Path) -> int:
    c = httpx.Client(base_url=base, timeout=15.0)
    ws_base = base.replace("http://", "ws://").replace("https://", "wss://")

    r = c.get("/health")
    check("01 GET /health", r.status_code == 200 and r.json().get("status") == "ok", r.text[:80])

    r = c.get("/api/setup/status")
    check("02 初始化状态为未初始化", r.status_code == 200 and r.json().get("initialized") is False, r.text[:80])

    token = token_file.read_text(encoding="utf-8").strip()
    owner = uniq("owner")
    r = c.post("/api/setup/owner", json={"token": token, "username": owner,
                                        "password": "Passw0rd!123", "display_name": "Owner"})
    ok = r.status_code == 201 and r.json()["user"]["account_type"] == "owner"
    check("03 初始化令牌创建 Owner", ok, f"{r.status_code}")
    tok1 = r.json().get("access_token", "") if ok else ""
    h1 = auth(tok1)

    r = c.post("/api/setup/owner", json={"token": token, "username": uniq("replay"),
                                        "password": "Passw0rd!123"})
    check("04 初始化令牌不可重放", r.status_code in (403, 409), str(r.status_code))

    r = c.post("/api/auth/register", json={"username": uniq("noinvite"), "password": "Passw0rd!123"})
    check("05 无邀请码注册被拒", r.status_code == 403, str(r.status_code))

    r = c.post("/api/servers", json={"name": f"srv_{secrets.token_hex(3)}"}, headers=h1)
    srv = r.json() if r.status_code == 201 else {}
    check("06 创建服务器", r.status_code == 201, str(r.status_code))

    r = c.get(f"/api/servers/{srv.get('id', '')}/channels", headers=h1)
    chs = r.json() if r.status_code == 200 else []
    ch = chs[0]["id"] if chs else None
    check("07 默认 general 频道", bool(ch) and len(chs) == 1 and chs[0]["name"] == "general", f"n={len(chs)}")

    ch2 = c.post(f"/api/channels/server/{srv['id']}", headers=h1, json={"name": "other"}).json()["id"]

    r = c.post(f"/api/invites/server/{srv['id']}", params={"max_uses": 2}, headers=h1)
    code = r.json().get("code") if r.status_code == 201 else None
    check("08 创建邀请码", r.status_code == 201 and bool(code), str(r.status_code))

    user2 = uniq("user")
    r = c.post("/api/auth/register", json={"username": user2, "password": "Passw0rd!123", "invite_code": code})
    ok = r.status_code == 201
    tok2 = r.json().get("access_token", "") if ok else ""
    h2 = auth(tok2)
    check("09 邀请码注册并加入", ok, str(r.status_code))

    r = c.post("/api/auth/login", json={"username": user2, "password": "Passw0rd!123"})
    check("10 登录", r.status_code == 200, str(r.status_code))

    # 第三个用户只加入另一个服务器：用于越权测试
    other = c.post("/api/servers", headers=h1, json={"name": uniq("other-srv")}).json()
    code_b = c.post(f"/api/invites/server/{other['id']}", headers=h1).json()["code"]
    tok3 = c.post("/api/auth/register", json={"username": uniq("outsider"),
                                              "password": "Passw0rd!123", "invite_code": code_b}).json()["access_token"]
    r = c.get(f"/api/messages/channel/{ch}", headers=auth(tok3))
    check("11 非成员访问频道 403", r.status_code == 403, str(r.status_code))

    r = c.post(f"/api/messages/channel/{ch}", headers=h1, json={"content": "rest hello"})
    msg = r.json() if r.status_code == 201 else {}
    check("12 REST 发送消息", r.status_code == 201, str(r.status_code))

    r = c.get(f"/api/messages/channel/{ch}", headers=h1)
    check("13 拉取历史", r.status_code == 200 and any(m["id"] == msg.get("id") for m in r.json()), str(r.status_code))

    body = {"content": "dup", "client_msg_id": "k-" + secrets.token_hex(4)}
    a = c.post(f"/api/messages/channel/{ch}", headers=h1, json=body)
    b = c.post(f"/api/messages/channel/{ch}", headers=h1, json=body)
    check("14 幂等键去重", a.status_code == 201 and a.json()["id"] == b.json()["id"])

    foreign = c.post(f"/api/messages/channel/{ch2}", headers=h1, json={"content": "other"}).json()
    r = c.get(f"/api/messages/channel/{ch}", headers=h1, params={"before": foreign["id"]})
    check("15 跨频道分页锚点被拒", r.status_code == 400, str(r.status_code))

    async def ws_header() -> tuple[dict, dict]:
        async with websockets.connect(f"{ws_base}/ws/channel/{ch}",
                                      additional_headers={"Authorization": f"Bearer {tok2}"}) as ws:
            ready = json.loads(await ws.recv())
            await ws.send(json.dumps({"type": "ping"}))
            pong = json.loads(await ws.recv())
            r2 = c.post(f"/api/messages/channel/{ch}", headers=h1, json={"content": "ws hello"})
            evt = json.loads(await asyncio.wait_for(ws.recv(), 8))
            return ready, {"pong": pong, "event": evt, "status": r2.status_code}

    ready, extra = await ws_header()
    check("16 WS Header 认证 ready", ready.get("type") == "ready", str(ready))
    check("17 WS ping/pong", extra["pong"].get("type") == "pong", str(extra["pong"]))
    check("18 REST 发送触发 WS 广播", extra["event"].get("content") == "ws hello", str(extra["event"])[:100])

    async def ws_query_jwt() -> bool:
        try:
            async with websockets.connect(f"{ws_base}/ws/channel/{ch}?token={tok2}") as ws:
                await ws.recv()
            return False
        except Exception as exc:  # noqa: BLE001
            return "4401" in str(exc) or "unauthorized" in str(exc).lower()

    check("19 URL 中的长期 JWT 被拒", await ws_query_jwt())

    r = c.post("/api/ws/ticket", headers=h2, json={"channel_id": ch})
    ticket = r.json().get("ticket", "")
    async def ws_ticket(tk: str) -> dict:
        async with websockets.connect(f"{ws_base}/ws/channel/{ch}?ticket={tk}") as ws:
            return json.loads(await ws.recv())

    try:
        check("20 一次性 ticket 连接", (await ws_ticket(ticket)).get("type") == "ready")
    except Exception as exc:  # noqa: BLE001
        check("20 一次性 ticket 连接", False, str(exc)[:100])

    async def ws_ticket_reuse(tk: str) -> bool:
        try:
            async with websockets.connect(f"{ws_base}/ws/channel/{ch}?ticket={tk}") as ws:
                await ws.recv()
            return False
        except Exception as exc:  # noqa: BLE001
            return "4401" in str(exc) or "used" in str(exc)

    check("21 ticket 不可重复使用", await ws_ticket_reuse(ticket))

    r = c.patch(f"/api/messages/{msg['id']}", headers=h1, json={"content": "edited"})
    check("22 编辑自己的消息", r.status_code == 200 and r.json()["content"] == "edited", str(r.status_code))
    r = c.patch(f"/api/messages/{msg['id']}", headers=h2, json={"content": "hacked"})
    check("23 不能编辑他人消息", r.status_code == 403, str(r.status_code))
    r = c.delete(f"/api/messages/{msg['id']}", headers=h2)
    check("24 普通成员不能删除他人消息", r.status_code == 403, str(r.status_code))
    mine = c.post(f"/api/messages/channel/{ch}", headers=h2, json={"content": "mine"}).json()
    r = c.delete(f"/api/messages/{mine['id']}", headers=h2)
    check("25 删除自己的消息", r.status_code == 204, str(r.status_code))

    owner_id = c.get("/api/auth/me", headers=h1).json()["id"]
    user2_id = c.get("/api/auth/me", headers=h2).json()["id"]
    r = c.patch(f"/api/servers/{srv['id']}/members/{user2_id}", headers=h1, json={"is_active": False})
    check("26 所有者停用成员", r.status_code == 200, r.text[:80])
    check("27 停用后旧 token 失效", c.get("/api/auth/me", headers=h2).status_code == 401)
    check("28 logout-all 撤销令牌", c.post("/api/auth/logout-all", headers=h1).status_code == 204)
    check("29 撤销后 token 失效", c.get("/api/auth/me", headers=h1).status_code == 401)

    c.close()
    total = len(RESULTS)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print("\n" + "=" * 60)
    print(f"结果: {passed}/{total} 通过")
    for name, ok, detail in RESULTS:
        if not ok:
            print(f"  失败: {name}  {detail}")
    print("=" * 60)
    return 0 if passed == total else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--setup-token-file", default=".setup-token")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(asyncio.run(main(args.base, pathlib.Path(args.setup_token_file))))