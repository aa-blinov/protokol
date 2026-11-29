"""A transcript corrected by hand, masked again from the correction.

Recognition gets names and numbers wrong, and the person who was in the room knows
better. The point of rebuilding here rather than in the browser is that a name typed
into a turn is masked by exactly the rules that mask a name the model heard.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as api  # noqa: E402
from ner import Span  # noqa: E402


class FakeNer:
    """Finds one surname wherever it stands, so edits can add or move it."""

    def predict(self, text: str) -> list[Span]:
        spans: list[Span] = []
        start = text.find("Петров")
        while start != -1:
            spans.append(Span(start, start + len("Петров"), "LAST_NAME", 0.99))
            start = text.find("Петров", start + 1)
        return spans


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    monkeypatch.setattr(api, "get_ner", lambda: FakeNer())
    return TestClient(api.app)


def turns(*items):
    return [
        {"speaker": speaker, "start": start, "end": start + 4.0, "label": label, "text": text}
        for speaker, start, label, text in items
    ]


def post(client, items):
    response = client.post("/api/retranscript", json={"turns": items})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_dialogue_is_rebuilt_from_the_edited_turns(client):
    body = post(
        client,
        turns(
            (0, 0.0, None, "Иван Петров позвонил."),
            (1, 12.0, None, "Слушаю."),
        ),
    )
    assert body["transcript"].splitlines() == [
        "Спикер 1 [0:00]: Иван Петров позвонил.",
        "Спикер 2 [0:12]: Слушаю.",
    ]


def test_a_name_typed_into_a_turn_is_masked(client):
    """The whole reason the rebuild happens in the API and not in the browser."""
    body = post(client, turns((0, 0.0, None, "Звонил Петров, спросил про счёт.")))
    assert "Петров" not in body["masked_text"]
    assert "[PERSON_1]" in body["masked_text"]
    assert body["entity_map"]["PERSON_1"] == "Петров"


def test_a_deleted_turn_leaves_the_dialogue(client):
    body = post(
        client,
        turns(
            (0, 0.0, None, "Первая реплика."),
            (1, 5.0, None, "   "),
            (0, 9.0, None, "Третья реплика."),
        ),
    )
    assert "Вторая" not in body["transcript"]
    assert [segment["start"] for segment in body["segments"]] == [0.0, 9.0]


def test_each_turn_offset_points_at_its_own_text(client):
    body = post(client, turns((0, 0.0, "Вы", "Раз."), (1, 3.0, "Собеседник", "Два.")))
    for segment in body["segments"]:
        assert body["transcript"][segment["offset"] : segment["offset"] + len(segment["text"])] == segment["text"]


def test_an_edited_label_keeps_its_place_in_the_line(client):
    body = post(client, turns((0, 0.0, "Вы", "Привет.")))
    assert body["transcript"].startswith("Вы [0:00]: ")


def test_the_speaker_number_survives_a_turn_without_a_label(client):
    body = post(client, turns((2, 0.0, None, "Привет.")))
    assert body["transcript"].startswith("Спикер 3 [0:00]: ")
