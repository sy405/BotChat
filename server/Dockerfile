# Bot Chat 服务端 · Docker 镜像
# 构建：docker build -t botchat/server:0.1.0 .
# 运行：docker compose up -d
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BOTCHAT_DATABASE_URL=sqlite:////data/botchat.db \
    BOTCHAT_APP_NAME="Bot Chat"

WORKDIR /app

# 依赖单独一层，代码改动不会触发重装
COPY requirements.txt ./
RUN pip install --no-cache-dir -U pip \
 && pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt

COPY app ./app

# 数据库放卷里，重建容器不丢数据
VOLUME ["/data"]
EXPOSE 8765

# 必须单 worker：WebSocket 连接表是进程内结构
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8765", "--workers", "1"]
