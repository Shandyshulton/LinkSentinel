r"""Baseline ML dari fitur string URL: Logistic Regression & Random Forest.

Latih pada train, evaluasi pada test, untuk kedua varian (raw & normalized).
Fitur murni dari string URL (bukan isi halaman). Simpan hasil ke JSON di
results/. URL tidak ditulis ke log.

Jalankan:
  python train_baseline.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.services.url_features import FEATURE_NAMES, extract_features  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
SEED = 42


def _features(url: str) -> dict:
    """Fitur URL dari ekstraktor bersama (identik dengan produksi)."""
    return extract_features(str(url))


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
    n_pos, n_neg = tp + fn, fp + tn
    acc = (tp + tn) / n if n else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {"n": n, "n_pos": n_pos, "n_neg": n_neg,
            "TP": tp, "FP": fp, "TN": tn, "FN": fn,
            "accuracy": round(acc, 4), "precision": round(prec, 4),
            "recall": round(rec, 4), "f1": round(f1, 4), "fpr": round(fpr, 4),
            "precision_ci": _wilson(tp, tp + fp),
            "recall_ci": _wilson(tp, tp + fn),
            "fpr_ci": _wilson(fp, fp + tn),
            "indicative": bool(n_pos < 100 or n_neg < 100)}


# Dataset evaluasi tambahan Fase 1.5 (hanya untuk evaluasi, bukan training).
_EXTRA_DATASETS = ["test_tranco.csv", "hard_negatives.csv", "external_test.csv"]


def _eval_extra(models: dict, scaler, variant: str) -> dict:
    """Evaluasi model (dilatih pada train PhiUSIIL) pada dataset tambahan.

    variant menentukan normalisasi URL agar fitur konsisten dengan model.
    """
    out = {}
    for name in _EXTRA_DATASETS:
        p = HERE / "data" / name
        if not p.exists():
            continue
        df = pd.read_csv(p)
        if len(df) == 0:
            out[name] = {"note": "kosong (0 baris)"}
            continue
        urls = df["url"].map(_normalize_url) if variant == "normalized" else df["url"]
        X = pd.DataFrame([_features(u) for u in urls])
        y = df["label"].astype(int).values
        lr, rf = models["lr"], models["rf"]
        pred_lr = lr.predict(scaler.transform(X))
        pred_rf = rf.predict(X)
        out[name] = {
            "logistic_regression": _metrics(y, pred_lr),
            "random_forest": _metrics(y, pred_rf),
        }
    return out


def _normalize_url(url: str) -> str:
    u = str(url).strip().lower()
    for pre in ("http://", "https://"):
        if u.startswith(pre):
            u = u[len(pre):]
            break
    if u.startswith("www."):
        u = u[4:]
    return u.rstrip("/")


def _eval_variant(variant: str) -> dict:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    suffix = "_normalized" if variant == "normalized" else ""
    train = pd.read_csv(HERE / "data" / f"train{suffix}.csv")
    test = pd.read_csv(HERE / "data" / f"test{suffix}.csv")

    Xtr = pd.DataFrame([_features(u) for u in train["url"]])[list(FEATURE_NAMES)]
    Xte = pd.DataFrame([_features(u) for u in test["url"]])[list(FEATURE_NAMES)]
    ytr = train["label"].astype(int).values
    yte = test["label"].astype(int).values
    id_te = test["is_indonesian"].astype(bool).values

    out = {}
    # Logistic Regression (butuh scaling)
    scaler = StandardScaler().fit(Xtr)
    lr = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=SEED)
    lr.fit(scaler.transform(Xtr), ytr)
    pred_lr = lr.predict(scaler.transform(Xte))
    out["logistic_regression"] = {
        "overall": _metrics(yte, pred_lr),
        "by_is_indonesian": {
            "indonesian": _metrics(yte[id_te], pred_lr[id_te]),
            "non_indonesian": _metrics(yte[~id_te], pred_lr[~id_te]),
        },
    }

    # Random Forest
    rf = RandomForestClassifier(n_estimators=200, class_weight="balanced",
                                random_state=SEED, n_jobs=-1)
    rf.fit(Xtr, ytr)
    pred_rf = rf.predict(Xte)
    out["random_forest"] = {
        "overall": _metrics(yte, pred_rf),
        "by_is_indonesian": {
            "indonesian": _metrics(yte[id_te], pred_rf[id_te]),
            "non_indonesian": _metrics(yte[~id_te], pred_rf[~id_te]),
        },
    }

    # Feature importance RF + model terlatih untuk evaluasi lintas-dataset.
    importance = sorted(
        zip(Xtr.columns, rf.feature_importances_), key=lambda x: x[1], reverse=True
    )
    out["_rf_importance"] = [[f, round(float(v), 4)] for f, v in importance]
    out["_models"] = {"lr": lr, "rf": rf}
    out["_scaler"] = scaler
    return out


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    for variant in ["raw", "normalized"]:
        print(f"[baseline] melatih varian: {variant} …")
        res = _eval_variant(variant)
        trained = res.pop("_models")
        models = {"lr": trained["lr"], "rf": trained["rf"]}
        scaler = res.pop("_scaler")
        importance = res.pop("_rf_importance")

        # Evaluasi pada dataset tambahan Fase 1.5.
        extra = _eval_extra({"lr": models["lr"], "rf": models["rf"]}, scaler, variant)

        res_full = {
            "engine": "ml_baseline", "variant": variant,
            "models": res, "rf_feature_importance_top10": importance[:10],
            "extra_datasets": extra,
        }
        (RESULTS / f"baseline15_ml_{variant}.json").write_text(
            json.dumps(res_full, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        # Pertahankan juga nama lama agar kompatibel.
        (RESULTS / f"baseline_ml_{variant}.json").write_text(
            json.dumps({"engine": "ml_baseline", "variant": variant, "models": res},
                       indent=2, ensure_ascii=False), encoding="utf-8"
        )
        for model in ("logistic_regression", "random_forest"):
            o = res[model]["overall"]
            print(f"   {model:20} acc={o['accuracy']} f1={o['f1']} fpr={o['fpr']}")
        if variant == "normalized":
            top = importance[0]
            flag = " <-- DOMINAN (kemungkinan shortcut)" if top[0] in ("url_len", "path_len") else ""
            print(f"   RF top fitur (normalized): {top[0]}={top[1]}{flag}")


if __name__ == "__main__":
    main()
