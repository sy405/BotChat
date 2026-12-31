"""消息路由：全部经过 MessageService，REST 与 WebSocket 语义一致。"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.rate_limit import limiters
from ..models.base import Channel, Member, Message, User
from ..schemas import MessageCreate, MessageOut, MessageUpdate
from ..services.messages import (
    create_message,
    delete_message,
    edit_message,
    require_member,
)
from .deps import get_current_user, get_member

router = APIRouter(prefix="/api/messages", tags=["messages"])
settings = get_settings()


@router.get("/channel/{channel_id}", response_model=list[MessageOut])
def list_messages(
    channel_id: str,
    limit: int = Query(50, ge=1, le=200),
    before: str | None = Query(None, description="上一页最后一条消息 id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    require_member(db, ch, user)

    q = db.query(Message).filter(Message.channel_id == channel_id, Message.deleted.is_(False))
    if before:
        ref = db.get(Message, before)
        # 分页锚点必须属于当前频道：否则攻击者可用其他频道消息 ID 探测/改变查询
        if not ref or ref.channel_id != channel_id or ref.deleted:
            raise HTTPException(400, "分页锚点无效")
        # 复合游标 (created_at, id)：同秒消息也不会翻页丢失
        q = q.filter(
            or_(
                Message.created_at < ref.created_at,
                and_(Message.created_at == ref.created_at, Message.id < ref.id),
            )
        )
    rows = (
        q.order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
        .all()
    )

    author_ids = [m.author_id for m in rows]
    code_map = {
        m.user_id: m.member_code
        for m in db.query(Member)
        .filter(Member.server_id == ch.server_id, Member.user_id.in_(author_ids))
        .all()
    }
    result = []
    for m in reversed(rows):
        out = MessageOut.model_validate(m)
        out.author_code = code_map.get(m.author_id)
        result.append(out)
    return result


@router.post("/channel/{channel_id}", response_model=MessageOut, status_code=201)
async def send_message(
    channel_id: str,
    body: MessageCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    limiter = limiters.get("send_message", settings.message_rate_limit_per_minute)
    if not limiter.allow(user.id):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "发送过于频繁，请稍后再试")

    msg, _created = await create_message(
        db, channel_id, user, body.content, body.client_msg_id, body.attachment_id, body.encrypted
    )
    ch = db.get(Channel, msg.channel_id)
    member = (
        db.query(Member)
        .filter(Member.server_id == ch.server_id, Member.user_id == user.id)
        .first()
    )
    out = MessageOut.model_validate(msg)
    out.author_code = member.member_code if member else None
    return out


@router.patch("/{message_id}", response_model=MessageOut)
async def update_message(
    message_id: str,
    body: MessageUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    msg = await edit_message(db, message_id, user, body.content)
    return MessageOut.model_validate(msg)


@router.delete("/{message_id}", status_code=204)
async def remove_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    await delete_message(db, message_id, user)
