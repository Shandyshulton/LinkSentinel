"""Test deteksi berlapis (Lapisan 1-3) dengan jaringan tiruan."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.config import settings
from app.services import detector, layered, threat_cache, threat_intel


def run(coro):
    return asyncio.run(coro)


def _sb_threat_response(*threat_types: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "matches": [
                {"threatType": t, "platformType": "ANY_PLATFORM"}
                for t in threat_types
            ]
        },
    )


class TestShortCircuit:
    def test_tinggi_lokal_tidak_memanggil_eksternal(self, monkeypatch):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")
        called = {"intel": False}

        async def spy(*args, **kwargs):
            called["intel"] = True
            return []

        monkeypatch.setattr(threat_intel, "run_providers", spy)

        result, trace = run(
            layered.analyze_url("https://secure-login.example/")
        )

        assert trace.short_circuited is True
        assert called["intel"] is False
        assert result.risk_level == "high"

    def test_mencurigakan_lokal_memicu_lapisan_luar(self, monkeypatch, mock_transport):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")

        result, trace = run(
            layered.analyze_url("https://promo-hadiah.example/claim")
        )

        assert trace.short_circuited is False
        assert result.risk_level in {"suspicious", "high"}

    def test_strict_mode_lebih_sensitif(self, monkeypatch, mock_transport):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")

        # Bobot 6 = Tinggi di mode normal -> short-circuit.
        normal, normal_trace = run(layered.analyze_url("https://secure-login.example/"))
        assert normal_trace.short_circuited is True
        assert normal.risk_level == "high"

        # Bobot yang sama < 8 di mode ketat -> lapisan luar tetap dijalankan.
        _, strict_trace = run(
            layered.analyze_url("https://secure-login.example/", strict_mode=True)
        )
        assert strict_trace.short_circuited is False


class TestThreatIntel:
    def test_api_key_kosong_melewati_lapisan(self, mock_transport):
        result, trace = run(layered.analyze_url("https://contoh.example/"))
        assert trace.providers == []
        assert result.risk_level == "low"

    def test_safe_browsing_ancaman_menaikkan_ke_tinggi(
        self, monkeypatch, mock_transport
    ):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")
        mock_transport["safebrowsing.googleapis.com"] = _sb_threat_response(
            "SOCIAL_ENGINEERING"
        )

        result, trace = run(layered.analyze_url("https://aman-tampak.example/"))

        assert result.risk_level == "high"
        assert result.risk_score == 3
        assert any("Google Safe Browsing" in r for r in result.reasons)
        assert any("phishing/rekayasa sosial" in r for r in result.reasons)

    def test_safe_browsing_bersih_tidak_menambah_alasan(
        self, monkeypatch, mock_transport
    ):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")
        monkeypatch.setattr(settings, "passive_signals_enabled", True)
        monkeypatch.setattr(settings, "tls_probe_enabled", True)
        mock_transport["safebrowsing.googleapis.com"] = httpx.Response(
            200, json={"matches": []}
        )

        result, _ = run(layered.analyze_url("https://contoh.example/"))
        assert result.risk_level == "low"
        assert not any("Safe Browsing" in r for r in result.reasons)

    def test_rate_limit_429_dilewati_sebagai_skipped(self, monkeypatch, mock_transport):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")
        monkeypatch.setattr(settings, "passive_signals_enabled", True)
        monkeypatch.setattr(settings, "tls_probe_enabled", True)
        mock_transport["safebrowsing.googleapis.com"] = httpx.Response(429)

        result, trace = run(layered.analyze_url("https://contoh.example/"))

        assert trace.providers[0].status == "skipped"
        assert result.risk_level == "low"

    def test_timeout_tidak_menggagalkan_pemindaian(self, monkeypatch, mock_transport):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")

        def timeout_handler(request):
            raise httpx.ReadTimeout("timeout", request=request)

        from app.services import http

        monkeypatch.setattr(
            http,
            "client",
            lambda timeout: httpx.AsyncClient(
                transport=httpx.MockTransport(timeout_handler), timeout=timeout
            ),
        )

        result, trace = run(layered.analyze_url("https://contoh.example/"))

        assert trace.providers[0].status == "error"
        assert result.risk_level == "low"


class TestRdap:
    def test_domain_baru_menambah_bobot(self, monkeypatch, mock_transport):
        created = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
        mock_transport["rdap.org"] = httpx.Response(
            200, json={"events": [{"eventAction": "registration", "eventDate": created}]}
        )

        result, trace = run(layered.analyze_url("https://contoh-baru.example/"))

        assert trace.rdap is not None and trace.rdap.age_days == 5
        assert any("kurang dari 30 hari" in r for r in result.reasons)
        assert result.risk_level == "suspicious"

    def test_domain_lama_tidak_menambah_alasan(self, mock_transport):
        created = (datetime.now(timezone.utc) - timedelta(days=4000)).isoformat()
        mock_transport["rdap.org"] = httpx.Response(
            200, json={"events": [{"eventAction": "registration", "eventDate": created}]}
        )

        result, trace = run(layered.analyze_url("https://contoh-lama.example/"))

        assert trace.rdap.age_days == 4000
        assert not any("kurang dari 30 hari" in r for r in result.reasons)
        assert result.risk_level == "low"

    def test_rdap_error_tidak_menggagalkan(self, mock_transport):
        mock_transport["rdap.org"] = httpx.Response(500)

        result, trace = run(layered.analyze_url("https://contoh.example/"))

        assert trace.rdap.status == "error"
        assert result.risk_level == "low"

    def test_ip_tidak_dikueri_rdap(self, mock_transport):
        _, trace = run(layered.analyze_url("https://203.0.113.10/"))
        assert trace.rdap is None


class TestCache:
    def test_cache_menghindari_panggilan_kedua(self, monkeypatch, mock_transport, db_session):
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")
        calls = {"n": 0}

        def counting_handler(request):
            # Hanya hitung panggilan Safe Browsing; RDAP punya jalur sendiri.
            if "safebrowsing" in request.url.host:
                calls["n"] += 1
            return httpx.Response(200, json={"matches": []})

        from app.services import http

        monkeypatch.setattr(
            http,
            "client",
            lambda timeout: httpx.AsyncClient(
                transport=httpx.MockTransport(counting_handler), timeout=timeout
            ),
        )

        run(layered.analyze_url("https://cache-uji.example/", db=db_session))
        _, trace = run(
            layered.analyze_url("https://cache-uji.example/", db=db_session)
        )

        assert calls["n"] == 1
        assert "threat_intel" in trace.cache_hits

    def test_entri_kedaluwarsa_diabaikan(self, mock_transport, db_session):
        key = threat_cache.url_key("https://contoh.example/")
        threat_cache.put(
            db_session,
            key,
            {"verdicts": [{"provider": "x", "status": "threat", "reasons": ["basi"]}]},
            ttl_hours=-1,
        )
        assert threat_cache.get(db_session, key) is None

    def test_purge_expired(self, db_session):
        threat_cache.put(
            db_session, "kunci-basi", {"verdicts": []}, ttl_hours=-1
        )
        removed = threat_cache.purge_expired(db_session)
        assert removed >= 1


class TestMlSignal:
    """Sinyal ML bersifat PENGUAT: tidak boleh menaikkan URL tanpa indikasi."""

    def test_url_netral_tidak_dinaikkan_ml(self, mock_transport):
        # contoh.example punya probabilitas ML ~0.99 (FPR model) tetapi nol
        # indikasi heuristik; skor akhir harus tetap rendah.
        result, trace = run(layered.analyze_url("https://contoh.example/"))
        assert trace.ml_probability is not None
        assert result.risk_level == "low"
        assert not any("pembelajaran mesin" in r for r in result.reasons)

    def test_domain_tepercaya_tidak_dinaikkan_ml(self, mock_transport):
        result, _ = run(layered.analyze_url("https://github.com/features"))
        assert result.risk_level == "low"
        assert not any("pembelajaran mesin" in r for r in result.reasons)

    def test_kasus_abu_abu_dengan_indikasi_dinaikkan(self, mock_transport, monkeypatch):
        monkeypatch.setattr(settings, "passive_signals_enabled", False)
        # Satu tanda hubung -> bobot 1; ML yakin -> cukup untuk mencurigakan.
        url = "https://kemitraan-investasi-amanah-abadi-terpercaya.com"
        result, trace = run(layered.analyze_url(url))

        assert trace.local_weight >= 1
        assert trace.ml_probability >= 0.85
        assert result.risk_level == "suspicious"
        assert any("pembelajaran mesin" in r for r in result.reasons)

    def test_heuristik_tinggi_tidak_diubah_ml(self, mock_transport):
        result, trace = run(layered.analyze_url("https://secure-login.example/"))
        assert result.risk_level == "high"
        assert trace.local_weight >= 6


class TestKompatibilitasLokal:
    def test_analyze_sinkron_masih_bekerja(self):
        assert detector.analyze("https://id.wikipedia.org").risk_level == "low"
        assert detector.analyze("https://secure-login.example/").risk_level == "high"

    def test_local_analysis_mengisi_konteks(self):
        local = detector.local_analysis("https://a.b.c.example.com/login")
        assert local.host == "a.b.c.example.com"
        assert local.registrable == "example.com"
        assert local.scheme == "https"
        assert local.is_ip is False

    @pytest.mark.parametrize(
        ("weight", "strict", "expected"),
        [
            (0, False, ("low", 1)),
            (3, False, ("suspicious", 2)),
            (6, False, ("high", 3)),
            (2, True, ("suspicious", 2)),
            (5, True, ("high", 3)),
            (1, True, ("low", 1)),
        ],
    )
    def test_pemetaan_bobot(self, weight, strict, expected):
        assert detector.level_for_weight(weight, strict=strict) == expected


class TestSignalsSummaryDanNarasi:
    def test_signals_summary_terisi_lengkap(self, monkeypatch, mock_transport):
        from app.services import passive

        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")
        monkeypatch.setattr(settings, "passive_signals_enabled", True)
        monkeypatch.setattr(settings, "tls_probe_enabled", True)
        mock_transport["safebrowsing.googleapis.com"] = httpx.Response(
            200, json={"matches": []}
        )

        async def fake_rdap(domain, timeout):
            return passive.RdapInfo(status="ok", age_days=1200)

        async def fake_tls(host, timeout):
            return passive.TlsInfo(status="ok", issuer="Google Trust Services", days_left=60)

        monkeypatch.setattr(passive, "lookup_domain_age", fake_rdap)
        monkeypatch.setattr(passive, "inspect_tls", fake_tls)

        result, trace = run(layered.analyze_url("https://id.wikipedia.org"))

        assert result.risk_level == "low"
        summary = trace.signals_summary
        assert summary is not None
        assert summary["registrable_domain"] == "wikipedia.org"
        assert summary["domain_age_days"] == 1200
        assert summary["is_shortener"] is False
        assert summary["uses_https"] is True
        assert summary["tls_issuer"] == "Google Trust Services"
        assert summary["tls_valid"] is True
        assert summary["threat_intel_status"] == "clean"
        assert summary["ml_boost_applied"] is False

        # Sinyal positif konkret harus muncul sebelum catatan kehati-hatian HTTPS.
        caution = detector._HTTPS_CAUTION_NOTE
        assert caution in result.reasons
        assert result.reasons.index(caution) == len(result.reasons) - 1
        assert any("reputasi eksternal" in r for r in result.reasons[:3])

    def test_shortener_selalu_menyertakan_alasan_edukatif(self, mock_transport):
        result, trace = run(layered.analyze_url("https://s.id/contoh123"))

        assert trace.signals_summary is not None
        assert trace.signals_summary["is_shortener"] is True
        assert result.reasons[0] == detector._SHORTENER_REASON

    def test_alasan_saat_threat_intel_skipped_atau_unavailable_tidak_mengklaim_cek_eksternal(
        self, monkeypatch, mock_transport
    ):
        # Kasus 1: API eksternal tidak aktif (skipped) -> tidak ada klaim daftar phishing maupun pesan API nonaktif
        result, trace = run(layered.analyze_url("https://promo-hadiah.example/claim"))
        assert trace.signals_summary is not None
        assert trace.signals_summary["threat_intel_status"] == "skipped"
        assert layered._EXTERNAL_PHISHING_CLAIM not in result.reasons
        assert layered._EXTERNAL_INACTIVE_NOTE not in result.reasons

        # Kasus 2: Rate limit 429 (provider skipped) -> hasil mencurigakan
        monkeypatch.setattr(settings, "google_safe_browsing_api_key", "kunci-uji")
        mock_transport["safebrowsing.googleapis.com"] = httpx.Response(429)
        result_429, trace_429 = run(layered.analyze_url("https://bit.ly/abc123"))
        assert trace_429.signals_summary is not None
        assert trace_429.signals_summary["threat_intel_status"] == "skipped"
        assert layered._EXTERNAL_PHISHING_CLAIM not in result_429.reasons
        assert layered._EXTERNAL_INACTIVE_NOTE not in result_429.reasons
        assert result_429.reasons[0] == detector._SHORTENER_REASON

        # Kasus 3: Timeout / unavailable (provider gagal) -> hasil mencurigakan
        def timeout_handler(request):
            raise httpx.TimeoutException("timeout")

        mock_transport["safebrowsing.googleapis.com"] = timeout_handler
        result_err, trace_err = run(layered.analyze_url("https://promo-hadiah.example/claim"))
        assert trace_err.signals_summary is not None
        assert trace_err.signals_summary["threat_intel_status"] == "unavailable"
        assert layered._EXTERNAL_PHISHING_CLAIM not in result_err.reasons


class TestSafeRedirectUnshortener:
    def test_redirect_dua_lompatan_mengikuti_vonis_tujuan_akhir(
        self, monkeypatch, mock_transport
    ):
        from app.services import passive

        async def public_ips(host, timeout):
            return [] if host in ("127.0.0.1", "localhost") else [host]

        monkeypatch.setattr(passive, "_resolve_public_ips", public_ips)
        mock_transport["bit.ly"] = httpx.Response(
            301, headers={"location": "https://hop.example/go"}
        )
        mock_transport["hop.example"] = httpx.Response(
            302, headers={"location": "https://id.wikipedia.org"}
        )
        mock_transport["id.wikipedia.org"] = httpx.Response(200)

        result, trace = run(layered.analyze_url("https://bit.ly/wiki"))

        assert result.risk_level == "low"
        assert trace.redirect is not None
        assert trace.redirect.status == "resolved"
        assert trace.redirect.hops == 2
        assert trace.signals_summary is not None
        assert trace.signals_summary["is_shortener"] is True
        assert trace.signals_summary["resolved_url"] == "https://id.wikipedia.org"
        assert trace.signals_summary["redirect_hops"] == 2
        assert trace.signals_summary["registrable_domain"] == "wikipedia.org"
        assert "wikipedia.org" in result.reasons[0]

    def test_redirect_ke_phishing_menaikkan_ke_tinggi_dan_fallback_405(
        self, monkeypatch
    ):
        from app.services import http, passive

        async def public_ips(host, timeout):
            return [host]

        monkeypatch.setattr(passive, "_resolve_public_ips", public_ips)

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "s.id":
                if request.method == "HEAD":
                    return httpx.Response(405)
                return httpx.Response(
                    302, headers={"location": "https://secure-login.example/"}
                )
            if request.url.host == "secure-login.example":
                return httpx.Response(200)
            return httpx.Response(404)

        monkeypatch.setattr(
            http,
            "client",
            lambda timeout: httpx.AsyncClient(
                transport=httpx.MockTransport(handler), timeout=timeout
            ),
        )

        result, trace = run(layered.analyze_url("https://s.id/jebak"))

        assert result.risk_level == "high"
        assert trace.signals_summary is not None
        assert trace.signals_summary["resolved_url"] == "https://secure-login.example/"
        assert trace.signals_summary["registrable_domain"] == "secure-login.example"

    def test_proteksi_ssrf_memblokir_redirect_ke_ip_privat(
        self, monkeypatch, mock_transport
    ):
        from app.services import passive

        async def public_ips(host, timeout):
            return [host] if host == "bit.ly" else []

        monkeypatch.setattr(passive, "_resolve_public_ips", public_ips)
        mock_transport["bit.ly"] = httpx.Response(
            302, headers={"location": "http://127.0.0.1/admin"}
        )

        result, trace = run(layered.analyze_url("https://bit.ly/ssrf"))

        assert trace.redirect is not None
        assert trace.redirect.status == "blocked"
        assert trace.signals_summary is not None
        assert trace.signals_summary["resolved_url"] is None
        assert result.risk_level == "suspicious"

    def test_redirect_loop_dan_timeout_tidak_menggagalkan_scan(
        self, monkeypatch, mock_transport
    ):
        from app.services import http, passive

        async def public_ips(host, timeout):
            return [host]

        monkeypatch.setattr(passive, "_resolve_public_ips", public_ips)
        mock_transport["bit.ly"] = httpx.Response(
            302, headers={"location": "https://t.co/loop"}
        )
        mock_transport["t.co"] = httpx.Response(
            302, headers={"location": "https://bit.ly/loop"}
        )

        result_loop, trace_loop = run(layered.analyze_url("https://bit.ly/loop"))
        assert trace_loop.redirect is not None
        assert trace_loop.redirect.status == "loop"
        assert result_loop.risk_level == "suspicious"

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("timeout", request=request)

        monkeypatch.setattr(
            http,
            "client",
            lambda timeout: httpx.AsyncClient(
                transport=httpx.MockTransport(timeout_handler), timeout=timeout
            ),
        )
        result_err, trace_err = run(layered.analyze_url("https://bit.ly/lambat"))
        assert trace_err.redirect is not None
        assert trace_err.redirect.status == "error"
        assert trace_err.signals_summary is not None
        assert trace_err.signals_summary["resolved_url"] is None
        assert result_err.risk_level == "suspicious"

    def test_unshortener_cache_hit_miss_dan_gagal_tidak_dicache(
        self, db_session, monkeypatch
    ):
        from app.services import http, passive

        async def public_ips(host, timeout):
            return [host]

        monkeypatch.setattr(passive, "_resolve_public_ips", public_ips)

        calls = {"total": 0, "shortener": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["total"] += 1
            if request.url.host == "bit.ly":
                calls["shortener"] += 1
                if calls["total"] == 1:
                    raise httpx.TimeoutException("timeout sementara", request=request)
                return httpx.Response(
                    301, headers={"location": "https://id.wikipedia.org"}
                )
            return httpx.Response(200)

        monkeypatch.setattr(
            http,
            "client",
            lambda timeout: httpx.AsyncClient(
                transport=httpx.MockTransport(handler), timeout=timeout
            ),
        )

        # 1. Gagal sementara (timeout) -> tidak boleh di-cache
        res_fail, trace_fail = run(
            layered.analyze_url("https://bit.ly/cache-test", db=db_session)
        )
        assert trace_fail.redirect is not None
        assert trace_fail.redirect.status == "error"
        assert (
            threat_cache.get(
                db_session, threat_cache.unshorten_key("https://bit.ly/cache-test")
            )
            is None
        )

        # 2. Percobaan berikutnya berhasil (cache miss -> HTTP -> simpan ke cache)
        res_ok, trace_ok = run(
            layered.analyze_url("https://bit.ly/cache-test", db=db_session)
        )
        assert res_ok.risk_level == "low"
        assert "unshorten" not in trace_ok.cache_hits
        assert trace_ok.signals_summary is not None
        assert trace_ok.signals_summary["resolved_url"] == "https://id.wikipedia.org"
        shortener_calls_after_resolve = calls["shortener"]

        # 3. Panggilan ketiga -> cache hit, tanpa request HTTP tambahan ke bit.ly
        res_cached, trace_cached = run(
            layered.analyze_url("https://bit.ly/cache-test", db=db_session)
        )
        assert res_cached.risk_level == "low"
        assert "unshorten" in trace_cached.cache_hits
        assert calls["shortener"] == shortener_calls_after_resolve

    def test_dns_pinning_mengirim_request_ke_ip_tervalidasi_dengan_host_dan_sni(
        self, monkeypatch
    ):
        from app.services import http, passive

        async def resolve_ips(host, timeout):
            return ["93.184.216.34"]

        monkeypatch.setattr(passive, "_resolve_public_ips", resolve_ips)

        captured: list[tuple[str, str | None, str | None]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(
                (
                    request.url.host,
                    request.headers.get("host"),
                    request.extensions.get("sni_hostname"),
                )
            )
            if request.headers.get("host") == "bit.ly":
                return httpx.Response(
                    302, headers={"location": "https://id.wikipedia.org"}
                )
            return httpx.Response(200)

        monkeypatch.setattr(
            http,
            "client",
            lambda timeout: httpx.AsyncClient(
                transport=httpx.MockTransport(handler), timeout=timeout
            ),
        )

        res = run(passive.resolve_short_url("https://bit.ly/pin-uji"))
        assert res.status == "resolved"
        assert res.final_url == "https://id.wikipedia.org"
        assert captured[0] == ("93.184.216.34", "bit.ly", "bit.ly")
        assert captured[1] == (
            "93.184.216.34",
            "id.wikipedia.org",
            "id.wikipedia.org",
        )

    def test_inspect_tls_menggunakan_ip_yang_dipin_dengan_sni_asli(self, monkeypatch):
        from app.services import passive

        async def resolve_ips(host, timeout):
            return ["93.184.216.34"]

        monkeypatch.setattr(passive, "_resolve_public_ips", resolve_ips)

        seen_connect: dict[str, object] = {}

        class FakeWriter:
            def get_extra_info(self, key):
                if key == "ssl_object":
                    class FakeSsl:
                        def getpeercert(self):
                            return {
                                "issuer": ((("organizationName", "Let's Encrypt"),),),
                                "notAfter": "Dec 31 23:59:59 2030 GMT",
                            }

                    return FakeSsl()
                return None

            def close(self):
                pass

            async def wait_closed(self):
                pass

        async def fake_open_connection(host, port, **kwargs):
            seen_connect["host"] = host
            seen_connect["port"] = port
            seen_connect["server_hostname"] = kwargs.get("server_hostname")
            return None, FakeWriter()

        monkeypatch.setattr(asyncio, "open_connection", fake_open_connection)

        tls = run(passive.inspect_tls("contoh.com", 1.5))
        assert tls.status == "ok"
        assert tls.issuer == "Let's Encrypt"
        assert seen_connect == {
            "host": "93.184.216.34",
            "port": 443,
            "server_hostname": "contoh.com",
        }
