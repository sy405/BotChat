"""数据库迁移：空库、0.1.0 升级、重复执行与数据保留。"""
from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent
PY = sys.executable


def _run(mode: str, db: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, "tests/legacy_db_helper.py", mode, str(db)],
        cwd=SERVER_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def _tables(db: Path) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def _columns(db: Path, table: str) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_empty_database_migrates_to_head(tmp_path: Path):
    db = tmp_path / "empty.db"
    result = _run("upgrade", db)
    assert result.returncode == 0, result.stderr
    tables = _tables(db)
    assert {"users", "servers", "members", "channels", "messages", "invites",
            "app_state", "ws_ticket_uses", "alembic_version"} <= tables
    assert "token_version" in _columns(db, "users")
    assert "member_code" in _columns(db, "members")
    assert "client_msg_id" in _columns(db, "messages")


def test_010_database_upgrade_preserves_data(tmp_path: Path):
    db = tmp_path / "legacy.db"
    result = _run("legacy", db)
    assert result.returncode == 0, result.stderr
    assert "alembic_version" not in _tables(db)

    result = _run("upgrade", db)
    assert result.returncode == 0, result.stderr
    tables = _tables(db)
    assert "alembic_version" in tables
    assert "app_state" in tables
    assert "token_version" in _columns(db, "users")
    assert "member_code" in _columns(db, "members")
    assert "client_msg_id" in _columns(db, "messages")

    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT username FROM users WHERE id='u1'").fetchone()[0] == "legacyuser"
        assert con.execute("SELECT content FROM messages WHERE id='msg1'").fetchone()[0] == "old message"
        version = con.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert version == "0008"
    finally:
        con.close()


def test_migration_is_idempotent(tmp_path: Path):
    db = tmp_path / "repeat.db"
    assert _run("upgrade", db).returncode == 0
    second = _run("upgrade", db)
    assert second.returncode == 0, second.stderr
    assert "0008" in sqlite3.connect(db).execute("SELECT version_num FROM alembic_version").fetchone()


