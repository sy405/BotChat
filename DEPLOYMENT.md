# Bot Chat 部署说明（0.2.0）

## 两种运行模式

| 模式 | 数据库 | 事件总线 | Worker | 适用 |
|---|---|---|---|---|
| Lite（默认） | SQLite | 内存 | 1 | 个人/小型社群，无 Redis |
| Scalable（可选） | SQLite 或 PostgreSQL | Redis Pub/Sub | 多 Worker | 需要横向扩展，接受额外运维 |

多 Worker 的前提：`BOTCHAT_EVENT_BUS=redis`，否则启动直接拒绝（`BOTCHAT_WORKERS>1` 时）。

## 零、实例边界（0.2.0 架构决议）

**一个实例 = 一套独立账号 + 一个服务器 + 一份数据库。** 客户端可以连接多个实例，但实例之间不共享账号、token、邀请码，也不做联邦。

- 默认 `BOTCHAT_SINGLE_SERVER_MODE=true`：创建第二个服务器返回 409，删除唯一服务器返回 409；
- 旧的多 Server 数据库不会被自动删除，但单实例模式只展示最早创建的服务器；
- 需要导出旧多 Server 数据时，临时设置 `BOTCHAT_SINGLE_SERVER_MODE=false`，处理完立即恢复；
- 不要把 `servers` 表当作多租户：账号体系必须按实例隔离。详见 `ARCHITECTURE.md`。

## 一、Lite 部署（推荐）

### 1. 获取代码与依赖

```bash
cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 2. 生成配置

```bash
cp .env.example .env
openssl rand -hex 32        # 写入 BOTCHAT_SECRET_KEY
chmod 600 .env
```

生产环境如果仍使用默认/过短/占位 SECRET_KEY，服务会在启动时直接失败。

### 3. 启动（安全默认：只监听本机）

```bash
./start.sh                  # 默认 127.0.0.1:8765
# 局域网测试才显式指定：BOTCHAT_HOST=0.0.0.0 ./start.sh
```

健康检查：`curl http://127.0.0.1:8765/health`。

### 4. 初始化 Owner（只做一次）

```bash
TOKEN=$(cat .setup-token)   # 首次启动生成，权限 600
curl -s -X POST http://127.0.0.1:8765/api/setup/owner \
  -H "Content-Type: application/json" \
  -d "{\"token\":\"$TOKEN\",\"username\":\"admin\",\"password\":\"<强密码>\"}"
```

成功后 `.setup-token` 被删除，初始化令牌不可复用。

- 令牌过期/丢失：`python -m app.cli rotate-setup-token`（需要主机访问权限）。
- Owner 丢失：`python -m app.cli reset-owner --username <账号> --ask-password`。
- 不要尝试通过公网 HTTP 接口重置 Owner（不存在这样的接口）。

### 5. 注册普通用户

默认 `BOTCHAT_REGISTRATION_MODE=invite`：

```bash
# 管理员创建邀请码（max_uses=0 表示不限次数）
curl -s -X POST "http://127.0.0.1:8765/api/invites/server/<server_id>?max_uses=5" \
  -H "Authorization: Bearer <admin_token>"

# 新用户注册时带上邀请码
curl -s -X POST http://127.0.0.1:8765/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","password":"<强密码>","invite_code":"<code>"}'
```

## 二、HTTPS / WSS（公网必须）

**不要把 8765 直接暴露到公网。** 推荐 Caddy 终止 TLS 并反代：

```
chat.example.com {
    reverse_proxy 127.0.0.1:8765
}
```

服务端 `.env`：

```
BOTCHAT_REQUIRE_HTTPS=true
BOTCHAT_TRUSTED_PROXIES=127.0.0.1
BOTCHAT_ALLOWED_HOSTS=chat.example.com
```

- 只有直连对端在 `TRUSTED_PROXIES` 内时，才采信 `X-Forwarded-Proto/For`；
- `REQUIRE_HTTPS=true` 时明文请求返回 403（`/health` 豁免，供反代内网探活）；
- WebSocket 升级由 Caddy/Nginx 自动处理；客户端用 `https://` 会自动使用 `wss://`；
- 证书过期/失败时客户端会连接失败并显示重连状态，不会静默降级到明文。

完整 Caddy 示例：`docs/deploy/Caddyfile`。

## 三、Docker 部署

```bash
cd server
./deploy.sh
```

脚本会：检查 Docker → 生成 `.env`（随机 SECRET）→ 构建 → 启动（端口只绑定 127.0.0.1）
→ 等待 `/health` → 提示初始化令牌路径 `data/.setup-token`。

注意：`docker-compose.yml` 中的 `BOTCHAT_SECRET_KEY` 未设置时 compose 会直接报错，
这是有意的安全默认值。

初始化 Owner（容器启动后）：

```bash
TOKEN=$(cat data/.setup-token)
curl -s -X POST http://127.0.0.1:8765/api/setup/owner \
  -H "Content-Type: application/json" \
  -d "{\"token\":\"$TOKEN\",\"username\":\"admin\",\"password\":\"<强密码>\"}"
```

### Docker + Scalable 模式（可选）

仓库提供 `docker-compose.scalable.yml`（Redis + 2 Worker）：

```bash
cd server
# 复用同一份 .env（SECRET_KEY、REQUIRE_HTTPS、TRUSTED_PROXIES 等）
docker compose -f docker-compose.scalable.yml up -d --build
```

约束与说明：

- 容器内是 2 个 uvicorn Worker，每个进程有自己的 WebSocket 连接表；
- 通过 Redis Pub/Sub 跨 Worker 广播，消息仍先落库，Redis 不作为持久存储；
- SQLite 仍是单文件（WAL + busy_timeout），适合中小规模；更高并发建议后续接 PostgreSQL；
- 多 Worker 下内存限流各自独立，不能当作全局配额；
- 端口仍只绑定 `127.0.0.1`，公网走 Caddy/Nginx HTTPS；
- `docker-compose.scalable.yml` 的 `BOTCHAT_WORKERS=2` 只是启动校验，真正的 worker 数由容器
  `command` 的 `--workers 2` 决定。

### Docker 升级与数据

- 数据卷：`./data`（数据库、`.setup-token`、`.instance.json`）；
- 升级：备份 `./data` 后 `docker compose up -d --build`，启动时自动 Alembic 迁移；
- 不要用 `docker compose down -v`，会删除数据卷；
- 备份建议在宿主机执行 `scripts/backup.sh`（指向 `./data/botchat.db`），或在容器内用
  SQLite backup API 生成一致副本。

## 四、Scalable 模式（Redis + 多 Worker）

```bash
redis-server --daemonize yes
```

`.env`：

```
BOTCHAT_EVENT_BUS=redis
BOTCHAT_REDIS_URL=redis://127.0.0.1:6379/0
BOTCHAT_WORKERS=2
```

启动两个 uvicorn 进程（共享同一数据库与 Redis），例如：

```bash
PORT=8771 ./.venv/bin/python -m uvicorn app.main:app --port 8771 --no-access-log &
PORT=8772 ./.venv/bin/python -m uvicorn app.main:app --port 8772 --no-access-log &
```

验收脚本：

```bash
python scripts/test_multiworker.py --base1 http://127.0.0.1:8771 \
  --base2 http://127.0.0.1:8772 --setup-token-file /tmp/mw-setup-token
```

**本环境实测结果**：两个真实 Worker + Redis 7.0.15，跨 Worker 双向广播通过，消息只落库一次。

限制：Redis Pub/Sub 只做实时分发，不是持久存储；Redis 短暂不可用时消息仍已落库，
客户端重连后通过历史接口补拉。多 Worker 下内存限流各自独立。

## 五、关键配置

| 变量 | 默认 | 说明 |
|---|---|---|
| `BOTCHAT_SECRET_KEY` | 占位 | 生产必须随机 32+ 字符，否则拒绝启动 |
| `BOTCHAT_SINGLE_SERVER_MODE` | `true` | 一个实例只允许一个服务器；false 仅用于迁移旧库 |
| `BOTCHAT_DATABASE_URL` | `sqlite:///./botchat.db` | SQLite 文件路径 |
| `BOTCHAT_REGISTRATION_MODE` | `invite` | invite/open/closed |
| `BOTCHAT_REQUIRE_HTTPS` | `false` | 生产公网设为 true |
| `BOTCHAT_TRUSTED_PROXIES` | 空 | 例如 `127.0.0.1` |
| `BOTCHAT_ALLOWED_HOSTS` | `*` | 生产设为域名 |
| `BOTCHAT_CORS_ORIGINS` | 空 | 仅浏览器跨域时需要 |
| `BOTCHAT_EVENT_BUS` | `memory` | 多 Worker 改为 redis |
| `BOTCHAT_MAX_WS_CONNECTIONS_PER_USER` | 5 | 每用户连接上限 |
| `BOTCHAT_WS_IDLE_TIMEOUT_SECONDS` | 120 | 心跳超时 |
| `BOTCHAT_RATE_LIMIT_PER_MINUTE` | 120 | 全局每 IP 限流 |
| `BOTCHAT_AUTH_RATE_LIMIT_PER_MINUTE` | 10 | 登录/注册限流 |

## 六、systemd 示例

```ini
[Unit]
Description=Bot Chat Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=botchat
WorkingDirectory=/opt/botchat/server
EnvironmentFile=/opt/botchat/server/.env
Environment=BOTCHAT_DATABASE_URL=sqlite:////opt/botchat/data/botchat.db
ExecStart=/opt/botchat/server/.venv/bin/python -m uvicorn app.main:app \
  --host 127.0.0.1 --port 8765 --workers 1 --no-access-log
Restart=on-failure
RestartSec=3s
MemoryMax=400M

[Install]
WantedBy=multi-user.target
```

## 七、升级 / 回滚

1. 停服务；2. 备份数据库（`scripts/backup.sh`）；3. 替换代码；4. 启动（自动 Alembic 迁移）；
5. 验证 `/health`、`/api/setup/status`、登录与消息；6. 失败则用 `scripts/restore.sh` 回滚数据库。

迁移是增量的，启动不会删除或重建已有数据；0.1.0 数据库会自动 stamp 基线后升级（见 `MIGRATION.md`）。

## 八、健康检查与监控

- `GET /health`：`status`、`version`、`connections`；
- 容器 healthcheck 已内置；
- 建议监控：进程存活、`/health`、磁盘空间、备份成功、429 比例。

## 九、故障排查

| 现象 | 处理 |
|---|---|
| 启动报 SECRET_KEY 不安全 | 用 `openssl rand -hex 32` 生成并写入 `.env` |
| 初始化 403/409 | 令牌错误/过期/已被使用；用 `app.cli rotate-setup-token` |
| 注册 403 | 服务器为邀请制，先创建邀请码 |
| 客户端 WS 一直重连 | 检查是否用了 0.1.0 客户端（URL 传 token 已禁用）或反代未升级 WebSocket |
| 反代后所有请求 403/HTTPS 报错 | 检查 `TRUSTED_PROXIES` 是否包含反代地址、`ALLOWED_HOSTS` 是否匹配域名 |
| 消息不广播 | 检查是否误开多 Worker 却没启用 Redis 事件总线 |
| 429 太多 | 调整限流配置，确认反代传递真实 IP |
