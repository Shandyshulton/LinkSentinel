# LinkSentinel — Evaluasi / Riset

Lingkungan terpisah untuk riset dan evaluasi detektor phishing (mis. membandingkan
heuristik aplikasi dengan baseline berbasis data). **Terisolasi dari aplikasi**:
tidak memengaruhi `backend/` maupun `frontend/`.

> Folder `evaluation/` **tidak ikut deploy** ke Vercel (frontend) maupun Render
> (backend). Ini murni untuk kebutuhan riset lokal.

## Lingkungan Python

Lingkungan ini memakai virtual environment sendiri di `evaluation/.venv`
(terpisah dari `backend/.venv`). Dibuat dan diuji dengan **Python 3.14**.

### Membuat ulang venv (bila belum ada)

```powershell
# dari folder evaluation/
py -V:3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Mengaktifkan venv

**PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Git Bash:**

```bash
source .venv/Scripts/activate
```

Setelah aktif, prompt akan diawali `(.venv)`. Nonaktifkan dengan `deactivate`.

> Tidak wajib mengaktifkan venv — Anda juga bisa memanggil interpreter langsung:
> `.\.venv\Scripts\python.exe <skrip>.py`

## Dependensi

Daftar di `requirements.txt`:

- `pandas` — pemrosesan data tabular
- `scikit-learn` — baseline model & metrik evaluasi
- `joblib` — simpan/muat artefak model
- `tldextract` — pemecahan domain/subdomain/TLD dari URL
- `pyyaml` — konfigurasi berbasis YAML

> Catatan: `kaggle` **tidak** termasuk di sini. Kaggle CLI terpasang di Python
> global dan dataset sudah tersedia secara lokal (lihat bagian Dataset).

## Urutan menjalankan skrip

Jalankan dari folder `evaluation/` (venv aktif atau panggil interpreter langsung).

1. **`build_dataset.py`** — membangun `data/dataset.csv`, split
   `train.csv`/`test.csv`, varian `*_normalized.csv`, dan mengunci test set
   (`data/TEST_LOCK.md`).
   ```powershell
   .\.venv\Scripts\python.exe build_dataset.py            # default rasio 1:1, seed 42
   ```

2. **`evaluate.py`** — mengevaluasi mesin aturan (detector produksi) pada split
   & varian pilihan. Hasil ke `results/<nama>.json` (+ `_errors.csv`).
   ```powershell
   .\.venv\Scripts\python.exe evaluate.py --split test --variant raw
   .\.venv\Scripts\python.exe evaluate.py --split test --variant normalized
   # Ablation (mematikan satu aturan, mis. HTTPS) — hanya untuk analisis:
   .\.venv\Scripts\python.exe evaluate.py --split test --variant raw --disable-rule https
   ```

3. **`train_baseline.py`** — melatih Logistic Regression & Random Forest dari
   fitur string URL, untuk kedua varian. Hasil ke `results/baseline_ml_*.json`.
   ```powershell
   .\.venv\Scripts\python.exe train_baseline.py
   ```

4. **`export_weights.py`** — melatih Logistic Regression dan mengekspor bobotnya
   ke `backend/app/data/ml_weights.json` agar backend bisa menilai URL tanpa
   `scikit-learn`. Fitur diambil dari `backend/app/services/url_features.py`
   (dipakai bersama riset & produksi).
   ```powershell
   .\.venv\Scripts\python.exe export_weights.py                 # normalized (default)
   .\.venv\Scripts\python.exe export_weights.py --variant raw   # pembanding
   ```

5. **`pull_feedback.py`** — mengekspor tabel `scan_feedback` (umpan balik
   anonim dari aplikasi) ke CSV/JSONL untuk dipakai sebagai hard negatives /
   hard positives pada benchmark berikutnya.
   ```powershell
   .\.venv\Scripts\python.exe pull_feedback.py                  # data/feedback.csv
   .\.venv\Scripts\python.exe pull_feedback.py --format jsonl --out data/fb.jsonl
   .\.venv\Scripts\python.exe pull_feedback.py --reported-label false_negative
   ```
   Skema keluaran: `url,label,reported_label,predicted_risk_level,notes,created_at`
   dengan `label` = kebenaran menurut pengguna (aman=0, berbahaya=1).

6. **`retrain_pipeline.py`** — retraining satu perintah dengan **regression
   gate**. Menarik `scan_feedback` (bila DB tersedia), menggabungkannya dengan
   data train, melatih ulang Logistic Regression, lalu **hanya menimpa**
   `backend/app/data/ml_weights.json` bila F1 tidak menurun **dan** FPR ≤ batas
   (default 0.08).
   ```powershell
   .\.venv\Scripts\python.exe retrain_pipeline.py
   .\.venv\Scripts\python.exe retrain_pipeline.py --dry-run      # latih, jangan timpa
   .\.venv\Scripts\python.exe retrain_pipeline.py --no-feedback  # abaikan DB
   .\.venv\Scripts\python.exe retrain_pipeline.py --max-fpr 0.06
   ```
   Bila lolos, bobot lama dicadangkan ke `ml_weights.json.bak` sebelum ditimpa.
   Jalankan ulang `pytest` setelahnya untuk memastikan skorer masih cocok.

> Catatan ablation: `evaluate.py` tidak pernah mengubah `detector.py`. Untuk
> mode default ia memakai `detector.analyze` langsung; untuk `--disable-rule`
> ia memakai salinan logika skor yang diverifikasi identik dengan detector.

## Dataset

- **Nama:** PhiUSIIL Phishing URL Dataset
- **Lokasi lokal:** `evaluation/data/raw/phiusiil/PhiUSIIL_Phishing_URL_Dataset.csv`
- **Sumber (Kaggle):** `ndarvind/phiusiil-phishing-url-dataset`
- **Lisensi:** CC-BY-NC-SA-4.0 (Atribusi — NonKomersial — BerbagiSerupa)

Dataset diunduh manual via Kaggle CLI dan **tidak** di-commit ke git (lihat
`.gitignore`: `evaluation/data/raw/`). Karena lisensinya **NonKomersial**,
data hanya untuk riset/evaluasi, bukan untuk dipakai pada produk komersial.

### Unduh ulang (bila diperlukan)

Memerlukan Kaggle CLI (terpasang di Python global) & terautentikasi. Token
berada di `~/.kaggle/access_token` (bukan `kaggle.json`) dan **tidak** di repo.

```bash
python -m kaggle datasets download -d ndarvind/phiusiil-phishing-url-dataset -p data/raw/phiusiil --unzip
```

> Jangan menyentuh/menyalin token ke dalam repo. Dataset sudah ada secara lokal,
> jadi langkah ini hanya diperlukan bila data hilang.

## Catatan git

Yang **diabaikan** (lihat `.gitignore` root):

- `evaluation/.venv/` — virtual environment
- `evaluation/data/raw/` — data mentah (termasuk CSV dataset)
- `evaluation/data/*.csv` — dataset turunan (dataset/train/test + varian)
- `evaluation/results/*_errors.csv` — file error (bisa besar, memuat URL)
- `access_token`, `kaggle.json`, `.env` — kredensial

Yang **ikut di-track**: `requirements.txt`, `sources.yaml`, skrip `*.py`,
`README.md`, `data/SOURCES.md`, `data/TEST_LOCK.md`, dan `results/*.json`.
