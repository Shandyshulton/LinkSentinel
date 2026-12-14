"""Integration test API: isolasi per perangkat & persistensi kegagalan."""

from __future__ import annotations

from conftest import headers


def _scan(client, device: str, url: str):
    return client.post("/api/checks", json={"url": url}, headers=headers(device))


class TestIsolasiDeviceId:
    def test_riwayat_terpisah_antar_perangkat(self, client, device_a, device_b):
        assert _scan(client, device_a, "https://id.wikipedia.org").status_code == 201
        assert _scan(client, device_b, "https://github.com").status_code == 201

        a = client.get("/api/checks", headers=headers(device_a)).json()
        b = client.get("/api/checks", headers=headers(device_b)).json()

        assert [c["url"] for c in a] == ["https://id.wikipedia.org"]
        assert [c["url"] for c in b] == ["https://github.com"]

    def test_detail_milik_perangkat_lain_tidak_terlihat(self, client, device_a, device_b):
        created = _scan(client, device_a, "https://id.wikipedia.org").json()

        own = client.get(f"/api/checks/{created['id']}", headers=headers(device_a))
        other = client.get(f"/api/checks/{created['id']}", headers=headers(device_b))

        assert own.status_code == 200
        assert other.status_code == 404

    def test_hapus_riwayat_tidak_memengaruhi_perangkat_lain(self, client, device_a, device_b):
        _scan(client, device_a, "https://id.wikipedia.org")
        _scan(client, device_b, "https://github.com")

        assert client.delete("/api/checks", headers=headers(device_a)).status_code == 204

        assert client.get("/api/checks", headers=headers(device_a)).json() == []
        assert len(client.get("/api/checks", headers=headers(device_b)).json()) == 1

    def test_pengaturan_terpisah_antar_perangkat(self, client, device_a, device_b):
        # Default perangkat B tetap walau A mengubah preferensinya.
        patched = client.patch(
            "/api/settings", json={"save_history": False}, headers=headers(device_a)
        )
        assert patched.status_code == 200
        assert patched.json()["save_history"] is False

        b = client.get("/api/settings", headers=headers(device_b)).json()
        assert b["save_history"] is True

        a = client.get("/api/settings", headers=headers(device_a)).json()
        assert a["save_history"] is False

    def test_header_perangkat_tidak_valid_ditolak(self, client):
        for path in ("/api/checks", "/api/stats", "/api/settings"):
            assert client.get(path).status_code == 400
            assert client.get(path, headers={"X-Device-Id": "bukan-uuid"}).status_code == 400


class TestPengaturanLazy:
    def test_get_tanpa_baris_mengembalikan_default(self, client, device_a):
        response = client.get("/api/settings", headers=headers(device_a))
        assert response.status_code == 200
        assert response.json() == {
            "save_history": True,
            "risk_warnings": True,
            "reminder_notifications": False,
            "strict_mode": False,
        }

    def test_get_tidak_menulis_baris(self, client, device_a, db_session):
        from sqlalchemy import func, select

        from app.models.setting import Setting

        client.get("/api/settings", headers=headers(device_a))
        count = db_session.execute(select(func.count()).select_from(Setting)).scalar_one()
        assert count == 0

    def test_patch_parsial_menggabung_nilai_lama(self, client, device_a):
        client.patch(
            "/api/settings",
            json={"reminder_notifications": True},
            headers=headers(device_a),
        )
        response = client.patch(
            "/api/settings",
            json={"risk_warnings": False},
            headers=headers(device_a),
        )
        body = response.json()
        assert body["reminder_notifications"] is True
        assert body["risk_warnings"] is False
        assert body["save_history"] is True


class TestPemindaianGagal:
    def test_url_tidak_valid_tersimpan_sebagai_failed(self, client, device_a):
        response = _scan(client, device_a, "bukan-url")
        assert response.status_code == 422

        history = client.get("/api/checks", headers=headers(device_a)).json()
        assert len(history) == 1
        failed = history[0]
        assert failed["status"] == "failed"
        assert failed["risk_level"] is None
        assert failed["risk_score"] is None
        assert failed["error_message"]
        assert failed["reasons"] == []

    def test_filter_status_failed(self, client, device_a):
        _scan(client, device_a, "https://id.wikipedia.org")
        _scan(client, device_a, "bukan-url")

        failed = client.get(
            "/api/checks?status=failed", headers=headers(device_a)
        ).json()
        completed = client.get(
            "/api/checks?status=completed", headers=headers(device_a)
        ).json()

        assert len(failed) == 1 and failed[0]["status"] == "failed"
        assert len(completed) == 1 and completed[0]["status"] == "completed"

    def test_failed_count_dan_distribusi_statistik(self, client, device_a):
        _scan(client, device_a, "https://id.wikipedia.org")  # low
        _scan(client, device_a, "https://promo-hadiah.example/claim")  # suspicious
        _scan(client, device_a, "bukan-url")  # failed

        stats = client.get("/api/stats", headers=headers(device_a)).json()

        assert stats["total_attempts"] == 3
        assert stats["failed_count"] == 1
        assert stats["results_available"] == 2

        buckets = {b["level"]: b for b in stats["buckets"]}
        assert buckets["low"]["count"] == 1
        assert buckets["suspicious"]["count"] == 1
        assert buckets["high"]["count"] == 0
        # Persentase dihitung dari hasil tersedia (2), bukan total.
        assert buckets["low"]["percentage"] == 50

    def test_kegagalan_tidak_disimpan_bila_save_history_nonaktif(self, client, device_a):
        client.patch(
            "/api/settings", json={"save_history": False}, headers=headers(device_a)
        )
        assert _scan(client, device_a, "bukan-url").status_code == 422

        history = client.get("/api/checks", headers=headers(device_a)).json()
        assert history == []

    def test_hasil_sukses_tidak_disimpan_bila_save_history_nonaktif(self, client, device_a):
        client.patch(
            "/api/settings", json={"save_history": False}, headers=headers(device_a)
        )
        response = _scan(client, device_a, "https://id.wikipedia.org")
        assert response.status_code == 201
        assert response.json()["id"] == 0

        assert client.get("/api/checks", headers=headers(device_a)).json() == []
