r"""Pipeline retraining satu perintah dengan multi-dataset regression gate.

Alur:
  1. Tarik umpan balik terbaru dari ``scan_feedback`` (bila DB tersedia)
     dengan filter anti-poisoning: dedup ``(normalized_url, owner_id)`` dan
     wajib konsensus minimal 2 perangkat berbeda (atau ``verified=True``).
  2. Susun dataset latih ternormalisasi yang beragam:
     - PhiUSIIL train (normalized)
     - Tranco .id (``train_tranco.csv``) & sampel domain global ``top-1m.csv``
     - URL realistis berparameter / multi-segmen pada domain training
       (e-commerce, berita, dokumentasi, portal) — dijamin bebas kebocoran
       dari seluruh hold-out test set.
  3. Latih ulang Logistic Regression memakai ``url_features.py`` yang sama
     dengan produksi.
  4. Multi-dataset regression gate: timpa ``backend/app/data/ml_weights.json``
     HANYA jika F1 utama >= batas, FPR ``test_tranco`` <= 0.01, serta
     FPR ``external_test`` dan ``hard_negatives`` <= batas.
  5. Cetak tabel metrik lintas dataset sebelum menyimpan atau menolak bobot.

Jalankan dari folder evaluation/ (venv riset):
    .\.venv\Scripts\python.exe retrain_pipeline.py
    .\.venv\Scripts\python.exe retrain_pipeline.py --dry-run
    .\.venv\Scripts\python.exe retrain_pipeline.py --no-feedback
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services.url_features import (  # noqa: E402
    FEATURE_NAMES,
    FEATURE_REASONS,
    extract_features,
)

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
WEIGHTS_PATH = ROOT / "backend" / "app" / "data" / "ml_weights.json"
SEED = 42

# Batas bawaan multi-dataset regression gate.
DEFAULT_MIN_F1 = 0.70
DEFAULT_MAX_TRANCO_FPR = 0.01
DEFAULT_MAX_EXTERNAL_FPR = 0.12
DEFAULT_MAX_HARDNEG_FPR = 0.08
F1_TOLERANCE = 0.005

_HOLDOUT_FILES = (
    "test_normalized.csv",
    "test_tranco.csv",
    "hard_negatives.csv",
    "external_test.csv",
)

_REALISTIC_PATH_TEMPLATES = (
    "/produk/laptop-gaming-terbaru?sort=terlaris&utm_source=instagram",
    "/artikel/2026/10/perkembangan-ekonomi-digital-indonesia.html",
    "/docs/getting-started/installation?tab=python&ref=nav",
    "/search?q=panduan+keamanan+siber&page=2&fbclid=IwAR0demo123",
    "/category/teknologi/page/3?utm_medium=referral&gclid=demo456",
    "/blog/rilis-fitur-baru-kuartal-empat",
    "/wiki/Sejarah_Komputasi_Modern",
    "/news/2026/10/15/technology-update-summary.html",
    "/products/electronics/audio/wireless-headphones-pro",
    "/wp-content/uploads/2026/10/annual-report.pdf",
    "/en-us/documentation/api/reference/v2",
    "/catalog/item-48291/detail.php?view=full&lang=id",
    "/archive/2025/08/19/daily-digest-edition-42.html",
    "/forum/thread/19283-diskusi-pengembangan-web",
    "/login",
    "/account/settings",
    "/signin?next=/dashboard",
    "/user/profile/edit",
)

_SAFE_SUBDOMAINS = ("docs", "blog", "shop", "portal", "news", "support", "m")


def _normalize_url(url: str) -> str:
    u = str(url).strip().lower()
    for pre in ("http://", "https://"):
        if u.startswith(pre):
            u = u[len(pre):]
            break
    if u.startswith("www."):
        u = u[4:]
    return u.rstrip("/")


def _extract_host(url: str) -> str:
    u = str(url).strip()
    if "://" not in u:
        u = f"https://{u}"
    return (urlparse(u).hostname or "").lower().removeprefix("www.")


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
    }


def _current_state() -> tuple[dict | None, list[str] | None]:
    """Metrik & daftar fitur model yang sedang dipakai produksi (dari JSON)."""
    try:
        payload = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    return payload.get("metrics_test") or payload.get("metrics"), payload.get("feature_names")


def _load_holdout_exclusions() -> tuple[set[str], set[str]]:
    """Kumpulkan seluruh URL dan host dari hold-out test set agar tidak bocor."""
    urls: set[str] = set()
    hosts: set[str] = set()
    for name in _HOLDOUT_FILES:
        path = DATA / name
        if not path.exists():
            continue
        df = pd.read_csv(path, usecols=["url"])
        for raw in df["url"].dropna():
            norm = _normalize_url(str(raw))
            urls.add(norm)
            host = _extract_host(norm)
            if host:
                hosts.add(host)
    return urls, hosts


def _load_diverse_legitimate(
    holdout_urls: set[str], holdout_hosts: set[str], seed: int = SEED
) -> pd.DataFrame:
    """Bangun sampel legitimate beragam (Tranco .id, .com, & URL berparameter)."""
    rng = random.Random(seed)
    collected: list[str] = []

    # 1. Tranco .id khusus training (disjoint dari test_tranco.csv).
    train_tranco = DATA / "train_tranco.csv"
    if train_tranco.exists():
        df_id = pd.read_csv(train_tranco, usecols=["url"])
        for raw in df_id["url"].dropna():
            norm = _normalize_url(str(raw))
            if norm not in holdout_urls and _extract_host(norm) not in holdout_hosts:
                collected.append(norm)

    # 2. Sampel domain global (.com/.org/.net/.id) dari Tranco top-1m.csv.
    top1m = DATA / "raw" / "tranco" / "top-1m.csv"
    global_domains: list[str] = []
    if top1m.exists():
        with top1m.open("r", encoding="utf-8", errors="ignore") as handle:
            for idx, line in enumerate(handle):
                if idx >= 100000:
                    break
                parts = line.strip().split(",", 1)
                if len(parts) != 2:
                    continue
                domain = parts[1].strip().lower()
                if not domain.endswith((".com", ".org", ".net", ".id")):
                    continue
                if domain in holdout_urls or domain in holdout_hosts:
                    continue
                global_domains.append(domain)
        rng.shuffle(global_domains)
        collected.extend(global_domains[:15000])

    # 3. URL realistis berparameter / multi-segmen / subdomain pada domain training yang aman.
    base_pool = [d for d in collected if "/" not in d]
    rng.shuffle(base_pool)
    parameterized: list[str] = []
    for i in range(min(18000, len(base_pool) * 2)):
        domain = base_pool[i % len(base_pool)]
        tpl = _REALISTIC_PATH_TEMPLATES[i % len(_REALISTIC_PATH_TEMPLATES)]
        if i % 3 == 0:
            sub = _SAFE_SUBDOMAINS[i % len(_SAFE_SUBDOMAINS)]
            candidate = f"{sub}.{domain}{tpl}"
        else:
            candidate = f"{domain}{tpl}"
        if candidate not in holdout_urls:
            parameterized.append(candidate)

    all_legit = list(dict.fromkeys([*collected, *parameterized]))
    if not all_legit:
        return pd.DataFrame(columns=["url", "label"])
    return pd.DataFrame({"url": all_legit, "label": 0})


def _load_feedback() -> pd.DataFrame:
    """Tarik scan_feedback dengan filter anti-poisoning; kosong bila DB absen."""
    try:
        import psycopg  # noqa: F401
    except ImportError:
        print("[retrain] psycopg tidak tersedia; umpan balik dilewati.")
        return pd.DataFrame(columns=["url", "label"])

    from pull_feedback import _dsn, fetch_rows, filter_consensus_records, to_records

    try:
        rows = fetch_rows(_dsn(), None)
    except Exception as exc:  # noqa: BLE001 - DB opsional
        print(f"[retrain] DB tidak tersedia ({type(exc).__name__}); umpan balik dilewati.")
        return pd.DataFrame(columns=["url", "label"])

    records = to_records(rows)
    consensus = filter_consensus_records(records, min_devices=2)
    if not consensus:
        print(
            f"[retrain] {len(records)} baris feedback mentah, "
            "0 yang memenuhi konsensus anti-poisoning (>=2 perangkat / verified)."
        )
        return pd.DataFrame(columns=["url", "label"])

    frame = pd.DataFrame(consensus)[["url", "label"]]
    print(
        f"[retrain] {len(frame)} umpan balik lolos anti-poisoning "
        f"(dari {len(records)} baris mentah)."
    )
    return frame


def _augment_training(
    base_train: pd.DataFrame,
    diverse_legit: pd.DataFrame,
    feedback: pd.DataFrame,
) -> pd.DataFrame:
    """Gabungkan train utama + legitimate beragam + feedback terverifikasi."""
    frames = [base_train[["url", "label"]].copy()]
    frames[0]["url"] = frames[0]["url"].map(_normalize_url)

    if not diverse_legit.empty:
        frames.append(diverse_legit[["url", "label"]])

    if not feedback.empty:
        extra = feedback[["url", "label"]].copy()
        extra["url"] = extra["url"].map(_normalize_url)
        # Bobot ganda untuk umpan balik yang lolos konsensus.
        frames.extend([extra, extra])

    merged = pd.concat(frames, ignore_index=True)
    merged = merged.drop_duplicates(subset=["url", "label"]).reset_index(drop=True)
    print(
        f"[retrain] dataset latih: base={len(base_train)} + "
        f"legit_beragam={len(diverse_legit)} + feedback={len(feedback)} "
        f"=> total unik={len(merged)} baris"
    )
    return merged


def _matrix(urls) -> pd.DataFrame:
    return pd.DataFrame([extract_features(str(u)) for u in urls])[list(FEATURE_NAMES)]


def train_and_evaluate(
    train_df: pd.DataFrame,
    eval_sets: dict[str, pd.DataFrame],
    variant: str,
) -> tuple[dict, dict[str, dict]]:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    Xtr = _matrix(train_df["url"])
    ytr = train_df["label"].astype(int).values

    scaler = StandardScaler().fit(Xtr)
    model = LogisticRegression(
        max_iter=1000, class_weight={0: 2.3, 1: 1.0}, random_state=SEED
    ).fit(scaler.transform(Xtr), ytr)

    eval_metrics: dict[str, dict] = {}
    for name, df in eval_sets.items():
        urls = df["url"].map(_normalize_url) if variant == "normalized" else df["url"]
        Xev = _matrix(urls)
        yev = df["label"].astype(int).values
        scaled = scaler.transform(Xev)
        pred = model.predict(scaled)
        proba = model.predict_proba(scaled)[:, 1]
        m = _metrics(yev, pred)
        m["high_conf_fpr"] = _metrics(yev, (proba >= 0.85).astype(int))["fpr"]
        eval_metrics[name] = m

    main_metrics = eval_metrics["main_test"]
    coefficients = {
        name: round(float(c), 6) for name, c in zip(FEATURE_NAMES, model.coef_[0])
    }
    feature_importance = sorted(
        (
            {"feature": name, "coefficient": coef}
            for name, coef in coefficients.items()
        ),
        key=lambda item: abs(item["coefficient"]),
        reverse=True,
    )

    payload = {
        "version": f"lr-{variant}-{datetime.now(timezone.utc):%Y-%m-%d}",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "variant": variant,
        "engine": "logistic_regression",
        "feature_names": list(FEATURE_NAMES),
        "coefficients": coefficients,
        "intercept": round(float(model.intercept_[0]), 6),
        "scaler_mean": [round(float(v), 6) for v in scaler.mean_],
        "scaler_scale": [round(float(v), 6) for v in scaler.scale_],
        "feature_reasons": {name: FEATURE_REASONS[name] for name in FEATURE_NAMES},
        "feature_importance": feature_importance,
        "metrics": main_metrics,
        "metrics_test": main_metrics,
        "benchmark_metrics": eval_metrics,
        "note": (
            "Dihasilkan oleh evaluation/retrain_pipeline.py. Probabilitas "
            "dihitung dengan sigmoid dari intercept + sum(coef_i * "
            "(x_i - mean_i) / scale_i)."
        ),
    }
    return payload, eval_metrics


def evaluate_gate(
    eval_metrics: dict[str, dict],
    old_metrics: dict | None,
    *,
    old_features: list[str] | None = None,
    min_f1: float = DEFAULT_MIN_F1,
    max_tranco_fpr: float = DEFAULT_MAX_TRANCO_FPR,
    max_external_fpr: float = DEFAULT_MAX_EXTERNAL_FPR,
    max_hardneg_fpr: float = DEFAULT_MAX_HARDNEG_FPR,
) -> tuple[bool, list[str]]:
    """Terapkan multi-dataset regression gate."""
    reasons: list[str] = []
    passes = True

    main_m = eval_metrics["main_test"]
    f1_new = float(main_m["f1"])
    if f1_new < min_f1:
        passes = False
        reasons.append(f"F1 utama {f1_new:.4f} < batas minimum {min_f1:.2f}")
    else:
        reasons.append(f"F1 utama memenuhi batas: {f1_new:.4f} >= {min_f1:.2f}")

    if old_metrics and "f1" in old_metrics:
        f1_old = float(old_metrics["f1"])
        if old_features == list(FEATURE_NAMES) and f1_new + F1_TOLERANCE < f1_old:
            passes = False
            reasons.append(
                f"F1 regresi vs model lama: {f1_new:.4f} < {f1_old:.4f} "
                f"(toleransi {F1_TOLERANCE})"
            )
        elif old_features != list(FEATURE_NAMES):
            reasons.append(
                f"Skema fitur diperbarui ({len(FEATURE_NAMES)} fitur); "
                f"perbandingan F1 lama ({f1_old:.4f}) bersifat informatif."
            )

    checks = [
        ("test_tranco", "FPR Tranco (@0.50)", "fpr", max_tranco_fpr),
        ("external_test", "FPR External (@0.85)", "high_conf_fpr", max_external_fpr),
        ("hard_negatives", "FPR Hard Negatives (@0.85)", "high_conf_fpr", max_hardneg_fpr),
    ]
    for key, label, metric_key, limit in checks:
        if key not in eval_metrics:
            continue
        fpr = float(eval_metrics[key].get(metric_key, eval_metrics[key]["fpr"]))
        if fpr > limit:
            passes = False
            reasons.append(f"{label} {fpr:.4f} melampaui batas {limit:.2f}")
        else:
            reasons.append(f"{label} lolos: {fpr:.4f} <= {limit:.2f}")

    return passes, reasons


def _print_dataset_table(eval_metrics: dict[str, dict], old_metrics: dict | None) -> None:
    print("\n=== Perbandingan Metrik Lintas Dataset ===")
    header = (
        f"{'Dataset':<18}{'N':>8}{'F1':>9}{'Prec':>9}{'Recall':>9}{'FPR':>9}{'FPR@0.85':>10}"
    )
    print(header)
    print("-" * len(header))
    for name, m in eval_metrics.items():
        hc_fpr = f"{m['high_conf_fpr']:.4f}" if "high_conf_fpr" in m else "—"
        print(
            f"{name:<18}{m['n']:>8}{m['f1']:>9.4f}"
            f"{m['precision']:>9.4f}{m['recall']:>9.4f}{m['fpr']:>9.4f}{hc_fpr:>10}"
        )
    if old_metrics:
        print(
            f"{'old_main_test':<18}{old_metrics.get('n', 0):>8}"
            f"{old_metrics.get('f1', 0.0):>9.4f}"
            f"{old_metrics.get('precision', 0.0):>9.4f}"
            f"{old_metrics.get('recall', 0.0):>9.4f}"
            f"{old_metrics.get('fpr', 0.0):>9.4f}{'—':>10}"
        )
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Retrain + multi-dataset gate.")
    parser.add_argument("--min-f1", type=float, default=DEFAULT_MIN_F1)
    parser.add_argument("--max-tranco-fpr", type=float, default=DEFAULT_MAX_TRANCO_FPR)
    parser.add_argument("--max-external-fpr", type=float, default=DEFAULT_MAX_EXTERNAL_FPR)
    parser.add_argument("--max-hardneg-fpr", type=float, default=DEFAULT_MAX_HARDNEG_FPR)
    parser.add_argument("--dry-run", action="store_true", help="Latih tapi jangan menimpa bobot.")
    parser.add_argument("--no-feedback", action="store_true", help="Abaikan scan_feedback.")
    parser.add_argument("--variant", choices=["normalized", "raw"], default="normalized")
    args = parser.parse_args()

    suffix = "_normalized" if args.variant == "normalized" else ""
    train_path = DATA / f"train{suffix}.csv"
    test_path = DATA / f"test{suffix}.csv"
    if not train_path.exists() or not test_path.exists():
        raise SystemExit(
            f"Dataset tidak ditemukan: {train_path.name}/{test_path.name}. "
            "Jalankan build_dataset.py lebih dulu."
        )

    train_df = pd.read_csv(train_path)[["url", "label"]]
    eval_sets: dict[str, pd.DataFrame] = {
        "main_test": pd.read_csv(test_path)[["url", "label"]],
    }
    for key, filename in (
        ("test_tranco", "test_tranco.csv"),
        ("external_test", "external_test.csv"),
        ("hard_negatives", "hard_negatives.csv"),
    ):
        p = DATA / filename
        if p.exists():
            eval_sets[key] = pd.read_csv(p)[["url", "label"]]

    holdout_urls, holdout_hosts = _load_holdout_exclusions()
    diverse_legit = _load_diverse_legitimate(holdout_urls, holdout_hosts)
    feedback = (
        pd.DataFrame(columns=["url", "label"])
        if args.no_feedback
        else _load_feedback()
    )
    augmented = _augment_training(train_df, diverse_legit, feedback)

    print(f"[retrain] melatih pada {len(augmented)} baris …")
    new_payload, eval_metrics = train_and_evaluate(augmented, eval_sets, args.variant)

    old_metrics, old_features = _current_state()
    _print_dataset_table(eval_metrics, old_metrics)

    passes, reasons = evaluate_gate(
        eval_metrics,
        old_metrics,
        old_features=old_features,
        min_f1=args.min_f1,
        max_tranco_fpr=args.max_tranco_fpr,
        max_external_fpr=args.max_external_fpr,
        max_hardneg_fpr=args.max_hardneg_fpr,
    )
    print("=== Multi-Dataset Regression Gate ===")
    for reason in reasons:
        print(f"  - {reason}")
    print(f"  => {'LOLOS' if passes else 'DITOLAK'}\n")

    if not passes:
        print("[retrain] Bobot lama dipertahankan; tidak ada yang ditimpa.")
        return
    if args.dry_run:
        print("[retrain] --dry-run: bobot tidak ditulis.")
        return

    if WEIGHTS_PATH.exists():
        backup = WEIGHTS_PATH.with_suffix(".json.bak")
        shutil.copy2(WEIGHTS_PATH, backup)
        print(f"[retrain] cadangan bobot lama: {backup.name}")

    WEIGHTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    WEIGHTS_PATH.write_text(
        json.dumps(new_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[retrain] bobot baru ditulis: {WEIGHTS_PATH}")
    print("[retrain] jalankan ulang test backend untuk memastikan semuanya hijau.")


if __name__ == "__main__":
    main()
