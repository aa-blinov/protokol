"""Diarization DER on VoxConverse test clips (real-world speech, overlaps included).

The LibriVox corpus in run_real_eval.py has no overlaps by construction, and
benchmarks/der.py (SimpleDER) cannot score them. VoxConverse clips come from
YouTube with several speakers and real overlap; pyannote-metrics scores overlap
correctly. Embeddings are extracted once per clip and reused across the
threshold sweep, so the sweep costs clustering only.

Needs pyannote-metrics in the benchmark venv (pip install pyannote-metrics);
it is not a runtime dependency of the app. The parquet shard is downloaded
from diarizers-community/voxconverse (CC-BY-4.0, ungated).

Run: .venv/bin/python benchmarks/run_diarization_voxconverse.py [--limit N]
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import av
import numpy as np
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]
sys.path.insert(0, str(ROOT / "api"))

import config  # noqa: E402
from diarization import (  # noqa: E402
    SAMPLE_RATE,
    Turn,
    Diarizer,
    _borrow_short_turns,
    cluster_embeddings,
    fold_small_clusters,
    merge_turns,
)

SHARD = HERE / "corpus" / "voxconverse" / "test-00000.parquet"
GRID = [0.30, 0.35, 0.42, 0.46, 0.50, 0.60]


def decode(audio_bytes: bytes) -> np.ndarray:
    with av.open(io.BytesIO(audio_bytes)) as container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        chunks = [
            out.to_ndarray().reshape(-1)
            for frame in container.decode(container.streams.audio[0])
            for out in resampler.resample(frame)
        ]
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def hypothesize(turns, long_enough, embeddings, threshold: float) -> list[Turn]:
    """The tail of Diarizer.diarize, at a chosen clustering threshold."""
    seconds = [t.end - t.start for t in long_enough]
    labels = cluster_embeddings(embeddings, threshold, seconds=seconds)
    labels = fold_small_clusters(embeddings, labels, seconds)
    labelled = [Turn(t.start, t.end, label) for t, label in zip(long_enough, labels)]
    borrowed = _borrow_short_turns(turns, labelled)
    return merge_turns(sorted(labelled + borrowed, key=lambda t: t.start))


def main() -> int:
    from pyannote.metrics.diarization import DiarizationErrorRate

    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if not SHARD.is_file():
        raise SystemExit(f"нет {SHARD}, скачайте шард diarizers-community/voxconverse test")

    rows = pq.read_table(SHARD).to_pylist()
    if args.limit:
        rows = rows[: args.limit]
    print(f"клипов: {len(rows)}")

    diarizer = Diarizer(
        config.DIARIZATION_SEG_DIR, config.DIARIZATION_EMB_PATH, threads=config.INFERENCE_THREADS
    )

    # Extract once per clip; the sweep reuses embeddings.
    extracted = []
    started = time.perf_counter()
    for index, row in enumerate(rows):
        audio = decode(row["audio"]["bytes"])
        turns, long_enough, embeddings = diarizer.extract_embeddings(audio)
        reference = list(zip(row["timestamps_start"], row["timestamps_end"], row["speakers"]))
        extracted.append((reference, turns, long_enough, embeddings))
        print(f"  клип {index}: {audio.size / SAMPLE_RATE:.0f} с, сегментов {len(long_enough)}")
    print(f"эмбеддинги: {time.perf_counter() - started:.1f} с")

    from pyannote.core import Annotation, Segment

    for collar in (0.25, 0.0):
        metric = DiarizationErrorRate(collar=collar)
        print(f"\ncollar {collar}")
        print(f"{'порог':>6} {'DER':>7} {'пропуск':>8} {'ложн.':>7} {'путаница':>8}")
        for threshold in GRID:
            totals = {"missed detection": 0.0, "false alarm": 0.0, "confusion": 0.0, "total": 0.0}
            for index, (reference, turns, long_enough, embeddings) in enumerate(extracted):
                uri = f"clip{index}"
                ref_ann = Annotation(uri=uri)
                for start, end, speaker in reference:
                    ref_ann[Segment(float(start), float(end)), str(speaker)] = str(speaker)
                hyp_ann = Annotation(uri=uri)
                for turn in hypothesize(turns, long_enough, embeddings, threshold):
                    hyp_ann[Segment(float(turn.start), float(turn.end)), str(turn.speaker)] = str(turn.speaker)
                components = metric.compute_components(ref_ann, hyp_ann)
                for key in totals:
                    totals[key] += components[key]
            der = (totals["missed detection"] + totals["false alarm"] + totals["confusion"]) / totals["total"]
            print(
                f"{threshold:>6.2f} {der * 100:>6.2f}% {totals['missed detection'] / totals['total'] * 100:>7.2f}% "
                f"{totals['false alarm'] / totals['total'] * 100:>6.2f}% {totals['confusion'] / totals['total'] * 100:>7.2f}%"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
