"""Bot Chat 官方 Python SDK。

让开发者无需研究 WebSocket 协议、认证、重连与消息格式，
几行代码即可编写接入 Bot Chat 的机器人。

示例：
    from botchat import BotClient

    bot = BotClient(
        server="https://example.com",
        token="YOUR_BOT_TOKEN",
        channel_id="CHANNEL_ID",
    )

    @bot.on_message
    async def handle(message):
        await message.reply("Hello!")

    bot.run()
"""

from .client import BotClient
from .message import Message
from .errors import BotChatError, ConnectionError, AuthError

__all__ = [
    "BotClient",
    "Message",
    "BotChatError",
    "ConnectionError",
    "AuthError",
]

__version__ = "0.1.0"
