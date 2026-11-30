"""The words the API sends to the window, in the language the window is speaking.

The rule under test is the one from the interface: the Russian text is the key, a
missing translation falls back to the Russian, and a transcript passes through
untouched whatever it says.
"""

from __future__ import annotations

import re

import messages
from messages_en import MESSAGES, STAGES

CYRILLIC = re.compile(r"[А-Яа-яЁё]")


def test_russian_by_default() -> None:
    messages.set_language(None, None)
    assert messages.translate("Сейчас идёт загрузка моделей.") == "Сейчас идёт загрузка моделей."


def test_the_header_wins_over_the_stored_choice() -> None:
    assert messages.set_language("en", "ru") == "en"
    assert messages.translate("Сейчас идёт загрузка моделей.") == "The models are downloading right now"


def test_a_system_setting_is_not_a_guess_by_the_sidecar() -> None:
    """`system` is the window's answer to give: without a header we stay Russian.

    Reading the machine's locale here instead would answer a macOS in English with
    English errors inside a Russian window.
    """
    assert messages.set_language(None, "system") == "ru"


def test_a_value_inside_a_message_keeps_its_place() -> None:
    messages.set_language("en", None)
    assert messages.translate("Не удалось разобрать запись: нет звука") == (
        "Could not process the recording: нет звука"
    )


def test_a_stage_name_is_translated_too() -> None:
    messages.set_language("en", None)
    assert messages.stage("stt") == "stt"
    for name, english in STAGES.items():
        assert messages.translate(name) == english


def test_a_transcript_passes_through_untouched() -> None:
    """A turn that happens to read «Готово» is still the recording's own text."""
    messages.set_language("en", None)
    payload = {
        "problems": [{"stage": "stt", "message": "Сейчас идёт загрузка моделей."}],
        "transcript": "Готово",
        "segments": [{"text": "Готово"}],
    }
    translated = messages.translated(payload)
    assert translated["problems"][0]["message"] == "The models are downloading right now"
    assert translated["transcript"] == "Готово"
    assert translated["segments"][0]["text"] == "Готово"


def test_every_english_value_is_english() -> None:
    for table in (MESSAGES, STAGES):
        for russian, english in table.items():
            assert english, russian
            assert not CYRILLIC.search(english), (russian, english)


def test_a_placeholder_survives_the_translation() -> None:
    """The template engine formats with the same names the key carries."""
    for russian, english in MESSAGES.items():
        for name in re.findall(r"\{(\w+)\}", russian):
            assert "{" + name + "}" in english, (russian, english)
