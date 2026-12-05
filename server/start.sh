#!/usr/bin/env bash
# Bot Chat 服务端 · Linux/macOS 一键启动
# 首次运行自动创建 venv 并安装依赖（需 python3.11+ 与 python3-venv）
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] 创建虚拟环境..."
  python3 -m venv .venv
  echo "[2/3] 安装依赖..."
  .venv/bin/python -m pip install --upgrade pip -q
  # VPS 境外出站可能不通，优先使用国内镜像
  if ! .venv/bin/pip install -r requirements.txt; then
    echo "[提示] 默认源失败，改用清华镜像重试"
    .venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
  fi
fi

[ -f ".env" ] || { [ -f ".env.example" ] && cp .env.example .env; }

echo "[3/3] 启动 Bot Chat 服务端..."
echo "    http://127.0.0.1:8765   (docs: /docs)"
exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8765}"
