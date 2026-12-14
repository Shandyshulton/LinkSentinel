"""Migrasi: settings per perangkat + kelengkapan kolom kegagalan pada checks.

Aman & idempotent:
  * Tabel ``settings`` lama (single-row global tanpa ``owner_id``) tidak bisa
    dipetakan ke perangkat mana pun. Barisnya ARSIPKAN ke
    ``settings_legacy_backup`` sebelum tabel dibuat ulang dengan ``owner_id``
    sebagai primary key. Tidak ada data yang dibuang.
  * Tabel ``checks`` dilengkapi kolom ``status``/``error_message`` bila belum ada
    dan ``risk_level`` dipastikan nullable. Data lama tidak diubah.

Jalankan dari folder backend/:
    .\\.venv\\Scripts\\python.exe scripts\\migrate_settings_owner.py
"""

from __future__ import annotations

import sys

import psycopg

sys.path.insert(0, ".")
from app.config import settings  # noqa: E402


def _dsn() -> str:
    return settings.database_url.replace("postgresql+psycopg://", "postgresql://")


def _column_names(cur: psycopg.Cursor, table: str) -> set[str]:
    cur.execute(
        """
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        """,
        (table,),
    )
    return {row[0] for row in cur.fetchall()}


def migrate_settings(cur: psycopg.Cursor) -> None:
    exists = cur.execute(
        "SELECT to_regclass('public.settings') IS NOT NULL"
    ).fetchone()[0]
    cols = _column_names(cur, "settings") if exists else set()

    if exists and "owner_id" in cols:
        print("settings: sudah berbasis owner_id, dilewati.")
        return

    if exists:
        print("settings: mengarsipkan baris global lama -> settings_legacy_backup")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS settings_legacy_backup (
                id INTEGER,
                save_history BOOLEAN,
                risk_warnings BOOLEAN,
                reminder_notifications BOOLEAN,
                migrated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        cur.execute(
            """
            INSERT INTO settings_legacy_backup
                (id, save_history, risk_warnings, reminder_notifications)
            SELECT id, save_history, risk_warnings, reminder_notifications
            FROM settings
            """
        )
        cur.execute("DROP TABLE settings")

    print("settings: membuat tabel baru per-perangkat (owner_id PK).")
    cur.execute(
        """
        CREATE TABLE settings (
            owner_id UUID PRIMARY KEY,
            save_history BOOLEAN NOT NULL DEFAULT TRUE,
            risk_warnings BOOLEAN NOT NULL DEFAULT TRUE,
            reminder_notifications BOOLEAN NOT NULL DEFAULT FALSE
        )
        """
    )


def migrate_checks(cur: psycopg.Cursor) -> None:
    exists = cur.execute(
        "SELECT to_regclass('public.checks') IS NOT NULL"
    ).fetchone()[0]
    if not exists:
        print("checks: tabel belum ada (akan dibuat saat startup), dilewati.")
        return

    cols = _column_names(cur, "checks")

    if "status" not in cols:
        print("checks: menambah kolom status")
        cur.execute(
            "ALTER TABLE checks ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT 'completed'"
        )

    if "error_message" not in cols:
        print("checks: menambah kolom error_message")
        cur.execute("ALTER TABLE checks ADD COLUMN error_message TEXT")

    print("checks: memastikan risk_level nullable")
    cur.execute("ALTER TABLE checks ALTER COLUMN risk_level DROP NOT NULL")

    print("checks: memastikan indeks (owner_id, status) ada")
    cur.execute(
        "CREATE INDEX IF NOT EXISTS ix_checks_owner_status ON checks (owner_id, status)"
    )


def main() -> None:
    with psycopg.connect(_dsn()) as conn:
        with conn.cursor() as cur:
            migrate_settings(cur)
            migrate_checks(cur)
        conn.commit()
    print("Migrasi selesai.")


if __name__ == "__main__":
    main()
