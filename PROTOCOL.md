# Bot Chat 协议说明（0.2.0）

协议版本：`/connect` 返回 `version: "2"`。客户端应把未知字段视为可选，服务端对未知字段
尽量忽略（Pydantic 默认），但破坏性变更会提升版本号。

## 1. 通用约定

- 传输：REST 使用 HTTP/1.1（生产为 HTTPS），实时消息使用 WebSocket（WSS）。
- 认证：`Authorization: Bearer <JWT>`；JWT 有效期 7 天，含 `typ=access`、`ver=token_version`。
- 错误：统一 `{"detail": "..."}`；400/401/403/404/409/410/422/429/500。
- 限流：429 带 `Retry-After: 60`。
- 所有 ID 为 32 位十六进制字符串；UUID 不代表授权，每个资源仍校验归属。

## 2. 初始化（只允许一次）

### GET /api/setup/status

```json
{"initialized": false, "registration_mode": "invite"}
```

### POST /api/setup/owner

```json
{"token": "<一次性初始化令牌>", "username": "admin", "password": "<强密码>",
 "email": null, "display_name": "Admin", "server_name": null}
```

- 令牌来自服务器主机 `server/.setup-token`（0600），只存哈希、一次性、默认 30 分钟有效；
- 成功返回 `{access_token, token_type, user}`，同时删除令牌文件；
- 并发初始化只有 1 个成功，其余 409；令牌错误/过期 403；重复初始化 409。

## 3. 认证

| 接口 | 说明 |
|---|---|
| POST /api/auth/register | 默认必须带 `invite_code`；成功后自动加入邀请码所属服务器 |
| POST /api/auth/login | 用户名/密码；错误 401；账号停用 403 |
| GET /api/auth/me | 当前用户 |
| PATCH /api/auth/me | 修改 `display_name` / `avatar_url` |
| POST /api/auth/logout-all | `token_version += 1`，所有旧 JWT 立即失效，并断开 WS |
| POST /api/auth/password | `{old_password, new_password}`；成功后旧 token 失效，返回新 token |

注册请求体：

```json
{"username": "alice", "password": "<强密码>", "email": null,
 "display_name": null, "invite_code": "<邀请码>"}
```

服务器模式：`invite`（默认）/`open`（无邀请码也可注册，不推荐公网）/`closed`。

## 4. 服务器、频道、成员

```
GET    /api/servers
POST   /api/servers                          {name, description}
GET    /api/servers/{id}
GET    /api/servers/{id}/channels
GET    /api/servers/{id}/members?q=
DELETE /api/servers/{id}                     仅 owner

POST   /api/channels/server/{server_id}      admin+
GET    /api/channels/{channel_id}            成员
DELETE /api/channels/{channel_id}            admin+

PATCH  /api/servers/{server_id}/members/{user_id}
DELETE /api/servers/{server_id}/members/{user_id}
```

成员修改规则：

- 角色只能是 `admin`/`member`；不能通过接口转移 owner；
- 只有 owner 能设置/取消 admin、停用账号；
- 不能修改/停用自己的 owner，不能移除最后一个 owner；
- 管理员可以踢出普通成员；只有 owner 能踢出管理员；
- 停用账号会 `token_version += 1` 并断开该用户所有 WS 连接。

## 5. 消息

### 列表

```
GET /api/messages/channel/{channel_id}?limit=50&before=<message_id>
```

- `before` 锚点必须属于当前频道且未删除，否则 400；
- 游标为 `(created_at, id)` 复合排序，同秒消息不会丢；
- 返回按时间升序的数组，消息对象：

```json
{"id": "...", "channel_id": "...", "author_id": "...",
 "content": "...", "author_code": "C-XXXXXX", "created_at": "...",
 "edited_at": null}
```

### 发送

```json
POST /api/messages/channel/{channel_id}
{"content": "hello", "client_msg_id": "可选幂等键"}
```

- 先落库后广播；REST 发送也会推给所有在线 WS 客户端；
- 同一 `(channel, author, client_msg_id)` 重复提交返回已有消息；
- 空内容/超长返回 422；非成员 403。

### 编辑 / 撤回

```
PATCH  /api/messages/{id}   {"content": "new"}   仅作者
DELETE /api/messages/{id}                        作者或 admin+（软删除）
```

编辑/删除都会广播 `message_updated` / `message_deleted`。

## 6. WebSocket

### 连接

```
ws(s)://host/ws/channel/{channel_id}
```

认证二选一：

1. `Authorization: Bearer <JWT>` 请求头；
2. 先 `POST /api/ws/ticket {"channel_id": "..."}`，再用 `?ticket=<一次性 ticket>`。

**不接受** `?token=<长期 JWT>`。Ticket 60 秒有效、单次使用、绑定用户与频道。

### 连接检查

连接时与每条消息发送前都会检查：用户存在、`is_active`、token 版本、频道存在、成员关系。

### 事件

| 方向 | type | 字段 |
|---|---|---|
| 服务端→客户端 | `ready` | `{channel_id, online}` |
| 服务端→客户端 | `message` | `{id, channel_id, author_id, author_name, author_code, content, client_msg_id, created_at}` |
| 服务端→客户端 | `message_updated` | `{id, channel_id, content, edited_at}` |
| 服务端→客户端 | `message_deleted` | `{id, channel_id}` |
| 服务端→客户端 | `pong` | `{}` |
| 服务端→客户端 | `error` | `{detail}` |
| 客户端→服务端 | `ping` | `{}` |
| 客户端→服务端 | `message` | `{content, client_msg_id?}` |

发送者也会收到自己消息的 `message` 事件（统一回显）；客户端应按 `id` 去重。

### 关闭码

| code | 含义 |
|---|---|
| 4401 | 未认证/用户停用/token 已撤销/ticket 无效或已用 |
| 4403 | 不是频道所属服务器成员 |
| 4404 | 频道不存在 |
| 4408 | 心跳超时（默认 120 秒无数据） |
| 4429 | 单用户连接数超限（默认 5） |

客户端行为：收到 4401/4403 应停止自动重连并提示重新登录/无权限；网络错误才指数退避重连。

## 7. 兼容性矩阵

| 客户端 → 服务端 | 结果 |
|---|---|
| 0.2.0 → 0.2.0 | 支持（客户端源码已更新，未做 Flutter 构建验证） |
| 0.1.0 → 0.2.0 | 登录/REST 消息可用；**注册需邀请码**（旧 UI 无输入框）；**WS 因 URL 传 token 被拒**，实时功能不可用 |
| 0.2.0 → 0.1.0 | 登录/消息可用；`/api/setup/status` 404；WS 用 Header 旧服务端已支持；邀请码字段被忽略 |
| 0.1.0 → 0.1.0 | 原行为 |

## 8. 错误示例

```json
401 {"detail": "令牌无效或已过期"}
401 {"detail": "令牌已撤销，请重新登录"}
403 {"detail": "你不是该服务器的成员"}
403 {"detail": "注册需要邀请码"}
409 {"detail": "服务器尚未初始化：请使用初始化令牌创建管理员账号"}
410 {"detail": "邀请码已用尽"}
422 {"detail": "消息内容不能为空"}
429 {"detail": "请求过于频繁，请稍后再试"}
```
