# LinkSentinel

Phishing Website Detector — menilai indikasi phishing sebuah URL **tanpa pernah membuka atau mengunduh isi halamannya**, lalu menyajikan tingkat risiko (Rendah / Mencurigakan / Tinggi), ringkasan sinyal teknis, serta alasan berbahasa Indonesia.

> Penilaian membantu mengenali indikasi phishing, bukan menjamin keamanan URL.

## Arsitektur

| Lapisan | Teknologi |
|---------|-----------|
| Frontend | React 18 + Vite 6 + TypeScript + CSS Modules (12 layar mobile) |
| Backend | Python + FastAPI + SQLAlchemy 2 + psycopg 3 + httpx async |
| Database | PostgreSQL (riwayat, preferensi, feedback, cache TTL) |
| Deteksi | Berlapis (*Layered Hybrid*): Heuristik + ML 18 Fitur + Threat Intel + RDAP/TLS + Safe Unshortener |

```
LinkSentinel/
├── backend/     # API FastAPI, deteksi berlapis, ML zero-dependency, migrasi & pytest
├── frontend/    # Aplikasi React + Vite + vitest
├── evaluation/  # Pipeline riset, komposisi dataset, & retrain + regression gate
└── render.yaml  # Blueprint deploy Render (backend) + Neon (PostgreSQL)
```

## Cara Kerja Deteksi Berlapis

Orkestrasi berada di `backend/app/services/layered.py`:

1. **Safe Redirect Unshortener (`passive.py`)**: Untuk URL pemendek (`bit.ly`, `s.id`, `tinyurl.com`, dll.), `resolve_short_url()` menelusuri hingga 4 lompatan via `HEAD` (fallback `GET` stream tanpa membaca body) dengan proteksi **SSRF + DNS pinning** per lompatan dan cache PostgreSQL ber-TTL 2 jam (`7200` detik). Bila tujuan akhir ditemukan, seluruh lapisan berikutnya mengevaluasi URL tujuan akhir tersebut.
2. **Lapisan 1 — Heuristik Lokal (`detector.py`)**: 10 aturan deterministik (daftar hitam, pola promosi/hadiah, IP langsung, kata kunci kredensial, subdomain berlapis, tanda hubung berlebih, TLD berisiko, shortener, HTTPS, karakter `@`).
3. **Lapisan 1.5 — ML 18 Fitur *Zero-Dependency* (`url_features.py` & `ml_scorer.py`)**: Model *Logistic Regression* dievaluasi dengan aritmetika murni Python (`ml_weights.json`, tanpa `scikit-learn` di produksi). Berperan sebagai penguat konservatif pada kasus abu-abu (`prob >= 0.85`). Fitur mencakup posisi kata kunci (`cred_kw_in_host`, `cred_kw_in_path`), *brand spoofing* (`brand_spoof_in_host_or_path`), entropi host (`host_entropy`), rasio digit (`host_digit_ratio`), dan parameter *open redirect* (`suspicious_redirect_param`) tanpa fitur bias `has_https`/`has_www`.
4. **Lapisan 2 & 3 — Threat Intelligence & Sinyal Pasif (`threat_intel.py`, `passive.py`)**: Dijalankan paralel (`asyncio.gather`) bila skor lokal belum *short-circuit*: Google Safe Browsing / VirusTotal (opsional via API key), RDAP umur domain, dan jabat tangan TLS pasif ber-DNS pinning, dengan cache TTL di PostgreSQL (`threat_cache.py`) dan *graceful fallback*.

## Privasi, Rate Limiting, & Feedback Loop

- **Isolasi Perangkat (`X-Device-Id`)**: Setiap browser memiliki UUID anonim di `localStorage` untuk memisahkan riwayat, statistik, dan preferensi (`save_history`, `strict_mode`, dll.). Access log `uvicorn` dimatikan agar URL dan ID perangkat tidak tercatat ke log.
- **Rate Limiting**: Pembatasan request *in-memory* per perangkat (`rate_limit.py`) untuk endpoint scan dan umum.
- **Feedback Loop & Multi-Dataset Regression Gate**: Umpan balik pengguna (`scan_feedback`) ditarik melalui `evaluation/pull_feedback.py` dengan filter anti-poisoning (dedup `(normalized_url, owner_id)` dan konsensus >= 2 perangkat atau `verified=True`). `evaluation/retrain_pipeline.py` melatih ulang model pada dataset ternormalisasi yang beragam dan hanya menimpa `ml_weights.json` jika lolos seluruh gate lintas dataset:

| Dataset Evaluasi | N | F1 | Precision | Recall | FPR (@0.50) | FPR (@0.85) |
|---|---:|---:|---:|---:|---:|---:|
| `main_test` (PhiUSIIL normalized) | 40.208 | 0.7004 | 0.9675 | 0.5488 | 0.0185 | 0.0019 |
| `test_tranco` (domain `.id`) | 990 | — | — | — | 0.0020 | 0.0000 |
| `external_test` | 120.000 | 0.3121 | 0.5081 | 0.2252 | 0.2180 | 0.0978 |
| `hard_negatives` | 73 | — | — | — | 0.0822 | 0.0137 |

## Menjalankan Aplikasi

Butuh **dua terminal**. PostgreSQL diharapkan berjalan di `localhost:5433` (default Laragon, sesuaikan `backend/.env` bila berbeda).

### 1. Backend (`http://localhost:8000`)

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe scripts\create_db.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (`http://localhost:5173`)

```powershell
cd frontend
npm install
npm run dev
```

## Menjalankan Test Suite

```powershell
# Backend (pytest — membutuhkan PostgreSQL aktif di localhost:5433)
cd backend
.\.venv\Scripts\python.exe -m pytest -q

# Frontend (vitest + TypeScript check + build)
cd frontend
npm test
npm run build
```

## Contoh URL untuk Uji Coba

| URL | Hasil |
|-----|-------|
| `https://id.wikipedia.org` | Risiko rendah |
| `https://promo-hadiah.example/claim` | Mencurigakan |
| `https://verifikasi-akun.example/login` | Risiko tinggi |
| `bukan-url` | URL tidak valid |
