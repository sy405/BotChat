"""设备管理：登记、列表、确认授权、移除。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..models.base import Device, User
from ..schemas import DeviceOut, DeviceRegisterRequest
from .deps import get_current_user

router = APIRouter(prefix="/api/devices", tags=["devices"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.post("/register", response_model=DeviceOut, status_code=201)
def register_device(
    body: DeviceRegisterRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """登记当前设备。首台设备自动授权；后续设备待确认（pending）。"""
    existing = (
        db.query(Device)
        .filter(Device.user_id == user.id, Device.device_id == body.device_id)
        .first()
    )
    if existing:
        existing.device_name = body.device_name
        existing.last_seen_at = _now()
        db.commit()
        db.refresh(existing)
        return DeviceOut.model_validate(existing)

    # 决策 1：用户没有其他已授权设备时，本设备自动转正
    has_active = (
        db.query(Device)
        .filter(Device.user_id == user.id, Device.is_active.is_(True))
        .count()
        > 0
    )
    dev = Device(
        user_id=user.id,
        device_id=body.device_id,
        device_name=body.device_name,
        is_active=not has_active,
    )
    db.add(dev)
    db.commit()
    db.refresh(dev)
    return DeviceOut.model_validate(dev)


@router.get("", response_model=list[DeviceOut])
def list_devices(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return [
        DeviceOut.model_validate(d)
        for d in db.query(Device)
        .filter(Device.user_id == user.id)
        .order_by(Device.created_at)
        .all()
    ]


@router.post("/{device_id}/activate", response_model=DeviceOut)
def activate_device(
    device_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """决策 2：在已授权设备上确认待授权设备。"""
    dev = (
        db.query(Device)
        .filter(Device.user_id == user.id, Device.device_id == device_id)
        .first()
    )
    if not dev:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "设备不存在")
    dev.is_active = True
    db.commit()
    db.refresh(dev)
    return DeviceOut.model_validate(dev)


@router.delete("/{device_id}", status_code=204)
def remove_device(
    device_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """决策 3：移除（下线）某台设备。"""
    dev = (
        db.query(Device)
        .filter(Device.user_id == user.id, Device.device_id == device_id)
        .first()
    )
    if not dev:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "设备不存在")
    db.delete(dev)
    db.commit()
