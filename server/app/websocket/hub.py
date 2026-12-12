"""WebSocket 连接管理（单进程视图；跨 Worker 由 EventBus 负责）"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import WebSocket


class ConnectionHub:
    """按 channel 分组管理连接，并记录连接所属用户以便撤权时主动断开。"""

    def __init__(self) -> None:
        self._rooms: dict[str, dict[WebSocket, str]] = {}
        self._user_conns: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def join(self, channel_id: str, ws: WebSocket, user_id: str) -> None:
        async with self._lock:
            self._rooms.setdefault(channel_id, {})[ws] = user_id
            self._user_conns.setdefault(user_id, set()).add(ws)

    async def leave(self, channel_id: str, ws: WebSocket) -> None:
        async with self._lock:
            room = self._rooms.get(channel_id)
            if room is not None:
                room.pop(ws, None)
                if not room:
                    self._rooms.pop(channel_id, None)
            for user_id, conns in list(self._user_conns.items()):
                conns.discard(ws)
                if not conns:
                    self._user_conns.pop(user_id, None)

    async def broadcast(
        self,
        channel_id: str,
        payload: dict[str, Any],
        skip: WebSocket | None = None,
    ) -> None:
        conns = list(self._rooms.get(channel_id, {}))
        if not conns:
            return
        text = json.dumps(payload, ensure_ascii=False)
        dead = []
        for c in conns:
            if c is skip:
                continue
            try:
                await c.send_text(text)
            except Exception:  # noqa: BLE001
                dead.append(c)
        for d in dead:
            await self.leave(channel_id, d)

    async def close_user(self, user_id: str, code: int = 4401, reason: str = "account disabled") -> None:
        for ws in list(self._user_conns.get(user_id, ())):
            try:
                await ws.close(code=code, reason=reason)
            except Exception:  # noqa: BLE001
                pass

    def user_connection_count(self, user_id: str) -> int:
        return len(self._user_conns.get(user_id, ()))

    def room_size(self, channel_id: str) -> int:
        return len(self._rooms.get(channel_id, ()))

    def total_connections(self) -> int:
        return sum(len(v) for v in self._rooms.values())


hub = ConnectionHub()
