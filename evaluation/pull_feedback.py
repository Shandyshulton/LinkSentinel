r"""Ekspor umpan balik anonim (scan_feedback) untuk benchmark berikutnya.

Mengubah tabel ``scan_feedback`` menjadi berkas dataset hard negatives /
hard positives yang bisa langsung dipakai ``build_dataset.py`` / evaluasi.

Format keluaran (dipilih lewat --format):
  * csv   — kolom: url,label,reported_label,predicted_risk_level,notes,created_at
            (``label`` = kebenaran menurut pengguna: aman=0, berbahaya=1)
  * jsonl — satu objek JSON per baris (skema sama, notes null-aman)

Hanya membaca database; tidak menulis ke tabel mana pun.

Jalankan dari folder evaluation/ (venv riset):
    .\.venv\Scripts\python.exe pull_feedback.py
    .\.venv\Scripts\python.exe pull_feedback.py --format jsonl --min-confidence 0.85
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import psycopg

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE / "data" / "feedback.csv"

# false_positive: sistem bilang berisiko, pengguna bilang AMAN -> label 0.
# false_negative: sistem bilang aman, pengguna bilang BERBAHAYA -> label 1.
_LABEL_MAP = {"false_positive": 0, "false_negative": 1}


def _dsn() -> str:
    """Ambil DATABASE_URL dari .env backend, atau environment."""
    import os

    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")

    env_path = HERE.parent / "backend" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("DATABASE_URL="):
                value = line.split("=", 1)[1].strip()
                return value.replace("postgresql+psycopg://", "postgresql://")

    return "postgresql://postgres:@localhost:5433/linksentinel"


def _normalize(url: str) -> str:
    """Samakan bentuk URL agar bisa dicocokkan dengan dataset lain."""
    u = url.strip().lower()
    for prefix in ("http://", "https://"):
        if u.startswith(prefix):
            u = u[len(prefix):]
            break
    if u.startswith("www."):
        u = u[4:]
    return u.rstrip("/")


def fetch_rows(dsn: str, reported_label: str | None) -> list[dict]:
    query = """
        SELECT f.scan_id, f.owner_id, c.url, f.normalized_url,
               f.predicted_risk_level, f.reported_label, f.notes, f.created_at
        FROM scan_feedback f
        JOIN checks c ON c.id = f.scan_id
    """
    params: tuple = ()
    if reported_label:
        query += " WHERE f.reported_label = %s"
        params = (reported_label,)
    query += " ORDER BY f.created_at"

    with psycopg.connect(dsn) as conn:
        cursor = conn.execute(query, params)
        columns = [d[0] for d in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def to_records(rows: list[dict]) -> list[dict]:
    records = []
    for row in rows:
        label = _LABEL_MAP.get(row["reported_label"])
        if label is None:
            continue
        created_at = row.get("created_at")
        created_str = (
            created_at.isoformat()
            if hasattr(created_at, "isoformat")
            else str(created_at or "")
        )
        records.append(
            {
                "url": row.get("normalized_url") or _normalize(row["url"]),
                "owner_id": str(row.get("owner_id") or ""),
                "label": label,
                "reported_label": row["reported_label"],
                "predicted_risk_level": row.get("predicted_risk_level"),
                "notes": row.get("notes"),
                "verified": bool(row.get("verified", False)),
                "created_at": created_str,
            }
        )
    return records


def filter_consensus_records(
    records: list[dict], *, min_devices: int = 2
) -> list[dict]:
    """Anti-poisoning: dedup per (url, owner_id) dan wajibkan konsensus >= min_devices
    atau bertanda ``verified=True``.
    """
    deduped: dict[tuple[str, str], dict] = {}
    for rec in records:
        url = _normalize(str(rec["url"]))
        owner = str(rec.get("owner_id") or "").strip()
        key = (url, owner)
        if key not in deduped:
            deduped[key] = {**rec, "url": url, "owner_id": owner}

    by_url_label: dict[tuple[str, int], set[str]] = {}
    verified_urls: set[tuple[str, int]] = set()
    for rec in deduped.values():
        ul = (rec["url"], int(rec["label"]))
        if rec.get("verified"):
            verified_urls.add(ul)
        if rec["owner_id"]:
            by_url_label.setdefault(ul, set()).add(rec["owner_id"])

    accepted: list[dict] = []
    seen_url_label: set[tuple[str, int]] = set()
    for rec in deduped.values():
        ul = (rec["url"], int(rec["label"]))
        if ul in seen_url_label:
            continue
        device_count = len(by_url_label.get(ul, set()))
        if ul in verified_urls or device_count >= min_devices:
            seen_url_label.add(ul)
            accepted.append(
                {
                    "url": rec["url"],
                    "label": int(rec["label"]),
                    "device_count": device_count,
                    "verified": ul in verified_urls,
                }
            )
    return accepted


def write_csv(records: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0].keys()) if records else [
            "url", "label", "reported_label", "predicted_risk_level", "notes", "created_at"
        ])
        writer.writeheader()
        writer.writerows(records)


def write_jsonl(records: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ekspor scan_feedback.")
    parser.add_argument("--format", choices=["csv", "jsonl"], default="csv")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--reported-label",
        choices=["false_positive", "false_negative"],
        default=None,
        help="Filter hanya satu jenis umpan balik.",
    )
    args = parser.parse_args()

    dsn = _dsn()
    parsed = urlparse(dsn)
    print(f"[feedback] membaca dari {parsed.hostname}:{parsed.port or 5432}/{parsed.path.lstrip('/')}")

    rows = fetch_rows(dsn, args.reported_label)
    records = to_records(rows)

    out = args.out or DEFAULT_OUT.with_suffix(f".{args.format}")
    if args.format == "csv":
        write_csv(records, out)
    else:
        write_jsonl(records, out)

    counts = Counter(r["reported_label"] for r in records)
    print(f"[feedback] {len(records)} baris -> {out}")
    for label, count in counts.items():
        print(f"   {label:14} {count}")
    if not records:
        print("   (belum ada umpan balik; ini normal pada deployment baru)")


if __name__ == "__main__":
    main()
