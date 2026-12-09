"""Assertions that mean the same thing on POSIX and Windows."""

from __future__ import annotations

import os
import stat
from pathlib import Path


def assert_private(path: Path) -> None:
    """The file exists and is owner-only where the OS exposes POSIX mode bits."""
    assert path.is_file()
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, oct(stat.S_IMODE(path.stat().st_mode))
