"""Upload and decode ceilings must fail before a large file reaches a model."""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

import config
import main
from stt import TARGET_SAMPLE_RATE, Stt


@pytest.mark.parametrize(
    "path,field,limit_name",
    [
        ("/api/analyse", "file", "MAX_AUDIO_UPLOAD_BYTES"),
        ("/api/process", "file", "MAX_AUDIO_UPLOAD_BYTES"),
        ("/api/transcribe", "file", "MAX_AUDIO_UPLOAD_BYTES"),
        ("/api/transcribe/live", "file", "MAX_LIVE_CHUNK_BYTES"),
        ("/api/dictate", "audio", "MAX_DICTATION_UPLOAD_BYTES"),
    ],
)
def test_upload_limit_is_checked_before_the_engine(monkeypatch, path, field, limit_name):
    monkeypatch.setattr(config, limit_name, 4)

    def engine_forbidden():
        raise AssertionError("engine must not see an oversized upload")

    monkeypatch.setattr(main, "get_stt", engine_forbidden)
    monkeypatch.setattr(main, "get_local_stt", engine_forbidden)
    with TestClient(main.app) as client:
        response = client.post(path, files={field: ("too-big.wav", b"12345", "audio/wav")})

    assert response.status_code == 413


def test_read_audio_upload_with_gigabyte_limit_reads_small_files():
    """The 10 GiB default must not turn a small upload's read into a huge allocation.

    Regression: reading ``limit + 1`` bytes in one call asked the spool file
    for a 10 GiB buffer and raised MemoryError on a 3 MB upload.
    """
    import asyncio

    from fastapi import UploadFile

    data = asyncio.run(
        main._read_audio_upload(UploadFile(filename="small.wav", file=io.BytesIO(b"12345")), 10 * 1024**3)
    )
    assert data == b"12345"


def test_decode_limit_stops_a_long_recording(monkeypatch):
    monkeypatch.setattr(config, "MAX_DECODED_SECONDS", 1)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(TARGET_SAMPLE_RATE)
        wav.writeframes(np.zeros(TARGET_SAMPLE_RATE * 2, dtype=np.int16).tobytes())

    with pytest.raises(ValueError, match="longer than"):
        Stt.decode(buffer.getvalue())
