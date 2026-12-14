"""Klien HTTP async bersama untuk lapisan eksternal.

Dipusatkan di satu modul agar test dapat mengganti ``client`` dengan
``httpx.MockTransport`` tanpa menyentuh jaringan sungguhan.
"""

from __future__ import annotations

import httpx

_USER_AGENT = "LinkSentinel/1.0 (+https://github.com/linksentinel)"


def client(timeout: float) -> httpx.AsyncClient:
    """AsyncClient dengan timeout ketat dan redirect diikuti (untuk RDAP)."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout),
        follow_redirects=True,
        headers={"User-Agent": _USER_AGENT},
    )
