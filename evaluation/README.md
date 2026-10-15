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

Belum ada skrip pada fase ini (Fase 0 hanya setup lingkungan). Urutan rencana
akan ditambahkan seiring skrip dibuat, kira-kira:

1. `build_dataset.py` — menyiapkan fitur dari data mentah (belum dibuat)
2. _(menyusul)_

## Dataset

- **Nama:** PhiUSIIL Phishing URL Dataset
- **Lokasi lokal:** `evaluation/data/raw/phiusiil/PhiUSIIL_Phishing_URL_Dataset.csv`
- **Sumber (Kaggle):** `ndarvind/phiusiil-phishing-url-dataset`
- **Lisensi:** CC-BY-NC-SA-4.0 (Atribusi — NonKomersial — BerbagiSerupa)

Dataset diunduh manual via Kaggle CLI dan **tidak** di-commit ke git (lihat
`.gitignore`: `evaluation/data/raw/`). Karena lisensinya **NonKomersial**,
data hanya untuk riset/evaluasi, bukan untuk dipakai pada produk komersial.

### Unduh ulang (bila diperlukan)

Memerlukan Kaggle CLI terpasang & terautentikasi (token `kaggle.json` sudah
diatur di luar repo):

```bash
kaggle datasets download -d ndarvind/phiusiil-phishing-url-dataset -p data/raw/phiusiil --unzip
```

## Catatan git

Yang **diabaikan** (lihat `.gitignore` root):

- `evaluation/.venv/` — virtual environment
- `evaluation/data/raw/` — data mentah (termasuk CSV dataset)
- `kaggle.json`, `access_token`, `.env` — kredensial

Yang **ikut di-track**: `requirements.txt` dan `README.md` ini.
