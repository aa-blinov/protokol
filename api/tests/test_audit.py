"""The audit trail records actions, never transcript or secret content."""

from __future__ import annotations

import json
import os

from fastapi.testclient import TestClient

import audit
import main


def test_audit_keeps_scalars_and_drops_strings(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    audit.record(
        "llm.summary",
        tokens_in=123,
        tokens_out=45,
        cached=False,
        note="Иван Петров",
        api_key="sk-secret",
    )
    item = audit.read()[0]
    assert item["action"] == "llm.summary"
    assert item["tokens_in"] == 123
    assert item["tokens_out"] == 45
    assert item["cached"] is False
    assert "note" not in item
    assert "api_key" not in item
    assert "Иван Петров" not in json.dumps(item, ensure_ascii=False)
    assert "sk-secret" not in json.dumps(item)
    from assertions import assert_private

    assert_private(audit.path())


def test_audit_reads_newest_first_and_is_available_from_the_api(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    audit.record("history.saved", count=1)
    audit.record("license.activated", seats=2)
    with TestClient(main.app) as client:
        response = client.get("/api/audit")
    assert response.status_code == 200
    assert [item["action"] for item in response.json()["items"]] == [
        "license.activated",
        "history.saved",
    ]
