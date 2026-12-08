"""Append-only security audit trail with no transcript or secret content."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import settings
import storage

MAX_BYTES = 5 * 1024 * 1024
_ACTION = re.compile(r"^[a-z][a-z0-9_.-]+$")


def path() -> Path:
    return settings.settings_path().with_name("audit.jsonl")


def record(action: str, **fields: Any) -> None:
    """Append one event. Only numeric/boolean fields are kept; strings are dropped."""
    if not _ACTION.fullmatch(action):
        raise ValueError("invalid audit action")
    safe = {
        key: value
        for key, value in fields.items()
        if isinstance(value, (bool, int, float)) or value is None
    }
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "action": action,
        **safe,
    }
    target = path()
    with storage.file_lock(target):
        if target.is_file() and target.stat().st_size > MAX_BYTES:
            target.with_name(target.name + ".1").unlink(missing_ok=True)
            target.replace(target.with_name(target.name + ".1"))
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        os.chmod(target, 0o600)


def read(limit: int = 200) -> list[dict[str, Any]]:
    target = path()
    if not target.is_file():
        return []
    items: list[dict[str, Any]] = []
    with target.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                items.append(item)
    return list(reversed(items[-limit:]))
