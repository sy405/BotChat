"""ORM 模型"""
import enum
import secrets
import string
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.database import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AccountType(str, enum.Enum):
    OWNER = "owner"
    USER = "user"
    BOT = "bot"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    account_type: Mapped[AccountType] = mapped_column(Enum(AccountType), default=AccountType.USER)
    display_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # 递增后所有旧 JWT 立即失效（登出全部设备 / 密码变更时使用）
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    memberships: Mapped[list["Member"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Server(Base):
    __tablename__ = "servers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"))
    allow_registration: Mapped[bool] = mapped_column(Boolean, default=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    owner: Mapped["User"] = relationship(foreign_keys=[owner_id])
    members: Mapped[list["Member"]] = relationship(back_populates="server", cascade="all, delete-orphan")
    channels: Mapped[list["Channel"]] = relationship(back_populates="server", cascade="all, delete-orphan")


class MemberRole(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class Member(Base):
    __tablename__ = "members"
    __table_args__ = (UniqueConstraint("server_id", "user_id", name="uq_member"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    server_id: Mapped[str] = mapped_column(String(32), ForeignKey("servers.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[MemberRole] = mapped_column(Enum(MemberRole), default=MemberRole.MEMBER)
    # 服务器内唯一成员 ID：普通成员 C-、管理员/服主 O-、机器人 Bot-
    member_code: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    server: Mapped["Server"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship(back_populates="memberships")


# 去掉易混淆字符 0 O 1 I，保证 ID 易读易抄
_MEMBER_CODE_ALPHABET = "".join(
    c for c in string.ascii_uppercase + string.digits if c not in "0O1I"
)


def generate_member_code(prefix: str) -> str:
    """生成一个形如 C-8F3K2A / O-4D9X2P / Bot-XXXXXX 的成员 ID。"""
    suffix = "".join(secrets.choice(_MEMBER_CODE_ALPHABET) for _ in range(6))
    return f"{prefix}-{suffix}"


def member_code_prefix(account_type: AccountType, role: MemberRole) -> str:
    """按账号类型与角色决定成员 ID 前缀。"""
    if account_type == AccountType.BOT:
        return "Bot"
    if role in (MemberRole.OWNER, MemberRole.ADMIN):
        return "O"
    return "C"


class ChannelType(str, enum.Enum):
    TEXT = "text"
    DM = "dm"


class Channel(Base):
    __tablename__ = "channels"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    server_id: Mapped[str] = mapped_column(String(32), ForeignKey("servers.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    topic: Mapped[str | None] = mapped_column(Text, nullable=True)
    channel_type: Mapped[ChannelType] = mapped_column(Enum(ChannelType), default=ChannelType.TEXT)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    server: Mapped["Server"] = relationship(back_populates="channels")
    messages: Mapped[list["Message"]] = relationship(back_populates="channel", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("channel_id", "author_id", "client_msg_id", name="uq_message_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    channel_id: Mapped[str] = mapped_column(String(32), ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # 客户端生成的消息幂等键；同一作者同一频道内重复提交会返回已有消息
    client_msg_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # 附件引用（可选）：消息可引用一个附件（MEDIA_PROTOCOL.md）
    attachment_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("attachments.id", ondelete="SET NULL"), nullable=True, index=True)
    # E2EE 密文标记：content 为密文（base64）时为 True，服务端不解密
    encrypted: Mapped[bool] = mapped_column(Boolean, default=False)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)

    channel: Mapped["Channel"] = relationship(back_populates="messages")
    author: Mapped["User"] = relationship()


class WsTicketUse(Base):
    """已消费的 WebSocket ticket（防重放）。"""

    __tablename__ = "ws_ticket_uses"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class AppState(Base):
    """实例级状态（单行，id=1）：初始化标记与一次性初始化令牌。"""

    __tablename__ = "app_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    initialized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    setup_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    setup_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    server_id: Mapped[str] = mapped_column(String(32), ForeignKey("servers.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"))
    max_uses: Mapped[int] = mapped_column(Integer, default=0)  # 0 = 无限
    uses: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Device(Base):
    """用户设备：设备管理 + 为 E2EE 密钥分发预留公钥字段。

    is_active 表示该设备是否已被授权。首台设备自动授权；后续设备默认
    待确认（pending），由用户在已授权设备上手动确认或移除。
    """

    __tablename__ = "devices"
    __table_args__ = (UniqueConstraint("user_id", "device_id", name="uq_device"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # 客户端生成的稳定设备标识（如安装时生成的 UUID）
    device_id: Mapped[str] = mapped_column(String(64), index=True)
    device_name: Mapped[str] = mapped_column(String(64))
    # 设备公钥（Ed25519），E2EE 阶段使用；阶段 2 先可空预留
    public_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    user: Mapped["User"] = relationship()


class ChannelMember(Base):
    """频道成员：DM 频道的两个参与者；TEXT 频道不使用此表。"""

    __tablename__ = "channel_members"
    __table_args__ = (UniqueConstraint("channel_id", "user_id", name="uq_channel_member"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    channel_id: Mapped[str] = mapped_column(String(32), ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Attachment(Base):
    """媒体附件（图片/视频/文件）。当前为明文存储；E2EE 附件预留 encrypted/key_meta。"""

    __tablename__ = "attachments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    channel_id: Mapped[str] = mapped_column(String(32), ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    uploader_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(256))
    size: Mapped[int] = mapped_column(Integer, default=0)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # E2EE 预留：文件加密标记与密钥元数据（阶段 6 后续）
    encrypted: Mapped[bool] = mapped_column(Boolean, default=False)
    key_meta: Mapped[str | None] = mapped_column(Text, nullable=True)
    storage_path: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)

    channel: Mapped["Channel"] = relationship()


class E2eePreKey(Base):
    """E2EE prekey bundle 存储：每用户一行，存序列化的公钥 bundle（不含私钥）。"""

    __tablename__ = "e2ee_prekeys"

    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    bundle: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)