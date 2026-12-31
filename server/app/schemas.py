"""Pydantic 请求/响应模型"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .models.base import AccountType, ChannelType, MemberRole


# ---------- Auth ----------
class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    email: EmailStr | None = None
    display_name: str | None = Field(default=None, max_length=64)
    # 默认 invite 模式下必须提供；open 模式下可省略
    invite_code: str | None = Field(default=None, max_length=64)


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


# ---------- User ----------
class UserUpdate(BaseModel):
    """更新自己的资料。字段为 None 表示不修改；空字符串表示清空。"""
    display_name: str | None = Field(default=None, max_length=64)
    avatar_url: str | None = Field(default=None, max_length=512)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    display_name: str | None = None
    avatar_url: str | None = None
    account_type: AccountType
    created_at: datetime


# ---------- Server ----------
class ServerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None


class ServerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None = None
    owner_id: str
    is_public: bool
    created_at: datetime


# ---------- Member ----------
class MemberOut(BaseModel):
    user_id: str
    username: str
    display_name: str | None = None
    role: MemberRole
    member_code: str | None = None
    account_type: AccountType
    joined_at: datetime


# ---------- Channel ----------
class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    topic: str | None = None


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    server_id: str
    name: str
    topic: str | None = None
    channel_type: ChannelType
    position: int


# ---------- Message ----------
class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    client_msg_id: str | None = Field(default=None, max_length=64)
    attachment_id: str | None = Field(default=None, max_length=64)
    encrypted: bool = False


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    channel_id: str
    author_id: str
    content: str
    author_code: str | None = None
    attachment_id: str | None = None
    encrypted: bool = False
    created_at: datetime
    edited_at: datetime | None = None


# ---------- Invite ----------
class InviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    server_id: str
    max_uses: int
    uses: int
    expires_at: datetime | None = None


class JoinRequest(BaseModel):
    code: str


# ---------- Setup / 初始化 ----------
class SetupStatus(BaseModel):
    initialized: bool
    registration_mode: str
    single_server_mode: bool = True


class SetupOwnerRequest(BaseModel):
    token: str = Field(min_length=8, max_length=128)
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    email: EmailStr | None = None
    display_name: str | None = Field(default=None, max_length=64)
    server_name: str | None = Field(default=None, max_length=128)


# ---------- WebSocket 握手凭证 ----------
class WsTicketRequest(BaseModel):
    channel_id: str = Field(min_length=1, max_length=64)


class WsTicketOut(BaseModel):
    ticket: str
    channel_id: str
    expires_in: int


# ---------- 成员管理 ----------
class MemberUpdate(BaseModel):
    """None 表示不修改。停用是账号级操作，只有服务器 OWNER 可以执行。"""
    role: MemberRole | None = None
    is_active: bool | None = None


class TransferRequest(BaseModel):
    new_owner_id: str = Field(min_length=1, max_length=64)


class DmCreateRequest(BaseModel):
    peer_user_id: str = Field(min_length=1, max_length=64)


class MessageUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class PasswordChangeRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


# ---------- 设备管理 ----------
class DeviceRegisterRequest(BaseModel):
    device_id: str = Field(min_length=8, max_length=64)
    device_name: str = Field(min_length=1, max_length=64)


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    device_id: str
    device_name: str
    is_active: bool
    created_at: datetime
    last_seen_at: datetime


# ---------- 媒体附件 ----------
class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    channel_id: str
    uploader_id: str
    file_name: str
    size: int
    mime_type: str | None = None
    sha256: str | None = None
    encrypted: bool = False
    created_at: datetime


class UploadInitRequest(BaseModel):
    channel_id: str = Field(min_length=1, max_length=64)
    file_name: str = Field(min_length=1, max_length=256)
    size: int = Field(ge=1)
    mime_type: str | None = Field(default=None, max_length=128)


class UploadInitOut(BaseModel):
    upload_id: str
    chunk_size: int


class E2eePreKeyUpload(BaseModel):
    bundle: str = Field(min_length=1, max_length=10000)


class E2eePreKeyOut(BaseModel):
    user_id: str
    bundle: str
    updated_at: datetime


TokenResponse.model_rebuild()