"""Speech to text via GigaAM-v3 ONNX (``onnx-asr``).

Uses the ``e2e`` RNN-T variant: unlike the plain v3 heads it adds punctuation *and*
normalises dictated digits ("восемь девятьсот..." -> "8 912..."), which is what
lets the PII model recognise phone, passport and INN numbers at all. With a plain
head those numbers reach OpenRouter unmasked, so this choice is a privacy
requirement, not a quality preference.

Uploaded audio can be any container or codec, so it is decoded to 16 kHz mono
PCM with PyAV before inference — the model only accepts 16 kHz PCM. PyAV is used
instead of an external `ffmpeg` binary on purpose: its wheel embeds the FFmpeg
libraries, so the decoder ships inside the PyInstaller bundle. Calling a system
`ffmpeg` would break the app on any machine that has not installed one.

Decoded samples are written to a WAV and handed to ``recognize`` as a path, not
as an array: ``onnx_asr`` does not renormalise arrays, so passing samples would
mean reproducing its int16->float32 scaling exactly to avoid silently degrading
accuracy. Letting it read the WAV keeps that step in its hands.

Long audio is split first, into chunks of at most ``SEGMENT_MAX_SECONDS``. The
RNN-T head is trained on short utterances; its model card limits it to about 25 s.
Measured on an 8-minute interview, 120 s chunks recognised 904 words where 20 s
and 25 s chunks recognised 1051 and 1053: the long chunks silently lose speech.
The CTC head lost words at 120 s as well (1011 against 1059 at 20 s), and on a
labelled dialogue its error rate went from 4.35% at 20 s to 5.83% at 120 s.
Chunks are cut at the quietest frame near the limit rather than on a fixed grid,
so a cut rarely lands mid-word.
"""

from __future__ import annotations

import io
import os
import tempfile
import time
import wave
from pathlib import Path

import av
import numpy as np
import onnx_asr
from av.error import FFmpegError

import config
from dialogue import Word, words_from_timed_text

MODEL_NAME = "gigaam-v3-e2e-rnnt"
# int8 weights: on our tests the same accuracy as fp32 (0% WER clean, +0.8 pp at
# 0 dB noise — one word in 122), but the model loads ~0.5 GB lighter (225 MB on
# disk vs 845 MB) and the bundle shrinks with it. On a 16 GB laptop that matters.
QUANTIZATION = "int8"
TARGET_SAMPLE_RATE = 16_000
_PCM_PREFIX = "protokol-pcm-"
_PCM_MAX_AGE_SECONDS = 300
_IS_WINDOWS = os.name == "nt"

# Chunk ceiling for either head. The RNN-T model card limits it to about 25 s, and
# 120 s chunks lost about 14% of the words on a real interview (see the module
# docstring). 20 s keeps a margin under that limit; 25 s and 20 s scored the same
# within noise.
SEGMENT_MAX_SECONDS = 20.0
_FRAME_MS = 20
_HOP_MS = 10


class Stt:
    def __init__(
        self,
        model_dir: str | Path,
        threads: int = 4,
        model_name: str = MODEL_NAME,
        quantization: str | None = QUANTIZATION,
    ):
        self.model_dir = Path(model_dir)
        if not self.model_dir.is_dir() or not any(self.model_dir.iterdir()):
            raise FileNotFoundError(f"Missing model artifacts in {self.model_dir}")
        options = config.session_options(threads)
        self.model = onnx_asr.load_model(
            model_name,
            path=self.model_dir,
            sess_options=options,
            providers=config.ort_providers(),
            quantization=quantization,
        )
        # Same weights, but returning time per token — used to attribute words to
        # speaker turns instead of transcribing each turn blind.
        self._timestamps = self.model.with_timestamps()


    def transcribe(self, audio: bytes, suffix: str = ".wav") -> tuple[str, float]:
        """Return ``(text, duration_seconds)`` for raw audio bytes.

        No cap on length: the previous one-hour limit was a product decision, not
        a property of the models. What bounds a request now is memory -- the
        upload is read whole and decoded whole before anything is checked, so a
        long recording is accepted and paid for in RAM.
        """
        samples = self._decode(audio)
        duration = len(samples) / TARGET_SAMPLE_RATE
        return self.transcribe_samples(samples), duration

    @staticmethod
    def decode(audio: bytes) -> np.ndarray:
        """Raw audio bytes -> 16 kHz mono int16 samples (public wrapper)."""
        return Stt._decode(audio)

    @staticmethod
    def decode_stereo(audio: bytes) -> tuple[np.ndarray, np.ndarray]:
        """Raw audio bytes -> (left, right) 16 kHz int16 channels (mic and system audio)."""
        flat = Stt._decode_samples(audio, "stereo")
        return flat[0::2], flat[1::2]

    def transcribe_samples(self, samples: np.ndarray) -> str:
        """Recognize already-decoded 16 kHz mono samples, splitting long audio."""
        chunks = self._split_long(samples)
        texts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            for index, chunk in enumerate(chunks):
                wav_path = Path(tmp) / f"chunk{index}.wav"
                self._write_wav(chunk, wav_path)
                texts.append(self.model.recognize(str(wav_path)).strip())
        return " ".join(text for text in texts if text)

    def transcribe_words(self, samples: np.ndarray) -> list[Word]:
        """Recognize the whole audio and return its words with their times.

        Each chunk is recognised on its own; the caller then assigns each word to
        the speaker turn it falls in. The analysis uses the chunk methods directly,
        so that it can report progress between chunks.
        """
        words: list[Word] = []
        offset = 0.0
        for chunk in self.word_chunks(samples):
            words.extend(self.words_in_chunk(chunk, offset))
            offset += len(chunk) / TARGET_SAMPLE_RATE
        return words

    def word_chunks(self, samples: np.ndarray) -> list[np.ndarray]:
        """The pieces the word pass runs over, in order. Long audio is split at quiet frames."""
        return self._split_long(samples)

    def words_in_chunk(self, chunk: np.ndarray, offset: float) -> list[Word]:
        """Words of one piece of audio, with their times moved ``offset`` seconds into the recording."""
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "words.wav"
            self._write_wav(chunk, wav_path)
            result = self._timestamps.recognize(str(wav_path))
        times = self._char_times(result.tokens, result.timestamps, result.text)
        return [
            Word(word.text, word.start + offset, word.end + offset)
            for word in words_from_timed_text(result.text, times)
        ]

    @staticmethod
    def _char_times(tokens: list[str], timestamps: list[float] | None, text: str) -> list[float]:
        """The time of every character in ``text``.

        ``onnx_asr`` builds its text from the tokens with a whitespace cleanup,
        so text and tokens are not index-aligned. The cleanup only drops or
        collapses whitespace, which keeps the other characters in order — so
        walking the text and taking the next matching character in the raw token
        stream recovers each character's time without re-implementing it.
        """
        if not timestamps:
            return [0.0] * len(text)
        raw = "".join(tokens)
        raw_time = [time for token, time in zip(tokens, timestamps) for _ in token]
        times: list[float] = []
        index = 0
        for char in text:
            while index < len(raw) and raw[index] != char:
                index += 1
            times.append(raw_time[index] if index < len(raw) else (times[-1] if times else 0.0))
            index += 1
        return times

    @classmethod
    def _split_long(cls, samples: np.ndarray, max_seconds: float = SEGMENT_MAX_SECONDS) -> list[np.ndarray]:
        """Cut int16 mono samples into chunks of at most ``max_seconds``.

        Each cut lands on the quietest 10 ms frame in the last 40% before the
        limit (a VAD-lite split on frame energy), so a cut rarely splits a word.
        Audio that already fits, or is too short to hold a frame, is returned
        as a single chunk and never touched.
        """
        frame = int(TARGET_SAMPLE_RATE * _FRAME_MS / 1000)
        hop = int(TARGET_SAMPLE_RATE * _HOP_MS / 1000)
        max_len = int(max_seconds * TARGET_SAMPLE_RATE)
        if len(samples) <= max_len or len(samples) < frame:
            return [samples]

        total_frames = max(0, (len(samples) - frame) // hop + 1)
        chunks: list[np.ndarray] = []
        start = 0
        while len(samples) - start > max_len:
            limit = start + max_len
            low = min(max(start + int(max_len * 0.6), 0) // hop, total_frames - 1)
            high = min(limit // hop, total_frames)
            if high <= low:
                cut = limit
            else:
                # Only the last 40% of the upcoming chunk is searched. Converting
                # the whole recording to float32 here used to add a second full-size
                # allocation on top of the decoded PCM.
                window_start = low * hop
                window_end = min(len(samples), (high - 1) * hop + frame)
                window = samples[window_start:window_end].astype(np.float32)
                frames = np.lib.stride_tricks.sliding_window_view(window, frame)[::hop]
                energy = np.sqrt(np.mean(frames * frames, axis=1) + 1e-9)
                cut = (low + int(np.argmin(energy))) * hop + frame // 2
            cut = min(max(cut, start + hop), limit)
            chunks.append(samples[start:cut])
            start = cut
        chunks.append(samples[start:])
        return [chunk for chunk in chunks if len(chunk)]

    @staticmethod
    def _decode(audio: bytes) -> np.ndarray:
        """Any container/codec -> mono 16 kHz int16 samples, in-process."""
        return Stt._decode_samples(audio, "mono")

    @staticmethod
    def cleanup_temp_files(max_age_seconds: int = _PCM_MAX_AGE_SECONDS) -> None:
        """Remove decoded PCM files that Windows could not unlink while mapped."""
        cutoff = time.time() - max_age_seconds
        for path in Path(tempfile.gettempdir()).glob(f"{_PCM_PREFIX}*.pcm"):
            try:
                if path.stat().st_mtime >= cutoff:
                    continue
                path.unlink(missing_ok=True)
            except OSError:
                # A live memmap still owns the file on Windows. The next health
                # check retries after the request has released it.
                pass

    @staticmethod
    def _decode_samples(audio: bytes, layout: str) -> np.ndarray:
        """Any container/codec -> 16 kHz int16 samples in ``layout`` ('mono' or 'stereo')."""
        Stt.cleanup_temp_files()
        try:
            with av.open(io.BytesIO(audio)) as container:
                if not container.streams.audio:
                    raise ValueError("Cannot decode audio: no audio track in the file")
                resampler = av.AudioResampler(
                    format=av.AudioFormat("s16"), layout=layout, rate=TARGET_SAMPLE_RATE
                )
                channels = 1 if layout == "mono" else 2
                max_values = TARGET_SAMPLE_RATE * config.MAX_DECODED_SECONDS * channels
                descriptor, path = tempfile.mkstemp(prefix=_PCM_PREFIX, suffix=".pcm")
                written = 0
                mapped = False
                try:
                    # Decode straight to a temporary PCM file. The returned memmap
                    # keeps the working set bounded instead of holding the complete
                    # recording in a Python bytes/bytearray plus a NumPy copy.
                    with os.fdopen(descriptor, "wb") as output_file:
                        def append(output) -> None:
                            nonlocal written
                            data = output.to_ndarray().reshape(-1).astype(np.int16, copy=False).tobytes()
                            output_file.write(data)
                            written += len(data) // 2
                            if written > max_values:
                                hours = config.MAX_DECODED_SECONDS / 3600
                                raise ValueError(
                                    f"Cannot decode audio: recording is longer than {hours:g} hours"
                                )

                        for frame in container.decode(container.streams.audio[0]):
                            for output in resampler.resample(frame):
                                append(output)
                        for output in resampler.resample(None):  # flush the resampler tail
                            append(output)
                    if written == 0:
                        raise ValueError("Cannot decode audio: no samples decoded")
                    samples = np.memmap(path, dtype=np.int16, mode="r")
                    samples._protokol_pcm_path = path
                    mapped = True
                    return samples
                finally:
                    # POSIX keeps the mapping alive after unlink. Windows does not,
                    # so its file is removed by cleanup_temp_files once the request
                    # has released the mapping.
                    if not _IS_WINDOWS or not mapped:
                        Path(path).unlink(missing_ok=True)
        except FFmpegError as error:
            # main.py maps ValueError to a 400 with this message, so keep the type.
            raise ValueError(f"Cannot decode audio: {error}") from error

    @staticmethod
    def has_signal(samples: np.ndarray, threshold: int = 50) -> bool:
        """Peak check without allocating a full ``abs(samples)`` temporary."""
        return len(samples) > 0 and (int(samples.max()) > threshold or int(samples.min()) < -threshold)

    @staticmethod
    def _write_wav(samples: np.ndarray, target: Path) -> None:
        with wave.open(str(target), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)  # int16
            wav.setframerate(TARGET_SAMPLE_RATE)
            wav.writeframes(samples.tobytes())
