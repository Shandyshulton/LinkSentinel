"""Preferensi per perangkat (settings).

Baris dibuat malas: GET mengembalikan default tanpa menulis ke database.
PATCH menyimpan lewat UPSERT atomik ``INSERT ... ON CONFLICT`` agar aman
terhadap dua permintaan bersamaan dari perangkat yang sama.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.setting import Setting
from app.schemas.setting import SettingResponse, SettingUpdate

DEFAULT_SETTINGS = SettingResponse(
    save_history=True,
    risk_warnings=True,
    reminder_notifications=False,
    strict_mode=False,
)

_UPSERT_SQL = text(
    """
    INSERT INTO settings
        (owner_id, save_history, risk_warnings, reminder_notifications, strict_mode)
    VALUES
        (:owner_id, :save_history, :risk_warnings, :reminder_notifications, :strict_mode)
    ON CONFLICT (owner_id) DO UPDATE SET
        save_history = EXCLUDED.save_history,
        risk_warnings = EXCLUDED.risk_warnings,
        reminder_notifications = EXCLUDED.reminder_notifications,
        strict_mode = EXCLUDED.strict_mode
    """
)


def get_settings(db: Session, owner_id: uuid.UUID) -> SettingResponse:
    """Preferensi efektif perangkat; default bila belum pernah disimpan."""
    row = db.execute(
        select(Setting).where(Setting.owner_id == owner_id)
    ).scalar_one_or_none()
    if row is None:
        return DEFAULT_SETTINGS.model_copy()
    return SettingResponse.model_validate(row)


def update_settings(
    db: Session, owner_id: uuid.UUID, payload: SettingUpdate
) -> SettingResponse:
    """Terapkan perubahan parsial di atas nilai efektif lalu simpan atomik."""
    current = get_settings(db, owner_id)
    merged = current.model_dump()
    merged.update(payload.model_dump(exclude_unset=True))

    db.execute(_UPSERT_SQL, {"owner_id": owner_id, **merged})
    db.commit()
    return SettingResponse(**merged)


def save_history_enabled(db: Session, owner_id: uuid.UUID) -> bool:
    """Apakah perangkat ini ingin hasil pemeriksaan disimpan?"""
    return get_settings(db, owner_id).save_history
