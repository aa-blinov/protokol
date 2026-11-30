"""The user's own focuses for the summary.

The six built-in focuses live in `llm.PRESET_BODIES` and stay where they are: they
are code, they are tested, and a person cannot break the product by editing one.
What is stored here is what they write themselves -- the seventh focus, the one an
organisation actually needs ("риски и сроки по договору", "что сказал заказчик о
ценах").

A body is never a whole prompt. `llm.build_system_prompt` puts the safety prefix
first and appends the body to it, so a custom focus decides *what to pull out of
the recording* and nothing else -- it cannot ask the model to ignore the masking
rules or to answer in another language.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import llm
import messages
import settings
from storage import write_private

FILE_NAME = "presets.json"

#: Long enough for a real requirement, short enough that the prompt stays sane.
BODY_MIN = 10
BODY_MAX = 2000
LABEL_MAX = 60


class PresetError(ValueError):
    """A refusal with a sentence the interface can show as it is."""


def _path() -> Path:
    return settings.settings_path().parent / FILE_NAME


def _read() -> list[dict[str, Any]]:
    path = _path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # A broken file must not take the settings screen down with it: the built-in
        # focuses still work, and the next save rewrites the file.
        return []
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    clean: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()
        body = str(item.get("body") or "").strip()
        label = str(item.get("label") or "").strip()
        if not key or not body or not label:
            continue
        clean.append(
            {
                "key": key,
                "label": label[:LABEL_MAX],
                "body": body[:BODY_MAX],
                "created_at": item.get("created_at") or "",
            }
        )
    return clean


def _write(items: list[dict[str, Any]]) -> None:
    write_private(_path(), json.dumps({"items": items}, ensure_ascii=False, indent=2) + "\n")


def _slug(label: str) -> str:
    """A key that survives JSON, a URL and a settings file."""
    latin = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    if not latin:
        latin = uuid.uuid4().hex[:6]
    return f"own-{latin}"[:40]


def _unique_key(label: str, taken: set[str]) -> str:
    base = _slug(label)
    key = base
    index = 2
    while key in taken or key in llm.PRESET_BODIES:
        key = f"{base}-{index}"
        index += 1
    return key


def _clean(label: str, body: str) -> tuple[str, str]:
    clean_label = " ".join((label or "").split())[:LABEL_MAX]
    clean_body = (body or "").strip()
    if not clean_label:
        raise PresetError("Название пресета не может быть пустым.")
    if len(clean_body) < BODY_MIN:
        raise PresetError("Опишите, что вытащить из записи: хотя бы одну фразу.")
    if len(clean_body) > BODY_MAX:
        raise PresetError(f"Слишком длинное описание: до {BODY_MAX} символов.")
    return clean_label, clean_body


def list_items() -> list[dict[str, Any]]:
    """Built-in focuses first, then the person's own, in the order they made them.

    The label is a word for the person, so it goes through the dictionary; the key and
    the body are data and stay as they are. A focus someone wrote themselves is their
    own text and is not in the dictionary, so it comes back unchanged.
    """
    items = [
        {
            "key": key,
            "label": messages.translate(label),
            "body": llm.PRESET_BODIES[key],
            "builtin": True,
        }
        for key, label in llm.PRESET_LABELS.items()
    ]
    items += [
        {
            "key": item["key"],
            "label": messages.translate(item["label"]),
            "body": item["body"],
            "builtin": False,
        }
        for item in _read()
    ]
    return items


def list_for_ui() -> list[dict[str, str]]:
    """What the settings dialog needs: a key and a label."""
    return [{"key": item["key"], "label": item["label"]} for item in list_items()]


def body_for(key: str) -> str | None:
    """The body of a custom focus, or None for a built-in one."""
    for item in _read():
        if item["key"] == key:
            return item["body"]
    return None


def label_for(key: str) -> str:
    for item in list_items():
        if item["key"] == key:
            return item["label"]
    return llm.PRESET_LABELS[llm.DEFAULT_PRESET]


def create(label: str, body: str) -> dict[str, Any]:
    clean_label, clean_body = _clean(label, body)
    items = _read()
    taken = {item["key"] for item in items}
    item = {
        "key": _unique_key(clean_label, taken),
        "label": clean_label,
        "body": clean_body,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    items.append(item)
    _write(items)
    return item


def update(key: str, label: str, body: str) -> dict[str, Any]:
    if key in llm.PRESET_BODIES:
        raise PresetError("Встроенный пресет не редактируется: сделайте свою копию.")
    clean_label, clean_body = _clean(label, body)
    items = _read()
    for item in items:
        if item["key"] == key:
            item["label"] = clean_label
            item["body"] = clean_body
            _write(items)
            return item
    raise PresetError("Пресет не найден: возможно, его уже удалили.")


def delete(key: str) -> None:
    if key in llm.PRESET_BODIES:
        raise PresetError("Встроенный пресет удалить нельзя.")
    items = _read()
    kept = [item for item in items if item["key"] != key]
    if len(kept) == len(items):
        raise PresetError("Пресет не найден: возможно, его уже удалили.")
    _write(kept)


def duplicate(key: str) -> dict[str, Any]:
    """A built-in focus copied into an editable one, or a copy of an own preset."""
    source = next((item for item in list_items() if item["key"] == key), None)
    if source is None:
        raise PresetError("Пресет не найден: возможно, его уже удалили.")
    items = _read()
    label = f"{source['label']} (копия)"[:LABEL_MAX]
    item = {
        "key": _unique_key(label, {item["key"] for item in items}),
        "label": label,
        "body": source["body"],
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    items.append(item)
    _write(items)
    return item


def system_prompt(key: str, extra: str = "") -> str:
    """What the model will be sent for this focus, safety rules first.

    Shown in full by the preview: the person can read every word that leaves the
    machine, and the read-only part makes it obvious which words are not theirs.
    """
    return llm.build_system_prompt(key, extra, body=body_for(key))


def reset_for_tests() -> None:
    path = _path()
    if path.is_file():
        os.remove(path)
