#!/usr/bin/env bash
# Bot Chat 服务端 · Docker 一键部署
# 用法: chmod +x deploy.sh && ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"

# ---------- 0. 检查 Docker ----------
if ! command -v docker >/dev/null 2>&1; then
  echo "[错误] 未安装 Docker。先执行："
  echo "  curl -fsSL https://get.docker.com | sh"
  echo "（国内可用：curl -fsSL https://get.docker.com | sh -s -- --mirror Aliyun）"
  exit 1
fi

# 兼容 docker compose (v2) 和 docker-compose (v1)
if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
else
  echo "[错误] 找不到 docker compose 插件"
  exit 1
fi

# ---------- 1. 生成 .env ----------
if [ ! -f .env ]; then
  if command -v openssl >/dev/null 2>&1; then
    SECRET=$(openssl rand -hex 32)
  else
    SECRET=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  fi
  echo "BOTCHAT_SECRET_KEY=$SECRET" > .env
  chmod 600 .env
  echo "[1/3] 已生成 .env（含随机 SECRET_KEY）"
else
  echo "[1/3] 复用已有 .env"
fi

mkdir -p data

# ---------- 2. 构建并启动 ----------
echo "[2/3] 构建镜像并启动容器..."
$DC up -d --build

# ---------- 3. 等待就绪 ----------
echo "[3/3] 等待服务就绪..."
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8765/health >/dev/null 2>&1; then
    echo
    echo "健康检查: $(curl -s http://127.0.0.1:8765/health)"
    IP=$(hostname -I 2>/dev/null | awk '{print $1}') || IP=""
    echo
    echo "✅ 部署完成"
    echo "   本机:   http://127.0.0.1:8765"
    echo "   局域网: http://${IP:-<本机IP>}:8765"
    echo "   文档:   http://127.0.0.1:8765/docs"
    echo
    echo "   公网访问需放行 8765："
    echo "     云服务器 → 控制台安全组"
    echo "     本机 ufw → sudo ufw allow 8765/tcp"
    echo
    echo "   查看日志: $DC logs -f"
    exit 0
  fi
  sleep 2
done

echo "[错误] 60 秒内未就绪，查看日志：$DC logs -f"
exit 1
