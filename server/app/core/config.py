"""应用配置与启动安全校验。"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 0.1.0 使用的默认密钥占位值。生产环境禁止使用。
DEFAULT_SECRET_KEY = "CHANGE-ME-IN-PRODUCTION-USE-A-RANDOM-64-CHAR-STRING"

# 明显的占位/弱密钥特征
_WEAK_MARKERS = (
    "change-me", "changeme", "please-set", "please_change", "placeholder",
    "default", "example", "secret", "password", "botchat-secret", "your-",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="BOTCHAT_", extra="ignore")

    # 基础
    app_name: str = "Bot Chat"
    version: str = "0.2.0"
    debug: bool = False
    # 单独控制 SQL echo，避免 debug 模式把全部 SQL 刷进日志
    sql_echo: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # 数据库
    database_url: str = "sqlite:///./botchat.db"

    # JWT
    secret_key: str = DEFAULT_SECRET_KEY
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 天
    ws_ticket_expire_seconds: int = 60

    # 初始化与注册
    # invite = 必须持邀请码注册；open = 允许自由注册（不推荐公网）；closed = 关闭注册
    registration_mode: Literal["invite", "open", "closed"] = "invite"
    # 独立实例架构：一个实例只对应一套账号与一个服务器。
    # 设为 false 仅用于迁移旧的多 Server 数据库或兼容测试。
    single_server_mode: bool = True
    setup_token_expire_minutes: int = 30

    # 网络与代理
    require_https: bool = False
    trusted_proxies: str = ""  # 逗号分隔的 CIDR / IP；为空表示不信任任何代理头
    cors_origins: str = ""  # 逗号分隔；为空表示不下发 CORS 头
    allowed_hosts: str = "*"  # TrustedHostMiddleware 允许的 Host，逗号分隔

    # 限流（每 IP 每分钟；0 表示关闭）
    rate_limit_per_minute: int = 120
    auth_rate_limit_per_minute: int = 10
    message_rate_limit_per_minute: int = 60

    # WebSocket
    max_ws_connections_per_user: int = 5
    ws_idle_timeout_seconds: int = 120
    ws_max_message_length: int = 4000

    # 邀请
    invite_code_length: int = 12
    invite_expire_hours: int = 24 * 7

    # 限制
    max_message_length: int = 4000
    max_servers_per_user: int = 20

    # 事件总线与多 Worker
    event_bus: Literal["memory", "redis"] = "memory"
    redis_url: str = "redis://127.0.0.1:6379/0"
    workers: int = 1

    # 日志
    log_level: str = "INFO"

    # 测试/自定义部署路径（为空表示使用 server/.setup-token 与 server/.instance.json）
    setup_token_file: str = ""
    instance_file: str = ""

    @field_validator("secret_key")
    @classmethod
    def _strip_secret(cls, value: str) -> str:
        return value.strip()

    def _secret_is_weak(self) -> tuple[bool, str]:
        key = self.secret_key
        if not key:
            return True, "SECRET_KEY 为空"
        if key == DEFAULT_SECRET_KEY:
            return True, "仍在使用 0.1.0 默认占位值"
        if len(key) < 32:
            return True, f"长度仅 {len(key)} 字符（至少 32）"
        lowered = key.lower()
        for marker in _WEAK_MARKERS:
            if marker in lowered:
                return True, f"包含占位词 {marker!r}"
        if len(set(key)) < 8:
            return True, "字符种类过少"
        return False, ""

    def validate_for_startup(self) -> None:
        """启动前的强制安全检查。生产环境（debug=False）不满足条件直接拒绝启动。"""
        if self.debug:
            return
        weak, reason = self._secret_is_weak()
        if weak:
            raise RuntimeError(
                f"生产环境拒绝启动：BOTCHAT_SECRET_KEY 不安全（{reason}）。"
                "请生成随机密钥，例如：openssl rand -hex 32"
            )
        if self.workers > 1 and self.event_bus != "redis":
            raise RuntimeError(
                "BOTCHAT_WORKERS > 1 时必须设置 BOTCHAT_EVENT_BUS=redis，"
                "否则跨 Worker 的 WebSocket 广播不完整。"
            )

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def trusted_proxy_list(self) -> list[str]:
        return [p.strip() for p in self.trusted_proxies.split(",") if p.strip()]

    @property
    def host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()] or ["*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
