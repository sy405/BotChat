"""Alembic 迁移入口。

规则：
- 空数据库：直接 upgrade 到 head。
- 0.1.0 旧数据库（有业务表、没有 alembic_version）：先 stamp 基线，再 upgrade。
- 已有 alembic_version：只 upgrade 到 head，不重复执行。
"""
from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from .config import get_settings
from .database import engine

logger = logging.getLogger(__name__)

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
BASELINE_REVISION = "0001"


def _alembic_config() -> Config:
    cfg = Config(str(SERVER_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVER_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    return cfg


def run_migrations() -> None:
    cfg = _alembic_config()
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    if not tables:
        logger.info("空数据库：执行完整迁移")
        command.upgrade(cfg, "head")
        return

    if "alembic_version" not in tables:
        if "users" not in tables:
            # 奇怪的半初始化数据库：不自动删表，交给 migrate 失败并暴露问题
            logger.warning("数据库不含业务表也不含迁移版本，尝试 upgrade")
            command.upgrade(cfg, "head")
            return
        logger.info("检测到 0.1.0 数据库，标记基线迁移 %s", BASELINE_REVISION)
        command.stamp(cfg, BASELINE_REVISION)

    command.upgrade(cfg, "head")
