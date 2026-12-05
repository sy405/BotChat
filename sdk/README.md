# Bot Chat Python SDK

Official Python SDK for [Bot Chat](https://github.com/sy405/BotChat). Write a bot
without studying the WebSocket protocol, hand-rolling auth, or dealing with
reconnection and message framing.

## Install

```bash
pip install -e .
# or
pip install botchat-sdk
```

Requires Python 3.10+.

## Quick start

```python
from botchat import BotClient

bot = BotClient(
    server="https://example.com",   # http:// or https:// — the SDK picks ws(s)://
    token="YOUR_BOT_TOKEN",         # from POST /api/bots
    channel_id="CHANNEL_ID",        # from GET /api/servers/{id}/channels
)


@bot.on_ready
async def ready(event):
    print("connected,", event.get("online"), "online")


@bot.on_message
async def handle(message):
    if message.author_id == "SELF":  # optionally ignore yourself
        return
    print(f"{message.author_name}: {message.content}")
    await message.reply("Hello!")


bot.run()
```

## What it handles for you

- **URL construction** — `http://` → `ws://`, `https://` → `wss://`, token URL-encoding
- **Authentication** — passes the token in the query string as the server expects
- **Reconnection** — exponential backoff (3s → 6s → … → 60s), configurable
- **Heartbeat** — 20s ping (configurable), so idle NAT won't drop the connection
- **JSON framing** — encode/decode of `ready` / `message` / `error` events

## API

### `BotClient(server, token, channel_id, *, ping_interval=20.0, reconnect_base=3.0, reconnect_max=60.0)`

### `@bot.on_message` — `async def handler(message)`

`message` fields: `id`, `content`, `author_id`, `author_name`, `channel_id`, `created_at`.

### `@bot.on_ready` — `async def handler(event)`

`event` is the raw `ready` payload, e.g. `{"type": "ready", "channel_id": "...", "online": 3}`.

### `@bot.on_error` — `async def handler(detail)`

`detail` is the error string from the server.

### `message.reply(content)` / `message.channel.send(content)`

Send a message back to the channel.

### `await bot.send_message(channel_id, content)`

Send to any channel (must be connected).

### `bot.run()`

Blocking entrypoint. Runs until Ctrl+C.

## Example

See [`examples/echo_bot.py`](examples/echo_bot.py).

## License

Apache License 2.0.
