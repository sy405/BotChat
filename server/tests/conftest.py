"""pytest 公共夹具：每个测试使用全新的 SQLite 数据库与空限流状态。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

TEST_ROOT = Path(tempfile.mkdtemp(prefix="botchat-tests-"))
TEST_DB = TEST_ROOT / "test.db"
os.environ["BOTCHAT_DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["BOTCHAT_SECRET_KEY"] = "unit-test-secret-0123456789abcdef0123456789abcdef"
os.environ["BOTCHAT_DEBUG"] = "true"
os.environ["BOTCHAT_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["BOTCHAT_AUTH_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["BOTCHAT_MESSAGE_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["BOTCHAT_SETUP_TOKEN_FILE"] = str(TEST_ROOT / "setup-token")
os.environ["BOTCHAT_INSTANCE_FILE"] = str(TEST_ROOT / "instance.json")
os.environ["BOTCHAT_REGISTRATION_MODE"] = "invite"
os.environ["BOTCHAT_SINGLE_SERVER_MODE"] = "false"
os.environ["BOTCHAT_EVENT_BUS"] = "memory"

from fastapi.testclient import TestClient

from app.core.database import engine
from app.core.rate_limit import limiters
from app.core.setup import setup_token_file
from app.main import app


def _remove_database() -> None:
    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        try:
            Path(str(TEST_DB) + suffix).unlink()
        except FileNotFoundError:
            pass


@pytest.fixture()
def client():
    _remove_database()
    try:
        setup_token_file().unlink()
    except FileNotFoundError:
        pass
    limiters.reset()
    with TestClient(app) as c:
        yield c
    engine.dispose()


def read_setup_token() -> str:
    return setup_token_file().read_text(encoding="utf-8").strip()


def setup_owner(client: TestClient, username: str = "owner", password: str = "Passw0rd!123"):
    token = read_setup_token()
    response = client.post(
        "/api/setup/owner",
        json={"token": token, "username": username, "password": password, "display_name": "Owner"},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    return data["access_token"], data["user"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def first_server(client: TestClient, token: str) -> dict:
    response = client.get("/api/servers", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()[0]


def create_invite(client: TestClient, token: str, server_id: str, max_uses: int = 1) -> str:
    response = client.post(
        f"/api/invites/server/{server_id}",
        params={"max_uses": max_uses},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()["code"]


def register(client: TestClient, username: str, password: str = "Passw0rd!123", invite: str | None = None):
    body = {"username": username, "password": password}
    if invite:
        body["invite_code"] = invite
    response = client.post("/api/auth/register", json=body)
    assert response.status_code == 201, response.text
    return response.json()["access_token"], response.json()["user"]
