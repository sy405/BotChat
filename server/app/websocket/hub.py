"""WebSocket 连接管理（内存版，单进程）"""
import asyncio
import json
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class ConnectionHub:
    """按 channel 分组管理 WebSocket 连接。"""

    def __init__(self) -> None:
        self._rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def join(self, channel_id: str, ws: WebSocket) -> None:
        async with self._lock:
            self._rooms[channel_id].add(ws)

    async def leave(self, channel_id: str, ws: WebSocket) -> None:
        async with self._lock:
            self._rooms[channel_id].discard(ws)
            if not self._rooms[channel_id]:
                self._rooms.pop(channel_id, None)

    async def broadcast(self, channel_id: str, payload: dict[str, Any], skip: WebSocket | None = None) -> None:
        conns = list(self._rooms.get(channel_id, ()))
        if not conns:
            return
        text = json.dumps(payload, ensure_ascii=False)
        dead = []
        for c in conns:
            if c is skip:
                continue
            try:
                await c.send_text(text)
            except Exception:
                dead.append(c)
        for d in dead:
            await self.leave(channel_id, d)

    def room_size(self, channel_id: str) -> int:
        return len(self._rooms.get(channel_id, ()))

    def total_connections(self) -> int:
        return sum(len(v) for v in self._rooms.values())


hub = ConnectionHub()