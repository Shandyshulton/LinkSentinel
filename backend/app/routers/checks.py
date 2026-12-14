import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.deps import get_owner_id, scan_rate_limit
from app.models.check import Check
from app.schemas.check import CheckRequest, CheckResponse, SignalsSummary
from app.services import detector, layered, preferences, storage
from app.services.detector import InvalidUrlError

router = APIRouter(prefix="/api/checks", tags=["checks"])


def _to_response(check: Check) -> CheckResponse:
    reasons = json.loads(check.reasons) if check.reasons else []
    summary = (
        SignalsSummary(**check.signals_summary)
        if isinstance(check.signals_summary, dict)
        else None
    )
    return CheckResponse(
        id=check.id,
        url=check.url,
        domain=check.domain,
        status=check.status,
        risk_level=check.risk_level,
        risk_score=check.risk_score,
        reasons=reasons,
        signals_summary=summary,
        error_message=check.error_message,
        created_at=check.created_at,
    )


def _best_effort_domain(raw_url: str) -> str:
    """Ambil host bila bisa; untuk URL rusak pakai potongan URL sebagai domain."""
    try:
        _, host = detector.normalize_and_validate(raw_url)
        return host
    except InvalidUrlError:
        return raw_url[:512]


def _persist_failed(db: Session, owner_id: str, url: str, message: str) -> None:
    """Simpan entri gagal bila perangkat ini mengaktifkan 'Simpan riwayat'.

    Kegagalan tetap dikembalikan sebagai error HTTP; penyimpanan ini semata
    agar filter "Gagal" di Riwayat dan failed_count di Statistik akurat.
    """
    if not preferences.save_history_enabled(db, uuid.UUID(owner_id)):
        return
    check = Check(
        owner_id=owner_id,
        url=url[:2048],
        domain=_best_effort_domain(url),
        status="failed",
        risk_level=None,
        risk_score=None,
        reasons=json.dumps([], ensure_ascii=False),
        error_message=message,
    )
    db.add(check)
    db.commit()


@router.post(
    "",
    response_model=CheckResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(scan_rate_limit)],
)
async def create_check(
    payload: CheckRequest,
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> CheckResponse:
    """Periksa sebuah URL (deteksi berlapis) dan simpan hasilnya ke riwayat."""
    raw_url = payload.url.strip()

    try:
        _, host = detector.normalize_and_validate(payload.url)
    except InvalidUrlError as exc:
        # 422 -> frontend menampilkan layar "URL tidak valid". Kegagalan
        # dicatat lebih dulu (bila diizinkan) agar muncul di riwayat.
        _persist_failed(db, owner_id, raw_url, str(exc))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc

    prefs = preferences.get_settings(db, uuid.UUID(owner_id))
    try:
        result, trace = await layered.analyze_url(
            payload.url, db=db, strict_mode=prefs.strict_mode
        )
    except Exception as exc:  # noqa: BLE001 - catat kegagalan analisis apa pun
        message = "Pemeriksaan gagal diproses. Coba lagi beberapa saat lagi."
        _persist_failed(db, owner_id, raw_url, message)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=message
        ) from exc

    check = Check(
        owner_id=owner_id,
        url=raw_url,
        domain=host,
        status="completed",
        risk_level=result.risk_level,
        risk_score=result.risk_score,
        reasons=json.dumps(result.reasons, ensure_ascii=False),
        signals_summary=trace.signals_summary,
        error_message=None,
    )

    # Hormati preferensi "Simpan riwayat" milik perangkat ini
    if prefs.save_history:
        db.add(check)
        db.commit()
        db.refresh(check)
    else:
        # Tetap kembalikan hasil tanpa persistensi; beri id sementara 0
        check.id = 0
        check.created_at = datetime.now(timezone.utc)

    return _to_response(check)


@router.get("", response_model=list[CheckResponse])
def list_checks(
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
    risk_level: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[CheckResponse]:
    """Daftar riwayat pemeriksaan milik pemilik (device) ini, dengan filter opsional."""
    stmt = (
        select(Check)
        .where(Check.owner_id == owner_id)
        .order_by(Check.created_at.desc())
    )

    if risk_level:
        stmt = stmt.where(Check.risk_level == risk_level)
    if status_filter:
        stmt = stmt.where(Check.status == status_filter)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(Check.url.ilike(like))

    stmt = stmt.limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [_to_response(r) for r in rows]


@router.post("/export", status_code=status.HTTP_201_CREATED)
def export_history_report(
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> dict:
    """Ekspor riwayat pemeriksaan perangkat ini ke Neon Object Storage."""
    if not storage.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Object storage belum dikonfigurasi.",
        )
    rows = (
        db.execute(
            select(Check)
            .where(Check.owner_id == owner_id)
            .order_by(Check.created_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    items = [_to_response(r).model_dump(mode="json") for r in rows]
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    key = f"reports/{owner_id}/{ts}.json"
    uploaded = storage.upload_json_report(
        key,
        {
            "owner_id": owner_id,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "count": len(items),
            "checks": items,
        },
    )
    return {**uploaded, "count": len(items)}


@router.get("/{check_id}", response_model=CheckResponse)
def get_check(
    check_id: int,
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> CheckResponse:
    # Batasi ke pemilik: record milik device lain tetap dianggap "tidak ditemukan".
    check = db.execute(
        select(Check).where(Check.id == check_id, Check.owner_id == owner_id)
    ).scalar_one_or_none()
    if check is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hasil tidak ditemukan.")
    return _to_response(check)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def clear_history(
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> None:
    """Hapus riwayat pemeriksaan milik pemilik (device) ini saja."""
    db.query(Check).filter(Check.owner_id == owner_id).delete()
    db.commit()
