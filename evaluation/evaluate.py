r"""Evaluasi mesin aturan (detector) pada dataset.

Dua mode:
  - Default: memakai backend/app/services/detector.analyze LANGSUNG (sumber
    kebenaran produksi; tidak diubah).
  - Ablation (--disable-rule): memakai SALINAN logika skor di file ini yang
    menerima daftar aturan untuk dimatikan. Salinan ini diverifikasi identik
    dengan detector.analyze pada mode default (tanpa aturan dimatikan) agar
    hasil ablation tepercaya. Perilaku produksi TIDAK tersentuh.

URL tidak pernah ditulis ke log (hanya ke file errors CSV bila diminta).

Contoh:
  python evaluate.py --split test --variant raw
  python evaluate.py --split train --variant normalized --threshold 2
  python evaluate.py --split test --variant raw --disable-rule https
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.services import detector  # noqa: E402
from app.services.detector import InvalidUrlError  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"

# Nama aturan yang bisa dimatikan untuk ablation (lihat _score_mirror).
RULE_NAMES = [
    "blacklist", "promo", "ip", "credential", "subdomain",
    "hyphen", "risky_tld", "shortener", "https", "at_char",
]


def _score_mirror(raw_url: str, disabled: set[str]) -> int:
    """Salinan setia logika bobot detector.analyze, dengan opsi mematikan aturan.

    Mengembalikan total bobot (score mentah, sebelum pemetaan level). Harus
    menghasilkan bobot yang konsisten dengan detector bila disabled kosong.
    """
    url, host = detector.normalize_and_validate(raw_url)
    parsed = urlparse(url)
    registrable = detector._registrable_domain(host)
    weight = 0

    is_trusted = registrable in detector._TRUSTED_DOMAINS

    if "blacklist" not in disabled:
        for pattern in detector._PHISHING_BLACKLIST:
            if pattern in host:
                weight += 4
                break

    matched_promo = False
    if "promo" not in disabled:
        for pattern in detector._SUSPICIOUS_PATTERNS:
            if pattern in host:
                matched_promo = True
                weight += 3
                break
    else:
        # Tetap hitung matched_promo agar interaksi aturan credential sama.
        matched_promo = any(p in host for p in detector._SUSPICIOUS_PATTERNS)

    if "ip" not in disabled:
        try:
            ipaddress.ip_address(host)
            weight += 3
        except ValueError:
            pass

    if "credential" not in disabled:
        full = (host + parsed.path).lower()
        matched = [kw for kw in detector._CREDENTIAL_KEYWORDS if kw in full]
        if not is_trusted and not matched_promo and matched:
            weight += 2

    if "subdomain" not in disabled and host.count(".") >= 3:
        weight += 2

    if "hyphen" not in disabled and registrable.count("-") >= 2:
        weight += 1

    if "risky_tld" not in disabled:
        for tld in detector._RISKY_TLDS:
            if host.endswith(tld):
                weight += 2
                break

    if "shortener" not in disabled and registrable in detector._SHORTENERS:
        weight += 3

    if "https" not in disabled and parsed.scheme != "https":
        weight += 1

    if "at_char" not in disabled and "@" in url:
        weight += 3

    return weight


def _score_production(raw_url: str) -> int:
    """Bobot via detector produksi (dipetakan balik dari level ke rentang bobot).

    detector.analyze mengembalikan risk_score (1/2/3), bukan bobot mentah.
    Untuk prediksi kita cukup butuh level, jadi kita pakai risk_score langsung
    di _predict. Fungsi ini hanya untuk verifikasi konsistensi mirror.
    """
    return _score_mirror(raw_url, set())


def _predict(raw_url: str, threshold: int, disabled: set[str]) -> int | None:
    """Kembalikan 1 (phishing) / 0 (legit) / None (URL invalid).

    Pemetaan: skor mentah >= ambang bobot. detector memetakan weight>=3 ->
    suspicious(2), weight>=6 -> high(3). Agar --threshold konsisten dengan
    risk_score default (2), kita bandingkan risk_score, kecuali saat ablation.
    """
    try:
        if not disabled:
            res = detector.analyze(raw_url)
            return 1 if res.risk_score >= threshold else 0
        # Ablation: pakai mirror, petakan weight -> risk_score lalu bandingkan.
        w = _score_mirror(raw_url, disabled)
        if w >= detector._HIGH_THRESHOLD:
            score = 3
        elif w >= detector._SUSPICIOUS_THRESHOLD:
            score = 2
        else:
            score = 1
        return 1 if score >= threshold else 0
    except InvalidUrlError:
        return None


def _wilson(k: int, n: int) -> list[float]:
    """Interval kepercayaan Wilson 95% untuk proporsi k/n. Kembalikan [lo, hi]."""
    if n == 0:
        return [0.0, 0.0]
    z = 1.959963984540054  # 95%
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _metrics(y_true: list[int], y_pred: list[int]) -> dict:
    tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)
    tn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)
    n = len(y_true)
    n_pos = tp + fn   # jumlah phishing sebenarnya
    n_neg = fp + tn   # jumlah legitimate sebenarnya
    acc = (tp + tn) / n if n else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {
        "n": n, "n_pos": n_pos, "n_neg": n_neg,
        "TP": tp, "FP": fp, "TN": tn, "FN": fn,
        "accuracy": round(acc, 4), "precision": round(prec, 4),
        "recall": round(rec, 4), "f1": round(f1, 4), "fpr": round(fpr, 4),
        # Interval kepercayaan Wilson 95%.
        "precision_ci": _wilson(tp, tp + fp),
        "recall_ci": _wilson(tp, tp + fn),
        "fpr_ci": _wilson(fp, fp + tn),
        # Tandai indikatif bila kelas mana pun < 100 sampel.
        "indicative": bool(n_pos < 100 or n_neg < 100),
    }


def _verify_mirror(urls: list[str]) -> bool:
    """Pastikan mirror (disabled kosong) menghasilkan level sama dgn detector."""
    for u in urls:
        try:
            prod = detector.analyze(u).risk_score
            w = _score_mirror(u, set())
            score = 3 if w >= detector._HIGH_THRESHOLD else 2 if w >= detector._SUSPICIOUS_THRESHOLD else 1
            if prod != score:
                return False
        except InvalidUrlError:
            continue
    return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["train", "test"], default="test")
    ap.add_argument("--variant", choices=["raw", "normalized"], default="raw")
    # --dataset menimpa --split/--variant: evaluasi file CSV sembarang di data/.
    ap.add_argument("--dataset", default=None,
                    help="nama file CSV di data/ (mis. test_tranco.csv). "
                         "Jika diisi, --split/--variant diabaikan.")
    ap.add_argument("--threshold", type=int, default=2)
    ap.add_argument("--disable-rule", action="append", default=[], choices=RULE_NAMES)
    ap.add_argument("--name", default=None, help="nama run untuk file hasil")
    ap.add_argument("--save-errors", action="store_true", default=True)
    args = ap.parse_args()

    disabled = set(args.disable_rule)
    if args.dataset:
        df = pd.read_csv(HERE / "data" / args.dataset)
        source_label = args.dataset
    else:
        fname = "train" if args.split == "train" else "test"
        if args.variant == "normalized":
            fname += "_normalized"
        df = pd.read_csv(HERE / "data" / f"{fname}.csv")
        source_label = fname
    # Kolom is_indonesian mungkin tak ada pada beberapa file; default False.
    if "is_indonesian" not in df.columns:
        df["is_indonesian"] = False

    # Verifikasi mirror konsisten pada sampel (hanya saat ada ablation).
    if disabled:
        sample = df["url"].head(2000).tolist()
        ok = _verify_mirror(sample)
        print(f"[mirror] konsisten dengan detector pada sampel: {ok}")

    y_true: list[int] = []
    y_pred: list[int] = []
    rows_err = []
    idn_true: dict[int, list[int]] = {0: [], 1: []}
    idn_pred: dict[int, list[int]] = {0: [], 1: []}

    for _, row in df.iterrows():
        pred = _predict(row["url"], args.threshold, disabled)
        if pred is None:
            continue
        t = int(row["label"])
        y_true.append(t)
        y_pred.append(pred)
        key = 1 if bool(row["is_indonesian"]) else 0
        idn_true[key].append(t)
        idn_pred[key].append(pred)
        if pred != t:
            try:
                res = detector.analyze(row["url"])
                w = _score_mirror(row["url"], disabled)
                rows_err.append({
                    "url": row["url"], "label": t, "pred": pred,
                    "weight": w, "reasons": " | ".join(res.reasons),
                })
            except InvalidUrlError:
                pass

    overall = _metrics(y_true, y_pred)
    by_idn = {
        "indonesian": _metrics(idn_true[1], idn_pred[1]),
        "non_indonesian": _metrics(idn_true[0], idn_pred[0]),
    }

    run_name = args.name or f"rules_{source_label}"
    if disabled:
        run_name += "_no-" + "-".join(sorted(disabled))

    result = {
        "run": run_name, "engine": "rules",
        "dataset": source_label,
        "threshold": args.threshold, "disabled_rules": sorted(disabled),
        "overall": overall, "by_is_indonesian": by_idn,
    }

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{run_name}.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if args.save_errors and rows_err:
        err_df = pd.DataFrame(rows_err)
        err_df.to_csv(RESULTS / f"{run_name}_errors.csv", index=False, encoding="utf-8")

    # Cetak ringkas (TANPA menampilkan URL).
    print(f"\n== {run_name} ==")
    o = overall
    print(f"n={o['n']}  acc={o['accuracy']}  prec={o['precision']}  "
          f"rec={o['recall']}  f1={o['f1']}  fpr={o['fpr']}")
    print(f"  TP={o['TP']} FP={o['FP']} TN={o['TN']} FN={o['FN']}")
    print(f"  [ID]  n={by_idn['indonesian']['n']}  f1={by_idn['indonesian']['f1']}  "
          f"fpr={by_idn['indonesian']['fpr']}")


if __name__ == "__main__":
    main()
