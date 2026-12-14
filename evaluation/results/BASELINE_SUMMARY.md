# Ringkasan Baseline (Fase 1.5)

Evaluasi lebih realistis. **Detektor TIDAK diubah.** Model ML dilatih **hanya**
pada train PhiUSIIL (varian raw & normalized), lalu dievaluasi lintas-dataset.
Dataset hard_negatives dan external **hanya untuk evaluasi** (bukan training).

Interval = Wilson 95%. Hasil dengan n < 100 per kelas ditandai **(indikatif)**.
Label: 1 = phishing, 0 = legitimate.

## (a) Test PhiUSIIL — RAW

| Engine | Precision [95% CI] | Recall [95% CI] | FPR [95% CI] | F1 |
|--------|--------------------|-----------------|--------------|-----|
| Aturan | 0.998 [0.996–0.999] | 0.238 [0.232–0.244] | 0.0005 [0.0003–0.0009] | 0.385 |
| LogReg | 1.000 | 0.995 | 0.000 | 0.997 |
| RandomForest | 1.000 | 0.995 | 0.0004 | 0.997 |

n_phishing = 20.104 · n_legit = 20.104

## (b) Test PhiUSIIL — NORMALIZED

| Engine | Precision [95% CI] | Recall [95% CI] | FPR [95% CI] | F1 |
|--------|--------------------|-----------------|--------------|-----|
| Aturan | 0.991 [0.984–0.995] | 0.056 [0.053–0.060] | 0.0005 [0.0003–0.0009] | 0.107 |
| LogReg | 0.942 | 0.758 | 0.046 | 0.840 |
| RandomForest | 0.957 | 0.757 | 0.034 | 0.845 |

n_phishing ≈ 19.984 · n_legit = 20.104

## (c) test_tranco — legitimate Indonesia (.id), semua label 0

Hanya FPR yang bermakna (tidak ada kelas phishing).

| Engine (varian) | FPR [95% CI] | Catatan |
|-----------------|--------------|---------|
| Aturan | 0.000 [0.000–0.004] | 0 FP dari 990 |
| LogReg (raw) | 1.000 | semua legit disalahtuduh (shortcut raw) |
| RF (raw) | 1.000 | sda |
| LogReg (normalized) | 0.010 | jauh membaik tanpa shortcut |
| RF (normalized) | 0.009 | sda |

n_legit = 990 · n_phishing = 0

## (d) hard_negatives — legitimate yang "mirip phishing", semua label 0 **(indikatif, n=73)**

| Engine (varian) | FPR [95% CI] | FP |
|-----------------|--------------|-----|
| Aturan | 0.027 [0.008–0.095] | 2 |
| LogReg (raw) | 1.000 | 73 |
| RF (raw) | 1.000 | 73 |
| LogReg (normalized) | 0.411 | 30 |
| RF (normalized) | 0.370 | 27 |

n_legit = 73 · n_phishing = 0. **Indikatif** (sampel kecil).

## (e) external_test — dataset eksternal seimbang (benign/phishing)

| Engine (varian) | Precision | Recall | FPR | F1 |
|-----------------|-----------|--------|-----|-----|
| Aturan | 0.818 [0.809–0.826] | 0.098 [0.096–0.100] | 0.022 [0.021–0.023] | 0.175 |
| LogReg (raw) | — | 0.573 | 0.807 | 0.481 |
| RF (raw) | — | 0.830 | 0.996 | 0.588 |
| LogReg (normalized) | — | 0.863 | 0.929 | 0.618 |
| RF (normalized) | — | 0.858 | 0.927 | 0.616 |

n_phishing = 60.000 · n_legit = 60.000

> Pelajaran: model ML yang dilatih di PhiUSIIL **tidak generalisasi** ke data
> eksternal — FPR melonjak (0.81–1.0) karena "legitimate" PhiUSIIL terlalu
> seragam. Mesin aturan FPR-nya rendah (2%) tapi recall sangat kecil (10%).

## Feature importance Random Forest (10 teratas)

**RAW** — shortcut sangat kuat:

| # | Fitur | Importance |
|---|-------|-----------|
| 1 | **has_https** | **0.429** ← dominan (artefak bias) |
| 2 | num_slash | 0.146 |
| 3 | path_len | 0.134 |
| 4 | has_www | 0.121 |
| 5 | num_digits | 0.047 |
| 6 | url_len | 0.040 |
| 7 | num_subdomains | 0.030 |
| 8 | risky_tld | 0.019 |
| 9 | host_len | 0.017 |
| 10 | num_hyphens | 0.009 |

**NORMALIZED** — shortcut HTTPS/www hilang:

| # | Fitur | Importance |
|---|-------|-----------|
| 1 | num_subdomains | 0.272 |
| 2 | url_len | 0.166 |
| 3 | num_digits | 0.147 |
| 4 | risky_tld | 0.085 |
| 5 | num_dots | 0.083 |
| 6 | num_slash | 0.079 |
| 7 | path_len | 0.076 |
| 8 | host_len | 0.055 |
| 9 | num_hyphens | 0.023 |
| 10 | cred_kw | 0.010 |

Catatan shortcut: pada **raw**, `has_https` mendominasi (0.43) — bukti kuat
jalan pintas. Pada **normalized**, panjang (`url_len`=0.17, `path_len`=0.08)
hadir namun **tidak** mendominasi; fitur teratas adalah `num_subdomains` (0.27).
Jadi setelah normalisasi tidak ada satu fitur panjang yang menjadi shortcut
tunggal.
