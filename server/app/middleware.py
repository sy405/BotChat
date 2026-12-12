"""HTTP 中间件：请求 ID、访问日志、HTTPS 强制、全局限流、安全响应头。"""
from __future__ import annotations

import ipaddress
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .core.config import get_settings
from .core.rate_limit import limiters

logger = logging.getLogger("botchat.access")
settings = get_settings()

_networks: list[ipaddress._BaseNetwork] = []


def _load_networks() -> None:
    if _networks:
        return
    for entry in settings.trusted_proxy_list:
        try:
            _networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.warning("忽略无效的 BOTCHAT_TRUSTED_PROXIES 项：%s", entry)


def _peer_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _is_trusted_proxy(ip: str) -> bool:
    _load_networks()
    if not _networks:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in net for net in _networks)


def client_ip(request: Request) -> str:
    """只在直连对端是受信代理时才采信 X-Forwarded-For。"""
    peer = _peer_ip(request)
    if not _is_trusted_proxy(peer):
        return peer
    chain = [
        part.strip()
        for part in request.headers.get("x-forwarded-for", "").split(",")
        if part.strip()
    ]
    for candidate in reversed(chain):
        if not _is_trusted_proxy(candidate):
            return candidate
    return chain[0] if chain else peer


def request_scheme(request: Request) -> str:
    if _is_trusted_proxy(_peer_ip(request)):
        proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if proto in ("http", "https"):
            return proto
    return request.url.scheme


class SecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.scope.get("type") != "http":
            return await call_next(request)

        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        start = time.perf_counter()
        ip = client_ip(request)
        path = request.url.path

        # 生产环境强制 HTTPS（/health 豁免，供反代内网健康检查）
        if settings.require_https and path != "/health":
            if request_scheme(request) != "https":
                logger.warning(
                    "拒绝明文请求 method=%s path=%s ip=%s request_id=%s",
                    request.method, path, ip, request_id,
                )
                return JSONResponse(
                    {"detail": "本服务器要求 HTTPS/WSS 连接"},
                    status_code=403,
                    headers={"X-Request-ID": request_id},
                )

        limiter = limiters.get("global", settings.rate_limit_per_minute)
        if not limiter.allow(ip):
            return JSONResponse(
                {"detail": "请求过于频繁，请稍后再试"},
                status_code=429,
                headers={"X-Request-ID": request_id, "Retry-After": "60"},
            )

        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

        logger.info(
            "%s %s %s %.1fms ip=%s request_id=%s",
            request.method, path, response.status_code, elapsed_ms, ip, request_id,
        )
        return response
