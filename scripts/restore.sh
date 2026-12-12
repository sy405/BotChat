#!/usr/bin/env bash
# 从备份恢复（会覆盖目标数据库；请先停止服务并备份当前库）
# 用法: ./scripts/restore.sh <backup.db> <target.db>
set -euo pipefail

BACKUP="${1:?用法: restore.sh <backup.db> <target.db>}"
TARGET="${2:?用法: restore.sh <backup.db> <target.db>}"

[ -f "$BACKUP" ] || { echo "[错误] 备份不存在：$BACKUP" >&2; exit 1; }

python3 - "$BACKUP" <<'PY'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
result = con.execute("PRAGMA integrity_check").fetchone()[0]
con.close()
if result != "ok":
    print("[错误] 备份完整性校验失败：" + result, file=sys.stderr)
    sys.exit(1)
print("备份完整性 OK")
PY

if [ -f "$TARGET" ]; then
  SIDECAR="$TARGET.before-restore-$(date +%Y%m%d-%H%M%S)"
  cp -p "$TARGET" "$SIDECAR"
  echo "已保留当前库副本：$SIDECAR"
fi

python3 - "$BACKUP" "$TARGET" <<'PY'
import sqlite3, sys
src, dst = sys.argv[1], sys.argv[2]
source = sqlite3.connect(src)
target = sqlite3.connect(dst)
with target:
    source.backup(target)
target.close()
source.close()
print("restore_ok", dst)
PY
chmod 600 "$TARGET"
echo "恢复完成。请执行：cd server && python -m app.cli status"