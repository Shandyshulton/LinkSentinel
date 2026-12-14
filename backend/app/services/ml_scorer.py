"""Skorer ML linear tanpa dependensi (Lapisan 1.5).

Membaca ``app/data/ml_weights.json`` (hasil ``evaluation/export_weights.py``)
dan menghitung probabilitas phishing dengan aritmetika murni:

    z = intercept + Σ coef_i · (x_i - mean_i) / scale_i
    p = sigmoid(z)

Hanya memakai ``json``, ``math``, dan ``pathlib``. Jika berkas bobot tidak ada,
tidak lengkap, atau korup, modul ini **gagal dengan aman**: ``available``
bernilai ``False`` dan skor ``None``, sehingga pemindaian tetap berjalan dengan
heuristik lokal saja.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.services.url_features import FEATURE_NAMES, extract_features

_WEIGHTS_PATH = Path(__file__).resolve().parent.parent / "data" / "ml_weights.json"

# Ambang "keyakinan tinggi": hanya dipakai untuk memperkuat kasus abu-abu.
HIGH_CONFIDENCE = 0.85
# Bobot risiko yang ditambahkan bila ML sangat yakin URL adalah phishing.
HIGH_CONFIDENCE_WEIGHT = 2


@dataclass(frozen=True)
class LinearModel:
    version: str
    feature_names: tuple[str, ...]
    coefficients: tuple[float, ...]
    intercept: float
    scaler_mean: tuple[float, ...]
    scaler_scale: tuple[float, ...]
    feature_reasons: dict[str, str]


@dataclass(frozen=True)
class MlScore:
    probability: float
    top_feature: str | None
    top_contribution: float
    reason: str | None


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    exp_z = math.exp(z)
    return exp_z / (1.0 + exp_z)


def _coefficient_values(payload: dict, names: tuple[str, ...]) -> tuple[float, ...]:
    """Terima koefisien sebagai list *atau* objek {nama_fitur: nilai}."""
    raw = payload["coefficients"]
    if isinstance(raw, dict):
        return tuple(float(raw[name]) for name in names)
    return tuple(float(c) for c in raw)


def _parse(payload: dict) -> LinearModel:
    """Validasi payload JSON; ``KeyError``/``TypeError`` -> fallback pemuat."""
    names = tuple(payload["feature_names"])
    coefficients = _coefficient_values(payload, names)
    mean = tuple(float(m) for m in payload["scaler_mean"])
    scale = tuple(float(s) for s in payload["scaler_scale"])

    if names != FEATURE_NAMES:
        raise ValueError("urutan fitur tidak cocok dengan ekstraktor produksi")
    if not (len(coefficients) == len(mean) == len(scale) == len(names)):
        raise ValueError("panjang koefisien/scaler tidak konsisten")
    if any(s == 0 for s in scale):
        raise ValueError("scaler_scale tidak boleh nol")

    return LinearModel(
        version=str(payload.get("version", "unknown")),
        feature_names=names,
        coefficients=coefficients,
        intercept=float(payload["intercept"]),
        scaler_mean=mean,
        scaler_scale=scale,
        feature_reasons=dict(payload.get("feature_reasons", {})),
    )


def _load_dict(payload: dict | None) -> LinearModel | None:
    if not payload:
        return None
    try:
        return _parse(payload)
    except (KeyError, TypeError, ValueError):
        return None


@lru_cache(maxsize=1)
def _load_from_disk() -> LinearModel | None:
    try:
        raw = _WEIGHTS_PATH.read_text(encoding="utf-8")
        payload = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return None
    return _load_dict(payload)


def load_model() -> LinearModel | None:
    """Model aktif, atau ``None`` bila bobot tidak tersedia/korup."""
    return _load_from_disk()


def is_available() -> bool:
    return load_model() is not None


def _contributions(model: LinearModel, features: dict[str, float]) -> list[float]:
    return [
        coef * (features[name] - mean) / scale
        for name, coef, mean, scale in zip(
            model.feature_names,
            model.coefficients,
            model.scaler_mean,
            model.scaler_scale,
        )
    ]


def score_url(url: str, model: LinearModel | None = None) -> MlScore | None:
    """Probabilitas phishing 0..1 untuk sebuah URL (``None`` bila model absen)."""
    model = model if model is not None else load_model()
    if model is None:
        return None

    features = extract_features(url)
    contributions = _contributions(model, features)
    z = model.intercept + sum(contributions)
    probability = _sigmoid(z)

    index = max(range(len(contributions)), key=lambda i: abs(contributions[i]))
    top_feature = model.feature_names[index]
    top_contribution = contributions[index]

    reason = None
    if probability >= HIGH_CONFIDENCE and top_contribution > 0:
        reason = model.feature_reasons.get(top_feature)

    return MlScore(
        probability=round(probability, 6),
        top_feature=top_feature,
        top_contribution=round(top_contribution, 6),
        reason=reason,
    )


def reset_cache() -> None:
    """Ulangi pembacaan berkas (dipakai test)."""
    _load_from_disk.cache_clear()


__all__ = [
    "HIGH_CONFIDENCE",
    "HIGH_CONFIDENCE_WEIGHT",
    "LinearModel",
    "MlScore",
    "is_available",
    "load_model",
    "reset_cache",
    "score_url",
]
