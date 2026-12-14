"""Cache berbasis PostgreSQL untuk threat intelligence & RDAP.

Menggantikan Redis: satu tabel ``threat_intel_cache`` dengan TTL. Semua fungsi
ini sinkron karena bekerja pada ``Session`` SQLAlchemy yang sudah tersedia di
request; pemanggilan jaringan yang async tetap dijalankan paralel di
``layered.py``.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.threat_intel_cache import ThreatIntelCache


def url_key(url: str) -> str:
    """Kunci cache dari URL ternormalisasi (SHA-256 hex)."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def rdap_key(domain: str) -> str:
    return hashlib.sha256(f"rdap:{domain}".encode("utf-8")).hexdigest()


def unshorten_key(url: str) -> str:
    return hashlib.sha256(f"unshorten:{url}".encode("utf-8")).hexdigest()


def get(db: Session, key: str) -> dict[str, Any] | None:
    """Kembalikan hasil cache yang belum kedaluwarsa, atau ``None``."""
    now = datetime.now(timezone.utc)
    row = db.execute(
        select(ThreatIntelCache).where(
            ThreatIntelCache.url_hash == key,
            ThreatIntelCache.expires_at > now,
        )
    ).scalar_one_or_none()
    return row.provider_results if row is not None else None


def put(
    db: Session,
    key: str,
    payload: dict[str, Any],
    *,
    ttl_hours: int = 0,
    ttl_seconds: int | None = None,
    domain: str | None = None,
) -> None:
    """Simpan/segarkan entri cache dengan UPSERT atomik."""
    from sqlalchemy import text

    delta = (
        timedelta(seconds=ttl_seconds)
        if ttl_seconds is not None
        else timedelta(hours=ttl_hours)
    )
    expires = datetime.now(timezone.utc) + delta
    db.execute(
        text(
            """
            INSERT INTO threat_intel_cache
                (url_hash, domain, provider_results, expires_at, created_at)
            VALUES (:url_hash, :domain, CAST(:payload AS JSONB), :expires_at, now())
            ON CONFLICT (url_hash) DO UPDATE SET
                domain = EXCLUDED.domain,
                provider_results = EXCLUDED.provider_results,
                expires_at = EXCLUDED.expires_at,
                created_at = now()
            """
        ),
        {
            "url_hash": key,
            "domain": domain,
            "payload": json.dumps(payload, ensure_ascii=False),
            "expires_at": expires,
        },
    )
    db.commit()


def purge_expired(db: Session) -> int:
    """Hapus entri kedaluwarsa; dipanggil berkala agar tabel tetap ringan."""
    result = db.execute(
        delete(ThreatIntelCache).where(
            ThreatIntelCache.expires_at <= datetime.now(timezone.utc)
        )
    )
    db.commit()
    return result.rowcount or 0
