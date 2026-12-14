"""Lapisan 3 — sinyal pasif tanpa membuka halaman.

* **RDAP**: tanggal pendaftaran domain via ``https://rdap.org`` (tidak ada
  konten halaman yang diunduh).
* **Metadata TLS**: jabat tangan pasif ke port 443 untuk memeriksa validitas
  sertifikat dan penerbitnya. Tidak ada HTTP GET yang dikirim.

Pengaman: host yang resolve ke alamat privat/loopback/link-local dilewati agar
tidak dipakai sebagai jalur SSRF ke jaringan internal.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urlunparse

import httpx

from app.services import http

logger = logging.getLogger(__name__)

_RDAP_URL = "https://rdap.org/domain/{domain}"


@dataclass
class RdapInfo:
    status: str  # "ok" | "not_found" | "error" | "skipped"
    created: datetime | None = None
    age_days: int | None = None

    def to_cache(self) -> dict:
        return {
            "status": self.status,
            "created": self.created.isoformat() if self.created else None,
            "age_days": self.age_days,
        }

    @classmethod
    def from_cache(cls, data: dict) -> "RdapInfo":
        created_raw = data.get("created")
        created = datetime.fromisoformat(created_raw) if created_raw else None
        return cls(
            status=data.get("status", "skipped"),
            created=created,
            age_days=data.get("age_days"),
        )


@dataclass
class TlsInfo:
    status: str  # "ok" | "invalid" | "error" | "skipped"
    issuer: str | None = None
    not_after: datetime | None = None
    days_left: int | None = None


@dataclass
class RedirectResult:
    status: str  # "resolved" | "no_redirect" | "blocked" | "loop" | "error"
    final_url: str | None = None
    hops: int = 0


_REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}


async def _resolve_safe_public_target(url: str, timeout: float) -> str | None:
    """Validasi skema http/https serta proteksi SSRF; kembalikan IP yang di-pin."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    host = (parsed.hostname or "").strip().lower()
    if not host or host == "localhost":
        return None
    try:
        ip = ipaddress.ip_address(host)
        return str(ip) if _addr_is_public(str(ip)) else None
    except ValueError:
        ips = await _resolve_public_ips(host, timeout)
        return ips[0] if ips else None


def _build_pinned_request_args(
    url: str, pinned_ip: str
) -> tuple[str, dict[str, str], dict[str, str]]:
    """Bangun URL ber-IP yang di-pin beserta header Host & ekstensi SNI TLS."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if pinned_ip == host:
        return url, {}, {}

    formatted_ip = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
    netloc = f"{formatted_ip}:{parsed.port}" if parsed.port else formatted_ip
    pinned_url = urlunparse(parsed._replace(netloc=netloc))
    headers = {"Host": parsed.netloc}
    extensions = {"sni_hostname": host} if parsed.scheme.lower() == "https" else {}
    return pinned_url, headers, extensions


async def resolve_short_url(
    url: str, max_hops: int = 4, timeout: float = 1.5
) -> RedirectResult:
    """Telusuri redirect tautan pemendek secara aman (HEAD + fallback GET stream).

    Memvalidasi SSRF dan melakukan DNS pinning di setiap lompatan agar aman
    dari DNS rebinding maupun akses ke jaringan internal.
    """
    current = url.strip()
    pinned_ip = await _resolve_safe_public_target(current, timeout)
    if pinned_ip is None:
        return RedirectResult(status="blocked", final_url=None, hops=0)

    seen: set[str] = {current}
    hops = 0

    try:
        async with http.client(timeout) as client:
            for _ in range(max_hops + 1):
                target_url, req_headers, req_ext = _build_pinned_request_args(
                    current, pinned_ip
                )
                resp = await client.head(
                    target_url,
                    headers=req_headers,
                    extensions=req_ext,
                    follow_redirects=False,
                )
                status_code = resp.status_code
                location = resp.headers.get("location")

                if status_code == 405:
                    async with client.stream(
                        "GET",
                        target_url,
                        headers=req_headers,
                        extensions=req_ext,
                        follow_redirects=False,
                    ) as stream_resp:
                        status_code = stream_resp.status_code
                        location = stream_resp.headers.get("location")

                if status_code in _REDIRECT_STATUS_CODES and location:
                    next_url = urljoin(current, location.strip())
                    next_ip = await _resolve_safe_public_target(next_url, timeout)
                    if next_ip is None:
                        return RedirectResult(
                            status="blocked", final_url=None, hops=hops + 1
                        )
                    hops += 1
                    if hops > max_hops or next_url in seen:
                        return RedirectResult(
                            status="loop", final_url=None, hops=min(hops, max_hops)
                        )
                    seen.add(next_url)
                    current = next_url
                    pinned_ip = next_ip
                    continue

                if hops == 0:
                    return RedirectResult(status="no_redirect", final_url=None, hops=0)
                return RedirectResult(status="resolved", final_url=current, hops=hops)
    except (httpx.HTTPError, asyncio.TimeoutError, ValueError) as exc:
        logger.info("Penelusuran shortener gagal dilewati: %s", type(exc).__name__)
        return RedirectResult(status="error", final_url=None, hops=hops)

    return RedirectResult(status="loop", final_url=None, hops=hops)


def _addr_is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


async def _resolve_public_ips(host: str, timeout: float) -> list[str]:
    """Resolve host dan kembalikan daftar IP jika semuanya publik (proteksi SSRF)."""
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM), timeout
        )
    except (OSError, asyncio.TimeoutError):
        return []
    addrs = list(dict.fromkeys(info[4][0] for info in infos))
    if not addrs or not all(_addr_is_public(a) for a in addrs):
        return []
    return addrs


async def _host_is_public(host: str, timeout: float) -> bool:
    """Resolve host dan pastikan semua alamatnya publik (proteksi SSRF)."""
    return bool(await _resolve_public_ips(host, timeout))


def _parse_iso(value: str) -> datetime | None:
    try:
        text = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return None


async def lookup_domain_age(domain: str, timeout: float) -> RdapInfo:
    """Ambil umur domain dari RDAP. Tidak pernah melempar exception."""
    try:
        async with http.client(timeout) as client:
            response = await client.get(
                _RDAP_URL.format(domain=domain),
                headers={"Accept": "application/rdap+json"},
            )
            if response.status_code == 404:
                return RdapInfo("not_found")
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.info("RDAP gagal dilewati: %s", type(exc).__name__)
        return RdapInfo("error")

    created = None
    for event in data.get("events") or []:
        if event.get("eventAction") == "registration":
            created = _parse_iso(event.get("eventDate", ""))
            break

    if created is None:
        return RdapInfo("not_found")

    age_days = max((datetime.now(timezone.utc) - created).days, 0)
    return RdapInfo("ok", created=created, age_days=age_days)


async def inspect_tls(host: str, timeout: float) -> TlsInfo:
    """Jabat tangan TLS pasif untuk menilai sertifikat. Tanpa HTTP GET."""
    try:
        ip = ipaddress.ip_address(host)
        if not _addr_is_public(str(ip)):
            return TlsInfo("skipped")
        pinned_ip = str(ip)
    except ValueError:
        ips = await _resolve_public_ips(host, timeout)
        if not ips:
            return TlsInfo("skipped")
        pinned_ip = ips[0]

    context = ssl.create_default_context()
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(
                pinned_ip, 443, ssl=context, server_hostname=host
            ),
            timeout,
        )
        ssl_object = writer.get_extra_info("ssl_object")
        cert = ssl_object.getpeercert() if ssl_object else None
    except ssl.SSLCertVerificationError as exc:
        logger.info("TLS sertifikat tidak valid: %s", exc.reason)
        return TlsInfo("invalid")
    except (OSError, asyncio.TimeoutError) as exc:
        logger.info("TLS gagal dilewati: %s", type(exc).__name__)
        return TlsInfo("error")
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, ssl.SSLError):
                pass

    if not cert:
        return TlsInfo("invalid")

    issuer_parts = []
    for rdn in cert.get("issuer", ()):
        for key, value in rdn:
            if key in ("organizationName", "commonName"):
                issuer_parts.append(value)
    issuer = issuer_parts[0] if issuer_parts else None

    not_after = None
    if cert.get("notAfter"):
        try:
            not_after = datetime.fromtimestamp(
                ssl.cert_time_to_seconds(cert["notAfter"]), tz=timezone.utc
            )
        except ValueError:
            not_after = None

    days_left = (
        (not_after - datetime.now(timezone.utc)).days if not_after else None
    )
    return TlsInfo("ok", issuer=issuer, not_after=not_after, days_left=days_left)
