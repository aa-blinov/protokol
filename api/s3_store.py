"""Minimal S3-compatible client over httpx + AWS SigV4 (no boto3 dependency)."""

from __future__ import annotations

import datetime
import hashlib
import hmac
from dataclasses import dataclass
from urllib.parse import quote

import httpx


@dataclass(frozen=True)
class S3Config:
    endpoint: str
    region: str
    bucket: str
    key_id: str
    secret_key: str

    @property
    def configured(self) -> bool:
        return bool(self.endpoint and self.region and self.bucket and self.key_id and self.secret_key)


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _s3_request(
    cfg: S3Config,
    method: str,
    object_key: str,
    body: bytes = b"",
    content_type: str | None = None,
) -> httpx.Response:
    base = cfg.endpoint.strip().rstrip("/")
    host = base.removeprefix("https://").removeprefix("http://")
    encoded_key = quote(object_key.lstrip("/"), safe="/-_.~")
    path = f"/{cfg.bucket}/{encoded_key}" if encoded_key else f"/{cfg.bucket}"

    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()

    headers: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers["content-type"] = content_type

    signed_headers = ";".join(sorted(headers))
    canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted(headers))
    canonical_request = f"{method}\n{path}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"

    scope = f"{date_stamp}/{cfg.region}/s3/aws4_request"
    string_to_sign = (
        f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n"
        f"{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"
    )
    k_date = _sign(("AWS4" + cfg.secret_key).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, cfg.region)
    k_service = _sign(k_region, "s3")
    k_signing = _sign(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={cfg.key_id}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return httpx.request(method, base + path, headers=headers, content=body, timeout=20.0)


def test_connection(cfg: S3Config) -> tuple[bool, str]:
    """Write, read and delete a tiny probe object to verify bucket access."""
    if not cfg.configured:
        return False, "Заполните все поля S3 (endpoint, регион, бакет, Key ID, Secret Key)."
    probe_key = "_protokol_probe.txt"
    try:
        put_r = _s3_request(cfg, "PUT", probe_key, b"protokol-ok", "text/plain; charset=utf-8")
        if put_r.status_code not in (200, 201):
            return False, f"Ошибка записи в бакет ({put_r.status_code}): {put_r.text[:200]}"
        get_r = _s3_request(cfg, "GET", probe_key)
        if get_r.status_code != 200:
            return False, f"Ошибка чтения из бакета ({get_r.status_code})"
        _s3_request(cfg, "DELETE", probe_key)
        return True, f"Подключение к бакету «{cfg.bucket}» работает."
    except httpx.HTTPError as exc:
        return False, f"Сетевая ошибка S3: {exc}"


def upload_text(cfg: S3Config, object_key: str, text: str) -> str:
    """Upload UTF-8 text to S3 and return ``s3://bucket/key``."""
    if not cfg.configured:
        raise ValueError("S3 не настроен. Укажите параметры в Настройках.")
    resp = _s3_request(cfg, "PUT", object_key, text.encode("utf-8"), "text/markdown; charset=utf-8")
    if resp.status_code not in (200, 201):
        raise ValueError(f"S3 вернул {resp.status_code}: {resp.text[:200]}")
    return f"s3://{cfg.bucket}/{object_key.lstrip('/')}"
