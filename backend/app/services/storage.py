"""Klien S3-kompatibel untuk Neon Object Storage (bucket ``uploads``).

Menggunakan ``boto3`` dengan path-style addressing dan SigV4 sesuai spesifikasi
Neon Object Storage. Seluruh kredensial dibaca dari ``AWS_*`` yang di-inject
oleh ``neon deploy`` / ``neon env pull`` ke ``.env.local``.
"""

from __future__ import annotations

import json
from typing import Any

import boto3
from botocore.config import Config

from app.config import settings


def is_configured() -> bool:
    """True bila endpoint S3 dan kredensial Neon Object Storage tersedia."""
    return bool(
        settings.aws_endpoint_url_s3
        and settings.aws_access_key_id
        and settings.aws_secret_access_key
    )


def _client():
    return boto3.client(
        "s3",
        endpoint_url=settings.aws_endpoint_url_s3,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key,
        region_name=settings.aws_region or "ap-southeast-1",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def upload_json_report(
    key: str, payload: dict[str, Any], *, bucket: str | None = None
) -> dict[str, Any]:
    """Unggah laporan JSON ke Neon Object Storage dan kembalikan metadata + presigned URL."""
    target_bucket = bucket or settings.neon_storage_bucket
    body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    client = _client()
    client.put_object(
        Bucket=target_bucket,
        Key=key,
        Body=body,
        ContentType="application/json",
    )
    presigned_url = client.generate_presigned_url(
        "get_object",
        Params={"Bucket": target_bucket, "Key": key},
        ExpiresIn=3600,
    )
    return {
        "bucket": target_bucket,
        "key": key,
        "size_bytes": len(body),
        "download_url": presigned_url,
    }


def download_bytes(key: str, *, bucket: str | None = None) -> bytes:
    """Unduh isi objek dari Neon Object Storage."""
    target_bucket = bucket or settings.neon_storage_bucket
    resp = _client().get_object(Bucket=target_bucket, Key=key)
    return resp["Body"].read()


def delete_object(key: str, *, bucket: str | None = None) -> None:
    """Hapus objek dari Neon Object Storage."""
    target_bucket = bucket or settings.neon_storage_bucket
    _client().delete_object(Bucket=target_bucket, Key=key)
