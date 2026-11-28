"""Tests for the minimal SigV4 S3 client."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import s3_store  # noqa: E402


def test_test_connection_rejects_incomplete_config():
    ok, msg = s3_store.test_connection(s3_store.S3Config("", "", "", "", ""))
    assert not ok
    assert "Заполните" in msg


def test_upload_and_probe_sign_requests(monkeypatch):
    seen = []

    def fake_request(method, url, headers=None, content=None, timeout=None):
        seen.append((method, url, headers))
        return httpx.Response(200, text="protokol-ok")

    monkeypatch.setattr(httpx, "request", fake_request)
    cfg = s3_store.S3Config(
        endpoint="https://s3.eu-central-003.backblazeb2.com",
        region="eu-central-003",
        bucket="protokol-meetings-003",
        key_id="kid",
        secret_key="sec",
    )
    ok, _ = s3_store.test_connection(cfg)
    assert ok
    assert [m for m, _, _ in seen] == ["PUT", "GET", "DELETE"]
    assert all("AWS4-HMAC-SHA256" in h["Authorization"] for _, _, h in seen)

    uri = s3_store.upload_text(cfg, "meetings/call.md", "# Привет")
    assert uri == "s3://protokol-meetings-003/meetings/call.md"
