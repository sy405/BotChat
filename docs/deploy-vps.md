> 0.2.0 注意：服务端默认只监听 127.0.0.1，公网必须 HTTPS 反代；首次启动需用 `.setup-token` 初始化 Owner。
> 本文部分命令针对 0.1.0，最新部署说明见根目录 `DEPLOYMENT.md`。

# Bot Chat 服务端 · VPS 部署可行性报告

> 目标机：`YOUR.SERVER.IP:YOUR_SSH_PORT`（雨云 · 重庆节点1，服务器 ID SERVER_ID）
> 探活时间：2026-12-05　方式：SSH 只读探测（未安装、未删除、未改动任何东西）
> 结论：**可行**。服务端可以在这台机上跑，但方案文档有 4 处与实机不符，按下面修正后再动手。

---

## 一、实机体检（实测数据，非推测）

| 项目 | 实测值 | 方案文档写的 | 判定 |
|---|---|---|---|
| 系统 | Ubuntu 24.04.1 LTS，内核 6.8.0-142 | Ubuntu/Debian | ✅ 一致 |
| CPU | 2 核 Intel Xeon Platinum 8259CL @2.50GHz | 2 核 | ✅ 一致 |
| 内存 | **1967 MB（≈2 GB）**，已用 752 MB，available **1214 MB** | **4 GB** | ❌ 文档高估一倍 |
| Swap | 1451 MB，当前 0 使用 | 未提 | ✅ 兜底可用 |
| 磁盘 | 30 GB，已用 8.3 GB，剩 **20 GB** | 未提 | ✅ 富余 |
| 负载 | load 0.05，已连续运行 64 天 | — | ✅ 极空闲 |
| Python | 3.12.3，**没有 pip**，`venv` 可用 | Python 3.11+ | ⚠️ 版本够，缺 pip |
| 反向代理 | **caddy / nginx 都没装** | Caddy | ⚠️ 需安装（apt 有 2.6.2） |
| Docker | 未安装 | 未提 | ✅ 直接 venv 跑更省内存 |
| 防火墙 | ufw inactive，iptables 全 ACCEPT | — | ⚠️ 放行靠云安全组 |
| 域名/证书 | 无任何域名，无 Let's Encrypt | 需域名 | ❌ 缺域名 = 上不了 HTTPS |
| 站点目录 | 无 `/srv/bot-chat` | — | 干净，可直接用 |

### 已在跑的服务（不能动）

| 服务 | 位置 | 监听 | 内存占用 |
|---|---|---|---|
| `astrbot.service` | `/opt/astrbot`（uv tool 安装） | `0.0.0.0:6185` | 252 MB |
| `napcat.service` | `/root/Napcat/opt/QQ`（xvfb-run） | `*:6099` | ≈407 MB（QQ 多进程） |
| `sshd` | — | `22` | — |

剩余可用内存 **1214 MB**，Bot Chat 服务端（uvicorn + FastAPI + SQLite）实测本机 RSS 约 100–150 MB，
加上 Caddy（约 30 MB）总计 **≤200 MB**，占用后仍有 ~1 GB 余量。**内存不是阻塞项。**

---

## 二、网络真相（最容易踩的坑）

实测结果：

```
境外出站：全部超时
  pypi.org                → curl (28) timeout
  github.com              → curl (28) timeout
  archive.ubuntu.com      → curl (28) timeout
  api.ipify.org           → curl (28) timeout

国内镜像：正常
  pypi.tuna.tsinghua.edu.cn → 200
  mirrors.aliyun.com        → 200
  apt 源已指向 mirrors.ustc.edu.cn（中科大）
  223.5.5.5:443             → TCP 通
```

**含义**：`pip install` 必须显式指定国内镜像，否则会卡到超时。apt 已配好国内源，装 Caddy 没问题。

```bash
# pip 必须这样装
/opt/botchat/venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
```

---

## 三、部署蓝图（端口与目录规划）

```
127.0.0.1:8765   Bot Chat（uvicorn，只监听本机，不暴露公网）
       ↑
    Caddy  :80 / :443  → 反代 + 自动 HTTPS（需域名）
       ↑
   公网（云安全组放行 80/443）

/opt/botchat/
├── app/              代码（从本地 server/app 上传）
├── venv/             Python 虚拟环境
├── data/botchat.db   SQLite（独立于代码目录，升级不丢数据）
└── .env              生产配置
```

**不与现有服务冲突**：AstrBot 占 6185、NapCat 占 6099、SSH 占 22，Bot Chat 用 8765，Caddy 用 80/443。
全程新建目录、新建 systemd 单元，**不修改、不删除 AstrBot / NapCat 任何文件**。

### 内存保护（关键）

因为 AstrBot 和 NapCat 是常驻生产服务，给 Bot Chat 加硬上限，防止它 OOM 时拖死别人：

```ini
[Service]
MemoryMax=400M
MemoryHigh=300M
```

## 四、systemd 单元（`/etc/systemd/system/botchat.service`）

```ini
[Unit]
Description=Bot Chat Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/botchat/app
Environment=BOTCHAT_DATABASE_URL=sqlite:////opt/botchat/data/botchat.db
Environment=BOTCHAT_SECRET_KEY=__RANDOM_64_CHARS__
Environment=BOTCHAT_DEBUG=false
ExecStart=/opt/botchat/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8765 --workers 1
Restart=on-failure
RestartSec=3s
MemoryMax=400M
MemoryHigh=300M
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

`--workers 1` 是刻意的：SQLite + 内存版 ConnectionHub（WebSocket 房间在进程内），
多 worker 会导致 WS 广播跨进程失效。要横向扩展得先把 Hub 换成 Redis pub/sub。

## 五、Caddy 配置（`/etc/caddy/Caddyfile`）

```
chat.example.com {
    reverse_proxy 127.0.0.1:8765
}
```

Caddy 自动处理 WebSocket Upgrade，不需要额外配置。
**前提：必须有一个解析到 YOUR.SERVER.IP 的域名**，否则只能：

- 方案 A：IP 直连 `http://YOUR.SERVER.IP:8765`（明文，仅测试用，需安全组放行 8765）
- 方案 B：自签证书 + 客户端忽略校验（Flutter 需配置 `badCertificateCallback`，不推荐生产）

## 六、上线步骤（按序执行）

```bash
# 1. 依赖（apt 走中科大源，已配好）
apt-get update
apt-get install -y python3-venv python3-pip caddy

# 2. 目录与代码
mkdir -p /opt/botchat/{app,data}
# 从本地上传 server/app → /opt/botchat/app/app
# 上传 requirements.txt → /opt/botchat/app/

# 3. 虚拟环境（pip 必须走清华源）
python3 -m venv /opt/botchat/venv
/opt/botchat/venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -U pip
/opt/botchat/venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r /opt/botchat/app/requirements.txt

# 4. 生成密钥（不要用默认值）
openssl rand -hex 32

# 5. 写 .env + systemd 单元，然后
systemctl daemon-reload
systemctl enable --now botchat
systemctl status botchat --no-pager

# 6. 本机验收（先不碰公网）
curl -s http://127.0.0.1:8765/health

# 7. 反向代理
systemctl enable --now caddy
```

## 七、资源预算（部署后预期）

| 项 | 内存 | 磁盘 |
|---|---|---|
| 现状已用 | 752 MB | 8.3 GB |
| Bot Chat（uvicorn+SQLite） | +100~150 MB | +50 MB |
| Caddy | +30 MB | +30 MB |
| **合计** | **≈930 MB / 1967 MB** | **≈8.4 GB / 30 GB** |
| 剩余 | **≈1 GB**（含 swap 1451 MB 兜底） | **≈21 GB** |

## 八、风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| 无域名 | 上不了 HTTPS/WSS | 先 IP:8765 内测；正式对外前买域名解析到 YOUR.SERVER.IP |
| 境外源不可达 | pip 装不上 | 全部走清华/中科大镜像 |
| 内存仅 2 GB 且已有生产服务 | OOM 可能连带杀掉 AstrBot | `MemoryMax=400M` 硬限 + swap 兜底 |
| 云安全组未放行 | 外网连不上 8765/443 | 雨云控制台手动放行（本机 iptables 未拦） |
| SQLite 单文件 | 并发写锁、备份需停机或 `.backup` | 每日 `sqlite3 .backup` 到 `/opt/botchat/backup/` |
| 单 worker | 无法水平扩展 | 当前规模够；扩展前先换 Redis Hub |

## 九、与方案文档的差异汇总（要改的 4 处）

1. **内存**：文档写 4 GB，实机 1967 MB。预算必须按 2 GB 算。
2. **Python 环境**：实机无 pip，需 `python3-venv` + 虚拟环境（Ubuntu 24.04 有 PEP 668 限制）。
3. **Caddy 未安装**，apt 有 2.6.2 可直接装；nginx 也没有，不要假设。
4. **域名缺失**：HTTPS/WSS 是方案的硬性要求，但没有域名这一步走不通，必须先解决。

> 其余技术选型（Flutter / FastAPI / WebSocket / SQLAlchemy / Alembic / JWT / Argon2 / systemd）
> 与实机条件全部吻合，方案主体成立。
