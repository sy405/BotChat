"""WebSocket 路由：Header 认证或一次性 ticket，消息统一走 MessageService。"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import SessionLocal
from ..core.rate_limit import limiters
from ..core.security import decode_token
from ..core.tickets import consume_ticket
from ..models.base import Channel, ChannelMember, ChannelType, Member, User
from ..services.messages import create_message
from .hub import hub

router = APIRouter()
settings = get_settings()
logger = logging.getLogger(__name__)

CLOSE_UNAUTHORIZED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_NOT_FOUND = 4404
CLOSE_IDLE_TIMEOUT = 4408
CLOSE_TOO_MANY = 4429


def _extract_token(ws: WebSocket) -> tuple[str, str]:
    auth = ws.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[len("Bearer "):].strip(), "header"
    # 只接受短时一次性 ticket；不再接受长期 JWT 放在 URL query 中
    ticket = ws.query_params.get("ticket", "")
    if ticket:
        return ticket, "ticket"
    return "", ""


async def _reject(ws: WebSocket, code: int, reason: str) -> None:
    try:
        await ws.close(code=code, reason=reason)
    except Exception:  # noqa: BLE001
        pass


@router.websocket("/ws/channel/{channel_id}")
async def channel_ws(ws: WebSocket, channel_id: str):
    # 先 accept 再 close，客户端才能拿到 44xx 业务码而不是 HTTP 403
    await ws.accept()

    token, source = _extract_token(ws)
    payload = decode_token(token, expected_type=None) if token else None
    if not payload or "sub" not in payload:
        await _reject(ws, CLOSE_UNAUTHORIZED, "unauthorized")
        return

    typ = payload.get("typ")
    if source == "ticket" and typ != "ws_ticket":
        await _reject(ws, CLOSE_UNAUTHORIZED, "ticket required")
        return
    if source == "header" and typ not in ("access", "ws_ticket"):
        await _reject(ws, CLOSE_UNAUTHORIZED, "unauthorized")
        return
    if typ == "ws_ticket" and payload.get("ch") != channel_id:
        await _reject(ws, CLOSE_UNAUTHORIZED, "ticket channel mismatch")
        return

    db: Session = SessionLocal()
    try:
        if typ == "ws_ticket":
            jti = payload.get("jti", "")
            exp = payload.get("exp")
            if not jti or not exp or not consume_ticket(
                db, jti, datetime.fromtimestamp(exp, tz=timezone.utc)
            ):
                await _reject(ws, CLOSE_UNAUTHORIZED, "ticket already used")
                return

        user = db.get(User, payload["sub"])
        if not user or not user.is_active:
            await _reject(ws, CLOSE_UNAUTHORIZED, "user not found or disabled")
            return
        if int(payload.get("ver", -1)) != int(user.token_version):
            await _reject(ws, CLOSE_UNAUTHORIZED, "token revoked")
            return
        ch = db.get(Channel, channel_id)
        if not ch:
            await _reject(ws, CLOSE_NOT_FOUND, "channel not found")
            return
        member = (
            db.query(Member)
            .filter(Member.server_id == ch.server_id, Member.user_id == user.id)
            .first()
        )
        if not member:
            await _reject(ws, CLOSE_FORBIDDEN, "not a member")
            return
        # DM 频道：必须是参与者
        if ch.channel_type == ChannelType.DM:
            cm = (
                db.query(ChannelMember)
                .filter(ChannelMember.channel_id == ch.id, ChannelMember.user_id == user.id)
                .first()
            )
            if not cm:
                await _reject(ws, CLOSE_FORBIDDEN, "not a dm participant")
                return
        user_id = user.id
        user_name = user.display_name or user.username
        user_code = member.member_code
    finally:
        db.close()

    if hub.user_connection_count(user_id) >= settings.max_ws_connections_per_user:
        await _reject(ws, CLOSE_TOO_MANY, "too many connections")
        return

    await hub.join(channel_id, ws, user_id)
    await ws.send_json({
        "type": "ready",
        "channel_id": channel_id,
        "online": hub.room_size(channel_id),
    })

    limiter = limiters.get("ws_message", settings.message_rate_limit_per_minute)

    try:
        while True:
            try:
                raw = await asyncio.wait_for(
                    ws.receive_text(), timeout=settings.ws_idle_timeout_seconds
                )
            except asyncio.TimeoutError:
                await _reject(ws, CLOSE_IDLE_TIMEOUT, "idle timeout")
                break

            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json({"type": "error", "detail": "invalid json"})
                continue

            if not isinstance(data, dict):
                await ws.send_json({"type": "error", "detail": "invalid event"})
                continue

            if data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue

            if data.get("type") != "message":
                await ws.send_json({"type": "error", "detail": "unsupported event"})
                continue

            if not limiter.allow(user_id):
                await ws.send_json({"type": "error", "detail": "发送过于频繁"})
                continue

            content = str(data.get("content") or "")
            client_msg_id = str(data.get("client_msg_id") or "")[:64] or None
            attachment_id = str(data.get("attachment_id") or "")[:64] or None
            encrypted = bool(data.get("encrypted") or False)

            db = SessionLocal()
            try:
                # 每次发送都重新确认账号与成员关系（停用 / 踢出立即生效）
                current = db.get(User, user_id)
                if not current or not current.is_active:
                    await _reject(ws, CLOSE_UNAUTHORIZED, "account disabled")
                    break
                if int(payload.get("ver", -1)) != int(current.token_version):
                    await _reject(ws, CLOSE_UNAUTHORIZED, "token revoked")
                    break
                ch = db.get(Channel, channel_id)
                member = (
                    db.query(Member)
                    .filter(Member.server_id == ch.server_id, Member.user_id == user_id)
                    .first()
                ) if ch else None
                if not ch or not member:
                    await _reject(ws, CLOSE_FORBIDDEN, "not a member")
                    break

                msg, _created = await create_message(
                    db, channel_id, current, content, client_msg_id, attachment_id, encrypted
                )
            except Exception as exc:  # noqa: BLE001
                status_code = getattr(exc, "status_code", None)
                detail = getattr(exc, "detail", None) or "消息发送失败"
                if status_code == 422:
                    await ws.send_json({"type": "error", "detail": detail})
                    continue
                logger.warning("WS 消息处理失败 user=%s channel=%s: %s", user_id, channel_id, type(exc).__name__)
                await ws.send_json({"type": "error", "detail": detail})
                continue
            finally:
                db.close()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.leave(channel_id, ws)
