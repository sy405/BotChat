"""统一消息服务：REST / WebSocket / Bot 都必须经过这里。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..events.bus import get_bus
from ..models.base import Channel, ChannelMember, ChannelType, Member, MemberRole, Message, User

logger = logging.getLogger(__name__)
settings = get_settings()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _event(msg: Message, author_name: str, author_code: str | None) -> dict:
    return {
        "type": "message",
        "id": msg.id,
        "channel_id": msg.channel_id,
        "author_id": msg.author_id,
        "author_name": author_name,
        "author_code": author_code,
        "content": msg.content,
        "client_msg_id": msg.client_msg_id,
        "attachment_id": msg.attachment_id,
        "encrypted": msg.encrypted,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


def _require_channel(db: Session, channel_id: str) -> Channel:
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "频道不存在")
    return ch


def require_member(db: Session, ch: Channel, user: User) -> Member:
    # DM 频道：必须是参与者
    if ch.channel_type == ChannelType.DM:
        cm = (
            db.query(ChannelMember)
            .filter(ChannelMember.channel_id == ch.id, ChannelMember.user_id == user.id)
            .first()
        )
        if not cm:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "你不是该私聊的参与者")
    member = (
        db.query(Member)
        .filter(Member.server_id == ch.server_id, Member.user_id == user.id)
        .first()
    )
    if not member:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你不是该服务器的成员")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已被禁用")
    return member


def validate_content(content: str) -> str:
    text = (content or "").strip()
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "消息内容不能为空")
    if len(text) > settings.max_message_length:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"消息过长（上限 {settings.max_message_length} 字符）",
        )
    return text


async def publish_message(msg: Message, member: Member) -> None:
    author = member.user
    author_name = (author.display_name or author.username) if author else ""
    try:
        await get_bus().publish(
            msg.channel_id,
            _event(msg, author_name, member.member_code),
        )
    except Exception as exc:  # noqa: BLE001
        # 数据库已提交；广播失败不能让发送失败。客户端可通过历史补拉恢复。
        logger.error("消息广播失败 message_id=%s: %s", msg.id, type(exc).__name__)


async def create_message(
    db: Session,
    channel_id: str,
    author: User,
    content: str,
    client_msg_id: str | None = None,
    attachment_id: str | None = None,
    encrypted: bool = False,
) -> tuple[Message, bool]:
    """写入消息并广播。返回 (message, created)。

    幂等：同一 (channel, author, client_msg_id) 重复提交返回已有消息，created=False。
    """
    ch = _require_channel(db, channel_id)
    member = require_member(db, ch, author)
    text = validate_content(content)
    client_msg_id = (client_msg_id or "").strip()[:64] or None

    if client_msg_id:
        existing = (
            db.query(Message)
            .filter(
                Message.channel_id == channel_id,
                Message.author_id == author.id,
                Message.client_msg_id == client_msg_id,
            )
            .first()
        )
        if existing:
            return existing, False

    msg = Message(
        channel_id=channel_id,
        author_id=author.id,
        content=text,
        client_msg_id=client_msg_id,
        attachment_id=(attachment_id or "").strip()[:64] or None,
        encrypted=encrypted,
    )
    db.add(msg)
    try:
        db.commit()
    except IntegrityError:
        # 并发重试同一幂等键：唯一索引兜底
        db.rollback()
        existing = (
            db.query(Message)
            .filter(
                Message.channel_id == channel_id,
                Message.author_id == author.id,
                Message.client_msg_id == client_msg_id,
            )
            .first()
        )
        if existing:
            return existing, False
        raise
    db.refresh(msg)
    await publish_message(msg, member)
    return msg, True


async def edit_message(db: Session, message_id: str, user: User, content: str) -> Message:
    msg = db.get(Message, message_id)
    if not msg or msg.deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "消息不存在")
    ch = _require_channel(db, msg.channel_id)
    require_member(db, ch, user)
    if msg.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "只能编辑自己的消息")
    text = validate_content(content)
    msg.content = text
    msg.edited_at = _now()
    db.commit()
    db.refresh(msg)
    try:
        await get_bus().publish(
            msg.channel_id,
            {
                "type": "message_updated",
                "id": msg.id,
                "channel_id": msg.channel_id,
                "content": msg.content,
                "edited_at": msg.edited_at.isoformat(),
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("消息编辑广播失败 message_id=%s: %s", msg.id, type(exc).__name__)
    return msg


async def delete_message(db: Session, message_id: str, user: User) -> Message:
    msg = db.get(Message, message_id)
    if not msg or msg.deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "消息不存在")
    ch = _require_channel(db, msg.channel_id)
    member = require_member(db, ch, user)
    if msg.author_id != user.id:
        order = {MemberRole.MEMBER: 0, MemberRole.ADMIN: 1, MemberRole.OWNER: 2}
        if order[member.role] < order[MemberRole.ADMIN]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")
    msg.deleted = True
    db.commit()
    db.refresh(msg)
    try:
        await get_bus().publish(
            msg.channel_id,
            {
                "type": "message_deleted",
                "id": msg.id,
                "channel_id": msg.channel_id,
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("消息删除广播失败 message_id=%s: %s", msg.id, type(exc).__name__)
    return msg
