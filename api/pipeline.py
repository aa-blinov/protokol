"""Provider-neutral STT -> mask -> LLM contract.

The HTTP layer owns uploads, policy and persistence. This module owns the privacy
invariant: an LLM receives a :class:`MaskedDocument`, never an arbitrary raw
string. Local and remote STT implementations, and local/remote LLM clients, satisfy
the same protocols so the orchestration does not branch on a vendor.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np

import analysis_cache
import llm
import masking
from dialogue import Word
from stt import TARGET_SAMPLE_RATE


@dataclass(frozen=True)
class TranscriptResult:
    text: str
    duration_sec: float


@dataclass(frozen=True)
class MaskedDocument:
    text: str
    entity_map: dict[str, str]
    entities: tuple[masking.MaskedEntity, ...]
    masking_version: int = analysis_cache.MASKING_VERSION


@dataclass(frozen=True)
class SummaryRequest:
    model: str
    preset: str = llm.DEFAULT_PRESET
    extra: str = ""
    body: str | None = None


@dataclass(frozen=True)
class CompletionRequest:
    model: str
    system: str
    material: str = "transcript"
    max_tokens: int = llm.MAX_OUTPUT_TOKENS
    reasoning: str | None = None


class SttEngine(Protocol):
    def transcribe(self, audio: bytes, suffix: str = ".wav") -> tuple[str, float]: ...

    def transcribe_samples(self, samples: np.ndarray) -> str: ...

    def word_chunks(self, samples: np.ndarray) -> list[np.ndarray]: ...

    def words_in_chunk(self, chunk: np.ndarray, offset: float) -> list[Word]: ...


class LlmEngine(Protocol):
    def complete(
        self,
        masked_text: str,
        model: str = llm.DEFAULT_MODEL,
        prompt: str | None = None,
        system: str = llm.SYSTEM_PROMPT,
        max_tokens: int = llm.MAX_OUTPUT_TOKENS,
        material: str = "transcript",
        reasoning: str | None = None,
    ) -> llm.LlmResult: ...

    def complete_meeting(
        self,
        masked_text: str,
        model: str = llm.DEFAULT_MODEL,
        preset: str = llm.DEFAULT_PRESET,
        extra: str = "",
        body: str | None = None,
    ) -> llm.LlmResult: ...


Masker = Callable[[str], masking.MaskResult]
LlmFactory = Callable[[], LlmEngine]


class PipelineOrchestrator:
    def __init__(self, stt: SttEngine | None, masker: Masker, llm_factory: LlmFactory):
        self._stt = stt
        self._masker = masker
        self._llm_factory = llm_factory

    def transcribe(self, audio: bytes, suffix: str = ".wav") -> TranscriptResult:
        if self._stt is None:
            raise RuntimeError("STT engine is not configured")
        text, duration = self._stt.transcribe(audio, suffix)
        return TranscriptResult(text=text, duration_sec=duration)

    def transcribe_samples(self, samples: np.ndarray) -> TranscriptResult:
        if self._stt is None:
            raise RuntimeError("STT engine is not configured")
        return TranscriptResult(
            text=self._stt.transcribe_samples(samples),
            duration_sec=len(samples) / TARGET_SAMPLE_RATE,
        )

    def mask(self, text: str, known_map: dict[str, str] | None = None) -> MaskedDocument:
        result = masking.mask_preserving_tokens(text, self._masker, known_map)
        return MaskedDocument(
            text=result.masked_text,
            entity_map=result.entity_map,
            entities=tuple(result.entities),
        )

    def summarize(self, document: MaskedDocument, request: SummaryRequest) -> llm.LlmResult:
        return self._llm_factory().complete_meeting(
            document.text,
            request.model,
            request.preset,
            request.extra,
            body=request.body,
        )

    def complete(self, document: MaskedDocument, request: CompletionRequest) -> llm.LlmResult:
        return self._llm_factory().complete(
            document.text,
            request.model,
            system=request.system,
            max_tokens=request.max_tokens,
            material=request.material,
            reasoning=request.reasoning,
        )
