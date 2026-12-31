"""服务器（Server）管理：创建、成员与权限。"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.database import get_db
from ..core.member_code import allocate_member_code
from ..models.base import Channel, ChannelType, Member, MemberRole, Server, User
from ..schemas import ChannelOut, MemberOut, MemberUpdate, ServerCreate, ServerOut, TransferRequest
from ..websocket.hub import hub
from .deps import get_current_user, get_member

router = APIRouter(prefix="/api/servers", tags=["servers"])
settings = get_settings()

_ROLE_ORDER = {MemberRole.MEMBER: 0, MemberRole.ADMIN: 1, MemberRole.OWNER: 2}


def _unique_server(db: Session) -> Server | None:
    """独立实例架构：实例内只有一个服务器（按创建时间保留最早的一个）。"""
    return db.query(Server).order_by(Server.created_at.asc()).first()


@router.post("", response_model=ServerOut, status_code=201)
def create_server(
    body: ServerCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if settings.single_server_mode:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "本实例采用独立账号架构：一个实例只有一个服务器。"
            "客户端请通过“添加服务器”连接其他实例。",
        )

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
    if settings.single_server_mode:
        srv = _unique_server(db)
        if not srv:
            return []
        member = (
            db.query(Member)
            .filter(Member.server_id == srv.id, Member.user_id == user.id)
            .first()
        )
        return [ServerOut.model_validate(srv)] if member else []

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


@router.patch("/{server_id}/members/{user_id}", response_model=MemberOut)
async def update_member(
    server_id: str,
    user_id: str,
    body: MemberUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """修改成员角色或停用账号。规则：
    - 只有服务器 OWNER 能设置/取消管理员；
    - 不能修改 OWNER（含自己）；
    - 不能停用自己，也不能移除最后一个 OWNER；
    - 普通管理员只能管理 MEMBER。
    """
    actor = get_member(server_id, user, db)
    target = db.query(Member).filter(
        Member.server_id == server_id, Member.user_id == user_id
    ).first()
    if not target:
        raise HTTPException(404, "成员不存在")
    target_user = db.get(User, target.user_id)
    if not target_user:
        raise HTTPException(404, "成员不存在")

    if target.role == MemberRole.OWNER:
        raise HTTPException(403, "不能修改服务器所有者")
    if target_user.id == user.id:
        raise HTTPException(403, "不能修改自己的成员状态")

    if body.role is not None:
        if body.role == MemberRole.OWNER:
            raise HTTPException(403, "不能通过该接口转移所有权")
        if actor.role != MemberRole.OWNER:
            raise HTTPException(403, "只有服务器所有者可以调整角色")
        target.role = body.role
        # 角色变化后成员 ID 前缀跟着变（不强制，保留原 ID 更稳定）
    if body.is_active is not None:
        if actor.role != MemberRole.OWNER:
            raise HTTPException(403, "只有服务器所有者可以停用账号")
        if body.is_active is False and target.role == MemberRole.OWNER:
            raise HTTPException(403, "不能停用所有者")
        target_user.is_active = body.is_active
        if not body.is_active:
            target_user.token_version += 1
            await hub.close_user(target_user.id, code=4401, reason="account disabled")

    db.commit()
    db.refresh(target)
    db.refresh(target_user)
    return MemberOut(
        user_id=target_user.id,
        username=target_user.username,
        display_name=target_user.display_name,
        role=target.role,
        member_code=target.member_code,
        account_type=target_user.account_type,
        joined_at=target.joined_at,
    )


@router.delete("/{server_id}/members/{user_id}", status_code=204)
async def remove_member(
    server_id: str,
    user_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """踢出成员：管理员可以踢出普通成员；只有 OWNER 能踢出管理员。"""
    actor = get_member(server_id, user, db)
    if actor.role == MemberRole.MEMBER:
        raise HTTPException(403, "权限不足")
    target = db.query(Member).filter(
        Member.server_id == server_id, Member.user_id == user_id
    ).first()
    if not target:
        raise HTTPException(404, "成员不存在")
    if target.user_id == user.id:
        raise HTTPException(403, "不能踢出自己")
    if target.role == MemberRole.OWNER:
        raise HTTPException(403, "不能踢出服务器所有者")
    if target.role == MemberRole.ADMIN and actor.role != MemberRole.OWNER:
        raise HTTPException(403, "只有所有者可以移除管理员")

    db.delete(target)
    db.commit()
    await hub.close_user(user_id, code=4403, reason="removed from server")


@router.post("/{server_id}/transfer", response_model=ServerOut)
def transfer_ownership(
    server_id: str,
    body: TransferRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """转移所有权：原 OWNER 降级为普通成员（决策基线第 3 条）。

    原子完成：Server.owner_id 更新 + 原 owner 降级 + 新 owner 升任。
    """
    srv = db.get(Server, server_id)
    if not srv:
        raise HTTPException(404, "服务器不存在")
    actor = get_member(server_id, user, db)
    if actor.role != MemberRole.OWNER:
        raise HTTPException(403, "只有服务器所有者可以转移所有权")
    if body.new_owner_id == user.id:
        raise HTTPException(400, "不能转移给自己")

    target = (
        db.query(Member)
        .filter(Member.server_id == server_id, Member.user_id == body.new_owner_id)
        .first()
    )
    if not target:
        raise HTTPException(404, "目标成员不存在")

    old_owner_id = srv.owner_id
    srv.owner_id = body.new_owner_id

    # 原 owner 降级为普通成员（决策基线第 3 条）
    old_owner_member = (
        db.query(Member)
        .filter(Member.server_id == server_id, Member.user_id == old_owner_id)
        .first()
    )
    if old_owner_member:
        old_owner_member.role = MemberRole.MEMBER

    # 新 owner 升任
    target.role = MemberRole.OWNER

    db.commit()
    db.refresh(srv)
    return ServerOut.model_validate(srv)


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
    if settings.single_server_mode:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "本实例采用独立账号架构，不能删除唯一的服务器；"
            "如需停用实例，请直接在服务器主机上停止服务并处理数据。",
        )
    db.delete(srv)
    db.commit()
