import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import Base, engine, get_db
from app.models import check as _check_model  # noqa: F401 - daftarkan model
from app.models import feedback as _feedback_model  # noqa: F401
from app.models import setting as _setting_model  # noqa: F401
from app.models import threat_intel_cache as _cache_model  # noqa: F401
from app.routers import checks, scans, settings as settings_router, stats
from app.services import storage


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Matikan access log uvicorn agar URL yang diperiksa dan header perangkat
    # tidak pernah tercatat ke konsol/log. Request tetap diproses normal.
    logging.getLogger("uvicorn.access").disabled = True

    # Buat tabel saat startup (cukup untuk pengembangan; produksi gunakan migrasi).
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="LinkSentinel API",
    description="Backend deteksi phishing untuk aplikasi LinkSentinel.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(checks.router)
app.include_router(scans.router)
app.include_router(settings_router.router)
app.include_router(stats.router)


@app.get("/api/health", tags=["health"])
def health(db: Session = Depends(get_db)) -> dict[str, object]:
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "app": "LinkSentinel",
        "postgres": "connected" if db_ok else "error",
        "object_storage": "configured" if storage.is_configured() else "unconfigured",
    }
