"""Migrasi: tabel cache threat intelligence + kolom settings.strict_mode.

Aman & idempotent — tidak menghapus data apa pun.

Jalankan dari folder backend/:
    .\\.venv\\Scripts\\python.exe scripts\\migrate_layered_detection.py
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


def _column_names(cur: psycopg.Cursor, table: str) -> set[str]:
    cur.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        """,
        (table,),
    )
    return {row[0] for row in cur.fetchall()}


def migrate_threat_intel_cache(cur: psycopg.Cursor) -> None:
    if _table_exists(cur, "threat_intel_cache"):
        print("threat_intel_cache: sudah ada, memastikan indeks.")
    else:
        print("threat_intel_cache: membuat tabel cache.")
        cur.execute(
            """
            CREATE TABLE threat_intel_cache (
                url_hash VARCHAR(64) PRIMARY KEY,
                domain VARCHAR(255),
                provider_results JSONB NOT NULL DEFAULT '{}'::jsonb,
                expires_at TIMESTAMPTZ NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS ix_threat_intel_cache_expires_at "
        "ON threat_intel_cache (expires_at)"
    )


def migrate_settings_strict_mode(cur: psycopg.Cursor) -> None:
    if not _table_exists(cur, "settings"):
        print("settings: tabel belum ada (dibuat saat startup), dilewati.")
        return
    if "owner_id" not in _column_names(cur, "settings"):
        print("settings: masih skema lama (global). Jalankan migrate_settings_owner.py dulu.")
        return
    if "strict_mode" in _column_names(cur, "settings"):
        print("settings.strict_mode: sudah ada, dilewati.")
        return
    print("settings: menambah kolom strict_mode")
    cur.execute(
        "ALTER TABLE settings ADD COLUMN strict_mode BOOLEAN NOT NULL DEFAULT FALSE"
    )


def main() -> None:
    with psycopg.connect(_dsn()) as conn:
        with conn.cursor() as cur:
            migrate_threat_intel_cache(cur)
            migrate_settings_strict_mode(cur)
        conn.commit()
    print("Migrasi selesai.")


if __name__ == "__main__":
    main()
