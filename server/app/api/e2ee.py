"""E2EE prekey bundle：上传 / 获取。"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..models.base import E2eePreKey, User
from ..schemas import E2eePreKeyOut, E2eePreKeyUpload
from .deps import get_current_user

router = APIRouter(prefix="/api/e2ee", tags=["e2ee"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.put("/prekey", response_model=E2eePreKeyOut)
def upload_prekey(
    body: E2eePreKeyUpload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.get(E2eePreKey, user.id)
    if row is None:
        row = E2eePreKey(user_id=user.id, bundle=body.bundle)
        db.add(row)
    else:
        row.bundle = body.bundle
        row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return E2eePreKeyOut(user_id=row.user_id, bundle=row.bundle, updated_at=row.updated_at)


@router.get("/prekey/{user_id}", response_model=E2eePreKeyOut)
def get_prekey(
    user_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.get(E2eePreKey, user_id)
    if row is None:
        raise HTTPException(404, "无 prekey bundle")
    return E2eePreKeyOut(user_id=row.user_id, bundle=row.bundle, updated_at=row.updated_at)
