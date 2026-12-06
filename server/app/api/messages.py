"""消息路由"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..models.base import Channel, Member, Message, User
from ..schemas import MessageCreate, MessageOut
from .deps import get_current_user, get_member

router = APIRouter(prefix="/api/messages", tags=["messages"])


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
    get_member(ch.server_id, user, db)

    q = db.query(Message).filter(Message.channel_id == channel_id, Message.deleted.is_(False))
    if before:
        ref = db.get(Message, before)
        if ref:
            # 复合游标 (created_at, id)：同秒消息也不会翻页丢失
            q = q.filter(
                or_(
                    Message.created_at < ref.created_at,
                    (Message.created_at == ref.created_at) & (Message.id < ref.id),
                )
            )
    rows = (
        q.order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
        .all()
    )

    # 批量查作者在本服务器的成员 ID（C-/O-/Bot-）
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
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    member = get_member(ch.server_id, user, db)
    author_code = member.member_code

    # 幂等：同一 client_msg_id 重复提交时返回已有消息，避免客户端重试产生重复
    if body.client_msg_id:
        existing = (
            db.query(Message)
            .filter(
                Message.channel_id == channel_id,
                Message.author_id == user.id,
                Message.client_msg_id == body.client_msg_id,
            )
            .first()
        )
        if existing:
            out = MessageOut.model_validate(existing)
            out.author_code = author_code
            return out

    msg = Message(
        channel_id=channel_id,
        author_id=user.id,
        content=body.content,
        client_msg_id=body.client_msg_id,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)

    # 关键：HTTP 发的消息也要广播到 WebSocket，
    # 否则客户端在实时通道断开时降级用 HTTP 发送，其他人收不到。
    from ..websocket.hub import hub

    await hub.broadcast(
        channel_id,
        {
            "type": "message",
            "id": msg.id,
            "channel_id": channel_id,
            "author_id": user.id,
            "author_name": user.display_name or user.username,
            "author_code": author_code,
            "content": msg.content,
            "created_at": msg.created_at.isoformat(),
        },
    )
    out = MessageOut.model_validate(msg)
    out.author_code = author_code
    return out


@router.delete("/{message_id}", status_code=204)
def delete_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    msg = db.get(Message, message_id)
    if not msg:
        raise HTTPException(404, "消息不存在")
    ch = db.get(Channel, msg.channel_id)
    if msg.author_id != user.id:
        get_member(ch.server_id, user, db, MemberRole.ADMIN)
    msg.deleted = True
    db.commit()