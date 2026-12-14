from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ThreatIntelCache(Base):
    """Cache ringan untuk hasil threat intelligence & RDAP.

    Menghindari Redis: cukup satu tabel PostgreSQL. Kunci ``url_hash`` adalah
    SHA-256 dari URL ternormalisasi (untuk Safe Browsing/VirusTotal) atau dari
    ``rdap:<domain>`` (untuk umur domain). ``domain`` disimpan agar entri RDAP
    mudah ditelusuri.
    """

    __tablename__ = "threat_intel_cache"

    url_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider_results: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
