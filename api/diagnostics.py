"""Where a problem is written down, and how it is found again.

Three questions the interface has to answer without a log file open: what failed,
where in the run it failed, and what the person can do about it. A raw tail of log
lines answers none of them -- it is unreadable to anyone but the author, it puts
whichever line happened to be last at the centre of attention, and it carries
whatever that line contained.

So a record here is structured: a stage (`stt`, `masking`, `llm`, `storage`...), a
source, the message, the exception type, the run it belongs to and a hint. The
file is JSON lines, rotated, written 0600, and redacted on the way in and on the
way out: a credential in a URL or a header never reaches the disk, and a log that
is safe to send is a log someone will actually send.

The interface shows the problems and their hints, not the chatter. The chatter is
for the file.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from collections import Counter, deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:
    import resource
except ImportError:  # Windows reports the working set through psapi below.
    resource = None

MAX_PROBLEMS = 200
MAX_LINES = 4000
ROTATE_BYTES = 2 * 1024 * 1024
KEEP_FILES = 3
TAIL_LINES = 120

LEVELS = ("info", "warning", "error")
PROBLEM_LEVELS = frozenset({"warning", "error", "critical"})

# The stages a failure can be attributed to. A problem without a stage is a
# problem nobody can act on, so the list is fixed and small on purpose.
STAGES = (
    "app",  # start, shutdown, configuration
    "http",  # a request that failed
    "stt",  # recognition
    "diarization",  # speaker turns
    "masking",  # personal data
    "llm",  # the provider
    "cache",  # the analysis cache
    "storage",  # files, the settings file, the history
    "models",  # downloads, the model folder
    "licence",  # trial and licence
    "sounds",  # dictation cues
    "mcp",  # the MCP server
    "desktop",  # the shell, as far as it reports here
)

_stage: ContextVar[str] = ContextVar("protokol_stage", default="app")
_run: ContextVar[str] = ContextVar("protokol_run", default="")

_problems: deque[dict[str, Any]] = deque(maxlen=MAX_PROBLEMS)
_counts: Counter[str] = Counter()
_lock = threading.Lock()
_configured = False
_log_path: Path | None = None


# --- what must never be written down ----------------------------------------

# ``scheme://user:password@host`` and ``scheme://token@host``.
_URL_CREDENTIALS = re.compile(r"(?P<scheme>[a-z][a-z0-9+.\-]*://)(?P<secret>[^/@\s:]+(?::[^/@\s]*)?)@", re.IGNORECASE)
# ``Authorization: Bearer sk-...`` and a bare key in a header dump.
_BEARER = re.compile(r"(?P<head>(?:authorization|proxy-authorization)['\"]?\s*[:=]\s*['\"]?)(?P<secret>[^\s'\",}]+)", re.IGNORECASE)
# A provider key in a URL query or an exception message.
_KEY_PARAMS = re.compile(r"(?P<head>\b(?:api[_-]?key|apikey|key|token|access[_-]?token|secret|password)\b\s*[=:]\s*['\"]?)(?P<secret>[^\s'\",}&]+)", re.IGNORECASE)
# The shapes a provider issues: ``sk-...``, ``sk-or-v1-...``.
_KEY_SHAPES = re.compile(r"\b(?:sk|rk|pk)-[A-Za-z0-9_\-]{8,}")
# A long hex string is a signature or a digest of one; it is never useful in a log.
_LONG_HEX = re.compile(r"\b[0-9a-f]{40,}\b", re.IGNORECASE)


def redact(text: str) -> str:
    """Strip credentials from a line, keeping everything else as it was.

    Called on the way into the file and again on the way out, because a record can
    arrive from a library that formatted a header itself. What is removed is a
    credential, never the person's words: the transcript is what makes a report
    worth reading.
    """
    if not text:
        return text
    out = _URL_CREDENTIALS.sub(lambda m: f"{m.group('scheme')}***@", text)
    out = _BEARER.sub(lambda m: f"{m.group('head')}***", out)
    out = _KEY_PARAMS.sub(lambda m: f"{m.group('head')}***", out)
    out = _KEY_SHAPES.sub("sk-***", out)
    out = _LONG_HEX.sub("***", out)
    return out


# --- the stage and the run ---------------------------------------------------

@contextmanager
def stage(name: str) -> Iterator[None]:
    """Everything logged inside this block is attributed to ``name``."""
    token = _stage.set(name if name in STAGES else "app")
    try:
        yield
    finally:
        _stage.reset(token)


@contextmanager
def run(name: str) -> Iterator[str]:
    """One operation, with an id that ties every record of it together."""
    token = _run.set(f"{name}-{uuid.uuid4().hex[:8]}")
    try:
        yield _run.get()
    finally:
        _run.reset(token)


def current_stage() -> str:
    return _stage.get()


def enter_stage(name: str) -> None:
    """Attribute the rest of this request to ``name`` until something else does.

    A pipeline is one request with several stages, and the one that failed is
    always the last one entered: resetting on the way out of each would put the
    blame back on `app` exactly when the record is written.
    """
    _stage.set(name if name in STAGES else "app")


def current_run() -> str:
    return _run.get()


# --- where the records go ----------------------------------------------------

def logs_dir() -> Path:
    import settings

    return settings.settings_path().parent / "logs"


def log_path() -> Path:
    _ensure_configured()
    return _log_path or Path(os.devnull)


def _ensure_configured() -> None:
    """Set the file up once, at the first record rather than at import.

    A test module imports `main` before a test has pointed the settings file
    anywhere, and configuring at import would drop a log in the repository.
    """
    global _configured, _log_path
    if _configured:
        return
    _configured = True
    try:
        folder = logs_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "protokol.log"
        if path.is_file() and path.stat().st_size > ROTATE_BYTES:
            _rotate(path)
        _log_path = path
    except OSError:
        _log_path = None


def _rotate(path: Path) -> None:
    for index in range(KEEP_FILES - 1, 0, -1):
        older = path.with_name(f"{path.name}.{index}")
        newer = path.with_suffix(f"{path.suffix}.{index - 1}") if index > 1 else path
        if newer.is_file():
            try:
                newer.replace(older)
            except OSError:
                pass


def _write(record: dict[str, Any]) -> None:
    _ensure_configured()
    if _log_path is None:
        return
    try:
        if _log_path.is_file() and _log_path.stat().st_size > ROTATE_BYTES:
            _rotate(_log_path)
        with _log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        try:
            os.chmod(_log_path, 0o600)
        except OSError:
            pass
    except OSError:
        pass


# --- recording ---------------------------------------------------------------

def _record(level: str, message: str, *, hint: str = "", error: BaseException | None = None, fields: dict[str, Any] | None = None) -> dict[str, Any]:
    text = redact(str(message))
    record: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "level": level,
        "stage": current_stage(),
        "run": current_run(),
        "message": text,
    }
    if hint:
        record["hint"] = hint
    if error is not None:
        record["error"] = type(error).__name__
        record["detail"] = redact(str(error))[:800]
    if fields:
        record["fields"] = {key: redact(str(value))[:300] for key, value in fields.items()}
    _write(record)
    return record


def info(message: str, **kwargs: Any) -> dict[str, Any]:
    return _record("info", message, **kwargs)


def problem(
    level: str,
    message: str,
    *,
    hint: str = "",
    error: BaseException | None = None,
    fields: dict[str, Any] | None = None,
    stage_name: str | None = None,
) -> dict[str, Any]:
    """A record the interface shows: something that went wrong, and what to do.

    The hint is the part that makes this worth having. "Не удалось связаться с
    провайдером" is a fact; "проверьте адрес и ключ в Настройках" is help.
    """
    clean = level if level in LEVELS else "error"
    if stage_name is not None:
        enter_stage(stage_name)
    record = _record(clean, message, hint=hint, error=error, fields=fields)
    with _lock:
        _problems.append(record)
        _counts[record["stage"]] += 1
    return record


def warning(message: str, **kwargs: Any) -> dict[str, Any]:
    return problem("warning", message, **kwargs)


def error(message: str, **kwargs: Any) -> dict[str, Any]:
    return problem("error", message, **kwargs)


def snapshot(limit: int = 20) -> dict[str, Any]:
    """What the interface needs: the latest problems, the counts, the file."""
    with _lock:
        items = list(_problems)[-limit:]
        counts = dict(_counts)
    return {
        "problems": items,
        "counts": counts,
        "file": str(log_path()) if _log_path else "",
        "folder": str(logs_dir()),
    }


def tail(lines: int = TAIL_LINES) -> list[str]:
    """The last lines of the file, redacted again in case a file is old."""
    _ensure_configured()
    if _log_path is None or not _log_path.is_file():
        return []
    try:
        with _log_path.open("r", encoding="utf-8", errors="replace") as handle:
            kept = deque(handle, maxlen=lines)
    except OSError:
        return []
    return [redact(line.rstrip("\n")) for line in kept]


def report() -> str:
    """One text block to send to whoever supports this installation."""
    import config

    lines = [
        "Protokol: system report",
        f"время: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"версия: {os.getenv('PROTOKOL_VERSION', 'dev')}",
        f"python: {os.sys.version.split()[0]}",
        f"платформа: {os.uname().machine if hasattr(os, 'uname') else ''}",
        f"каталог логов: {logs_dir()}",
        f"каталог моделей: {config.MODELS_DIR}",
        "",
        "--- последние проблемы ---",
    ]
    state = snapshot(limit=MAX_PROBLEMS)
    if not state["problems"]:
        lines.append("проблем не зафиксировано")
    for item in state["problems"]:
        line = f"{item['ts']} [{item['level']}] {item['stage']}: {item['message']}"
        if item.get("detail"):
            line += f" — {item['detail']}"
        lines.append(line)
        if item.get("hint"):
            lines.append(f"    что делать: {item['hint']}")
    lines += ["", f"--- последние {TAIL_LINES} строк файла ---"]
    lines += tail()
    return "\n".join(lines)


# --- what standard logging sends here ----------------------------------------

class ProblemHandler(logging.Handler):
    """Everything the rest of the code logs at WARNING and above becomes a problem.

    The alternative -- teaching forty call sites a new helper -- would have been
    done halfway. A handler sees every record, including the ones written by
    libraries, and the `stage` context says where it came from.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.levelno < logging.WARNING:
                return
            level = "error" if record.levelno >= logging.ERROR else "warning"
            payload = _record(
                level,
                record.getMessage(),
                error=record.exc_info[1] if record.exc_info else None,
                fields={"logger": record.name},
            )
            with _lock:
                _problems.append(payload)
                _counts[payload["stage"]] += 1
        except Exception:  # a logging failure must never break a request
            pass


def install(level: int = logging.INFO) -> None:
    """Attach the handler once, and quieten the libraries that shout."""
    root = logging.getLogger()
    if any(isinstance(handler, ProblemHandler) for handler in root.handlers):
        return
    root.addHandler(ProblemHandler())
    root.setLevel(level)
    for noisy in ("httpx", "httpcore", "urllib3", "transformers", "onnxruntime"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _windows_peak_rss_mb() -> float:
    """Peak working set from the Windows API, without adding psutil to the bundle."""
    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return 0.0
        return round(counters.PeakWorkingSetSize / (1024 * 1024), 1)
    except (OSError, AttributeError):
        return 0.0


def _peak_rss_mb(platform: str | None = None) -> float:
    platform = platform or sys.platform
    if resource is not None:
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS counts bytes here and Linux counts kilobytes.
        return round(peak / (1024 * 1024) if platform == "darwin" else peak / 1024, 1)
    return _windows_peak_rss_mb() if platform == "win32" else 0.0


def resources() -> dict[str, Any]:
    """How busy this machine is, and how much of it we hold.

    psutil is not a dependency and a wheel for three numbers is not worth adding to
    a bundle that is already 200 MB of native libraries: the kernel reports the
    load average, and the process reports its own peak footprint.
    """
    try:
        load1, load5, load15 = os.getloadavg()
    except (AttributeError, OSError):
        load1 = load5 = load15 = 0.0
    peak_mb = _peak_rss_mb()
    cores = os.cpu_count() or 1
    return {
        "cores": cores,
        "load1": round(load1, 2),
        "load5": round(load5, 2),
        "load15": round(load15, 2),
        # Load above the core count means work queued behind the CPU: the run will
        # feel slow and the reason is the machine, not the transcript.
        "busy_percent": round(min(100.0, load1 / cores * 100), 0),
        "rss_mb": round(peak_mb, 1),
    }


def _windows_lower_priority() -> bool:
    import ctypes

    kernel32 = ctypes.windll.kernel32
    # BELOW_NORMAL_PRIORITY_CLASS, not PROCESS_MODE_BACKGROUND_BEGIN: the latter
    # can pin work to efficiency cores and turn a long file into a much longer one.
    return bool(kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x00004000))


def lower_priority(offset: int = 5) -> bool:
    """Give the rest of the machine a turn while a long file is being processed.

    The sidecar is the only thing that burns a core for minutes; the window it
    shares the laptop with is not. Nicing the sidecar costs a little wall time on
    the analysis and keeps the person able to type while it runs.
    """
    try:
        if sys.platform == "win32":
            return _windows_lower_priority()
        os.setpriority(os.PRIO_PROCESS, 0, offset)
        return True
    except (AttributeError, OSError):
        return False


def timed(name: str, seconds: float, **fields: Any) -> None:
    """A stage finished; how long it took is the first thing a slow run needs."""
    info(f"{name} за {seconds:.2f} с", fields=fields)


def now() -> float:
    return time.perf_counter()
