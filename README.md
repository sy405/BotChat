# Bot Chat

![Platform](https://img.shields.io/badge/platform-Android%20%7C%20Windows%20%7C%20Linux-informational)
![Server](https://img.shields.io/badge/server-Python%203.11%2B-blue)
![Client](https://img.shields.io/badge/client-Flutter%203.50-02569B)
![License](https://img.shields.io/badge/license-Apache%202.0-blue)

**Self-hosted chat for people who don't want a central server.**

Bot Chat is a decentralized chat platform. The client ships with the project; the server is yours. Spin one up on a VPS or a spare laptop, hand the address to the people you trust, and they connect. Servers are fully isolated from each other — separate accounts, separate channels, separate databases. There is no official "main" server you have to trust.

It gives you a Discord-shaped experience on infrastructure you actually control, with room to plug in an AI bot later without handing your conversations to a third party.

> **0.2.0 security baseline (breaking changes)**
> - First-run setup is now an **explicit, one-time initialization token** — the first person to register no longer becomes owner automatically.
> - Registration defaults to **invite-only**; public/open registration must be enabled explicitly.
> - WebSocket auth uses the `Authorization` header or a **one-time ticket**; long-lived JWTs in the URL are rejected.
> - Production startup refuses default/short JWT secrets; public HTTP is rejected when `BOTCHAT_REQUIRE_HTTPS=true`.
> - REST and WebSocket messages go through one service; edits/deletes are broadcast as events.
> - SQLite schema is managed by **Alembic**; startup migrates instead of silently recreating tables.
> - **One instance = one account system + one server** (independent-instance architecture); the client connects to multiple instances, and there is no federation or shared account directory. See [ARCHITECTURE.md](ARCHITECTURE.md).
> - Android 0.2.0 uses the new application ID `com.botchat.bot_chat.v2` with a new production signing key; E2EE is still **design-only** ([E2EE_DESIGN.md](E2EE_DESIGN.md), [VERIFICATION.md](VERIFICATION.md)).
> - Details: [SECURITY.md](SECURITY.md), [DEPLOYMENT.md](DEPLOYMENT.md), [MIGRATION.md](MIGRATION.md), [ANDROID_SIGNING_MIGRATION.md](ANDROID_SIGNING_MIGRATION.md).

---

## Features

- **Multi-server client** — add any number of servers, switch between them at will, each with its own independent account
- **Invite-only onboarding** — admins mint invite codes with usage limits and expiry; no code, no entry
- **Real-time messaging** — WebSocket transport with a 25-second heartbeat and exponential-backoff reconnect (1s → 2s → 4s → 8s → 16s → 30s)
- **Message history** — the last 50 messages on channel open, cursor pagination for older ones
- **Role-based permissions** — `owner` > `admin` > `member`; unauthorized access is rejected with `403`
- **Message recall** — soft delete, restricted to the author or an admin
- **Three clients, one codebase** — Android, Windows and Linux are built from the same Dart source
- **Automatic fallback sending** — if the socket is down, messages go out over plain HTTP instead of failing
- **Docker one-liner** — `./deploy.sh` handles secrets, build, launch and health check
- **Bot accounts & SDK** — create bot accounts (`POST /api/bots`) and bridge them with the official Python SDK; the chat core never depends on an AI service, chat works fine with no bot installed

---

## Architecture

```
┌──────────────────────┐        HTTPS / WSS        ┌─────────────────────────┐
│   Flutter client     │ ────────────────────────► │   Your own server       │
│   Android / Windows  │ ◄──────────────────────── │   FastAPI + SQLite      │
│   Linux              │                           │   users · channels ·    │
└──────────────────────┘                           │   messages · permissions│
          │                                        └─────────────────────────┘
          │  one client can hold                  │  optional
          └────────────► server of a friend ◄──────┘  AI bot / plugins
```

Design rule: **the messaging core must never depend on the bot layer.** AstrBot, OpenAI, DeepSeek or anything else is an add-on, not a requirement.

---

## Tech stack

| Layer | Technology |
|---|---|
| Client | Flutter 3.50 / Dart 3.14 — `http`, `web_socket_channel`, `shared_preferences`, `provider` |
| Server | Python 3.11+ / FastAPI / Starlette / uvicorn |
| Database | SQLite + SQLAlchemy 2.x |
| Auth | JWT (HS256, 7-day TTL) + Argon2 password hashing |
| Realtime | WebSocket, in-process connection hub |
| Reverse proxy | Caddy (optional, automatic HTTPS/WSS) |

---

## Quick start

### 1. Run the server

**Docker** (recommended — no Python needed):

```bash
tar -xzf BotChat-Server.tar.gz
cd server
chmod +x deploy.sh
./deploy.sh
```

The script checks Docker, generates a random `SECRET_KEY`, builds the image, starts the container, waits for the health check and prints the address.

**Manual, Linux / macOS:**

```bash
cd server
chmod +x start.sh
./start.sh
```

**Manual, Windows:** double-click `server\start.bat`. It creates a virtualenv and installs dependencies on first run.

Verify either way:

```bash
curl http://127.0.0.1:8765/health
# {"status":"ok","connections":0}
```

Interactive API docs: `http://127.0.0.1:8765/docs`

### 2. Install a client

| Platform | How |
|---|---|
| **Android** | Install `BotChat-0.1.0.apk` (Android 7.0 / API 24+). Allow installing from unknown sources. |
| **Windows** | Copy the whole `BotChat` folder somewhere and run `BotChat.exe`. Keep the DLLs next to it. Needs the [VC++ runtime](https://aka.ms/vs/17/release/vc_redist.x64.exe) if `VCRUNTIME140.dll` is missing. |
| **Linux** | `tar -xzf BotChat-Linux-x64.tar.gz && ./BotChat-Linux-x64/bot_chat`. Requires `libgtk-3-0`. |

### 3. Initialize the server (first run)

On first start the server writes a one-time setup token to `server/.setup-token`
(mode 0600). Use it exactly once to create the owner account:

```bash
TOKEN=$(cat server/.setup-token)
curl -s -X POST http://127.0.0.1:8765/api/setup/owner \
  -H "Content-Type: application/json" \
  -d "{\"token\":\"$TOKEN\",\"username\":\"admin\",\"password\":\"<strong-password>\"}"
```

The token is consumed atomically and the file is deleted. If it expires or is lost,
rotate it locally with `cd server && python -m app.cli rotate-setup-token`.
The owner can recover access only from the server host with
`python -m app.cli reset-owner --username <name>`.

After initialization, regular users join with an invite code
(`POST /api/invites/server/<id>` then `POST /api/auth/register` with `invite_code`).

### 4. Connect

In the client, choose **Add server** and enter the address:

- **Production / public network:** `https://chat.example.com` (wss:// automatically)
- **LAN testing only:** `http://192.168.1.5:8765`

Public `http://` addresses are rejected by new client builds unless compiled with
`--dart-define=BOTCHAT_ALLOW_INSECURE_HTTP=true`. Never expose port 8765 directly
to the public internet; terminate TLS with Caddy/Nginx.

> Using `127.0.0.1` only works when the client runs on the same machine as the server.
> Phones on the same Wi-Fi need the LAN IP (e.g. `http://192.168.1.5:8765`).

---

## Server configuration

Configuration comes from environment variables (or a `.env` file next to the app).

| Variable | Default | Notes |
|---|---|---|
| `BOTCHAT_SECRET_KEY` | placeholder | **Required in production.** Default/short/placeholder values make startup fail. Generate with `openssl rand -hex 32` and keep it stable. |
| `BOTCHAT_REGISTRATION_MODE` | `invite` | `invite` (needs invite code), `open` (not recommended), `closed`. |
| `BOTCHAT_REQUIRE_HTTPS` | `false` | `true` rejects plaintext requests (behind a trusted TLS proxy). |
| `BOTCHAT_TRUSTED_PROXIES` | empty | Comma-separated CIDRs allowed to set `X-Forwarded-*` (e.g. `127.0.0.1`). |
| `BOTCHAT_CORS_ORIGINS` | empty | Comma-separated browser origins; empty means no CORS headers. |
| `BOTCHAT_EVENT_BUS` | `memory` | `memory` for Lite (single worker), `redis` for multi-worker. |
| `BOTCHAT_DATABASE_URL` | `sqlite:///./botchat.db` | Point at a persistent volume in Docker. |
| `BOTCHAT_HOST` / `BOTCHAT_PORT` | `0.0.0.0` / `8000` | The start scripts bind `8765`. |
| `BOTCHAT_DEBUG` | `false` | Enables SQL echo. |
| `BOTCHAT_MAX_MESSAGE_LENGTH` | `4000` | Characters per message. |
| `BOTCHAT_MAX_SERVERS_PER_USER` | `20` | Server creation limit per account. |
| `BOTCHAT_INVITE_EXPIRE_HOURS` | `168` | Default invite lifetime. |

Generate a key:

```bash
openssl rand -hex 32
```

---

## Protocol

Full reference: [`release/06-文档/01-协议与接口说明.md`](release/06-文档/01-协议与接口说明.md).

### REST

```
GET    /                                    service info
GET    /health                              health check
GET    /connect                             connection descriptor (server_id + fingerprint)

POST   /api/auth/register                   → {access_token, user} (invite_code by default)
POST   /api/auth/login                      → {access_token, user}
GET    /api/auth/me
PATCH  /api/auth/me                         update display_name / avatar_url

GET    /api/servers                         servers you belong to
POST   /api/servers                         create (auto-creates #general)
GET    /api/servers/{id}
GET    /api/servers/{id}/channels
GET    /api/servers/{id}/members?q=         member list / search by name or ID
DELETE /api/servers/{id}                    owner only

POST   /api/channels/server/{id}            admin+
GET    /api/channels/{id}
DELETE /api/channels/{id}                   admin+

GET    /api/messages/channel/{id}?limit=&before=
POST   /api/messages/channel/{id}
DELETE /api/messages/{id}                   soft delete

POST   /api/invites/server/{id}?max_uses=   admin+
POST   /api/invites/join

GET    /api/setup/status                    initialized? registration_mode
POST   /api/setup/owner                     one-time init token → owner account
POST   /api/auth/logout-all                 revoke every token for this account
POST   /api/auth/password                   change password (revokes old tokens)
POST   /api/ws/ticket                       one-time WebSocket ticket
PATCH  /api/messages/{id}                   edit own message
PATCH  /api/servers/{id}/members/{user_id}  role / account disable (owner controls)
DELETE /api/servers/{id}/members/{user_id}  kick member

POST   /api/bots                            create a bot account (admin+)
GET    /api/bots                            list bots in my servers
DELETE /api/bots/{id}                       delete a bot
```

All authenticated routes expect `Authorization: Bearer <token>`.
Errors always look like `{"detail": "..."}`.

### WebSocket

```
ws://<host>:8765/ws/channel/<channel_id>
```

Auth options:

1. `Authorization: Bearer <JWT>` header (native clients).
2. One-time ticket: `POST /api/ws/ticket {"channel_id": "..."}`, then
   `ws://.../ws/channel/<id>?ticket=<ticket>` (browsers that cannot set headers).

Long-lived JWTs in the URL query are **rejected** in 0.2.0. Tickets expire in 60
seconds, are single-use, and bound to one user + channel.

| Direction | Event | Payload |
|---|---|---|
| server → client | `ready` | `{channel_id, online}` |
| server → client | `message` | `{id, channel_id, author_id, author_name, author_code, content, client_msg_id, created_at}` |
| server → client | `message_updated` | `{id, channel_id, content, edited_at}` |
| server → client | `message_deleted` | `{id, channel_id}` |
| server → client | `pong` | — |
| server → client | `error` | `{detail}` |
| client → server | `ping` | — |
| client → server | `message` | `{content}` |

Close codes: `4401` unauthenticated · `4403` not a member · `4404` channel not found.

---

## Building from source

```bash
cd client
flutter pub get

flutter build apk --release        # Android  → build/app/outputs/flutter-apk/
flutter build windows --release    # Windows  → build/windows/x64/runner/Release/
flutter build linux --release      # Linux    → build/linux/x64/release/bundle/
```

Linux **cannot** be cross-compiled — build it on a Linux host.

### Notes for builders in mainland China

Out of the box the toolchain tries to reach Google services that are often unreachable:

- Gradle distribution → point `android/gradle/wrapper/gradle-wrapper.properties` at a mirror
- Maven artifacts → Aliyun mirrors are already configured in `settings.gradle.kts`
- Dart packages → `PUB_HOSTED_URL=https://pub.flutter-io.cn` and `FLUTTER_STORAGE_BASE_URL=https://storage.flutter-io.cn`
- Python packages → `pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt`

Windows desktop builds additionally require **Developer Mode** (Flutter plugins need symlink support).

Details and exact commands: [`release/06-文档/04-构建环境与复现.md`](release/06-文档/04-构建环境与复现.md).

---

## Project layout

```
.
├── server/               FastAPI backend
│   ├── app/
│   │   ├── api/          auth · servers · channels · messages · invites
│   │   ├── core/         config · database · security
│   │   ├── models/       SQLAlchemy models
│   │   └── websocket/    connection hub + routes
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── deploy.sh         one-shot Docker deployment
│   ├── start.sh          bare-metal launcher (Linux/macOS)
│   └── start.bat         bare-metal launcher (Windows)
├── client/               Flutter app (Android / Windows / Linux)
│   ├── lib/
│   │   ├── core/         api_client · ws_client · storage · theme
│   │   ├── models/       User · ChatServer · Channel · Message
│   │   ├── services/     app state (ChangeNotifier)
│   │   ├── screens/      servers · login · home
│   │   └── widgets/      message bubble · composer
│   └── test/             unit tests + live integration tests
├── scripts/              server end-to-end tests, restart-and-test pipeline
├── docs/                 VPS deployment feasibility report
└── release/              packaged deliverables and documentation
```

---

## Testing

```bash
# Server — 15 end-to-end checks (spins up a cold database)
pwsh -File scripts/run_tests.ps1

# Client — pure unit tests
cd client && flutter test

# Client — real HTTP + WebSocket against a running server
cd client && flutter test test/live_integration_test.dart
```

Current status: server **15/15**, client **13/13** (8 unit + 5 live, including reconnect behaviour and a full register → create server → send message → invite → join flow).

---

## Known limitations

- **Text only.** No images, files or voice yet.
- **No end-to-end encryption.** Messages are stored in plaintext in the server's SQLite file and protected only in transit (use HTTPS/WSS). Assume the server operator can read everything.
- **Single worker only.** The WebSocket connection table lives in process memory, so running multiple uvicorn workers breaks broadcast. Scale-out needs a Redis pub/sub hub first.
- **No database migrations.** Tables are created with `create_all`; changing a model means rebuilding the database. Alembic is planned.

---

## License

Licensed under the **Apache License 2.0** — see [LICENSE](LICENSE).

In short: you are free to use, modify and redistribute this code, including for
commercial purposes, provided you keep the copyright and attribution notices intact
and state clearly what you changed. Comes with no warranty.

## A note on how this was built

Most of this codebase was written with heavy AI assistance — an LLM pair-programming
session, steered by a human who specified the architecture, reviewed every step and
fixed what the model got wrong. It is not a throwaway prototype: the server has 15
end-to-end tests, the client has live HTTP/WebSocket integration tests against a real
server, and the two genuine bugs found during development are documented in the commit
history.

Read the code before you deploy it. Especially the security-relevant parts.
