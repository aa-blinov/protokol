"""The language the window is speaking, and the words the API answers with.

The Russian text in the code is the key, exactly as in the interface
(`web/src/lib/i18n`): a missing translation falls back to the Russian, so a
message written tomorrow appears as it is rather than as a broken template.

`system` is the window's answer to give, not ours. It knows `navigator.language`;
the sidecar would be guessing from the machine's locale, which is not the same
thing -- the browser checks and a person with an English macOS but a Russian
interface would each get the wrong half. So the window names its language in a
header on every request, and the settings value is only the fallback for a client
that does not send one.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from typing import Any

from messages_en import MESSAGES, STAGES

LANGUAGE_HEADER = "x-ui-language"
LANGUAGES = ("ru", "en")

# The fields of a payload that carry words for the person. A transcript, a
# summary and a meeting name pass through untouched: they are the recording's
# text, and a note that happens to read «Готово» is still the note.
FIELDS = ("detail", "hint", "message", "stage")

_CYRILLIC = re.compile(r"[А-Яа-яЁё]")
_PLACEHOLDER = re.compile(r"\{(\w+)\}")

_language: ContextVar[str] = ContextVar("ui_language", default="ru")


def _templates() -> list[tuple[re.Pattern[str], str]]:
    built: list[tuple[re.Pattern[str], str]] = []
    for russian, english in MESSAGES.items():
        if "{" not in russian:
            continue
        parts = _PLACEHOLDER.split(russian)
        # split() keeps the literal parts at even indexes and the names at odd ones.
        body = "".join(
            re.escape(part) if index % 2 == 0 else f"(?P<{part}>.+?)"
            for index, part in enumerate(parts)
        )
        built.append((re.compile(rf"\A{body}\Z", re.DOTALL), english))
    # A longer template wins over a shorter one that happens to prefix it.
    built.sort(key=lambda pair: -len(pair[0].pattern))
    return built


_TEMPLATES = _templates()


def resolve(header_value: str | None, setting: str | None) -> str:
    """`en` or `ru` from the header first, then the stored choice, then Russian."""
    for raw in (header_value, setting):
        code = (raw or "").strip().lower()[:2]
        if code in LANGUAGES:
            return code
    return "ru"


def set_language(header_value: str | None, setting: str | None) -> str:
    """Remember the language for the length of one request."""
    language = resolve(header_value, setting)
    _language.set(language)
    return language


def current() -> str:
    return _language.get()


def translate(text: str) -> str:
    """The English of one Russian message, or the message itself."""
    if not isinstance(text, str) or current() != "en" or not _CYRILLIC.search(text):
        return text
    exact = MESSAGES.get(text) or STAGES.get(text)
    if exact is not None:
        return exact
    for pattern, english in _TEMPLATES:
        match = pattern.match(text)
        if match is None:
            continue
        try:
            return english.format(**match.groupdict())
        except (KeyError, IndexError):  # a value named differently than in the template
            return text
    return text


def stage(name: str) -> str:
    """The visible name of a stage, for the select and the problem list."""
    if current() != "en":
        return name
    return STAGES.get(name, name)


def translated(value: Any, field: str | None = None) -> Any:
    """A payload with the words for the person in English and everything else as it is."""
    if isinstance(value, str):
        return translate(value) if field in FIELDS else value
    if isinstance(value, list):
        return [translated(item, field) for item in value]
    if isinstance(value, dict):
        return {
            stage(key) if isinstance(key, str) else key: translated(item, key if isinstance(key, str) else field)
            for key, item in value.items()
        }
    return value
