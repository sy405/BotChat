"""频道管理"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..models.base import Channel, ChannelType, MemberRole, User
from ..schemas import ChannelCreate, ChannelOut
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