# Changelog

## 0.2.1（2026-12-31）

### Added

- 设备管理：`Device` 模型 + `POST /api/devices/register`、`GET /api/devices`、`POST /api/devices/{id}/activate`、`DELETE /api/devices/{id}`；首台设备自动授权、后续设备待确认；客户端「我的设备」页。
- 所有权转移：`POST /api/servers/{id}/transfer`（原 Owner 降级为普通成员）。
- 私聊（DM）：`ChannelMember` 表 + `POST /api/channels/dm`；DM 读写仅限参与者。
- 连接描述与指纹校验：客户端拉取 `GET /connect`，持久化 server_id + fingerprint，打开服务器时做 TOFU 校验。
- 客户端成员管理 UI（角色调整、踢出、转移所有权）、DM 入口。
- 客户端消息编辑/撤回（对接 `message_updated` / `message_deleted` 事件）。
- 客户端幂等发送（client_msg_id）+ 断线重连后消息补拉。

### Fixed

- 修复 `list_messages` 只校验服务器成员、未校验 DM 参与者，导致任意成员可读私聊的漏洞。
- 服务端测试 Windows 编码兼容（test_migrations subprocess encoding、alembic.ini）。
- `live_integration_test` 重写为 0.2.0 协议（初始化 → 单实例 → 邀请注册 → WS）。

## 0.2.0（2026-12-12）

### Architecture (2026-12 decisions)
- 独立实例架构：一个实例 = 一套账号 + 一个服务器；新增 `BOTCHAT_SINGLE_SERVER_MODE`（默认 true）。
- 单实例模式下禁止创建第二个服务器（409）、禁止删除唯一服务器（409）。
- 客户端保留多实例连接；多 Server 切换仅在旧 `multi-server-legacy` 库显示。
- E2EE 方向确定（账号身份/加密身份分离、客户端密钥、单聊优先），**仅设计未实现**。
- Android 新 applicationId `com.botchat.bot_chat.v2`；release 签名从 `key.properties` 注入。
- 新增 `ARCHITECTURE.md`、`E2EE_DESIGN.md`、`VERIFICATION.md`；docs 更新。

### Added

- 一次性初始化令牌与 `POST /api/setup/owner`；并发只允许一个 Owner；`app.cli rotate-setup-token` /
  `reset-owner` 本地恢复命令。
- 默认邀请制注册（`BOTCHAT_REGISTRATION_MODE=invite/open/closed`），注册时原子消耗邀请码。
- 统一消息服务 `app/services/messages.py`；REST/WS/Bot 共用写入与广播；消息编辑接口。
- 消息编辑/删除事件（`message_updated` / `message_deleted`）。
- WebSocket 一次性 ticket（`POST /api/ws/ticket`，60 秒、单次、绑定用户+频道）与数据库防重放表。
- 成员管理：角色调整、账号停用、踢出；停用/撤销会断开 WebSocket。
- `POST /api/auth/logout-all`、`POST /api/auth/password`（`token_version` 撤销）。
- 全局/登录/注册/消息限流；WS 连接数限制与空闲超时。
- 安全中间件：请求 ID、访问日志（不含 query/凭据）、HTTPS 强制、受信代理、安全响应头。
- Alembic 迁移（`0001` 基线、`0002` 0.2.0 schema），启动自动迁移，兼容 0.1.0 数据库。
- 一致性备份/恢复脚本、`scripts/scan_secrets.py`、`scripts/verify_apk.py`、CI 工作流。
- 文档：SECURITY / DEPLOYMENT / PROTOCOL / MIGRATION / BACKUP_RESTORE / THREAT_MODEL /
  MEDIA_PROTOCOL / ANDROID_SIGNING_MIGRATION。

### Changed

- 生产环境默认拒绝默认/过短/占位 `SECRET_KEY`；`WORKERS>1` 时强制 Redis 事件总线。
- WebSocket 认证不再接受 URL 中的长期 JWT；旧客户端实时连接失效。
- 分页锚点必须属于当前频道；无效锚点 400。
- SQLite 开启 WAL/foreign_keys/busy_timeout，文件权限收紧为 0600。
- Docker 端口默认只绑定 `127.0.0.1`；容器未设置 SECRET 时拒绝启动。
- 客户端注册页增加邀请码；拒绝公网明文 HTTP；WebSocket 继续使用 Header。

### Security

- Android 0.1.0 完整包中的 JKS 与密码按已泄露处理；新增签名迁移文档、APK 盘点工具、
  发布前 secret scan。
- 明确 0.2.0 仍无 E2EE；HTTPS 不等同 E2EE。
- 日志脱敏、错误信息收敛、CORS 默认关闭、Host/代理头白名单。

### Fixed

- REST 发送消息不广播（0.1.0 遗留）；REST/WS 消息语义不一致。
- 邀请码并发超用；跨频道分页锚点越权探测。
- WS 用户停用/踢出后仍可保持连接；token 无法撤销。

### Compatibility / Breaking

- 旧客户端（0.1.0 APK）无法使用 WS（URL token 被拒），注册页没有邀请码；需升级客户端。
- 首次注册不再自动成为 Owner；必须先完成初始化。
- 0.2.0 客户端源码已更新，但本环境没有 Flutter SDK，**未构建/未真机验证**。

### Verified in this environment

- `server/` pytest：44 项全部通过（初始化、认证、授权、消息、WS、迁移、安全配置）。
- `scripts/test_server.py`：29 项端到端通过（真实 HTTP + WebSocket）。
- `scripts/test_multiworker.py`：Redis 7.0.15 + 两个 uvicorn Worker，跨 Worker 双向广播通过，
  消息只落库一次。
- APK 盘点：证书指纹 `1A74...496E` 与清单一致；但实测仅 v1 签名、文件摘要与清单不一致。

### Not verified

- Flutter 客户端构建、`flutter analyze`、真机安装/登录/WS。本机为 `aarch64`，官方 Flutter Linux SDK 仅 x86_64，`dart` 报 `Exec format error`；Termux 侧无 Flutter。需在 x86_64 主机/CI 执行。
- Android 签名迁移与覆盖升级（无设备/无新密钥）。
- 生产 Caddy/Nginx + 真实域名 HTTPS 压测。
- PostgreSQL、多机部署、全局限流、浏览器 Web 客户端。
