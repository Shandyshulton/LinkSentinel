from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ScanFeedback(Base):
    """Umpan balik anonim atas hasil pemindaian.

    Dipakai untuk mengumpulkan *hard negatives* / *hard positives*: URL yang
    oleh sistem dinilai aman tetapi sebenarnya berbahaya, dan sebaliknya.
    Satu perangkat hanya boleh memberi satu umpan balik per scan
    (``UniqueConstraint(scan_id, owner_id)``) untuk mencegah spam duplikat.
    """

    __tablename__ = "scan_feedback"
    __table_args__ = (
        UniqueConstraint("scan_id", "owner_id", name="uq_scan_feedback_scan_owner"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("checks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Pemilik umpan balik: ID perangkat anonim (Uuid, konsisten dengan settings).
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    normalized_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    # Risiko yang diprediksi sistem saat scan: "low" | "suspicious" | "high"
    predicted_risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    # Label dari pengguna.
    reported_label: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
