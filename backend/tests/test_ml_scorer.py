"""Unit test skorer ML zero-dependency (tanpa jaringan, tanpa sklearn)."""

from __future__ import annotations

import json
import math

import pytest

from app.services import url_features
from app.services.url_features import FEATURE_NAMES


@pytest.fixture(autouse=True)
def _fresh_model_cache():
    """Cache model bersifat global; bersihkan sebelum & sesudah setiap test."""
    from app.services import ml_scorer

    ml_scorer.reset_cache()
    yield
    ml_scorer.reset_cache()


def _expected_probability(coef: dict | list, intercept: float, mean, scale, features: dict) -> float:
    values = (
        [coef[name] for name in FEATURE_NAMES]
        if isinstance(coef, dict)
        else list(coef)
    )
    z = intercept
    for name, c, m, s in zip(FEATURE_NAMES, values, mean, scale):
        z += c * (features[name] - m) / s
    return 1.0 / (1.0 + math.exp(-z))


class TestModelTersedia:
    def test_model_terekspor_dapat_dimuat(self):
        from app.services import ml_scorer

        model = ml_scorer.load_model()
        assert model is not None
        assert ml_scorer.is_available() is True
        assert model.feature_names == FEATURE_NAMES
        assert len(model.coefficients) == len(FEATURE_NAMES)

    @pytest.mark.parametrize(
        ("url", "expect_high"),
        [
            ("https://id.wikipedia.org", False),
            ("https://layanan-pelanggan-resmi-bank-anda.example/konfirmasi", True),
        ],
    )
    def test_skor_berada_di_rentang_dan_bermakna(self, url, expect_high):
        from app.services import ml_scorer

        score = ml_scorer.score_url(url)
        assert score is not None
        assert 0.0 <= score.probability <= 1.0
        assert (score.probability >= 0.85) is expect_high
        assert score.top_feature in FEATURE_NAMES
        if expect_high:
            assert score.reason

    def test_url_aman_tidak_mendapat_alasan_penyumbang(self):
        from app.services import ml_scorer

        score = ml_scorer.score_url("https://id.wikipedia.org")
        assert score.probability < ml_scorer.HIGH_CONFIDENCE


class TestParitasAritmetika:
    def test_sigmoid_sama_dengan_rumus_json(self):
        """Skorer harus identik dengan evaluasi manual bobot JSON."""
        from app.services import ml_scorer

        model = ml_scorer.load_model()
        url = "https://promo-hadiah.example/claim"
        features = url_features.extract_features(url)
        expected = _expected_probability(
            model.coefficients,
            model.intercept,
            model.scaler_mean,
            model.scaler_scale,
            features,
        )
        actual = ml_scorer.score_url(url).probability
        assert actual == pytest.approx(expected, abs=1e-6)


class TestFallbackAman:
    def test_berkas_hilang_tidak_memutus_layanan(self, monkeypatch, tmp_path):
        from app.services import ml_scorer

        monkeypatch.setattr(ml_scorer, "_WEIGHTS_PATH", tmp_path / "tidak-ada.json")
        ml_scorer.reset_cache()

        assert ml_scorer.load_model() is None
        assert ml_scorer.is_available() is False
        assert ml_scorer.score_url("https://contoh.com") is None

    def test_json_korup_ditangani(self, monkeypatch, tmp_path):
        from app.services import ml_scorer

        broken = tmp_path / "rusak.json"
        broken.write_text("{ bukan json valid", encoding="utf-8")
        monkeypatch.setattr(ml_scorer, "_WEIGHTS_PATH", broken)
        ml_scorer.reset_cache()

        assert ml_scorer.load_model() is None

    def test_urutan_fitur_tidak_cocok_ditolak(self, monkeypatch, tmp_path):
        from app.services import ml_scorer

        payload = {
            "version": "uji",
            "feature_names": ["fitur_palsu"],
            "coefficients": [1.0],
            "intercept": 0.0,
            "scaler_mean": [0.0],
            "scaler_scale": [1.0],
        }
        path = tmp_path / "salah-urutan.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        monkeypatch.setattr(ml_scorer, "_WEIGHTS_PATH", path)
        ml_scorer.reset_cache()

        assert ml_scorer.load_model() is None

    def test_koefisien_objek_dan_daftar_setara(self, monkeypatch, tmp_path):
        from app.services import ml_scorer

        base = ml_scorer.load_model()
        as_list = {
            "version": "uji",
            "feature_names": list(FEATURE_NAMES),
            "coefficients": list(base.coefficients),
            "intercept": base.intercept,
            "scaler_mean": list(base.scaler_mean),
            "scaler_scale": list(base.scaler_scale),
            "feature_reasons": {},
        }
        path = tmp_path / "daftar.json"
        path.write_text(json.dumps(as_list), encoding="utf-8")
        monkeypatch.setattr(ml_scorer, "_WEIGHTS_PATH", path)
        ml_scorer.reset_cache()

        model = ml_scorer.load_model()
        assert model is not None
        assert model.coefficients == base.coefficients


class TestEkstraktorFiturBaru:
    def test_fitur_bias_lama_dihapus(self):
        assert "has_https" not in FEATURE_NAMES
        assert "has_www" not in FEATURE_NAMES
        assert "cred_kw" not in FEATURE_NAMES

        feats_http = url_features.extract_features("http://contoh.com/berita")
        feats_https = url_features.extract_features("https://www.contoh.com/berita")
        assert "has_https" not in feats_http
        assert "has_www" not in feats_https

    def test_posisi_kata_kunci_kredensial_terpisah(self):
        feats_host = url_features.extract_features("https://login-otp.contoh.com/beranda")
        assert feats_host["cred_kw_in_host"] >= 2.0
        assert feats_host["cred_kw_in_path"] == 0.0

        feats_path = url_features.extract_features("https://contoh.com/account/login?pin=1234")
        assert feats_path["cred_kw_in_host"] == 0.0
        assert feats_path["cred_kw_in_path"] >= 2.0

    def test_brand_spoofing_membedakan_resmi_dan_palsu(self):
        official = url_features.extract_features("https://ibank.klikbca.com/login")
        assert official["brand_spoof_in_host_or_path"] == 0.0

        spoof_host = url_features.extract_features("https://bca-verifikasi.xyz/masuk")
        assert spoof_host["brand_spoof_in_host_or_path"] == 1.0

        spoof_path = url_features.extract_features("https://situs-palsu.com/paypal/login")
        assert spoof_path["brand_spoof_in_host_or_path"] == 1.0

    def test_entropi_dan_rasio_digit_host(self):
        normal = url_features.extract_features("https://kompas.com")
        random_dga = url_features.extract_features("https://x8k2q9m4z7p1w3v5.com")
        assert random_dga["host_entropy"] > normal["host_entropy"]
        assert random_dga["host_digit_ratio"] > normal["host_digit_ratio"]

    def test_redirect_mencurigakan_vs_tracking_umum(self):
        tracking = url_features.extract_features(
            "https://contoh.com/artikel?utm_source=ig&fbclid=123&gclid=456&ref=home"
        )
        assert tracking["suspicious_redirect_param"] == 0.0

        open_redirect = url_features.extract_features(
            "https://contoh.com/out?redirect=https://situs-lain.example/login"
        )
        assert open_redirect["suspicious_redirect_param"] == 1.0
