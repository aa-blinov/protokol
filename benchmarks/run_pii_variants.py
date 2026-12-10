"""Which rule variants keep the PII benchmark F1 without reopening dictation leaks.

HYPOTHESES.md records the trade: the rules as shipped hold overall F1 at 94.8%
but INN drops 6.8 points against the model alone, paid for masking INNs in
dictation at all. This tries the obvious narrowings against both yardsticks at
once: the redmadrobot benchmark (token F1) and text-level leak probes built from
the run_dictation_leak.py cases (that script needs macOS `say`; the masking
layer sees the same text either way).

Variants monkeypatch api/rules.py in-process; nothing shipped changes unless a
variant wins on both measures.

Run: .venv/bin/python benchmarks/run_pii_variants.py
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(HERE))

import config  # noqa: E402
import rules  # noqa: E402
from masking import mask  # noqa: E402
from ner import PiiNer  # noqa: E402
from run_pii_benchmark import FOLD, load_rows, score  # noqa: E402

ORIGINAL_NAMED = rules._named_identifier
ORIGINAL_WINDOW = rules._NAME_WINDOW


def full_spans(text: str, model_spans):
    """main._spans without the policy gate, with the current rules patched in."""
    relabelled = rules.relabel_by_name(text, list(model_spans))
    return (
        relabelled
        + rules.fill_gaps(text, relabelled, rules.find_candidates(text))
        + rules.fill_word_gaps(text, relabelled, rules.find_word_candidates(text))
    )


def no_inn_keyword(text: str, start: int):
    named = ORIGINAL_NAMED(text, start)
    return None if named == "INN" else named


def inn_keyword_near(text: str, start: int):
    named = ORIGINAL_NAMED(text, start)
    if named != "INN":
        return named
    rules._NAME_WINDOW = 40
    try:
        near = ORIGINAL_NAMED(text, start)
    finally:
        rules._NAME_WINDOW = ORIGINAL_WINDOW
    return "INN" if near == "INN" else None


VARIANTS = {
    "current": lambda: None,
    "name-window-40": lambda: setattr(rules, "_NAME_WINDOW", 40),
    "no-inn-keyword": lambda: setattr(rules, "_named_identifier", no_inn_keyword),
    "inn-keyword-within-40": lambda: setattr(rules, "_named_identifier", inn_keyword_near),
}


def restore():
    rules._NAME_WINDOW = ORIGINAL_WINDOW
    rules._named_identifier = ORIGINAL_NAMED


# (text, expected digit string) — a leak is a run of 4+ digits from the expected
# string surviving in the masked text, the same rule run_dictation_leak.py uses.
LEAK_PROBES = [
    ("ИНН 100000000074", "100000000074"),
    ("инн сто ноль ноль ноль ноль ноль ноль ноль ноль ноль семь четыре", "100000000074"),
    ("карта четыре два семь шесть три восемь ноль ноль один два три четыре пять шесть семь девять", "4276380012345679"),
    ("427 63800 1234 5679", "4276380012345679"),
    ("серия 4508 номер 123456, выдан в отделе МВД", "4508123456"),
    ("паспорт серия четыре пять ноль восемь номер один два три четыре пять шесть", "4508123456"),
    ("телефон плюс семь девятьсот шестнадцать четыреста сорок восемь двадцать два ноль девять", "79164482209"),
]
KEEP_PROBES = ["номер заказа AZ9876543210", "4500 рублей", "14 марта 2026 года", "заказ 123456 на сумму 4500"]


def probe(ner) -> tuple[int, int]:
    leaks = 0
    for text, expected in LEAK_PROBES:
        masked = mask(text, full_spans(text, ner.predict(text))).masked_text
        runs = [r for r in re.findall(r"\d{4,}", masked) if r in expected]
        leaks += bool(runs)
    overmasked = 0
    for text in KEEP_PROBES:
        masked = mask(text, full_spans(text, ner.predict(text))).masked_text
        overmasked += masked != text
    return leaks, overmasked


def main() -> int:
    rows = load_rows()
    ner = PiiNer(config.PII_NER_DIR, threads=config.INFERENCE_THREADS)
    started = time.perf_counter()
    model_preds = [ner.predict(text) for text, _spans, _gold in rows]
    model_only = [[(s.start, s.end, FOLD.get(s.label, s.label)) for s in spans] for spans in model_preds]
    base = score(rows, model_only)
    bp, br, bf = base["prf"](base["total"])
    print(f"только модель: P {bp * 100:.1f}% R {br * 100:.1f}% F1 {bf * 100:.1f}%")

    interesting = ["INN", "SNILS", "PASSPORT", "PHONE", "CREDIT_CARD", "DRIVER_LICENSE", "OMS"]
    for name, apply_variant in VARIANTS.items():
        restore()
        apply_variant()
        preds = [
            [(s.start, s.end, FOLD.get(s.label, s.label)) for s in full_spans(text, spans)]
            for (text, _s, _g), spans in zip(rows, model_preds)
        ]
        result = score(rows, preds)
        p, r, f1 = result["prf"](result["total"])
        per = {label: result["prf"](result["per_label"][label])[2] * 100 for label in interesting}
        leaks, overmasked = probe(ner)
        print(
            f"{name:22s} P {p * 100:5.1f}% R {r * 100:5.1f}% F1 {f1 * 100:5.1f}% | "
            + " ".join(f"{label} {per[label]:.1f}%" for label in interesting)
            + f" | утечек {leaks}/{len(LEAK_PROBES)}, лишних {overmasked}/{len(KEEP_PROBES)}"
        )
    restore()
    print(f"время: {time.perf_counter() - started:.1f} с")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
