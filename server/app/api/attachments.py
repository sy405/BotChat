"""媒体附件：上传、下载、列表（明文存储，E2EE 附件预留 encrypted/key_meta）。"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..models.base import Attachment, Channel, User
from ..schemas import AttachmentOut, UploadInitOut, UploadInitRequest
from ..services.messages import require_member
from .deps import get_current_user

router = APIRouter(prefix="/api/attachments", tags=["attachments"])

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "attachments"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# 单文件上限（整体上传阶段；分块上传接入后再放宽）
MAX_SIZE = 100 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024  # 1MB

# 分块上传会话（单 worker 内存态；断点续传的持久化后续增强）
_uploads: dict[str, dict] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.post("/init", response_model=UploadInitOut, status_code=201)
def init_upload(
    body: UploadInitRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ch = db.get(Channel, body.channel_id)
    if not ch:
        raise HTTPException(404, "频道不存在")
    require_member(db, ch, user)
    if body.size > MAX_SIZE:
        raise HTTPException(413, "文件过大")
    upload_id = uuid.uuid4().hex
    _uploads[upload_id] = {
        "channel_id": body.channel_id,
        "uploader_id": user.id,
        "file_name": body.file_name,
        "size": body.size,
        "mime_type": body.mime_type,
        "chunks": {},
    }
    return UploadInitOut(upload_id=upload_id, chunk_size=CHUNK_SIZE)


@router.put("/upload/{upload_id}/{chunk_index}", status_code=204)
async def upload_chunk(
    upload_id: str,
    chunk_index: int,
    request: Request,
    user: User = Depends(get_current_user),
):
    session = _uploads.get(upload_id)
    if not session:
        raise HTTPException(404, "上传会话不存在或已过期")
    if session["uploader_id"] != user.id:
        raise HTTPException(403, "无权访问该上传会话")
    data = await request.body()
    if not data:
        raise HTTPException(400, "分块为空")
    session["chunks"][chunk_index] = data


@router.post("/upload/{upload_id}/complete", response_model=AttachmentOut, status_code=201)
def complete_upload(
    upload_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _uploads.pop(upload_id, None)
    if not session:
        raise HTTPException(404, "上传会话不存在或已过期")
    if session["uploader_id"] != user.id:
        raise HTTPException(403, "无权访问该上传会话")
    chunks = [session["chunks"][i] for i in sorted(session["chunks"])]
    if not chunks:
        raise HTTPException(400, "没有上传任何分块")
    content = b"".join(chunks)
    if len(content) != session["size"]:
        raise HTTPException(
            400, f"文件大小不匹配：期望 {session['size']}，实际 {len(content)}"
        )

    att_id = uuid.uuid4().hex
    storage_path = DATA_DIR / f"{att_id}.bin"
    storage_path.write_bytes(content)

    att = Attachment(
        id=att_id,
        channel_id=session["channel_id"],
        uploader_id=session["uploader_id"],
        file_name=session["file_name"],
        size=len(content),
        mime_type=session["mime_type"],
        sha256=hashlib.sha256(content).hexdigest(),
        storage_path=str(storage_path),
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return AttachmentOut.model_validate(att)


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
