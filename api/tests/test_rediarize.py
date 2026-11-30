from __future__ import annotations

import sys
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main as api  # noqa: E402


def _analysis(segments):
    return {
        "cache_key": "a" * 64, "transcript": "old", "masked_text": "old",
        "entity_map": {}, "entities": [], "segments": segments,
        "duration_sec": 4.0, "timings": {}, "cached": True,
        "stt_engine": "local", "stt_model": "gigaam",
    }


def _setup(monkeypatch, tmp_path, segments):
    session = {"id": "sess", "analysis": _analysis(segments), "summaries": {"decisions": {"text": "old"}}}
    saved = {}
    monkeypatch.setattr(api, "read_sessions", lambda: [session])
    monkeypatch.setattr(api, "_find_audio", lambda key: tmp_path / "audio.wav")
    (tmp_path / "audio.wav").write_bytes(b"audio")
    monkeypatch.setattr(api.Stt, "decode", staticmethod(lambda audio: np.zeros(64000, dtype=np.int16)))
    monkeypatch.setattr(api.Stt, "decode_stereo", staticmethod(lambda audio: (np.zeros(64000, dtype=np.int16), np.ones(64000, dtype=np.int16))))
    monkeypatch.setattr(api, "write_sessions", lambda items: saved.update(session=items[0]))
    monkeypatch.setattr(api, "_spans", lambda text: [])
    monkeypatch.setattr(api, "mask", lambda text, spans: type("Masked", (), {"masked_text": "masked:" + text, "entity_map": {}, "entities": []})())
    return session, saved


def test_rediarize_mono_keeps_words_and_masks_again(monkeypatch, tmp_path):
    session, saved = _setup(monkeypatch, tmp_path, [
        {"speaker": 0, "label": "Старое имя", "start": 0, "end": 2, "text": "Иван пришёл"},
        {"speaker": 0, "label": None, "start": 2, "end": 4, "text": "завтра домой"},
    ])
    class Diarizer:
        def diarize(self, samples, speakers=None):
            assert speakers == 2
            return [SimpleNamespace(speaker=1, start=0, end=2), SimpleNamespace(speaker=0, start=2, end=4)]
    monkeypatch.setattr(api, "get_diarizer", lambda: Diarizer())
    monkeypatch.setattr(api, "get_stt", lambda: pytest.fail("STT must not run"))
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2})
    assert response.status_code == 200
    body = response.json()
    analysis = body["analysis"]
    assert body["summary_stale"] is True
    assert [word for segment in analysis["segments"] for word in segment["text"].split()] == [
        "Иван", "пришёл", "завтра", "домой",
    ]
    assert {s["speaker"] for s in analysis["segments"]} == {0, 1}
    assert all(s["label"] is None for s in analysis["segments"])
    assert analysis["masked_text"].startswith("masked:")
    assert analysis["cached"] is False
    assert analysis["cache_key"] == "a" * 64
    assert saved == {}
    assert session["analysis"]["transcript"] == "old"


def test_rediarize_stereo_preserves_mic_and_reclusters_right(monkeypatch, tmp_path):
    _session, _saved = _setup(monkeypatch, tmp_path, [
        {"speaker": 0, "label": "Вы", "start": 0, "end": 1, "text": "Привет"},
        {"speaker": 1, "label": "Собеседник 1", "start": 1, "end": 3, "text": "первый второй"},
    ])
    monkeypatch.setattr(api.Stt, "decode", staticmethod(lambda audio: pytest.fail("mono decoder used")))
    silence = np.zeros(64000, dtype=np.int16)
    monkeypatch.setattr(api.Stt, "decode_stereo", staticmethod(lambda audio: (silence, silence.copy())))
    monkeypatch.setattr(api, "get_stt", lambda: pytest.fail("STT must not run"))
    class Diarizer:
        def diarize(self, samples, speakers=None):
            return [SimpleNamespace(speaker=0, start=1, end=1.8), SimpleNamespace(speaker=1, start=1.8, end=3)]
    monkeypatch.setattr(api, "get_diarizer", lambda: Diarizer())
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2})
    assert response.status_code == 200
    segments = response.json()["analysis"]["segments"]
    assert any(s["text"] == "Привет" and s["label"] == "Вы" for s in segments)
    assert {s["speaker"] for s in segments if s["text"] != "Привет"} == {1, 2}
    assert {s["label"] for s in segments if s["text"] != "Привет"} == {"Собеседник 1", "Собеседник 2"}


def test_rediarize_missing_and_invalid(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, [])
    monkeypatch.setattr(api, "read_sessions", lambda: [])
    with TestClient(api.app) as client:
        assert client.post("/api/rediarize", json={"session_id": "missing", "speakers": 2}).status_code == 404
        assert client.post("/api/rediarize", json={"session_id": "", "speakers": 2}).status_code == 422
        assert client.post("/api/rediarize", json={"session_id": "sess", "speakers": 0}).status_code == 422
        assert client.post("/api/rediarize", json={"session_id": "sess", "speakers": 11}).status_code == 422


def test_rediarize_missing_audio(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, [])
    monkeypatch.setattr(api, "_find_audio", lambda key: None)
    with TestClient(api.app) as client:
        assert client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2}).status_code == 404


def test_rediarize_without_models_is_unavailable(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, [])
    monkeypatch.setattr(api, "get_diarizer", lambda: None)
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2})
    assert response.status_code == 503


def test_rediarize_failure_does_not_touch_history(monkeypatch, tmp_path):
    _session, saved = _setup(monkeypatch, tmp_path, [
        {"speaker": 0, "label": None, "start": 0, "end": 4, "text": "один два"},
    ])
    class BrokenDiarizer:
        def diarize(self, samples, speakers=None):
            raise RuntimeError("model failed")
    monkeypatch.setattr(api, "get_diarizer", lambda: BrokenDiarizer())
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2})
    assert response.status_code == 500
    assert saved == {}


def test_rediarize_without_summaries_is_not_stale(monkeypatch, tmp_path):
    session, saved = _setup(monkeypatch, tmp_path, [
        {"speaker": 0, "label": None, "start": 0, "end": 4, "text": "один два"},
    ])
    session["summaries"] = {}
    class Diarizer:
        def diarize(self, samples, speakers=None):
            return [SimpleNamespace(speaker=0, start=0, end=4)]
    monkeypatch.setattr(api, "get_diarizer", lambda: Diarizer())
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 1})
    assert response.status_code == 200
    assert response.json()["summary_stale"] is False
    assert saved == {}


def test_rediarize_uses_transcript_when_segments_are_missing(monkeypatch, tmp_path):
    session, _saved = _setup(monkeypatch, tmp_path, [])
    session["analysis"]["segments"] = []
    session["analysis"]["transcript"] = "один два"
    class Diarizer:
        def diarize(self, samples, speakers=None):
            return [SimpleNamespace(speaker=0, start=0, end=2), SimpleNamespace(speaker=1, start=2, end=4)]
    monkeypatch.setattr(api, "get_diarizer", lambda: Diarizer())
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2})
    assert response.status_code == 200
    assert [word for segment in response.json()["analysis"]["segments"] for word in segment["text"].split()] == [
        "один", "два",
    ]


def test_rediarize_uses_the_document_sent_by_the_browser(monkeypatch, tmp_path):
    session, saved = _setup(monkeypatch, tmp_path, [
        {"speaker": 0, "label": None, "start": 0, "end": 4, "text": "старый текст"},
    ])
    class Diarizer:
        def diarize(self, samples, speakers=None):
            return [SimpleNamespace(speaker=0, start=0, end=4)]
    monkeypatch.setattr(api, "get_diarizer", lambda: Diarizer())
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={
            "session_id": "sess",
            "speakers": 1,
            "segments": [{"speaker": 0, "label": None, "start": 0, "end": 4, "text": "новый текст"}],
            "transcript": "новый текст",
            "duration_sec": 4,
        })
    assert response.status_code == 200
    assert response.json()["analysis"]["segments"][0]["text"] == "новый текст"
    assert session["analysis"]["segments"][0]["text"] == "старый текст"
    assert saved == {}


def test_rediarize_dual_channel_survives_a_renamed_microphone(monkeypatch, tmp_path):
    session, saved = _setup(monkeypatch, tmp_path, [
        {"speaker": 0, "label": "Иван", "start": 0, "end": 1, "text": "Привет"},
        {"speaker": 1, "label": "Собеседник 1", "start": 1, "end": 3, "text": "первый второй"},
    ])
    session["analysis"]["dual_channel"] = True
    silence = np.zeros(64000, dtype=np.int16)
    monkeypatch.setattr(api.Stt, "decode_stereo", staticmethod(lambda audio: (silence, silence.copy())))
    monkeypatch.setattr(api.Stt, "decode", staticmethod(lambda audio: pytest.fail("mono decoder used")))
    class Diarizer:
        def diarize(self, samples, speakers=None):
            return [SimpleNamespace(speaker=0, start=1, end=1.8), SimpleNamespace(speaker=1, start=1.8, end=3)]
    monkeypatch.setattr(api, "get_diarizer", lambda: Diarizer())
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2})
    assert response.status_code == 200
    analysis = response.json()["analysis"]
    assert analysis["dual_channel"] is True
    assert any(s["text"] == "Привет" and s["label"] == "Иван" for s in analysis["segments"])
    assert {s["label"] for s in analysis["segments"] if s["text"] != "Привет"} == {"Собеседник 1", "Собеседник 2"}
    assert saved == {}


def test_rediarize_microphone_only_dual_channel_is_a_clear_error(monkeypatch, tmp_path):
    _session, saved = _setup(monkeypatch, tmp_path, [
        {"speaker": 0, "label": "Вы", "start": 0, "end": 4, "text": "только микрофон"},
    ])
    _session["analysis"]["dual_channel"] = True
    class Diarizer:
        def diarize(self, samples, speakers=None):
            pytest.fail("there is no remote side to diarize")
    monkeypatch.setattr(api, "get_diarizer", lambda: Diarizer())
    with TestClient(api.app) as client:
        response = client.post("/api/rediarize", json={"session_id": "sess", "speakers": 2})
    assert response.status_code == 400
    assert "нет речи собеседников" in response.json()["detail"]
    assert saved == {}

