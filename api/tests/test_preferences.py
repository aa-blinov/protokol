"""The interface scale, the dictation limit, and the two live answers.

Each of these exists because the interface used to learn the fact too late: the
scale was not kept at all, a forgotten dictation recorded until the key came up,
and a mistyped address surfaced only after a whole transcription had run.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as api  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    return TestClient(api.app)


def test_interface_defaults_to_english(client):
    assert client.get("/api/settings").json()["ui_language"] == "en"


def test_russian_remains_an_explicit_choice(client):
    saved = client.post("/api/settings", json={"ui_language": "ru"}).json()
    assert saved["settings"]["ui_language"] == "ru"
    assert client.get("/api/settings").json()["ui_language"] == "ru"


def test_text_scale_round_trips(client):
    assert client.get("/api/settings").json()["text_scale"] == 1.0
    saved = client.post("/api/settings", json={"text_scale": 1.3}).json()
    assert saved["settings"]["text_scale"] == 1.3
    assert client.get("/api/settings").json()["text_scale"] == 1.3


def test_text_scale_is_clamped_not_rejected(client):
    """A value out of range is a slider overshoot, not a reason to lose the save."""
    assert client.post("/api/settings", json={"text_scale": 1.75}).json()["settings"]["text_scale"] == 1.75
    assert client.post("/api/settings", json={"text_scale": 2.5}).status_code == 422


def test_text_scale_keeps_other_fields(client):
    client.post("/api/settings", json={"dictation_hotkey": "RightOption"})
    client.post("/api/settings", json={"text_scale": 1.15})
    state = client.get("/api/settings").json()
    assert state["dictation_hotkey"] == "RightOption"
    assert state["text_scale"] == 1.15


def test_dictation_limit_defaults_to_five_minutes(client):
    assert client.get("/api/settings").json()["dictation_max_seconds"] == 300


def test_dictation_limit_zero_means_no_limit(client):
    assert client.post("/api/settings", json={"dictation_max_seconds": 0}).json()["settings"]["dictation_max_seconds"] == 0


def test_dictation_limit_survives_an_empty_update(client):
    client.post("/api/settings", json={"dictation_max_seconds": 90})
    client.post("/api/settings", json={})
    assert client.get("/api/settings").json()["dictation_max_seconds"] == 90


def test_local_address_is_recognised(client):
    body = client.get(
        "/api/llm/privacy",
        params={"url": "http://127.0.0.1:11434/v1"},
        headers={"X-UI-Language": "ru"},
    ).json()
    assert body["local"] is True and body["valid"] is True
    assert "не уходит" in body["message"]


def test_lookalike_host_is_not_local(client):
    """`localhost.example.com` contains `//localhost` and is not on this machine."""
    body = client.get("/api/llm/privacy", params={"url": "https://localhost.example.com/v1"}).json()
    assert body["local"] is False and body["valid"] is True


def test_address_without_a_host_is_refused(client):
    body = client.get("/api/llm/privacy", params={"url": "https://"}).json()
    assert body["valid"] is False


def test_resources_report_this_machine(client):
    body = client.get("/api/diagnostics/resources").json()
    assert body["cores"] >= 1
    assert 0 <= body["busy_percent"] <= 100
    assert body["rss_mb"] > 0


def test_the_version_reported_without_a_shell_matches_the_packages():
    """The bundle sets it; a checkout and the Docker images read it. It must not lag."""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for package in ("web/package.json", "desktop/package.json"):
        version = json.loads((root / package).read_text(encoding="utf-8"))["version"]
        assert version == api.APP_VERSION_FALLBACK, package
