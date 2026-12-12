"""WebSocket 一次性握手凭证的消费记录（数据库存储，跨 Worker 一致）。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models.base import WsTicketUse


def consume_ticket(db: Session, jti: str, expires_at: datetime) -> bool:
    """登记 ticket 已使用；重复使用返回 False。"""
    now = datetime.utcnow()
    db.query(WsTicketUse).filter(WsTicketUse.expires_at < now).delete()
    db.add(WsTicketUse(jti=jti, expires_at=expires_at.replace(tzinfo=None)))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
