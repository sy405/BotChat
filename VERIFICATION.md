# 验证矩阵（0.2.0）

> 原则：代码存在 ≠ 已验证。每一行都必须有真实执行证据或明确标记未验证。

## 服务端

| 项目 | 状态 | 证据 |
|---|---|---|
| 初始化/重复初始化/并发 | 已实现，自动化通过 | `server/tests/test_setup.py` |
| 注册邀请制/邀请码并发 | 已实现，自动化通过 | `test_auth.py`、`test_invites_concurrent.py` |
| 令牌撤销/停用/踢出 | 已实现，自动化通过 | `test_auth.py`、`test_authz.py` |
| 消息统一链路/幂等/分页锚点 | 已实现，自动化通过 | `test_messages.py` |
| WebSocket Header/ticket/限制 | 已实现，自动化通过 | `test_ws.py` |
| 单实例架构约束 | 已实现，自动化通过 | `test_single_instance.py` |
| Alembic 迁移/0.1.0 升级 | 已实现，自动化通过 | `test_migrations.py` |
| 全局/认证/消息限流、HTTPS/日志 | 已实现，自动化通过 | `test_security.py` |
| 完整回归 | 通过 | `pytest`：44+ 项 |
| 真实 HTTP+WS 端到端 | 通过 | `scripts/test_server.py`：29/29 |
| Redis 双 Worker 跨进程广播 | 通过 | `scripts/test_multiworker.py`：3/3（Redis 7.0.15） |
| 生产 HTTPS 反代实测 | **未验证** | 无真实域名/反代环境 |
| PostgreSQL / 多机 | **未实现/未验证** | 仅 SQLite Lite + Redis 方案 |
| 全局限流跨 Worker | **未实现** | 单进程内存限流 |

## Android / 签名

| 项目 | 状态 | 说明 |
|---|---|---|
| 旧 APK 签名盘点 | 已完成 | 仅 v1、SHA 与清单不一致（见签名文档） |
| 新 applicationId | 代码已改 | `com.botchat.bot_chat.v2`，未构建 |
| 新生产密钥 | **未生成** | 由维护者生成并离线备份 |
| Android 构建 | **未验证** | 本环境缺 Java/Android SDK（见下方 Flutter 状态） |
| 真机安装/升级/WS | **未验证** | 无 Android 设备 |
| 签名证书指纹核对 | 未验证 | 需新 APK 生成后执行 |

## 客户端

| 项目 | 状态 | 说明 |
|---|---|---|
| 邀请码注册 UI | 代码已改 | 未编译 |
| 公网明文拒绝 | 代码已改 | 未编译/未真机 |
| `flutter analyze` | **阻塞（环境）** | 主机 `aarch64`；官方 Flutter Linux SDK 为 x86_64，运行报 `Exec format error`；Termux 未安装 Flutter |
| Android 构建 | **阻塞（环境）** | 同上，且无 Android SDK/NDK；需 x86_64 主机或 CI |
| Linux 构建 | **阻塞（环境）** | clang/cmake/ninja/GTK/JDK 已安装，但 Flutter SDK 在该 ARM64 主机不可执行 |
| Windows 构建 | 非本次硬性 | 不承诺 |

## 安全 / 发布

| 项目 | 状态 |
|---|---|
| Secret scan | 通过（当前树） |
| 发布包不含 `.jks`/密码 | 已清理文档，构建流程待 CI 接入 |
| E2EE | **仅设计**，未实现 |
| 媒体附件 | **仅设计**，未实现 |
| 备份脚本 | 本地执行通过，未生产演练 |

## 发布门槛（未满足项不得发布）

- [ ] `flutter analyze` 无错误；
- [ ] Android 构建成功并通过 `apksigner verify`；
- [ ] 真机：全新安装、登录、邀请码注册、WS 收发、断线重连；
- [ ] 旧版并存安装与迁移说明已发布；
- [ ] 生产 HTTPS/WSS 反代实测；
- [ ] 备份恢复演练；
- [ ] E2EE 明确标注未实现。
