"""Tests for persistent meeting folders."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient

import main


def test_folders_roundtrip_and_dedupe(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    client = TestClient(main.app)

    assert client.get("/api/folders").json() == []

    put = client.put("/api/folders", json=["Работа", " ", "Работа", "Личное"])
    assert put.status_code == 200
    assert put.json()["saved"] == 2

    assert client.get("/api/folders").json() == ["Работа", "Личное"]
    stored = tmp_path / "folders.json"
    assert stored.is_file()
    from assertions import assert_private

    assert_private(stored)
