# 用 Docker 一键部署服务端

三条命令，不用装 Python、不用建虚拟环境。

```bash
tar -xzf BotChat-Server.tar.gz && cd server
chmod +x deploy.sh
./deploy.sh
```

`deploy.sh` 会自动：检查 Docker → 生成随机 `BOTCHAT_SECRET_KEY` → 构建镜像 → 启动容器 → 等待健康检查 → 打印访问地址。

---

## 手动方式（想自己控制每一步）

```bash
cd server
cp .env.example .env           # 改掉 BOTCHAT_SECRET_KEY
mkdir -p data
docker compose up -d --build
docker compose logs -f
```

验证：

```bash
curl http://127.0.0.1:8765/health
# {"status":"ok","connections":0}
```

---

## 文件说明

| 文件 | 作用 |
|---|---|
| `Dockerfile` | 基于 `python:3.12-slim`，依赖走清华镜像，暴露 8765 |
| `docker-compose.yml` | 端口映射、数据卷、内存上限、健康检查 |
| `deploy.sh` | 一键脚本（检查环境 → 生成密钥 → 构建 → 启动 → 验证） |
| `data/` | 挂载卷，数据库 `botchat.db` 在这里，**删容器不丢数据** |

## 关键配置

```yaml
ports:
  - "8765:8765"        # 客户端连 http://服务器IP:8765
volumes:
  - ./data:/data       # 数据持久化
mem_limit: 400m        # 防止与其他服务共存时 OOM
```

镜像内固定 `--workers 1`：**WebSocket 连接表是进程内结构，多 worker 会导致消息广播失效**，不要改。

---

## 常改的东西

### 换端口

```yaml
ports:
  - "9000:8765"        # 外部 9000 → 容器 8765
```

客户端相应填 `http://服务器IP:9000`。

### 改密钥

```bash
sed -i "s/^BOTCHAT_SECRET_KEY=.*/BOTCHAT_SECRET_KEY=$(openssl rand -hex 32)/" .env
docker compose up -d
```

或者直接改 `docker-compose.yml` 的 `environment.BOTCHAT_SECRET_KEY`。

> 不设或每次随机 → 服务重启后所有用户 token 失效，需要重新登录。

### 备份数据

```bash
docker compose exec botchat sh -c 'python -c "
import sqlite3
src=sqlite3.connect(\"/data/botchat.db\")
dst=sqlite3.connect(\"/data/backup.db\")
src.backup(dst); dst.close(); src.close()"'
# 或直接备份宿主机 ./data/botchat.db（先停容器更稳妥）
```

### 国内拉不到基础镜像

```bash
# 给 Docker 配镜像加速后重新 build
docker compose build --no-cache
```

或把 `Dockerfile` 第一行改成国内镜像源，例如：
```
FROM docker.m.daocloud.io/library/python:3.12-slim
```

---

## 公网访问

容器起来只是本机可访问，公网还要放行端口：

| 场景 | 操作 |
|---|---|
| 云服务器 | 控制台安全组放行 TCP 8765 |
| 本机 Ubuntu（ufw） | `sudo ufw allow 8765/tcp` |
| 本机 CentOS（firewalld） | `sudo firewall-cmd --add-port=8765/tcp --permanent && sudo firewall-cmd --reload` |

**没有公网 IP 也能用**，见 `06-文档/05-网络连接方案.md`（SSH 隧道 / 内网穿透 / 异地组网）。

---

## 卸载

```bash
docker compose down            # 停容器（保留数据）
docker compose down -v         # 连卷一起删（数据没了）
docker rmi botchat/server:0.1.0
```
