"""Lapisan 2 — adapter threat intelligence eksternal (async).

Setiap provider mengembalikan ``ProviderVerdict``. Kegagalan jaringan,
timeout, atau HTTP 429 ditangkap dan dilaporkan sebagai ``skipped`` agar
pemindaian tetap menghasilkan penilaian lokal (tidak pernah jadi ``failed``).

Semua request memakai ``httpx.AsyncClient`` dengan timeout ketat dan hanya
mengirim URL (tidak pernah mengunduh isi halaman).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

import httpx

from app.services import http

logger = logging.getLogger(__name__)

_SAFE_BROWSING_URL = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
_VIRUSTOTAL_URL = "https://www.virustotal.com/api/v3/urls/{id}"


@dataclass
class ProviderVerdict:
    provider: str
    status: str  # "clean" | "threat" | "skipped" | "error"
    threat_types: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def is_threat(self) -> bool:
        return self.status == "threat"

    def to_cache(self) -> dict:
        return {
            "provider": self.provider,
            "status": self.status,
            "threat_types": self.threat_types,
            "reasons": self.reasons,
        }

    @classmethod
    def from_cache(cls, data: dict) -> "ProviderVerdict":
        return cls(
            provider=data.get("provider", ""),
            status=data.get("status", "skipped"),
            threat_types=list(data.get("threat_types", [])),
            reasons=list(data.get("reasons", [])),
        )


# Label ramah pengguna untuk tipe ancaman Safe Browsing.
_THREAT_LABELS = {
    "MALWARE": "malware",
    "SOCIAL_ENGINEERING": "phishing/rekayasa sosial",
    "UNWANTED_SOFTWARE": "perangkat lunak yang tidak diinginkan",
    "POTENTIALLY_HARMFUL_APPLICATION": "aplikasi berpotensi berbahaya",
}


def _safe_browsing_reason(types: list[str]) -> str:
    labels = [_THREAT_LABELS.get(t, t.lower()) for t in types] or ["ancaman"]
    return (
        "Terdaftar dalam basis data ancaman Google Safe Browsing sebagai "
        f"situs {', '.join(labels)}."
    )


async def check_safe_browsing(
    url: str, api_key: str, timeout: float
) -> ProviderVerdict:
    """Kueri Google Safe Browsing Lookup API v4 ``threatMatches:find``."""
    if not api_key:
        return ProviderVerdict("google_safe_browsing", "skipped")

    body = {
        "client": {"clientId": "linksentinel", "clientVersion": "1.0"},
        "threatInfo": {
            "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE"],
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": url}],
        },
    }

    try:
        async with http.client(timeout) as client:
            response = await client.post(
                _SAFE_BROWSING_URL, params={"key": api_key}, json=body
            )
            if response.status_code == 429:
                logger.warning("Safe Browsing: rate limit (429), dilewati")
                return ProviderVerdict("google_safe_browsing", "skipped")
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.info("Safe Browsing gagal dilewati: %s", type(exc).__name__)
        return ProviderVerdict("google_safe_browsing", "error")

    matches = data.get("matches") or []
    if not matches:
        return ProviderVerdict("google_safe_browsing", "clean")

    types = sorted({m.get("threatType", "") for m in matches if m.get("threatType")})
    return ProviderVerdict(
        "google_safe_browsing",
        "threat",
        threat_types=types,
        reasons=[_safe_browsing_reason(types)],
    )


async def check_virustotal(
    url: str, api_key: str, timeout: float
) -> ProviderVerdict:
    """Adapter opsional VirusTotal: cukup laporan URL, tanpa submit/scan."""
    if not api_key:
        return ProviderVerdict("virustotal", "skipped")

    import base64  # format URL id VirusTotal: base64url tanpa padding

    vt_id = base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")

    try:
        async with http.client(timeout) as client:
            response = await client.get(
                _VIRUSTOTAL_URL.format(id=vt_id),
                headers={"x-apikey": api_key},
            )
            if response.status_code == 429:
                logger.warning("VirusTotal: rate limit (429), dilewati")
                return ProviderVerdict("virustotal", "skipped")
            if response.status_code == 404:
                return ProviderVerdict("virustotal", "clean")
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.info("VirusTotal gagal dilewati: %s", type(exc).__name__)
        return ProviderVerdict("virustotal", "error")

    stats = (
        data.get("data", {})
        .get("attributes", {})
        .get("last_analysis_stats", {})
    )
    malicious = int(stats.get("malicious", 0) or 0)
    suspicious = int(stats.get("suspicious", 0) or 0)

    if malicious == 0 and suspicious == 0:
        return ProviderVerdict("virustotal", "clean")

    detail = f"{malicious} mesin menandai berbahaya"
    if suspicious:
        detail += f", {suspicious} mencurigakan"
    return ProviderVerdict(
        "virustotal",
        "threat",
        reasons=[f"VirusTotal: {detail}."],
    )


async def run_providers(
    url: str, *, safe_browsing_key: str, virustotal_key: str, timeout: float
) -> list[ProviderVerdict]:
    """Jalankan semua provider yang punya API key secara paralel."""
    import asyncio

    tasks = []
    if safe_browsing_key:
        tasks.append(check_safe_browsing(url, safe_browsing_key, timeout))
    if virustotal_key:
        tasks.append(check_virustotal(url, virustotal_key, timeout))
    if not tasks:
        return []

    results = await asyncio.gather(*tasks, return_exceptions=True)
    verdicts: list[ProviderVerdict] = []
    for result in results:
        if isinstance(result, ProviderVerdict):
            verdicts.append(result)
        else:
            logger.info("Provider gagal: %s", type(result).__name__)
    return verdicts


def cache_payload(verdicts: list[ProviderVerdict]) -> dict:
    return {"verdicts": [v.to_cache() for v in verdicts]}


def load_cached(payload: dict) -> list[ProviderVerdict]:
    return [ProviderVerdict.from_cache(v) for v in payload.get("verdicts", [])]


def dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)
