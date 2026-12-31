"""Bot Chat 服务端入口。"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api import auth, attachments, bots, channels, devices, e2ee, invites, messages, servers, setup, ws
from .core.config import get_settings
from .core.database import SessionLocal, init_db
from .core.instance import identity
from .core.logging import setup_logging
from .core.setup import ensure_instance_state
from .events.bus import start_bus, stop_bus
from .middleware import SecurityMiddleware, request_scheme
from .websocket import routes as ws_routes

settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    # 安全：生产环境拒绝弱/默认 JWT 密钥与不安全的多 Worker 配置
    settings.validate_for_startup()
    init_db()
    with SessionLocal() as db:
        ensure_instance_state(db)
    await start_bus()
    logger.info("%s %s 已启动（Lite 模式，event_bus=%s）", settings.app_name, settings.version, settings.event_bus)
    try:
        yield
    finally:
        await stop_bus()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        description="自托管即时通讯服务端 · 原生支持 AI Bot",
        lifespan=lifespan,
    )

    app.add_middleware(SecurityMiddleware)
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
            max_age=600,
        )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.host_list)

    app.include_router(setup.router)
    app.include_router(auth.router)
    app.include_router(servers.router)
    app.include_router(channels.router)
    app.include_router(messages.router)
    app.include_router(invites.router)
    app.include_router(bots.router)
    app.include_router(devices.router)
    app.include_router(attachments.router)
    app.include_router(e2ee.router)
    app.include_router(ws.router)
    app.include_router(ws_routes.router)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):  # noqa: ANN001
        logger.exception("未处理异常 path=%s", request.url.path)
        detail = "服务器内部错误"
        if settings.debug:
            detail = f"{type(exc).__name__}: {exc}"
        return JSONResponse({"detail": detail}, status_code=500)

    @app.get("/")
    def root():
        return {"name": settings.app_name, "version": settings.version, "docs": "/docs"}

    @app.get("/connect")
    def connect_info(request: Request):
        """连接描述：客户端据此识别服务器身份（跨地址迁移不变）并接入。"""
        host = request.headers.get("host", "")
        scheme = request_scheme(request)
        base = f"{scheme}://{host}" if host else ""
        endpoints = [{"type": scheme, "url": base}] if base else []
        return {
            "protocol": "botchat",
            "version": "2",
            "server_id": identity.server_id,
            "server_fingerprint": identity.fingerprint,
            "name": settings.app_name,
            "endpoints": endpoints,
            "features": {
                "ws_auth": ["header", "ticket"],
                "registration_mode": settings.registration_mode,
                "architecture": "single-instance" if settings.single_server_mode else "multi-server-legacy",
                "e2ee": False,
            },
        }

    @app.get("/health")
    def health():
        from .websocket.hub import hub

        return {
            "status": "ok",
            "version": settings.version,
            "connections": hub.total_connections(),
        }

    return app


app = create_app()
