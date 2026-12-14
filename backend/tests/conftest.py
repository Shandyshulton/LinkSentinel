"""Fixture bersama untuk pengujian backend.

Isolasi database:
  * Semua test memakai database terpisah ``<nama>_test`` (dibuat otomatis bila
    belum ada), bukan database pengembangan.
  * Setiap test berjalan di dalam satu transaksi luar yang di-ROLLBACK setelah
    selesai. Sesi aplikasi memakai ``join_transaction_mode="create_savepoint"``
    sehingga ``db.commit()`` di kode produksi hanya melepas savepoint — data
    tidak pernah benar-benar tersimpan.
"""

from __future__ import annotations

import os
import uuid
from urllib.parse import urlparse

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

# --- Siapkan DATABASE_URL test SEBELUM mengimpor modul aplikasi ---------------
_BASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://postgres:@localhost:5433/linksentinel"
)


def _test_database_url(base: str) -> str:
    parsed = urlparse(base)
    dbname = parsed.path.lstrip("/") or "linksentinel"
    if dbname.endswith("_test"):
        return base
    return base.replace(f"/{dbname}", f"/{dbname}_test", 1)


TEST_DATABASE_URL = _test_database_url(_BASE_URL)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL


def _ensure_test_database() -> None:
    parsed = urlparse(TEST_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://"))
    dbname = parsed.path.lstrip("/")
    with psycopg.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        user=parsed.username,
        password=parsed.password or "",
        dbname="postgres",
        autocommit=True,
    ) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{dbname}"')


@pytest.fixture(scope="session")
def engine():
    _ensure_test_database()

    from app.db.database import Base, engine as app_engine
    import app.models.check  # noqa: F401 - daftarkan model
    import app.models.feedback  # noqa: F401
    import app.models.setting  # noqa: F401
    import app.models.threat_intel_cache  # noqa: F401

    Base.metadata.drop_all(bind=app_engine)
    Base.metadata.create_all(bind=app_engine)
    yield app_engine
    Base.metadata.drop_all(bind=app_engine)
    app_engine.dispose()


@pytest.fixture()
def db_session(engine):
    """Sesi yang di-scope satu transaksi luar; di-rollback setelah test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def client(db_session):
    """TestClient FastAPI dengan dependency DB dialihkan ke sesi test."""
    from app.db.database import get_db
    from app.main import app

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def device_a() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def device_b() -> str:
    return str(uuid.uuid4())


def headers(device_id: str) -> dict[str, str]:
    return {"X-Device-Id": device_id}


# --- Isolasi jaringan: tidak ada test yang boleh keluar ke internet ----------
@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Limiter bersifat global & berbasis waktu; reset agar tiap test bersih."""
    from app.deps import get_rate_limiter

    limiter = get_rate_limiter()
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Ganti klien HTTP dengan MockTransport yang menolak semua request.

    Config eksternal juga dimatikan per-test agar deterministik & cepat.
    """
    from app.config import settings
    from app.services import http

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("jaringan dinonaktifkan dalam test", request=request)

    def fake_client(timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(refuse), timeout=timeout
        )

    monkeypatch.setattr(http, "client", fake_client)
    monkeypatch.setattr(settings, "google_safe_browsing_api_key", "")
    monkeypatch.setattr(settings, "virustotal_api_key", "")
    monkeypatch.setattr(settings, "external_lookups_enabled", True)
    monkeypatch.setattr(settings, "passive_signals_enabled", True)
    monkeypatch.setattr(settings, "tls_probe_enabled", False)
    yield


@pytest.fixture()
def mock_transport(monkeypatch):
    """Router respons tiruan per-host untuk provider eksternal."""
    from app.services import http

    routes: dict[str, httpx.Response] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host in routes:
            return routes[host]
        if "safebrowsing" in host:
            return httpx.Response(200, json={"matches": []})
        if "rdap.org" in host:
            return httpx.Response(404, json={})
        raise httpx.ConnectError("tidak ada rute tiruan", request=request)

    def fake_client(timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(handler), timeout=timeout
        )

    monkeypatch.setattr(http, "client", fake_client)
    return routes
