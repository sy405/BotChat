"""服务器（Server）管理"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.member_code import allocate_member_code
from ..models.base import Channel, ChannelType, Member, MemberRole, Server, User
from ..schemas import ChannelOut, MemberOut, ServerCreate, ServerOut
from .deps import get_current_user, get_member

router = APIRouter(prefix="/api/servers", tags=["servers"])
settings = get_settings()


@router.post("", response_model=ServerOut, status_code=201)
def create_server(
    body: ServerCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owned = db.query(Server).filter(Server.owner_id == user.id).count()
    if owned >= settings.max_servers_per_user:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "服务器数量已达上限")

    srv = Server(name=body.name, description=body.description, owner_id=user.id)
    db.add(srv)
    db.commit()
    db.refresh(srv)

    db.add(Member(
        server_id=srv.id,
        user_id=user.id,
        role=MemberRole.OWNER,
        member_code=allocate_member_code(db, srv.id, user.account_type, MemberRole.OWNER),
    ))
    db.add(Channel(server_id=srv.id, name="general", topic="默认频道", channel_type=ChannelType.TEXT, position=0))
    db.commit()
    db.refresh(srv)
    return ServerOut.model_validate(srv)


@router.get("", response_model=list[ServerOut])
def list_my_servers(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ids = [m.server_id for m in db.query(Member).filter(Member.user_id == user.id).all()]
    if not ids:
        return []
    return [ServerOut.model_validate(s) for s in db.query(Server).filter(Server.id.in_(ids)).all()]


@router.get("/{server_id}", response_model=ServerOut)
def get_server(
    server_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_member(server_id, user, db)
    srv = db.get(Server, server_id)
    if not srv:
        raise HTTPException(404, "服务器不存在")
    return ServerOut.model_validate(srv)


@router.get("/{server_id}/members", response_model=list[MemberOut])
def list_members(
    server_id: str,
    q: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """列出服务器成员；q 可按用户名、昵称或成员 ID（C-/O-/Bot- 前缀）搜索。"""
    get_member(server_id, user, db)
    qry = (
        db.query(Member, User)
        .join(User, User.id == Member.user_id)
        .filter(Member.server_id == server_id)
    )
    if q and q.strip():
        like = f"%{q.strip()}%"
        qry = qry.filter(
            or_(
                User.username.ilike(like),
                User.display_name.ilike(like),
                Member.member_code.ilike(like),
            )
        )
    rows = qry.order_by(Member.joined_at).all()
    return [
        MemberOut(
            user_id=u.id,
            username=u.username,
            display_name=u.display_name,
            role=m.role,
            member_code=m.member_code,
            account_type=u.account_type,
            joined_at=m.joined_at,
        )
        for m, u in rows
    ]


@router.get("/{server_id}/channels", response_model=list[ChannelOut])
def list_channels(
    server_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_member(server_id, user, db)
    chs = db.query(Channel).filter(Channel.server_id == server_id).order_by(Channel.position).all()
    return [ChannelOut.model_validate(c) for c in chs]


@router.delete("/{server_id}", status_code=204)
def delete_server(
    server_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    srv = db.get(Server, server_id)
    if not srv:
        raise HTTPException(404, "服务器不存在")
    if srv.owner_id != user.id:
        raise HTTPException(403, "只有服务器所有者可以删除")
    db.delete(srv)
    db.commit()