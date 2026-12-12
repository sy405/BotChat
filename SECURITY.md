# Bot Chat 安全说明（0.2.0）

## 支持版本

| 版本 | 状态 |
|---|---|
| 0.2.x | 接收安全报告 |
| 0.1.0 | 仅历史参考；签名密钥已泄露，不要再分发 |

## 信任边界与设计原则

- Bot Chat 是**自托管**系统：服务端由用户自己部署，不同服务器相互独立，没有官方中心服务器。
- HTTPS 只保护传输；**0.2.0 没有端到端加密（E2EE）**，服务器数据库中的消息是明文。
- 服务器管理员/主机被攻陷时，可以读取消息明文、修改服务器行为。这是当前版本的已知边界。
- 认证使用 JWT（HS256，7 天）与 Argon2 密码哈希；JWT 秘密只保存在服务端。
- Bot 账号是普通账号（`account_type=bot`），没有绕过权限或读取私密消息的特权。

## 0.2.0 已实施的控制

| 领域 | 控制 |
|---|---|
| 初始化 | 一次性初始化令牌；原子消费；并发只有一个请求能创建 Owner；本地 CLI 恢复 |
| 注册 | 默认邀请制；邀请码原子消耗，不能超过 `max_uses`；可配置 open/closed |
| 认证 | 生产拒绝默认/过短/占位 JWT 密钥；`token_version` 支持注销全部令牌；改密撤销旧令牌 |
| WebSocket | 只接受 Header 或一次性 ticket；长期 JWT 不允许放 URL；每次发消息复核账号与成员关系 |
| 消息 | REST/WS/Bot 统一 Message Service；先落库后广播；唯一幂等键；编辑/撤回事件 |
| 授权 | 消息锚点必须属于当前频道；频道/服务器/成员接口校验归属；管理员与 Owner 权限分层 |
| 传输 | 可配置 `REQUIRE_HTTPS`；只信任白名单代理的 `X-Forwarded-*`；CORS 默认不下发 |
| 输入/输出 | 消息长度与空内容校验；统一 422/403 错误；日志脱敏过滤器 |
| 限流 | 全局 IP、登录/注册、消息发送、WS 连接数与空闲超时 |
| 数据 | Alembic 迁移；SQLite 文件权限 0600；一致性备份与恢复脚本 |
| 发布 | 构建前 secret scan；APK 签名盘点工具；签名迁移专项文档 |

## 已知风险（未完全解决）

1. **Android 发布密钥泄露**：0.1.0 完整包同时包含 `.jks` 与密码。处置与迁移方案见
   `ANDROID_SIGNING_MIGRATION.md`。在完成新发布身份/真机验证前，不要宣称旧包安全。
2. **交付 APK 与校验清单不一致**：实测仅 v1 签名、文件摘要不同（证书指纹一致）。
   见 `ANDROID_SIGNING_MIGRATION.md` 第 1 节。
3. **无 E2EE**：见 `THREAT_MODEL.md`。不要把 HTTPS 或“数据库加密”宣传为 E2EE。
4. **消息明文存储**：数据库/备份泄露即内容泄露；备份必须加密并限制访问。
5. **SQLite + 单 Worker 默认**：多 Worker 需要 Redis 事件总线；跨 Worker 广播已用两进程实测，
   但不等于高可用。
6. **客户端 token 存在 SharedPreferences**：移动端安全存储/密钥管理属于后续工作；
   客户端源码已更新但本环境没有 Flutter 构建验证。
7. **旧客户端兼容**：0.1.0 客户端用 URL query 传 JWT，0.2.0 服务端会拒绝其 WebSocket 连接；
   旧客户端注册也没有邀请码输入框。升级说明见 `MIGRATION.md`。
8. **限流是单进程内存实现**：多 Worker 模式下每个 Worker 独立计数；需要全局限流时用 Redis 实现。

## 部署安全清单

- [ ] `BOTCHAT_SECRET_KEY` 为 `openssl rand -hex 32` 生成的随机值，稳定保存；
- [ ] 公网只开放 80/443，8765 仅监听 127.0.0.1 或内网；
- [ ] 反代设置 `BOTCHAT_REQUIRE_HTTPS=true`、`BOTCHAT_TRUSTED_PROXIES=127.0.0.1`、
      `BOTCHAT_ALLOWED_HOSTS=<你的域名>`；
- [ ] 数据库与备份权限 0600/0700，备份加密且与密钥分开保存；
- [ ] 日志目录限制访问并轮转，不记录 Authorization/密码/消息正文；
- [ ] 启动后立即用初始化令牌创建 Owner，并确认 `.setup-token` 已删除；
- [ ] 注册模式按需求设置（默认 invite）；
- [ ] 发布包运行 `python scripts/scan_secrets.py .` 且无高危项；
- [ ] 核对 APK 证书 SHA-256 与发布记录一致（不要只看 Subject）。

## 漏洞报告

- 不要在公开 issue 中贴出私钥、密码、真实 token、用户数据或可被直接利用的细节；
- 报告请包含：受影响版本、复现步骤、影响范围、建议修复；必要时先私下联系维护者；
- 维护者确认前不要公开利用代码；
- 本项目不提供漏洞奖励承诺。

## 密钥/秘密泄露处置

1. 立刻停止分发受影响包，记录暴露范围（仓库、Release、网盘、CI、聊天记录）；
2. 轮换 JWT 密钥（会让全部会话失效）、数据库与备份凭据；
3. Android 签名密钥按 `ANDROID_SIGNING_MIGRATION.md` 处理（不能只删文件）；
4. 用 `scripts/scan_secrets.py` 扫描当前树与构建产物；
5. 发布安全公告，说明受影响版本、证书指纹、用户需要做什么。

## 安全测试

```bash
cd server
python -m pytest -q                 # 44 项：初始化/认证/授权/消息/WS/迁移/限流
cd ..
python scripts/scan_secrets.py .
python scripts/verify_apk.py <apk> --expected-cert <sha256>
```

真实链路验收：`scripts/test_server.py`（29 项）与 `scripts/test_multiworker.py`（Redis 双 Worker）。

## 不做承诺

本项目不承诺：抵御已攻陷终端、隐藏消息元数据、抵抗服务器管理员、
提供经过独立审计的密码学协议。E2EE 与媒体加密在完成独立评审前都只是设计。
