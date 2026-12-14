from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ROOT_DIR = _BACKEND_DIR.parent


class Settings(BaseSettings):
    """Konfigurasi aplikasi, dibaca dari environment / file .env & .env.local."""

    model_config = SettingsConfigDict(
        env_file=(str(_BACKEND_DIR / ".env"), str(_ROOT_DIR / ".env.local")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://postgres:@localhost:5433/linksentinel"
    # Koneksi direct (non-pooler) untuk migrasi skema (best practice Neon).
    database_url_unpooled: str = ""

    # Neon Object Storage (S3-compatible, path-style + SigV4).
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_endpoint_url_s3: str = ""
    aws_region: str = "ap-southeast-1"
    neon_storage_bucket: str = "uploads"

    # Daftar origin frontend yang diizinkan CORS, dipisah koma.
    # Contoh produksi: "https://linksentinel.vercel.app,http://localhost:5173"
    frontend_origin: str = "http://localhost:5173"

    # --- Deteksi berlapis (layered hybrid detection) ---------------------
    # Saklar global lapisan eksternal. Test mematikan ini agar tidak ada
    # panggilan jaringan sungguhan.
    external_lookups_enabled: bool = True
    # Sinyal pasif (RDAP umur domain + metadata TLS).
    passive_signals_enabled: bool = True
    tls_probe_enabled: bool = True

    # Threat intelligence. Kosongkan untuk melewati lapisan ini tanpa error.
    google_safe_browsing_api_key: str = ""
    virustotal_api_key: str = ""

    # Timeout ketat (detik) agar total latensi tetap singkat.
    safe_browsing_timeout: float = 2.5
    rdap_timeout: float = 2.0
    tls_timeout: float = 1.5

    # TTL cache berbasis PostgreSQL.
    threat_intel_cache_ttl_hours: int = 6
    rdap_cache_ttl_hours: int = 24

    # --- Rate limiting (in-memory, tanpa Redis) ---------------------------
    # Cukup longgar untuk manusia, efektif menahan bot. Semua dapat diatur
    # lewat .env dan di-reset saat menjalankan pytest.
    rate_limit_enabled: bool = True
    rate_limit_scan_per_minute: int = 25
    rate_limit_scan_per_hour: int = 250
    rate_limit_general_per_minute: int = 30

    @property
    def allowed_origins(self) -> list[str]:
        """Pecah frontend_origin menjadi daftar origin yang sudah dirapikan."""
        return [o.strip() for o in self.frontend_origin.split(",") if o.strip()]


settings = Settings()
