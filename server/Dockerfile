# Bot Chat 服务端 · Docker 镜像（0.2.0）
# 构建：docker build -t botchat/server:0.2.0 .
# 运行：docker compose up -d（默认只绑定 127.0.0.1，公网请走 Caddy/Nginx 反代）
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BOTCHAT_DATABASE_URL=sqlite:////data/botchat.db \
    BOTCHAT_APP_NAME="Bot Chat" \
    BOTCHAT_SETUP_TOKEN_FILE=/data/.setup-token \
    BOTCHAT_INSTANCE_FILE=/data/.instance.json

WORKDIR /app

# 依赖单独一层，代码改动不会触发重装
COPY requirements.txt ./
RUN pip install --no-cache-dir -U pip \
 && pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt

COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations

# 数据库与实例状态放卷里，重建容器不丢数据
VOLUME ["/data"]
EXPOSE 8765

# Lite 模式必须单 Worker；access log 关闭，由应用内脱敏中间件记录
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8765", "--workers", "1", "--no-access-log"]
