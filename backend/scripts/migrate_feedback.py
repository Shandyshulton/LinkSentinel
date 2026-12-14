"""Migrasi: tabel scan_feedback untuk feedback loop anonim.

Aman & idempotent — tidak menghapus data apa pun.

Jalankan dari folder backend/:
    .\\.venv\\Scripts\\python.exe scripts\\migrate_feedback.py
"""

from __future__ import annotations

import sys

import psycopg

sys.path.insert(0, ".")
from app.config import settings  # noqa: E402


def _dsn() -> str:
    return settings.database_url.replace("postgresql+psycopg://", "postgresql://")


def _table_exists(cur: psycopg.Cursor, table: str) -> bool:
    return cur.execute(
        "SELECT to_regclass(%s) IS NOT NULL", (f"public.{table}",)
    ).fetchone()[0]


def migrate(cur: psycopg.Cursor) -> None:
    if _table_exists(cur, "scan_feedback"):
        print("scan_feedback: sudah ada, memastikan indeks & constraint.")
    else:
        if not _table_exists(cur, "checks"):
            print("scan_feedback: tabel checks belum ada; jalankan startup backend dulu.")
            return
        print("scan_feedback: membuat tabel.")
        cur.execute(
            """
            CREATE TABLE scan_feedback (
                id SERIAL PRIMARY KEY,
                scan_id INTEGER NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
                owner_id UUID NOT NULL,
                normalized_url VARCHAR(2048) NOT NULL,
                predicted_risk_level VARCHAR(16) NOT NULL,
                reported_label VARCHAR(32) NOT NULL,
                notes VARCHAR(200),
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                CONSTRAINT uq_scan_feedback_scan_owner UNIQUE (scan_id, owner_id)
            )
            """
        )

    cur.execute(
        "CREATE INDEX IF NOT EXISTS ix_scan_feedback_scan_id "
        "ON scan_feedback (scan_id)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS ix_scan_feedback_label "
        "ON scan_feedback (reported_label)"
    )


def main() -> None:
    with psycopg.connect(_dsn()) as conn:
        with conn.cursor() as cur:
            migrate(cur)
        conn.commit()
    print("Migrasi selesai.")


if __name__ == "__main__":
    main()
