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

## Tranco (subset Indonesia) — TERSEDIA (Fase 1.5)

| Atribut | Nilai |
|---------|-------|
| Sumber | Tranco top-1m (`data/raw/tranco/top-1m.csv`) |
| Format | `rank,domain` (tanpa header) |
| Lisensi | Tranco (akademik, bebas dipakai dengan atribusi) |
| Seleksi | Domain berakhiran `.id` → URL `https://<domain>`, label 0 (legitimate) |
| Jumlah | 4.946 domain `.id` valid & unik |
| Split | train_tranco.csv = 3.956 · test_tranco.csv = 990 (80/20, seed 42) |
| Pemakaian | Evaluasi legitimate Indonesia. **Tidak** mengubah test.csv PhiUSIIL. |

Subset `.id` dari PhiUSIIL (827 URL) tetap ada di dataset utama, namun untuk
evaluasi legitimate Indonesia yang lebih andal dipakai `test_tranco.csv`.

## Hard negatives (Fase 1.5) — hanya evaluasi

| Atribut | Nilai |
|---------|-------|
| Berkas | `data/hard_negatives.csv` (kolom: url,label,category,date_verified) |
| Isi | 73 URL legitimate yang "mirip phishing" (semua label 0) |
| Kategori | pemerintah, bank_login, layanan_global, kampus, ecommerce, subdomain_dalam, ewallet |
| Asal | Disediakan pengguna (tidak dikarang/diubah oleh skrip) |
| Pemakaian | **Hanya evaluasi** (bukan training/tuning). Dikunci di TEST_LOCK.md. |
| Catatan | n=73 → hasil per subset bersifat **indikatif**. |

## Dataset eksternal (Fase 1.5) — hanya evaluasi

| Atribut | Nilai |
|---------|-------|
| Sumber | Kaggle "malicious_phish.csv" (`data/raw/external/`) |
| Kolom | `url`, `type` |
| Kelas dipakai | `benign` → 0, `phishing` → 1 |
| Kelas dibuang | `defacement`, `malware` |
| Pembersihan | buang kelas lain (651.191 → 522.214), dedup, buang URL yang identik dengan train PhiUSIIL (anti-kebocoran), validasi URL |
| Hasil | `external_test.csv` = 120.000 baris seimbang (60k phishing / 60k legitimate) |
| Pemakaian | **Hanya evaluasi** (bukan training/tuning). Dikunci di TEST_LOCK.md. |

## Catatan lisensi

PhiUSIIL berlisensi **NonKomersial (NC)**. Data hanya untuk riset/evaluasi di
folder `evaluation/`, **tidak** dipakai pada produk atau layanan komersial, dan
**tidak** di-commit ke git (lihat `.gitignore`).
