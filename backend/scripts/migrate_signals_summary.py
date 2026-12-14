"""Migrasi: tambah kolom checks.signals_summary (JSONB, nullable).

Aman & idempotent — tidak menghapus data apa pun. Entri riwayat lama tetap
valid dengan signals_summary = NULL.

Jalankan dari folder backend/:
    .\\.venv\\Scripts\\python.exe scripts\\migrate_signals_summary.py
"""

from __future__ import annotations

import sys

import psycopg

sys.path.insert(0, ".")
from app.config import settings  # noqa: E402


def _dsn() -> str:
    raw = settings.database_url_unpooled or settings.database_url
    return raw.replace("postgresql+psycopg://", "postgresql://")


def _table_exists(cur: psycopg.Cursor, table: str) -> bool:
    return cur.execute(
        "SELECT to_regclass(%s) IS NOT NULL", (f"public.{table}",)
    ).fetchone()[0]


def _column_names(cur: psycopg.Cursor, table: str) -> set[str]:
    cur.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        """,
        (table,),
    )
    return {row[0] for row in cur.fetchall()}


def migrate_checks_signals_summary(cur: psycopg.Cursor) -> None:
    if not _table_exists(cur, "checks"):
        print("checks: tabel belum ada (dibuat saat startup), dilewati.")
        return
    if "signals_summary" in _column_names(cur, "checks"):
        print("checks.signals_summary: sudah ada, dilewati.")
        return
    print("checks: menambah kolom signals_summary (JSONB)")
    cur.execute("ALTER TABLE checks ADD COLUMN signals_summary JSONB")


def main() -> None:
    with psycopg.connect(_dsn()) as conn:
        with conn.cursor() as cur:
            migrate_checks_signals_summary(cur)
        conn.commit()
    print("Migrasi selesai.")


if __name__ == "__main__":
    main()
