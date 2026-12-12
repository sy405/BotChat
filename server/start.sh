#!/usr/bin/env bash
# Bot Chat 服务端 · 本地/Linux 一键启动（0.2.0）
# 首次运行自动创建 venv、安装依赖、生成随机 SECRET_KEY（持久化到 .env）
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] 创建虚拟环境..."
  "$PY" -m venv .venv
  echo "[2/3] 安装依赖..."
  .venv/bin/python -m pip install --upgrade pip -q
  if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "[提示] 默认源失败，改用清华镜像重试"
    .venv/bin/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
  fi
fi

if [ ! -f ".env" ]; then
  cp .env.example .env
  SECRET=$(openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  python3 - "$SECRET" <<'PY'
import pathlib, sys
p = pathlib.Path('.env')
text = p.read_text(encoding='utf-8')
p.write_text(text.replace('CHANGE-ME-IN-PRODUCTION-USE-A-RANDOM-64-CHAR-STRING', sys.argv[1]), encoding='utf-8')
PY
  chmod 600 .env
  echo "已生成 .env（含随机 SECRET_KEY），后续重启会复用，不会导致全员掉线"
fi

# 安全默认：仅监听本机，公网/局域网需要反代或显式设置 BOTCHAT_HOST
HOST="${BOTCHAT_HOST:-127.0.0.1}"
PORT="${PORT:-8765}"

echo "[3/3] 启动 Bot Chat 服务端..."
echo "    本机健康检查: http://127.0.0.1:$PORT/health"
echo "    首次启动后，初始化令牌写入 .setup-token；用 POST /api/setup/owner 创建管理员"
echo "    公网部署请使用 Caddy/Nginx HTTPS 反代，并设置 BOTCHAT_REQUIRE_HTTPS=true"
exec .venv/bin/python -m uvicorn app.main:app \
  --host "$HOST" --port "$PORT" --workers 1 --no-access-log