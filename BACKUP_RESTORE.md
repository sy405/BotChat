# 备份与恢复（0.2.0）

## 备份范围

| 项 | 路径（默认） | 是否包含秘密 |
|---|---|---|
| SQLite 数据库 | `server/botchat.db` 或 `/data/botchat.db` | 消息明文、账号哈希、邀请码 |
| 配置文件 | `server/.env` | **包含 JWT 密钥** |
| 实例标识 | `server/.instance.json` 或 `/data/.instance.json` | 非秘密，用于服务器身份稳定 |
| 初始化令牌 | `server/.setup-token` | 仅初始化前存在；初始化后不应备份/保留 |

不建议把 `.env` 与数据库备份放在同一份未加密压缩包里。至少分开保存，并限制访问。

## 一致性备份

不要直接 `cp` 正在写入的 SQLite 文件。使用脚本（内部调用 SQLite 在线 backup API）：

```bash
BOTCHAT_DB=/opt/botchat/data/botchat.db scripts/backup.sh /backup/botchat
# 或：scripts/backup.sh 指定目录（数据库路径从 BOTCHAT_DB 读取）
```

脚本行为：

1. `sqlite3`/Python backup API 生成一致性副本；
2. `chmod 600`；
3. `PRAGMA integrity_check` 校验；
4. 生成 `.sha256`；
5. 默认保留最近 7 份（`BACKUP_KEEP` 可改）。

## 恢复

```bash
systemctl stop botchat
scripts/restore.sh /backup/botchat/botchat-20261212-030000.db /opt/botchat/data/botchat.db
systemctl start botchat
curl -s http://127.0.0.1:8765/health
```

恢复脚本会：校验备份完整性 → 把当前库另存为 `*.before-restore-*` → 覆盖 → 收紧权限。

## 恢复演练（最低要求）

1. 在非生产目录恢复一份备份到临时文件；
2. 打开并执行 `PRAGMA integrity_check`；
3. 抽查用户数、消息数、最新消息时间；
4. 用临时服务端口启动并登录一个测试账号；
5. 记录演练时间与结果。

自动化验证可运行（需要 sqlite3 模块）：

```bash
python - <<'PY'
import sqlite3
con = sqlite3.connect('/path/to/backup.db')
print(con.execute('PRAGMA integrity_check').fetchone()[0])
print(con.execute('select count(*) from messages').fetchone()[0])
PY
```

> 本仓库的备份脚本已在测试环境执行并通过 integrity_check；**未在真实生产数据上演练**。

## 加密与保留

- 备份包含消息明文；带出机房前请用 `age`/GPG 加密，密钥与备份分开保存；
- 备份目录权限 0700、文件 0600；
- 按合规要求设置保留期（脚本默认 7 份，不是法律建议）；
- 删除消息不等于备份中的旧副本立即消失；需要覆盖历史备份时按保留策略轮转。

## 未来 E2EE

启用 E2EE 后，数据库备份只应包含密文与必要元数据；客户端私钥不能进入服务器备份。
