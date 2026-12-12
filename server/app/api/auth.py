"""认证路由：初始化后注册、登录与令牌撤销。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.member_code import allocate_member_code
from ..core.rate_limit import limiters
from ..core.security import create_access_token, hash_password, verify_password
from ..models.base import AccountType, AppState, Invite, Member, MemberRole, User
from ..schemas import (
    LoginRequest,
    PasswordChangeRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
    UserUpdate,
)
from ..websocket.hub import hub
from .deps import get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()
logger = logging.getLogger(__name__)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _utcnow_naive() -> datetime:
    """SQLite 存的是无时区 UTC 时间，查询条件用同样的形式。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _consume_invite(db: Session, invite: Invite) -> None:
    """原子消耗一次邀请码；并发下不会超过 max_uses。"""
    conditions = [Invite.id == invite.id]
    if invite.max_uses > 0:
        conditions.append(Invite.uses < Invite.max_uses)
    result = db.execute(update(Invite).where(*conditions).values(uses=Invite.uses + 1))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status.HTTP_410_GONE, "邀请码已用尽")


def _resolve_invite(db: Session, code: str | None) -> Invite | None:
    if not code:
        if settings.registration_mode == "open":
            return None
        if settings.registration_mode == "closed":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "本服务器已关闭注册")
        raise HTTPException(status.HTTP_403_FORBIDDEN, "注册需要邀请码")
    invite = db.query(Invite).filter(Invite.code == code.strip()).first()
    if not invite:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "邀请码无效")
    expires = _aware(invite.expires_at)
    if expires and expires <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_410_GONE, "邀请码已过期")
    if invite.max_uses > 0 and invite.uses >= invite.max_uses:
        raise HTTPException(status.HTTP_410_GONE, "邀请码已用尽")
    return invite


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """注册普通用户。

    服务器必须已完成初始化；默认 invite 模式下必须携带有效邀请码，
    注册成功后直接加入邀请码对应的服务器。
    """
    limiter = limiters.get("register", settings.auth_rate_limit_per_minute)
    if not limiter.allow(_client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "注册请求过于频繁")

    state = db.get(AppState, 1)
    if not state or state.initialized_at is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "服务器尚未初始化：请使用初始化令牌创建管理员账号（POST /api/setup/owner）",
        )

    invite = _resolve_invite(db, body.invite_code)

    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已被占用")
    if body.email and db.query(User).filter(User.email == body.email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "邮箱已被占用")

    user = User(
        username=body.username,
        email=body.email,
        password_hash=hash_password(body.password),
        display_name=body.display_name or body.username,
        account_type=AccountType.USER,
    )
    db.add(user)
    try:
        db.flush()
        if invite is not None:
            _consume_invite(db, invite)
            db.add(Member(
                server_id=invite.server_id,
                user_id=user.id,
                role=MemberRole.MEMBER,
                member_code=allocate_member_code(db, invite.server_id, user.account_type, MemberRole.MEMBER),
            ))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名、邮箱或邀请码冲突") from exc
    db.refresh(user)

    token = create_access_token(user.id, user.token_version)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    limiter = limiters.get("login", settings.auth_rate_limit_per_minute)
    # 同时按 IP 与用户名限流，降低撞库和账号枚举风险
    if not limiter.allow(f"{_client_ip(request)}|{body.username}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "登录尝试过于频繁，请稍后再试")

    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已被禁用")

    token = create_access_token(user.id, user.token_version)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut)
def update_me(
    body: UserUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """更新昵称 / 头像。None 表示不修改，空字符串表示清空。"""
    if body.display_name is not None:
        user.display_name = body.display_name.strip() or None
    if body.avatar_url is not None:
        user.avatar_url = body.avatar_url.strip() or None
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/logout-all", status_code=204)
async def logout_all(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """撤销该账号所有已签发的 JWT，并断开现有 WebSocket 连接。"""
    user.token_version += 1
    db.commit()
    await hub.close_user(user.id, code=4401, reason="token revoked")


@router.post("/password", response_model=TokenResponse)
async def change_password(
    body: PasswordChangeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "原密码错误")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    db.commit()
    await hub.close_user(user.id, code=4401, reason="password changed")
    return TokenResponse(
        access_token=create_access_token(user.id, user.token_version),
        user=UserOut.model_validate(user),
    )
