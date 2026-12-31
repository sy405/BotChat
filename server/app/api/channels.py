"""频道管理"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..models.base import Channel, ChannelMember, ChannelType, Member, MemberRole, User
from ..schemas import ChannelCreate, ChannelOut, DmCreateRequest
from .deps import get_current_user, get_member

router = APIRouter(prefix="/api/channels", tags=["channels"])


@router.post("/server/{server_id}", response_model=ChannelOut, status_code=201)
def create_channel(
    server_id: str,
    body: ChannelCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_member(server_id, user, db, MemberRole.ADMIN)
    pos = db.query(Channel).filter(Channel.server_id == server_id).count()
    ch = Channel(
        server_id=server_id,
        name=body.name,
        topic=body.topic,
        channel_type=ChannelType.TEXT,
        position=pos,
    )
    db.add(ch)
    db.commit()
    db.refresh(ch)
    return ChannelOut.model_validate(ch)


@router.post("/dm", response_model=ChannelOut, status_code=201)
def create_or_get_dm(
    body: DmCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建或获取与某人的私聊频道（单实例架构下自动定位共同服务器）。"""
    if body.peer_user_id == user.id:
        raise HTTPException(400, "不能和自己私聊")

    # 单实例：定位用户所属的服务器
    my_member = db.query(Member).filter(Member.user_id == user.id).first()
    if not my_member:
        raise HTTPException(403, "你不是任何服务器的成员")
    server_id = my_member.server_id

    peer_member = (
        db.query(Member)
        .filter(Member.server_id == server_id, Member.user_id == body.peer_user_id)
        .first()
    )
    if not peer_member:
        raise HTTPException(404, "对方不是该服务器的成员")

    # 查找已存在的两人 DM 频道
    existing = (
        db.query(Channel)
        .join(ChannelMember, ChannelMember.channel_id == Channel.id)
        .filter(
            Channel.server_id == server_id,
            Channel.channel_type == ChannelType.DM,
            ChannelMember.user_id.in_([user.id, body.peer_user_id]),
        )
        .group_by(Channel.id)
        .having(func.count(ChannelMember.user_id) == 2)
        .first()
    )
    if existing:
        return ChannelOut.model_validate(existing)

    ch = Channel(
        server_id=server_id,
        name=f"dm-{user.id}-{body.peer_user_id}",
        channel_type=ChannelType.DM,
        position=0,
    )
    db.add(ch)
    db.flush()
    db.add(ChannelMember(channel_id=ch.id, user_id=user.id))
    db.add(ChannelMember(channel_id=ch.id, user_id=body.peer_user_id))
    db.commit()
    db.refresh(ch)
    return ChannelOut.model_validate(ch)


@router.get("/{channel_id}", response_model=ChannelOut)
def get_channel(
    channel_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    get_member(ch.server_id, user, db)
    return ChannelOut.model_validate(ch)


@router.delete("/{channel_id}", status_code=204)
def delete_channel(
    channel_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    get_member(ch.server_id, user, db, MemberRole.ADMIN)
    db.delete(ch)
    db.commit()