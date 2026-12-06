"""WebSocket 路由：实时消息"""
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core.database import SessionLocal
from ..core.security import decode_token
from ..models.base import Channel, Member, Message, User
from .hub import hub

router = APIRouter()


@router.websocket("/ws/channel/{channel_id}")
async def channel_ws(ws: WebSocket, channel_id: str, token: str = ""):
    # 先握手再校验：Starlette 在 accept 之前 close 只会退化成 HTTP 403，
    # 客户端拿不到 4401/4403/4404 这些业务码。
    await ws.accept()

    # 安全：优先从 Authorization header 读取 token，避免 token 出现在 URL
    # 里被访问日志、代理日志记录。query 参数仅作向后兼容。
    if not token:
        auth = ws.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth[len("Bearer "):]

    payload = decode_token(token) if token else None
    if not payload or "sub" not in payload:
        await ws.close(code=4401, reason="unauthorized")
        return

    db = SessionLocal()
    try:
        user = db.get(User, payload["sub"])
        if not user:
            await ws.close(code=4401, reason="user not found")
            return
        ch = db.get(Channel, channel_id)
        if not ch:
            await ws.close(code=4404, reason="channel not found")
            return
        member = db.query(Member).filter(
            Member.server_id == ch.server_id, Member.user_id == user.id
        ).first()
        if not member:
            await ws.close(code=4403, reason="not a member")
            return
        user_id, user_name = user.id, (user.display_name or user.username)
        user_code = member.member_code
    finally:
        db.close()

    await hub.join(channel_id, ws)
    await ws.send_json({"type": "ready", "channel_id": channel_id, "online": hub.room_size(channel_id)})

    try:
        while True:
            raw = await ws.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json({"type": "error", "detail": "invalid json"})
                continue

            if data.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue

            if data.get("type") != "message":
                continue

            content = (data.get("content") or "").strip()
            if not content:
                continue
            if len(content) > 4000:
                await ws.send_json({"type": "error", "detail": "message too long"})
                continue

            client_msg_id = (data.get("client_msg_id") or "").strip() or None

            db = SessionLocal()
            try:
                # 幂等：同一 client_msg_id 已入库则跳过，不重复广播
                if client_msg_id:
                    dup = (
                        db.query(Message)
                        .filter(
                            Message.channel_id == channel_id,
                            Message.author_id == user_id,
                            Message.client_msg_id == client_msg_id,
                        )
                        .first()
                    )
                    if dup:
                        continue
                msg = Message(
                    channel_id=channel_id,
                    author_id=user_id,
                    content=content,
                    client_msg_id=client_msg_id,
                )
                db.add(msg)
                db.commit()
                db.refresh(msg)
                out = {
                    "type": "message",
                    "id": msg.id,
                    "channel_id": channel_id,
                    "author_id": user_id,
                    "author_name": user_name,
                    "author_code": user_code,
                    "content": content,
                    "created_at": msg.created_at.isoformat(),
                }
            finally:
                db.close()

            await hub.broadcast(channel_id, out)
    except WebSocketDisconnect:
        pass
    finally:
        await hub.leave(channel_id, ws)