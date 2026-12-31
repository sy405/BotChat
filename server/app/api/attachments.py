"""媒体附件：上传、下载、列表（明文存储，E2EE 附件预留 encrypted/key_meta）。"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..models.base import Attachment, Channel, User
from ..schemas import AttachmentOut
from ..services.messages import require_member
from .deps import get_current_user

router = APIRouter(prefix="/api/attachments", tags=["attachments"])

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "attachments"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# 单文件上限（整体上传阶段；分块上传接入后再放宽）
MAX_SIZE = 100 * 1024 * 1024


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.post("", response_model=AttachmentOut, status_code=201)
def upload_attachment(
    channel_id: str,
    file: UploadFile,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """上传附件（multipart）。当前为整体上传，分块/断点续传为后续增强。"""
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    require_member(db, ch, user)

    content = file.file.read()
    if not content:
        raise HTTPException(400, "文件为空")
    if len(content) > MAX_SIZE:
        raise HTTPException(413, "文件过大")

    att_id = uuid.uuid4().hex
    storage_path = DATA_DIR / f"{att_id}.bin"
    storage_path.write_bytes(content)

    att = Attachment(
        id=att_id,
        channel_id=channel_id,
        uploader_id=user.id,
        file_name=file.filename or "unnamed",
        size=len(content),
        mime_type=file.content_type,
        sha256=hashlib.sha256(content).hexdigest(),
        storage_path=str(storage_path),
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return AttachmentOut.model_validate(att)


@router.get("/channel/{channel_id}", response_model=list[AttachmentOut])
def list_attachments(
    channel_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    require_member(db, ch, user)
    return [
        AttachmentOut.model_validate(a)
        for a in db.query(Attachment)
        .filter(Attachment.channel_id == channel_id, Attachment.deleted.is_(False))
        .order_by(Attachment.created_at.desc())
        .limit(100)
        .all()
    ]


@router.get("/{attachment_id}")
def download_attachment(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    att = db.get(Attachment, attachment_id)
    if not att or att.deleted:
        raise HTTPException(404, "附件不存在")
    ch = db.get(Channel, att.channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    require_member(db, ch, user)
    if not Path(att.storage_path).exists():
        raise HTTPException(404, "附件文件缺失")
    return FileResponse(
        att.storage_path, filename=att.file_name, media_type=att.mime_type
    )
