r"""Bangun dataset evaluasi tambahan Fase 1.5 (TIDAK untuk melatih).

Menghasilkan (bila sumbernya tersedia):
  data/train_tranco.csv, data/test_tranco.csv   (domain .id dari Tranco, legit)
  data/external_test.csv                         (benign/phishing eksternal, seimbang)
  (hard_negatives.csv dibaca & divalidasi apa adanya — tidak diubah/diisi)

Semua berkas evaluasi dikunci dengan menambahkan hash SHA-256 ke
data/TEST_LOCK.md (hash lama tidak dihapus).

Aturan: tidak pernah mengarang URL. Hanya membaca file yang disediakan.
External & hard_negatives HANYA untuk evaluasi, tidak untuk training/tuning.

Jalankan dari folder evaluation/:
  .\.venv\Scripts\python.exe build_eval_extra.py
"""

from __future__ import annotations

import hashlib
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import tldextract
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.services.detector import InvalidUrlError, normalize_and_validate  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SEED = 42
_extract = tldextract.TLDExtract(suffix_list_urls=())


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _valid(url: str) -> bool:
    # Selain InvalidUrlError, urlparse bisa melempar ValueError (mis. "Invalid
    # IPv6 URL") untuk string rusak di dataset eksternal. Keduanya = tidak valid.
    try:
        normalize_and_validate(url)
        return True
    except (InvalidUrlError, ValueError):
        return False


def _is_id(url: str) -> bool:
    return _extract(url).suffix.endswith("id")


def _append_lock(entries: list[tuple[str, int, str]]) -> None:
    """Tambahkan hash berkas baru ke TEST_LOCK.md tanpa menghapus yang lama."""
    lock = DATA / "TEST_LOCK.md"
    lines = ["", "## Fase 1.5 — berkas evaluasi tambahan (dikunci)",
             f"_Ditambahkan: {date.today().isoformat()}_", ""]
    for name, rows, h in entries:
        lines.append(f"- Berkas: `data/{name}` — baris: {rows:,} — SHA-256: `{h}`")
    lines.append("")
    with open(lock, "a", encoding="utf-8") as f:
        f.write("\n".join(lines))


def build_tranco(cfg: dict) -> tuple[str, int, str] | None:
    path = HERE / cfg["path"]
    if not path.exists():
        print("[tranco] file tidak ada -> dilewati.")
        return None
    from sklearn.model_selection import train_test_split

    raw = pd.read_csv(path, header=None)
    domains = raw.iloc[:, -1].astype(str).str.strip().str.lower()
    suffixes = tuple(cfg.get("id_suffixes", [".id"]))
    sel = domains[domains.str.endswith(suffixes)].drop_duplicates()
    urls = [cfg["url_template"].format(domain=d) for d in sel]
    df = pd.DataFrame({"url": urls})
    before = len(df)
    df = df[df["url"].map(_valid)].drop_duplicates(subset=["url"]).reset_index(drop=True)
    df["label"] = int(cfg["label"])
    df["source"] = cfg["source_name"]
    df["date_collected"] = date.today().isoformat()
    df["is_indonesian"] = True
    print(f"[tranco] domain .id valid & unik: {len(df):,} (dari {before:,})")

    train, test = train_test_split(df, test_size=0.20, random_state=SEED)
    train.reset_index(drop=True).to_csv(DATA / "train_tranco.csv", index=False, encoding="utf-8")
    test.reset_index(drop=True).to_csv(DATA / "test_tranco.csv", index=False, encoding="utf-8")
    print(f"[tranco] train={len(train):,}  test={len(test):,}")
    h = _sha256(DATA / "test_tranco.csv")
    return ("test_tranco.csv", len(test), h)


def check_hard_negatives() -> tuple[str, int, str] | None:
    path = DATA / "hard_negatives.csv"
    if not path.exists():
        print("[hard_neg] file tidak ada -> dilewati.")
        return None
    df = pd.read_csv(path)
    expected = {"url", "label", "category", "date_verified"}
    if set(df.columns) != expected:
        print(f"[hard_neg] PERINGATAN kolom tidak sesuai: {list(df.columns)}")
    before = len(df)
    df = df.drop_duplicates(subset=["url"])
    print(f"[hard_neg] baris: {before:,} -> {len(df):,} setelah dedup")
    if len(df) == 0:
        print("[hard_neg] FILE KOSONG (hanya header). Tidak ada URL untuk dievaluasi. "
              "Sesuai aturan, TIDAK diisi/dikarang. Menunggu data dari pengguna.")
    # Kunci apa adanya (hash file asli, tidak diubah isinya).
    h = _sha256(path)
    return ("hard_negatives.csv", len(df), h)


def build_external(cfg: dict) -> tuple[str, int, str] | None:
    path = HERE / cfg["path"]
    if not path.exists():
        print("[external] file tidak ada -> dilewati.")
        return None
    df = pd.read_csv(path, usecols=[cfg["url_column"], cfg["label_column"]])
    df = df.rename(columns={cfg["url_column"]: "url", cfg["label_column"]: "cls"})
    before = len(df)
    cmap = cfg["class_map"]
    df = df[df["cls"].isin(cmap.keys())].copy()
    print(f"[external] {before:,} -> {len(df):,} setelah buang kelas non-benign/phishing")
    df["label"] = df["cls"].map(cmap).astype(int)

    # Dedup & buang kebocoran (vektor, cepat) SEBELUM validasi per-baris.
    df = df.drop_duplicates(subset=["url"]).reset_index(drop=True)
    train = pd.read_csv(DATA / "train.csv", usecols=["url"])
    leak = set(train["url"])
    before = len(df)
    df = df[~df["url"].isin(leak)].reset_index(drop=True)
    print(f"[external] buang kebocoran vs train PhiUSIIL: {before:,} -> {len(df):,}")

    # Seimbangkan DULU (ambil kandidat berlebih), lalu validasi hanya kandidat.
    # Ini memangkas validasi mahal dari ratusan ribu menjadi puluhan ribu baris.
    phish_all = df[df["label"] == 1]
    legit_all = df[df["label"] == 0]
    cap = min(len(phish_all), len(legit_all))
    # Ambil kandidat 1.3x cap agar setelah sebagian gugur validasi tetap cukup.
    k = min(cap, 60000)
    pc = phish_all.sample(n=min(len(phish_all), int(k * 1.3)), random_state=SEED)
    lc = legit_all.sample(n=min(len(legit_all), int(k * 1.3)), random_state=SEED)
    cand = pd.concat([pc, lc])
    before = len(cand)
    cand = cand[cand["url"].map(_valid)].reset_index(drop=True)
    print(f"[external] validasi kandidat: {before:,} -> {len(cand):,} valid")

    phish = cand[cand["label"] == 1]
    legit = cand[cand["label"] == 0]
    n = min(len(phish), len(legit), k)
    bal = pd.concat([phish.sample(n=n, random_state=SEED),
                     legit.sample(n=n, random_state=SEED)])
    bal = bal.sample(frac=1, random_state=SEED).reset_index(drop=True)
    bal["source"] = cfg["source_name"]
    bal["date_collected"] = date.today().isoformat()
    bal["is_indonesian"] = bal["url"].map(_is_id)
    bal = bal[["url", "label", "source", "date_collected", "is_indonesian"]]
    bal.to_csv(DATA / "external_test.csv", index=False, encoding="utf-8")
    print(f"[external] seimbang: {len(bal):,} (phishing={n:,} legit={n:,})")
    h = _sha256(DATA / "external_test.csv")
    return ("external_test.csv", len(bal), h)


def main() -> None:
    cfg = yaml.safe_load((HERE / "sources.yaml").read_text(encoding="utf-8"))["sources"]
    entries: list[tuple[str, int, str]] = []

    if cfg.get("tranco", {}).get("enabled"):
        r = build_tranco(cfg["tranco"])
        if r:
            entries.append(r)

    r = check_hard_negatives()
    if r:
        entries.append(r)

    if cfg.get("external", {}).get("enabled"):
        r = build_external(cfg["external"])
        if r:
            entries.append(r)

    if entries:
        _append_lock(entries)
        print(f"\n[kunci] {len(entries)} berkas ditambahkan ke TEST_LOCK.md")


if __name__ == "__main__":
    main()
