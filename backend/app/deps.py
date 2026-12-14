"""Dependency bersama untuk router."""

from __future__ import annotations

import re

from fastapi import Header, HTTPException, Request, status

from app.config import settings
from app.services.rate_limit import FRIENDLY_MESSAGE, Limit, SlidingWindowLimiter

# Device ID adalah UUID v4 dari frontend. Validasi format agar hanya menerima
# nilai yang masuk akal (mencegah nilai sampah / terlalu panjang).
_DEVICE_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def get_owner_id(x_device_id: str | None = Header(default=None)) -> str:
    """Ambil ID perangkat anonim dari header X-Device-Id.

    Ini bukan autentikasi — hanya pemisah riwayat antar pengguna. Tidak pernah
    dicatat ke log. Menolak permintaan tanpa header yang valid.
    """
    if not x_device_id or not _DEVICE_ID_RE.match(x_device_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Header perangkat tidak valid.",
        )
    return x_device_id


# --- Rate limiting -----------------------------------------------------------
_limiter = SlidingWindowLimiter()


def get_rate_limiter() -> SlidingWindowLimiter:
    """Instance limiter global (dapat dioverride saat test)."""
    return _limiter


def _client_key(request: Request, group: str) -> str:
    """Kunci = grup endpoint + IP klien + header perangkat (bila ada).

    Grup ikut masuk kunci agar kuota pemindaian, settings, dan feedback tidak
    saling menghabiskan (bucket terpisah per grup).

    Header dibaca langsung (bukan lewat dependency) agar limiter tetap bekerja
    meskipun header tidak valid — bot tidak bisa lolos hanya dengan header acak.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        client_ip = forwarded.split(",")[0].strip()
    else:
        client_ip = request.client.host if request.client else "unknown"
    device = request.headers.get("x-device-id", "")
    return f"{group}|{client_ip}|{device}"


def _enforce(request: Request, group: str, limits: list[Limit]) -> None:
    if not settings.rate_limit_enabled:
        return
    retry_after = get_rate_limiter().hit(_client_key(request, group), limits)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=FRIENDLY_MESSAGE,
            headers={"Retry-After": str(retry_after)},
        )


def scan_rate_limit(request: Request) -> None:
    """Batas longgar untuk endpoint pemindaian URL (25/menit, 250/jam)."""
    _enforce(
        request,
        "scan",
        [
            Limit(settings.rate_limit_scan_per_minute, 60.0),
            Limit(settings.rate_limit_scan_per_hour, 3600.0),
        ],
    )


def general_rate_limit(request: Request) -> None:
    """Batas untuk endpoint feedback & settings (30/menit)."""
    _enforce(
        request,
        "general",
        [Limit(settings.rate_limit_general_per_minute, 60.0)],
    )


__all__ = [
    "general_rate_limit",
    "get_owner_id",
    "get_rate_limiter",
    "scan_rate_limit",
]
