"""Rate limiter in-memory berbasis sliding window.

Hemat RAM: satu ``deque`` timestamp per kunci, dipangkas otomatis, dan kunci
yang sudah lama tidak dipakai dibersihkan berkala. Tidak butuh Redis.
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass

# Pesan ramah untuk pengguna (Bahasa Indonesia).
FRIENDLY_MESSAGE = (
    "Terlalu banyak permintaan dalam waktu singkat, silakan tunggu beberapa detik."
)

# Jendela terpanjang yang dipakai; entri lebih lama dari ini selalu dibuang.
_MAX_WINDOW_SECONDS = 3600.0


@dataclass(frozen=True)
class Limit:
    """Batas ``count`` permintaan dalam ``window`` detik."""

    count: int
    window: float


class SlidingWindowLimiter:
    """Pencatat permintaan per kunci dengan beberapa jendela sekaligus."""

    def __init__(self, max_keys: int = 4096, sweep_interval: float = 60.0) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._max_keys = max_keys
        self._sweep_interval = sweep_interval
        self._last_sweep = 0.0

    def hit(self, key: str, limits: list[Limit]) -> int | None:
        """Catat satu permintaan.

        Kembalikan ``None`` bila diizinkan, atau jumlah detik untuk
        ``Retry-After`` bila salah satu batas terlampaui. Permintaan yang
        ditolak **tidak** dicatat.
        """
        now = time.monotonic()
        self._maybe_sweep(now)

        hits = self._hits.get(key)
        if hits is None:
            hits = deque()
            self._hits[key] = hits

        longest = max(limit.window for limit in limits)
        while hits and now - hits[0] > longest:
            hits.popleft()

        retry_after = 0
        for limit in limits:
            started = None
            counted = 0
            for timestamp in hits:
                if now - timestamp <= limit.window:
                    started = timestamp if started is None else started
                    counted += 1
            if counted >= limit.count and started is not None:
                wait = math.ceil(started + limit.window - now)
                retry_after = max(retry_after, wait, 1)

        if retry_after:
            return retry_after

        hits.append(now)
        return None

    def reset(self) -> None:
        """Kosongkan seluruh catatan (dipakai saat test)."""
        self._hits.clear()
        self._last_sweep = 0.0

    def active_keys(self) -> int:
        """Jumlah kunci yang sedang dicatat (untuk pengujian)."""
        return len(self._hits)

    def _maybe_sweep(self, now: float) -> None:
        if now - self._last_sweep < self._sweep_interval and len(self._hits) <= self._max_keys:
            return
        self._last_sweep = now

        stale = [
            key
            for key, hits in self._hits.items()
            if not hits or now - hits[-1] > _MAX_WINDOW_SECONDS
        ]
        for key in stale:
            del self._hits[key]

        # Batasi pertumbuhan bila masih terlalu banyak kunci aktif.
        excess = len(self._hits) - self._max_keys
        if excess > 0:
            oldest = sorted(
                self._hits.items(), key=lambda item: item[1][-1] if item[1] else 0.0
            )
            for key, _ in oldest[:excess]:
                del self._hits[key]
