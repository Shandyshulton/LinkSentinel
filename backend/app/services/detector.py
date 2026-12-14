"""Mesin deteksi phishing — Lapisan 1 (heuristik lokal).

Setiap aturan menambah bobot risiko dan satu alasan berbahasa Indonesia.
Total bobot dipetakan menjadi tiga tingkat: rendah (1), mencurigakan (2),
tinggi (3).

Modul ini murni sinkron dan **tidak** melakukan I/O jaringan. Orkestrasi
berlapis (threat intelligence, RDAP, TLS) ada di ``services/layered.py``.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from urllib.parse import urlparse

# Ambang pemetaan bobot -> tingkat risiko (mode normal)
_SUSPICIOUS_THRESHOLD = 3
_HIGH_THRESHOLD = 6

# Mode ketat: lebih sensitif (ambang lebih rendah) dan short-circuit hanya
# ketika keyakinan lokal sangat tinggi.
_STRICT_SUSPICIOUS_THRESHOLD = 2
_STRICT_HIGH_THRESHOLD = 5
_STRICT_SHORTCIRCUIT_WEIGHT = 8

# Daftar domain tepercaya (allowlist sederhana) -> mengurangi risiko
_TRUSTED_DOMAINS = {
    "wikipedia.org",
    "google.com",
    "github.com",
    "microsoft.com",
    "apple.com",
    "mozilla.org",
}

# Pola domain yang kuat terindikasi phishing (daftar hitam lokal).
_PHISHING_BLACKLIST = [
    "verifikasi-akun",
    "login-aman",
    "akun-terblokir",
    "secure-login",
    "verify-account",
]

# Pola mencurigakan namun belum tentu phishing kuat (mis. promosi/hadiah).
_SUSPICIOUS_PATTERNS = [
    "promo-hadiah",
    "hadiah-gratis",
    "promo",
    "giveaway",
    "bonus-besar",
]

# Kata kunci kredensial/verifikasi akun yang khas phishing peniru halaman masuk.
_CREDENTIAL_KEYWORDS = [
    "verifikasi",
    "verify",
    "login",
    "signin",
    "secure",
    "account",
    "akun",
    "update",
    "confirm",
    "banking",
    "wallet",
    "password",
    "sandi",
]

# TLD yang relatif lebih berisiko (contoh umum)
_RISKY_TLDS = {".zip", ".xyz", ".top", ".tk", ".ml", ".ga", ".cf", ".gq", ".click"}

# Layanan URL shortener
_SHORTENERS = {
    "bit.ly",
    "tinyurl.com",
    "goo.gl",
    "t.co",
    "ow.ly",
    "is.gd",
    "cutt.ly",
    "s.id",
    "rb.gy",
    "shorturl.at",
    "tiny.cc",
}

_HTTPS_CAUTION_NOTE = "Koneksi menggunakan HTTPS; ini bukan jaminan keamanan."
_SHORTENER_REASON = (
    "Tautan menggunakan layanan pemendek URL; alamat tujuan akhir "
    "tidak terlihat secara langsung sebelum dibuka."
)


@dataclass
class DetectionResult:
    risk_level: str  # "low" | "suspicious" | "high"
    risk_score: int  # 1 | 2 | 3
    reasons: list[str]


@dataclass
class LocalAnalysis:
    """Keluaran Lapisan 1: bobot heuristik + konteks URL."""

    url: str
    host: str
    registrable: str
    scheme: str
    is_ip: bool
    is_trusted: bool
    is_shortener: bool
    weight: int
    reasons: list[str] = field(default_factory=list)
    positive_notes: list[str] = field(default_factory=list)


class InvalidUrlError(ValueError):
    """Diangkat ketika URL tidak dapat diurai/divalidasi."""


def _registrable_domain(host: str) -> str:
    """Ambil domain level teratas yang dapat didaftarkan (perkiraan sederhana)."""
    parts = host.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def normalize_and_validate(raw_url: str) -> tuple[str, str]:
    """Validasi URL dan kembalikan (url_ternormalisasi, host)."""
    url = raw_url.strip()
    if not url:
        raise InvalidUrlError("URL kosong.")

    if any(c.isspace() for c in url):
        raise InvalidUrlError("URL tidak boleh mengandung spasi.")

    if "://" in url:
        scheme = url.split("://", 1)[0].lower()
        if scheme not in ("http", "https"):
            raise InvalidUrlError(
                "Hanya tautan http:// atau https:// yang dapat diperiksa."
            )
    else:
        # Tanpa skema: anggap https:// — aman karena kita hanya menganalisis pola.
        url = f"https://{url}"

    parsed = urlparse(url)
    if not parsed.netloc:
        raise InvalidUrlError("Alamat domain tidak ditemukan pada URL.")

    host = parsed.hostname or ""
    if not host:
        raise InvalidUrlError("Nama domain tidak valid.")

    if "." not in host and host != "localhost":
        raise InvalidUrlError("Nama domain tidak valid.")

    return url, host.lower()


def local_analysis(raw_url: str) -> LocalAnalysis:
    """Jalankan ke-10 aturan heuristik lokal dan kembalikan sinyal mentahnya."""
    url, host = normalize_and_validate(raw_url)
    parsed = urlparse(url)

    weight = 0
    reasons: list[str] = []
    positive_notes: list[str] = []
    registrable = _registrable_domain(host)

    # 1. Allowlist domain tepercaya
    is_trusted = registrable in _TRUSTED_DOMAINS
    if is_trusted:
        positive_notes.append(
            "Domain dikenal dan tidak terdeteksi dalam daftar phishing yang diperiksa."
        )

    # 2a. Daftar hitam phishing kuat
    for pattern in _PHISHING_BLACKLIST:
        if pattern in host:
            weight += 4
            reasons.append("Domain terdeteksi dalam daftar phishing yang diperiksa.")
            break

    # 2b. Pola mencurigakan (promosi/hadiah): bobot sedang
    matched_promo = False
    for pattern in _SUSPICIOUS_PATTERNS:
        if pattern in host:
            matched_promo = True
            weight += 3
            reasons.append(
                "Domain bernuansa promosi hadiah dan mengarah ke halaman klaim."
            )
            reasons.append("Reputasi domain masih terbatas.")
            break

    # 3. Penggunaan alamat IP sebagai host
    is_ip = False
    try:
        ipaddress.ip_address(host)
        is_ip = True
        weight += 3
        reasons.append("Alamat menggunakan IP langsung, bukan nama domain resmi.")
    except ValueError:
        pass

    # 4. Pola verifikasi/login pada domain atau path
    full = (host + parsed.path).lower()
    matched_keywords = [kw for kw in _CREDENTIAL_KEYWORDS if kw in full]
    if not is_trusted and not matched_promo and matched_keywords:
        weight += 2
        reasons.append(
            "Alamat menggunakan pola verifikasi akun untuk mengarahkan ke halaman masuk."
        )

    # 5. Subdomain berlebihan (teknik penyamaran)
    if host.count(".") >= 3:
        weight += 2
        reasons.append("Struktur subdomain berlapis yang menyamarkan domain asli.")

    # 6. Tanda hubung berlebihan pada domain
    if registrable.count("-") >= 2:
        weight += 1
        reasons.append("Nama domain memakai banyak tanda hubung, pola umum phishing.")

    # 7. TLD berisiko
    for tld in _RISKY_TLDS:
        if host.endswith(tld):
            weight += 2
            reasons.append(f"Domain memakai ekstensi berisiko ({tld}).")
            break

    # 8. URL shortener
    is_shortener = registrable in _SHORTENERS
    if is_shortener:
        weight += 3
        reasons.append(_SHORTENER_REASON)

    # 9. Tanpa HTTPS
    if parsed.scheme != "https":
        weight += 1
        reasons.append("Koneksi tidak memakai HTTPS.")
    else:
        positive_notes.append(_HTTPS_CAUTION_NOTE)

    # 10. Karakter mencurigakan ('@' pada URL)
    if "@" in url:
        weight += 3
        reasons.append("URL mengandung karakter '@' yang dapat menyembunyikan tujuan.")

    return LocalAnalysis(
        url=url,
        host=host,
        registrable=registrable,
        scheme=parsed.scheme,
        is_ip=is_ip,
        is_trusted=is_trusted,
        is_shortener=is_shortener,
        weight=weight,
        reasons=reasons,
        positive_notes=positive_notes,
    )


def level_for_weight(weight: int, *, strict: bool = False) -> tuple[str, int]:
    """Petakan bobot heuristik ke (risk_level, risk_score)."""
    if strict:
        suspicious, high = _STRICT_SUSPICIOUS_THRESHOLD, _STRICT_HIGH_THRESHOLD
    else:
        suspicious, high = _SUSPICIOUS_THRESHOLD, _HIGH_THRESHOLD

    if weight >= high:
        return "high", 3
    if weight >= suspicious:
        return "suspicious", 2
    return "low", 1


def needs_external_check(local: LocalAnalysis, *, strict: bool = False) -> bool:
    """Apakah Lapisan 2/3 perlu dijalankan, atau cukup short-circuit?

    Mode normal: lewati eksternal bila sudah Tinggi (hemat kuota & latensi).
    Mode ketat: hanya short-circuit pada keyakinan lokal yang sangat tinggi
    (bobot >= 8), sehingga lebih banyak URL diverifikasi silang.
    """
    threshold = _STRICT_SHORTCIRCUIT_WEIGHT if strict else _HIGH_THRESHOLD
    return local.weight < threshold


def finalize_reasons(
    level: str, reasons: list[str], positive_notes: list[str]
) -> list[str]:
    """Lengkapi daftar alasan agar informatif sesuai tingkat risiko."""
    final = list(reasons)
    if level == "low":
        concrete_positives = [n for n in positive_notes if n != _HTTPS_CAUTION_NOTE]
        caution_notes = [n for n in positive_notes if n == _HTTPS_CAUTION_NOTE]
        if not final and not concrete_positives:
            final.append("Tidak ditemukan pola alamat yang meniru layanan lain.")
        return concrete_positives + final + caution_notes
    if level == "suspicious":
        final.append("Tidak ada kecocokan pasti pada daftar phishing yang diperiksa.")
    else:
        if not any("tidak cocok" in r for r in final):
            final.append("Domain tidak cocok dengan alamat resmi layanan yang ditiru.")
    return final


def analyze(raw_url: str) -> DetectionResult:
    """Analisis lokal sinkron (Lapisan 1 saja) — kompatibel dengan kode lama."""
    local = local_analysis(raw_url)
    level, score = level_for_weight(local.weight)
    return DetectionResult(
        risk_level=level,
        risk_score=score,
        reasons=finalize_reasons(level, local.reasons, local.positive_notes),
    )
