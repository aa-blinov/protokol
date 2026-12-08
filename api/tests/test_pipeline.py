"""The provider-neutral pipeline contract and its privacy invariant."""

from __future__ import annotations

import numpy as np

import llm
import masking
import pipeline


class FakeStt:
    def transcribe(self, audio, suffix=".wav"):
        return "Иван позвонил", 2.5


class FakeLlm:
    def __init__(self):
        self.calls = []

    def complete(self, masked_text, model=llm.DEFAULT_MODEL, prompt=None, system="", **kwargs):
        self.calls.append(("complete", masked_text, model, system, kwargs))
        return llm.LlmResult(reply="ok", model=model, tokens_in=1, tokens_out=1)

    def complete_meeting(self, masked_text, model=llm.DEFAULT_MODEL, preset="", extra="", body=None):
        self.calls.append(("summary", masked_text, model, preset, extra, body))
        return llm.LlmResult(reply="итог", model=model, tokens_in=1, tokens_out=1)


def masker(text):
    start = text.find("Иван")
    spans = [masking.Span(start, start + 4, "FIRST_NAME", 0.99)] if start >= 0 else []
    return masking.mask(text, spans)


def test_transcribe_uses_the_stt_protocol():
    service = pipeline.PipelineOrchestrator(FakeStt(), masker, lambda: FakeLlm())
    result = service.transcribe(b"audio", ".wav")
    assert result.text == "Иван позвонил"
    assert result.duration_sec == 2.5


def test_mask_preserves_existing_tokens_and_their_reverse_map():
    service = pipeline.PipelineOrchestrator(None, masker, lambda: FakeLlm())
    document = service.mask("[PERSON_1] позвонил", {"PERSON_1": "Иван"})
    assert document.text == "[PERSON_1] позвонил"
    assert document.entity_map == {"PERSON_1": "Иван"}


def test_summary_cannot_omit_the_masked_document():
    fake = FakeLlm()
    service = pipeline.PipelineOrchestrator(None, masker, lambda: fake)
    document = service.mask("Иван позвонил")
    service.summarize(document, pipeline.SummaryRequest(model="m", preset="protocol", extra="по делу"))
    call = fake.calls[0]
    assert call[0] == "summary"
    assert call[1] == "[PERSON_1] позвонил"
    assert call[3:] == ("protocol", "по делу", None)


def test_completion_uses_the_same_masked_boundary():
    fake = FakeLlm()
    service = pipeline.PipelineOrchestrator(None, masker, lambda: fake)
    document = service.mask("Иван позвонил")
    service.complete(document, pipeline.CompletionRequest(model="m", system="system", material="notes"))
    call = fake.calls[0]
    assert call[0] == "complete"
    assert call[1] == "[PERSON_1] позвонил"
    assert call[4]["material"] == "notes"
