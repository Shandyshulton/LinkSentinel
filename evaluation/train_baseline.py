r"""Baseline ML dari fitur string URL: Logistic Regression & Random Forest.

Latih pada train, evaluasi pada test, untuk kedua varian (raw & normalized).
Fitur murni dari string URL (bukan isi halaman). Simpan hasil ke JSON di
results/. URL tidak ditulis ke log.

Jalankan:
  python train_baseline.py
"""

from __future__ import annotations

import ipaddress
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import tldextract

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.services import detector  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
SEED = 42

_extract = tldextract.TLDExtract(suffix_list_urls=())
_CRED = detector._CREDENTIAL_KEYWORDS
_RISKY = detector._RISKY_TLDS


def _features(url: str) -> dict:
    u = url if "://" in url else f"https://{url}"
    parsed = urlparse(u)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    ext = _extract(u)
    try:
        ipaddress.ip_address(host)
        is_ip = 1
    except ValueError:
        is_ip = 0
    full = (host + path).lower()
    return {
        "url_len": len(url),
        "host_len": len(host),
        "path_len": len(path),
        "num_dots": host.count("."),
        "num_hyphens": host.count("-"),
        "num_digits": sum(c.isdigit() for c in url),
        "num_subdomains": ext.subdomain.count(".") + 1 if ext.subdomain else 0,
        "has_at": 1 if "@" in url else 0,
        "is_ip": is_ip,
        "risky_tld": 1 if any(host.endswith(t) for t in _RISKY) else 0,
        "has_https": 1 if parsed.scheme == "https" else 0,
        "has_www": 1 if host.startswith("www.") else 0,
        "cred_kw": sum(1 for kw in _CRED if kw in full),
        "num_slash": url.count("/"),
        "num_query": url.count("?") + url.count("&"),
    }


def _metrics(y_true, y_pred) -> dict:
    tp = int(sum((t == 1 and p == 1) for t, p in zip(y_true, y_pred)))
    fp = int(sum((t == 0 and p == 1) for t, p in zip(y_true, y_pred)))
    tn = int(sum((t == 0 and p == 0) for t, p in zip(y_true, y_pred)))
    fn = int(sum((t == 1 and p == 0) for t, p in zip(y_true, y_pred)))
    n = len(y_true)
    acc = (tp + tn) / n if n else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {"n": n, "TP": tp, "FP": fp, "TN": tn, "FN": fn,
            "accuracy": round(acc, 4), "precision": round(prec, 4),
            "recall": round(rec, 4), "f1": round(f1, 4), "fpr": round(fpr, 4)}


def _eval_variant(variant: str) -> dict:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    suffix = "_normalized" if variant == "normalized" else ""
    train = pd.read_csv(HERE / "data" / f"train{suffix}.csv")
    test = pd.read_csv(HERE / "data" / f"test{suffix}.csv")

    Xtr = pd.DataFrame([_features(u) for u in train["url"]])
    Xte = pd.DataFrame([_features(u) for u in test["url"]])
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
    return out


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    for variant in ["raw", "normalized"]:
        print(f"[baseline] melatih varian: {variant} …")
        res = _eval_variant(variant)
        res_full = {"engine": "ml_baseline", "variant": variant, "models": res}
        (RESULTS / f"baseline_ml_{variant}.json").write_text(
            json.dumps(res_full, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        for model, m in res.items():
            o = m["overall"]
            print(f"   {model:20} acc={o['accuracy']} f1={o['f1']} fpr={o['fpr']}")


if __name__ == "__main__":
    main()
