"""WER comparison of ASR candidates on FLEURS test splits from parquet shards.

The original run_wer_fleurs.py reads the unpacked tarball layout; this one reads
the datasets-server parquet shards (no HF token needed) and can load any model
onnx-asr knows, so candidates compete on the same audio, the same normalisation
and the same edit distance. The shipped pipeline (gigaam-v3-e2e-rnnt int8) is the
baseline every other model is measured against.

Splits:
  ru          Russian FLEURS test, as-is.
  en          English FLEURS test (sanity check for multilingual candidates).
  codeswitch  Russian utterance + 0.4 s silence + English utterance, transcript
              concatenated. Tests the open risk from HYPOTHESES.md: a Russian
              model staying in Russian mode after the switch.

Needs pyarrow in the benchmark venv (pip install pyarrow); it is not a runtime
dependency of the app.

Run: .venv/bin/python benchmarks/run_wer_parquet.py --model rnnt --split ru
     .venv/bin/python benchmarks/run_wer_parquet.py --model parakeet --split codeswitch --limit 40
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import time
from pathlib import Path

import av
import numpy as np
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(HERE))

import config  # noqa: E402
import onnx_asr  # noqa: E402
from run_wer_fleurs import edit_distance, normalise  # noqa: E402
from stt import TARGET_SAMPLE_RATE, Stt  # noqa: E402

CORPUS = HERE / "corpus" / "fleurs-parquet"
GAP_SECONDS = 0.4


def load_rows(name: str) -> list[tuple[np.ndarray, str]]:
    path = CORPUS / f"{name}_test.parquet"
    if not path.is_file():
        raise SystemExit(f"нет {path}, скачайте шард google/fleurs {name}")
    rows = []
    for row in pq.read_table(path).to_pylist():
        audio = row["audio"]["bytes"]
        with av.open(io.BytesIO(audio)) as container:
            resampler = av.AudioResampler(format="s16", layout="mono", rate=TARGET_SAMPLE_RATE)
            chunks = [
                out.to_ndarray().reshape(-1)
                for frame in container.decode(container.streams.audio[0])
                for out in resampler.resample(frame)
            ]
        rows.append((np.concatenate(chunks).astype(np.int16), row["transcription"]))
    return rows


def build_cases(split: str, limit: int) -> list[tuple[np.ndarray, str]]:
    if split == "ru":
        cases = load_rows("ru_ru")
    elif split == "en":
        cases = load_rows("en_us")
    elif split == "codeswitch":
        ru = load_rows("ru_ru")
        en = load_rows("en_us")
        gap = np.zeros(int(GAP_SECONDS * TARGET_SAMPLE_RATE), dtype=np.int16)
        cases = [
            (
                np.concatenate([ru[i][0], gap, en[i][0]]).astype(np.int16),
                f"{ru[i][1]} {en[i][1]}",
            )
            for i in range(min(len(ru), len(en)))
        ]
    else:
        raise ValueError(split)
    return cases[:limit] if limit else cases


def silence_segments(samples: np.ndarray, min_gap: float = 0.35) -> list[np.ndarray]:
    """Split at the middle of every silence run of at least ``min_gap`` seconds.

    Language selection in every candidate model happens per recognise() call, so
    a code-switch inside one chunk is lost wholesale. Cutting at pauses gives
    each language its own call; segments shorter than 0.3 s merge into the
    previous one instead of becoming fragments.
    """
    frame = TARGET_SAMPLE_RATE // 50  # 20 ms
    count = samples.size // frame
    if count == 0:
        return [samples]
    x = samples[: count * frame].astype(np.float32).reshape(count, frame)
    rms = np.sqrt(np.mean(x * x, axis=1))
    threshold = max(float(rms.max()) * 0.02, 1.0)
    silent = rms < threshold
    need = int(min_gap * 1000 / 20)
    cuts: list[int] = []
    run = 0
    for i, is_silent in enumerate(silent):
        run = run + 1 if is_silent else 0
        if run == need:
            cuts.append((i - need // 2 + 1) * frame)
    bounds = [0, *cuts, samples.size]
    segments: list[np.ndarray] = []
    for start, end in zip(bounds, bounds[1:]):
        piece = samples[start:end]
        if segments and piece.size < TARGET_SAMPLE_RATE * 0.3:
            segments[-1] = np.concatenate([segments[-1], piece])
        elif piece.size:
            segments.append(piece)
    return segments or [samples]


def transcribe(stt, samples: np.ndarray, silence_split: bool) -> str:
    if not silence_split:
        return stt.transcribe_samples(samples)
    return " ".join(
        text for text in (stt.transcribe_samples(seg).strip() for seg in silence_segments(samples)) if text
    )


def wrap(model) -> Stt:
    """A bare Stt shell around an onnx-asr model, for its chunking in transcribe_samples."""
    stt = object.__new__(Stt)
    stt.model = model
    return stt


class RouterStt:
    """Transcribe silence-delimited segments with both the Russian model and the
    multilingual one, keeping the multilingual text only where it comes back
    predominantly Latin-script while the Russian model stayed Cyrillic.

    An English stretch through the Russian model returns as Cyrillic
    transliteration, which script share cannot tell apart from real Russian by
    length alone; the multilingual model's own output gives the signal away.
    """

    def __init__(self, russian: Stt, multi: Stt):
        self.russian = russian
        self.multi = multi

    @staticmethod
    def _latin_share(text: str) -> float:
        words = text.split()
        if not words:
            return 0.0
        latin = sum(1 for w in words if any("a" <= c.lower() <= "z" for c in w))
        return latin / len(words)

    def transcribe_samples(self, samples: np.ndarray) -> str:
        out: list[str] = []
        for segment in silence_segments(samples):
            ru_text = self.russian.transcribe_samples(segment).strip()
            multi_text = self.multi.transcribe_samples(segment).strip()
            if (
                self._latin_share(multi_text) >= 0.5
                and self._latin_share(multi_text) > self._latin_share(ru_text) + 0.3
            ):
                out.append(multi_text)
            elif ru_text:
                out.append(ru_text)
            else:
                out.append(multi_text)
        return " ".join(t for t in out if t)


def load_candidate(name: str, quantization: str | None):
    options = config.session_options(config.INFERENCE_THREADS)
    providers = config.ort_providers()
    if name == "rnnt":
        return Stt(config.GIGAAM_DIR, threads=config.INFERENCE_THREADS)
    if name == "router":
        multi = wrap(
            onnx_asr.load_model(
                "gigaam-multilingual-large-ctc",
                quantization=quantization,
                sess_options=options,
                providers=providers,
            )
        )
        return RouterStt(Stt(config.GIGAAM_DIR, threads=config.INFERENCE_THREADS), multi)
    specs = {
        "ctc": "gigaam-v3-e2e-ctc",
        "multi-ctc": "gigaam-multilingual-ctc",
        "multi-ctc-large": "gigaam-multilingual-large-ctc",
        "parakeet": "nemo-parakeet-tdt-0.6b-v3",
        "fastconformer-ru-rnnt": "nemo-fastconformer-ru-rnnt",
        "fastconformer-ru-ctc": "nemo-fastconformer-ru-ctc",
        "turbo": "onnx-community/whisper-large-v3-turbo",
        "canary": "nemo-canary-1b-v2",
    }
    model = onnx_asr.load_model(
        specs[name], quantization=quantization, sess_options=options, providers=providers
    )
    return wrap(model)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="rnnt")
    parser.add_argument("--split", choices=["ru", "en", "codeswitch"], default="ru")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--quantization", default="int8", choices=["int8", "none"])
    parser.add_argument("--silence-split", action="store_true")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    cases = build_cases(args.split, args.limit)
    stt = load_candidate(args.model, None if args.quantization == "none" else args.quantization)

    total_words = errors = substitutions = deletions = insertions = 0
    audio_seconds = 0.0
    worst: list[tuple[float, str, str]] = []
    started = time.perf_counter()
    for samples, transcript in cases:
        audio_seconds += samples.size / TARGET_SAMPLE_RATE
        reference = normalise(transcript)
        hypothesis = normalise(transcribe(stt, samples, args.silence_split))
        clip_errors, sub, dele, ins, words = edit_distance(reference, hypothesis)
        substitutions += sub
        deletions += dele
        insertions += ins
        total_words += words
        errors += clip_errors
        if words and clip_errors / words > 0.5:
            worst.append((clip_errors / words, " ".join(reference), " ".join(hypothesis)))
    elapsed = time.perf_counter() - started
    wer = 100 * errors / max(total_words, 1)

    label = args.model + ("+sil" if args.silence_split else "")
    print(f"модель: {label} ({args.quantization}), сплит: {args.split}, клипов: {len(cases)}")
    print(f"аудио: {audio_seconds / 60:.1f} мин, слов в эталоне: {total_words}")
    print(f"замен: {substitutions}  удалений: {deletions}  вставок: {insertions}")
    print(f"WER: {wer:.2f}%")
    print(f"время: {elapsed:.1f} с, реальный фактор {elapsed / max(audio_seconds, 1):.3f}")
    if worst:
        print()
        print("худшие случаи (WER больше 50%):")
        for rate, ref, hyp in sorted(worst, reverse=True)[:3]:
            print(f"  {rate * 100:.0f}%")
            print(f"    эталон: {ref[:110]}")
            print(f"    модель: {hyp[:110]}")

    record = {
        "model": label,
        "quantization": args.quantization,
        "split": args.split,
        "clips": len(cases),
        "words": total_words,
        "substitutions": substitutions,
        "deletions": deletions,
        "insertions": insertions,
        "wer": round(wer, 2),
        "audio_seconds": round(audio_seconds, 1),
        "elapsed_seconds": round(elapsed, 1),
        "rtf": round(elapsed / max(audio_seconds, 1), 4),
    }
    if args.json_out:
        out = Path(args.json_out)
        history = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else []
        history.append(record)
        out.write_text(json.dumps(history, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
