"""事件总线：Lite 模式进程内分发；Scalable 模式通过 Redis Pub/Sub 跨 Worker。"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from abc import ABC, abstractmethod
from typing import Any

from ..core.config import get_settings
from ..websocket.hub import hub

logger = logging.getLogger(__name__)


class EventBus(ABC):
    async def start(self) -> None:  # pragma: no cover - 默认无操作
        return

    async def stop(self) -> None:  # pragma: no cover - 默认无操作
        return

    @abstractmethod
    async def publish(self, channel_id: str, payload: dict[str, Any]) -> None:
        """发布事件。payload 至少包含 type；会补上 event_id 与 channel_id。"""


class LocalEventBus(EventBus):
    """单进程：直接写本进程的 WebSocket 连接表。"""

    async def publish(self, channel_id: str, payload: dict[str, Any]) -> None:
        event = dict(payload)
        event.setdefault("event_id", uuid.uuid4().hex)
        event["channel_id"] = channel_id
        await hub.broadcast(channel_id, event)


class RedisEventBus(EventBus):
    """多 Worker：Redis Pub/Sub 只做实时分发，持久化仍在数据库。"""

    CHANNEL = "botchat:events"

    def __init__(self, redis_url: str) -> None:
        from redis.asyncio import Redis

        self._redis = Redis.from_url(redis_url, decode_responses=True)
        self._listener: asyncio.Task | None = None
        self._stopping = False
        self._seen: set[str] = set()

    async def start(self) -> None:
        await self._redis.ping()
        self._listener = asyncio.create_task(self._listen(), name="redis-event-listener")
        logger.info("Redis 事件总线已连接")

    async def stop(self) -> None:
        self._stopping = True
        if self._listener:
            self._listener.cancel()
            try:
                await self._listener
            except asyncio.CancelledError:
                pass
            self._listener = None
        await self._redis.aclose()

    async def publish(self, channel_id: str, payload: dict[str, Any]) -> None:
        event = dict(payload)
        event.setdefault("event_id", uuid.uuid4().hex)
        event["channel_id"] = channel_id
        await self._redis.publish(self.CHANNEL, json.dumps(event, ensure_ascii=False))

    async def _listen(self) -> None:
        pubsub = self._redis.pubsub()
        await pubsub.subscribe(self.CHANNEL)
        try:
            async for message in pubsub.listen():
                if self._stopping:
                    break
                if message.get("type") != "message":
                    continue
                try:
                    event = json.loads(message["data"])
                except (TypeError, json.JSONDecodeError):
                    continue
                event_id = event.get("event_id", "")
                # 去重：同一 Worker 可能重复收到重连期间的事件
                if event_id in self._seen:
                    continue
                if event_id:
                    self._seen.add(event_id)
                    if len(self._seen) > 5000:
                        self._seen = set(list(self._seen)[-2000:])
                channel_id = event.get("channel_id")
                if not channel_id:
                    continue
                await hub.broadcast(channel_id, event)
        finally:
            await pubsub.unsubscribe(self.CHANNEL)
            await pubsub.aclose()


_bus: EventBus | None = None


def get_bus() -> EventBus:
    global _bus
    if _bus is None:
        settings = get_settings()
        if settings.event_bus == "redis":
            _bus = RedisEventBus(settings.redis_url)
        else:
            _bus = LocalEventBus()
    return _bus


async def start_bus() -> None:
    await get_bus().start()


async def stop_bus() -> None:
    bus = get_bus()
    await bus.stop()


def reset_bus() -> None:
    """测试用：重置总线单例。"""
    global _bus
    _bus = None
