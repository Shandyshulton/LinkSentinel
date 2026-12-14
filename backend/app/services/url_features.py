"""Ekstraktor fitur URL — satu sumber kebenaran untuk riset & produksi.

Modul ini **hanya** memakai library standar Python (``ipaddress``, ``math``,
``re``, ``urllib.parse``), sehingga aman dijalankan di produksi tanpa
``scikit-learn``/``pandas``. Skrip riset ``evaluation/export_weights.py`` dan
``evaluation/retrain_pipeline.py`` mengimpor modul yang sama, jadi urutan &
nama fitur selalu identik dengan vektor yang dipakai model linear.
"""

from __future__ import annotations

import ipaddress
import math
import re
from collections import Counter
from urllib.parse import parse_qsl, urlparse

from app.services import detector

# Urutan fitur HARUS stabil: model linear menyimpan koefisien per posisi.
FEATURE_NAMES: tuple[str, ...] = (
    "url_len",
    "host_len",
    "path_len",
    "num_dots",
    "num_hyphens",
    "num_digits",
    "num_subdomains",
    "has_at",
    "is_ip",
    "risky_tld",
    "cred_kw_in_host",
    "cred_kw_in_path",
    "brand_spoof_in_host_or_path",
    "host_entropy",
    "host_digit_ratio",
    "suspicious_redirect_param",
    "num_slash",
    "num_query",
)

# Deskripsi alasan berbahasa Indonesia, dipakai saat fitur menyumbang risiko.
FEATURE_REASONS: dict[str, str] = {
    "url_len": "URL jauh lebih panjang dari biasanya, pola umum untuk menyembunyikan tujuan.",
    "host_len": "Nama domain tidak wajar panjangnya.",
    "path_len": "Jalur (path) URL sangat panjang dan tidak lazim.",
    "num_dots": "Alamat memakai banyak titik, sering dipakai untuk menyamarkan domain.",
    "num_hyphens": "Nama domain memakai banyak tanda hubung, pola umum phishing.",
    "num_digits": "Alamat mengandung banyak angka, pola yang sering muncul pada tautan mencurigakan.",
    "num_subdomains": "Alamat memakai banyak subdomain sehingga domain asli sulit dikenali.",
    "has_at": "URL mengandung karakter '@' yang dapat menyembunyikan tujuan.",
    "is_ip": "Alamat menggunakan IP langsung, bukan nama domain resmi.",
    "risky_tld": "Domain memakai ekstensi yang sering disalahgunakan.",
    "cred_kw_in_host": "Nama domain/subdomain memuat kata kunci sensitif atau verifikasi akun.",
    "cred_kw_in_path": "Jalur (path) atau kueri URL memuat kata kunci sensitif atau verifikasi akun.",
    "brand_spoof_in_host_or_path": "Alamat mencantumkan nama merek/bank populer pada domain yang bukan situs resminya.",
    "host_entropy": "Nama domain memiliki pola karakter acak (entropi tinggi) yang tidak lazim.",
    "host_digit_ratio": "Proporsi angka pada nama domain terlalu tinggi, pola umum tautan palsu.",
    "suspicious_redirect_param": "URL mengandung parameter pengalihan (redirect) ke alamat eksternal lain.",
    "num_slash": "URL memakai banyak pemisah jalur.",
    "num_query": "URL memuat banyak parameter kueri.",
}

_EXTRA_SENSITIVE_KEYWORDS = ("otp", "pin", "konfirmasi", "hadiah", "klaim")
_SENSITIVE_KEYWORDS: tuple[str, ...] = tuple(
    dict.fromkeys((*detector._CREDENTIAL_KEYWORDS, *_EXTRA_SENSITIVE_KEYWORDS))
)
_SHORT_KW_PATTERNS: dict[str, re.Pattern[str]] = {
    kw: re.compile(rf"(?:^|[^a-z0-9]){re.escape(kw)}(?:[^a-z0-9]|$)")
    for kw in _SENSITIVE_KEYWORDS
    if len(kw) <= 3
}

_BRAND_OFFICIAL_DOMAINS: dict[str, set[str]] = {
    "bca": {"bca.co.id", "klikbca.com", "mybca.co.id"},
    "bri": {"bri.co.id"},
    "mandiri": {"bankmandiri.co.id", "mandiri.co.id", "livin.id"},
    "bni": {"bni.co.id"},
    "dana": {"dana.id"},
    "ovo": {"ovo.id"},
    "gopay": {"gopay.co.id", "gojek.com"},
    "shopee": {"shopee.co.id", "shopee.com", "shopeepay.co.id"},
    "tokopedia": {"tokopedia.com"},
    "jne": {"jne.co.id"},
    "jnt": {"jet.co.id", "jntexpress.com", "jtexpress.id"},
    "paypal": {"paypal.com"},
    "google": {
        "google.com",
        "google.co.id",
        "googleapis.com",
        "googleusercontent.com",
        "youtube.com",
        "gmail.com",
    },
    "apple": {"apple.com", "icloud.com"},
    "microsoft": {
        "microsoft.com",
        "live.com",
        "outlook.com",
        "office.com",
        "microsoftonline.com",
    },
}
_BRAND_PATTERNS: dict[str, re.Pattern[str]] = {
    brand: re.compile(rf"(?:^|[^a-z0-9]){re.escape(brand)}(?:[^a-z0-9]|$)")
    for brand in _BRAND_OFFICIAL_DOMAINS
}

_REDIRECT_PARAM_NAMES = {
    "redirect",
    "redirect_uri",
    "redirect_url",
    "next",
    "url",
    "return_to",
    "returnto",
    "goto",
    "dest",
    "destination",
    "target",
    "continue",
}


def _count_sensitive_keywords(text: str) -> float:
    if not text:
        return 0.0
    lowered = text.lower()
    count = 0
    for kw in _SENSITIVE_KEYWORDS:
        if len(kw) <= 3:
            if _SHORT_KW_PATTERNS[kw].search(lowered):
                count += 1
        elif kw in lowered:
            count += 1
    return float(count)


def _shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    total = len(text)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())


def _prepare(url: str) -> tuple[str, "urlparse"]:
    u = url.strip()
    if "://" not in u:
        u = f"https://{u}"
    return u, urlparse(u)


# Suffix dua bagian umum, agar jumlah subdomain setara ``tldextract`` tanpa
# menambah dependensi. Hanya untuk menghitung label, bukan validasi domain.
_MULTI_PART_SUFFIXES = {
    "co.id", "go.id", "ac.id", "web.id", "or.id", "sch.id", "net.id", "my.id",
    "co.uk", "org.uk", "ac.uk", "gov.uk", "co.jp", "ne.jp", "or.jp",
    "com.au", "net.au", "org.au", "com.br", "com.sg", "com.my", "co.in",
    "com.tr", "com.mx", "com.ar", "co.kr", "com.cn", "com.hk", "com.tw",
}


def _label_count(host: str) -> int:
    """Perkiraan jumlah label domain yang dapat didaftarkan (setara tldextract)."""
    labels = [part for part in host.split(".") if part]
    if len(labels) <= 2:
        return len(labels)
    suffix2 = ".".join(labels[-2:])
    # ".co.id" -> 2 label suffix + 1 domain = 3 label minimum.
    return 3 if suffix2 in _MULTI_PART_SUFFIXES else 2


def _registrable_and_body(host: str, is_ip: bool) -> tuple[str, str]:
    """Kembalikan (registrable_domain, host_tanpa_tld)."""
    labels = [part for part in host.split(".") if part]
    if is_ip or len(labels) <= 1:
        return host, host
    reg_labels = _label_count(host)
    registrable = ".".join(labels[-reg_labels:])
    tld_len = 2 if reg_labels == 3 and len(labels) >= 3 else 1
    body = ".".join(labels[:-tld_len]) or host
    return registrable, body


def _has_brand_spoof(host: str, path: str, registrable: str) -> float:
    target = f"{host}{path}".lower()
    for brand, pattern in _BRAND_PATTERNS.items():
        if pattern.search(target) and registrable not in _BRAND_OFFICIAL_DOMAINS[brand]:
            return 1.0
    return 0.0


def _has_suspicious_redirect(query: str) -> float:
    if not query:
        return 0.0
    for key, value in parse_qsl(query, keep_blank_values=True):
        if key.lower() in _REDIRECT_PARAM_NAMES:
            val = value.strip().lower()
            if val.startswith(("http://", "https://", "//")):
                return 1.0
    return 0.0


def extract_features(url: str) -> dict[str, float]:
    """Hitung vektor fitur URL sesuai ``FEATURE_NAMES``."""
    u, parsed = _prepare(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    query = parsed.query or ""
    path_and_query = f"{path}?{query}" if query else path

    try:
        ipaddress.ip_address(host)
        is_ip = 1.0
    except ValueError:
        is_ip = 0.0

    labels = [part for part in host.split(".") if part]
    registrable_labels = _label_count(host)
    registrable, host_body = _registrable_and_body(host, is_ip == 1.0)
    host_digits = sum(c.isdigit() for c in host)

    return {
        "url_len": float(len(u)),
        "host_len": float(len(host)),
        "path_len": float(len(path)),
        "num_dots": float(host.count(".")),
        "num_hyphens": float(host.count("-")),
        "num_digits": float(sum(c.isdigit() for c in u)),
        "num_subdomains": float(max(len(labels) - registrable_labels, 0)),
        "has_at": 1.0 if "@" in u else 0.0,
        "is_ip": is_ip,
        "risky_tld": 1.0 if any(host.endswith(t) for t in detector._RISKY_TLDS) else 0.0,
        "cred_kw_in_host": _count_sensitive_keywords(host),
        "cred_kw_in_path": _count_sensitive_keywords(path_and_query),
        "brand_spoof_in_host_or_path": _has_brand_spoof(host, path, registrable),
        "host_entropy": _shannon_entropy(host_body),
        "host_digit_ratio": float(host_digits / len(host)) if host else 0.0,
        "suspicious_redirect_param": _has_suspicious_redirect(query),
        "num_slash": float(u.count("/")),
        "num_query": float(u.count("?") + u.count("&")),
    }


def to_vector(features: dict[str, float]) -> list[float]:
    """Ubah dict fitur menjadi list terurut sesuai ``FEATURE_NAMES``."""
    return [features[name] for name in FEATURE_NAMES]
