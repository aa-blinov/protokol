"""Tests for the paths that carry text to the provider.

The promise is that personal data reaches the model as a token or not at all.
These tests follow the text that is *not* the transcript -- the glossary, the
question, a meeting title, a note, a mask handed back by the interface -- because
those are the paths where the transcript rules were never applied, and each of
them travels in the same prompt.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402
import llm  # noqa: E402
import main as api  # noqa: E402
import masking  # noqa: E402
import policy  # noqa: E402
import settings  # noqa: E402

ENTITY_MAP = {"PERSON_1": "Иван Петров", "PHONE_1": "+7 916 123-45-67"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setattr(api, "get_ner", lambda: _NoNer())
    with TestClient(api.app) as test_client:
        yield test_client


class _NoNer:
    """Small deterministic stand-in for the model in model-free test runs."""

    def predict(self, text: str) -> list:
        spans = []
        for pattern, label in (
            (r"Иван\w*\s+Петров\w*", "PERSON"),
            (r"\b(?:Петров|Смирнов)\w*\b", "PERSON"),
            (r"\+?7[\s()-]*\d{3}[\s-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}", "PHONE"),
        ):
            for found in re.finditer(pattern, text):
                spans.append(masking.Span(found.start(), found.end(), label, label))
        return spans


class TestGlossary:
    @pytest.fixture(autouse=True)
    def fake_ner(self, monkeypatch):
        monkeypatch.setattr(api, "get_ner", lambda: _NoNer())

    def test_a_name_in_the_glossary_travels_as_its_token(self, monkeypatch):
        monkeypatch.setenv("LLM_JARGON", "Петров\nскрам")
        line = api._jargon_line(ENTITY_MAP)
        assert "Петров" not in line
        assert "[PERSON_1]" in line
        assert "скрам" in line

    def test_an_entry_from_another_meeting_is_dropped_not_refused(self, monkeypatch):
        monkeypatch.setenv("LLM_JARGON", "Смирнова")
        assert api._jargon_line(ENTITY_MAP) == ""

    def test_a_number_in_the_glossary_is_masked_too(self, monkeypatch):
        monkeypatch.setenv("LLM_JARGON", "+7 916 123-45-67")
        assert "[PHONE_1]" in api._jargon_line(ENTITY_MAP)

    def test_an_empty_glossary_adds_nothing(self, monkeypatch):
        monkeypatch.setenv("LLM_JARGON", "")
        assert api._jargon_line(ENTITY_MAP) == ""


class TestAskAcrossMeetings:
    SESSIONS = [
        {
            "id": "s1",
            "name": "Созвон с Иваном Петровым",
            "createdAt": "2026-11-28T10:00:00+00:00",
            "notes": [{"timeSec": 5, "text": "Перезвонить Ивану Петрову"}],
            "analysis": {
                "transcript": "Иван Петров сказал про релиз.",
                "masked_text": "[PERSON_1] сказал про релиз.",
                "entity_map": {"PERSON_1": "Иван Петров"},
            },
            "summaries": {"decisions": {"reply": "Отвечает [PERSON_1]."}},
        },
        {
            "id": "s2",
            "name": "Созвон с Ольгой Смирновой",
            "createdAt": "2026-11-27T10:00:00+00:00",
            "analysis": {
                "transcript": "Ольга Смирнова сказала про бюджет.",
                "masked_text": "[PERSON_1] сказала про бюджет.",
                "entity_map": {"PERSON_1": "Ольга Смирнова"},
            },
            "summaries": {},
        },
    ]

    @pytest.fixture
    def prompts(self, monkeypatch, client):
        captured: list[str] = []

        def fake_complete(self, masked_text, model="", prompt=None, system="", **kwargs):
            captured.append(prompt or "")
            return llm.LlmResult(reply="Ответ [PERSON_1].", model="test", tokens_in=10, tokens_out=5)

        monkeypatch.setattr(llm.OpenRouterClient, "complete", fake_complete)
        monkeypatch.setattr(api, "read_sessions", lambda: self.SESSIONS)
        response = client.post("/api/ask", json={"question": "Что обещала Смирнова?"})
        assert response.status_code == 200
        return captured[0]

    def test_the_question_reaches_the_model_as_tokens(self, prompts):
        assert "Смирнова" not in prompts
        assert "Вопрос пользователя: Что обещала [PERSON_2]" in prompts

    def test_titles_are_masked(self, prompts):
        assert "Созвон с Иваном Петровым" not in prompts
        assert "Иван Петров" not in prompts

    def test_notes_are_masked(self, prompts):
        assert "Перезвонить Ивану Петрову" not in prompts

    def test_two_meetings_do_not_share_one_token(self, prompts):
        # Both recordings call someone PERSON_1; the second one is renamed, or the
        # answer would restore a person from the wrong meeting.
        assert "[PERSON_1]" in prompts
        assert "[PERSON_2]" in prompts


class TestAskRawHistory:
    def test_a_recording_made_with_masking_off_is_masked_again(self, client, monkeypatch):
        sent: list[str] = []
        raw = "Иван Петров, 79161234567"

        def fake_complete(self, masked_text, model="", prompt=None, system="", **kwargs):
            sent.append(prompt or "")
            return llm.LlmResult(reply="Ответ", model="test", tokens_in=1, tokens_out=1)

        monkeypatch.setattr(llm.OpenRouterClient, "complete", fake_complete)
        monkeypatch.setattr(
            api,
            "read_sessions",
            lambda: [{
                "id": "raw",
                "name": "Старая запись",
                "createdAt": "2026-01-01",
                "analysis": {"masked_text": raw, "entity_map": {}},
                "summaries": {},
                "notes": [],
            }],
        )
        response = client.post("/api/ask", json={"question": "Что обсуждали?"})

        assert response.status_code == 200
        assert "Иван Петров" not in sent[0]
        assert "79161234567" not in sent[0]
        assert "[PERSON_1]" in sent[0]
        assert "[PHONE_1]" in sent[0]

    def test_an_unknown_name_in_the_question_is_masked_too(self, client, monkeypatch):
        sent: list[str] = []

        def fake_complete(self, masked_text, model="", prompt=None, system="", **kwargs):
            sent.append(prompt or "")
            return llm.LlmResult(reply="Ответ", model="test", tokens_in=1, tokens_out=1)

        monkeypatch.setattr(llm.OpenRouterClient, "complete", fake_complete)
        monkeypatch.setattr(api, "read_sessions", lambda: [{
            "id": "s1",
            "name": "Встреча",
            "createdAt": "2026-01-01",
            "analysis": {"masked_text": "Обсудили релиз.", "entity_map": {}},
            "summaries": {},
            "notes": [],
        }])
        response = client.post("/api/ask", json={"question": "Что сказал Иван Петров?"})

        assert response.status_code == 200
        assert "Иван Петров" not in sent[0]
        assert "[PERSON_1]" in sent[0]


class TestMaskedTextFromTheInterface:
    def test_a_raw_text_is_masked_before_it_is_sent(self, client, monkeypatch):
        sent: list[str] = []

        def fake_complete_meeting(self, masked_text, model="", preset="", extra="", body=None):
            sent.append(masked_text)
            return llm.LlmResult(reply="Готово", model="test", tokens_in=1, tokens_out=1)

        monkeypatch.setattr(llm.OpenRouterClient, "complete_meeting", fake_complete_meeting)
        monkeypatch.setattr(api.analysis_cache, "get", lambda key: None)
        response = client.post(
            "/api/summarize",
            json={
                "cache_key": "",
                "masked_text": "Иван Петров сказал, что релиз 5 декабря.",
                "entity_map": {},
                "preset": "summary",
                "model": "test/model",
            },
        )
        assert response.status_code == 200
        assert "Иван Петров" not in sent[0]
        assert "[PERSON_1]" in sent[0]


class TestMaskingPolicy:
    @pytest.fixture(autouse=True)
    def fake_ner(self, monkeypatch):
        monkeypatch.setattr(api, "get_ner", lambda: _NoNer())

    def test_the_organisation_can_forbid_turning_masking_off(self, client, monkeypatch):
        monkeypatch.setattr(config, "POLICY", policy.Policy(present=True, mask_pii=True))
        response = client.post("/api/settings", json={"mask_pii": False})
        assert response.status_code == 403

    def test_the_policy_keeps_masking_on_when_the_switch_is_off(self, monkeypatch):
        monkeypatch.setenv("MASK_PII", "0")
        monkeypatch.setattr(config, "POLICY", policy.Policy(present=True, mask_pii=True))
        assert api.masking_required() is True
        assert api._spans("Звоните по номеру +7 916 123-45-67")

    def test_without_a_policy_the_switch_decides(self, monkeypatch):
        monkeypatch.setenv("MASK_PII", "0")
        monkeypatch.setattr(config, "POLICY", policy.Policy())
        assert api.masking_required() is False


class TestPolicyBaseUrl:
    def test_remembering_a_key_cannot_change_the_pinned_address(self, client, monkeypatch):
        monkeypatch.setattr(config, "POLICY", policy.Policy(present=True, base_url="https://example.com/api/v1"))
        response = client.post(
            "/api/settings/verify",
            json={"key": "sk-test", "base_url": "https://evil.example/v1", "remember": True},
        )
        assert response.status_code == 403


class TestMaskKnown:
    def test_a_case_ending_still_finds_the_person(self):
        assert masking.mask_known("Спросить у Петрову", {"PERSON_1": "Иван Петров"}) == "Спросить у [PERSON_1]"

    def test_a_bare_surname_finds_the_person(self):
        assert masking.mask_known("Это Петров", {"PERSON_1": "Иван Сергеевич Петров"}) == "Это [PERSON_1]"

    def test_an_unknown_value_is_left_alone(self):
        assert masking.mask_known("Поговорили о погоде", ENTITY_MAP) == "Поговорили о погоде"

    def test_a_non_person_value_is_matched_whole(self):
        assert masking.mask_known("звонил на +7 916 123-45-67", ENTITY_MAP) == "звонил на [PHONE_1]"


class TestRenameTokens:
    def test_brackets_and_case_tags_survive(self):
        assert masking.rename_tokens("[PERSON_1|gen]", {"PERSON_1": "PERSON_2"}) == "[PERSON_2|gen]"

    def test_other_tokens_are_untouched(self):
        assert masking.rename_tokens("[PHONE_1] и [PERSON_1]", {"PERSON_1": "PERSON_2"}) == "[PHONE_1] и [PERSON_2]"


class TestDictationPreset:
    """The dictation cleanup used names that do not exist and always fell back.

    `detect_spans`, `masking.*` and `LlmClient` were never defined in `main`, and
    the reply fields were `masked.text`/`res.text`; every run raised `NameError`,
    the catch swallowed it, and the person got the raw text back. It also sent the
    raw text when masking was off, which is what the fallback looked like.
    """

    def test_the_preset_runs_and_masks_what_it_sends(self, client, monkeypatch):
        sent: list[str] = []

        def fake_complete(self, masked_text, model="", prompt=None, system="", **kwargs):
            sent.append(masked_text)
            return llm.LlmResult(reply="Позвонить [PERSON_1].", model="test", tokens_in=1, tokens_out=1)

        monkeypatch.setattr(llm.OpenRouterClient, "complete", fake_complete)
        out = api._apply_dictation_preset("Позвонить Ивану Петрову завтра", "clean")
        assert "Иван Петров" not in sent[0]
        assert "[PERSON_1]" in sent[0]
        # The case comes back from the tag or the preposition, and this sentence
        # has neither: the name is restored in the nominative. The point here is
        # that the token went out and the name came back.
        assert "[PERSON_1]" not in out
        assert "Петров" in out

    def test_a_failure_still_returns_the_raw_text(self, client, monkeypatch):
        def boom(self, *args, **kwargs):
            raise llm.LlmError("нет связи")

        monkeypatch.setattr(llm.OpenRouterClient, "complete", boom)
        assert api._apply_dictation_preset("привет", "clean") == "привет"


class TestLocalApiDoor:
    """The API is on 127.0.0.1, which every process on this machine can reach."""

    def test_without_a_token_set_the_api_answers_as_before(self, client, monkeypatch):
        monkeypatch.setattr(api, "API_TOKEN", "")
        assert client.get("/api/sessions").status_code == 200

    def test_with_a_token_a_request_without_it_is_refused(self, client, monkeypatch):
        monkeypatch.setattr(api, "API_TOKEN", "s3cret")
        assert client.get("/api/sessions").status_code == 401

    def test_with_the_token_it_answers(self, client, monkeypatch):
        monkeypatch.setattr(api, "API_TOKEN", "s3cret")
        response = client.get("/api/sessions", headers={"X-Protokol-Token": "s3cret"})
        assert response.status_code == 200

    def test_a_wrong_token_is_refused(self, client, monkeypatch):
        monkeypatch.setattr(api, "API_TOKEN", "s3cret")
        assert client.get("/api/sessions", headers={"X-Protokol-Token": "s3cre"}).status_code == 401

    def test_the_health_check_stays_open(self, client, monkeypatch):
        # The shell polls it before it has a window to hand a token to.
        monkeypatch.setattr(api, "API_TOKEN", "s3cret")
        assert client.get("/api/health").status_code == 200

    def test_a_foreign_host_is_refused(self, client):
        # A page that points a name at 127.0.0.1 sends its own Host; ours never is.
        response = client.get("/api/sessions", headers={"Host": "evil.example"})
        assert response.status_code == 400
