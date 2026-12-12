"""WebSocket 握手凭证：短时、单次、绑定用户与频道。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.security import create_ws_ticket
from ..models.base import Channel, Member, User
from ..schemas import WsTicketOut, WsTicketRequest
from .deps import get_current_user

router = APIRouter(prefix="/api/ws", tags=["websocket"])
settings = get_settings()


@router.post("/ticket", response_model=WsTicketOut)
def create_ticket(
    body: WsTicketRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """为浏览器等无法设置握手 Header 的客户端签发一次性 ticket。"""
    ch = db.get(Channel, body.channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    member = (
        db.query(Member)
        .filter(Member.server_id == ch.server_id, Member.user_id == user.id)
        .first()
    )
    if not member:
        raise HTTPException(403, "你不是该服务器的成员")
    ticket = create_ws_ticket(user.id, ch.id, user.token_version)
    return WsTicketOut(
        ticket=ticket,
        channel_id=ch.id,
        expires_in=settings.ws_ticket_expire_seconds,
    )
