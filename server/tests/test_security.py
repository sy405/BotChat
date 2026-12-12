"""安全配置、限流、日志脱敏与文件权限。"""
from __future__ import annotations

import logging
import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import DEFAULT_SECRET_KEY, Settings, get_settings
from app.core.logging import SensitiveFilter
from app.core.security import (
    create_access_token,
    create_ws_ticket,
    decode_token,
    hash_password,
    verify_password,
)
from conftest import TEST_DB


def _strong() -> str:
    return "a1b2c3d4e5f6" * 4


def test_rejects_default_secret_in_production():
    with pytest.raises(RuntimeError):
        Settings(debug=False, secret_key=DEFAULT_SECRET_KEY).validate_for_startup()


def test_rejects_short_or_placeholder_secret():
    with pytest.raises(RuntimeError):
        Settings(debug=False, secret_key="short-secret").validate_for_startup()
    with pytest.raises(RuntimeError):
        Settings(debug=False, secret_key="please-change-me-" + "x" * 40).validate_for_startup()


def test_accepts_strong_secret():
    Settings(debug=False, secret_key=_strong()).validate_for_startup()


def test_rejects_multi_worker_without_redis():
    with pytest.raises(RuntimeError):
        Settings(debug=False, secret_key=_strong(), workers=2, event_bus="memory").validate_for_startup()
    Settings(debug=False, secret_key=_strong(), workers=2, event_bus="redis").validate_for_startup()


def test_password_hash_and_jwt_types():
    hashed = hash_password("Passw0rd!123")
    assert hashed != "Passw0rd!123"
    assert verify_password("Passw0rd!123", hashed)
    assert not verify_password("wrong", hashed)

    access = create_access_token("user-id", 3)
    payload = decode_token(access)
    assert payload["typ"] == "access" and payload["ver"] == 3
    assert decode_token(access, expected_type="ws_ticket") is None

    ticket = create_ws_ticket("user-id", "channel-id", 3)
    assert decode_token(ticket, expected_type="ws_ticket")["ch"] == "channel-id"


def test_log_filter_masks_secrets():
    record = logging.LogRecord(
        "test", logging.INFO, __file__, 1,
        "Authorization: Bearer abc.def.ghi password=hunter2 url?token=secret123",
        None, None,
    )
    SensitiveFilter().filter(record)
    text = record.getMessage()
    assert "abc.def.ghi" not in text
    assert "hunter2" not in text
    assert "secret123" not in text


def test_default_cors_headers_absent(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_https_required_blocks_plain_http(client: TestClient, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "require_https", True)
    response = client.get("/api/setup/status")
    assert response.status_code == 403
    assert "HTTPS" in response.json()["detail"]
    # 健康检查豁免，供反代内网探活
    assert client.get("/health").status_code == 200


def test_global_rate_limit(client: TestClient, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)
    assert client.get("/health").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/health").status_code == 429


def test_sqlite_file_permissions(client: TestClient):
    assert TEST_DB.exists()
    mode = os.stat(TEST_DB).st_mode & 0o777
    assert mode == 0o600, oct(mode)
