"""消息与频道抽象。"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .client import BotClient


class Channel:
    """一个频道的轻量句柄，用于向该频道发消息。"""

    def __init__(self, client: "BotClient", channel_id: str):
        self._client = client
        self.id = channel_id

    async def send(self, content: str) -> None:
        """向该频道发送一条消息。"""
        await self._client.send_message(self.id, content)


class Message:
    """一条收到的消息。"""

    def __init__(self, client: "BotClient", data: dict):
        self._client = client
        self.id: str = data.get("id", "")
        self.channel_id: str = data.get("channel_id", "")
        self.author_id: str = data.get("author_id", "")
        self.author_name: str = data.get("author_name", "")
        self.content: str = data.get("content", "")
        self.created_at: str = data.get("created_at", "")
        self._raw: dict = data

    @property
    def channel(self) -> Channel:
        """消息所在的频道句柄。"""
        return Channel(self._client, self.channel_id)

    async def reply(self, content: str) -> None:
        """回复到消息所在频道（即向同一频道发消息）。"""
        await self._client.send_message(self.channel_id, content)

    def __repr__(self) -> str:  # pragma: no cover
        who = self.author_name or self.author_id
        return f"<Message {self.id} by {who}: {self.content[:30]!r}>"
