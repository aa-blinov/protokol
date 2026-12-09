"""Tests for the dictation sounds.

What the person hears twice a day: the pair chosen as a set, a file of their own
for one cue, and a file that must be a short PCM WAV or refused rather than kept
and played as silence. The shipped files are checked against the interface
folder, because a set that names a file the bundle does not carry fails as
silence and nothing else.
"""

from __future__ import annotations

import io
import struct
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assertions import assert_private

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as api  # noqa: E402
import settings  # noqa: E402
import sounds  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
PUBLIC = REPO / "web" / "public"


def wav_bytes(seconds: float = 0.2, rate: int = 8000, channels: int = 1, width: int = 2) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(width)
        handle.setframerate(rate)
        handle.writeframes(b"\x00" * int(rate * seconds) * channels * width)
    return buffer.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    monkeypatch.delenv(settings.DICTATION_SOUND_ENV, raising=False)
    with TestClient(api.app) as test_client:
        yield test_client


class TestDefaults:
    def test_the_pair_starts_as_the_first_set(self, client):
        body = client.get("/api/sounds").json()
        assert body["theme"] == "warm"
        assert body["start"]["url"] == "/sounds/record_start.wav"
        assert body["stop"]["url"] == "/sounds/record_stop.wav"
        assert body["cancel_url"] == "/sounds/record_cancel.wav"

    def test_every_set_names_files_the_bundle_carries(self, client):
        body = client.get("/api/sounds").json()
        assert len(body["sets"]) == 7
        for sound_set in body["sets"]:
            for key in ("start_url", "stop_url"):
                url = sound_set[key]
                assert url.startswith("/sounds/"), url
                assert (PUBLIC / url.lstrip("/")).is_file(), url

    def test_the_cancel_cue_ships_too(self):
        assert (PUBLIC / "sounds" / "record_cancel.wav").is_file()


class TestTheme:
    def test_choosing_a_set_sets_both_cues(self, client):
        body = client.post("/api/sounds/theme", json={"theme": "wood"}).json()
        assert body["theme"] == "wood"
        assert body["start"]["url"] == "/sounds/sets/wood-start.wav"
        assert body["stop"]["url"] == "/sounds/sets/wood-stop.wav"
        assert settings.current_dictation_sound() == "wood"

    def test_silence_turns_both_cues_off(self, client):
        body = client.post("/api/sounds/theme", json={"theme": "none"}).json()
        assert body["theme"] == "none"
        assert body["start"]["url"] == ""
        assert body["stop"]["url"] == ""
        assert settings.current_dictation_sound() == "none"

    def test_an_unknown_set_is_refused(self, client):
        assert client.post("/api/sounds/theme", json={"theme": "kazoo"}).status_code == 400

    def test_the_pair_survives_a_restart(self, client, tmp_path):
        client.post("/api/sounds/theme", json={"theme": "glass"})
        assert (tmp_path / "sounds.json").is_file()
        assert client.get("/api/sounds").json()["theme"] == "glass"

    def test_an_older_setting_is_read_as_a_set(self, client, monkeypatch):
        monkeypatch.setenv(settings.DICTATION_SOUND_ENV, "click")
        body = client.get("/api/sounds").json()
        assert body["theme"] == "tick"

    def test_an_older_soft_setting_is_the_first_set(self, client, monkeypatch):
        monkeypatch.setenv(settings.DICTATION_SOUND_ENV, "soft")
        assert client.get("/api/sounds").json()["theme"] == "warm"

    def test_a_broken_file_falls_back_rather_than_failing(self, client, tmp_path):
        (tmp_path / "sounds.json").write_text("{ not json", encoding="utf-8")
        assert client.get("/api/sounds").json()["theme"] == "warm"


class TestUpload:
    def test_a_wav_of_the_persons_own_is_kept_and_named(self, client, tmp_path):
        response = client.post(
            "/api/sounds/upload",
            files={"file": ("Мой сигнал!.wav", wav_bytes(), "audio/wav")},
        )
        assert response.status_code == 200
        added = response.json()
        assert added["name"] == "Мой сигнал"
        assert added["value"] == "custom:Мой сигнал"
        assert added["seconds"] == pytest.approx(0.2, abs=0.01)
        kept = tmp_path / "sounds" / "Мой сигнал.wav"
        assert kept.is_file()
        assert_private(kept)

    def test_a_cue_set_to_it_makes_the_pair_custom(self, client):
        added = client.post(
            "/api/sounds/upload", files={"file": ("start.wav", wav_bytes(), "audio/wav")}
        ).json()
        body = client.post("/api/sounds/cue", json={"slot": "start", "value": added["value"]}).json()
        assert body["theme"] == "custom"
        assert body["start"]["name"] == "start"
        assert body["stop"]["url"] == "/sounds/record_stop.wav"

    def test_two_files_with_one_name_do_not_overwrite_each_other(self, client):
        first = client.post("/api/sounds/upload", files={"file": ("tone.wav", wav_bytes(), "audio/wav")}).json()
        second = client.post("/api/sounds/upload", files={"file": ("tone.wav", wav_bytes(), "audio/wav")}).json()
        assert first["name"] == "tone"
        assert second["name"] == "tone 2"

    def test_a_file_that_is_not_wav_is_refused(self, client):
        response = client.post(
            "/api/sounds/upload", files={"file": ("tone.wav", b"ID3\x03\x00not-a-wav", "audio/wav")}
        )
        assert response.status_code == 400

    def test_a_sound_longer_than_the_limit_is_refused(self, client):
        response = client.post(
            "/api/sounds/upload",
            files={"file": ("long.wav", wav_bytes(seconds=sounds.MAX_SECONDS + 1), "audio/wav")},
        )
        assert response.status_code == 400
        assert "8" in response.json()["detail"]

    def test_a_file_over_four_megabytes_is_refused(self, client):
        response = client.post(
            "/api/sounds/upload",
            files={"file": ("big.wav", b"RIFF" + b"\x00" * (sounds.MAX_UPLOAD_BYTES + 8), "audio/wav")},
        )
        assert response.status_code == 400

    def test_a_compressed_wav_is_refused(self, client):
        # A float WAV is still a WAV, but the browser plays it differently from
        # what a cue needs; the format tag is what tells them apart.
        data = bytearray(wav_bytes())
        struct.pack_into("<H", data, 20, 3)  # IEEE float
        response = client.post("/api/sounds/upload", files={"file": ("float.wav", bytes(data), "audio/wav")})
        assert response.status_code == 400


class TestCues:
    def test_a_value_that_is_neither_a_set_nor_a_file_is_refused(self, client):
        response = client.post("/api/sounds/cue", json={"slot": "start", "value": "set:kazoo"})
        assert response.status_code == 400

    def test_an_unknown_slot_is_refused(self, client):
        response = client.post("/api/sounds/cue", json={"slot": "middle", "value": ""})
        assert response.status_code == 400

    def test_one_cue_can_be_silent_and_the_other_kept(self, client):
        body = client.post("/api/sounds/cue", json={"slot": "stop", "value": ""}).json()
        assert body["stop"]["url"] == ""
        assert body["start"]["url"] == "/sounds/record_start.wav"
        assert body["theme"] == "custom"


class TestCustomFile:
    def test_the_file_is_served_as_wav(self, client):
        added = client.post("/api/sounds/upload", files={"file": ("tone.wav", wav_bytes(), "audio/wav")}).json()
        response = client.get(added["url"])
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("audio/wav")
        assert len(response.content) > 44

    def test_a_missing_file_is_a_404(self, client):
        assert client.get("/api/sounds/custom/nothing").status_code == 404

    def test_removing_it_returns_the_cue_to_the_default_set(self, client):
        added = client.post("/api/sounds/upload", files={"file": ("tone.wav", wav_bytes(), "audio/wav")}).json()
        client.post("/api/sounds/cue", json={"slot": "start", "value": added["value"]})
        body = client.delete(f"/api/sounds/custom/{added['name']}").json()
        assert body["start"]["url"] == "/sounds/record_start.wav"
        assert body["custom"] == []
        assert not (client.get(added["url"]).status_code == 200)

    def test_removing_something_that_is_not_there_is_a_404(self, client):
        assert client.delete("/api/sounds/custom/nothing").status_code == 404

    def test_a_cue_that_points_at_a_deleted_file_is_not_played(self, client, tmp_path):
        added = client.post("/api/sounds/upload", files={"file": ("tone.wav", wav_bytes(), "audio/wav")}).json()
        client.post("/api/sounds/cue", json={"slot": "start", "value": added["value"]})
        (tmp_path / "sounds" / "tone.wav").unlink()
        body = client.get("/api/sounds").json()
        assert body["start"]["url"] == ""
