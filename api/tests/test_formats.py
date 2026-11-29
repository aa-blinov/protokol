"""A file the decoder refuses, answered in words that name the way out.

"Cannot decode audio: Invalid data found when processing input" is the decoder's
own sentence. It reached the interface as-is and left the person with a file they
could not open and no idea what to do next.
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


def test_formats_list_is_served_for_the_drop_zone(client):
    body = client.get("/api/formats").json()
    assert "WAV" in body["audio"] and "M4A" in body["audio"]
    assert body["note"]


def test_a_file_that_is_not_audio_is_explained(client):
    response = client.post(
        "/api/transcribe",
        files={"file": ("call.dat", b"this is not audio at all", "application/octet-stream")},
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "WAV" in detail and "m4a" in detail
    assert "Cannot decode" not in detail


def test_other_errors_keep_their_own_wording():
    """A refusal about speech, not about the file, is not rewritten."""
    assert api.readable_audio_error("В аудио не распознано речи") == "В аудио не распознано речи"
