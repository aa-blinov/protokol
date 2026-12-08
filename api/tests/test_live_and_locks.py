"""Tests for /api/transcribe/live (#16), Diarizer split locks, and streaming decode (#17)."""

from __future__ import annotations

import io
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as api  # noqa: E402
from diarization import Diarizer, Turn  # noqa: E402
from stt import TARGET_SAMPLE_RATE, Stt  # noqa: E402


def _mono_wav(samples: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(TARGET_SAMPLE_RATE)
        wav.writeframes(samples.astype(np.int16).tobytes())
    return buf.getvalue()


def _stereo_wav(left: np.ndarray, right: np.ndarray) -> bytes:
    interleaved = np.empty(len(left) * 2, dtype=np.int16)
    interleaved[0::2] = left.astype(np.int16)
    interleaved[1::2] = right.astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(TARGET_SAMPLE_RATE)
        wav.writeframes(interleaved.tobytes())
    return buf.getvalue()


def test_live_transcribe_mono(monkeypatch):
    class FakeStt:
        def transcribe_samples(self, samples):
            assert len(samples) == 16000
            return "Привет, коллеги"

    # The live route asks for the on-device engine by name (remote recognition
    # deliberately does not apply to live captions), so that is what a test swaps.
    monkeypatch.setattr(api, "get_local_stt", lambda: FakeStt())
    wav_bytes = _mono_wav(np.full(16000, 1000, dtype=np.int16))

    with TestClient(api.app) as client:
        resp = client.post(
            "/api/transcribe/live",
            files={"file": ("chunk.wav", wav_bytes, "audio/wav")},
            data={"dual_channel": "false"},
        )
    assert resp.status_code == 200
    assert resp.json() == {"turns": [{"speaker": "Речь", "text": "Привет, коллеги"}]}


def test_live_transcribe_dual_channel(monkeypatch):
    class FakeStt:
        def transcribe_samples(self, samples):
            return "Мой голос" if float(np.mean(samples)) > 0 else "Голос собеседника"

    # The live route asks for the on-device engine by name (remote recognition
    # deliberately does not apply to live captions), so that is what a test swaps.
    monkeypatch.setattr(api, "get_local_stt", lambda: FakeStt())
    left = np.full(16000, 1200, dtype=np.int16)
    right = np.full(16000, -1200, dtype=np.int16)
    wav_bytes = _stereo_wav(left, right)

    with TestClient(api.app) as client:
        resp = client.post(
            "/api/transcribe/live",
            files={"file": ("chunk.wav", wav_bytes, "audio/wav")},
            data={"dual_channel": "true"},
        )
    assert resp.status_code == 200
    assert resp.json() == {
        "turns": [
            {"speaker": "Вы", "text": "Мой голос"},
            {"speaker": "Собеседник", "text": "Голос собеседника"},
        ]
    }


def test_live_transcribe_skips_silent_chunk(monkeypatch):
    called = False

    class FakeStt:
        def transcribe_samples(self, samples):
            nonlocal called
            called = True
            return ""

    # The live route asks for the on-device engine by name (remote recognition
    # deliberately does not apply to live captions), so that is what a test swaps.
    monkeypatch.setattr(api, "get_local_stt", lambda: FakeStt())
    wav_bytes = _mono_wav(np.zeros(16000, dtype=np.int16))

    with TestClient(api.app) as client:
        resp = client.post(
            "/api/transcribe/live",
            files={"file": ("chunk.wav", wav_bytes, "audio/wav")},
            data={"dual_channel": "false"},
        )
    assert resp.status_code == 200
    assert resp.json() == {"turns": []}
    assert not called


def test_dictation_stays_local_even_when_remote_recognition_is_selected(monkeypatch):
    class FakeStt:
        def transcribe(self, audio, suffix=".wav"):
            return "Локальный текст", 1.0

    monkeypatch.setattr(api, "get_local_stt", lambda: FakeStt())

    def remote_forbidden():
        raise AssertionError("dictation must not use the remote STT engine")

    monkeypatch.setattr(api, "get_stt", remote_forbidden)
    wav_bytes = _mono_wav(np.full(16000, 1000, dtype=np.int16))

    with TestClient(api.app) as client:
        response = client.post(
            "/api/dictate",
            files={"audio": ("dictation.wav", wav_bytes, "audio/wav")},
            data={"preset": "none"},
        )

    assert response.status_code == 200
    assert response.json()["text"] == "Локальный текст"


def test_diarizer_split_locks_release_before_clustering(monkeypatch):
    d = Diarizer.__new__(Diarizer)
    d._vad_lock = threading.Lock()
    d._emb_lock = threading.Lock()
    d.cluster_threshold = 0.65

    state = {"vad_held_in_emb": False, "locks_held_in_cluster": False}

    def fake_turns(samples):
        assert d._vad_lock.locked()
        return [Turn(0.0, 2.0, 0), Turn(2.5, 4.5, 1)]

    emb_calls = 0

    def fake_embed(chunk):
        nonlocal emb_calls
        emb_calls += 1
        assert d._emb_lock.locked()
        state["vad_held_in_emb"] = state["vad_held_in_emb"] or d._vad_lock.locked()
        return np.array([1.0, 0.0], dtype=np.float32) if emb_calls == 1 else np.array([0.0, 1.0], dtype=np.float32)

    import diarization as diar_mod

    orig_cluster = diar_mod.cluster_embeddings

    def spy_cluster(*args, **kwargs):
        state["locks_held_in_cluster"] = d._vad_lock.locked() or d._emb_lock.locked()
        return orig_cluster(*args, **kwargs)

    monkeypatch.setattr(d, "_turns", fake_turns)
    monkeypatch.setattr(d, "_embed", fake_embed)
    monkeypatch.setattr(diar_mod, "cluster_embeddings", spy_cluster)

    turns = d.diarize(np.zeros(16000 * 5, dtype=np.float32), speakers=2)
    assert len(turns) == 2
    assert all(isinstance(t, Turn) for t in turns)
    assert not state["vad_held_in_emb"]
    assert not state["locks_held_in_cluster"]


def test_diarizer_concurrent_calls_overlap_pipeline(monkeypatch):
    d = Diarizer.__new__(Diarizer)
    d._vad_lock = threading.Lock()
    d._emb_lock = threading.Lock()
    d.cluster_threshold = 0.65

    def fake_turns(samples):
        time.sleep(0.03)
        return [Turn(0.0, 2.0, 0), Turn(2.5, 4.5, 1)]

    def fake_embed(chunk):
        time.sleep(0.01)
        return np.array([1.0, 0.0], dtype=np.float32)

    monkeypatch.setattr(d, "_turns", fake_turns)
    monkeypatch.setattr(d, "_embed", fake_embed)

    results = []
    threads = [
        threading.Thread(target=lambda: results.append(d.diarize(np.zeros(16000 * 5, dtype=np.float32))))
        for _ in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=2.0)
    assert len(results) == 2


def test_stt_streaming_decode_matches_values():
    raw = np.linspace(-10000, 10000, 32000, dtype=np.int16)
    decoded = Stt._decode_samples(_mono_wav(raw), layout="mono")
    assert decoded.dtype == np.int16
    assert len(decoded) == len(raw)
    assert np.array_equal(decoded, raw)
