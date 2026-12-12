"""邀请码：原子消耗，避免并发超用。"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.member_code import allocate_member_code
from ..models.base import Invite, Member, MemberRole, Server, User
from ..schemas import InviteOut, JoinRequest, ServerOut
from .deps import get_current_user, get_member

router = APIRouter(prefix="/api/invites", tags=["invites"])
settings = get_settings()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@router.post("/server/{server_id}", response_model=InviteOut, status_code=201)
def create_invite(
    server_id: str,
    max_uses: int = Query(0, ge=0, le=10000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_member(server_id, user, db, MemberRole.ADMIN)
    code = secrets.token_urlsafe(settings.invite_code_length)[:32]
    inv = Invite(
        code=code,
        server_id=server_id,
        created_by=user.id,
        max_uses=max_uses,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.invite_expire_hours),
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return InviteOut.model_validate(inv)


@router.post("/join", response_model=ServerOut)
def join_by_invite(
    body: JoinRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Invite).filter(Invite.code == body.code.strip()).first()
    if not inv:
        raise HTTPException(404, "邀请码无效")
    expires = _aware(inv.expires_at)
    if expires and expires < datetime.now(timezone.utc):
        raise HTTPException(410, "邀请码已过期")
    if inv.max_uses > 0 and inv.uses >= inv.max_uses:
        raise HTTPException(410, "邀请码已用尽")

    exists = (
        db.query(Member)
        .filter(Member.server_id == inv.server_id, Member.user_id == user.id)
        .first()
    )
    if exists:
        raise HTTPException(409, "你已经是该服务器成员")

    # 原子占用一次使用额度；并发请求不会超过 max_uses
    conditions = [Invite.id == inv.id]
    if inv.max_uses > 0:
        conditions.append(Invite.uses < Invite.max_uses)
    result = db.execute(update(Invite).where(*conditions).values(uses=Invite.uses + 1))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(410, "邀请码已用尽")

    db.add(Member(
        server_id=inv.server_id,
        user_id=user.id,
        role=MemberRole.MEMBER,
        member_code=allocate_member_code(db, inv.server_id, user.account_type, MemberRole.MEMBER),
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "你已经是该服务器成员")

    srv = db.get(Server, inv.server_id)
    if not srv:
        raise HTTPException(404, "服务器不存在")
    return ServerOut.model_validate(srv)
