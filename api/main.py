"""STT -> PII masking -> OpenRouter.

Nothing that reaches OpenRouter contains original personal data: the transcript
is masked first and placeholders are only restored in the response, locally.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import mimetypes
import os
import re
import sys
import time
import tomllib
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import urlparse

import av
import httpx

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

import config
import analysis_cache
import audit
import diagnostics
import ask as ask_mod
import calendar_ics
import licensing
import local_llm_runner
import mcp_server
import messages
import model_store
import llm
import pipeline
import schemas
import storage
import numpy as np
from dialogue import assign_words_to_turns, build_dialogue, words_to_turns
from diarization import Diarizer
from llm import DEFAULT_MODEL, PRESET_LABELS, LlmError, OpenRouterClient
from remote_stt import RemoteStt, RemoteSttError
import presets
from masking import UnboundRequirement, bind_requirements, mask, unknown_tokens, unmask
from ner import PiiNer
import settings
import s3_store
import smtp_store
import sounds
from rules import fill_gaps, fill_word_gaps, find_candidates, find_word_candidates, relabel_by_name
from stt import TARGET_SAMPLE_RATE, Stt

#: What the decoder reads. Kept here rather than in the interface so the hint the
#: person sees and the list the endpoint serves cannot drift apart.
AUDIO_FORMATS = (
    "WAV", "MP3", "M4A", "AAC", "OGG", "Opus", "FLAC", "WebM", "MP4", "MOV",
)


def _upload_too_large(max_bytes: int) -> HTTPException:
    limit_mb = max(1, round(max_bytes / (1024 * 1024)))
    if limit_mb >= 1024 and limit_mb % 1024 == 0:
        return HTTPException(413, f"Файл больше допустимого размера ({limit_mb // 1024} ГБ).")
    return HTTPException(413, f"Файл больше допустимого размера ({limit_mb} МБ).")


_READ_CHUNK_BYTES = 8 * 1024 * 1024


async def _read_audio_upload(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload without ever materialising more than the configured limit.

    Chunked, because one read of ``max_bytes + 1`` asks the spool file for a
    buffer that large: at the 10 GiB default that allocation itself raised
    MemoryError on small files.
    """
    size = getattr(file, "size", None)
    if isinstance(size, int) and size > max_bytes:
        raise _upload_too_large(max_bytes)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise _upload_too_large(max_bytes)
        chunks.append(chunk)
    return b"".join(chunks)


def _read_audio_upload_sync(file: UploadFile, max_bytes: int) -> bytes:
    size = getattr(file, "size", None)
    if isinstance(size, int) and size > max_bytes:
        raise _upload_too_large(max_bytes)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = file.file.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise _upload_too_large(max_bytes)
        chunks.append(chunk)
    return b"".join(chunks)


log = logging.getLogger("protokol")
diagnostics.install()

# A long file pins one core for minutes. When the shell says this process may be
# nudged back, do it: the person is working in other windows while it runs.
if os.getenv("PROTOKOL_NICE", "0").strip().lower() in ("1", "true", "yes", "on"):
    diagnostics.lower_priority(5)
app = FastAPI(title="STT → PII → LLM", version=os.getenv("PROTOKOL_VERSION", "1.4.0"))

# No CORS middleware on purpose. The interface is served by this same process in
# the bundle, and the dev server proxies `/api` (web/vite.config.ts), so a
# cross-origin request is never legitimate. The context allowed localhost:3000
# with every method, which is an open door for any page on that port -- and for
# the multipart endpoints, which need no preflight at all.

# The API listens on 127.0.0.1, which every process on the machine can reach, and a
# web page can reach through DNS rebinding. The desktop shell hands the window a
# token in its address and the page sends it back in a header; a request without it
# is not from our interface. Left unset -- a dev server, the browser checks, the MCP
# server -- the API does not ask, because there is no shell to hand anything out.
API_TOKEN = os.getenv("PROTOKOL_API_TOKEN", "").strip()
TOKEN_HEADER = "x-protokol-token"
# The health check is what the shell polls before it has a window to hand a token
# to, and it says nothing about the recordings.
TOKEN_EXEMPT = ("/api/health", "/api/privacy")

# Every route that spends local inference or calls the model is a licensed
# capability. Keeping the list here makes a new STT/LLM route fail closed instead
# of silently bypassing the trial when someone forgets a decorator or a call.
LICENSED_PATHS = frozenset({
    "/api/transcribe",
    "/api/transcribe/live",
    "/api/dictate",
    "/api/analyse",
    "/api/summarize",
    "/api/process",
    "/api/ask",
})


@app.middleware("http")
async def _record_failures(request: Request, call_next):
    """A 5xx is a defect; it goes into the problem log with the where and the why."""
    diagnostics.enter_stage("http")
    started = diagnostics.now()
    try:
        response = await call_next(request)
    except Exception as error:  # noqa: BLE001 - the record is the point
        diagnostics.error(
            f"{request.method} {request.url.path} — необработанная ошибка",
            error=error,
            hint="Откройте «Настройки» → «Диагностика» и приложите отчёт.",
            fields={"method": request.method, "path": request.url.path},
        )
        raise
    elapsed = (diagnostics.now() - started) * 1000
    if response.status_code >= 500:
        diagnostics.error(
            f"{request.method} {request.url.path} — {response.status_code}",
            hint="Это сбой приложения, а не ваша ошибка. Приложите отчёт из «Диагностики».",
            fields={"method": request.method, "path": request.url.path, "ms": round(elapsed)},
        )
    elif elapsed > 15000:
        diagnostics.warning(
            f"{request.method} {request.url.path} — {elapsed / 1000:.1f} с",
            hint="Долгая операция. Если это повторяется, проверьте размер записи и модель.",
            fields={"path": request.url.path},
        )
    return response


@app.middleware("http")
async def _require_token(request: Request, call_next):
    if API_TOKEN and (request.url.path.startswith("/api/") or request.url.path == "/mcp") and request.url.path not in TOKEN_EXEMPT:
        if not hmac.compare_digest(request.headers.get(TOKEN_HEADER, ""), API_TOKEN):
            return JSONResponse(
                {"detail": messages.translate("Нет доступа к локальному API.")}, status_code=401
            )
    return await call_next(request)


@app.middleware("http")
async def _require_license(request: Request, call_next):
    if config.LICENSING_ENABLED and request.url.path in LICENSED_PATHS:
        try:
            licensing.require_active()
        except licensing.LicenceError as error:
            return JSONResponse(
                {"detail": messages.translate(str(error))}, status_code=402
            )
    return await call_next(request)


# Registered last, so it wraps every other middleware: the language has to be known
# before anything builds a word for the window, including the 401 above.
@app.middleware("http")
async def _speak_the_language_of_the_window(request: Request, call_next):
    messages.set_language(
        request.headers.get(messages.LANGUAGE_HEADER), settings.current_ui_language()
    )
    return await call_next(request)


@app.exception_handler(StarletteHTTPException)
async def _explain_in_the_language_of_the_window(
    request: Request, error: StarletteHTTPException
) -> JSONResponse:
    """The error text goes out in the language the window is speaking."""
    return JSONResponse(
        {"detail": messages.translate(str(error.detail))},
        status_code=error.status_code,
        headers=getattr(error, "headers", None),
    )


# A request whose Host is not this machine did not come from the interface: it came
# from a page that re-pointed a name at 127.0.0.1.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"])

# Models are large (GigaAM ~885 MB, PII-NER ~711 MB) and slow to load, so they
# are created once, lazily, and shared. This keeps /api/mask usable without them.
# The desktop shell starts this process as its child. If the shell dies in a way
# it cannot clean up after -- `kill -9`, a crash inside a native call -- the sidecar
# is reparented and keeps listening with no window and no owner. Watching the
# parent costs one thread and takes the API down with the app that owns it.
def _watch_parent() -> None:
    parent = os.getenv("PROTOKOL_PARENT_PID", "").strip()
    if not parent.isdigit():
        return
    started_under = os.getppid()

    def watch() -> None:
        while True:
            time.sleep(2.0)
            if os.getppid() != started_under:
                log.info("the app that started this process is gone; stopping")
                os._exit(0)

    Thread(target=watch, name="parent-watch", daemon=True).start()


_watch_parent()


_stt: Stt | None = None
_ner: PiiNer | None = None
_load_lock = Lock()


def stt_engine() -> str:
    """Which engine recognition uses right now: `local` or `remote`.

    The policy wins over the file: an organisation that forbids sending recordings
    out must not be overruled by a setting left behind by an older install.
    """
    if not config.POLICY.allow_remote_stt:
        return "local"
    return settings.current_stt_engine()


def get_stt() -> Stt | RemoteStt:
    """The engine files are transcribed with: on-device by default, remote on request."""
    global _stt
    if stt_engine() == "remote":
        return _remote_stt()
    if _stt is None:
        with _load_lock:
            if _stt is None:
                active_id = settings.current_stt_model()
                model_name, model_dir, quantization = model_store.stt_load_params(active_id)
                try:
                    _stt = Stt(
                        model_dir,
                        threads=config.INFERENCE_THREADS,
                        model_name=model_name,
                        quantization=quantization,
                    )
                except FileNotFoundError as error:
                    log.error("speech model unavailable: %s", error)
                    raise HTTPException(
                        503, "Не найдена модель распознавания речи. Скачайте её в настройках."
                    ) from error
    return _stt


def get_local_stt() -> Stt:
    """The on-device engine, whatever the settings say.

    Live captions during a recording go through this one: they are a stream of
    two-second uploads, and sending those out would turn one choice about a file
    into a continuous broadcast of the room.
    """
    if _stt is not None:
        return _stt
    previous = settings.current_stt_engine()
    try:
        if previous == "remote":
            # Loading the local model must not consult the remote settings, and
            # `get_stt` would answer with the remote client instead.
            os.environ[settings.STT_ENGINE_ENV] = "local"
        return get_stt()
    finally:
        if previous == "remote":
            os.environ[settings.STT_ENGINE_ENV] = previous


_remote: RemoteStt | None = None
_remote_key: tuple[str, str, str] | None = None


def _remote_stt() -> RemoteStt:
    """One client per (address, model, key): switching settings makes a new one."""
    global _remote, _remote_key
    wanted = (
        settings.current_stt_remote_url(),
        settings.current_stt_remote_model(),
        settings.current_stt_remote_key(),
    )
    if _remote is None or _remote_key != wanted:
        with _load_lock:
            if _remote is None or _remote_key != wanted:
                try:
                    _remote = RemoteStt(
                        api_key=wanted[2],
                        base_url=wanted[0],
                        model=wanted[1],
                        language=settings.current_stt_remote_language(),
                        provider=settings.current_stt_remote_provider(),
                    )
                except ValueError as error:
                    raise HTTPException(400, str(error)) from error
                _remote_key = wanted
    return _remote


def _stt_engine_model() -> str:
    """The model id in force for recognition, for the cache key and the screen."""
    if stt_engine() == "remote":
        return settings.current_stt_remote_model() or "remote"
    return settings.current_stt_model()


def _reset_stt() -> None:
    """Forget the loaded engines, so the next request picks up the new settings."""
    global _stt, _remote, _remote_key
    with _load_lock:
        _stt = None
        _remote = None
        _remote_key = None


def get_ner() -> PiiNer:
    global _ner
    if _ner is None:
        with _load_lock:
            if _ner is None:
                try:
                    _ner = PiiNer(config.PII_NER_DIR, threads=config.INFERENCE_THREADS)
                except FileNotFoundError as error:
                    log.error("PII model unavailable: %s", error)
                    raise HTTPException(
                        503, "Не найдена модель поиска персональных данных. Переустановите приложение."
                    ) from error
    return _ner


def get_llm() -> OpenRouterClient:
    """Build a client for the key currently in force.

    Reads through the settings store rather than `config` directly, so a key
    typed into the settings dialog works on the very next request.
    """
    key = settings.current_key()
    base_url = settings.current_base_url()
    if not key and not settings.is_local_llm(base_url):
        raise HTTPException(503, "Ключ API не задан, укажите его в настройках")
    return OpenRouterClient(key, base_url)


def get_pipeline(stt: pipeline.SttEngine | None = None) -> pipeline.PipelineOrchestrator:
    """One provider-neutral entry point for transcription, masking and completion."""
    return pipeline.PipelineOrchestrator(
        stt,
        lambda text: mask(text, _spans(text)),
        get_llm,
    )


def _note_llm_success() -> None:
    if not settings.is_local_llm():
        settings.save_key_state("valid")


def _note_llm_error(error: LlmError) -> None:
    if getattr(error, "status_code", None) in (401, 403):
        settings.save_key_state("invalid")


_diarizer: Diarizer | None = None
_diarizer_checked = False


def get_diarizer() -> Diarizer | None:
    """The diarizer, or ``None`` when its models are absent.

    Optional on purpose: the transcript, masking and LLM answer must keep working
    on a machine that has only the ASR/NER models, and a single-speaker recording
    gains nothing from diarization anyway.
    """
    global _diarizer, _diarizer_checked
    if not _diarizer_checked:
        with _load_lock:
            if not _diarizer_checked:
                _diarizer_checked = True
                try:
                    _diarizer = Diarizer(
                        config.DIARIZATION_SEG_DIR,
                        config.DIARIZATION_EMB_PATH,
                        threads=config.INFERENCE_THREADS,
                    )
                except Exception as error:  # noqa: BLE001 - a missing/broken model must not break the pipeline
                    log.warning("diarization unavailable: %s", error)
                    _diarizer = None
    return _diarizer


def _entities_out(result) -> list[schemas.Entity]:
    return [schemas.Entity(**vars(entity)) for entity in result.entities]


def masking_required() -> bool:
    """Whether personal data must be masked: the switch, or the organisation's rule.

    The switch is the person's; a policy that says `"mask_pii": true` is not
    something the settings dialog can undo, because that is the promise the
    product is sold on.
    """
    return settings.mask_pii() or config.POLICY.mask_pii is True


def _spans(text: str) -> list:
    """Every span to mask: the model's, plus the rules only where it missed.

    The deterministic layer was reworked on 2026-10-11. Run unconditionally it
    hurt: card -6.2 F1, phone -2.2 on redmadrobot-rnd/pii_benchmark, because a
    rule span and a model span landing on the same number under different labels
    scored as both a hit and a miss. Now `fill_gaps` keeps only the parts a rule
    covers that the model did not, so the model keeps its own label where it was
    right and the rules complete it where it was not. A model span that names another
    identifier than the words before it ("СНИЛС" followed by a number the model called
    OMS) keeps its place and gets the label the name asks for.
    """
    if not masking_required():
        return []
    model_spans = relabel_by_name(text, get_ner().predict(text))
    return (
        model_spans
        + fill_gaps(text, model_spans, find_candidates(text))
        + fill_word_gaps(text, model_spans, find_word_candidates(text))
    )


def _masked_jargon(entity_map: dict[str, str]) -> list[str]:
    """The glossary, with the names this recording holds swapped for their tokens.

    A glossary is text the model reads: an entry that names a person is a name on
    the wire unless it is a token, and the interface asks for names. Entries this
    recording does not hold are dropped instead of refused -- a glossary is shared
    across meetings, so a name from another one is normal in it and no reason to
    break the summary the person asked for.
    """
    kept: list[str] = []
    if not masking_required():
        return kept
    for entry in settings.current_jargon():
        if not str(entry).strip():
            continue
        try:
            kept.append(bind_requirements(str(entry), _spans(str(entry)), entity_map))
        except UnboundRequirement:
            log.info("glossary entry names data this recording does not hold; not sent")
    return kept


def _jargon_line(entity_map: dict[str, str]) -> str:
    """The glossary sentence of the prompt, or an empty string when there is none."""
    kept = _masked_jargon(entity_map)
    if not kept:
        return ""
    return f"Словарь терминов и имён (пиши их точно так): {', '.join(kept)}."


def _bound_requirements(extra: str, entity_map: dict[str, str]) -> str:
    """The user's requirement, with personal data swapped for this recording's tokens.

    Refused rather than sent when it names someone or something the recording does
    not hold. The requirement is text the model reads, so it follows the same rule
    as the transcript: a name reaches the model only as a token.
    """
    if not extra.strip():
        return ""
    try:
        return bind_requirements(extra, _spans(extra), entity_map)
    except UnboundRequirement as error:
        listed = ", ".join(f"«{surface}»" for surface in error.surfaces)
        raise HTTPException(
            422,
            f"В требованиях к выжимке есть личные данные, которых нет в этой записи: {listed}. "
            "Уберите их или опишите роль, например «заказчик».",
        ) from error


def _settings_state() -> schemas.SettingsState:
    key = settings.current_key()
    return schemas.SettingsState(
        has_key=bool(key),
        key_state=settings.current_key_state(),
        key_hint=settings.KeyHint.of(key).masked,
        model=settings.current_model(),
        base_url=settings.current_base_url(),
        key_page=settings.KEY_PAGE,
        models_page="https://openrouter.ai/models",
        preset=settings.current_preset(),
        extra=settings.current_extra(),
        presets=presets.list_for_ui(),
        saved_keys={
            address: settings.KeyHint.of(saved).masked
            for address, saved in settings.provider_keys().items()
        },
        retention_days=settings.retention_days(),
        mask_pii=masking_required(),
        theme=settings.current_theme(),
        calendar_ics_url=settings.calendar_ics_url(),
        jargon=settings.current_jargon(),
        mcp_allow_write=settings.mcp_allow_write(),
        dictation_hotkey=settings.current_dictation_hotkey(),
        dictation_auto_paste=settings.dictation_auto_paste(),
        dictation_mode=settings.current_dictation_mode(),
        dictation_preset=settings.current_dictation_preset(),
        dictation_sound=settings.current_dictation_sound(),
        dictation_mic_id=settings.current_dictation_mic_id(),
        dictation_custom_prompt=settings.current_dictation_custom_prompt().replace("\\n", "\n"),
        dictation_vad=settings.dictation_vad(),
        dictation_mute_output=settings.dictation_mute_output(),
        dictation_min_hold_ms=settings.dictation_min_hold_ms(),
        dictation_cancel_key=settings.dictation_cancel_key(),
        dictation_quiet_hours_enabled=settings.dictation_quiet_hours_enabled(),
        dictation_quiet_hours_start=settings.dictation_quiet_hours_start(),
        dictation_quiet_hours_end=settings.dictation_quiet_hours_end(),
        dictation_paste_delay_ms=settings.dictation_paste_delay_ms(),
        start_at_login=settings.start_at_login(),
        ui_language=settings.current_ui_language(),
        text_scale=settings.current_text_scale(),
        dictation_max_seconds=settings.current_dictation_max_seconds(),
        stt_engine=stt_engine(),
        stt_remote_provider=settings.current_stt_remote_provider(),
        stt_remote_url=settings.current_stt_remote_url(),
        stt_remote_model=settings.current_stt_remote_model(),
        stt_remote_has_key=bool(settings.current_stt_remote_key()),
        stt_remote_key_hint=settings.stt_remote_key_hint(),
        policy=_policy_state(),
    )


def _policy_state() -> schemas.PolicyState:
    rules = config.POLICY
    return schemas.PolicyState(
        managed=rules.present,
        lock_settings=rules.lock_settings,
        base_url_locked=bool(rules.base_url),
        allow_export=rules.allow_export,
        allow_remote_stt=rules.allow_remote_stt,
        retention_days=rules.retention_days,
        errors=list(rules.errors),
    )


def _within_retention(sessions: list[dict]) -> list[dict]:
    """Drop recordings older than the retention period. Zero keeps everything.

    An entry without a readable date is kept: deleting by guesswork would be worse
    than keeping one entry too many.
    """
    days = settings.retention_days()
    if days <= 0:
        return sessions
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    kept: list[dict] = []
    for session in sessions:
        try:
            created = datetime.fromisoformat(str(session.get("createdAt", "")))
        except ValueError:
            kept.append(session)
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created >= cutoff:
            kept.append(session)
    return kept


def _sessions_path() -> Path:
    """Where processed recordings are kept between runs.

    The browser's localStorage cannot hold this: the desktop shell picks a random
    free port on every launch, and Chromium scopes localStorage to the origin
    including the port, so each start looked like a brand-new site and the history
    was empty again. A file next to the settings file sits at a fixed path and
    survives restarts, rebuilds and reinstalls.
    """
    return settings.settings_path().with_name("sessions.json")


def _audio_dir() -> Path:
    return settings.settings_path().with_name("audio")


def _safe_audio_suffix(suffix: str) -> str:
    clean = suffix.strip().lower()
    return clean if re.fullmatch(r"\.[a-z0-9]{1,8}", clean) else ".bin"


def _find_audio(cache_key: str) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{16,64}", cache_key):
        raise HTTPException(400, "Некорректный ключ аудио")
    folder = _audio_dir()
    if not folder.is_dir():
        return None
    for candidate in sorted(folder.glob(f"{cache_key}.*")):
        if candidate.is_file() and candidate.suffix != ".tmp":
            return candidate
    return None


def _compress_lossless(audio: bytes, suffix: str) -> tuple[bytes, str]:
    """Compress uncompressed WAV into lossless FLAC via bundled PyAV.

    Falls back to the original bytes on non-WAV inputs or invalid headers so
    already-compressed uploads (MP3, M4A, OGG) and synthetic test bytes pass through.
    """
    if suffix.strip().lower() != ".wav":
        return audio, suffix
    try:
        with av.open(io.BytesIO(audio)) as in_container:
            audio_streams = in_container.streams.audio
            if not audio_streams:
                return audio, suffix
            in_stream = audio_streams[0]
            out_buf = io.BytesIO()
            with av.open(out_buf, mode="w", format="flac") as out_container:
                out_stream = out_container.add_stream("flac", rate=in_stream.rate)
                out_stream.layout = in_stream.layout.name
                for frame in in_container.decode(in_stream):
                    for packet in out_stream.encode(frame):
                        out_container.mux(packet)
                for packet in out_stream.encode(None):
                    out_container.mux(packet)
            compressed = out_buf.getvalue()
            if compressed and len(compressed) < len(audio):
                return compressed, ".flac"
    except Exception:
        pass
    return audio, suffix


def _save_audio(cache_key: str, suffix: str, audio: bytes) -> None:
    if not re.fullmatch(r"[0-9a-f]{16,64}", cache_key) or not audio:
        return
    if _find_audio(cache_key) is not None:
        return
    stored_bytes, stored_suffix = _compress_lossless(audio, suffix)
    target = _audio_dir() / f"{cache_key}{_safe_audio_suffix(stored_suffix)}"
    storage.write_private_bytes(target, stored_bytes)


def _purge_audio_except(referenced: set[str]) -> None:
    folder = _audio_dir()
    if not folder.is_dir():
        return
    for item in folder.iterdir():
        if item.is_file() and item.stem not in referenced:
            try:
                item.unlink()
            except OSError:
                pass


def _purge_orphan_audio(max_age_seconds: int = 3600) -> int:
    """Delete audio left by a crash once it is too old to be an active analysis.

    A successful analysis is saved before the browser writes its history, so a
    fresh unreferenced file is normal for a few seconds. After an hour it can only
    be the remnant of a failed/cancelled request or a dead process.
    """
    folder = _audio_dir()
    if not folder.is_dir():
        return 0
    referenced = {
        session["analysis"]["cache_key"]
        for session in read_sessions()
        if isinstance(session.get("analysis"), dict) and session["analysis"].get("cache_key")
    }
    cutoff = time.time() - max_age_seconds
    removed = 0
    for item in folder.iterdir():
        if not item.is_file() or item.suffix == ".tmp" or item.stem in referenced:
            continue
        try:
            if item.stat().st_mtime >= cutoff:
                continue
            item.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def _history_revision(path: Path | None = None) -> str:
    path = path or _sessions_path()
    try:
        raw = path.read_bytes()
    except OSError:
        raw = b"[]"
    return hashlib.sha256(raw).hexdigest()


def _load_sessions() -> tuple[list[dict], str]:
    path = _sessions_path()
    with storage.file_lock(path):
        if not path.is_file():
            data = []
        else:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = []
        revision = _history_revision(path)
    if not isinstance(data, list):
        data = []
    return _within_retention([_migrate_session(item) for item in data]), revision


def read_sessions() -> list[dict]:
    """Internal caller's unlocked view of the current history."""
    return _load_sessions()[0]


@app.get("/api/sessions", response_model=None)
def list_sessions(response: Response) -> list[dict]:
    """Previously processed recordings, newest first."""
    data, revision = _load_sessions()
    response.headers["ETag"] = f'"{revision}"'
    response.headers["X-History-Revision"] = revision
    return data


def _migrate_session(session: dict) -> dict:
    """Give an older session the shape the app now expects.

    Sessions used to hold a single `summary`, so switching the mode replaced it
    and the earlier one was gone. They now hold one summary per mode. The single
    summary becomes the entry for the mode it was made in — `preset` travels in
    the summary itself — so nothing already on disk is lost and nothing has to be
    summarised twice.
    """
    if not isinstance(session, dict) or "summaries" in session:
        return session
    summary = session.pop("summary", None)
    session["summaries"] = {summary.get("preset") or "decisions": summary} if summary else {}
    return session


@app.put("/api/sessions")
def write_sessions(payload: list[dict], if_match: str | None = Header(default=None)) -> JSONResponse:
    """Replace history atomically, refusing a stale browser/MCP snapshot."""
    diagnostics.enter_stage("storage")
    path = _sessions_path()
    with storage.file_lock(path):
        current = _history_revision(path)
        if if_match and if_match.strip().strip('"') != current:
            raise HTTPException(412, "История изменилась в другом окне. Обновите её перед сохранением.")
        kept = _within_retention(payload[:50])
        storage.write_private(path, json.dumps(kept, ensure_ascii=False))
        # A recording that left the history takes its transcript off the disk with it.
        referenced = {
            session["analysis"]["cache_key"]
            for session in kept
            if isinstance(session.get("analysis"), dict) and session["analysis"].get("cache_key")
        }
        analysis_cache.purge_except(referenced)
        _purge_audio_except(referenced)
        audit.record("history.saved", count=len(kept))
        revision = _history_revision(path)
    return JSONResponse(
        {"saved": len(kept)},
        headers={"ETag": f'"{revision}"', "X-History-Revision": revision},
    )


def _folders_path() -> Path:
    return settings.settings_path().with_name("folders.json")


@app.get("/api/folders")
def read_folders() -> list[str]:
    path = _folders_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(data, list):
        return []
    return [str(item).strip() for item in data if str(item).strip()]


@app.put("/api/folders")
def write_folders(payload: list[str]) -> dict[str, int]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in payload[:50]:
        name = str(raw).strip()
        if name and name not in seen:
            seen.add(name)
            cleaned.append(name)
    storage.write_private(_folders_path(), json.dumps(cleaned, ensure_ascii=False))
    return {"saved": len(cleaned)}


_AUDIO_MIME_FALLBACK = {
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}


@app.get("/api/audio/{cache_key}")
def read_audio(cache_key: str) -> FileResponse:
    """Serve saved meeting audio with HTTP Range support for seeking."""
    path = _find_audio(cache_key)
    if path is None:
        raise HTTPException(404, "Аудиозапись не найдена")
    media_type, _ = mimetypes.guess_type(path.name)
    if not media_type:
        media_type = _AUDIO_MIME_FALLBACK.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media_type)


@app.get("/api/settings", response_model=schemas.SettingsState)
def read_settings() -> schemas.SettingsState:
    """Current key/model/address state. The key itself is never in the response."""
    return _settings_state()


def _refuse_if_locked(request: schemas.SettingsUpdate) -> None:
    """The organisation's policy decides what the app may change."""
    rules = config.POLICY
    if rules.lock_settings:
        raise HTTPException(403, "Настройки задаёт организация. Изменить их в приложении нельзя.")
    address = request.base_url.strip().rstrip("/")
    if rules.base_url and address and address != rules.base_url:
        raise HTTPException(403, "Адрес сервиса задан организацией.")
    if rules.retention_days and request.retention_days is not None:
        raise HTTPException(403, "Срок хранения задан организацией.")


@app.post("/api/settings", response_model=schemas.SettingsResult)
def update_settings(request: schemas.SettingsUpdate) -> schemas.SettingsResult:
    """Save the address, key and model. A bad key is reported, not stored."""
    _refuse_if_locked(request)
    key = request.key.strip()
    model = request.model.strip()
    base_url = request.base_url.strip()
    target = base_url or settings.current_base_url()
    if request.verify and key:
        check = settings.verify(key, target)
        if not check["ok"]:
            return schemas.SettingsResult(ok=False, detail=check["detail"], settings=_settings_state())
    settings.save(key, model, base_url, request.preset, request.extra)
    if request.verify and key:
        settings.save_key_state("valid")
    if request.retention_days is not None:
        settings.save_retention(request.retention_days)
    if request.mask_pii is not None:
        if config.POLICY.mask_pii is True and not request.mask_pii:
            raise HTTPException(403, "Маскирование личных данных задано организацией и не отключается.")
        settings.save_mask_pii(request.mask_pii)
    if request.theme in ("light", "dark", "system"):
        settings.save_theme(request.theme)
    if request.calendar_ics_url is not None:
        settings.save_calendar_ics_url(request.calendar_ics_url)
    if request.jargon is not None:
        settings.save_jargon(request.jargon)
    if request.mcp_allow_write is not None:
        settings.save_mcp_allow_write(request.mcp_allow_write)
    if request.dictation_hotkey is not None:
        settings.save_dictation_hotkey(request.dictation_hotkey)
    if request.dictation_auto_paste is not None:
        settings.save_dictation_auto_paste(request.dictation_auto_paste)
    if request.dictation_mode is not None:
        settings.save_dictation_mode(request.dictation_mode)
    if request.dictation_preset is not None:
        settings.save_dictation_preset(request.dictation_preset)
    if request.dictation_sound is not None:
        settings.save_dictation_sound(request.dictation_sound)
    if request.dictation_mic_id is not None:
        settings.save_dictation_mic_id(request.dictation_mic_id)
    if request.dictation_custom_prompt is not None:
        settings.save_dictation_custom_prompt(request.dictation_custom_prompt)
    if request.dictation_vad is not None:
        settings.save_dictation_vad(request.dictation_vad)
    if request.dictation_mute_output is not None:
        settings.save_dictation_mute_output(request.dictation_mute_output)
    if request.dictation_min_hold_ms is not None:
        settings.save_dictation_min_hold_ms(request.dictation_min_hold_ms)
    if request.dictation_cancel_key is not None:
        settings.save_dictation_cancel_key(request.dictation_cancel_key)
    if request.dictation_quiet_hours_enabled is not None:
        settings.save_dictation_quiet_hours_enabled(request.dictation_quiet_hours_enabled)
    if request.dictation_quiet_hours_start is not None:
        settings.save_dictation_quiet_hours_start(request.dictation_quiet_hours_start)
    if request.dictation_quiet_hours_end is not None:
        settings.save_dictation_quiet_hours_end(request.dictation_quiet_hours_end)
    if request.dictation_paste_delay_ms is not None:
        settings.save_dictation_paste_delay_ms(request.dictation_paste_delay_ms)
    if request.start_at_login is not None:
        settings.save_start_at_login(request.start_at_login)
    if request.ui_language is not None:
        settings.save_ui_language(request.ui_language)
    if request.text_scale is not None:
        settings.save_text_scale(request.text_scale)
    if request.dictation_max_seconds is not None:
        settings.save_dictation_max_seconds(request.dictation_max_seconds)
    # Recognition. The key and the address are stored, not verified here: a
    # transcription endpoint answers only to an upload, and checking it would mean
    # sending a recording to a service the person has not switched on yet. The
    # probe below does that on request, with a silent second of audio.
    if request.stt_remote_provider is not None:
        provider = request.stt_remote_provider.strip().lower()
        if provider not in settings.STT_REMOTE_PROVIDERS:
            raise HTTPException(400, "Сервис распознавания: openai, deepgram или elevenlabs.")
        settings.save_stt_remote_provider(provider)
        _reset_stt()
    if request.stt_remote_url is not None or request.stt_remote_key is not None or request.stt_remote_model is not None:
        settings.save_stt_remote(
            request.stt_remote_url or "",
            request.stt_remote_key or "",
            request.stt_remote_model or "",
        )
    if request.stt_engine is not None:
        engine = request.stt_engine.strip().lower()
        if engine not in settings.STT_ENGINES:
            raise HTTPException(400, "Движок распознавания: local или remote.")
        if engine == "remote":
            if not config.POLICY.allow_remote_stt:
                raise HTTPException(
                    403,
                    "Организация запретила отправлять записи во внешний сервис распознавания.",
                )
            if not settings.current_stt_remote_url() or not settings.current_stt_remote_model():
                raise HTTPException(
                    400,
                    "Для удалённого распознавания укажите адрес сервиса и модель.",
                )
            if not settings.current_stt_remote_key() and not llm.is_local_url(
                settings.current_stt_remote_url()
            ):
                raise HTTPException(
                    400,
                    "Для удалённого распознавания нужен ключ сервиса.",
                )
        settings.save_stt_engine(engine)
        _reset_stt()
    changed = sum(
        value not in (None, "", [], {})
        for value in request.model_dump(exclude_unset=True).values()
    )
    audit.record("settings.updated", changed=changed)
    detail = "Сохранено" if not key else "Ключ проверен и сохранён"
    return schemas.SettingsResult(ok=True, detail=detail, settings=_settings_state())


def _presets_editable() -> None:
    """The organisation's policy can lock the focuses along with everything else."""
    if config.POLICY.lock_settings:
        raise HTTPException(403, "Настройки задаёт организация. Свои пресеты добавить нельзя.")


@app.get("/api/presets", response_model=list[schemas.PresetItem])
def list_presets() -> list[schemas.PresetItem]:
    """Built-in focuses and the person's own, in one list."""
    return [schemas.PresetItem(**item) for item in presets.list_items()]


@app.post("/api/presets", response_model=schemas.PresetItem)
def create_preset(request: schemas.PresetWrite) -> schemas.PresetItem:
    _presets_editable()
    try:
        return schemas.PresetItem(**presets.create(request.label, request.body))
    except presets.PresetError as error:
        raise HTTPException(400, str(error)) from error


@app.put("/api/presets/{key}", response_model=schemas.PresetItem)
def update_preset(key: str, request: schemas.PresetWrite) -> schemas.PresetItem:
    _presets_editable()
    try:
        return schemas.PresetItem(**presets.update(key, request.label, request.body))
    except presets.PresetError as error:
        raise HTTPException(400, str(error)) from error


@app.delete("/api/presets/{key}")
def delete_preset(key: str) -> dict:
    _presets_editable()
    try:
        presets.delete(key)
    except presets.PresetError as error:
        raise HTTPException(400, str(error)) from error
    return {"ok": True}


@app.post("/api/presets/{key}/duplicate", response_model=schemas.PresetItem)
def duplicate_preset(key: str) -> schemas.PresetItem:
    """A built-in focus is read-only; a copy of it is not."""
    _presets_editable()
    try:
        return schemas.PresetItem(**presets.duplicate(key))
    except presets.PresetError as error:
        raise HTTPException(400, str(error)) from error


@app.post("/api/presets/preview", response_model=schemas.PresetPreview)
def preview_preset(request: schemas.PresetWrite) -> schemas.PresetPreview:
    """Every word that would be sent, including the part nobody can edit."""
    return schemas.PresetPreview(prompt=llm.build_system_prompt("own", "", body=request.body))


@app.post("/api/settings/verify", response_model=schemas.KeyCheckResult)
def verify_key(request: schemas.KeyCheck) -> schemas.KeyCheckResult:
    """Check a key against the configured address, without saving unless asked."""
    if request.remember and config.POLICY.lock_settings:
        raise HTTPException(403, "Настройки задаёт организация. Изменить их в приложении нельзя.")
    target = request.base_url.strip().rstrip("/") or settings.current_base_url()
    # Remembering a key also remembers the address it was checked against, so the
    # policy's address has to be checked here too -- otherwise this endpoint is a
    # way around the one above.
    if request.remember and config.POLICY.base_url and target.rstrip("/") != config.POLICY.base_url:
        raise HTTPException(403, "Адрес сервиса задан организацией.")
    check = settings.verify(request.key, target)
    same_key = request.key.strip() == settings.current_key()
    if check["ok"]:
        if request.remember:
            settings.save(request.key.strip(), settings.current_model(), target)
        if request.remember or same_key:
            settings.save_key_state("valid")
    elif same_key and any(code in check["detail"] for code in ("401", "403")):
        settings.save_key_state("invalid")
    return schemas.KeyCheckResult(
        ok=check["ok"], detail=check["detail"], settings=_settings_state() if check["ok"] else None
    )


@app.get("/api/models", response_model=list[schemas.ModelInfo])
def list_models() -> list[schemas.ModelInfo]:
    """The configured provider's catalogue, for the picker."""
    try:
        return [
            schemas.ModelInfo(**item)
            for item in settings.list_models(settings.current_key())
        ]
    except RuntimeError as error:
        raise HTTPException(502, str(error)) from error


@app.get("/api/local-llm/probe", response_model=list[schemas.LocalLlmProvider])
def probe_local_llm() -> list[schemas.LocalLlmProvider]:
    """Detect running local OpenAI-compatible LLM servers on this machine."""
    return [schemas.LocalLlmProvider(**item) for item in settings.probe_local_llm()]


@app.post("/api/local-llm/pull")
def pull_local_llm(payload: dict) -> dict:
    """Download a model into the local Ollama instance."""
    model = str((payload or {}).get("model") or "").strip()
    try:
        return settings.pull_ollama_model(model)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except Exception as error:
        raise HTTPException(502, f"Не удалось скачать модель в Ollama: {error}") from error


@app.get("/api/local-llm/runner")
def local_llm_runner_status() -> dict:
    return local_llm_runner.status()


@app.post("/api/local-llm/runner/download")
def local_llm_runner_download() -> dict:
    return local_llm_runner.start_download()


@app.post("/api/local-llm/runner/start")
def local_llm_runner_start(payload: dict | None = None) -> dict:
    model_path = str((payload or {}).get("model_path") or "").strip()
    try:
        return local_llm_runner.start_server(model_path)
    except FileNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(502, str(error)) from error


@app.post("/api/local-llm/runner/stop")
def local_llm_runner_stop() -> dict:
    return local_llm_runner.stop_server()


def _parse_semver(tag: str) -> tuple[int, ...]:
    nums = []
    for part in tag.lstrip("v").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    return tuple(nums)


def _preferred_update_asset(assets: list[dict], platform: str | None = None) -> str | None:
    platform = platform or sys.platform
    suffixes = (".exe",) if platform == "win32" else (".dmg", ".zip") if platform == "darwin" else (".AppImage", ".deb")
    for suffix in suffixes:
        for asset in assets:
            if isinstance(asset, dict) and str(asset.get("name", "")).endswith(suffix):
                return str(asset.get("browser_download_url") or "") or None
    return None


@app.get("/api/app/update")
def check_app_update() -> dict:
    """Check GitHub Releases for a newer version of Protokol."""
    current = app_version()
    try:
        resp = httpx.get(
            "https://api.github.com/repos/aa-blinov/protokol/releases/latest",
            headers={"Accept": "application/vnd.github+json"},
            timeout=3.0,
        )
        if resp.status_code != 200:
            return {"current_version": current, "update_available": False}
        data = resp.json()
        latest_tag = str(data.get("tag_name") or "").strip()
        latest = latest_tag.lstrip("v")
        assets = data.get("assets") or []
        available = bool(latest) and _parse_semver(latest) > _parse_semver(current)
        return {
            "current_version": current,
            "latest_version": latest,
            "update_available": available,
            "release_url": data.get("html_url") or "",
            "download_url": _preferred_update_asset(assets) or data.get("html_url") or "",
        }
    except Exception:
        return {"current_version": current, "update_available": False}


@app.post("/api/ask", response_model=schemas.AskResponse)
def ask_across_meetings(request: schemas.AskRequest) -> schemas.AskResponse:
    """Answer a question across saved meetings with numbered source citations."""
    key = settings.current_key()
    base_url = settings.current_base_url()
    if not key and not settings.is_local_llm(base_url):
        raise HTTPException(503, "Ключ API не задан и локальная LLM не настроена")
    sessions_list = read_sessions()
    try:
        result = ask_mod.ask_meetings(
            request.question,
            sessions_list,
            api_key=key,
            model=request.model.strip() or settings.current_model(),
            base_url=base_url,
            session_ids=request.session_ids,
            folder=request.folder,
            mask_pii=masking_required(),
            masker=lambda text: mask(text, _spans(text)),
        )
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except LlmError as error:
        _note_llm_error(error)
        raise HTTPException(502, str(error)) from error
    _note_llm_success()
    audit.record("llm.ask", tokens_in=result.get("tokens_in"), tokens_out=result.get("tokens_out"))
    return schemas.AskResponse(**result)


@app.get("/api/calendar/upcoming")
def calendar_upcoming(url: str = "") -> dict:
    """Return upcoming events from configured ICS feed and/or macOS Calendar."""
    target = url.strip() or settings.calendar_ics_url()
    try:
        source, events = calendar_ics.combined_upcoming(target)
        return {"status": "ok" if (target or events) else "unconfigured", "source": source, "events": events}
    except Exception as error:
        raise HTTPException(502, f"Не удалось прочитать календарь: {error}") from error


@app.get("/api/calendar/day")
def calendar_day(date: str, url: str = "") -> dict:
    """Return calendar events for a specific ``YYYY-MM-DD`` day."""
    target = url.strip() or settings.calendar_ics_url()
    try:
        events = calendar_ics.events_for_day(date, target)
        return {"status": "ok", "date": date[:10], "events": events}
    except Exception as error:
        raise HTTPException(502, f"Не удалось прочитать календарь: {error}") from error


def _mcp_server_entry() -> dict[str, object]:
    if getattr(sys, "frozen", False):
        command = sys.executable
        args = ["--mcp"]
    else:
        command = sys.executable
        args = [str(Path(__file__).with_name("mcp_server.py"))]
    entry: dict[str, object] = {"command": command, "args": args}
    env_file = (os.getenv("PROTOKOL_ENV_FILE") or os.getenv("STTSHKA_ENV_FILE") or "").strip()
    if env_file:
        entry["env"] = {"PROTOKOL_ENV_FILE": env_file}
    return entry


def _mcp_target_paths() -> dict[str, Path]:
    home = Path.home()
    if sys.platform == "darwin":
        app_support = home / "Library" / "Application Support"
    elif sys.platform == "win32":
        app_support = Path(os.getenv("APPDATA") or (home / "AppData" / "Roaming"))
    else:
        app_support = Path(os.getenv("XDG_CONFIG_HOME") or (home / ".config"))
    opencode_dir = home / ".config" / "opencode"
    opencode_jsonc = opencode_dir / "opencode.jsonc"
    return {
        "claude-code": home / ".claude.json",
        "claude-desktop": app_support / "Claude" / "claude_desktop_config.json",
        "cursor": home / ".cursor" / "mcp.json",
        "codex": home / ".codex" / "config.toml",
        "opencode": opencode_jsonc if opencode_jsonc.is_file() else opencode_dir / "opencode.json",
        "agy": home / ".gemini" / "config" / "mcp_config.json",
        "windsurf": home / ".codeium" / "windsurf" / "mcp_config.json",
        "gemini-cli": home / ".gemini" / "settings.json",
        "vscode": app_support / "Code" / "User" / "mcp.json",
    }


def _strip_jsonc(text: str) -> str:
    """Strip //, /* */ comments and trailing commas for JSONC configs like opencode.jsonc."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _codex_toml_block(entry: dict[str, object]) -> str:
    lines = [
        "[mcp_servers.protokol]",
        f"command = {json.dumps(str(entry['command']), ensure_ascii=False)}",
        f"args = {json.dumps([str(a) for a in entry['args']], ensure_ascii=False)}",  # type: ignore[union-attr]
    ]
    env = entry.get("env")
    if isinstance(env, dict) and env:
        lines.append("")
        lines.append("[mcp_servers.protokol.env]")
        for k, v in env.items():
            lines.append(f"{k} = {json.dumps(str(v), ensure_ascii=False)}")
    return "\n".join(lines) + "\n"


def _opencode_entry(entry: dict[str, object]) -> dict[str, object]:
    out: dict[str, object] = {
        "type": "local",
        "command": [str(entry["command"]), *[str(a) for a in entry["args"]]],  # type: ignore[union-attr]
        "enabled": True,
    }
    env = entry.get("env")
    if isinstance(env, dict) and env:
        out["environment"] = env
    return out


def _vscode_entry(entry: dict[str, object]) -> dict[str, object]:
    out: dict[str, object] = {
        "type": "stdio",
        "command": str(entry["command"]),
        "args": [str(a) for a in entry["args"]],  # type: ignore[union-attr]
    }
    env = entry.get("env")
    if isinstance(env, dict) and env:
        out["env"] = env
    return out


def _is_mcp_connected(name: str, path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        raw = path.read_text(encoding="utf-8")
        if name == "codex":
            data = tomllib.loads(raw)
            servers = data.get("mcp_servers")
            return isinstance(servers, dict) and "protokol" in servers
        if name == "opencode":
            data = json.loads(_strip_jsonc(raw))
            mcp = data.get("mcp") if isinstance(data, dict) else None
            if not isinstance(mcp, dict):
                return False
            if "protokol" in mcp:
                return True
            nested = mcp.get("servers")
            return isinstance(nested, dict) and "protokol" in nested
        if name == "vscode":
            data = json.loads(raw)
            return isinstance(data, dict) and isinstance(data.get("servers"), dict) and "protokol" in data["servers"]
        data = json.loads(raw)
        return isinstance(data, dict) and isinstance(data.get("mcpServers"), dict) and "protokol" in data["mcpServers"]
    except (OSError, ValueError):
        return False


def _upsert_codex_toml(raw: str, block: str) -> str:
    # Remove any previous [mcp_servers.protokol] or [mcp_servers.protokol.*] sections while preserving user comments.
    lines = raw.splitlines(keepends=True)
    kept: list[str] = []
    skipping = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            skipping = section == "mcp_servers.protokol" or section.startswith("mcp_servers.protokol.")
        if not skipping:
            kept.append(line)
    body = "".join(kept).rstrip()
    return (body + "\n\n" + block) if body else block


@app.get("/api/mcp/config")
def mcp_client_config() -> dict[str, object]:
    """Return ready-to-paste MCP configs for Claude, Codex, Cursor, OpenCode, AGY, Windsurf, Gemini CLI, and VS Code."""
    entry = _mcp_server_entry()
    cmd = str(entry["command"])
    args = " ".join(str(a) for a in entry["args"])  # type: ignore[union-attr]
    return {
        "mcpServers": {"protokol": entry},
        "claude_cli": f'claude mcp add --scope user protokol -- "{cmd}" {args}',
        "codex_cli": f'codex mcp add protokol -- "{cmd}" {args}',
        "agy_cli": f'agy mcp add protokol -- "{cmd}" {args}',
        "gemini_cli": f'gemini mcp add -s user protokol "{cmd}" {args}',
        "codex_toml": _codex_toml_block(entry).strip(),
        "opencode_json": {"mcp": {"protokol": _opencode_entry(entry)}},
        "vscode_json": {"servers": {"protokol": _vscode_entry(entry)}},
    }


@app.get("/api/mcp/install")
def mcp_install_status() -> dict[str, bool]:
    return {name: _is_mcp_connected(name, path) for name, path in _mcp_target_paths().items()}


@app.post("/api/mcp/install")
def mcp_install(payload: dict | None = None) -> dict[str, object]:
    """Register Protokol MCP in Claude Code, Claude Desktop, Cursor, Codex, OpenCode, or AGY."""
    target = str((payload or {}).get("target") or "claude-code").strip()
    paths = _mcp_target_paths()
    if target not in paths:
        raise HTTPException(400, f"Неизвестный клиент: {target}")
    path = paths[target]
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = _mcp_server_entry()

    if target == "codex":
        raw = path.read_text(encoding="utf-8") if path.is_file() else ""
        path.write_text(_upsert_codex_toml(raw, _codex_toml_block(entry)), encoding="utf-8")
        return {"ok": True, "target": target, "path": str(path)}

    data: dict = {}
    if path.is_file():
        try:
            raw = path.read_text(encoding="utf-8")
            loaded = json.loads(_strip_jsonc(raw) if target == "opencode" else raw)
            if isinstance(loaded, dict):
                data = loaded
        except ValueError as err:
            raise HTTPException(400, f"Некорректный JSON в {path}: {err}") from err

    if target == "opencode":
        mcp = data.setdefault("mcp", {})
        if not isinstance(mcp, dict):
            mcp = {}
            data["mcp"] = mcp
        mcp["protokol"] = _opencode_entry(entry)
    elif target == "vscode":
        servers = data.setdefault("servers", {})
        if not isinstance(servers, dict):
            servers = {}
            data["servers"] = servers
        servers["protokol"] = _vscode_entry(entry)
    else:
        servers = data.setdefault("mcpServers", {})
        if not isinstance(servers, dict):
            servers = {}
            data["mcpServers"] = servers
        servers["protokol"] = entry

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "target": target, "path": str(path)}


@app.post("/mcp")
def mcp_endpoint(payload: dict) -> Response:
    """Local MCP JSON-RPC 2.0 endpoint for Claude Desktop, Cursor, or local agents."""
    reply = mcp_server.handle_jsonrpc(
        payload,
        load_sessions=read_sessions,
        save_sessions=lambda sessions: write_sessions(sessions),
        load_folders=read_folders,
        mutate_sessions=mcp_server._default_mutate_sessions,
    )
    if reply is None:
        return Response(status_code=204)
    return Response(content=json.dumps(reply, ensure_ascii=False), media_type="application/json")


# On-device models: the speech and masking models the app fetches on first use. The
# provider's model list above is about the language model; these are about this Mac.
_fetch_cancel: Event | None = None


def _model_line(stage: str, payload: dict) -> str:
    return json.dumps({"stage": stage, **messages.translated(payload)}, ensure_ascii=False) + "\n"


@app.get("/api/local-models")
def local_models() -> dict:
    # The titles and the descriptions are words for the person; the ids, the
    # folders and the file names are not, and stay as they are.
    items = [
        {
            **item,
            "title": messages.translate(item.get("title", "")),
            "description": messages.translate(item.get("description", "")),
        }
        for item in model_store.status()
    ]
    return {
        "ready": model_store.is_ready(items),
        "allowed": config.POLICY.allow_model_download,
        "folder": str(model_store.root()),
        "active_stt": settings.current_stt_model(),
        "models": items,
    }


@app.post("/api/local-models/stt")
def select_stt_model(payload: dict | None = None) -> dict:
    """Switch the active STT model from the catalog."""
    global _stt
    model_id = str((payload or {}).get("id") or "").strip()
    valid_ids = {s.id for s in model_store.MODELS if s.group == "stt"}
    if model_id not in valid_ids:
        raise HTTPException(400, f"Неизвестная STT-модель: {model_id}")
    settings.save_stt_model(model_id)
    _reset_stt()
    return {"ok": True, "active_stt": model_id}


@app.post("/api/stt/remote/check")
def check_remote_stt(payload: dict | None = None) -> dict:
    """Ask the remote service what it can do, and prove the key works.

    No recording is uploaded: an upload is what the person has not agreed to yet,
    and a silent second would still be a recording of nothing. The models list is
    the cheapest honest check a transcription API offers.
    """
    global _remote, _remote_key
    data = payload or {}
    url = str(data.get("url") or settings.current_stt_remote_url()).strip()
    model = str(data.get("model") or settings.current_stt_remote_model()).strip()
    key = str(data.get("key") or "").strip() or settings.current_stt_remote_key()
    provider = str(data.get("provider") or settings.current_stt_remote_provider()).strip().lower()
    if provider not in settings.STT_REMOTE_PROVIDERS:
        raise HTTPException(400, "Сервис распознавания: openai, deepgram или elevenlabs.")
    if not url:
        raise HTTPException(400, "Укажите адрес сервиса распознавания.")
    try:
        client = RemoteStt(api_key=key, base_url=url, model=model or "probe", provider=provider)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    try:
        models = client.models()
    except RemoteSttError as error:
        return {"ok": False, "detail": str(error), "models": []}
    if not models:
        # A service with no catalogue answers this call with something else -- Deepgram
        # lists projects, not models -- and a 200 is the whole point: the address and
        # the key are right.
        return {"ok": True, "detail": "Сервис ответил, ключ принят.", "models": []}
    return {
        "ok": True,
        "detail": f"Сервис ответил, моделей в каталоге: {len(models)}",
        "models": models[:200],
    }


@app.post("/api/local-models/download")
def download_local_models(request: schemas.LocalModelsRequest | None = None) -> StreamingResponse:
    """Fetch the chosen models, the required ones by default, as NDJSON progress lines."""
    global _fetch_cancel
    if not config.POLICY.allow_model_download:
        raise HTTPException(403, "Загрузка моделей запрещена политикой организации.")
    ids = (request.ids if request and request.ids else None) or model_store.required_ids()
    if not model_store.lock.acquire(blocking=False):
        raise HTTPException(409, "Загрузка уже идёт.")
    cancel = Event()
    _fetch_cancel = cancel

    def stream():
        global _diarizer, _diarizer_checked, _fetch_cancel
        try:
            for event in model_store.download(ids, cancel):
                yield _model_line("progress", event)
            # A failed diarizer look-up is remembered until restart. Forget it, so the
            # models that just arrived are used from the next analysis on.
            _diarizer, _diarizer_checked = None, False
            yield _model_line("done", {})
        except model_store.Cancelled as error:
            yield _model_line("cancelled", {"message": str(error)})
        except model_store.ModelError as error:
            yield _model_line("error", {"message": str(error)})
        except Exception:  # noqa: BLE001 - keep the stream well-formed for the UI
            log.exception("model download failed")
            yield _model_line("error", {"message": "Не удалось загрузить модели. Попробуйте позже."})
        finally:
            _fetch_cancel = None
            model_store.lock.release()

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/api/local-models/cancel")
def cancel_local_models() -> dict:
    if _fetch_cancel is None or _fetch_cancel.is_set():
        return {"cancelled": False}
    _fetch_cancel.set()
    return {"cancelled": True}


@app.delete("/api/local-models/{model_id}")
def delete_local_model(model_id: str) -> dict:
    diagnostics.enter_stage("models")
    # A model that is loaded keeps its files open; removing them now would leave the
    # app half-working until a restart, so the request waits for the person to restart.
    active_stt = settings.current_stt_model()
    in_use = {
        active_stt: _stt is not None,
        "pii": _ner is not None,
        "diarization": _diarizer is not None,
    }
    if in_use.get(model_id):
        raise HTTPException(409, "Модель сейчас используется. Закройте приложение и попробуйте снова.")
    if not model_store.lock.acquire(blocking=False):
        raise HTTPException(409, "Сейчас идёт загрузка моделей.")
    try:
        freed = model_store.delete(model_id)
    except model_store.ModelError as error:
        raise HTTPException(404, str(error)) from error
    finally:
        model_store.lock.release()
    return {"freed": freed}


_DICTATION_PRESETS: dict[str, str] = {
    "clean": "Исправь опечатки, пунктуацию и расставь абзацы. Сохраняй точный смысл и не добавляй ничего от себя. Верни только готовый текст.",
    "message": "Оформи диктовку как короткое, вежливое и чёткое сообщение для рабочего чата или письма. Верни только готовый текст.",
    "task": "Преврати диктовку в чёткую формулировку задачи: заголовок и короткий список пунктов, если их несколько. Верни только готовый текст.",
}
_dictations_lock = Lock()


def _dictations_path() -> Path:
    return _sessions_path().with_name("dictation_history.json")


def _read_dictations() -> list[dict]:
    path = _dictations_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _record_dictation(text: str, raw_text: str, duration: float, preset: str) -> dict | None:
    if not text:
        return None
    entry = {
        "id": uuid.uuid4().hex[:12],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "duration": round(duration, 2),
        "text": text,
        "raw_text": raw_text,
        "preset": preset,
    }
    with _dictations_lock:
        items = _read_dictations()
        items.insert(0, entry)
        storage.write_private(_dictations_path(), json.dumps(items[:1000], ensure_ascii=False, indent=2) + "\n")
    return entry


def _merge_intervals(intervals: list[tuple[int, int]], total_len: int, pad: int) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(intervals):
        s = max(0, start - pad)
        e = min(total_len, end + pad)
        if e <= s:
            continue
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def _trim_dictation_vad(samples: np.ndarray) -> np.ndarray:
    """Keep only speech regions so silence does not trigger ASR hallucinations."""
    if len(samples) == 0:
        return samples
    pad = int(0.15 * TARGET_SAMPLE_RATE)
    diarizer = get_diarizer()
    if diarizer is not None:
        segments = diarizer.speech_segments(samples)
        intervals = [(int(s * TARGET_SAMPLE_RATE), int(e * TARGET_SAMPLE_RATE)) for s, e in segments]
    else:
        frame = int(0.03 * TARGET_SAMPLE_RATE)
        if len(samples) < frame:
            return samples
        n_frames = len(samples) // frame
        rms = np.sqrt(np.mean(samples[: n_frames * frame].reshape(n_frames, frame).astype(np.float32) ** 2, axis=1))
        noise_floor = float(np.percentile(rms, 20)) if len(rms) > 0 else 0.0
        threshold = max(180.0, noise_floor * 2.5)
        intervals = [(i * frame, (i + 1) * frame) for i, val in enumerate(rms) if val >= threshold]
    merged = _merge_intervals(intervals, len(samples), pad)
    if not merged:
        return np.empty(0, dtype=samples.dtype)
    return np.concatenate([samples[s:e] for s, e in merged])


def _apply_dictation_preset(raw_text: str, preset: str) -> str:
    if preset == "custom":
        instruction = settings.current_dictation_custom_prompt().replace("\\n", "\n").strip()
    else:
        instruction = _DICTATION_PRESETS.get(preset)
    if not instruction or not raw_text.strip():
        return raw_text
    diagnostics.enter_stage("llm")
    try:
        if masking_required():
            service = get_pipeline()
            document = service.mask(raw_text)
            system = f"{llm.SAFETY_PREFIX}\n{instruction}"
            res = service.complete(
                document,
                pipeline.CompletionRequest(model=settings.current_model(), system=system),
            )
            return unmask(res.reply, document.entity_map).strip() or raw_text
        res = get_llm().complete(raw_text, settings.current_model(), system=instruction)
        return res.reply.strip() or raw_text
    except Exception:
        log.exception("dictation preset failed; falling back to raw text")
        return raw_text


@app.post("/api/dictate")
def dictate_audio(audio: UploadFile = File(...), preset: str = Form(default="")) -> dict:
    """Fast local speech-to-text for global hotkey dictation (runs in threadpool, non-blocking).

    Dictation is always on-device. The remote engine is a decision about meeting
    files, not a standing permission to stream the room through a global hotkey.
    """
    data = _read_audio_upload_sync(audio, config.MAX_DICTATION_UPLOAD_BYTES)
    if not data:
        raise HTTPException(400, "Пустая запись диктовки.")
    suffix = Path(audio.filename or "dictation.webm").suffix or ".webm"
    chosen_preset = preset.strip().lower() or settings.current_dictation_preset()
    try:
        stt_engine = get_local_stt()
        if settings.dictation_vad():
            samples = stt_engine.decode(data)
            duration = len(samples) / TARGET_SAMPLE_RATE
            speech = _trim_dictation_vad(samples)
            if len(speech) < int(0.1 * TARGET_SAMPLE_RATE):
                return {
                    "text": "",
                    "raw_text": "",
                    "duration": round(duration, 2),
                    "preset": chosen_preset,
                    "id": None,
                }
            raw_text = stt_engine.transcribe_samples(speech)
        else:
            raw_text, duration = stt_engine.transcribe(data, suffix)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    raw_clean = raw_text.strip()
    final_text = _apply_dictation_preset(raw_clean, chosen_preset)
    saved = _record_dictation(final_text, raw_clean, duration, chosen_preset)
    return {
        "text": final_text,
        "raw_text": raw_clean,
        "duration": round(duration, 2),
        "preset": chosen_preset,
        "id": saved["id"] if saved else None,
    }


@app.get("/api/dictations")
def list_dictations() -> dict:
    return {"items": _read_dictations()}


@app.post("/api/dictations/restore")
def restore_dictation(entry: dict) -> dict:
    item_id = str(entry.get("id") or "").strip()
    text = str(entry.get("text") or "").strip()
    if not item_id or not text:
        raise HTTPException(400, "Некорректная запись для восстановления.")
    restored = {
        "id": item_id,
        "created_at": str(entry.get("created_at") or datetime.now(timezone.utc).isoformat()),
        "duration": float(entry.get("duration") or 0.0),
        "text": text,
        "raw_text": str(entry.get("raw_text") or text),
        "preset": str(entry.get("preset") or "none"),
    }
    with _dictations_lock:
        items = [item for item in _read_dictations() if item.get("id") != item_id]
        items.append(restored)
        items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        storage.write_private(_dictations_path(), json.dumps(items[:1000], ensure_ascii=False, indent=2) + "\n")
    return {"ok": True, "item": restored}


@app.delete("/api/dictations/{item_id}")
def delete_dictation(item_id: str) -> dict:
    with _dictations_lock:
        items = _read_dictations()
        kept = [item for item in items if item.get("id") != item_id]
        storage.write_private(_dictations_path(), json.dumps(kept, ensure_ascii=False, indent=2) + "\n")
    return {"ok": True}


@app.delete("/api/dictations")
def clear_dictations() -> dict:
    with _dictations_lock:
        storage.write_private(_dictations_path(), "[]\n")
    return {"ok": True}


@app.get("/api/sounds")
def read_sounds() -> dict:
    """The sets, the files of the person's own, and the pair in force."""
    diagnostics.enter_stage("sounds")
    return sounds.state_out()


@app.post("/api/sounds/theme")
def save_sound_theme(payload: dict) -> dict:
    """Set both cues to one set, so the start and its end stay one family."""
    theme = str(payload.get("theme") or "").strip().lower()
    if theme not in (*sounds.SET_IDS, sounds.CUSTOM, sounds.NONE):
        raise HTTPException(400, "Неизвестный набор звуков.")
    sounds.save_theme(theme)
    return sounds.state_out()


@app.post("/api/sounds/cue")
def save_sound_cue(payload: dict) -> dict:
    """Set one cue: a set, a file of the person's own, or silence."""
    slot = str(payload.get("slot") or "").strip()
    value = str(payload.get("value") or "").strip()
    try:
        sounds.save_cue(slot, value)
    except ValueError as err:
        raise HTTPException(400, str(err))
    return sounds.state_out()


@app.post("/api/sounds/upload")
def upload_sound(file: UploadFile = File(...)) -> dict:
    """Keep a WAV of the person's own beside the settings file."""
    diagnostics.enter_stage("sounds")
    data = file.file.read(sounds.MAX_UPLOAD_BYTES + 1)
    try:
        return sounds.add_custom(file.filename or "", data)
    except ValueError as err:
        raise HTTPException(400, str(err))


@app.get("/api/sounds/custom/{name}")
def read_sound(name: str) -> FileResponse:
    path = sounds.custom_path(name)
    if path is None:
        raise HTTPException(404, "Такого звука нет.")
    return FileResponse(path, media_type="audio/wav")


@app.delete("/api/sounds/custom/{name}")
def delete_sound(name: str) -> dict:
    """Delete a sound of the person's own; a cue that used it falls back."""
    try:
        sounds.remove_custom(name)
    except ValueError as err:
        raise HTTPException(404, str(err))
    return sounds.state_out()


@app.get("/api/audit")
def read_audit() -> dict:
    return {"items": audit.read()}


@app.get("/api/logs")
def read_problems() -> dict:
    """What went wrong and what to do, not a tail of log lines.

    The file holds the chatter and is rotated; this holds the records a person can
    act on, with the stage they came from and the run they belong to.
    """
    return messages.translated(diagnostics.snapshot())


@app.get("/api/diagnostics/resources")
def read_resources() -> dict:
    """Load and footprint, for the diagnostics block.

    A slow run is usually the machine, and the interface can say so instead of
    leaving the person to guess why the same file took twice as long today.
    """
    return diagnostics.resources()


@app.get("/api/llm/privacy")
def llm_privacy(url: str = "") -> dict:
    """Is this address a server on this machine, and does it look like one at all.

    The status line under the address field asks this on every keystroke: a typo
    in a host name used to surface only when a whole transcription had already run.
    """
    raw = (url or "").strip() or settings.current_base_url()
    parsed = urlparse(raw if "//" in raw else f"//{raw}")
    host = (parsed.hostname or "").lower()
    local = settings.is_local_llm(raw)
    if not raw:
        return {"url": raw, "local": False, "valid": False, "message": messages.translate("Адрес не задан")}
    if not host or (not parsed.port and "." not in host and not local):
        return {"url": raw, "local": local, "valid": False, "message": messages.translate("Это не похоже на адрес сервера")}
    if parsed.scheme and parsed.scheme not in ("http", "https"):
        return {"url": raw, "local": local, "valid": False, "message": messages.translate("Поддерживаются только http и https")}
    if local:
        return {
            "url": raw,
            "local": True,
            "valid": True,
            "message": messages.translate("Локальный сервер: запрос не уходит из машины"),
        }
    return {
        "url": raw,
        "local": False,
        "valid": True,
        "message": messages.translate("Внешний сервис: уходит только маскированный текст"),
    }


@app.get("/api/logs/report")
def read_report() -> Response:
    """One redacted text block to paste wherever support is being asked."""
    return Response(content=diagnostics.report(), media_type="text/plain; charset=utf-8")


@app.get("/api/privacy", response_class=PlainTextResponse)
def privacy_policy() -> PlainTextResponse:
    """The policy is public inside the app; it contains no user data."""
    candidates = []
    if getattr(sys, "_MEIPASS", None):
        candidates.append(Path(sys._MEIPASS) / "PRIVACY.md")
    candidates.append(Path(__file__).resolve().parents[1] / "docs" / "PRIVACY.md")
    for path in candidates:
        if path.is_file():
            return PlainTextResponse(path.read_text(encoding="utf-8"))
    return PlainTextResponse("Privacy policy: contact the application owner.", media_type="text/plain")


@app.get("/api/health")
def health() -> dict:
    _purge_orphan_audio()
    Stt.cleanup_temp_files()
    return {
        "stt": (config.GIGAAM_DIR / "config.json").is_file(),
        "ner": (config.PII_NER_DIR / "model.optimized.fp16.onnx").is_file(),
        "diarization": (config.DIARIZATION_SEG_DIR / "model.onnx").is_file()
        and config.DIARIZATION_EMB_PATH.is_file(),
        "llm_configured": bool(settings.current_key() or settings.is_local_llm()),
        "providers": config.ort_providers(),
        # Requested providers above can include CoreML while onnxruntime actually
        # fell back to CPU; only the loaded session knows the truth. Null until the
        # first /api/mask — /api/transcribe loads STT and never touches this one.
        "ner_provider": _ner.active_provider if _ner is not None else None,
        "web": config.WEB_DIST_DIR.is_dir(),
        "license": licensing.status() if config.LICENSING_ENABLED else None,
        "policy": {"managed": config.POLICY.present, "errors": list(config.POLICY.errors)},
        "filevault": storage.filevault_enabled(),
        "retention_days": settings.retention_days(),
    }


@app.get("/api/license")
def read_license() -> dict:
    """Trial, licensed or expired, with the customer and the days left."""
    return licensing.status()


@app.post("/api/license")
def install_license(request: schemas.LicenceActivate) -> dict:
    """Install a licence file. It is refused unless its signature checks out."""
    try:
        state = licensing.activate(request.text)
    except licensing.LicenceError as error:
        raise HTTPException(400, str(error)) from error
    audit.record("license.activated", seats=state.get("seats"))
    return state


#: The number in `web/package.json` when this file was last released with it. The shell
#: sets `PROTOKOL_VERSION` in the bundle and the file beside it is read in a checkout, so
#: this is the last resort -- and a test keeps it equal to the packages, because a version
#: that lags behind makes the update banner lie about what is installed.
APP_VERSION_FALLBACK = "1.4.0"


def app_version() -> str:
    """The version this process reports, from the shell, the checkout or the constant."""
    raw = (os.getenv("PROTOKOL_VERSION") or "").strip()
    if raw:
        return raw
    try:
        package = Path(__file__).resolve().parents[1] / "web" / "package.json"
        return str(json.loads(package.read_text(encoding="utf-8"))["version"]).strip()
    except (OSError, ValueError, KeyError):
        return APP_VERSION_FALLBACK


def readable_audio_error(message: str) -> str:
    """A decode failure in words that name the way out.

    "Cannot decode audio: Invalid data found when processing input" is what the
    decoder says, and it tells the person nothing about what to do next. The file
    is usually fine and the container is unusual: re-saving it as .m4a or .mp3 is
    one step in QuickTime, Voice Memos or any messenger.
    """
    if "recording is longer than" in message:
        return "Запись слишком длинная. Разделите её на части и загрузите по отдельности."
    if "Cannot decode audio" in message or "no samples" in message:
        return (
            "Этот файл не читается как звук. Поддерживаются: "
            + ", ".join(AUDIO_FORMATS)
            + ". Если запись из мессенджера или диктофона, сохраните её заново в .m4a или .mp3 — "
            "и пришлите этот файл."
        )
    return message


@app.get("/api/formats")
def read_formats() -> dict:
    """What the drop zone accepts, and what to do with the rest."""
    return {
        "audio": list(AUDIO_FORMATS),
        "note": "Любой файл, где есть дорожка звука. Видео тоже подходит: звук из него берётся отдельно.",
    }


@app.post("/api/transcribe", response_model=schemas.TranscribeResponse)
async def transcribe(file: UploadFile = File(...)) -> schemas.TranscribeResponse:
    audio = await _read_audio_upload(file, config.MAX_AUDIO_UPLOAD_BYTES)
    if not audio:
        raise HTTPException(400, "Empty file")
    try:
        # Validate and decode before loading a model. A malformed file should be a
        # 400 even on a machine where the recogniser has not been downloaded yet.
        samples = Stt.decode(audio)
        result = get_pipeline(get_stt()).transcribe_samples(samples)
    except ValueError as error:
        raise HTTPException(400, readable_audio_error(str(error))) from error
    return schemas.TranscribeResponse(text=result.text, duration_sec=round(result.duration_sec, 2))


@app.post("/api/transcribe/live")
async def transcribe_live_chunk(
    file: UploadFile = File(...),
    dual_channel: bool = Form(False),
) -> dict:
    """Lightweight chunk transcription for live captions during recording."""
    audio = await _read_audio_upload(file, config.MAX_LIVE_CHUNK_BYTES)
    if not audio:
        return {"turns": []}
    # Live captions stay on this Mac even with remote recognition on: the recording
    # of a meeting would otherwise stream out of the room second by second.
    stt = get_local_stt()
    turns: list[dict[str, str]] = []
    try:
        if dual_channel:
            left, right = Stt.decode_stereo(audio)
            if len(left) > 0 and Stt.has_signal(left):
                txt = stt.transcribe_samples(left).strip()
                if txt:
                    turns.append({"speaker": "Вы", "text": txt})
            if len(right) > 0 and Stt.has_signal(right):
                txt = stt.transcribe_samples(right).strip()
                if txt:
                    turns.append({"speaker": "Собеседник", "text": txt})
        else:
            samples = Stt.decode(audio)
            if len(samples) > 0 and Stt.has_signal(samples):
                txt = stt.transcribe_samples(samples).strip()
                if txt:
                    turns.append({"speaker": "Речь", "text": txt})
    except ValueError:
        return {"turns": []}
    return {"turns": turns}


@app.post("/api/retranscript", response_model=schemas.RetranscriptResponse)
def retranscript(request: schemas.RetranscriptRequest) -> schemas.RetranscriptResponse:
    """Rebuild the dialogue after a turn was corrected by hand.

    Recognition gets names and numbers wrong, and the person reading the transcript
    is the one who knows the truth. A correction must not become a way around the
    masking, so the masked text is rebuilt here from the edited turns instead of
    being carried over from before the edit: a name added by hand is masked exactly
    like a name the model heard.
    """
    # An empty turn is a turn the person deleted: it leaves the dialogue entirely,
    # and the surviving turns keep their own times and labels.
    kept = [turn for turn in request.turns if turn.text.strip()]
    turns = [(turn.speaker, turn.start, turn.text.strip()) for turn in kept]
    labels = [turn.label for turn in kept]
    transcript, offsets = build_dialogue(turns, labels)
    result = mask(transcript, _spans(transcript))
    segments = [
        schemas.SpeakerSegment(
            speaker=turn.speaker,
            label=turn.label,
            start=turn.start,
            end=turn.end,
            text=turn.text.strip(),
            offset=offsets[index],
        )
        for index, turn in enumerate(kept)
    ]
    return schemas.RetranscriptResponse(
        transcript=transcript,
        masked_text=result.masked_text,
        entity_map=result.entity_map,
        entities=_entities_out(result),
        segments=segments,
    )


@app.post("/api/rediarize", response_model=schemas.RediarizeResponse)
def rediarize(request: schemas.RediarizeRequest) -> schemas.RediarizeResponse:
    """Redistribute saved transcript words over newly detected speaker turns."""
    sessions_list = read_sessions()
    session = next((item for item in sessions_list if str(item.get("id", "")) == request.session_id), None)
    if session is None:
        raise HTTPException(404, "Запись не найдена")
    old = session.get("analysis")
    if not isinstance(old, dict):
        raise HTTPException(404, "Расшифровка записи не найдена")
    cache_key = str(old.get("cache_key", ""))
    path = _find_audio(cache_key)
    if path is None:
        raise HTTPException(404, "Аудиозапись не найдена")
    diarizer = get_diarizer()
    if diarizer is None:
        raise HTTPException(503, "Модели определения говорящих недоступны")

    from dialogue import Word

    def as_segment(raw: object) -> dict:
        if isinstance(raw, dict):
            return raw
        if hasattr(raw, "model_dump"):
            return raw.model_dump()
        return vars(raw)

    def speaker_id(segment: dict) -> int:
        try:
            return int(segment.get("speaker", 0))
        except (TypeError, ValueError):
            return 0

    def is_mic_segment(segment: dict, dual: bool = False) -> bool:
        label = str(segment.get("label") or "")
        speaker = speaker_id(segment)
        return speaker >= 100 or label == "Вы" or label.startswith("У микрофона") or (dual and speaker == 0)

    source_segments = request.segments if request.segments is not None else (old.get("segments") or [])
    source_transcript = request.transcript if request.transcript is not None else str(old.get("transcript", ""))
    source_duration = request.duration_sec if request.duration_sec is not None else float(old.get("duration_sec", 0.0))
    dual_channel = request.dual_channel if request.dual_channel is not None else old.get("dual_channel")
    original_segments = [as_segment(raw) for raw in source_segments]
    if not original_segments:
        original_segments = [{
            "speaker": 0, "label": None, "start": 0.0,
            "end": source_duration,
            "text": source_transcript,
        }]

    # The saved transcript has no word timings, so interpolate them inside each
    # existing turn. The words themselves stay unchanged; only the speaker
    # boundaries are recomputed from the saved audio.
    source_words: list[tuple[dict, Word]] = []
    for segment in original_segments:
        pieces = str(segment.get("text", "")).split()
        start, end = float(segment.get("start", 0)), float(segment.get("end", 0))
        step = max(0.0, end - start) / max(1, len(pieces))
        for index, piece in enumerate(pieces):
            source_words.append((segment, Word(piece, start + index * step, start + (index + 1) * step)))

    try:
        audio = path.read_bytes()
        _left, right = Stt.decode_stereo(audio)
        # Newer sessions carry the flag, so renaming «Вы» cannot turn a two-channel
        # meeting into mono. Older sessions fall back to the channel samples and the
        # structural microphone labels.
        dual = bool(dual_channel) if dual_channel is not None else any(
            is_mic_segment(s) for s in original_segments
        )
        started = time.perf_counter()
        if dual:
            remote_items = [(s, w) for s, w in source_words if not is_mic_segment(s, dual=True)]
            if not remote_items:
                raise HTTPException(400, "В записи нет речи собеседников для перераспределения")
            turns = diarizer.diarize(right, speakers=request.speakers)
            right_turns = [(turn.speaker + 1, turn.start, turn.end) for turn in turns]
            if not right_turns:
                right_turns = [(1, 0.0, source_duration)]
            reassigned = assign_words_to_turns([w for _, w in remote_items], right_turns)
            rebuilt = [
                (speaker_id(s), float(s.get("start", 0)), float(s.get("end", 0)), str(s.get("text", "")), s.get("label"))
                for s in original_segments if is_mic_segment(s, dual=True)
            ]
            rebuilt.extend(
                (speaker, a, b, text, f"Собеседник {speaker}")
                for speaker, a, b, text in reassigned
            )
        else:
            samples = Stt.decode(audio)
            turns = diarizer.diarize(samples, speakers=request.speakers)
            turn_spans = [(turn.speaker, turn.start, turn.end) for turn in turns]
            if not turn_spans and source_words:
                turn_spans = [(0, 0.0, source_duration)]
            reassigned = assign_words_to_turns([w for _, w in source_words], turn_spans)
            rebuilt = [(speaker, a, b, text, None) for speaker, a, b, text in reassigned]
        elapsed = round(time.perf_counter() - started, 2)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - a failed redistribution must leave history untouched
        log.exception("speaker redistribution failed")
        raise HTTPException(500, f"Не удалось перераспределить говорящих: {exc}") from exc

    rebuilt.sort(key=lambda item: (item[1], item[0]))
    dialogue_turns = [(speaker, start, text) for speaker, start, _end, text, _label in rebuilt]
    labels = [label for *_rest, label in rebuilt]
    transcript, offsets = build_dialogue(dialogue_turns, labels)
    masked = mask(transcript, _spans(transcript))
    analysis = dict(old)
    analysis.update(
        transcript=transcript,
        masked_text=masked.masked_text,
        entity_map=masked.entity_map,
        entities=[entity.model_dump() for entity in _entities_out(masked)],
        segments=[schemas.SpeakerSegment(speaker=s, label=label, start=start, end=end,
                                         text=text, offset=offsets[i]).model_dump()
                  for i, (s, start, end, text, label) in enumerate(rebuilt)],
        timings={**old.get("timings", {}), "diarize": elapsed},
        dual_channel=dual,
        cached=False,
    )
    summaries = session.get("summaries") or {}
    summary_stale = bool(summaries)
    # History is saved by the browser through its existing serialized queue. Writing
    # the whole list again from this slower request could purge audio for a recording
    # added while diarization was running.
    return schemas.RediarizeResponse(analysis=schemas.AnalysisResult(**analysis), summary_stale=summary_stale)


@app.post("/api/mask", response_model=schemas.MaskResponse)
def mask_text(request: schemas.MaskRequest) -> schemas.MaskResponse:
    spans = _spans(request.text)
    result = mask(request.text, spans)
    return schemas.MaskResponse(
        masked_text=result.masked_text,
        entity_map=result.entity_map,
        entities=_entities_out(result),
    )


def _analyse(
    audio: bytes,
    suffix: str,
    speakers: int | None = None,
    diarize: bool = True,
    dual_channel: bool = False,
    diarize_mic: bool = False,
):
    """Transcribe, split by speaker, mask -- everything except the summary.

    A generator: yields ``(stage, pct, message)`` while the work happens and
    finishes with a ``payload`` instead. The browser needs those lines, because
    transcription alone takes about thirty seconds for a twenty-minute
    recording and a frozen spinner for half a minute reads as a hang.

    ``speakers`` is the participant count the person gave, or ``None`` for the
    automatic count. It is part of the cache key, so the two never answer for each other.

    ``diarize`` False switches speaker separation off for this recording. The speaker
    model is then not loaded at all, and the count is dropped with it.

    ``dual_channel`` True treats stereo channels as two separate speakers: left is
    the microphone ("Вы") and right is system audio ("Собеседник").

    The result is cached under the digest of the audio, so a second summary of
    the same recording -- a different focus, a tweaked instruction -- costs
    nothing but the model call itself.
    """
    if not diarize:
        # The count only steers the diarizer, so without it the key must not split on it.
        speakers = None
    key = analysis_cache.key_for(
        audio,
        suffix,
        speakers,
        diarize,
        dual_channel=dual_channel,
        diarize_mic=diarize_mic,
        mask_pii=masking_required(),
        engine=stt_engine(),
        engine_model=_stt_engine_model(),
    )
    cached = analysis_cache.get(key)
    if cached is not None:
        _save_audio(key, suffix, audio)
        yield ("done", 100, "Расшифровка уже готова", {**cached, "cached": True})
        return

    started = time.perf_counter()
    yield (
        "transcribe",
        5,
        "Распознавание на удалённом сервисе: запись уходит с этого компьютера"
        if stt_engine() == "remote"
        else "Транскрибация аудио",
        None,
    )
    stt = get_stt()
    timings: dict[str, float] = {}
    segments: list[schemas.SpeakerSegment] = []

    if dual_channel:
        left, right = Stt.decode_stereo(audio)
        duration = max(len(left), len(right)) / TARGET_SAMPLE_RATE
        raw_turns: list[tuple[int, str, float, float, str]] = []

        def recognize_channel_words(ch_samples: np.ndarray, title: str, base_pct: int, span_pct: int):
            chunks = stt.word_chunks(ch_samples)
            words = []
            offset = 0.0
            yield ("words", base_pct, f"Распознавание: {title}", None)
            for number, chunk in enumerate(chunks, start=1):
                words.extend(stt.words_in_chunk(chunk, offset))
                offset += len(chunk) / TARGET_SAMPLE_RATE
                yield (
                    "words",
                    base_pct + round(span_pct * number / len(chunks)),
                    f"Распознавание ({title}): фрагмент {number} из {len(chunks)}",
                    None,
                )
            return words

        if len(left) > 0 and Stt.has_signal(left):
            left_turns = []
            if diarize and diarize_mic:
                diarizer = get_diarizer()
                if diarizer is not None:
                    yield ("diarize", 9, "Определение говорящих у микрофона", None)
                    diarize_started = time.perf_counter()
                    try:
                        left_turns = diarizer.diarize(left)
                        timings["diarize_mic"] = round(time.perf_counter() - diarize_started, 2)
                    except Exception as exc:
                        log.warning("Left-channel diarization failed, falling back to single local label: %s", exc)
                        left_turns = []
            left_words = yield from recognize_channel_words(left, "микрофон", 10, 17)
            added_left = False
            if len({turn.speaker for turn in left_turns}) > 1:
                attributed = assign_words_to_turns(
                    left_words, [(turn.speaker + 1, turn.start, turn.end) for turn in left_turns]
                )
                for spk, start, end, turn_text in attributed:
                    turn_text = turn_text.strip()
                    if turn_text:
                        raw_turns.append((100 + spk, f"У микрофона {spk}", start, end, turn_text))
                        added_left = True
            if not added_left:
                for spk, start, end, turn_text in words_to_turns(left_words, 0):
                    turn_text = turn_text.strip()
                    if turn_text:
                        raw_turns.append((spk, "Вы", start, end, turn_text))

        if len(right) > 0 and Stt.has_signal(right):
            diarizer = get_diarizer() if diarize else None
            right_turns = []
            if diarizer is not None:
                yield ("diarize", 27, "Определение собеседников", None)
                diarize_started = time.perf_counter()
                try:
                    right_turns = diarizer.diarize(right, speakers=speakers)
                    timings["diarize"] = round(time.perf_counter() - diarize_started, 2)
                except Exception as exc:
                    log.warning("Right-channel diarization failed, falling back to single remote label: %s", exc)
                    right_turns = []
            right_words = yield from recognize_channel_words(right, "собеседник", 28, 17)
            added_right = False
            if len({turn.speaker for turn in right_turns}) > 1:
                attributed = assign_words_to_turns(
                    right_words, [(turn.speaker + 1, turn.start, turn.end) for turn in right_turns]
                )
                for spk, start, end, turn_text in attributed:
                    turn_text = turn_text.strip()
                    if turn_text:
                        raw_turns.append((spk, f"Собеседник {spk}", start, end, turn_text))
                        added_right = True
            if not added_right:
                for spk, start, end, turn_text in words_to_turns(right_words, 1):
                    turn_text = turn_text.strip()
                    if turn_text:
                        raw_turns.append((spk, "Собеседник", start, end, turn_text))

        raw_turns.sort(key=lambda item: (item[2], item[0]))
        for spk, label, start, end, turn_text in raw_turns:
            segments.append(
                schemas.SpeakerSegment(speaker=spk, label=label, start=start, end=end, text=turn_text)
            )
    else:
        samples = Stt.decode(audio)
        duration = len(samples) / TARGET_SAMPLE_RATE
        diarizer = get_diarizer() if diarize else None
        if diarizer is not None:
            yield ("diarize", 20, "Определение говорящих", None)
            diarize_started = time.perf_counter()
            turns = diarizer.diarize(samples, speakers=speakers)
            # Timed apart from transcribe, for the same reason as in /api/process:
            # the progress line names this stage "diarize", so an estimate for it
            # needs a duration under that name.
            timings["diarize"] = round(time.perf_counter() - diarize_started, 2)
            if len({turn.speaker for turn in turns}) > 1:
                # Recognised piece by piece, so the progress line keeps moving through
                # the longest stage of the run; then each word goes to the turn it falls in.
                words = []
                offset = 0.0
                chunks = stt.word_chunks(samples)
                yield ("words", 20, "Распознавание речи", None)
                for number, chunk in enumerate(chunks, start=1):
                    words.extend(stt.words_in_chunk(chunk, offset))
                    offset += len(chunk) / TARGET_SAMPLE_RATE
                    yield (
                        "words",
                        20 + round(25 * number / len(chunks)),
                        f"Распознавание речи: фрагмент {number} из {len(chunks)}",
                        None,
                    )
                attributed = assign_words_to_turns(
                    words, [(turn.speaker, turn.start, turn.end) for turn in turns]
                )
                for speaker, start, end, turn_text in attributed:
                    turn_text = turn_text.strip()
                    if turn_text:
                        # 0-based, like /api/process and like the schema says; the
                        # "+1" that turns it into a label happens in speaker_line_prefix
                        # and in the UI, so it must not happen here as well.
                        segments.append(
                            schemas.SpeakerSegment(
                                speaker=speaker, start=start, end=end, text=turn_text
                            )
                        )

    if segments:
        # The model is given the meeting as speaker turns, and it is this
        # labelled text that gets masked: who said what stays visible, the PII
        # in it does not.
        text, offsets = build_dialogue(
            [(item.speaker, item.start, item.text) for item in segments],
            labels=[item.label for item in segments],
        )
        for segment, offset in zip(segments, offsets):
            segment.offset = offset
    else:
        if dual_channel:
            n = min(len(left), len(right))
            fallback_samples = np.clip(
                left[:n].astype(np.int32) + right[:n].astype(np.int32), -32768, 32767
            ).astype(np.int16)
        else:
            fallback_samples = samples
        text = stt.transcribe_samples(fallback_samples)
    timings["transcribe"] = round(time.perf_counter() - started, 2)

    if not text.strip():
        raise ValueError("В аудио не распознано речи")

    mask_started = time.perf_counter()
    yield ("mask", 45, "Маскирование персональных данных", None)
    masked = mask(text, _spans(text))
    timings["mask"] = round(time.perf_counter() - mask_started, 2)

    # Save only after every local stage succeeded. A failed or cancelled analysis
    # must not leave the raw recording behind with no history entry to own it.
    _save_audio(key, suffix, audio)
    if stt_engine() == "remote":
        audit.record("stt.remote", duration=round(duration, 2))
    payload = {
        "cache_key": key,
        "transcript": text,
        "masked_text": masked.masked_text,
        "entity_map": masked.entity_map,
        # Dumped, not kept as models: this payload goes straight to json.dumps
        # when it is written to the cache file.
        "entities": [entity.model_dump() for entity in _entities_out(masked)],
        "segments": [segment.model_dump() for segment in segments],
        "duration_sec": round(duration, 2),
        "timings": timings,
        # Where the recording was recognised, and by what. The interface says it on
        # the document: with remote recognition the audio itself left the machine,
        # and a screen that keeps claiming nothing was sent would be a lie.
        "stt_engine": stt_engine(),
        "stt_model": _stt_engine_model(),
        "dual_channel": dual_channel,
        "cached": False,
    }
    analysis_cache.put(key, payload)
    yield ("done", 100, "Готово", payload)


def _analysis_line(
    stage: str, pct: int, message: str, payload: dict | None = None
) -> str:
    return json.dumps(
        schemas.AnalysisProgress(
            stage=stage, pct=pct, message=messages.translate(message),
            result=schemas.AnalysisResult(**payload) if payload else None,
        ).model_dump(mode="json"),
        ensure_ascii=False,
    ) + "\n"


@app.post("/api/analyse")
async def analyse(
    file: UploadFile = File(...),
    speakers: int | None = Form(None),
    diarize: bool = Form(True),
    dual_channel: bool = Form(False),
    diarize_mic: bool = Form(False),
) -> StreamingResponse:
    """Everything up to the masked text, as NDJSON. No model call happens here.

    Split from the summary so this half can be reused: the focus can change any
    number of times without listening to the recording again.

    ``speakers`` is the participant count the person gave. Empty means the speaker
    count is left to the clustering. ``diarize`` False keeps the speaker model out of
    the run even when it is installed, which saves its time and memory. ``dual_channel``
    True treats stereo channels as microphone ("Вы") and system audio ("Собеседник").
    """
    if speakers is not None and not 1 <= speakers <= 10:
        raise HTTPException(400, "Число участников: от 1 до 10, либо оставьте поле пустым.")
    audio = await _read_audio_upload(file, config.MAX_AUDIO_UPLOAD_BYTES)
    if not audio:
        raise HTTPException(400, "Empty file")
    suffix = _suffix(file.filename)

    def stream():
        diagnostics.enter_stage("stt")
        try:
            for stage, pct, message, payload in _analyse(
                audio, suffix, speakers, diarize, dual_channel=dual_channel, diarize_mic=diarize_mic
            ):
                yield _analysis_line(stage, pct, message, payload)
        except HTTPException as error:
            yield _analysis_line("error", 100, str(error.detail))
        except RemoteSttError as error:
            # The service's own words, not "не удалось разобрать запись": the person
            # has to know whether to check the key, the address or the size.
            yield _analysis_line("error", 100, str(error))
        except ValueError as error:
            yield _analysis_line("error", 100, readable_audio_error(str(error)))
        except Exception as error:  # keep the stream well-formed for the UI
            log.exception("analyse failed")
            yield _analysis_line("error", 100, f"Не удалось разобрать запись: {error}")

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/api/summarize", response_model=schemas.SummarizeResult)
def summarize(request: schemas.SummarizeRequest) -> schemas.SummarizeResult:
    """The summary alone, over an already-analysed recording."""
    diagnostics.enter_stage("llm")
    cached = analysis_cache.get(request.cache_key)
    # The document in the browser is the source of truth. Its text may have been
    # corrected or redistributed after the cache entry was written, and keeping the
    # old cache_key is what lets playback and future operations find the audio.
    # Prefer the text sent with the request; the cache remains a fallback for older
    # callers that only know the key.
    if request.masked_text.strip():
        source_text = request.masked_text
        known_map = request.entity_map or {}
    elif cached and cached.get("masked_text"):
        source_text = cached["masked_text"]
        known_map = cached.get("entity_map") or {}
    else:
        raise HTTPException(
            404,
            "Расшифровка этой записи не сохранилась для повторной выжимки. "
            "Загрузите файл заново, это займёт столько же времени, сколько занял первый раз.",
        )
    # The browser and the cache are not trusted as a privacy boundary. Old records
    # may predate the current masking switch, so both pass through the same masker.
    service = get_pipeline()
    document = service.mask(source_text, known_map)
    entity_map = document.entity_map
    preset = request.preset or settings.current_preset()
    extra = _bound_requirements(
        settings.current_extra() if request.extra is None else request.extra,
        entity_map,
    )
    jargon_line = _jargon_line(entity_map)
    if jargon_line:
        extra = (extra + "\n" if extra else "") + jargon_line
    started = time.perf_counter()
    try:
        result = service.summarize(
            document,
            pipeline.SummaryRequest(
                model=request.model,
                preset=preset,
                extra=extra,
                body=presets.body_for(preset),
            ),
        )
    except LlmError as error:
        _note_llm_error(error)
        raise HTTPException(502, str(error)) from error
    _note_llm_success()
    audit.record("llm.summary", tokens_in=result.tokens_in, tokens_out=result.tokens_out)
    elapsed = round(time.perf_counter() - started, 2)
    cost = llm.exact_cost(
        result.tokens_in,
        result.tokens_out,
        _price_of(request.model, "prompt"),
        _price_of(request.model, "completion"),
    )
    warnings = [
        messages.translate(
            f"В ответе модели есть метка {token}, которой нет в этой записи. Она осталась в тексте как есть."
        )
        for token in unknown_tokens(result.reply, entity_map)
    ]
    return schemas.SummarizeResult(
        reply=result.reply,
        reply_unmasked=unmask(result.reply, entity_map),
        llm_model=result.model,
        preset=preset,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        cost=cost,
        timings={"llm": elapsed},
        warnings=warnings,
    )


# Prices belong to the address they were fetched from. Keyed by it, because the
# service is switchable now: one flat cache would keep OpenAI's price-less
# catalogue after a trip back to OpenRouter and every estimate would quietly
# read "unknown" until the app restarted.
_PRICES: dict[str, dict[str, dict[str, float | None]]] = {}


def _price_of(model: str, which: str) -> float | None:
    """Per-million price for a model, or None when the catalogue quotes none."""
    return (_load_prices().get(model) or {}).get(which)


def _load_prices() -> dict[str, dict[str, float | None]]:
    """Fetch one address's prices once and keep them for the session.

    Lazy rather than at import: it is a network call, and the app must start
    without a key and without a connection. The models list is public on
    OpenRouter, so this works before a key is even entered. Other services
    answer /models too, but without the price fields, so their models come back
    unpriced rather than wrongly priced.
    """
    root = settings.current_base_url()
    if root not in _PRICES:
        try:
            _PRICES[root] = {
                item["id"]: {
                    "prompt": item.get("prompt_price"),
                    "completion": item.get("completion_price"),
                }
                for item in settings.list_models("")
            }
        except RuntimeError:
            _PRICES[root] = {}
    return _PRICES[root]


@app.post("/api/estimate", response_model=schemas.EstimateResult)
def estimate(request: schemas.EstimateRequest) -> schemas.EstimateResult:
    """What one summary over this much text will roughly cost."""
    prices = _load_prices().get(request.model) or {}
    rough = llm.estimate_summary(request.chars, prices.get("prompt"), prices.get("completion"))
    return schemas.EstimateResult(**rough)


@app.get("/api/model-prices")
def model_prices() -> dict[str, dict[str, float | None]]:
    """Per-million prices for the catalogue, so the estimate needs no second call."""
    return _load_prices()


@app.post("/api/process")
async def process(
    file: UploadFile = File(...),
    llm_model: str = Form(DEFAULT_MODEL),
) -> StreamingResponse:
    """Full pipeline as NDJSON so the UI can drive a real progress bar.

    Every line is a ``ProcessProgress`` object; the last one carries the result.
    """
    audio = await _read_audio_upload(file, config.MAX_AUDIO_UPLOAD_BYTES)
    if not audio:
        raise HTTPException(400, "Empty file")

    def stream():
        timings: dict[str, float] = {}
        try:
            started = time.perf_counter()
            yield _line("transcribe", 5, "Транскрибация аудио")
            samples = Stt.decode(audio)
            duration = len(samples) / TARGET_SAMPLE_RATE
            stt = get_stt()
            diarizer = get_diarizer()
            segments: list[schemas.SpeakerSegment] = []
            if diarizer is not None:
                diagnostics.enter_stage("diarization")
                yield _line("diarize", 20, "Определение говорящих")
                diarize_started = time.perf_counter()
                turns = diarizer.diarize(samples)
                # Timed apart from transcribe: the progress line names this stage
                # "diarize", so an estimate for it needs a duration under that name.
                timings["diarize"] = round(time.perf_counter() - diarize_started, 2)
                if len({turn.speaker for turn in turns}) > 1:
                    # One pass over the whole audio (the model keeps its own
                    # context), then each word is assigned to the speaker turn it
                    # falls in — instead of transcribing every turn in isolation.
                    words = stt.transcribe_words(samples)
                    attributed = assign_words_to_turns(
                        words, [(turn.speaker, turn.start, turn.end) for turn in turns]
                    )
                    for speaker, start, end, turn_text in attributed:
                        turn_text = turn_text.strip()
                        if turn_text:
                            segments.append(
                                schemas.SpeakerSegment(
                                    speaker=speaker,
                                    start=round(start, 2),
                                    end=round(end, 2),
                                    text=turn_text,
                                )
                            )
            if segments:
                # The model is given the meeting as speaker turns, and it is this
                # labelled text that gets masked: who said what stays visible, the
                # PII in it does not.
                text, offsets = build_dialogue([(item.speaker, item.start, item.text) for item in segments])
                for segment, offset in zip(segments, offsets):
                    segment.offset = offset
            else:
                text = stt.transcribe_samples(samples)
            timings["transcribe"] = round(time.perf_counter() - started, 2)
            if not text.strip():
                yield _line("error", 100, "В аудио не распознано речи")
                return

            started = time.perf_counter()
            diagnostics.enter_stage("masking")
            yield _line("mask", 45, "Маскирование персональных данных")
            service = get_pipeline(stt)
            document = service.mask(text)
            timings["mask"] = round(time.perf_counter() - started, 2)

            try:
                extra = _bound_requirements(settings.current_extra(), document.entity_map)
            except HTTPException as error:
                yield _line("error", 100, str(error.detail))
                return
            jargon_line = _jargon_line(document.entity_map)
            if jargon_line:
                extra = (extra + "\n" if extra else "") + jargon_line
            started = time.perf_counter()
            yield _line("llm", 70, f"Запрос к {llm_model}")
            completion = service.summarize(
                document,
                pipeline.SummaryRequest(
                    model=llm_model,
                    preset=settings.current_preset(),
                    extra=extra,
                    body=presets.body_for(settings.current_preset()),
                ),
            )
            timings["llm"] = round(time.perf_counter() - started, 2)
            _note_llm_success()
            audit.record("llm.summary", tokens_in=completion.tokens_in, tokens_out=completion.tokens_out)

            payload = schemas.ProcessResult(
                transcript=text,
                masked_text=document.text,
                entity_map=document.entity_map,
                entities=_entities_out(document),
                llm_model=completion.model,
                reply=completion.reply,
                reply_unmasked=unmask(completion.reply, document.entity_map),
                duration_sec=round(duration, 2),
                segments=segments,
                timings=timings,
            )
            yield _line("done", 100, "Готово", payload)
        except HTTPException as error:
            yield _line("error", 100, error.detail)
        except LlmError as error:
            _note_llm_error(error)
            yield _line("error", 100, str(error))
        except Exception as error:  # keep the stream well-formed for the UI
            log.exception("process failed")
            yield _line("error", 100, f"Ошибка обработки: {error}")

    return StreamingResponse(stream(), media_type="application/x-ndjson")


def _line(stage: str, pct: int, message: str, result: schemas.ProcessResult | None = None) -> str:
    return json.dumps(
        schemas.ProcessProgress(stage=stage, pct=pct, message=message, result=result).model_dump(mode="json"),
        ensure_ascii=False,
    ) + "\n"


def _suffix(filename: str | None) -> str:
    if not filename or "." not in filename:
        return ".wav"
    return "." + filename.rsplit(".", 1)[1].lower()


def _s3_config(override: schemas.S3Update | None = None) -> s3_store.S3Config:
    stored = settings.read_s3()
    if override is None:
        return s3_store.S3Config(
            endpoint=stored["S3_ENDPOINT"],
            region=stored["S3_REGION"],
            bucket=stored["S3_BUCKET"],
            key_id=stored["S3_KEY_ID"],
            secret_key=stored["S3_SECRET_KEY"],
        )
    return s3_store.S3Config(
        endpoint=override.endpoint.strip().rstrip("/") or stored["S3_ENDPOINT"],
        region=override.region.strip() or stored["S3_REGION"],
        bucket=override.bucket.strip() or stored["S3_BUCKET"],
        key_id=override.key_id.strip() or stored["S3_KEY_ID"],
        secret_key=override.secret_key.strip() or stored["S3_SECRET_KEY"],
    )


def _s3_state() -> schemas.S3State:
    cfg = _s3_config()
    hint = settings.KeyHint.of(cfg.secret_key).masked if cfg.secret_key else ""
    return schemas.S3State(
        endpoint=cfg.endpoint,
        region=cfg.region,
        bucket=cfg.bucket,
        key_id=cfg.key_id,
        has_secret=bool(cfg.secret_key),
        secret_hint=hint,
        configured=cfg.configured,
    )


@app.get("/api/s3", response_model=schemas.S3State)
def read_s3_settings() -> schemas.S3State:
    return _s3_state()


@app.post("/api/s3", response_model=schemas.S3State)
def save_s3_settings(payload: schemas.S3Update) -> schemas.S3State:
    if config.POLICY.lock_settings:
        raise HTTPException(403, "Настройки задаёт организация.")
    settings.write_s3(payload.endpoint, payload.region, payload.bucket, payload.key_id, payload.secret_key)
    return _s3_state()


@app.post("/api/s3/test")
def test_s3_settings(payload: schemas.S3Update | None = None) -> dict[str, object]:
    ok, detail = s3_store.test_connection(_s3_config(payload))
    return {"ok": ok, "detail": detail}


@app.post("/api/s3/upload")
def upload_to_s3(payload: schemas.S3UploadRequest) -> dict[str, object]:
    if not config.POLICY.allow_export:
        raise HTTPException(403, "Выгрузку отчётов запрещает политика организации.")
    cfg = _s3_config()
    if not cfg.configured:
        raise HTTPException(400, "S3 не настроен. Укажите параметры в Настройках.")
    date_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    safe_name = Path(payload.filename).name or "protocol.md"
    key = f"meetings/{date_prefix}/{safe_name}"
    try:
        uri = s3_store.upload_text(cfg, key, payload.content)
    except ValueError as exc:
        raise HTTPException(502, str(exc)) from exc
    audit.record("s3.upload", bytes=len(payload.content.encode("utf-8")))
    return {"ok": True, "uri": uri, "key": key}


def _smtp_config(override: schemas.SmtpUpdate | None = None) -> smtp_store.SmtpConfig:
    stored = settings.read_smtp()

    def _port(raw: str, fallback: int = 587) -> int:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return fallback
        return value if 1 <= value <= 65535 else fallback

    def _flag(raw: str) -> bool:
        return raw.strip().lower() in ("1", "true", "yes", "on")

    if override is None:
        return smtp_store.SmtpConfig(
            host=stored["SMTP_HOST"],
            port=_port(stored["SMTP_PORT"] or "587"),
            username=stored["SMTP_USERNAME"],
            password=stored["SMTP_PASSWORD"],
            from_addr=stored["SMTP_FROM"],
            use_tls=_flag(stored["SMTP_USE_TLS"]) if stored["SMTP_USE_TLS"] else True,
            use_starttls=_flag(stored["SMTP_USE_STARTTLS"]),
        )
    return smtp_store.SmtpConfig(
        host=override.host.strip() or stored["SMTP_HOST"],
        port=override.port if 1 <= override.port <= 65535 else _port(stored["SMTP_PORT"] or "587"),
        username=override.username.strip() or stored["SMTP_USERNAME"],
        password=override.password.strip() or stored["SMTP_PASSWORD"],
        from_addr=override.from_addr.strip() or stored["SMTP_FROM"],
        use_tls=override.use_tls,
        use_starttls=override.use_starttls,
    )


def _smtp_state() -> schemas.SmtpState:
    cfg = _smtp_config()
    hint = settings.KeyHint.of(cfg.password).masked if cfg.password else ""
    return schemas.SmtpState(
        host=cfg.host,
        port=cfg.port,
        username=cfg.username,
        has_password=bool(cfg.password),
        password_hint=hint,
        from_addr=cfg.from_addr,
        use_tls=cfg.use_tls,
        use_starttls=cfg.use_starttls,
        configured=cfg.configured,
    )


@app.get("/api/smtp", response_model=schemas.SmtpState)
def read_smtp_settings() -> schemas.SmtpState:
    return _smtp_state()


@app.post("/api/smtp", response_model=schemas.SmtpState)
def save_smtp_settings(payload: schemas.SmtpUpdate) -> schemas.SmtpState:
    if config.POLICY.lock_settings:
        raise HTTPException(403, "Настройки задаёт организация.")
    settings.write_smtp(
        payload.host,
        str(payload.port),
        payload.username,
        payload.password,
        payload.from_addr,
        payload.use_tls,
        payload.use_starttls,
    )
    return _smtp_state()


@app.post("/api/smtp/test")
def test_smtp_settings(payload: schemas.SmtpUpdate | None = None) -> dict[str, object]:
    ok, detail = smtp_store.test_connection(_smtp_config(payload))
    return {"ok": ok, "detail": detail}


@app.post("/api/smtp/send")
def send_by_email(payload: schemas.SmtpSendRequest) -> dict[str, object]:
    if not config.POLICY.allow_export:
        raise HTTPException(403, "Выгрузку отчётов запрещает политика организации.")
    cfg = _smtp_config()
    if not cfg.configured:
        raise HTTPException(400, "SMTP не настроен. Укажите параметры в Настройках.")
    subject = payload.subject.strip() or "Protokol: протокол встречи"
    try:
        recipient = smtp_store.send_mail(cfg, payload.to, subject, payload.content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, messages.translate(f"Не удалось отправить письмо: {exc}")) from exc
    audit.record("email.send", bytes=len(payload.content.encode("utf-8")))
    return {"ok": True, "to": recipient}


# Registered last so every /api route above wins over the SPA catch-all. This is
# what lets the desktop app be a single process: no nginx, no CORS, no proxy.
if config.WEB_DIST_DIR.is_dir():
    app.mount("/", StaticFiles(directory=config.WEB_DIST_DIR, html=True), name="web")


if __name__ == "__main__":
    if "--mcp" in sys.argv:
        raise SystemExit(mcp_server.main())
    if any(arg in ("--paste", "--enter", "--monitor") for arg in sys.argv[1:]):
        import windows_input

        raise SystemExit(windows_input.main(sys.argv[1:]))

    # Entry point for the packaged desktop sidecar: it reads PORT/HOST itself so
    # the Electron shell only has to pick a free port and spawn this binary.
    import os

    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
