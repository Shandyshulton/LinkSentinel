"""Unit test mesin deteksi heuristik (tanpa database)."""

from __future__ import annotations

import pytest

from app.services import detector
from app.services.detector import InvalidUrlError


def _analyze(url: str) -> detector.DetectionResult:
    return detector.analyze(url)


class TestNormalisasi:
    def test_tanpa_skema_dianggap_https(self):
        normalized, host = detector.normalize_and_validate("contoh.com")
        assert normalized == "https://contoh.com"
        assert host == "contoh.com"

    def test_host_dinormalisasi_ke_huruf_kecil(self):
        _, host = detector.normalize_and_validate("https://CONTOH.COM/Path")
        assert host == "contoh.com"

    def test_localhost_diizinkan(self):
        _, host = detector.normalize_and_validate("http://localhost:8000")
        assert host == "localhost"

    @pytest.mark.parametrize(
        "url",
        ["", "   ", "contoh .com", "ftp://contoh.com", "bukan-url", "https://"],
    )
    def test_url_tidak_valid_ditolak(self, url):
        with pytest.raises(InvalidUrlError):
            detector.normalize_and_validate(url)

    def test_analisis_url_tidak_valid_menghasilkan_error(self):
        with pytest.raises(InvalidUrlError):
            detector.analyze("bukan-url")


class TestAturanHeuristik:
    """Satu kasus per aturan; memeriksa alasan spesifik & tingkat risiko."""

    def test_aturan_daftar_hitam_phishing(self):
        result = _analyze("https://secure-login.example/")
        assert "Domain terdeteksi dalam daftar phishing yang diperiksa." in result.reasons
        assert result.risk_level == "high"
        assert result.risk_score == 3

    def test_aturan_pola_promosi_hadiah(self):
        result = _analyze("https://promo-hadiah.example/claim")
        assert (
            "Domain bernuansa promosi hadiah dan mengarah ke halaman klaim."
            in result.reasons
        )
        assert result.risk_level == "suspicious"
        assert result.risk_score == 2

    def test_aturan_alamat_ip_langsung(self):
        result = _analyze("https://192.168.1.10/")
        assert "Alamat menggunakan IP langsung, bukan nama domain resmi." in result.reasons
        assert result.risk_score >= 2

    def test_aturan_kata_kunci_kredensial(self):
        result = _analyze("https://example.com/login")
        assert (
            "Alamat menggunakan pola verifikasi akun untuk mengarahkan ke halaman masuk."
            in result.reasons
        )
        assert result.risk_level == "low"

    def test_aturan_subdomain_berlapis(self):
        result = _analyze("https://a.b.c.example.com/")
        assert (
            "Struktur subdomain berlapis yang menyamarkan domain asli."
            in result.reasons
        )

    def test_aturan_tanda_hubung_berlebih(self):
        result = _analyze("https://beberapa-tanda-hubung-panjang.com/")
        assert (
            "Nama domain memakai banyak tanda hubung, pola umum phishing."
            in result.reasons
        )

    def test_aturan_tld_berisiko(self):
        result = _analyze("https://contoh.xyz/")
        assert any("ekstensi berisiko" in r for r in result.reasons)
        assert result.risk_score == 1

    def test_aturan_url_shortener(self):
        result = _analyze("https://bit.ly/abc123")
        assert (
            "Tautan menggunakan layanan pemendek URL; alamat tujuan akhir "
            "tidak terlihat secara langsung sebelum dibuka."
        ) in result.reasons
        assert result.risk_level == "suspicious"

    def test_aturan_tanpa_https(self):
        result = _analyze("http://contoh.com/")
        assert "Koneksi tidak memakai HTTPS." in result.reasons

    def test_aturan_karakter_at(self):
        result = _analyze("https://contoh.com@evil.example/")
        assert (
            "URL mengandung karakter '@' yang dapat menyembunyikan tujuan."
            in result.reasons
        )
        assert result.risk_level == "suspicious"


class TestKasusTambahan:
    def test_domain_tepercaya_mendapat_catatan_positif(self):
        result = _analyze("https://id.wikipedia.org/wiki/Beranda")
        assert result.risk_level == "low"
        assert any("Domain dikenal" in r for r in result.reasons)

    def test_idn_unicode_tidak_error(self):
        result = _analyze("https://münchen.example/bayern")
        assert result.risk_level == "low"

    def test_punycode_idn_tidak_error(self):
        result = _analyze("https://xn--mnchen-3ya.example/bayern")
        assert result.risk_level == "low"

    def test_kombinasi_promo_dan_subdomain(self):
        result = _analyze("https://klaim.promo-hadiah.example/claim")
        assert result.risk_level in {"suspicious", "high"}

    def test_contoh_readme(self):
        assert _analyze("https://id.wikipedia.org").risk_level == "low"
        assert _analyze("https://promo-hadiah.example/claim").risk_level == "suspicious"
        assert _analyze("https://verifikasi-akun.example/login").risk_level == "high"
