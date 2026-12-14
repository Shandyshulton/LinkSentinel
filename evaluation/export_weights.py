r"""Ekspor model linear (Logistic Regression) ke JSON untuk produksi.

Melatih pipeline Logistic Regression pada fitur URL yang **identik** dengan
ekstraktor produksi (``backend/app/services/url_features.py``), lalu menulis
``backend/app/data/ml_weights.json`` berisi bobot yang bisa dievaluasi dengan
aritmetika murni (tanpa scikit-learn di produksi).

Pilihan varian: ``normalized`` (default). Varian raw punya jalan pintas
``has_https``/``has_www`` yang mendominasi keputusan dan tidak generalisasi;
varian normalized sudah dinormalisasi sehingga lebih layak untuk produksi.
Masing-masing varian dievaluasi di test set agar terlihat trade-off-nya.

Jalankan dari folder evaluation/ (venv riset):
    .\.venv\Scripts\python.exe export_weights.py
    .\.venv\Scripts\python.exe export_weights.py --variant raw
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.services.url_features import (  # noqa: E402
    FEATURE_NAMES,
    FEATURE_REASONS,
    extract_features,
)

HERE = Path(__file__).resolve().parent
OUT_PATH = ROOT / "backend" / "app" / "data" / "ml_weights.json"
SEED = 42


def _wilson(k: int, n: int) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    z = 1.959963984540054
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _metrics(y_true, y_pred) -> dict:
    tp = int(sum((t == 1 and p == 1) for t, p in zip(y_true, y_pred)))
    fp = int(sum((t == 0 and p == 1) for t, p in zip(y_true, y_pred)))
    tn = int(sum((t == 0 and p == 0) for t, p in zip(y_true, y_pred)))
    fn = int(sum((t == 1 and p == 0) for t, p in zip(y_true, y_pred)))
    n = len(y_true)
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {
        "n": n,
        "accuracy": round((tp + tn) / n if n else 0.0, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "precision_ci": _wilson(tp, tp + fp),
        "recall_ci": _wilson(tp, tp + fn),
        "fpr_ci": _wilson(fp, fp + tn),
    }


def _frames(variant: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    suffix = "_normalized" if variant == "normalized" else ""
    train = pd.read_csv(HERE / "data" / f"train{suffix}.csv")
    test = pd.read_csv(HERE / "data" / f"test{suffix}.csv")
    return train, test


def _matrix(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame([extract_features(u) for u in df["url"]])[list(FEATURE_NAMES)]


def train_variant(variant: str) -> dict:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    train, test = _frames(variant)
    Xtr, Xte = _matrix(train), _matrix(test)
    ytr = train["label"].astype(int).values
    yte = test["label"].astype(int).values

    scaler = StandardScaler().fit(Xtr)
    model = LogisticRegression(
        max_iter=1000, class_weight="balanced", random_state=SEED
    ).fit(scaler.transform(Xtr), ytr)

    pred = model.predict(scaler.transform(Xte))
    proba = model.predict_proba(scaler.transform(Xte))[:, 1]
    return {
        "model": model,
        "scaler": scaler,
        "metrics": _metrics(yte, pred),
        "high_conf_metrics": _metrics(yte, (proba >= 0.85).astype(int)),
    }


def _coefficients(model) -> dict[str, float]:
    return {
        name: round(float(coef), 6)
        for name, coef in zip(FEATURE_NAMES, model.coef_[0])
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ekspor bobot Logistic Regression.")
    parser.add_argument(
        "--variant", choices=["normalized", "raw"], default="normalized"
    )
    args = parser.parse_args()

    print(f"[export] melatih varian: {args.variant} …")
    trained = train_variant(args.variant)
    model, scaler = trained["model"], trained["scaler"]

    # Bandingkan varian lain sebagai informasi (tidak diekspor).
    comparison = {}
    for variant in ("raw", "normalized"):
        print(f"[export] evaluasi pembanding: {variant} …")
        other = train_variant(variant)
        comparison[variant] = {
            "metrics": other["metrics"],
            "high_conf_metrics": other["high_conf_metrics"],
        }

    coefficients = _coefficients(model)
    by_impact = sorted(
        coefficients.items(), key=lambda item: abs(item[1]), reverse=True
    )

    payload = {
        "version": f"lr-{args.variant}-{datetime.now(timezone.utc):%Y-%m-%d}",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "variant": args.variant,
        "engine": "logistic_regression",
        "feature_names": list(FEATURE_NAMES),
        "coefficients": coefficients,
        "intercept": round(float(model.intercept_[0]), 6),
        "scaler_mean": [
            round(float(v), 6) for v in scaler.mean_
        ],
        "scaler_scale": [
            round(float(v), 6) for v in scaler.scale_
        ],
        "feature_reasons": {name: FEATURE_REASONS[name] for name in FEATURE_NAMES},
        "feature_importance": [
            {"feature": name, "coefficient": coef} for name, coef in by_impact
        ],
        "metrics_test": trained["metrics"],
        "comparison": comparison,
        "note": (
            "Probabilitas dihitung produksi dengan sigmoid dari "
            "intercept + sum(coef_i * (x_i - mean_i) / scale_i)."
        ),
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    m = trained["metrics"]
    print(
        f"[export] test: acc={m['accuracy']} precision={m['precision']} "
        f"recall={m['recall']} fpr={m['fpr']}"
    )
    print("[export] koefisien teratas (|nilai| terbesar):")
    for name, coef in by_impact[:6]:
        print(f"   {name:16} {coef:+.4f}")
    print(f"[export] ditulis: {OUT_PATH}")


if __name__ == "__main__":
    main()
