"""Bot Chat 服务端入口"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import auth, bots, channels, invites, messages, servers
from .core.config import get_settings
from .core.database import init_db
from .websocket import routes as ws_routes

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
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


@app.get("/health")
def health():
    from .websocket.hub import hub
    return {"status": "ok", "connections": hub.total_connections()}