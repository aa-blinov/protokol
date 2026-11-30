"""Speech to text through a remote OpenAI-compatible ``/audio/transcriptions``.

This is the one place in the product where the recording itself leaves the
machine. Everything else -- recognition by default, speaker separation, masking,
the summary prompt -- keeps the audio and the names on disk, and this module
exists only because the owner asked for the choice. Nothing here is used unless
the settings say ``STT_ENGINE=remote``, and the interface says plainly what that
means before it sends anything.

Services disagree about the shape of the same job, so the module carries a small set
of profiles (`PROVIDERS`) and not one hardcoded request: `openai` is every
OpenAI-compatible endpoint (OpenAI itself, Groq, Together, LM Studio, whisper.cpp's
server), `deepgram` is its `/v1/listen` with raw audio in the body, and `elevenlabs`
is its `/v1/speech-to-text`. Each profile knows its own URL, header, parameter names
and the path to the words in the answer; the rest of the module -- chunking, word
timings, failure sentences -- is shared.

Two services that speak the OpenAI dialect are deliberately not in the settings list:
Mistral Voxtral does not transcribe Russian, and Fireworks no longer documents its
transcription endpoint. Anyone who types their address by hand still gets a working
request, and a service that refuses the fields asking for word times gets its upload
repeated without them -- a transcript with one voice beats an error.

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
from dataclasses import dataclass
from urllib.parse import urlencode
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


@dataclass(frozen=True)
class Provider:
    """One service's dialect: where to POST, how to authenticate, where the words are.

    The shapes here are copied from each vendor's documentation, not guessed:
    Deepgram takes the audio as the raw body and answers under
    `results.channels[0].alternatives[0].words`, ElevenLabs takes a multipart form
    and answers with a flat `words` list that carries `text` rather than `word`.
    """

    key: str
    label: str
    suffix: str = "/audio/transcriptions"
    auth_header: str = "Authorization"
    auth_prefix: str = "Bearer "
    # Query parameters for services that carry their settings in the URL.
    query: tuple[tuple[str, str], ...] = ()
    raw_body: bool = False
    # The fields that ask for word or segment times, sent with the upload. They are
    # a request, not a requirement: a service that does not know them refuses the
    # whole request, so they are dropped and the upload repeated (see `_transcribe`).
    timings: tuple[tuple[str, str], ...] = ()
    model_field: str = "model"
    language_field: str | None = "language"
    # A model catalogue the «Проверить» button can ask for, relative to the base URL.
    models_path: str = "/models"


PROVIDERS: dict[str, Provider] = {
    "openai": Provider(
        key="openai",
        label="OpenAI-совместимый",
        # Everything that speaks this dialect: OpenAI, Groq, Together, LM Studio,
        # whisper.cpp -- the differences between them are the address and the model
        # id. The two fields below are OpenAI's own spelling of "give me word times";
        # Groq and Together document them too, and any stricter service gets the
        # retry in `_transcribe` instead of an error.
        timings=(("response_format", "verbose_json"), ("timestamp_granularities[]", "word")),
    ),
    "deepgram": Provider(
        key="deepgram",
        label="Deepgram",
        suffix="/listen",
        auth_header="Authorization",
        auth_prefix="Token ",
        query=(("smart_format", "true"), ("punctuate", "true")),
        raw_body=True,
        model_field="model",
        language_field="language",
        models_path="/projects",
    ),
    "elevenlabs": Provider(
        key="elevenlabs",
        label="ElevenLabs Scribe",
        suffix="/speech-to-text",
        auth_header="xi-api-key",
        auth_prefix="",
        # Their own name for it, and no brackets: ElevenLabs takes a single value.
        timings=(("timestamps_granularity", "word"),),
        model_field="model_id",
        language_field="language_code",
        models_path="/models",
    ),
}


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
        provider: str = "openai",
    ):
        if not model.strip():
            raise ValueError("Не указана модель распознавания для удалённого сервиса.")
        if not api_key.strip() and not is_local_url(base_url):
            raise ValueError("Не указан ключ удалённого сервиса распознавания.")
        if provider not in PROVIDERS:
            raise ValueError(f"Неизвестный сервис распознавания: {provider}")
        self.provider = PROVIDERS[provider]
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
            text = _text_from_body(body)
            if text:
                texts.append(text)
        return " ".join(texts)

    def transcribe(self, audio: bytes, suffix: str = ".wav") -> tuple[str, float]:
        """Return ``(text, duration_seconds)`` for raw audio bytes."""
        samples = Stt.decode(audio)
        return self.transcribe_samples(samples), len(samples) / TARGET_SAMPLE_RATE

    # -- the service -----------------------------------------------------------

    def models(self) -> list[str]:
        """Model ids the service advertises, for the «Проверить» button.

        Not every service lists its transcription models: Deepgram answers its
        projects instead, which is enough to prove the key works, and an empty list
        with a 200 is a pass either way.
        """
        try:
            response = httpx.get(
                f"{self.base_url}{self.provider.models_path}",
                headers=self._headers(),
                timeout=30.0,
            )
        except httpx.HTTPError as error:
            raise RemoteSttError(f"Сервис распознавания не ответил: {error}") from error
        if response.status_code != 200:
            raise RemoteSttError(
                f"Сервис распознавания вернул {response.status_code}: {response.text[:200]}"
            )
        try:
            body = response.json()
        except ValueError as error:
            raise RemoteSttError("Сервис распознавания ответил не JSON.") from error
        return _catalogue(body)

    def _transcribe(self, chunk: np.ndarray) -> dict[str, Any]:
        wav = _wav_bytes(chunk)
        provider = self.provider
        if provider.raw_body:
            # Deepgram reads the container from the content type and keeps the
            # settings in the query string, so the audio is the whole body.
            response = self._post({"audio": wav}, {}, content_type="audio/wav")
        else:
            files = {"file": ("chunk.wav", wav, "audio/wav")}
            minimal: dict[str, str] = {provider.model_field: self.model}
            if provider.language_field and self.language:
                minimal[provider.language_field] = self.language
            # Word times are asked for first, because the local diarizer cannot place
            # a word inside a turn without them.
            response = self._post(files, {**minimal, **dict(provider.timings)})
            if provider.timings and response.status_code in (400, 422):
                # A service that does not know a timing field rejects the whole
                # upload -- Mistral refuses `response_format` outright. The text is
                # what the product needs; the timings only decide who said it, and
                # one voice for the recording is a fair price for a transcript. A
                # fresh dict, because the first attempt's payload is what the caller
                # recorded.
                response = self._post(files, minimal)
        if response.status_code != 200:
            raise RemoteSttError(_failure(response))
        try:
            body = response.json()
        except ValueError as error:
            raise RemoteSttError("Сервис распознавания ответил не JSON.") from error
        if not isinstance(body, dict):
            raise RemoteSttError("Сервис распознавания ответил не тем, что ожидалось.")
        return body

    def _post(
        self,
        files: dict,
        data: dict[str, str],
        content_type: str | None = None,
    ) -> httpx.Response:
        """One upload, repeated on network errors and on the statuses that mean "later"."""
        url = f"{self.base_url}{self.provider.suffix}"
        query = dict(self.provider.query)
        if self.provider.raw_body:
            # The body is the audio, so the model and the language have no form to
            # travel in: they go in the query string with the rest of the settings.
            query[self.provider.model_field] = self.model
            if self.provider.language_field and self.language:
                query[self.provider.language_field] = self.language
        if query:
            url = f"{url}?{urlencode(query)}"
        failure = "Запрос к сервису распознавания не удался"
        for attempt in range(len(RETRY_DELAYS) + 1):
            if attempt:
                time.sleep(RETRY_DELAYS[attempt - 1])
            headers = self._headers()
            try:
                if content_type:
                    response = httpx.post(
                        url,
                        headers={**headers, "Content-Type": content_type},
                        content=files["audio"],
                        timeout=self.timeout,
                    )
                else:
                    response = httpx.post(
                        url,
                        headers=headers,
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
        if not self.api_key:
            return {}
        return {self.provider.auth_header: f"{self.provider.auth_prefix}{self.api_key}"}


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


def _catalogue(body: Any) -> list[str]:
    """Model ids out of whichever list a service answers with.

    OpenAI wraps them in ``data``, ElevenLabs answers a bare array, and Deepgram has
    no transcription models to list at all -- ``/projects`` is the cheapest call that
    proves the key, and its project ids are not models, so nothing is returned.
    Reading only ``data`` turned ElevenLabs' answer into an exception and the
    «Проверить» button into a 500.
    """
    lists = []
    if isinstance(body, dict):
        lists.extend([body.get("data"), body.get("models")])
    elif isinstance(body, list):
        lists.append(body)
    for items in lists:
        if not isinstance(items, list):
            continue
        ids = [
            str(item.get("id") or item.get("project_id") or item.get("name") or "").strip()
            for item in items
            if isinstance(item, dict)
        ]
        ids = [name for name in ids if name]
        if ids:
            return ids
    return []


def _text_from_body(body: dict[str, Any]) -> str:
    """The plain text of a transcript, in whichever shape the service sent it.

    OpenAI-compatible services and ElevenLabs put it at the top as ``text``;
    Deepgram buries it as ``transcript`` inside the first alternative. Reading only
    the top-level field left a Deepgram transcript empty, and an empty transcript
    is a recording reported as silent -- the words were there, in the answer we
    had already downloaded.
    """
    text = body.get("text")
    if isinstance(text, str) and text.strip():
        return text.strip()
    try:
        nested = body["results"]["channels"][0]["alternatives"][0]["transcript"]
    except (KeyError, IndexError, TypeError):
        nested = ""
    if isinstance(nested, str) and nested.strip():
        return nested.strip()
    # No sentence anywhere: the timings still spell the text out.
    return " ".join(word.text for word in _words_from_body(body, 0.0, 0.0))


def _words_from_body(body: dict[str, Any], offset: float, duration: float) -> list[Word]:
    """Word timings out of a ``verbose_json`` body, or nothing.

    Two shapes are accepted, because services disagree: a ``words`` array (OpenAI
    with word granularity, Groq) and a ``segments`` array (plain verbose_json).
    A segment spread evenly over its own span keeps words in order and inside the
    right second; a body with neither is left to the caller, which then has the
    text but not the speaker.
    """
    # Deepgram nests the words two levels down and keeps the punctuated form in a
    # field of its own; a raw ASR answer would read "Привет" as "привет".
    try:
        alternatives = body["results"]["channels"][0]["alternatives"]
    except (KeyError, IndexError, TypeError):
        alternatives = None
    if isinstance(alternatives, list) and alternatives:
        nested = [
            {"word": item.get("punctuated_word") or item.get("word"), "start": item.get("start"), "end": item.get("end")}
            for item in (alternatives[0].get("words") or [])
            if isinstance(item, dict)
        ]
        if nested:
            body = {**body, "words": nested}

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
