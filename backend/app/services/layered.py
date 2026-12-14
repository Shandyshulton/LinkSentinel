"""Orkestrasi deteksi berlapis (layered hybrid detection).

Lapisan 1 (heuristik lokal) selalu jalan. Bila skor lokal belum mencapai
ambang short-circuit, Lapisan 2 (Safe Browsing / VirusTotal) dan Lapisan 3
(RDAP umur domain + metadata TLS) dijalankan **paralel** dengan
``asyncio.gather`` agar total latensi tetap singkat.

Prinsip:
  * Hemat kuota: hasil eksternal di-cache di PostgreSQL dengan TTL.
  * Graceful fallback: kegagalan lapisan luar tidak pernah membuat scan
    ``failed`` — hasil lokal tetap dikembalikan.
  * Tidak pernah mengunduh isi halaman target.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.config import settings
from app.services import detector, ml_scorer, passive, threat_cache, threat_intel
from app.services.detector import DetectionResult, InvalidUrlError, LocalAnalysis

logger = logging.getLogger(__name__)

# Bobot tambahan dari sinyal pasif. Domain yang baru didaftarkan (<30 hari)
# sudah cukup untuk menandai "mencurigakan" meski tanpa sinyal lain.
_NEW_DOMAIN_WEIGHT = 3
_NEW_DOMAIN_DAYS = 30
_TLS_INVALID_WEIGHT = 2
_TLS_EXPIRING_DAYS = 14
_TLS_EXPIRING_WEIGHT = 1

# Ambang "kasus abu-abu": heuristik lokal belum menandai apa pun (bobot < 3,
# yaitu batas "mencurigakan" di detector). Hanya di sini sinyal ML boleh
# menaikkan risiko.
_GREY_MAX_WEIGHT = 3


@dataclass
class LayerTrace:
    """Jejak eksekusi tiap lapisan (untuk debugging & pengujian)."""

    local_weight: int
    short_circuited: bool = False
    providers: list[threat_intel.ProviderVerdict] = field(default_factory=list)
    rdap: passive.RdapInfo | None = None
    tls: passive.TlsInfo | None = None
    redirect: passive.RedirectResult | None = None
    cache_hits: list[str] = field(default_factory=list)
    ml_probability: float | None = None
    ml_boost_applied: bool = False
    signals_summary: dict | None = None


def _threat_intel_status(trace: LayerTrace) -> str:
    if any(v.is_threat or v.status == "threat" for v in trace.providers):
        return "threat_detected"
    if any(v.status == "clean" for v in trace.providers):
        return "clean"
    if trace.providers and all(v.status == "skipped" for v in trace.providers):
        return "skipped"
    intel_configured = settings.external_lookups_enabled and bool(
        settings.google_safe_browsing_api_key or settings.virustotal_api_key
    )
    if trace.short_circuited or not intel_configured:
        return "skipped"
    return "unavailable"


def _build_signals_summary(
    eval_local: LocalAnalysis,
    trace: LayerTrace,
    *,
    is_shortener: bool,
    resolved_url: str | None,
) -> dict:
    tls_valid: bool | None = None
    tls_issuer: str | None = None
    if trace.tls is not None:
        tls_issuer = trace.tls.issuer
        if trace.tls.status == "ok":
            tls_valid = True
        elif trace.tls.status == "invalid":
            tls_valid = False

    return {
        "registrable_domain": eval_local.registrable,
        "domain_age_days": trace.rdap.age_days if trace.rdap is not None else None,
        "is_shortener": is_shortener,
        "resolved_url": resolved_url,
        "redirect_hops": trace.redirect.hops if trace.redirect is not None else 0,
        "uses_https": eval_local.scheme == "https",
        "tls_issuer": tls_issuer,
        "tls_valid": tls_valid,
        "threat_intel_status": _threat_intel_status(trace),
        "ml_boost_applied": trace.ml_boost_applied,
    }


def _collect_positive_notes(local: LocalAnalysis, trace: LayerTrace) -> list[str]:
    notes: list[str] = []
    if any(n != detector._HTTPS_CAUTION_NOTE for n in local.positive_notes):
        notes.extend(
            n for n in local.positive_notes if n != detector._HTTPS_CAUTION_NOTE
        )
    if _threat_intel_status(trace) == "clean":
        notes.append("Tidak ditemukan ancaman pada pemeriksaan reputasi eksternal.")
    if (
        trace.rdap is not None
        and trace.rdap.status == "ok"
        and trace.rdap.age_days is not None
        and trace.rdap.age_days >= 365
    ):
        notes.append("Domain sudah terdaftar cukup lama (lebih dari 1 tahun).")
    if trace.tls is not None and trace.tls.status == "ok":
        if trace.tls.issuer:
            notes.append(f"Sertifikat HTTPS valid (diterbitkan oleh {trace.tls.issuer}).")
        else:
            notes.append("Sertifikat HTTPS valid.")
    if detector._HTTPS_CAUTION_NOTE in local.positive_notes:
        notes.append(detector._HTTPS_CAUTION_NOTE)
    return notes


_EXTERNAL_PHISHING_CLAIM = "Tidak ada kecocokan pasti pada daftar phishing yang diperiksa."
_EXTERNAL_INACTIVE_NOTE = (
    "Pemeriksaan daftar ancaman eksternal tidak aktif; penilaian didasarkan "
    "pada struktur tautan dan informasi domain."
)


def _sync_reasons_with_layers(
    reasons: list[str],
    *,
    level: str,
    is_shortener: bool,
    intel_status: str,
    resolved_note: str | None = None,
    unresolved_note: str | None = None,
) -> list[str]:
    """Sinkronkan narasi alasan dengan status lapisan aktual dan prioritas urutan."""
    synced = list(reasons)

    if intel_status in ("skipped", "unavailable"):
        synced = [r for r in synced if r != _EXTERNAL_PHISHING_CLAIM]
        if (
            intel_status == "unavailable"
            and level == "suspicious"
            and _EXTERNAL_INACTIVE_NOTE not in synced
        ):
            synced.append(_EXTERNAL_INACTIVE_NOTE)

    if resolved_note:
        synced = [r for r in synced if r != resolved_note]
        synced.insert(0, resolved_note)
    elif is_shortener:
        if unresolved_note and unresolved_note not in synced:
            synced.insert(0, unresolved_note)
        if detector._SHORTENER_REASON in synced:
            synced.remove(detector._SHORTENER_REASON)
            synced.insert(0, detector._SHORTENER_REASON)

    return synced


async def analyze_url(
    raw_url: str,
    *,
    db: Session | None = None,
    strict_mode: bool = False,
) -> tuple[DetectionResult, LayerTrace]:
    """Jalankan deteksi berlapis dan kembalikan (hasil, jejak lapisan)."""
    initial_local = detector.local_analysis(raw_url)
    eval_local = initial_local
    trace = LayerTrace(local_weight=initial_local.weight)

    resolved_note: str | None = None
    unresolved_note: str | None = None
    resolved_url: str | None = None

    if initial_local.is_shortener and settings.passive_signals_enabled:
        unshorten_cache_key = threat_cache.unshorten_key(initial_local.url)
        cached_unshorten = (
            threat_cache.get(db, unshorten_cache_key) if db is not None else None
        )
        if isinstance(cached_unshorten, dict) and cached_unshorten.get("final_url"):
            trace.cache_hits.append("unshorten")
            redirect_res = passive.RedirectResult(
                status="resolved",
                final_url=str(cached_unshorten["final_url"]),
                hops=int(cached_unshorten.get("hops", 0)),
            )
        else:
            redirect_res = await passive.resolve_short_url(
                initial_local.url, max_hops=4, timeout=1.5
            )
            if (
                db is not None
                and redirect_res.status == "resolved"
                and redirect_res.final_url
            ):
                threat_cache.put(
                    db,
                    unshorten_cache_key,
                    {
                        "status": "resolved",
                        "final_url": redirect_res.final_url,
                        "hops": redirect_res.hops,
                    },
                    ttl_seconds=7200,
                    domain=initial_local.registrable,
                )
        trace.redirect = redirect_res
        if (
            redirect_res.status == "resolved"
            and redirect_res.final_url
            and redirect_res.final_url != initial_local.url
        ):
            try:
                eval_local = detector.local_analysis(redirect_res.final_url)
                resolved_url = eval_local.url
                trace.local_weight = eval_local.weight
                resolved_note = (
                    f"Tautan menggunakan layanan pemendek URL "
                    f"({initial_local.registrable}) yang mengarah ke "
                    f"{eval_local.registrable}."
                )
            except InvalidUrlError:
                eval_local = initial_local
                unresolved_note = (
                    "Tautan pemendek mengarah ke alamat tujuan yang tidak valid."
                )
        elif redirect_res.status == "blocked":
            unresolved_note = (
                "Tautan pemendek mengarah ke alamat jaringan internal atau tidak aman."
            )
        else:
            unresolved_note = (
                "Tautan pemendek tidak dapat ditelusuri tujuan akhirnya."
            )

    score_weight = eval_local.weight
    reasons = list(eval_local.reasons)

    # Lapisan 1.5 — skorer ML linear (murni CPU, tanpa jaringan). Hanya bekerja
    # sebagai penguat di kasus abu-abu: URL yang sudah dinilai Tinggi oleh
    # heuristik tidak perlu diubah, dan URL berisiko rendah tidak boleh
    # dinaikkan hanya karena model.
    ml_reason, ml_weight = _ml_signal(eval_local, trace)
    score_weight += ml_weight
    if ml_weight > 0:
        trace.ml_boost_applied = True
    if ml_reason:
        reasons.append(ml_reason)

    if not detector.needs_external_check(eval_local, strict=strict_mode) or not (
        settings.external_lookups_enabled
    ):
        trace.short_circuited = True
    else:
        extra_weight, external_reasons = await _run_external_layers(
            eval_local, db=db, trace=trace
        )
        score_weight += extra_weight
        reasons.extend(external_reasons)

    level, score = detector.level_for_weight(score_weight, strict=strict_mode)
    # Sinyal eksternal yang menandai ancaman selalu menaikkan ke Tinggi.
    if any(v.is_threat for v in trace.providers):
        level, score = "high", 3

    trace.signals_summary = _build_signals_summary(
        eval_local,
        trace,
        is_shortener=initial_local.is_shortener,
        resolved_url=resolved_url,
    )
    positive_notes = _collect_positive_notes(eval_local, trace)
    final_reasons = detector.finalize_reasons(level, reasons, positive_notes)
    final_reasons = _sync_reasons_with_layers(
        final_reasons,
        level=level,
        is_shortener=initial_local.is_shortener,
        intel_status=trace.signals_summary["threat_intel_status"],
        resolved_note=resolved_note,
        unresolved_note=unresolved_note,
    )

    return (
        DetectionResult(
            risk_level=level,
            risk_score=score,
            reasons=final_reasons,
        ),
        trace,
    )


def _ml_signal(
    local: LocalAnalysis, trace: LayerTrace
) -> tuple[str | None, int]:
    """Sinyal penguat dari skorer ML linear (Lapisan 1.5).

    Sengaja **konservatif**: hanya aktif di kasus abu-abu (heuristik lokal
    menilai rendah, ML sangat yakin phishing) agar tidak menaikkan URL aman
    yang panjang/berparameter — model linear memang punya FPR ~7% pada data
    uji. URL yang sudah dinilai Tinggi oleh heuristik tidak diubah.
    """
    score = ml_scorer.score_url(local.url)
    if score is None:
        return None, 0

    trace.ml_probability = score.probability

    # Domain tepercaya (allowlist) tidak dinaikkan oleh model: FPR model linear
    # memang ~7% pada data uji, umumnya karena URL panjang/berparameter.
    if local.is_trusted:
        return None, 0

    # Ini sinyal PENGUAT: harus ada minimal satu indikasi heuristik dulu.
    # Tanpa syarat ini, model linear menaikkan URL netral (mis. domain sangat
    # pendek) hanya karena bias data latih — FPR naik tanpa manfaat.
    if local.weight < 1 or local.weight >= _GREY_MAX_WEIGHT:
        return None, 0

    if score.probability < ml_scorer.HIGH_CONFIDENCE:
        return None, 0

    reason = "Model pembelajaran mesin menilai alamat ini sangat mirip pola phishing"
    if score.reason:
        reason += f": {score.reason}"
    # Cukup untuk mencapai "mencurigakan", bukan melompat ke Tinggi.
    weight = max(0, _GREY_MAX_WEIGHT - local.weight)
    return reason.rstrip(". ") + ".", weight


async def _run_external_layers(
    local: LocalAnalysis, *, db: Session | None, trace: LayerTrace
) -> tuple[int, list[str]]:
    """Jalankan Lapisan 2 & 3 secara paralel; gabungkan bobot & alasan.

    Cache dibaca lebih dulu dan ditulis setelah ``gather`` agar ``Session``
    sinkron tidak dipakai berselang-seling di dalam task (satu sesi, satu
    thread, satu waktu).
    """
    extra_weight = 0
    extra_reasons: list[str] = []

    intel_enabled = settings.external_lookups_enabled and (
        settings.google_safe_browsing_api_key or settings.virustotal_api_key
    )
    rdap_enabled = settings.passive_signals_enabled and not local.is_ip
    tls_enabled = (
        rdap_enabled and settings.tls_probe_enabled and local.scheme == "https"
    )

    # --- Fase 1: baca cache (sinkron, sebelum paralelisasi) ------------------
    intel_key = threat_cache.url_key(local.url)
    rdap_key = threat_cache.rdap_key(local.registrable)

    cached_intel: list[threat_intel.ProviderVerdict] | None = None
    cached_rdap: passive.RdapInfo | None = None

    if db is not None:
        if intel_enabled:
            payload = threat_cache.get(db, intel_key)
            if payload is not None:
                cached_intel = threat_intel.load_cached(payload)
                trace.cache_hits.append("threat_intel")
        if rdap_enabled:
            payload = threat_cache.get(db, rdap_key)
            if payload is not None:
                cached_rdap = passive.RdapInfo.from_cache(payload)
                trace.cache_hits.append("rdap")

    # --- Fase 2: panggilan jaringan paralel ---------------------------------
    tasks: dict[str, asyncio.Task] = {}
    if intel_enabled and cached_intel is None:
        tasks["intel"] = asyncio.create_task(
            threat_intel.run_providers(
                local.url,
                safe_browsing_key=settings.google_safe_browsing_api_key,
                virustotal_key=settings.virustotal_api_key,
                timeout=settings.safe_browsing_timeout,
            )
        )
    if rdap_enabled and cached_rdap is None:
        tasks["rdap"] = asyncio.create_task(
            passive.lookup_domain_age(local.registrable, settings.rdap_timeout)
        )
    if tls_enabled:
        tasks["tls"] = asyncio.create_task(
            passive.inspect_tls(local.host, settings.tls_timeout)
        )

    results: dict[str, object] = {}
    if tasks:
        gathered = await asyncio.gather(*tasks.values(), return_exceptions=True)
        for name, outcome in zip(tasks.keys(), gathered):
            if isinstance(outcome, BaseException):
                logger.info("Lapisan '%s' gagal dilewati: %s", name, type(outcome).__name__)
            else:
                results[name] = outcome

    # --- Fase 3: simpan cache & gabungkan sinyal ----------------------------
    intel = cached_intel if cached_intel is not None else results.get("intel")
    if isinstance(intel, list):
        trace.providers = intel
        for verdict in intel:
            extra_reasons.extend(verdict.reasons)
        cacheable = [v for v in intel if v.status in ("clean", "threat")]
        if db is not None and cached_intel is None and cacheable:
            threat_cache.put(
                db,
                intel_key,
                threat_intel.cache_payload(cacheable),
                ttl_hours=settings.threat_intel_cache_ttl_hours,
            )

    rdap = cached_rdap if cached_rdap is not None else results.get("rdap")
    if isinstance(rdap, passive.RdapInfo):
        trace.rdap = rdap
        if db is not None and cached_rdap is None and rdap.status in ("ok", "not_found"):
            threat_cache.put(
                db,
                rdap_key,
                rdap.to_cache(),
                ttl_hours=settings.rdap_cache_ttl_hours,
                domain=local.registrable,
            )
        if (
            rdap.status == "ok"
            and rdap.age_days is not None
            and rdap.age_days < _NEW_DOMAIN_DAYS
        ):
            extra_weight += _NEW_DOMAIN_WEIGHT
            extra_reasons.append(
                "Domain baru didaftarkan kurang dari 30 hari yang lalu, "
                "pola umum situs phishing sementara."
            )

    tls = results.get("tls")
    if isinstance(tls, passive.TlsInfo):
        trace.tls = tls
        if tls.status == "invalid":
            extra_weight += _TLS_INVALID_WEIGHT
            extra_reasons.append(
                "Sertifikat keamanan (HTTPS) tidak valid atau tidak tepercaya."
            )
        elif tls.days_left is not None and 0 <= tls.days_left < _TLS_EXPIRING_DAYS:
            extra_weight += _TLS_EXPIRING_WEIGHT
            extra_reasons.append(
                "Sertifikat keamanan (HTTPS) akan segera kedaluwarsa."
            )

    return extra_weight, extra_reasons


__all__ = [
    "LayerTrace",
    "analyze_url",
    "DetectionResult",
    "InvalidUrlError",
]
