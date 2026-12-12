#!/usr/bin/env bash
# Bot Chat 服务端 · Docker 部署（0.2.0）
# 用法: chmod +x deploy.sh && ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
  echo "[错误] 未安装 Docker。先执行：curl -fsSL https://get.docker.com | sh"
  exit 1
fi
if docker compose version >/dev/null 2>&1; then
  DC="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  DC="docker-compose"
else
  echo "[错误] 找不到 docker compose 插件"
  exit 1
fi

mkdir -p data
chmod 700 data

if [ ! -f .env ]; then
  SECRET=$(openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  cat > .env <<EOF
BOTCHAT_SECRET_KEY=$SECRET
BOTCHAT_REGISTRATION_MODE=invite
BOTCHAT_DEBUG=false
BOTCHAT_REQUIRE_HTTPS=false
BOTCHAT_TRUSTED_PROXIES=
EOF
  chmod 600 .env
  echo "[1/3] 已生成 .env（随机 SECRET_KEY，请妥善备份）"
else
  echo "[1/3] 复用已有 .env"
fi

echo "[2/3] 构建镜像并启动容器（端口只绑定 127.0.0.1:8765）..."
$DC up -d --build

echo "[3/3] 等待服务就绪..."
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8765/health >/dev/null 2>&1; then
    echo
    echo "健康检查: $(curl -s http://127.0.0.1:8765/health)"
    echo
    echo "✅ 容器已启动"
    echo "   初始化令牌文件: $(pwd)/data/.setup-token（权限 600，不要发到聊天/日志）"
    echo "   创建管理员示例（在本机执行）："
    cat <<'EXAMPLE'
     TOKEN=$(cat data/.setup-token)
     curl -s -X POST http://127.0.0.1:8765/api/setup/owner \
       -H "Content-Type: application/json" \
       -d "{\"token\":\"$TOKEN\",\"username\":\"admin\",\"password\":\"<强密码>\"}"
EXAMPLE
    echo
    echo "   公网访问必须走 HTTPS/WSS 反代；不要直接把 8765 暴露到公网。"
    echo "   反代示例见 docs/deploy/Caddyfile；设置 BOTCHAT_REQUIRE_HTTPS=true。"
    echo "   查看日志: $DC logs -f"
    exit 0
  fi
  sleep 2
done
echo "[错误] 60 秒内未就绪，查看日志：$DC logs -f"
exit 1