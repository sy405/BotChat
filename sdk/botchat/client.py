"""BotClient 核心实现。"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable

import websockets

from .errors import ConnectionError, MessageTooLong
from .message import Message

logger = logging.getLogger("botchat")

_MAX_MESSAGE_LENGTH = 4000


class BotClient:
    """连接一个 Bot Chat 频道并收发消息的客户端。

    自动处理：URL 构造、认证、心跳、断线重连（指数退避）、JSON 编解码。
    """

    def __init__(
        self,
        server: str,
        token: str,
        channel_id: str | None = None,
        *,
        ping_interval: float = 20.0,
        reconnect_base: float = 3.0,
        reconnect_max: float = 60.0,
    ):
        self.server = server.rstrip("/")
        self.token = token
        self.channel_id = channel_id
        self.ping_interval = ping_interval
        self.reconnect_base = reconnect_base
        self.reconnect_max = reconnect_max

        self._message_handlers: list[Callable[[Message], Awaitable[None]]] = []
        self._ready_handlers: list[Callable[[dict], Awaitable[None]]] = []
        self._error_handlers: list[Callable[[str], Awaitable[None]]] = []

        self._ws = None
        self._connected = False

    # ---------------------------------------------------------- 装饰器
    def on_message(self, func: Callable[[Message], Awaitable[None]]):
        """注册消息处理器。收到消息时按注册顺序调用。"""
        self._message_handlers.append(func)
        return func

    def on_ready(self, func: Callable[[dict], Awaitable[None]]):
        """注册 ready 事件处理器，连接成功时触发。"""
        self._ready_handlers.append(func)
        return func

    def on_error(self, func: Callable[[str], Awaitable[None]]):
        """注册错误事件处理器。"""
        self._error_handlers.append(func)
        return func

    # ---------------------------------------------------------- 状态
    @property
    def connected(self) -> bool:
        """当前 WebSocket 是否已连接。"""
        return self._connected

    # ---------------------------------------------------------- 发送
    async def send_message(self, channel_id: str, content: str) -> None:
        """向指定频道发送一条消息（需已连接）。"""
        if not self._ws:
            raise ConnectionError("尚未连接服务器，无法发送消息")
        text = (content or "").strip()
        if not text:
            return
        if len(text) > _MAX_MESSAGE_LENGTH:
            raise MessageTooLong(f"消息长度 {len(text)} 超过上限 {_MAX_MESSAGE_LENGTH}")
        await self._ws.send(json.dumps({"type": "message", "content": text}, ensure_ascii=False))

    # ---------------------------------------------------------- 内部
    def _ws_url(self) -> str:
        if not self.channel_id:
            raise ConnectionError("未指定 channel_id，无法构造 WebSocket 地址")
        base = self.server
        if base.startswith("https://"):
            base = "wss://" + base[len("https://"):]
        elif base.startswith("http://"):
            base = "ws://" + base[len("http://"):]
        else:
            base = "ws://" + base
        return f"{base}/ws/channel/{self.channel_id}"

    async def _connect(self) -> None:
        url = self._ws_url()
        try:
            self._ws = await websockets.connect(
                url,
                ping_interval=self.ping_interval,
                open_timeout=15,
                additional_headers={"Authorization": f"Bearer {self.token}"},
            )
        except Exception as e:  # noqa: BLE001
            raise ConnectionError(f"连接失败：{e}") from e
        self._connected = True
        logger.info("已连接 %s", url)

    async def _dispatch(self, evt: dict) -> None:
        etype = evt.get("type")
        if etype == "ready":
            for handler in self._ready_handlers:
                await handler(evt)
        elif etype == "message":
            msg = Message(self, evt)
            for handler in self._message_handlers:
                await handler(msg)
        elif etype == "error":
            detail = str(evt.get("detail", ""))
            for handler in self._error_handlers:
                await handler(detail)

    async def _listen(self) -> None:
        assert self._ws is not None
        async for raw in self._ws:
            try:
                evt = json.loads(raw)
            except json.JSONDecodeError:
                continue
            await self._dispatch(evt)

    async def _run_forever(self) -> None:
        backoff = self.reconnect_base
        while True:
            try:
                await self._connect()
                backoff = self.reconnect_base
                await self._listen()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                self._connected = False
                logger.warning("连接异常：%s，%.0f 秒后重连", e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, self.reconnect_max)

    def run(self) -> None:
        """阻塞运行客户端，直到 Ctrl+C。"""
        try:
            asyncio.run(self._run_forever())
        except KeyboardInterrupt:
            logger.info("收到中断，退出")
