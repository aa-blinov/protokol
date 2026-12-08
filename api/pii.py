"""Local PII masking shared by the HTTP API and the standalone MCP server."""

from __future__ import annotations

from threading import Lock

import config
from masking import MaskResult, mask
from ner import PiiNer
from rules import fill_gaps, fill_word_gaps, find_candidates, find_word_candidates, relabel_by_name

_ner: PiiNer | None = None
_lock = Lock()


def get_ner() -> PiiNer:
    global _ner
    if _ner is None:
        with _lock:
            if _ner is None:
                _ner = PiiNer(config.PII_NER_DIR, threads=config.INFERENCE_THREADS)
    return _ner


def spans(text: str) -> list:
    """Every span to mask: the model's, plus rules only where it missed."""
    model_spans = relabel_by_name(text, get_ner().predict(text))
    return (
        model_spans
        + fill_gaps(text, model_spans, find_candidates(text))
        + fill_word_gaps(text, model_spans, find_word_candidates(text))
    )


def mask_text(text: str) -> MaskResult:
    return mask(text, spans(text))
