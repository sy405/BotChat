"""Bot 账号：让外部 AI（AstrBot 等）以 bot 身份接入频道。

设计：Bot 本质上就是一个 account_type=bot 的普通用户，
因此可以直接复用现有的 REST 与 WebSocket 通道，不需要新协议。
只有服务器 admin 以上才能创建 Bot。
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.member_code import allocate_member_code
from ..core.security import create_access_token, hash_password
from ..models.base import AccountType, Member, MemberRole, Server, User
from .deps import get_current_user, get_member

router = APIRouter(prefix="/api/bots", tags=["bots"])


class BotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32, description="显示名，如 爱丽丝")
    server_id: str
    username: str | None = Field(default=None, max_length=32, description="可选，默认自动生成")
    description: str | None = None


class BotOut(BaseModel):
    bot_id: str
    username: str
    display_name: str
    access_token: str
    token_type: str = "bearer"
    server_id: str
    ws_url: str


class BotInfo(BaseModel):
    bot_id: str
    username: str
    display_name: str
    server_ids: list[str]


@router.post("", response_model=BotOut, status_code=201)
def create_bot(
    body: BotCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建一个 Bot 账号并加入指定服务器。需要该服务器的 admin 或 owner。"""
    get_member(body.server_id, user, db, MemberRole.ADMIN)

    srv = db.get(Server, body.server_id)
    if not srv:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "服务器不存在")

    username = body.username or f"bot_{body.name}_{secrets.token_hex(3)}"
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "该 Bot 用户名已被占用")

    # Bot 不用于登录，密码设为随机值
    bot = User(
        username=username,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        display_name=body.name,
        account_type=AccountType.BOT,
        is_active=True,
    )
    db.add(bot)
    db.commit()
    db.refresh(bot)

    db.add(Member(
        server_id=srv.id,
        user_id=bot.id,
        role=MemberRole.MEMBER,
        member_code=allocate_member_code(db, srv.id, bot.account_type, MemberRole.MEMBER),
    ))
    db.commit()

    token = create_access_token(bot.id)
    return BotOut(
        bot_id=bot.id,
        username=bot.username,
        display_name=bot.display_name or bot.username,
        access_token=token,
        server_id=srv.id,
        # 长期 JWT 不再放进 URL：连接时用 Authorization: Bearer 或先用
        # POST /api/ws/ticket 换取一次性 ticket
        ws_url="/ws/channel/{channel_id}",
    )


@router.get("", response_model=list[BotInfo])
def list_bots(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """列出我所在服务器里的所有 Bot。"""
    my_servers = [m.server_id for m in db.query(Member).filter(Member.user_id == user.id)]
    if not my_servers:
        return []

    rows = (
        db.query(Member, User)
        .join(User, User.id == Member.user_id)
        .filter(Member.server_id.in_(my_servers), User.account_type == AccountType.BOT)
        .all()
    )

    result: dict[str, BotInfo] = {}
    for member, bot in rows:
        item = result.get(bot.id)
        if item is None:
            result[bot.id] = BotInfo(
                bot_id=bot.id,
                username=bot.username,
                display_name=bot.display_name or bot.username,
                server_ids=[member.server_id],
            )
        else:
            item.server_ids.append(member.server_id)
    return list(result.values())


@router.delete("/{bot_id}", status_code=204)
def delete_bot(
    bot_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除 Bot（同时移除其成员关系）。需要共同所在服务器的 admin 权限。"""
    bot = db.get(User, bot_id)
    if not bot or bot.account_type != AccountType.BOT:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bot 不存在")

    memberships = db.query(Member).filter(Member.user_id == bot.id).all()
    if not memberships:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bot 不在任何服务器")

    allowed = False
    for m in memberships:
        try:
            get_member(m.server_id, user, db, MemberRole.ADMIN)
            allowed = True
            break
        except HTTPException:
            continue
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")

    db.delete(bot)
    db.commit()
