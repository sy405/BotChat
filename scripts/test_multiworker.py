"""两个真实 Worker + Redis Pub/Sub 的跨进程广播集成测试。

要求：
  - 已启动 redis-server（默认 redis://127.0.0.1:6379/0）
  - 两个 uvicorn 实例共享同一个 SQLite 数据库，且 BOTCHAT_EVENT_BUS=redis
  - 服务器尚未初始化（脚本会创建 Owner）

用法：python scripts/test_multiworker.py --base1 http://127.0.0.1:8771 \
          --base2 http://127.0.0.1:8772 --setup-token-file /tmp/mw-setup-token
"""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import secrets
import sys

import httpx
import websockets


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def main(base1: str, base2: str, token_file: pathlib.Path) -> int:
    c1 = httpx.Client(base_url=base1, timeout=20)
    c2 = httpx.Client(base_url=base2, timeout=20)

    h1 = c1.get("/health")
    h2 = c2.get("/health")
    print("health1", h1.status_code, h1.text)
    print("health2", h2.status_code, h2.text)
    if h1.status_code != 200 or h2.status_code != 200:
        return 1

    token = token_file.read_text(encoding="utf-8").strip()
    r = c1.post("/api/setup/owner", json={
        "token": token,
        "username": "mw_owner_" + secrets.token_hex(3),
        "password": "Passw0rd!123",
    })
    if r.status_code != 201:
        print("setup failed", r.status_code, r.text[:200])
        return 1
    bearer = auth(r.json()["access_token"])

    srv = c1.get("/api/servers", headers=bearer).json()[0]
    ch = c1.get(f"/api/servers/{srv['id']}/channels", headers=bearer).json()[0]["id"]

    ws1 = base1.replace("http://", "ws://").replace("https://", "wss://")
    ws2 = base2.replace("http://", "ws://").replace("https://", "wss://")
    results: list[tuple[str, bool]] = []

    async def scenario() -> None:
        async with websockets.connect(
            f"{ws1}/ws/channel/{ch}", additional_headers=bearer
        ) as a, websockets.connect(
            f"{ws2}/ws/channel/{ch}", additional_headers=bearer
        ) as b:
            assert json.loads(await a.recv())["type"] == "ready"
            assert json.loads(await b.recv())["type"] == "ready"

            # 从 worker2 用 HTTP 发，两个 Worker 上的连接都应收到（Redis Pub/Sub）
            c2.post(f"/api/messages/channel/{ch}", headers=bearer, json={"content": "cross-from-2"})
            e1 = json.loads(await asyncio.wait_for(a.recv(), 8))
            e2 = json.loads(await asyncio.wait_for(b.recv(), 8))
            results.append(("worker2 REST -> 两个 Worker 的 WS",
                            e1.get("content") == e2.get("content") == "cross-from-2"))

            # 从 worker1 用 HTTP 发，两个 Worker 上的连接都应收到
            c1.post(f"/api/messages/channel/{ch}", headers=bearer, json={"content": "cross-from-1"})
            f1 = json.loads(await asyncio.wait_for(a.recv(), 8))
            f2 = json.loads(await asyncio.wait_for(b.recv(), 8))
            results.append(("worker1 REST -> 两个 Worker 的 WS",
                            f1.get("content") == f2.get("content") == "cross-from-1"))

    await scenario()
    for name, ok in results:
        print(("[PASS]" if ok else "[FAIL]"), name)

    # 两条消息都应落库（一次，不重复）
    msgs = c1.get(f"/api/messages/channel/{ch}", headers=bearer).json()
    contents = [m["content"] for m in msgs]
    print("[PASS]" if contents.count("cross-from-1") == 1 else "[FAIL]", "消息只落库一次", contents)
    ok_all = all(ok for _, ok in results) and contents.count("cross-from-1") == 1
    return 0 if ok_all else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base1", default="http://127.0.0.1:8771")
    ap.add_argument("--base2", default="http://127.0.0.1:8772")
    ap.add_argument("--setup-token-file", default="/tmp/mw-setup-token")
    args = ap.parse_args()
    raise SystemExit(asyncio.run(main(args.base1, args.base2, pathlib.Path(args.setup_token_file))))