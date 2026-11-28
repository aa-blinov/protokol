"""Tests for mask_pii toggle and extended summarization presets."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import main


def test_settings_expose_presets_and_mask_pii_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    monkeypatch.delenv("MASK_PII", raising=False)

    client = TestClient(main.app)
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data["mask_pii"] is True
    keys = {p["key"] for p in data["presets"]}
    assert {"decisions", "summary", "agreements", "protocol", "followup", "interview"} <= keys


def test_mask_pii_toggle_disables_and_enables_masking(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    monkeypatch.setenv("MASK_PII", "1")

    client = TestClient(main.app)
    off = client.post("/api/settings", json={"mask_pii": False})
    assert off.status_code == 200
    assert off.json()["settings"]["mask_pii"] is False

    sample = "Позвоните Ивану на +7 999 123-45-67"
    unmasked = client.post("/api/mask", json={"text": sample})
    assert unmasked.status_code == 200
    assert unmasked.json()["masked_text"] == sample
    assert unmasked.json()["entity_map"] == {}

    on = client.post("/api/settings", json={"mask_pii": True})
    assert on.status_code == 200
    assert on.json()["settings"]["mask_pii"] is True


def test_theme_and_settings_persist_together(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    monkeypatch.setenv("UI_THEME", "light")
    monkeypatch.setenv("MASK_PII", "1")
    monkeypatch.setenv("RETENTION_DAYS", "0")
    monkeypatch.setenv("LLM_PRESET", "decisions")

    client = TestClient(main.app)
    r1 = client.post("/api/settings", json={"preset": "protocol", "retention_days": 90, "mask_pii": False})
    assert r1.status_code == 200
    r2 = client.post("/api/settings", json={"theme": "dark"})
    assert r2.status_code == 200

    # Simulate fresh read from settings.env
    saved = client.get("/api/settings").json()
    assert saved["theme"] == "dark"
    assert saved["preset"] == "protocol"
    assert saved["retention_days"] == 90
    assert saved["mask_pii"] is False
