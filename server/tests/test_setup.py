"""服务器初始化：一次性令牌、原子性、重放保护。"""
from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.setup import SetupAlreadyInitialized, claim_setup_token, setup_token_file
from conftest import auth, read_setup_token, setup_owner


def test_setup_status_starts_uninitialized(client: TestClient):
    body = client.get("/api/setup/status").json()
    assert body["initialized"] is False
    assert body["registration_mode"] == "invite"
    assert setup_token_file().exists()


def test_setup_owner_success_replay_and_token_cleanup(client: TestClient):
    token = read_setup_token()
    _, user = setup_owner(client)
    assert user["account_type"] == "owner"
    assert not setup_token_file().exists()
    assert client.get("/api/setup/status").json()["initialized"] is True

    replay = client.post(
        "/api/setup/owner",
        json={"token": token, "username": "another", "password": "Passw0rd!123"},
    )
    assert replay.status_code in (403, 409)


def test_setup_requires_valid_token(client: TestClient):
    response = client.post(
        "/api/setup/owner",
        json={"token": "wrong-token-123456", "username": "owner2", "password": "Passw0rd!123"},
    )
    assert response.status_code == 403
    assert client.get("/api/setup/status").json()["initialized"] is False


def test_register_before_setup_rejected(client: TestClient):
    response = client.post(
        "/api/auth/register",
        json={"username": "early", "password": "Passw0rd!123"},
    )
    assert response.status_code == 409


def test_concurrent_claim_only_one_wins(client: TestClient):
    token = read_setup_token()
    results: list[str] = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        db = SessionLocal()
        try:
            barrier.wait(timeout=5)
            claim_setup_token(db, token)
            db.commit()
            results.append("ok")
        except SetupAlreadyInitialized:
            db.rollback()
            results.append("conflict")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            results.append(type(exc).__name__)
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    assert results.count("ok") == 1, results
    assert len(results) == 2
