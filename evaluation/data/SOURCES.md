# Sumber Data Evaluasi

Dataset akhir memakai label: **1 = phishing, 0 = legitimate**.

## PhiUSIIL Phishing URL Dataset

| Atribut | Nilai |
|---------|-------|
| Pembuat | Prasad, A. & Chandra, S. (PhiUSIIL) |
| Sumber (Kaggle) | `ndarvind/phiusiil-phishing-url-dataset` |
| Situs asal | UCI Machine Learning Repository / Kaggle |
| Tahun | 2024 |
| Lisensi | **CC-BY-NC-SA-4.0** (Atribusi — NonKomersial — BerbagiSerupa) |
| Berkas lokal | `data/raw/phiusiil/PhiUSIIL_Phishing_URL_Dataset.csv` |

### Jumlah baris

| Tahap | Baris |
|-------|-------|
| Mentah (sumber) | 235.795 |
| — legitimate (label sumber 1) | 134.850 |
| — phishing (label sumber 0) | 100.945 |
| Setelah buang duplikat/kosong | 235.370 (−425) |
| Setelah validasi URL | 235.370 (−0) |
| Setelah seimbang 1:1 (final) | 201.040 (100.520 / kelas) |
| Split train (80%) | 160.832 |
| Split test (20%) | 40.208 |

Hanya kolom `URL` dan `label` yang dipakai. 53 kolom lain diabaikan karena
berasal dari **isi halaman** (mis. jumlah form, skrip), bukan dari string URL —
evaluasi ini difokuskan pada analisis string URL saja. CSV dibaca dengan
`encoding="utf-8-sig"` karena mengandung BOM.

### Keterbatasan & bias (WAJIB diperhatikan)

Dataset ini punya **bias jalan pintas (shortcut) yang kuat**:

- **Legitimate** (label 1 di sumber) hampir seluruhnya berbentuk
  `https://www.<domain>` dan pendek (panjang rata-rata ~27 karakter).
  Pada dataset akhir: **100% HTTPS, 100% "www.", len ~27**.
- **Phishing** jauh lebih beragam: hanya ~48,7% HTTPS dan ~41,4% ber-"www.",
  dengan panjang rata-rata ~46 karakter.

Akibatnya, model/aturan bisa "curang" dengan hanya melihat ada/tidaknya HTTPS
atau "www." dan tetap terlihat akurat — padahal itu artefak dataset, bukan
sinyal phishing yang sebenarnya. Aturan **HTTPS** pada detektor sangat
diuntungkan oleh bias ini. Karena itu Fase 1 menyediakan **varian normalized**
(skema, "www.", kapitalisasi, dan trailing slash dibuang di kedua kelas) untuk
mengukur performa tanpa jalan pintas tersebut.

## Tranco (subset Indonesia) — TIDAK TERSEDIA

| Atribut | Nilai |
|---------|-------|
| Status | **Belum tersedia** — `data/raw/tranco/` tidak ada |
| Rencana | Ambil domain `.id` (termasuk co.id, go.id, ac.id, web.id), jadikan `https://<domain>`, label 0 (legitimate) |

Karena file Tranco belum ada, subset Indonesia saat ini **hanya** berasal dari
domain `.id` yang kebetulan muncul di PhiUSIIL (827 URL sebelum seimbang;
623 train / 156 test setelah split). Subset ini kecil dan tidak mewakili;
hasil per-subset Indonesia harus dibaca dengan hati-hati.

## Catatan lisensi

PhiUSIIL berlisensi **NonKomersial (NC)**. Data hanya untuk riset/evaluasi di
folder `evaluation/`, **tidak** dipakai pada produk atau layanan komersial, dan
**tidak** di-commit ke git (lihat `.gitignore`).
