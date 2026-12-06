"""Bot Chat 服务端入口"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .api import auth, bots, channels, invites, messages, servers
from .core.config import DEFAULT_SECRET_KEY, get_settings
from .core.database import init_db
from .core.instance import identity
from .websocket import routes as ws_routes

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 安全：生产环境禁止使用默认 JWT 密钥，否则任何人都能伪造登录令牌
    if not settings.debug and settings.secret_key == DEFAULT_SECRET_KEY:
        raise RuntimeError(
            "生产环境禁止使用默认 BOTCHAT_SECRET_KEY。"
            "请设置环境变量 BOTCHAT_SECRET_KEY（例如 `openssl rand -hex 32`）。"
        )
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="自托管聊天服务端 · 原生支持 AI Bot",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(servers.router)
app.include_router(channels.router)
app.include_router(messages.router)
app.include_router(invites.router)
app.include_router(bots.router)
app.include_router(ws_routes.router)


@app.get("/")
def root():
    return {"name": settings.app_name, "version": "0.1.0", "docs": "/docs"}


@app.get("/connect")
def connect_info(request: Request):
    """连接描述：客户端据此识别服务器身份（跨地址迁移不变）并接入。"""
    host = request.headers.get("host", "")
    proto = request.headers.get("x-forwarded-proto", "")
    scheme = "https" if proto == "https" else "http"
    base = f"{scheme}://{host}" if host else ""
    endpoints = [{"type": scheme, "url": base}] if base else []
    return {
        "protocol": "botchat",
        "version": "1",
        "server_id": identity.server_id,
        "server_fingerprint": identity.fingerprint,
        "name": settings.app_name,
        "endpoints": endpoints,
    }


@app.get("/health")
def health():
    from .websocket.hub import hub
    return {"status": "ok", "connections": hub.total_connections()}