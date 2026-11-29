"""Tests for dual-channel (mic + system audio) transcription and dialogue building."""

from __future__ import annotations

import io
import sys
import wave
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as api  # noqa: E402
from dialogue import Word, build_dialogue, speaker_line_prefix, words_to_turns  # noqa: E402
from stt import TARGET_SAMPLE_RATE, Stt  # noqa: E402


def _stereo_wav(left: np.ndarray, right: np.ndarray) -> bytes:
    interleaved = np.empty(len(left) * 2, dtype=np.int16)
    interleaved[0::2] = left
    interleaved[1::2] = right
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(TARGET_SAMPLE_RATE)
        wav.writeframes(interleaved.tobytes())
    return buf.getvalue()


def test_decode_stereo_preserves_separate_channels():
    left = np.full(1600, 1200, dtype=np.int16)
    right = np.full(1600, -2400, dtype=np.int16)
    decoded_left, decoded_right = Stt.decode_stereo(_stereo_wav(left, right))
    assert len(decoded_left) == len(decoded_right) == 1600
    assert int(np.mean(decoded_left)) > 1000
    assert int(np.mean(decoded_right)) < -2000


def test_words_to_turns_splits_on_pause():
    words = [
        Word("Привет", 0.1, 0.5),
        Word("как", 0.6, 0.8),
        Word("дела", 0.9, 1.2),
        Word("Хорошо", 3.0, 3.5),
    ]
    turns = words_to_turns(words, speaker=0, pause_sec=1.2)
    assert turns == [
        (0, 0.1, 1.2, "Привет как дела"),
        (0, 3.0, 3.5, "Хорошо"),
    ]


def test_build_dialogue_uses_custom_labels():
    text, offsets = build_dialogue(
        [(0, 1.0, "Алло"), (1, 4.0, "Добрый день")],
        labels=["Вы", "Собеседник"],
    )
    assert text == "Вы [0:01]: Алло\nСобеседник [0:04]: Добрый день"
    assert text[offsets[0] : offsets[0] + 4] == "Алло"
    assert text[offsets[1] : offsets[1] + 11] == "Добрый день"
    assert speaker_line_prefix(0, 1.0) == "Спикер 1 [0:01]: "


def test_analyse_dual_channel_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))

    class FakeStt:
        def word_chunks(self, samples):
            return [samples]

        def words_in_chunk(self, chunk, offset):
            if np.mean(chunk) > 0:
                return [Word("Привет", 0.2, 0.6)]
            return [Word("Здравствуйте", 1.5, 2.1)]

    class FakeNer:
        def predict(self, text):
            return []

    monkeypatch.setattr(api, "get_stt", lambda: FakeStt())
    monkeypatch.setattr(api, "get_ner", lambda: FakeNer())

    left = np.full(16000, 500, dtype=np.int16)
    right = np.full(16000, -500, dtype=np.int16)
    wav_bytes = _stereo_wav(left, right)

    with TestClient(api.app) as client:
        resp = client.post(
            "/api/analyse",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
            data={"dual_channel": "true"},
        )
    assert resp.status_code == 200
    lines = [line for line in resp.text.splitlines() if line.strip()]
    import json

    result = json.loads(lines[-1])["result"]
    assert result["transcript"] == "Вы [0:00]: Привет\nСобеседник [0:01]: Здравствуйте"
    assert [seg["label"] for seg in result["segments"]] == ["Вы", "Собеседник"]


def test_analyse_dual_channel_diarizes_multiple_remote_speakers(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))

    class FakeStt:
        def word_chunks(self, samples):
            return [samples]

        def words_in_chunk(self, chunk, offset):
            if np.mean(chunk) > 0:
                return [Word("Алло", 0.1, 0.4)]
            return [Word("Первый", 1.0, 1.4), Word("Второй", 2.0, 2.4)]

    class FakeTurn:
        def __init__(self, speaker, start, end):
            self.speaker = speaker
            self.start = start
            self.end = end

    class FakeDiarizer:
        def diarize(self, samples, speakers=None):
            return [FakeTurn(0, 0.9, 1.5), FakeTurn(1, 1.9, 2.5)]

    class FakeNer:
        def predict(self, text):
            return []

    monkeypatch.setattr(api, "get_stt", lambda: FakeStt())
    monkeypatch.setattr(api, "get_diarizer", lambda: FakeDiarizer())
    monkeypatch.setattr(api, "get_ner", lambda: FakeNer())

    left = np.full(48000, 500, dtype=np.int16)
    right = np.full(48000, -500, dtype=np.int16)
    wav_bytes = _stereo_wav(left, right)

    with TestClient(api.app) as client:
        resp = client.post(
            "/api/analyse",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
            data={"dual_channel": "true", "diarize": "true"},
        )
    assert resp.status_code == 200
    import json

    result = json.loads([line for line in resp.text.splitlines() if line.strip()][-1])["result"]
    assert [seg["label"] for seg in result["segments"]] == ["Вы", "Собеседник 1", "Собеседник 2"]


def test_analyse_dual_channel_survives_diarizer_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))

    class FakeStt:
        def word_chunks(self, samples):
            return [samples]

        def words_in_chunk(self, chunk, offset):
            if np.mean(chunk) > 0:
                return [Word("Алло", 0.1, 0.4)]
            return [Word("Слышу", 1.0, 1.4)]

    class BrokenDiarizer:
        def diarize(self, samples, speakers=None):
            raise RuntimeError("ONNX error")

    class FakeNer:
        def predict(self, text):
            return []

    monkeypatch.setattr(api, "get_stt", lambda: FakeStt())
    monkeypatch.setattr(api, "get_diarizer", lambda: BrokenDiarizer())
    monkeypatch.setattr(api, "get_ner", lambda: FakeNer())

    left = np.full(48000, 500, dtype=np.int16)
    right = np.full(48000, -500, dtype=np.int16)
    wav_bytes = _stereo_wav(left, right)

    with TestClient(api.app) as client:
        resp = client.post(
            "/api/analyse",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
            data={"dual_channel": "true", "diarize": "true"},
        )
    assert resp.status_code == 200
    import json

    result = json.loads([line for line in resp.text.splitlines() if line.strip()][-1])["result"]
    assert [seg["label"] for seg in result["segments"]] == ["Вы", "Собеседник"]
