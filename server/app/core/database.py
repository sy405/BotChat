"""数据库连接、会话与启动迁移。"""
from __future__ import annotations

import logging
import os
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

connect_args: dict = {}
if settings.is_sqlite:
    connect_args = {"check_same_thread": False, "timeout": 30}

engine = create_engine(settings.database_url, connect_args=connect_args, echo=settings.sql_echo)


if settings.is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
        except Exception:  # noqa: BLE001
            pass
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类"""


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _sqlite_path() -> Path | None:
    if not settings.is_sqlite:
        return None
    url = make_url(settings.database_url)
    if not url.database or url.database == ":memory:":
        return None
    return Path(url.database).expanduser()


def secure_database_file() -> None:
    """SQLite 数据库只允许服务进程与管理员读取。"""
    path = _sqlite_path()
    if path and path.exists():
        try:
            os.chmod(path, 0o600)
            # WAL / SHM 同样收紧权限（如果已存在）
            for suffix in ("-wal", "-shm"):
                side = Path(str(path) + suffix)
                if side.exists():
                    os.chmod(side, 0o600)
        except OSError as exc:  # noqa: PERF203
            logger.warning("无法收紧数据库文件权限：%s", exc)


def init_db() -> None:
    """执行数据库迁移并初始化实例状态（不会删除或重建已有数据）。"""
    from .migrations import run_migrations

    run_migrations()
    secure_database_file()
