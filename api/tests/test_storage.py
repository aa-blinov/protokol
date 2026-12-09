"""Owner-only files and the FileVault answer."""

import os
import stat

import storage


def test_write_private_sets_owner_only_mode(tmp_path):
    target = tmp_path / "sessions.json"
    storage.write_private(target, "[]")
    assert target.read_text(encoding="utf-8") == "[]"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_write_private_fixes_a_leftover_temporary_file(tmp_path):
    target = tmp_path / "x.json"
    leftover = tmp_path / "x.json.tmp"
    leftover.write_text("old", encoding="utf-8")
    os.chmod(leftover, 0o644)
    storage.write_private(target, "new")
    assert target.read_text(encoding="utf-8") == "new"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_parse_filevault_answers():
    assert storage.parse_filevault("FileVault is On.\n") is True
    assert storage.parse_filevault("FileVault is Off.") is False
    assert storage.parse_filevault("") is None
    assert storage.parse_filevault("Error: unknown") is None


def test_windows_file_lock_waits_and_unlocks(tmp_path, monkeypatch):
    class FakeMsvcrt:
        LK_NBLCK = 1
        LK_UNLCK = 0

        def __init__(self):
            self.attempts = 0
            self.locked = False
            self.calls = []

        def locking(self, _fd, mode, _size):
            self.calls.append(mode)
            if mode == self.LK_NBLCK:
                self.attempts += 1
                if self.attempts == 1:
                    error = OSError("locked")
                    error.winerror = 33
                    raise error
                self.locked = True
            else:
                self.locked = False

    backend = FakeMsvcrt()
    monkeypatch.setattr(storage, "fcntl", None)
    monkeypatch.setattr(storage, "msvcrt", backend)
    monkeypatch.setattr(storage.time, "sleep", lambda _seconds: None)

    with storage.file_lock(tmp_path / "sessions.json"):
        assert backend.locked

    assert not backend.locked
    assert backend.calls == [backend.LK_NBLCK, backend.LK_NBLCK, backend.LK_UNLCK]
