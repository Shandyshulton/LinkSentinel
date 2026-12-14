"""Integration test feedback anonim (POST /api/scans/{id}/feedback)."""

from __future__ import annotations

from conftest import headers


def _scan(client, device: str, url: str = "https://id.wikipedia.org") -> int:
    return client.post("/api/checks", json={"url": url}, headers=headers(device)).json()["id"]


def _feedback(client, device: str, scan_id: int, label: str = "false_negative", notes=None):
    body = {"reported_label": label}
    if notes is not None:
        body["notes"] = notes
    return client.post(f"/api/scans/{scan_id}/feedback", json=body, headers=headers(device))


class TestKirimUmpanBalik:
    def test_umpan_balik_tersimpan(self, client, device_a):
        scan_id = _scan(client, device_a)

        response = _feedback(client, device_a, scan_id, notes="Ternyata berbahaya.")
        assert response.status_code == 201

        body = response.json()
        assert body["scan_id"] == scan_id
        assert body["reported_label"] == "false_negative"
        assert body["predicted_risk_level"] == "low"
        assert body["normalized_url"] == "id.wikipedia.org"
        assert body["notes"] == "Ternyata berbahaya."

    def test_duplikat_ditolak(self, client, device_a):
        scan_id = _scan(client, device_a)
        assert _feedback(client, device_a, scan_id).status_code == 201

        again = _feedback(client, device_a, scan_id, label="false_positive")
        assert again.status_code == 409

    def test_label_tidak_valid_ditolak(self, client, device_a):
        scan_id = _scan(client, device_a)
        response = _feedback(client, device_a, scan_id, label="entah")
        assert response.status_code == 422

    def test_catatan_terlalu_panjang_ditolak(self, client, device_a):
        scan_id = _scan(client, device_a)
        response = _feedback(client, device_a, scan_id, notes="x" * 201)
        assert response.status_code == 422

    def test_scan_gagal_tidak_bisa_diberi_umpan_balik(self, client, device_a):
        failed_id = client.post(
            "/api/checks", json={"url": "bukan-url"}, headers=headers(device_a)
        )
        assert failed_id.status_code == 422

        history = client.get(
            "/api/checks?status=failed", headers=headers(device_a)
        ).json()
        assert history, "entri gagal harus tersimpan"
        response = _feedback(client, device_a, history[0]["id"])
        assert response.status_code == 409


class TestIsolasiDevice:
    def test_tidak_bisa_memberi_umpan_balik_scan_perangkat_lain(
        self, client, device_a, device_b
    ):
        scan_id = _scan(client, device_a)

        response = _feedback(client, device_b, scan_id)
        assert response.status_code == 404

    def test_umpan_balik_perangkat_lain_tidak_menghalangi(
        self, client, device_a, device_b
    ):
        """Constraint unik berlaku per (scan_id, owner_id), bukan global."""
        scan_a = _scan(client, device_a)
        scan_b = _scan(client, device_b)

        assert _feedback(client, device_a, scan_a).status_code == 201
        assert _feedback(client, device_b, scan_b).status_code == 201

    def test_scan_tidak_ada_menghasilkan_404(self, client, device_a):
        response = _feedback(client, device_a, 999999)
        assert response.status_code == 404

    def test_header_perangkat_wajib(self, client):
        response = client.post(
            "/api/scans/1/feedback", json={"reported_label": "false_positive"}
        )
        assert response.status_code == 400
