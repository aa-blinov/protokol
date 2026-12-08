"""Files the app keeps on the user's Mac, and the one disk-level fact it can check.

The settings file holds the provider key, the history holds transcripts and the
names they contain, and the analysis cache holds transcripts too. All of them are
written owner-only (0600), so another account on the same Mac cannot read them.

The app cannot encrypt the disk for the user. It can say whether FileVault is on:
with it off, a stolen laptop gives away everything above in clear text.
"""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows is not a desktop target
    fcntl = None

_UNCHECKED = object()
_filevault_state: object = _UNCHECKED
_thread_locks: dict[str, Lock] = {}
_registry_lock = Lock()


@contextmanager
def file_lock(path: Path):
    """Interprocess lock for read-modify-write files such as history."""
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path.resolve())
    with _registry_lock:
        thread_lock = _thread_locks.setdefault(key, Lock())
    lock_path = path.with_name(path.name + ".lock")
    descriptor = os.open(lock_path, os.O_WRONLY | os.O_CREAT, 0o600)
    with thread_lock:
        try:
            with os.fdopen(descriptor, "a+") as handle:
                if fcntl is not None:
                    fcntl.flock(handle, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    if fcntl is not None:
                        fcntl.flock(handle, fcntl.LOCK_UN)
        except Exception:
            # os.fdopen owns the descriptor after entry; if it failed before that,
            # close the raw descriptor so a malformed path cannot leak it.
            try:
                os.close(descriptor)
            except OSError:
                pass
            raise


def write_private(path: Path, text: str) -> None:
    """Replace the file atomically, readable and writable by the owner only."""
    write_private_bytes(path, text.encode("utf-8"))


def write_private_bytes(path: Path, data: bytes) -> None:
    """Replace a binary file atomically, readable and writable by the owner only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
    # O_CREAT only sets the mode on a new file; a leftover .tmp keeps its old mode.
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def parse_filevault(output: str) -> bool | None:
    """`fdesetup status` answers 'FileVault is On.' or 'FileVault is Off.'."""
    text = output.lower()
    if "filevault is on" in text:
        return True
    if "filevault is off" in text:
        return False
    return None


def filevault_enabled() -> bool | None:
    """Whether FileVault is on. None where it cannot be asked (not macOS, or no answer).

    The answer is cached for the life of the process: it does not change while the
    app runs, and the health check that asks it runs often.
    """
    global _filevault_state
    if _filevault_state is _UNCHECKED:
        try:
            result = subprocess.run(
                ["fdesetup", "status"], capture_output=True, text=True, timeout=5, check=False
            )
            _filevault_state = parse_filevault(result.stdout + result.stderr)
        except (OSError, subprocess.SubprocessError):
            _filevault_state = None
    return _filevault_state  # type: ignore[return-value]
