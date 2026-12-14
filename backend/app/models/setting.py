from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class Setting(Base):
    """Preferensi aplikasi per perangkat.

    Satu baris per ID perangkat anonim (header ``X-Device-Id``), bukan lagi
    single-row global. Baris dibuat malas (lazy) — hanya ketika perangkat
    benar-benar mengubah preferensi lewat PATCH; GET mengembalikan default
    tanpa menulis apa pun ke database.
    """

    __tablename__ = "settings"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True
    )

    # Simpan riwayat: jika nonaktif, hasil baru tidak disimpan
    save_history: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Peringatan risiko tambahan
    risk_warnings: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Notifikasi pengingat
    reminder_notifications: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Mode ketat: lapisan eksternal dijalankan lebih sering & ambang lebih sensitif
    strict_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
