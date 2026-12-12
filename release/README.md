# Bot Chat 交付包（0.1.0 历史说明）

> **0.2.0 安全变更**：首个注册用户不再自动成为 Owner，必须先使用一次性初始化令牌；
> WebSocket 不再接受 URL 中的长期 JWT；公网部署必须使用 HTTPS/WSS；Android 0.1.0 签名密钥
> 已泄露，不要再分发含 `.jks` 的完整包。最新文档见仓库根目录 README / SECURITY / DEPLOYMENT /
> PROTOCOL / MIGRATION。

> 版本 0.1.0 · 生成时间 2026-12-05
> 一个自托管的即时通讯系统：**服务端你自己部署，客户端连你自己的服务器**，服务器之间互不相干，原生支持接入 AI Bot。

---

## 一、里面有什么（按序号看）

| 序号 | 目录 | 内容 | 给谁用 |
|---|---|---|---|
| 01 | `01-Android客户端` | `BotChat-0.1.0.apk` | 安卓手机（Android 7.0+） |
| 02 | `02-Windows客户端` | `BotChat/` 整个文件夹（exe + dll） | Windows 10/11 桌面 |
| 03 | `03-Linux客户端` | `BotChat-Linux-x64.tar.gz` | Linux 桌面（Ubuntu/Debian 等） |
| 04 | `04-服务端-Windows` | 服务端源码 + 一键启动 `start.bat` | 想在自己 Windows 电脑上开服 |
| 05 | `05-服务端-Linux` | 服务端源码 + 一键启动 `start.sh` | 想部署到 VPS / 云服务器 |
| 06 | `06-文档` | 协议说明 / 前置条件 / 常见问题 | 所有人，**建议先读** |

**最短路径**：先在 Windows 电脑上跑 `04-服务端-Windows/start.bat`，再用手机装 `01-Android客户端/BotChat-0.1.0.apk`，在 App 里添加服务器地址 `http://电脑局域网IP:8765`，注册就能聊。

---

## 验证状态（哪些真的跑过）

| 产物 | 构建 | 运行验证 |
|---|---|---|
| Windows 客户端 | ✅ | ✅ 进程启动，窗口正常，标题 `Bot Chat` |
| Linux 客户端 | ✅ | ✅ `xvfb-run` 启动，渲染后端初始化正常 |
| Android 客户端 | ✅ | ⚠️ **仅静态验证**（包结构、签名、入口 Activity、三 ABI 原生库）；本机无安卓设备、模拟器缺加速驱动且 GitHub 不可达，未做真机安装 |
| 服务端 | — | ✅ 端到端 15/15 测试通过 |
| 客户端↔服务端 | — | ✅ 真实 HTTP/WS 链路 5/5 通过 |

> Android 自行验证只需三条命令（需有手机），详见 `校验清单.md` 的「Android 交付边界」。
> 客户端业务代码（Dart）在 Windows / Linux 上已实际运行，Android 端差异仅在平台壳。

---

## 二、三端客户端怎么装

### Android（01）
1. 把 `BotChat-0.1.0.apk` 传到手机
2. 点击安装 → 允许「安装未知来源应用」
3. 打开 App → 「添加服务器」→ 填 `http://服务器IP:8765`
4. 注册账号（第一个注册的人自动成为服务器所有者）

### Windows（02）
1. 整个 `BotChat` 文件夹复制到电脑（**不要只复制 exe**，dll 必须同目录）
2. 双击 `BotChat.exe`
3. 如果提示缺 `VCRUNTIME140.dll`，装一下 [VC++ 运行库](https://aka.ms/vs/17/release/vc_redist.x64.exe)
4. 同样「添加服务器」→ 填地址 → 注册

### Linux（03）
```bash
tar -xzf BotChat-Linux-x64.tar.gz
cd BotChat-Linux-x64
./bot_chat
```
需要系统有 `libgtk-3-0`（Ubuntu：`sudo apt install -y libgtk-3-0`）。

---

## 三、服务端怎么起

### Windows（04）
双击 `start.bat`。首次运行会自动建虚拟环境并装依赖（需要电脑上有 Python 3.11+）。
启动后浏览器打开 `http://127.0.0.1:8765/docs` 能看到接口文档就成功了。

### Linux / VPS（05）
```bash
tar -xzf BotChat-Server.tar.gz
cd server
chmod +x start.sh && ./start.sh
```
首次运行同样自动建 venv 装依赖（脚本已内置清华镜像兜底）。

### Docker 一键部署（推荐，不用装 Python）
```bash
tar -xzf BotChat-Server.tar.gz && cd server
chmod +x deploy.sh && ./deploy.sh
```
脚本会检查 Docker → 生成随机密钥 → 构建镜像 → 启动 → 等健康检查 → 打印访问地址。
详见 `06-文档/06-Docker部署.md`。

**想让外网连上，必须放行端口**：
- 云服务器：控制台「安全组 / 防火墙」放行 8765（或走 80/443 反代）
- 本机 Windows：`netsh advfirewall firewall add rule name="BotChat" dir=in action=allow protocol=TCP localport=8765`

---

## 四、这套东西用了什么协议

| 层 | 协议 | 说明 |
|---|---|---|
| 传输 | **HTTP/1.1**、**WebSocket** | REST 走 HTTP，实时消息走 WS；上 HTTPS 后自动变 WSS |
| 认证 | **JWT**（HS256，Bearer Token） | 登录拿到 token，之后每个请求带 `Authorization: Bearer <token>`，有效期 7 天 |
| 口令 | **Argon2** 哈希 | 服务端只存哈希，不存明文密码 |
| 数据 | **SQLite + SQLAlchemy** | 单文件数据库，零配置；位置 `server/botchat.db` |
| 实时 | WebSocket 自定义事件 | `ready` / `message` / `ping` / `pong` / `error`，详见 `06-文档/01-协议与接口说明.md` |
| 生产反代 | **Caddy**（可选） | 自动签 HTTPS 证书 + 转发 WebSocket |

**没有**用到：中心服务器、账号云同步、端到端加密（当前版本是明文数据库存储，靠 HTTPS 保护传输）。

---

## 五、最容易踩的坑（先看这个）

| 现象 | 原因 | 怎么解决 |
|---|---|---|
| 手机连不上服务器 | 手机和电脑不在同一 WiFi / 填了 127.0.0.1 | 用电脑的**局域网 IP**（`ipconfig` 查），如 `http://192.168.1.5:8765` |
| 外网连不上 | 云安全组没放行 / 本机防火墙拦了 | 放行 8765 端口（见上） |
| 安卓提示「明文流量被阻止」 | Android 9+ 默认禁 http | 本 APK **已开启** `usesCleartextTraffic`，如仍失败请检查是否装了旧版 |
| 注册提示 409 | 用户名/邮箱已被占用 | 换个用户名（每个服务器独立，不通用） |
| 登录后立刻掉线 | token 过期或服务端重启换了 SECRET_KEY | 重新登录；生产环境务必固定 `BOTCHAT_SECRET_KEY` |
| 消息发出去但别人收不到 | 服务端多 worker 导致 WebSocket 广播失效 | 服务端必须 `--workers 1`（内存版 Hub 的限制） |
| VPS 上 `pip install` 卡住 | 境外 PyPI 不通 | 用 `-i https://pypi.tuna.tsinghua.edu.cn/simple`（start.sh 已内置） |
| VPS 内存不够，AstrBot 被杀 | 2G 内存跑多个服务 | systemd 给 Bot Chat 加 `MemoryMax=400M`，详见部署文档 |

---

## 六、目录里每个说明文档

- `06-文档/01-协议与接口说明.md` —— 全部 REST 接口、WebSocket 事件、错误码
- `06-文档/02-部署前置条件.md` —— Python 版本、端口、域名、证书、依赖清单
- `06-文档/03-常见问题.md` —— 按现象排查
- `06-文档/04-构建环境与复现.md` —— 装了什么、怎么从零重建三端
- `06-文档/05-网络连接方案.md` —— **异地怎么连**：直连 / SSH 隧道 / 内网穿透 / 异地组网 / 反代
- `06-文档/06-Docker部署.md` —— Docker 三条命令起服务
- 各平台目录内另有独立的安装/使用说明
