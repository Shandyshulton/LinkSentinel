r"""Bangun dataset evaluasi dari sumber mentah.

Menghasilkan:
  data/dataset.csv            (url,label,source,date_collected,is_indonesian)
  data/train.csv, data/test.csv                 (split stratified 80/20)
  data/train_normalized.csv, data/test_normalized.csv  (varian ternormalisasi)
  data/TEST_LOCK.md           (hash SHA-256 test.csv — set uji dikunci)

Label akhir: 1 = phishing, 0 = legitimate.
is_indonesian: True bila domain terdaftar berakhiran .id (via tldextract).

Validasi URL memakai normalize_and_validate dari backend detector TANPA
mengubahnya (hanya dipakai untuk membuang URL tidak valid).

Jalankan dari folder evaluation/:
  .\.venv\Scripts\python.exe build_dataset.py [--ratio 1.0] [--seed 42]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import tldextract
import yaml

# --- Impor validator dari backend tanpa mengubahnya -------------------------
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.services.detector import InvalidUrlError, normalize_and_validate  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SEED = 42

# Ekstraktor domain offline (jangan ambil suffix list dari internet di fase ini).
_extract = tldextract.TLDExtract(suffix_list_urls=())


def _is_indonesian(url: str) -> bool:
    """True bila domain terdaftar berakhiran .id (termasuk co.id, ac.id, dst.)."""
    ext = _extract(url)
    return ext.suffix.endswith("id")


def _load_phiusiil(cfg: dict) -> pd.DataFrame:
    path = HERE / cfg["path"]
    df = pd.read_csv(
        path,
        encoding=cfg.get("encoding", "utf-8"),
        usecols=[cfg["url_column"], cfg["label_column"]],
    )
    df = df.rename(columns={cfg["url_column"]: "url", cfg["label_column"]: "label"})
    label_map = {int(k): int(v) for k, v in cfg["label_map"].items()}
    df["label"] = df["label"].map(label_map)
    df["source"] = cfg["source_name"]
    print(f"[phiusiil] baris dibaca: {len(df):,}")
    return df[["url", "label", "source"]]


def _load_tranco(cfg: dict) -> pd.DataFrame | None:
    path = HERE / cfg["path"]
    if not path.exists():
        print("[tranco] file tidak ditemukan -> dilewati (subset Indonesia dari Tranco belum tersedia).")
        return None
    raw = pd.read_csv(path, header=None)
    # Tranco biasanya: rank,domain
    domains = raw.iloc[:, -1].astype(str)
    suffixes = tuple(cfg.get("id_suffixes", [".id"]))
    mask = domains.str.endswith(suffixes)
    sel = domains[mask]
    out = pd.DataFrame(
        {
            "url": [cfg["url_template"].format(domain=d) for d in sel],
            "label": int(cfg["label"]),
            "source": cfg["source_name"],
        }
    )
    print(f"[tranco] domain .id terpilih: {len(out):,}")
    return out


def _validate(url: str) -> bool:
    try:
        normalize_and_validate(url)
        return True
    except InvalidUrlError:
        return False


def _balance(df: pd.DataFrame, ratio: float, seed: int) -> pd.DataFrame:
    """Seimbangkan phishing:legitimate = ratio:1 (default 1:1)."""
    phish = df[df["label"] == 1]
    legit = df[df["label"] == 0]
    n_phish = len(phish)
    n_legit = len(legit)
    # target legitimate per 1 phishing = 1/ratio ... pakai pendekatan 1:1 saat ratio=1
    target_legit = int(round(n_phish / ratio)) if ratio > 0 else n_legit
    target_phish = n_phish
    if target_legit > n_legit:
        # kurangi phishing agar seimbang dengan legitimate yang tersedia
        target_legit = n_legit
        target_phish = int(round(n_legit * ratio))
    phish_s = phish.sample(n=min(target_phish, n_phish), random_state=seed)
    legit_s = legit.sample(n=min(target_legit, n_legit), random_state=seed)
    out = pd.concat([phish_s, legit_s]).sample(frac=1, random_state=seed).reset_index(drop=True)
    return out


def _normalize_url(url: str) -> str:
    u = url.strip().lower()
    for pre in ("http://", "https://"):
        if u.startswith(pre):
            u = u[len(pre):]
            break
    if u.startswith("www."):
        u = u[4:]
    u = u.rstrip("/")
    return u


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ratio", type=float, default=1.0, help="phishing:legitimate (default 1.0 = 1:1)")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    from sklearn.model_selection import train_test_split

    cfg = yaml.safe_load((HERE / "sources.yaml").read_text(encoding="utf-8"))
    frames: list[pd.DataFrame] = []

    if cfg["sources"]["phiusiil"].get("enabled"):
        frames.append(_load_phiusiil(cfg["sources"]["phiusiil"]))
    if cfg["sources"]["tranco"].get("enabled"):
        t = _load_tranco(cfg["sources"]["tranco"])
        if t is not None:
            frames.append(t)

    df = pd.concat(frames, ignore_index=True)
    print(f"\n[gabung] total baris: {len(df):,}")

    before = len(df)
    df = df.dropna(subset=["url", "label"])
    df = df.drop_duplicates(subset=["url"]).reset_index(drop=True)
    print(f"[dedup] {before:,} -> {len(df):,} (buang {before - len(df):,} duplikat/kosong)")

    before = len(df)
    valid_mask = df["url"].map(_validate)
    df = df[valid_mask].reset_index(drop=True)
    print(f"[validasi] {before:,} -> {len(df):,} (buang {before - len(df):,} URL tidak valid)")

    df["is_indonesian"] = df["url"].map(_is_indonesian)
    print(f"[subset .id] is_indonesian True: {int(df['is_indonesian'].sum()):,}")

    before = len(df)
    df = _balance(df, args.ratio, args.seed)
    print(f"[seimbang {args.ratio}:1] {before:,} -> {len(df):,}")
    print(f"   phishing={int((df['label']==1).sum()):,}  legitimate={int((df['label']==0).sum()):,}")

    df["date_collected"] = date.today().isoformat()
    df = df[["url", "label", "source", "date_collected", "is_indonesian"]]

    DATA.mkdir(parents=True, exist_ok=True)
    df.to_csv(DATA / "dataset.csv", index=False, encoding="utf-8")
    print(f"\n[tulis] data/dataset.csv ({len(df):,} baris)")

    # Split stratified 80/20. Stratifikasi juga berdasarkan is_indonesian bila
    # subset memiliki lebih dari satu nilai dan cukup sampel.
    strat = df["label"].astype(str)
    if df["is_indonesian"].nunique() > 1 and int(df["is_indonesian"].sum()) >= 2:
        strat = df["label"].astype(str) + "_" + df["is_indonesian"].astype(str)
    train, test = train_test_split(
        df, test_size=0.20, random_state=args.seed, stratify=strat
    )
    train = train.reset_index(drop=True)
    test = test.reset_index(drop=True)
    train.to_csv(DATA / "train.csv", index=False, encoding="utf-8")
    test.to_csv(DATA / "test.csv", index=False, encoding="utf-8")
    print(f"[split] train={len(train):,}  test={len(test):,}")

    # Varian normalized (baris sepadan 1:1 dengan raw).
    train_n = train.copy()
    test_n = test.copy()
    train_n["url"] = train_n["url"].map(_normalize_url)
    test_n["url"] = test_n["url"].map(_normalize_url)
    train_n.to_csv(DATA / "train_normalized.csv", index=False, encoding="utf-8")
    test_n.to_csv(DATA / "test_normalized.csv", index=False, encoding="utf-8")
    print("[split] train_normalized.csv & test_normalized.csv ditulis")

    # Kunci test set.
    test_hash = _sha256(DATA / "test.csv")
    lock = (
        "# TEST SET LOCK\n\n"
        "Set uji dikunci. JANGAN membuat ulang test set setelah baseline ada.\n\n"
        f"- Berkas: `data/test.csv`\n"
        f"- Baris: {len(test):,}\n"
        f"- SHA-256: `{test_hash}`\n"
        f"- random_state: {args.seed}\n"
        f"- Dibuat: {date.today().isoformat()}\n"
    )
    (DATA / "TEST_LOCK.md").write_text(lock, encoding="utf-8")
    print(f"[kunci] data/TEST_LOCK.md (sha256={test_hash[:16]}…)")


if __name__ == "__main__":
    main()
