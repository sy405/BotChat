"""Echo bot example using the Bot Chat SDK.

Set these before running:
    BOTCHAT_SERVER, BOTCHAT_TOKEN, BOTCHAT_CHANNEL

Run:
    python examples/echo_bot.py
"""
import os

from botchat import BotClient

bot = BotClient(
    server=os.environ["BOTCHAT_SERVER"],
    token=os.environ["BOTCHAT_TOKEN"],
    channel_id=os.environ.get("BOTCHAT_CHANNEL"),
)


@bot.on_ready
async def on_ready(event):
    print(f"[ready] 频道在线 {event.get('online', 0)} 人")


@bot.on_message
async def echo(message):
    # 不回显自己（如果你的 token 对应一个会广播回自身的账号）
    print(f"[message] {message.author_name or message.author_id}: {message.content}")
    await message.reply(f"你说的是：{message.content}")


if __name__ == "__main__":
    bot.run()
