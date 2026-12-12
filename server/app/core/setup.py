"""实例初始化状态与一次性初始化令牌。"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from ..models.base import AppState, User
from .config import get_settings
from .security import hash_setup_token, new_setup_token, verify_setup_token

logger = logging.getLogger(__name__)

SERVER_DIR = Path(__file__).resolve().parent.parent.parent


def setup_token_file() -> Path:
    """初始化令牌文件路径（可通过 BOTCHAT_SETUP_TOKEN_FILE 覆盖）。"""
    configured = get_settings().setup_token_file
    return Path(configured) if configured else SERVER_DIR / ".setup-token"


SETUP_TOKEN_FILE = SERVER_DIR / ".setup-token"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _write_token_file(token: str) -> None:
    path = setup_token_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _remove_token_file() -> None:
    try:
        setup_token_file().unlink()
    except FileNotFoundError:
        pass


def ensure_instance_state(db: Session) -> None:
    """确保 app_state 行存在；0.1.0 升级库自动视为已初始化。"""
    settings = get_settings()
    state = db.get(AppState, 1)
    if state is None:
        state = AppState(id=1, created_at=utcnow())
        db.add(state)
        db.commit()
        db.refresh(state)

    has_owner = db.query(User).filter(User.account_type == "OWNER").count() > 0
    if has_owner and state.initialized_at is None:
        # 兼容 0.1.0：已有服务器所有者，直接视为已初始化
        state.initialized_at = utcnow()
        state.setup_token_hash = None
        state.setup_token_expires_at = None
        db.commit()
        _remove_token_file()
        return

    if state.initialized_at is not None:
        return

    expires = _aware(state.setup_token_expires_at)
    if not state.setup_token_hash or (expires and expires <= utcnow()):
        token = new_setup_token()
        state.setup_token_hash = hash_setup_token(token)
        state.setup_token_expires_at = utcnow() + timedelta(minutes=settings.setup_token_expire_minutes)
        db.commit()
        _write_token_file(token)
        logger.warning(
            "服务器尚未初始化。一次性初始化令牌已写入 %s（%d 分钟内有效）。"
            "使用 POST /api/setup/owner 创建管理员账号；不要在聊天或日志中粘贴该令牌。",
            setup_token_file(),
            settings.setup_token_expire_minutes,
        )


def remove_setup_token_file() -> None:
    """初始化完成后销毁磁盘上的令牌文件。"""
    _remove_token_file()


def rotate_setup_token(db: Session) -> Path:
    """本地 CLI：重新生成初始化令牌（旧令牌立即失效）。"""
    settings = get_settings()
    state = db.get(AppState, 1)
    if state is None:
        ensure_instance_state(db)
        state = db.get(AppState, 1)
    assert state is not None
    if state.initialized_at is not None:
        raise RuntimeError("服务器已初始化，无需初始化令牌")
    token = new_setup_token()
    state.setup_token_hash = hash_setup_token(token)
    state.setup_token_expires_at = utcnow() + timedelta(minutes=settings.setup_token_expire_minutes)
    db.commit()
    _write_token_file(token)
    return setup_token_file()


def claim_setup_token(db: Session, token: str) -> None:
    """校验并原子消费初始化令牌；并发下只有一个请求能成功。"""
    state = db.get(AppState, 1)
    if state is None or state.initialized_at is not None:
        raise SetupAlreadyInitialized("服务器已经初始化")
    expires = _aware(state.setup_token_expires_at)
    if not verify_setup_token(token, state.setup_token_hash):
        raise SetupTokenInvalid("初始化令牌无效")
    if expires is not None and expires <= utcnow():
        raise SetupTokenInvalid("初始化令牌已过期")

    result = db.execute(
        update(AppState)
        .where(AppState.id == 1, AppState.initialized_at.is_(None))
        .values(
            initialized_at=utcnow(),
            setup_token_hash=None,
            setup_token_expires_at=None,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        raise SetupAlreadyInitialized("服务器已被其他请求初始化")


class SetupError(Exception):
    status_code = 400


class SetupTokenInvalid(SetupError):
    status_code = 403


class SetupAlreadyInitialized(SetupError):
    status_code = 409
