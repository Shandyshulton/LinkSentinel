import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.deps import general_rate_limit, get_owner_id
from app.schemas.setting import SettingResponse, SettingUpdate
from app.services import preferences

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingResponse, dependencies=[Depends(general_rate_limit)])
def read_settings(
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> SettingResponse:
    """Preferensi perangkat ini. Default dikembalikan tanpa INSERT (lazy)."""
    return preferences.get_settings(db, uuid.UUID(owner_id))


@router.patch("", response_model=SettingResponse, dependencies=[Depends(general_rate_limit)])
def update_settings(
    payload: SettingUpdate,
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> SettingResponse:
    """Ubah preferensi perangkat ini secara parsial via UPSERT atomik."""
    return preferences.update_settings(db, uuid.UUID(owner_id), payload)
