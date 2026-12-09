"""Tests for local audio storage, serving, and cleanup."""

from __future__ import annotations

import io
import os
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

import main


def test_real_wav_compresses_to_lossless_flac(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.arange(16000 * 2, dtype=np.int16).tobytes())
    wav_bytes = buf.getvalue()

    key = "c" * 32
    main._save_audio(key, ".wav", wav_bytes)
    saved = tmp_path / "audio" / f"{key}.flac"
    assert saved.is_file()
    assert saved.stat().st_size < len(wav_bytes)

    client = TestClient(main.app)
    resp = client.get(f"/api/audio/{key}")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(("audio/flac", "audio/x-flac"))
    assert resp.content == saved.read_bytes()


def test_save_and_serve_audio(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    key = "a" * 32
    payload = b"RIFF\x24\x00\x00\x00WAVEfmt "

    main._save_audio(key, ".wav", payload)
    saved = tmp_path / "audio" / f"{key}.wav"
    assert saved.is_file()
    assert saved.read_bytes() == payload
    from assertions import assert_private

    assert_private(saved)

    client = TestClient(main.app)
    resp = client.get(f"/api/audio/{key}")
    assert resp.status_code == 200
    assert resp.content == payload


def test_audio_invalid_or_missing_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    client = TestClient(main.app)

    bad = client.get("/api/audio/not-a-hex-key!")
    assert bad.status_code == 400

    missing = client.get(f"/api/audio/{'b' * 32}")
    assert missing.status_code == 404


def test_write_sessions_purges_unreferenced_audio(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    keep_key = "1" * 32
    drop_key = "2" * 32
    main._save_audio(keep_key, ".wav", b"keep")
    main._save_audio(drop_key, ".webm", b"drop")

    client = TestClient(main.app)
    resp = client.put(
        "/api/sessions",
        json=[
            {
                "id": "s1",
                "name": "keep.wav",
                "createdAt": "2026-11-28T10:00:00Z",
                "analysis": {"cache_key": keep_key},
                "summaries": {},
            }
        ],
    )
    assert resp.status_code == 200
    assert (tmp_path / "audio" / f"{keep_key}.wav").is_file()
    assert not (tmp_path / "audio" / f"{drop_key}.webm").exists()


def test_failed_analysis_does_not_save_raw_audio(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    monkeypatch.setattr(main.Stt, "decode", staticmethod(lambda audio: np.zeros(16000, dtype=np.int16)))
    monkeypatch.setattr(main, "get_diarizer", lambda: None)

    def fail_stt():
        raise RuntimeError("STT failed")

    monkeypatch.setattr(main, "get_stt", fail_stt)

    with pytest.raises(RuntimeError, match="STT failed"):
        list(main._analyse(b"not-a-real-recording", ".wav", diarize=False))

    assert not (tmp_path / "audio").exists() or not list((tmp_path / "audio").iterdir())


def test_health_purges_only_old_orphan_audio(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(main.settings, "settings_path", lambda: tmp_path / "settings.env")
    keep_key, old_key, fresh_key = "1" * 32, "2" * 32, "3" * 32
    client = TestClient(main.app)
    response = client.put(
        "/api/sessions",
        json=[{
            "id": "s1",
            "name": "keep.wav",
            "createdAt": "2026-11-28T10:00:00Z",
            "analysis": {"cache_key": keep_key},
            "summaries": {},
        }],
    )
    assert response.status_code == 200
    for key in (keep_key, old_key, fresh_key):
        main._save_audio(key, ".webm", key.encode())
    old = tmp_path / "audio" / f"{old_key}.webm"
    os.utime(old, (time.time() - 7200, time.time() - 7200))

    assert client.get("/api/health").status_code == 200

    assert (tmp_path / "audio" / f"{keep_key}.webm").is_file()
    assert (tmp_path / "audio" / f"{fresh_key}.webm").is_file()
    assert not old.exists()
