"""应用配置"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="BOTCHAT_", extra="ignore")

    # 基础
    app_name: str = "Bot Chat"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # 数据库
    database_url: str = "sqlite:///./botchat.db"

    # JWT
    secret_key: str = "CHANGE-ME-IN-PRODUCTION-USE-A-RANDOM-64-CHAR-STRING"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 天

    # 邀请
    invite_code_length: int = 12
    invite_expire_hours: int = 24 * 7

    # 限制
    max_message_length: int = 4000
    max_servers_per_user: int = 20


@lru_cache
def get_settings() -> Settings:
    return Settings()