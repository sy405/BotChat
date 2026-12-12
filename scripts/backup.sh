#!/usr/bin/env bash
# Bot Chat 一致性备份：SQLite 在线备份 + 完整性校验 + 权限收紧 + 保留策略
# 用法: BOTCHAT_DB=/data/botchat.db ./scripts/backup.sh [备份目录]
set -euo pipefail

DB="${BOTCHAT_DB:-/data/botchat.db}"
DEST="${1:-./backups}"
KEEP="${BACKUP_KEEP:-7}"

if [ ! -f "$DB" ]; then
  echo "[错误] 数据库不存在：$DB" >&2
  exit 1
fi

umask 077
mkdir -p "$DEST"
chmod 700 "$DEST"
TS=$(date +%Y%m%d-%H%M%S)
OUT="$DEST/botchat-$TS.db"

# SQLite 在线备份 API，避免直接 cp 正在写入的库
python3 - "$DB" "$OUT" <<'PY'
import sqlite3, sys
src, dst = sys.argv[1], sys.argv[2]
source = sqlite3.connect(src)
target = sqlite3.connect(dst)
with target:
    source.backup(target)
target.execute("PRAGMA journal_mode=DELETE")
target.close()
source.close()
print("backup_ok", dst)
PY

chmod 600 "$OUT"
python3 - "$OUT" <<'PY'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
result = con.execute("PRAGMA integrity_check").fetchone()[0]
con.close()
if result != "ok":
    print("[错误] 备份完整性校验失败：" + result, file=sys.stderr)
    sys.exit(1)
print("integrity_ok")
PY

sha256sum "$OUT" > "$OUT.sha256"
chmod 600 "$OUT.sha256"

# 保留最近 KEEP 份（仅匹配本脚本生成的文件）
ls -1t "$DEST"/botchat-*.db 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do
  rm -f "$old" "$old.sha256"
done

echo "备份完成：$OUT"
echo "校验值：$(cat "$OUT.sha256")"
echo "注意：备份包含消息明文与账号哈希，必须与业务数据库同等保护；"
echo "      需要带出机房时请先用 GPG/age 等工具加密，并把密钥与备份分开保存。"