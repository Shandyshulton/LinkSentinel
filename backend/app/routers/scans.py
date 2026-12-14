"""Endpoint umpan balik anonim atas hasil pemindaian.

Rute: ``POST /api/scans/{scan_id}/feedback``
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.deps import general_rate_limit, get_owner_id
from app.models.check import Check
from app.models.feedback import ScanFeedback
from app.schemas.feedback import FeedbackRequest, FeedbackResponse

router = APIRouter(prefix="/api/scans", tags=["feedback"])


@router.post(
    "/{scan_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(general_rate_limit)],
)
def submit_feedback(
    scan_id: int,
    payload: FeedbackRequest,
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> FeedbackResponse:
    """Simpan umpan balik untuk scan milik perangkat ini.

    * Scan harus milik ``X-Device-Id`` yang sama (404 bila bukan).
    * Hanya scan berhasil (``completed``) dapat diberi umpan balik.
    * Satu perangkat hanya boleh memberi satu umpan balik per scan (409).
    """
    scan = db.execute(
        select(Check).where(Check.id == scan_id, Check.owner_id == owner_id)
    ).scalar_one_or_none()
    if scan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Hasil tidak ditemukan."
        )
    if scan.status != "completed" or scan.risk_level is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Umpan balik hanya untuk pemeriksaan yang berhasil.",
        )

    existing = db.execute(
        select(ScanFeedback).where(
            ScanFeedback.scan_id == scan_id,
            ScanFeedback.owner_id == uuid.UUID(owner_id),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Umpan balik untuk pemeriksaan ini sudah dikirim.",
        )

    notes = payload.notes.strip() if payload.notes else None
    feedback = ScanFeedback(
        scan_id=scan_id,
        owner_id=uuid.UUID(owner_id),
        normalized_url=scan.domain,
        predicted_risk_level=scan.risk_level,
        reported_label=payload.reported_label,
        notes=notes or None,
    )
    db.add(feedback)
    try:
        db.commit()
    except IntegrityError as exc:  # balapan dua request bersamaan
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Umpan balik untuk pemeriksaan ini sudah dikirim.",
        ) from exc
    db.refresh(feedback)
    return FeedbackResponse.model_validate(feedback)
