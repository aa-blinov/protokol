"""The sounds dictation plays when it starts and when it ends.

A set is a start and its end made together -- one family, a start that rises and
an end that falls -- so the two never sound like they belong to different
places. The presets ship with the interface, in `web/public/sounds`, and are
served from `/sounds/...`; nothing here reads them.

A file of the person's own is copied into the settings folder (`sounds/`) rather
than played from where it was chosen, so that moving or deleting the original
does not silence the cue. Only PCM WAV is accepted: the browser can decode it
without a hint, and the length can be read before the file is kept.

The chosen pair is `sounds.json` beside the settings file, because the choosing
is two values and the settings file holds one value per line. `DICTATION_SOUND`
is written as a mirror of the pair -- the id of the set, `custom`, or `none` --
so a build that only knows the older key still finds a sensible sound, and so a
person reading the file sees what is set.

A value is one of: `""` (no sound for that cue), `set:<id>`, `custom:<name>`.
"""

from __future__ import annotations

import json
import re
import wave
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Optional

import messages
import settings
import storage

#: Longest sound a person may add. A cue that runs longer than the thing it
#: announces is a nuisance, and a long file hides a mis-picked one.
MAX_SECONDS = 8.0
MAX_UPLOAD_BYTES = 4 * 1024 * 1024

CANCEL_URL = "/sounds/record_cancel.wav"
CUSTOM = "custom"
NONE = "none"
DEFAULT_SET = "warm"


@dataclass(frozen=True)
class SoundSet:
    """A start sound and its end sound, made as a pair."""

    id: str
    label: str
    start_url: str
    stop_url: str


_SETS = "/sounds/sets/"

SOUND_SETS: list[SoundSet] = [
    SoundSet("warm", "Тёплый сигнал", "/sounds/record_start.wav", "/sounds/record_stop.wav"),
    SoundSet("wood", "Дерево", _SETS + "wood-start.wav", _SETS + "wood-stop.wav"),
    SoundSet("droplet", "Капля", _SETS + "droplet-start.wav", _SETS + "droplet-stop.wav"),
    SoundSet("chime", "Низкий колокольчик", _SETS + "chime-start.wav", _SETS + "chime-stop.wav"),
    SoundSet("chord", "Мягкий аккорд", _SETS + "chord-start.wav", _SETS + "chord-stop.wav"),
    SoundSet("tick", "Тихий тик", _SETS + "tick-start.wav", _SETS + "tick-stop.wav"),
    SoundSet("glass", "Стекло", _SETS + "glass-start.wav", _SETS + "glass-stop.wav"),
]

SET_IDS = tuple(s.id for s in SOUND_SETS)

#: What an older build stored in `DICTATION_SOUND`, and the set it meant.
LEGACY = {"soft": "warm", "click": "tick", "none": NONE, "": DEFAULT_SET}

_SLOTS = ("start", "stop")


def state_path() -> Path:
    return settings.settings_path().with_name("sounds.json")


def custom_dir() -> Path:
    """Where a sound of the person's own is kept, beside the settings file."""
    return settings.settings_path().with_name("sounds")


def set_of(set_id: str) -> Optional[SoundSet]:
    for sound_set in SOUND_SETS:
        if sound_set.id == set_id:
            return sound_set
    return None


def _name_of(value: str) -> str:
    return value.split(":", 1)[1] if ":" in value else ""


def custom_path(name: str) -> Optional[Path]:
    """The file of a sound of the person's own, if the name is one we wrote.

    The name never comes from a path: it is cleaned on the way in, and anything
    that is not a bare file name is refused here rather than joined and served.
    """
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        return None
    if Path(name).name != name:
        return None
    path = custom_dir() / f"{name}.wav"
    return path if path.is_file() else None


def custom_files() -> list[dict]:
    folder = custom_dir()
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob("*.wav")):
        if path.is_file():
            found.append({"name": path.stem, "url": f"/api/sounds/custom/{path.stem}"})
    return found


def accepted(value: str) -> Optional[str]:
    """The value if it may be stored for a cue, else None. Empty means silence."""
    if value == "":
        return ""
    if value.startswith("set:"):
        return value if _name_of(value) in SET_IDS else None
    if value.startswith("custom:"):
        return value if custom_path(_name_of(value)) else None
    return None


def _set_value(set_id: str) -> str:
    return f"set:{set_id}"


def _from_env() -> dict[str, str]:
    """The pair an older build left in `DICTATION_SOUND`.

    `custom` is silence here: a pair the person made lives in `sounds.json`, and
    that file having gone missing is no reason to play a set they never chose.
    """
    theme = settings.current_dictation_sound()
    theme = LEGACY.get(theme, theme)
    if theme in SET_IDS:
        return {"start": _set_value(theme), "stop": _set_value(theme)}
    return {"start": "", "stop": ""}


def read_state() -> dict[str, str]:
    """The pair in force, from `sounds.json` and, failing that, the older key.

    A cue whose file has gone away since it was chosen is dropped rather than
    played as silence: `accepted` refuses it, and the pair is written back so
    the interface shows what will actually be heard.
    """
    path = state_path()
    if not path.is_file():
        return _from_env()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _from_env()
    if not isinstance(raw, dict):
        return _from_env()
    pair: dict[str, str] = {}
    dropped = False
    for slot in _SLOTS:
        value = str(raw.get(slot) or "")
        clean = accepted(value)
        if clean is None:
            dropped = True
            clean = ""
        pair[slot] = clean
    return write_state(pair) if dropped else pair


def write_state(pair: dict[str, str]) -> dict[str, str]:
    clean = {slot: accepted(str(pair.get(slot) or "")) or "" for slot in _SLOTS}
    folder = state_path().parent
    if folder.is_dir():
        storage.write_private(state_path(), json.dumps(clean, ensure_ascii=False) + "\n")
    settings.save_dictation_sound(theme_of(clean))
    return clean


def theme_of(pair: dict[str, str]) -> str:
    """The id of the set both cues belong to, else `custom`, else `none`."""
    start, stop = pair.get("start", ""), pair.get("stop", "")
    if not start and not stop:
        return NONE
    for sound_set in SOUND_SETS:
        if (start, stop) == (_set_value(sound_set.id), _set_value(sound_set.id)):
            return sound_set.id
    return CUSTOM


def save_theme(theme: str) -> dict[str, str]:
    """Set both cues to one set, or to silence. `custom` means "leave them"."""
    if theme == NONE:
        return write_state({"start": "", "stop": ""})
    if theme in SET_IDS:
        return write_state({"start": _set_value(theme), "stop": _set_value(theme)})
    return read_state()


def save_cue(slot: str, value: str) -> dict[str, str]:
    """Set one cue. Only a known set or a file already added is stored."""
    if slot not in _SLOTS:
        raise ValueError("Неизвестный звук.")
    clean = accepted(value)
    if clean is None:
        raise ValueError("Такой звук не подходит.")
    pair = read_state()
    pair[slot] = clean
    return write_state(pair)


def url_of(value: str, slot: str) -> str:
    if value.startswith("set:"):
        sound_set = set_of(_name_of(value))
        return "" if sound_set is None else (sound_set.start_url if slot == "start" else sound_set.stop_url)
    if value.startswith("custom:"):
        name = _name_of(value)
        return f"/api/sounds/custom/{name}" if custom_path(name) else ""
    return ""


def name_of(value: str, slot: str) -> str:
    """What to call the sound a cue is set to, for the interface."""
    if not value:
        return "Без звука"
    if value.startswith("set:"):
        sound_set = set_of(_name_of(value))
        return f"{sound_set.label} — {'старт' if slot == 'start' else 'стоп'}" if sound_set else ""
    return _name_of(value)


def _cue_name(value: str, slot: str) -> str:
    """The cue's name for the interface: the words are ours, the choice is the person's.

    `name_of` writes the pair as «Тёплый сигнал — старт»; the set's name and the slot
    word are two separate words in the dictionary, so each part is translated on its
    own rather than leaving half a label in Russian.
    """
    name = name_of(value, slot)
    if " — " in name:
        label, _, slot_word = name.partition(" — ")
        return f"{messages.translate(label)} — {messages.translate(slot_word)}"
    return messages.translate(name)


def state_out() -> dict:
    pair = read_state()
    return {
        "sets": [
            {
                "id": s.id,
                "label": messages.translate(s.label),
                "start_url": s.start_url,
                "stop_url": s.stop_url,
            }
            for s in SOUND_SETS
        ],
        "custom": custom_files(),
        "theme": theme_of(pair),
        "start": {
            "value": pair["start"],
            "name": _cue_name(pair["start"], "start"),
            "url": url_of(pair["start"], "start"),
        },
        "stop": {
            "value": pair["stop"],
            "name": _cue_name(pair["stop"], "stop"),
            "url": url_of(pair["stop"], "stop"),
        },
        "cancel_url": CANCEL_URL,
    }


def wav_seconds(data: bytes) -> float:
    """The length of a PCM WAV, or a refusal naming what is wrong."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Файл больше 4 МБ.")
    try:
        with wave.open(BytesIO(data)) as handle:
            if handle.getcomptype() != "NONE":
                raise ValueError("Нужен WAV без сжатия (PCM).")
            frames, rate = handle.getnframes(), handle.getframerate()
    except ValueError:
        raise
    except Exception:
        raise ValueError("Это не WAV-файл.")
    if rate <= 0 or frames <= 0:
        raise ValueError("Файл пустой.")
    seconds = frames / rate
    if seconds > MAX_SECONDS:
        raise ValueError(f"Звук длиннее {MAX_SECONDS:g} с.")
    return seconds


def _clean_name(filename: str) -> str:
    stem = Path(filename or "").stem.strip()
    stem = re.sub(r"[^0-9A-Za-zА-Яа-яЁё _-]", "", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" ._-")
    return (stem or "свой звук")[:60]


def add_custom(filename: str, data: bytes) -> dict:
    """Copy a WAV of the person's own into the settings folder and name it."""
    seconds = wav_seconds(data)
    folder = custom_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stem = _clean_name(filename)
    name, attempt = stem, 1
    while (folder / f"{name}.wav").exists():
        attempt += 1
        name = f"{stem} {attempt}"
    storage.write_private_bytes(folder / f"{name}.wav", data)
    return {"name": name, "value": f"custom:{name}", "url": f"/api/sounds/custom/{name}", "seconds": round(seconds, 3)}


def remove_custom(name: str) -> dict:
    """Delete a sound of the person's own; a cue that used it falls back to the default set."""
    path = custom_path(name)
    if path is None:
        raise ValueError("Такого звука нет.")
    # The pair is read first: `read_state` drops a cue whose file is gone, and a
    # cue that is asked to fall back has to be seen while it still points there.
    pair = read_state()
    path.unlink()
    fallback = _set_value(DEFAULT_SET)
    changed = False
    for slot in _SLOTS:
        if pair[slot] == f"custom:{name}":
            pair[slot] = fallback
            changed = True
    return write_state(pair) if changed else pair
