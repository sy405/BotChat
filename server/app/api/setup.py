"""服务器初始化：一次性令牌 + 原子创建首位 Owner。"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.member_code import allocate_member_code
from ..core.rate_limit import limiters
from ..core.security import create_access_token, hash_password
from ..core.setup import (
    SetupAlreadyInitialized,
    SetupError,
    claim_setup_token,
    remove_setup_token_file,
)
from ..models.base import AccountType, AppState, Channel, ChannelType, Member, MemberRole, Server, User
from ..schemas import SetupOwnerRequest, SetupStatus, TokenResponse, UserOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/setup", tags=["setup"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/status", response_model=SetupStatus)
def setup_status(db: Session = Depends(get_db)):
    from ..core.config import get_settings

    state = db.get(AppState, 1)
    settings = get_settings()
    return SetupStatus(
        initialized=bool(state and state.initialized_at),
        registration_mode=settings.registration_mode,
        single_server_mode=settings.single_server_mode,
    )


@router.post("/owner", response_model=TokenResponse, status_code=201)
def setup_owner(body: SetupOwnerRequest, request: Request, db: Session = Depends(get_db)):
    """使用一次性初始化令牌创建服务器所有者。并发请求只有一个能成功。"""
    limiter = limiters.get("setup", 10)
    if not limiter.allow(_client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "请求过于频繁")

    try:
        claim_setup_token(db, body.token)
    except SetupAlreadyInitialized as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except SetupError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc

    if db.query(User).filter(User.username == body.username).first():
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已被占用")
    if body.email and db.query(User).filter(User.email == body.email).first():
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "邮箱已被占用")

    try:
        user = User(
            username=body.username,
            email=body.email,
            password_hash=hash_password(body.password),
            display_name=body.display_name or body.username,
            account_type=AccountType.OWNER,
        )
        db.add(user)
        db.flush()

        srv = Server(
            name=body.server_name or f"{user.display_name or user.username} 的服务器",
            description="默认服务器",
            owner_id=user.id,
            allow_registration=False,
        )
        db.add(srv)
        db.flush()

        db.add(Member(
            server_id=srv.id,
            user_id=user.id,
            role=MemberRole.OWNER,
            member_code=allocate_member_code(db, srv.id, user.account_type, MemberRole.OWNER),
        ))
        db.add(Channel(
            server_id=srv.id,
            name="general",
            topic="默认频道",
            channel_type=ChannelType.TEXT,
            position=0,
        ))
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "并发初始化冲突，请重试") from exc
    except Exception:
        db.rollback()
        raise

    remove_setup_token_file()
    logger.info("服务器初始化完成，已创建所有者 %s", user.username)
    token = create_access_token(user.id, user.token_version)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))
