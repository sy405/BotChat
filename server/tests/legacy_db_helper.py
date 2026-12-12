"""测试辅助：构造 0.1.0 旧库并执行升级（在独立子进程中运行）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def legacy(db_path: str) -> None:
    url = f"sqlite:///{db_path}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0001")

    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO users (id, username, password_hash, account_type, is_active, created_at) "
            "VALUES ('u1', 'legacyuser', 'x', 'OWNER', 1, '2026-01-01 00:00:00')"
        ))
        conn.execute(text(
            "INSERT INTO servers (id, name, owner_id, allow_registration, is_public, created_at) "
            "VALUES ('s1', 'legacy server', 'u1', 0, 0, '2026-01-01 00:00:00')"
        ))
        conn.execute(text(
            "INSERT INTO members (id, server_id, user_id, role, joined_at) "
            "VALUES ('m1', 's1', 'u1', 'OWNER', '2026-01-01 00:00:00')"
        ))
        conn.execute(text(
            "INSERT INTO channels (id, server_id, name, channel_type, position, created_at) "
            "VALUES ('c1', 's1', 'general', 'TEXT', 0, '2026-01-01 00:00:00')"
        ))
        conn.execute(text(
            "INSERT INTO messages (id, channel_id, author_id, content, created_at, deleted) "
            "VALUES ('msg1', 'c1', 'u1', 'old message', '2026-01-01 00:00:00', 0)"
        ))
        # 0.1.0 数据库没有 alembic_version
        conn.execute(text("DROP TABLE alembic_version"))


def upgrade(db_path: str) -> None:
    os.environ["BOTCHAT_DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["BOTCHAT_SECRET_KEY"] = "migration-test-secret-0123456789abcdef"
    os.environ["BOTCHAT_DEBUG"] = "true"
    from app.core.database import init_db

    init_db()


if __name__ == "__main__":
    mode, path = sys.argv[1], sys.argv[2]
    {"legacy": legacy, "upgrade": upgrade}[mode](path)
    print("ok")
