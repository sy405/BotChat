"""公共依赖：当前用户、权限检查"""
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.security import decode_token
from ..models.base import Member, MemberRole, Server, User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "未登录")
    payload = decode_token(token, expected_type="access")
    if not payload or "sub" not in payload:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "令牌无效或已过期")
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户不存在或已禁用")
    # token_version 递增后（登出全部设备 / 改密 / 管理员撤销），旧 token 立即失效
    if int(payload.get("ver", -1)) != int(user.token_version):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "令牌已撤销，请重新登录")
    return user


def get_member(
    server_id: str,
    user: User,
    db: Session,
    min_role: MemberRole = MemberRole.MEMBER,
) -> Member:
    m = (
        db.query(Member)
        .filter(Member.server_id == server_id, Member.user_id == user.id)
        .first()
    )
    if not m:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "你不是该服务器的成员")
    order = {MemberRole.MEMBER: 0, MemberRole.ADMIN: 1, MemberRole.OWNER: 2}
    if order[m.role] < order[min_role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "权限不足")
    return m


def require_server(server_id: str, db: Session) -> Server:
    s = db.get(Server, server_id)
    if not s:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "服务器不存在")
    return s
