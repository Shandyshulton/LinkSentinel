from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SignalsSummary(BaseModel):
    """Ringkasan sinyal teknis dari analisis berlapis."""

    registrable_domain: str
    domain_age_days: int | None = None
    is_shortener: bool = False
    resolved_url: str | None = None
    redirect_hops: int = 0
    uses_https: bool = False
    tls_issuer: str | None = None
    tls_valid: bool | None = None
    threat_intel_status: Literal[
        "clean", "threat_detected", "skipped", "unavailable"
    ] = "unavailable"
    ml_boost_applied: bool = False


class CheckRequest(BaseModel):
    """Body permintaan untuk memeriksa sebuah URL."""

    url: str = Field(..., min_length=1, max_length=2048, examples=["https://contoh.com"])


class CheckResponse(BaseModel):
    """Representasi satu hasil pemeriksaan."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    domain: str
    status: str
    risk_level: str | None
    risk_score: int | None
    reasons: list[str]
    signals_summary: SignalsSummary | None = None
    error_message: str | None
    created_at: datetime


class StatsRiskBucket(BaseModel):
    level: str
    count: int
    percentage: int


class StatsResponse(BaseModel):
    """Ringkasan untuk layar Statistik."""

    total_attempts: int
    results_available: int
    failed_count: int
    buckets: list[StatsRiskBucket]
