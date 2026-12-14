# LinkSentinel — Backend (FastAPI)

API deteksi phishing berbasis heuristik untuk aplikasi LinkSentinel.

## Stack

- Python + FastAPI
- SQLAlchemy 2.x + PostgreSQL (psycopg 3)
- Pydantic v2

## Prasyarat

- Python 3.14 (dites dengan 3.14.6)
- PostgreSQL berjalan (Laragon default: `localhost:5433`, user `postgres`, tanpa password)

## Setup

```powershell
# dari folder backend/
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# salin konfigurasi dan sesuaikan bila perlu
Copy-Item .env.example .env

# buat database
.\.venv\Scripts\python.exe scripts\create_db.py

# jalankan server (tabel dibuat otomatis saat startup)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Dokumentasi interaktif: http://localhost:8000/docs

> Jika sebelumnya sudah pernah membuat tabel `checks` tanpa kolom `owner_id`,
> jalankan sekali: `.\.venv\Scripts\python.exe scripts\migrate_owner_id.py`

> Untuk mengubah `settings` menjadi per-perangkat (dan melengkapi kolom
> kegagalan pada `checks`), jalankan sekali:
> `.\.venv\Scripts\python.exe scripts\migrate_settings_owner.py`
> Skrip ini idempotent: baris `settings` global lama diarsipkan ke
> `settings_legacy_backup`, bukan dihapus.

## Menjalankan test

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

Test memakai database terpisah `<nama>_test` (dibuat otomatis) dan
me-*rollback* setiap perubahan, sehingga database pengembangan tidak tersentuh.

## Identitas perangkat (pemisahan riwayat)

Setiap pemeriksaan diikat ke sebuah **ID perangkat anonim** yang dikirim klien
lewat header `X-Device-Id` (UUID yang dibuat & disimpan di `localStorage`
frontend). Semua endpoint `checks` dan `stats` memfilter berdasarkan ID ini,
sehingga riwayat satu pengguna tidak muncul di pengguna lain.

Catatan: ini **bukan autentikasi**, hanya pemisah tampilan. ID dikirim dari
klien sehingga bisa dipalsukan; untuk privasi sungguhan diperlukan login.
Request tanpa header `X-Device-Id` yang valid ditolak dengan `400`.

### Privasi log

Access log uvicorn dimatikan saat startup (`app/main.py`) agar URL yang
diperiksa dan header perangkat tidak pernah tercatat ke konsol/log.

## Endpoint

Semua endpoint di bawah (kecuali health) memerlukan header `X-Device-Id`.

| Method | Path | Fungsi |
|--------|------|--------|
| GET | `/api/health` | Health check (tanpa header) |
| POST | `/api/checks` | Periksa sebuah URL (body `{"url": "..."}`) |
| GET | `/api/checks` | Daftar riwayat device ini (filter: `risk_level`, `status`, `q`) |
| GET | `/api/checks/{id}` | Detail satu hasil (hanya milik device ini) |
| DELETE | `/api/checks` | Hapus riwayat device ini |
| GET | `/api/stats` | Ringkasan statistik device ini |
| GET | `/api/settings` | Baca preferensi perangkat (default tanpa INSERT) |
| PATCH | `/api/settings` | Ubah preferensi perangkat (UPSERT atomik) |
| POST | `/api/scans/{id}/feedback` | Umpan balik anonim atas hasil pemeriksaan |

### Preferensi per perangkat

Tabel `settings` kini satu baris per `owner_id` (UUID dari `X-Device-Id`).
`GET /api/settings` bersifat *lazy*: bila perangkat belum pernah menyimpan
preferensi, nilai default dikembalikan tanpa menulis ke database. `PATCH`
memakai `INSERT ... ON CONFLICT (owner_id) DO UPDATE` sehingga aman terhadap
permintaan bersamaan. Preferensi satu perangkat tidak memengaruhi perangkat lain.

### Riwayat kegagalan

Bila validasi URL gagal (HTTP 422) atau analisis error (HTTP 500) **dan**
perangkat mengaktifkan `save_history`, entri tetap disimpan dengan
`status="failed"`, `risk_level=null`, dan `error_message` berbahasa Indonesia.
Entri ini muncul di filter `?status=failed` dan dihitung pada `failed_count`
Statistik, tanpa mengubah distribusi `risk_level` (low/suspicious/high).

## Rate limiting (in-memory)

Tanpa Redis: sliding window `deque` per kunci, dipangkas otomatis dan kunci
lama dibersihkan berkala. Kunci = **grup endpoint + IP klien + `X-Device-Id`**,
jadi kuota scan tidak saling menghabiskan dengan settings/feedback.

| Endpoint | Batas |
|----------|-------|
| `POST /api/checks` (scan) | 25/menit **dan** 250/jam |
| feedback & settings | 30/menit |

Saat terlampaui: HTTP **429** + header `Retry-After` + pesan ramah Bahasa
Indonesia. Karena limiter berjalan sebagai dependency **sebelum** body endpoint,
respons 429 tidak pernah tercatat sebagai riwayat `status="failed"`.

Angka batas diatur lewat `.env` (`RATE_LIMIT_SCAN_PER_MINUTE`,
`RATE_LIMIT_SCAN_PER_HOUR`, `RATE_LIMIT_GENERAL_PER_MINUTE`,
`RATE_LIMIT_ENABLED`). Test mereset limiter otomatis per test.

## Skorer ML linear (zero-dependency)

`services/url_features.py` adalah **satu sumber kebenaran** untuk fitur URL
(15 fitur) yang dipakai bersama oleh riset (`evaluation/export_weights.py`) dan
produksi. `services/ml_scorer.py` memuat `app/data/ml_weights.json` dan menghitung
probabilitas phishing dengan `json` + `math` saja — `scikit-learn` tetap
terisolasi di venv riset.

Di `services/layered.py` skor ini menjadi Lapisan 1.5 yang bersifat
**penguat**: hanya menaikkan URL ke "Mencurigakan" bila heuristik lokal sudah
menemukan minimal satu indikasi (bobot 1–2, belum mencurigakan) **dan** model
sangat yakin (≥ 0.85). Domain allowlist dan URL tanpa indikasi tidak pernah
dinaikkan, karena model linear punya FPR ~7% pada data uji.

Memperbarui bobot:

```powershell
cd evaluation
.\.venv\Scripts\python.exe export_weights.py          # varian normalized (default)
```

Bila `ml_weights.json` hilang/korup, skorer gagal dengan aman (`available =
False`) dan layanan tetap berjalan dengan heuristik lokal.

## Feedback loop anonim

`POST /api/scans/{scan_id}/feedback` menerima `false_positive` (sistem menilai
berisiko, pengguna bilang aman) atau `false_negative` (sebaliknya), plus
`notes` opsional maks 200 karakter. Aturan:

* scan harus milik `X-Device-Id` yang sama (404 bila bukan);
* hanya scan `completed` yang bisa diberi umpan balik;
* satu umpan balik per scan per perangkat (409 bila duplikat).

Data terkumpul di tabel `scan_feedback` dan diekspor untuk benchmark berikutnya
via `evaluation/pull_feedback.py`.

Migrasi: `.\.venv\Scripts\python.exe scripts\migrate_feedback.py` (idempotent).

## Deteksi berlapis (layered hybrid detection)

Deteksi berjalan berlapis agar cepat dan hemat kuota:

1. **Lapisan 1 — heuristik lokal** (`services/detector.py`). 10 aturan berbobot,
   selalu dijalankan. Bila skor lokal sudah ≥ ambang Tinggi, lapisan luar
   **di-short-circuit** (tidak ada panggilan jaringan).
2. **Lapisan 2 — threat intelligence** (`services/threat_intel.py`). Google Safe
   Browsing `threatMatches:find` (utama) + adapter VirusTotal (opsional). API key
   kosong = lapisan dilewati tanpa error. Hasil ancaman menaikkan risiko ke
   **Tinggi**.
3. **Lapisan 3 — sinyal pasif** (`services/passive.py`). Umur domain via RDAP dan
   metadata sertifikat TLS (jabat tangan pasif, **tanpa** HTTP GET). Host privat
   dilewati (proteksi SSRF).

Lapisan 2 dan 3 dijalankan **paralel** (`asyncio.gather`) dengan timeout ketat
(2.5s / 2.0s / 1.5s). Kegagalan, timeout, maupun HTTP 429 tidak pernah membuat
scan `failed` — hasil lokal tetap dikembalikan.

**Cache:** tabel `threat_intel_cache` (PostgreSQL, tanpa Redis) menyimpan hasil
per `url_hash` SHA-256 dengan TTL 6 jam (threat intel) dan 24 jam (RDAP).
Kegagalan sementara tidak di-cache.

**Mode ketat** (`strict_mode` per perangkat) membuat lapisan luar dijalankan
lebih sering (short-circuit hanya bila bobot lokal ≥ 8) dan ambang risiko lebih
sensitif.

Konfigurasi (lihat `.env.example`): `GOOGLE_SAFE_BROWSING_API_KEY`,
`VIRUSTOTAL_API_KEY`, `EXTERNAL_LOOKUPS_ENABLED`, `PASSIVE_SIGNALS_ENABLED`,
`TLS_PROBE_ENABLED`, serta timeout/TTL terkait.

> Migrasi: `.\.venv\Scripts\python.exe scripts\migrate_layered_detection.py`
> (idempotent — membuat `threat_intel_cache` dan kolom `settings.strict_mode`).

## Tingkat risiko

Hasil `risk_level`: `low` (1), `suspicious` (2), `high` (3), atau `null` bila `status = "failed"`.

Logika heuristik ada di `app/services/detector.py` dan dirancang modular —
tambahkan aturan baru atau integrasi API eksternal (mis. Google Safe Browsing)
di sana tanpa mengubah router.
