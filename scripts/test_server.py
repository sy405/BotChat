"""Bot Chat 服务端端到端测试（真打 HTTP + WebSocket）

用法:
    python scripts/test_server.py [--base http://127.0.0.1:8765]

返回码: 全部通过 0，有失败 1。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
import time

import httpx
import websockets

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}" + (f"  -> {detail}" if detail else ""), flush=True)
    return ok


def uniq(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


async def main(base: str) -> int:
    c = httpx.Client(base_url=base, timeout=15.0)
    run = secrets.token_hex(3)

    # 1. 根路径
    r = c.get("/")
    check("01 GET /", r.status_code == 200 and r.json().get("name") == "Bot Chat",
          f"{r.status_code} {r.text[:80]}")

    # 2. 健康检查
    r = c.get("/health")
    body = r.json() if r.status_code == 200 else {}
    check("02 GET /health", r.status_code == 200 and body.get("status") == "ok", str(body))

    # 3. 注册第一个用户（应自动 owner）
    u1 = uniq("owner")
    r = c.post("/api/auth/register", json={"username": u1, "password": "Passw0rd!123", "display_name": "Owner"})
    ok3 = r.status_code == 201 and r.json()["user"]["account_type"] == "owner"
    tok1 = r.json().get("access_token", "") if r.status_code == 201 else ""
    check("03 POST /api/auth/register (首个用户 -> owner)", ok3,
          f"{r.status_code} account_type={r.json().get('user', {}).get('account_type') if r.text else '-'}")
    h1 = {"Authorization": f"Bearer {tok1}"}

    # 4. 登录
    r = c.post("/api/auth/login", json={"username": u1, "password": "Passw0rd!123"})
    ok4 = r.status_code == 200 and bool(r.json().get("access_token"))
    if ok4:
        tok1 = r.json()["access_token"]
        h1 = {"Authorization": f"Bearer {tok1}"}
    check("04 POST /api/auth/login", ok4, str(r.status_code))

    # 5. 我的信息
    r = c.get("/api/auth/me", headers=h1)
    check("05 GET /api/auth/me", r.status_code == 200 and r.json().get("username") == u1, str(r.status_code))

    # 6. 注册时自动创建的服务器
    r = c.get("/api/servers", headers=h1)
    servers = r.json() if r.status_code == 200 else []
    auto_srv = next((s for s in servers if "的服务器" in s["name"]), None)
    check("06 GET /api/servers (自动建服务器)", r.status_code == 200 and auto_srv is not None,
          f"{r.status_code} count={len(servers)}")

    # 7. 关键回归：默认服务器必须有 general 频道（数量 1）
    if auto_srv:
        r = c.get(f"/api/servers/{auto_srv['id']}/channels", headers=h1)
        chs = r.json() if r.status_code == 200 else []
        ok7 = r.status_code == 200 and len(chs) == 1 and chs[0]["name"] == "general"
        check("07 GET /api/servers/{id}/channels 默认 general 频道数量==1", ok7,
              f"{r.status_code} count={len(chs)} names={[x['name'] for x in chs]}")
        general_id = chs[0]["id"] if chs else None
    else:
        check("07 GET /api/servers/{id}/channels 默认 general 频道数量==1", False, "前置失败")
        general_id = None

    # 8. 手动创建服务器 -> 也必须带 general
    r = c.post("/api/servers", json={"name": f"srv_{run}", "description": "test"}, headers=h1)
    srv2 = r.json() if r.status_code == 201 else {}
    ok8 = r.status_code == 201
    detail8 = f"{r.status_code}"
    if ok8:
        r2 = c.get(f"/api/servers/{srv2['id']}/channels", headers=h1)
        chs2 = r2.json() if r2.status_code == 200 else []
        ok8 = len(chs2) == 1 and chs2[0]["name"] == "general"
        detail8 += f" channels={len(chs2)} names={[x['name'] for x in chs2]}"
        srv2_ch = chs2[0]["id"] if chs2 else None
    else:
        srv2_ch = None
    check("08 POST /api/servers 自动建 general", ok8, detail8)

    # 9. 新建频道
    ch_new = None
    if srv2:
        r = c.post(f"/api/channels/server/{srv2['id']}", json={"name": "chat", "topic": "t"}, headers=h1)
        ch_new = r.json().get("id") if r.status_code == 201 else None
        check("09 POST /api/channels/server/{id}", r.status_code == 201 and bool(ch_new), str(r.status_code))
    else:
        check("09 POST /api/channels/server/{id}", False, "前置失败")

    # 10. 消息发送 + 拉取
    target_ch = ch_new or srv2_ch or general_id
    msg_id = None
    if target_ch:
        r = c.post(f"/api/messages/channel/{target_ch}", json={"content": "hello 你好"}, headers=h1)
        msg_id = r.json().get("id") if r.status_code == 201 else None
        r2 = c.get(f"/api/messages/channel/{target_ch}", headers=h1)
        msgs = r2.json() if r2.status_code == 200 else []
        ok10 = r.status_code == 201 and any(m["content"] == "hello 你好" for m in msgs)
        check("10 POST/GET /api/messages/channel/{id}", ok10,
              f"send={r.status_code} list={r2.status_code} n={len(msgs)}")
    else:
        check("10 POST/GET /api/messages/channel/{id}", False, "前置失败")

    # 11. 邀请码 + 第二用户加入
    u2 = uniq("user")
    tok2 = ""
    if srv2:
        r = c.post(f"/api/invites/server/{srv2['id']}", params={"max_uses": 1}, headers=h1)
        code = r.json().get("code") if r.status_code == 201 else None
        r2 = c.post("/api/auth/register", json={"username": u2, "password": "Passw0rd!123"})
        tok2 = r2.json().get("access_token", "") if r2.status_code == 201 else ""
        h2 = {"Authorization": f"Bearer {tok2}"}
        r3 = c.post("/api/invites/join", json={"code": code}, headers=h2)
        ok11 = r.status_code == 201 and bool(tok2) and r3.status_code == 200
        check("11 邀请码创建 + 第二用户 join", ok11,
              f"invite={r.status_code} reg={r2.status_code} join={r3.status_code}")
    else:
        check("11 邀请码创建 + 第二用户 join", False, "前置失败")
        h2 = {}

    # 12. 越权：非成员访问他人服务器 -> 403
    if auto_srv and tok2:
        r = c.get(f"/api/servers/{auto_srv['id']}/channels", headers={"Authorization": f"Bearer {tok2}"})
        check("12 越权访问他人服务器 -> 403", r.status_code == 403, str(r.status_code))
    else:
        check("12 越权访问他人服务器 -> 403", False, "前置失败")

    # 13. 软删除消息 -> 列表不再返回
    if msg_id and target_ch:
        r = c.delete(f"/api/messages/{msg_id}", headers=h1)
        r2 = c.get(f"/api/messages/channel/{target_ch}", headers=h1)
        msgs = r2.json() if r2.status_code == 200 else []
        ok13 = r.status_code == 204 and all(m["id"] != msg_id for m in msgs)
        check("13 DELETE /api/messages/{id} 软删除", ok13, f"del={r.status_code} remain={len(msgs)}")
    else:
        check("13 DELETE /api/messages/{id} 软删除", False, "前置失败")

    # 14. WebSocket 实时：ready -> 发消息 -> 收到广播
    ws_url = base.replace("http://", "ws://").replace("https://", "wss://")
    if target_ch and tok1:
        try:
            async with websockets.connect(f"{ws_url}/ws/channel/{target_ch}?token={tok1}") as ws:
                ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
                await ws.send(json.dumps({"type": "message", "content": "ws hello"}))
                got = None
                deadline = time.time() + 8
                while time.time() < deadline:
                    evt = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
                    if evt.get("type") == "message" and evt.get("content") == "ws hello":
                        got = evt
                        break
                ok14 = ready.get("type") == "ready" and got is not None and got.get("author_name") == "Owner"
                check("14 WS /ws/channel/{id} ready + 广播", ok14,
                      f"ready={ready} got={'ok' if got else 'none'}")
        except Exception as e:  # noqa: BLE001
            check("14 WS /ws/channel/{id} ready + 广播", False, f"{type(e).__name__}: {e}")
    else:
        check("14 WS /ws/channel/{id} ready + 广播", False, "前置失败")

    # 15. WebSocket 无 token 必须被拒
    if target_ch:
        try:
            async with websockets.connect(f"{ws_url}/ws/channel/{target_ch}") as ws:
                await asyncio.wait_for(ws.recv(), timeout=5)
            check("15 WS 无 token 拒绝", False, "连接未被关闭")
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            ok15 = "4401" in msg or "unauthorized" in msg.lower()
            check("15 WS 无 token 拒绝", ok15, msg[:90])
    else:
        check("15 WS 无 token 拒绝", False, "前置失败")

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
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(asyncio.run(main(args.base)))
