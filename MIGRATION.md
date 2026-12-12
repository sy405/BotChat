# Bot Chat 迁移说明（0.1.0 → 0.2.0）

## 1. 数据库迁移

- 使用 Alembic；启动时自动执行 `upgrade head`，不会删除/重建已有表；
- 0.1.0 数据库（有业务表、无 `alembic_version`）会被自动 `stamp 0001` 再升级；
- 0.2.0 新增：`users.token_version`、`members.member_code`（若缺失）、
  `messages.client_msg_id` 与幂等唯一索引、`app_state`、`ws_ticket_uses`；
- 迁移脚本按需检查列/索引，重复执行安全（已通过测试 `tests/test_migrations.py` 验证：
  空库、0.1.0 数据保留升级、重复执行）。

### 升级步骤

```bash
# 1. 停止服务
systemctl stop botchat

# 2. 一致性备份
cd server
BOTCHAT_DB=/opt/botchat/data/botchat.db ../scripts/backup.sh /backup/botchat

# 3. 替换代码与依赖
.venv/bin/python -m pip install -r requirements.txt

# 4. 启动（自动迁移）
./start.sh

# 5. 验证
curl -s http://127.0.0.1:8765/health
curl -s http://127.0.0.1:8765/api/setup/status
```

回滚：停服务 → `scripts/restore.sh <备份> <数据库>` → 回退代码 → 启动。

## 2. 配置迁移

新增/变更：

| 变量 | 变化 |
|---|---|
| `BOTCHAT_SECRET_KEY` | 默认/短/占位值在生产会拒绝启动 |
| `BOTCHAT_REGISTRATION_MODE` | 新增，默认 `invite` |
| `BOTCHAT_REQUIRE_HTTPS` / `TRUSTED_PROXIES` / `CORS_ORIGINS` / `ALLOWED_HOSTS` | 新增 |
| `BOTCHAT_SETUP_TOKEN_FILE` / `INSTANCE_FILE` | 新增，Docker 建议放 `/data` |
| `BOTCHAT_EVENT_BUS` / `REDIS_URL` / `WORKERS` | 新增，多 Worker 必须 redis |

旧的 `.env` 可以被读取（多余变量忽略），但必须补 `SECRET_KEY` 并确认注册模式。

## 3. 客户端迁移

### 破坏性变更

1. **注册需要邀请码**：旧客户端注册页没有邀请码输入框，注册会收到 403；
2. **WebSocket 不再接受 URL 中的长期 JWT**：旧客户端实时连接会 4401；
3. 首个注册用户不再自动成为 Owner，必须先由服务器主机初始化。

### 新客户端

- `client/lib/screens/login_screen.dart` 增加“邀请码”输入框；
- `ApiClient.register` 发送 `invite_code`；
- `AppState.addServer` 拒绝公网明文 `http://`（可用 `--dart-define=BOTCHAT_ALLOW_INSECURE_HTTP=true` 覆盖）；
- WebSocket 继续使用 `Authorization` Header。

> 注意：本环境没有 Flutter SDK，客户端改动**未编译、未真机验证**；发布前必须跑
> `flutter analyze` / `flutter build apk` 并做真机登录、邀请码注册、WS 收发测试。

旧客户端用户：升级 APK；聊天记录在服务端不会丢失，重新登录即可。

### Android 签名

0.1.0 的签名密钥及密码已随包泄露，升级/重签方案见 `ANDROID_SIGNING_MIGRATION.md`。
不要直接用新密钥覆盖旧包发布。

## 4. API 兼容性

- 保留所有 0.1.0 REST 路径与字段；新增字段为可选；
- 新增错误场景：服务器未初始化 409、注册无邀请码 403、分页锚点无效 400；
- 旧客户端不受影响的部分：登录、服务器/频道/消息 REST、Bot 账号、健康检查。

## 5. 回滚策略

- 代码回滚：`git revert` 到 0.1.0 对应提交；
- 数据库回滚：恢复升级前备份（迁移是增量的，降级不自动执行以保护数据）；
- 客户端回滚：旧 APK 仍可连接旧服务端；不要回滚到含泄露密钥的分发包；
- 若已切换 `REQUIRE_HTTPS`，回滚时同步回退反代配置。
