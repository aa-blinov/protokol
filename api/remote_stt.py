"""Speech to text through a remote OpenAI-compatible ``/audio/transcriptions``.

This is the one place in the product where the recording itself leaves the
machine. Everything else -- recognition by default, speaker separation, masking,
the summary prompt -- keeps the audio and the names on disk, and this module
exists only because the owner asked for the choice. Nothing here is used unless
the settings say ``STT_ENGINE=remote``, and the interface says plainly what that
means before it sends anything.

What it buys: a service can recognise a language or an accent the on-device GigaAM
head was not trained for, and it runs on someone else's CPU. What it costs: the
recording, in the clear, with every name and phone number in it, goes to that
service before any masking happens -- masking works on the text, and this module
is what produces the text. A provider that keeps requests has then kept the
meeting.

The response is read for word timings (``verbose_json`` with word granularity),
because the local diarizer still runs on the decoded samples: speakers are
separated here, on this machine, and each recognised word is assigned to the turn
it falls in. A service that returns no timings degrades to one speaker for the
whole recording -- the caller sees no words and falls back to plain text -- rather
than guessing who said what.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
import numpy as np

from dialogue import Word
from llm import is_local_url
from stt import TARGET_SAMPLE_RATE, Stt

# Statuses worth a second attempt. A timeout is not one of them: the provider may
# already be transcribing, and a retry uploads the recording again -- and pays for
# it again. The same reasoning as in `llm.py`.
RETRY_STATUSES = frozenset({408, 429, 500, 502, 503, 504})
RETRY_DELAYS = (1.0, 3.0)

# 16 kHz mono 16-bit is 32 kB a second, and most services cap an upload around
# 25 MB: 600 seconds is 19 MB, inside that with room for the multipart envelope.
# A quiet-frame cut still applies, so a chunk boundary rarely lands mid-word.
REMOTE_SEGMENT_MAX_SECONDS = 600.0

# The recording is Russian in every benchmark of this project. Named explicitly
# because Whisper-style models autodetect and one misdetected minute costs the
# whole transcript.
DEFAULT_LANGUAGE = "ru"


class RemoteSttError(RuntimeError):
    """The service refused, timed out or answered with something unusable."""


class RemoteStt:
    """Same interface as :class:`stt.Stt`, backed by an HTTP service."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        language: str = DEFAULT_LANGUAGE,
        timeout: float = 300.0,
        chunk_seconds: float = REMOTE_SEGMENT_MAX_SECONDS,
    ):
        if not model.strip():
            raise ValueError("Не указана модель распознавания для удалённого сервиса.")
        if not api_key.strip() and not is_local_url(base_url):
            raise ValueError("Не указан ключ удалённого сервиса распознавания.")
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.model = model.strip()
        self.language = (language or "").strip()
        self.timeout = timeout
        self.chunk_seconds = chunk_seconds

    # -- the interface the analysis uses ---------------------------------------

    def word_chunks(self, samples: np.ndarray) -> list[np.ndarray]:
        """The pieces to upload, in order. Long audio is cut at quiet frames."""
        return Stt._split_long(samples, max_seconds=self.chunk_seconds)

    def words_in_chunk(self, chunk: np.ndarray, offset: float) -> list[Word]:
        """Words of one upload, moved ``offset`` seconds into the recording.

        Empty when the service returned no timings: the caller then keeps the
        text but does not pretend to know which speaker said it.
        """
        body = self._transcribe(chunk)
        return _words_from_body(body, offset, len(chunk) / TARGET_SAMPLE_RATE)

    def transcribe_samples(self, samples: np.ndarray) -> str:
        """The whole text, without speaker attribution."""
        texts: list[str] = []
        for chunk in self.word_chunks(samples):
            body = self._transcribe(chunk)
            text = str(body.get("text") or "").strip()
            if text:
                texts.append(text)
        return " ".join(texts)

    def transcribe(self, audio: bytes, suffix: str = ".wav") -> tuple[str, float]:
        """Return ``(text, duration_seconds)`` for raw audio bytes."""
        samples = Stt.decode(audio)
        return self.transcribe_samples(samples), len(samples) / TARGET_SAMPLE_RATE

    # -- the service -----------------------------------------------------------

    def models(self) -> list[str]:
        """Model ids the service advertises, for the «Проверить» button."""
        try:
            response = httpx.get(
                f"{self.base_url}/models",
                headers=self._headers(),
                timeout=30.0,
            )
        except httpx.HTTPError as error:
            raise RemoteSttError(f"Сервис распознавания не ответил: {error}") from error
        if response.status_code != 200:
            raise RemoteSttError(
                f"Сервис распознавания вернул {response.status_code}: {response.text[:200]}"
            )
        data = response.json()
        return [str(item.get("id")) for item in data.get("data") or [] if item.get("id")]

    def _transcribe(self, chunk: np.ndarray) -> dict[str, Any]:
        wav = _wav_bytes(chunk)
        files = {"file": ("chunk.wav", wav, "audio/wav")}
        data: dict[str, str] = {"model": self.model, "response_format": "verbose_json"}
        if self.language:
            data["language"] = self.language
        # Asked for explicitly: without it Whisper-style services return segment
        # times, and the local diarizer cannot place a word inside a turn.
        data["timestamp_granularities[]"] = "word"

        response = self._post(files, data)
        if response.status_code in (400, 422) and "verbose_json" in response.text:
            # The service does not know verbose_json. Ask for plain JSON: the text
            # is still good, the speaker separation is what is lost. A fresh dict,
            # because the first attempt's payload is what the caller recorded.
            plain = {name: value for name, value in data.items() if name != "timestamp_granularities[]"}
            plain["response_format"] = "json"
            response = self._post(files, plain)
        if response.status_code != 200:
            raise RemoteSttError(_failure(response))
        try:
            body = response.json()
        except ValueError as error:
            raise RemoteSttError("Сервис распознавания ответил не JSON.") from error
        if not isinstance(body, dict):
            raise RemoteSttError("Сервис распознавания ответил не тем, что ожидалось.")
        return body

    def _post(self, files: dict, data: dict[str, str]) -> httpx.Response:
        failure = "Запрос к сервису распознавания не удался"
        for attempt in range(len(RETRY_DELAYS) + 1):
            if attempt:
                time.sleep(RETRY_DELAYS[attempt - 1])
            try:
                response = httpx.post(
                    f"{self.base_url}/audio/transcriptions",
                    headers=self._headers(),
                    files=files,
                    data=data,
                    timeout=self.timeout,
                )
            except httpx.TimeoutException as error:
                raise RemoteSttError(
                    "Сервис распознавания не ответил вовремя. Запрос мог быть принят и оплачен — "
                    f"проверьте баланс сервиса, прежде чем повторять. ({error})"
                ) from error
            except httpx.HTTPError as error:
                failure = f"Запрос к сервису распознавания не удался: {error}"
                continue
            if response.status_code == 200 or response.status_code not in RETRY_STATUSES:
                return response
            failure = _failure(response)
        raise RemoteSttError(failure)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}


def _failure(response: httpx.Response) -> str:
    """A sentence about a failed upload, with the service's own words attached."""
    detail = response.text[:200].strip()
    if response.status_code in (401, 403):
        return f"Сервис распознавания не принял ключ ({response.status_code}): {detail}"
    if response.status_code == 413:
        return (
            "Сервис распознавания отказался от файла: он больше допустимого размера "
            f"({detail}). Попробуйте включить разделение на фрагменты или выбрать другой сервис."
        )
    return f"Сервис распознавания вернул {response.status_code}: {detail}"


def _words_from_body(body: dict[str, Any], offset: float, duration: float) -> list[Word]:
    """Word timings out of a ``verbose_json`` body, or nothing.

    Two shapes are accepted, because services disagree: a ``words`` array (OpenAI
    with word granularity, Groq) and a ``segments`` array (plain verbose_json).
    A segment spread evenly over its own span keeps words in order and inside the
    right second; a body with neither is left to the caller, which then has the
    text but not the speaker.
    """
    raw_words = body.get("words")
    if isinstance(raw_words, list) and raw_words:
        words: list[Word] = []
        for item in raw_words:
            if not isinstance(item, dict):
                continue
            text = str(item.get("word") or item.get("text") or "").strip()
            if not text:
                continue
            start = _seconds(item.get("start"))
            end = max(start, _seconds(item.get("end")))
            words.append(Word(text, start + offset, end + offset))
        return words

    segments = body.get("segments")
    if isinstance(segments, list) and segments:
        words = []
        for item in segments:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            start = _seconds(item.get("start"), 0.0)
            end = max(start, _seconds(item.get("end"), start))
            words.extend(_spread(text, start, end, offset))
        return words

    return []


def _spread(text: str, start: float, end: float, offset: float) -> list[Word]:
    """Split a segment into words and place them evenly inside its span."""
    parts = [part for part in text.split() if part]
    if not parts:
        return []
    span = max(0.0, end - start) or 0.01
    step = span / len(parts)
    return [
        Word(part, start + index * step + offset, start + (index + 1) * step + offset)
        for index, part in enumerate(parts)
    ]


def _seconds(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _wav_bytes(samples: np.ndarray) -> bytes:
    """int16 mono 16 kHz samples as a WAV file, in memory."""
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(TARGET_SAMPLE_RATE)
        wav.writeframes(samples.tobytes())
    return buffer.getvalue()
