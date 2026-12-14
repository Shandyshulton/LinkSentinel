"""Test rate limiter in-memory (429, Retry-After, tidak masuk riwayat)."""

from __future__ import annotations

import time

import pytest
from conftest import headers

from app.config import settings
from app.services.rate_limit import Limit, SlidingWindowLimiter


def _scan(client, device: str, url: str = "https://id.wikipedia.org"):
    return client.post("/api/checks", json={"url": url}, headers=headers(device))


class TestLimiterUnit:
    def test_diizinkan_sampai_batas(self):
        limiter = SlidingWindowLimiter()
        limits = [Limit(3, 60.0)]
        for _ in range(3):
            assert limiter.hit("kunci", limits) is None

    def test_melewati_batas_mengembalikan_retry_after(self):
        limiter = SlidingWindowLimiter()
        limits = [Limit(2, 60.0)]
        limiter.hit("kunci", limits)
        limiter.hit("kunci", limits)

        retry_after = limiter.hit("kunci", limits)
        assert retry_after is not None
        assert 1 <= retry_after <= 60

    def test_permintaan_ditolak_tidak_menambah_catatan(self):
        limiter = SlidingWindowLimiter()
        limits = [Limit(1, 60.0)]
        limiter.hit("kunci", limits)
        assert limiter.hit("kunci", limits) is not None
        # Setelah jendela habis, satu permintaan baru tetap diizinkan.
        limiter._hits["kunci"].clear()
        assert limiter.hit("kunci", limits) is None

    def test_kunci_berbeda_tidak_saling_mempengaruhi(self):
        limiter = SlidingWindowLimiter()
        limits = [Limit(1, 60.0)]
        assert limiter.hit("a", limits) is None
        assert limiter.hit("b", limits) is None
        assert limiter.hit("a", limits) is not None

    def test_jendela_kedaluwarsa(self):
        limiter = SlidingWindowLimiter()
        limits = [Limit(1, 0.05)]
        assert limiter.hit("kunci", limits) is None
        assert limiter.hit("kunci", limits) is not None
        time.sleep(0.06)
        assert limiter.hit("kunci", limits) is None

    def test_reset_mengosongkan(self):
        limiter = SlidingWindowLimiter()
        limits = [Limit(1, 60.0)]
        limiter.hit("kunci", limits)
        limiter.reset()
        assert limiter.active_keys() == 0
        assert limiter.hit("kunci", limits) is None


class TestEndpointScan:
    def test_429_setelah_batas_per_menit(self, client, device_a, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 3)

        for _ in range(3):
            assert _scan(client, device_a).status_code == 201

        blocked = _scan(client, device_a)
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
        assert int(blocked.headers["Retry-After"]) >= 1
        assert "Terlalu banyak permintaan" in blocked.json()["detail"]

    def test_pesan_dan_header_ramah(self, client, device_a, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 1)
        _scan(client, device_a)

        blocked = _scan(client, device_a)
        assert blocked.status_code == 429
        assert (
            "silakan tunggu beberapa detik" in blocked.json()["detail"].lower()
        )

    def test_429_tidak_dicatat_sebagai_riwayat_gagal(self, client, device_a, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 2)

        _scan(client, device_a, "https://id.wikipedia.org")
        _scan(client, device_a, "https://github.com")
        assert _scan(client, device_a).status_code == 429

        history = client.get("/api/checks", headers=headers(device_a)).json()
        assert len(history) == 2
        assert all(entry["status"] == "completed" for entry in history)

        failed = client.get("/api/checks?status=failed", headers=headers(device_a)).json()
        assert failed == []

        stats = client.get("/api/stats", headers=headers(device_a)).json()
        assert stats["failed_count"] == 0
        assert stats["total_attempts"] == 2

    def test_batas_per_jam(self, client, device_a, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 100)
        monkeypatch.setattr(settings, "rate_limit_scan_per_hour", 2)

        assert _scan(client, device_a).status_code == 201
        assert _scan(client, device_a).status_code == 201
        blocked = _scan(client, device_a)
        assert blocked.status_code == 429
        # Jendela jam -> Retry-After dalam satuan detik, bisa lebih dari 60.
        assert int(blocked.headers["Retry-After"]) >= 1

    def test_perangkat_lain_tidak_terblokir(self, client, device_a, device_b, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 1)

        assert _scan(client, device_a).status_code == 201
        assert _scan(client, device_a).status_code == 429
        assert _scan(client, device_b).status_code == 201

    def test_bisa_dimatikan(self, client, device_a, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 1)
        monkeypatch.setattr(settings, "rate_limit_enabled", False)

        for _ in range(3):
            assert _scan(client, device_a).status_code == 201


class TestEndpointUmum:
    def test_settings_dibatasi(self, client, device_a, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_general_per_minute", 2)

        assert client.get("/api/settings", headers=headers(device_a)).status_code == 200
        assert client.get("/api/settings", headers=headers(device_a)).status_code == 200
        blocked = client.get("/api/settings", headers=headers(device_a))
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers

    def test_feedback_dibatasi(self, client, device_a, monkeypatch):
        monkeypatch.setattr(settings, "rate_limit_general_per_minute", 1)
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 100)

        scan_id = _scan(client, device_a).json()["id"]
        first = client.post(
            f"/api/scans/{scan_id}/feedback",
            json={"reported_label": "false_positive"},
            headers=headers(device_a),
        )
        assert first.status_code == 201

        blocked = client.post(
            f"/api/scans/{scan_id}/feedback",
            json={"reported_label": "false_positive"},
            headers=headers(device_a),
        )
        assert blocked.status_code == 429

    def test_riwayat_tidak_dibatasi_ketat(self, client, device_a, monkeypatch):
        """Membaca riwayat bukan endpoint pemindaian; tidak kena limit scan."""
        monkeypatch.setattr(settings, "rate_limit_scan_per_minute", 1)
        monkeypatch.setattr(settings, "rate_limit_general_per_minute", 100)

        for _ in range(5):
            assert client.get("/api/checks", headers=headers(device_a)).status_code == 200


@pytest.mark.parametrize("limit_count", [1, 5, 25])
def test_retry_after_tidak_pernah_nol(limit_count):
    limiter = SlidingWindowLimiter()
    limits = [Limit(limit_count, 60.0)]
    for _ in range(limit_count):
        limiter.hit("k", limits)
    retry_after = limiter.hit("k", limits)
    assert retry_after is not None and retry_after >= 1
