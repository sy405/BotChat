"""认证路由"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.member_code import allocate_member_code
from ..core.security import create_access_token, hash_password, verify_password
from ..models.base import AccountType, Channel, ChannelType, Member, MemberRole, Server, User
from ..schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut, UserUpdate
from .deps import get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    """注册普通用户。第一个注册的人自动成为服务器所有者。"""
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已被占用")
    if body.email and db.query(User).filter(User.email == body.email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "邮箱已被占用")

    is_first = db.query(User).count() == 0
    user = User(
        username=body.username,
        email=body.email,
        password_hash=hash_password(body.password),
        display_name=body.display_name or body.username,
        account_type=AccountType.OWNER if is_first else AccountType.USER,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # 第一个用户：自动创建默认服务器
    if is_first:
        srv = Server(
            name=f"{user.display_name or user.username} 的服务器",
            description="默认服务器",
            owner_id=user.id,
            allow_registration=False,
        )
        db.add(srv)
        db.commit()
        db.refresh(srv)
        db.add(Member(
            server_id=srv.id,
            user_id=user.id,
            role=MemberRole.OWNER,
            member_code=allocate_member_code(db, srv.id, user.account_type, MemberRole.OWNER),
        ))
        db.add(Channel(server_id=srv.id, name="general", topic="默认频道",
                       channel_type=ChannelType.TEXT, position=0))
        db.commit()

    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已被禁用")

    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut)
def update_me(
    body: UserUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """更新昵称 / 头像。None 表示不修改，空字符串表示清空。"""
    if body.display_name is not None:
        user.display_name = body.display_name.strip() or None
    if body.avatar_url is not None:
        user.avatar_url = body.avatar_url.strip() or None
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)