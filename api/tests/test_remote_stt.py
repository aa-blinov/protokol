"""Remote recognition: the request it makes, and what it reads out of the answer.

Nothing here reaches the network: httpx is replaced by a scripted fake, so the
tests describe the shape of an OpenAI-compatible transcription API and the failure
modes a person will actually meet -- a wrong key, a service that does not know
`verbose_json`, a 500 worth retrying and a timeout that is not.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analysis_cache  # noqa: E402
import remote_stt  # noqa: E402
import settings  # noqa: E402


class FakeResponse:
    def __init__(self, status: int = 200, body: dict | list | None = None, text: str = ""):
        self.status_code = status
        self._body = body if body is not None else {}
        self.text = text or str(self._body)

    def json(self):
        return self._body


def silent(seconds: float = 2.0) -> np.ndarray:
    return np.zeros(int(remote_stt.TARGET_SAMPLE_RATE * seconds), dtype=np.int16)


def words_body(*words: tuple[str, float, float]) -> dict:
    return {
        "text": " ".join(w[0] for w in words),
        "words": [{"word": w[0], "start": w[1], "end": w[2]} for w in words],
    }


_STT_KEYS = (
    settings.STT_ENGINE_ENV,
    settings.STT_REMOTE_URL_ENV,
    settings.STT_REMOTE_KEY_ENV,
    settings.STT_REMOTE_MODEL_ENV,
    settings.STT_REMOTE_LANGUAGE_ENV,
)


@pytest.fixture(autouse=True)
def restore_recognition_env(monkeypatch):
    """Saving writes into os.environ, which outlives a test.

    Without this, the test that switches recognition to `remote` leaves the whole
    run switched over, and every later test that transcribes silently answers
    through a client nobody asked for.
    """
    for name in _STT_KEYS:
        monkeypatch.setenv(name, os.environ.get(name, ""))
    yield


@pytest.fixture
def client() -> remote_stt.RemoteStt:
    return remote_stt.RemoteStt(api_key="sk-test", base_url="https://stt.example/v1", model="whisper-1")


def script_get(monkeypatch, *responses) -> list[dict]:
    """Replace httpx.get, for the catalogue call the «Проверить» button makes."""
    queue = list(responses)
    calls: list[dict] = []

    def fake_get(url, headers=None, timeout=None, **rest):
        calls.append({"url": url, "headers": headers or {}})
        if not queue:
            raise AssertionError("лишний запрос к каталогу сервиса")
        return queue.pop(0)

    monkeypatch.setattr(httpx, "get", fake_get)
    return calls


def script(monkeypatch, *responses) -> list[dict]:
    """Replace httpx.post: hand back the queued responses, record every call."""
    queue = list(responses)
    calls: list[dict] = []

    def fake_post(url, headers=None, files=None, data=None, timeout=None, **rest):
        calls.append(
            {
                "url": url,
                "headers": headers or {},
                "data": data or {},
                "files": files or {},
                "content": rest.get("content"),
            }
        )
        answer = queue.pop(0) if queue else FakeResponse(500, text="no more responses")
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(remote_stt.httpx, "post", fake_post)
    return calls


def test_words_come_back_with_their_time_moved_into_the_recording(client, monkeypatch):
    script(monkeypatch, FakeResponse(200, words_body(("привет", 0.4, 0.9), ("мир", 1.0, 1.4))))

    words = client.words_in_chunk(silent(), offset=30.0)

    assert [(w.text, round(w.start, 2)) for w in words] == [("привет", 30.4), ("мир", 31.0)]


def test_the_request_asks_for_word_timings(client, monkeypatch):
    calls = script(monkeypatch, FakeResponse(200, words_body(("раз", 0.1, 0.2))))

    client.words_in_chunk(silent(), offset=0.0)

    data = calls[0]["data"]
    assert calls[0]["url"] == "https://stt.example/v1/audio/transcriptions"
    assert calls[0]["headers"]["Authorization"] == "Bearer sk-test"
    assert data["model"] == "whisper-1"
    assert data["response_format"] == "verbose_json"
    assert data["timestamp_granularities[]"] == "word"
    # Named, not autodetected: the recordings of this product are Russian.
    assert data["language"] == "ru"
    assert calls[0]["files"]["file"][0] == "chunk.wav"


def test_segments_are_spread_inside_their_own_span(client, monkeypatch):
    body = {
        "text": "два слова",
        "segments": [{"text": "два слова", "start": 10.0, "end": 12.0}],
    }
    script(monkeypatch, FakeResponse(200, body))

    words = client.words_in_chunk(silent(4.0), offset=0.0)

    assert [w.text for w in words] == ["два", "слова"]
    assert 10.0 <= words[0].start <= 11.0 <= words[1].start <= 12.0


def test_a_service_without_timings_gives_no_words_but_keeps_the_text(client, monkeypatch):
    """No timings means no speaker attribution -- the caller falls back honestly."""
    script(monkeypatch, FakeResponse(200, {"text": "просто текст"}))

    assert client.words_in_chunk(silent(), offset=0.0) == []
    script(monkeypatch, FakeResponse(200, {"text": "просто текст"}))
    assert client.transcribe_samples(silent()) == "просто текст"


def test_a_service_that_refuses_the_timing_fields_still_gives_the_text(client, monkeypatch):
    # Mistral answers 422 to `response_format`, which is not in its schema at all:
    # the timing request is dropped and the upload repeated, so the recording is
    # transcribed with one voice instead of failing.
    calls = script(
        monkeypatch,
        FakeResponse(422, text='{"detail":"extra fields not permitted: response_format"}'),
        FakeResponse(200, {"text": "текст"}),
    )

    assert client.transcribe_samples(silent()) == "текст"
    assert calls[0]["data"]["response_format"] == "verbose_json"
    assert calls[0]["data"]["timestamp_granularities[]"] == "word"
    assert calls[1]["data"] == {"model": "whisper-1", "language": "ru"}


def test_a_bad_key_says_so(client, monkeypatch):
    script(monkeypatch, FakeResponse(401, text='{"error":"invalid api key"}'))

    with pytest.raises(remote_stt.RemoteSttError) as caught:
        client.transcribe_samples(silent())

    assert "не принял ключ" in str(caught.value)
    assert "401" in str(caught.value)


def test_server_errors_are_retried(client, monkeypatch):
    calls = script(
        monkeypatch,
        FakeResponse(503, text="later"),
        FakeResponse(200, words_body(("успех", 0.1, 0.5))),
    )
    monkeypatch.setattr(remote_stt, "RETRY_DELAYS", (0.0,))

    assert client.transcribe_samples(silent()) == "успех"
    assert len(calls) == 2


def test_a_timeout_is_not_retried(client, monkeypatch):
    calls = script(monkeypatch, httpx.TimeoutException("timed out"))

    with pytest.raises(remote_stt.RemoteSttError) as caught:
        client.transcribe_samples(silent())

    assert len(calls) == 1
    assert "мог быть принят и оплачен" in str(caught.value)


def test_long_audio_is_uploaded_in_pieces(client, monkeypatch):
    calls = script(monkeypatch, *[FakeResponse(200, {"text": "кусок"}) for _ in range(12)])
    client.chunk_seconds = 2.0

    text = client.transcribe_samples(silent(5.0))

    # The cut lands on the quietest frame, so the count is not exactly the ceiling:
    # what matters is that nothing is uploaded above the limit and nothing is lost.
    assert len(calls) >= 3
    assert text == " ".join(["кусок"] * len(calls))
    for call in calls:
        assert len(call["files"]["file"][1]) <= 2.0 * remote_stt.TARGET_SAMPLE_RATE * 2 + 44 + 8


def test_a_client_without_a_key_refuses_a_remote_address():
    with pytest.raises(ValueError):
        remote_stt.RemoteStt(api_key="", base_url="https://stt.example/v1", model="whisper-1")


def test_a_local_server_needs_no_key():
    client = remote_stt.RemoteStt(api_key="", base_url="http://127.0.0.1:8080/v1", model="whisper-1")
    assert client._headers() == {}


def test_the_engine_is_stored_and_an_unknown_one_means_local(monkeypatch):
    monkeypatch.delenv(settings.STT_ENGINE_ENV, raising=False)
    assert settings.current_stt_engine() == "local"

    settings.save_stt_engine("remote")
    assert settings.current_stt_engine() == "remote"

    settings.save_stt_engine("banana")
    assert settings.current_stt_engine() == "local"


def test_the_remote_key_is_kept_when_only_the_model_changes(monkeypatch):
    monkeypatch.delenv(settings.STT_REMOTE_KEY_ENV, raising=False)
    monkeypatch.delenv(settings.STT_REMOTE_URL_ENV, raising=False)
    monkeypatch.delenv(settings.STT_REMOTE_MODEL_ENV, raising=False)

    settings.save_stt_remote("https://stt.example/v1", "sk-secret-123456", "whisper-1")
    settings.save_stt_remote("", "", "whisper-large-v3")

    assert settings.current_stt_remote_key() == "sk-secret-123456"
    assert settings.current_stt_remote_model() == "whisper-large-v3"
    assert settings.current_stt_remote_url() == "https://stt.example/v1"


def test_the_key_hint_shows_ends_only(monkeypatch):
    monkeypatch.setenv(settings.STT_REMOTE_KEY_ENV, "sk-abcdefghijklmnop")
    assert settings.stt_remote_key_hint() == "sk-a…mnop"


def test_the_cache_key_separates_the_two_engines():
    audio = b"RIFF-not-really-audio"
    local = analysis_cache.key_for(audio, ".wav", engine="local", engine_model="stt")
    remote = analysis_cache.key_for(audio, ".wav", engine="remote", engine_model="whisper-1")

    assert local != remote
    # The same engine and model twice is the same entry, or every second analysis
    # would miss the cache.
    assert local == analysis_cache.key_for(audio, ".wav", engine="local", engine_model="stt")


def test_a_file_is_recognised_by_the_service_when_that_is_chosen(tmp_path, monkeypatch):
    """The whole way through the endpoint: settings -> engine -> upload -> payload."""
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    monkeypatch.setenv(settings.STT_ENGINE_ENV, "remote")
    monkeypatch.setenv(settings.STT_REMOTE_URL_ENV, "https://stt.example/v1")
    monkeypatch.setenv(settings.STT_REMOTE_MODEL_ENV, "whisper-1")
    monkeypatch.setenv(settings.STT_REMOTE_KEY_ENV, "sk-test")

    import io
    import json
    import wave

    import main as api

    class FakeNer:
        def predict(self, text):
            return []

    calls = script(
        monkeypatch,
        FakeResponse(200, words_body(("Привет", 0.2, 0.6), ("как", 0.7, 0.9), ("дела", 1.0, 1.3))),
    )
    monkeypatch.setattr(api, "get_ner", lambda: FakeNer())
    api._reset_stt()

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(remote_stt.TARGET_SAMPLE_RATE)
        wav.writeframes(np.full(remote_stt.TARGET_SAMPLE_RATE * 2, 900, dtype=np.int16).tobytes())

    from fastapi.testclient import TestClient

    with TestClient(api.app) as client:
        resp = client.post(
            "/api/analyse",
            files={"file": ("call.wav", buffer.getvalue(), "audio/wav")},
            data={"diarize": "false"},
        )

    assert resp.status_code == 200
    lines = [line for line in resp.text.splitlines() if line.strip()]
    result = json.loads(lines[-1])["result"]
    assert result["transcript"] == "Привет как дела"
    assert result["stt_engine"] == "remote"
    assert result["stt_model"] == "whisper-1"
    assert calls and calls[0]["url"] == "https://stt.example/v1/audio/transcriptions"


def test_the_policy_file_can_forbid_remote_recognition(tmp_path):
    import json

    import policy

    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"allow_remote_stt": False}), encoding="utf-8")

    assert policy.load(path).allow_remote_stt is False
    # A file that says nothing leaves the choice to the person.
    path.write_text(json.dumps({}), encoding="utf-8")
    assert policy.load(path).allow_remote_stt is True


def test_the_policy_beats_the_setting(monkeypatch):
    """An organisation that forbids it must not be overruled by a leftover file."""
    import dataclasses

    import main as api

    monkeypatch.setenv(settings.STT_ENGINE_ENV, "remote")
    monkeypatch.setattr(api.config, "POLICY", dataclasses.replace(api.config.POLICY, allow_remote_stt=False))

    assert settings.current_stt_engine() == "remote"
    assert api.stt_engine() == "local"


# --- Deepgram: raw audio body, settings in the query string, words two levels deep

DEEPGRAM_BODY = {
    "metadata": {"duration": 25.93, "channels": 1},
    "results": {
        "channels": [
            {
                "alternatives": [
                    {
                        "transcript": "Yeah. As much as.",
                        "words": [
                            {"word": "yeah", "punctuated_word": "Yeah.", "start": 0.08, "end": 0.32},
                            {"word": "as", "punctuated_word": "As", "start": 0.4, "end": 0.56},
                            {"word": "much", "punctuated_word": "much", "start": 0.6, "end": 0.88},
                        ],
                    }
                ]
            }
        ]
    },
}


def deepgram() -> remote_stt.RemoteStt:
    return remote_stt.RemoteStt(
        api_key="dg-key", base_url="https://api.deepgram.com/v1", model="nova-3", provider="deepgram"
    )


def test_deepgram_puts_the_audio_in_the_body_and_settings_in_the_query(monkeypatch):
    calls = script(monkeypatch, FakeResponse(200, DEEPGRAM_BODY))

    deepgram().words_in_chunk(silent(), offset=0.0)

    call = calls[0]
    assert call["url"].startswith("https://api.deepgram.com/v1/listen?")
    assert "smart_format=true" in call["url"] and "punctuate=true" in call["url"]
    assert call["headers"]["Authorization"] == "Token dg-key"
    assert call["headers"]["Content-Type"] == "audio/wav"
    # The audio itself is the request body, not a form part.
    assert isinstance(call["content"], bytes) and call["content"].startswith(b"RIFF")
    # With the audio as the body, the model and the language ride in the query.
    assert "model=nova-3" in call["url"]
    assert "language=ru" in call["url"]
    assert call["data"] == {}


def test_deepgram_words_keep_their_punctuation_and_times(monkeypatch):
    script(monkeypatch, FakeResponse(200, DEEPGRAM_BODY))

    words = deepgram().words_in_chunk(silent(), offset=60.0)

    assert [word.text for word in words] == ["Yeah.", "As", "much"]
    assert [round(word.start, 2) for word in words] == [60.08, 60.4, 60.6]


# --- ElevenLabs Scribe: multipart, its own header, flat words with `text`

ELEVEN_BODY = {
    "language_code": "ru",
    "language_probability": 0.98,
    "text": "Привет мир",
    "words": [
        {"text": "Привет", "start": 0.0, "end": 0.5, "type": "word", "speaker_id": "speaker_1"},
        {"text": "мир", "start": 0.6, "end": 0.9, "type": "word", "speaker_id": "speaker_1"},
    ],
}


def eleven() -> remote_stt.RemoteStt:
    return remote_stt.RemoteStt(
        api_key="el-key",
        base_url="https://api.elevenlabs.io/v1",
        model="scribe_v2",
        provider="elevenlabs",
    )


def test_elevenlabs_asks_for_word_timings_with_its_own_names(monkeypatch):
    calls = script(monkeypatch, FakeResponse(200, ELEVEN_BODY))

    eleven().words_in_chunk(silent(), offset=0.0)

    call = calls[0]
    assert call["url"] == "https://api.elevenlabs.io/v1/speech-to-text"
    assert call["headers"]["xi-api-key"] == "el-key"
    assert call["data"]["model_id"] == "scribe_v2"
    assert call["data"]["language_code"] == "ru"
    assert call["data"]["timestamps_granularity"] == "word"
    assert call["files"]["file"][0] == "chunk.wav"


def test_elevenlabs_words_are_read_from_the_flat_list(monkeypatch):
    script(monkeypatch, FakeResponse(200, ELEVEN_BODY))

    words = eleven().words_in_chunk(silent(), offset=2.0)

    assert [word.text for word in words] == ["Привет", "мир"]
    assert [round(word.start, 2) for word in words] == [2.0, 2.6]


def test_an_unknown_provider_is_refused():
    with pytest.raises(ValueError):
        remote_stt.RemoteStt(api_key="k", base_url="https://x/v1", model="m", provider="siri")


def test_the_provider_is_stored_and_an_unknown_one_means_openai(monkeypatch):
    monkeypatch.delenv(settings.STT_REMOTE_PROVIDER_ENV, raising=False)
    assert settings.current_stt_remote_provider() == "openai"

    settings.save_stt_remote_provider("deepgram")
    assert settings.current_stt_remote_provider() == "deepgram"

    settings.save_stt_remote_provider("siri")
    assert settings.current_stt_remote_provider() == "openai"


def test_the_text_of_a_deepgram_answer_is_read_from_the_alternative(monkeypatch):
    script(monkeypatch, FakeResponse(200, DEEPGRAM_BODY))

    # The transcript is not at the top of a Deepgram body, and a reader that only
    # looks there reports a silent recording.
    text = deepgram().transcribe_samples(silent())

    assert text == "Yeah. As much as."


def test_a_body_with_only_words_still_yields_text():
    assert remote_stt._text_from_body({"words": [{"word": "Привет"}, {"word": "мир"}]}) == "Привет мир"


def test_a_bare_array_catalogue_is_read(monkeypatch):
    # ElevenLabs answers `/models` with a plain array; OpenAI wraps it in `data`.
    calls = script_get(monkeypatch, FakeResponse(200, [{"model_id": "ignored", "id": "scribe_v3"}]))
    assert eleven().models() == ["scribe_v3"]
    assert calls[0]["url"] == "https://api.elevenlabs.io/v1/models"
    assert calls[0]["headers"] == {"xi-api-key": "el-key"}

    script_get(monkeypatch, FakeResponse(200, {"data": [{"id": "whisper-1"}, {"id": "gpt-4o-transcribe"}]}))
    assert remote_stt.RemoteStt(api_key="k", base_url="https://api.openai.com/v1", model="whisper-1").models() == [
        "whisper-1",
        "gpt-4o-transcribe",
    ]


def test_a_project_list_proves_the_key_without_naming_models(monkeypatch):
    # Deepgram has no transcription model catalogue; `/projects` is the call that
    # says whether the key works, and its ids are not models, so none are returned.
    calls = script_get(monkeypatch, FakeResponse(200, {"projects": [{"project_id": "abc-123", "name": "default"}]}))
    assert deepgram().models() == []
    assert calls[0]["url"] == "https://api.deepgram.com/v1/projects"
    assert calls[0]["headers"] == {"Authorization": "Token dg-key"}
