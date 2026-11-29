"""The model files the app fetches on first use, and how a fetch is made safe.

Nothing here runs on import. The files come from public Hugging Face repositories,
each pinned to the commit its SHA-256 was checked against, so a model that changes
upstream cannot slip into the app unnoticed. A file takes its final name only after
the hash matches; a download that fails or is cancelled leaves a ``.part`` file, and
the next attempt resumes from it instead of starting over.
"""

from __future__ import annotations

import hashlib
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import httpx

import config

# Tests and offline checks point this at a local server that serves the same paths.
HUB = os.getenv("MODEL_HUB_URL", "https://huggingface.co").rstrip("/")
S3_ROOT = os.getenv("MODEL_S3_URL", "https://f003.backblazeb2.com/file/lazy-to-text-models/lazy-to-text").rstrip("/")
CHUNK = 1 << 20
TIMEOUT = httpx.Timeout(30.0, read=60.0)

# Only one fetch or delete at a time: two writers on the same .part file corrupt it.
lock = threading.Lock()


class ModelError(Exception):
    """A sentence the person can read in the app."""


class Cancelled(ModelError):
    """The person asked to stop. Whatever was fetched stays as a .part file."""


@dataclass(frozen=True)
class ModelFile:
    path: str  # where the app loads it from, relative to the models folder
    repo: str  # repository id (Hugging Face or S3 mirror prefix)
    revision: str  # commit the hash was checked against
    source: str  # file name inside that repository
    size: int
    sha256: str
    hub: str | None = None  # None -> Hugging Face, "s3" -> S3_ROOT


@dataclass(frozen=True)
class ModelSpec:
    id: str
    title: str
    required: bool
    files: tuple[ModelFile, ...]
    group: str | None = None
    onnx_name: str = ""
    quantization: str | None = None
    folder: str = ""
    description: str = ""
    source_label: str = "Hugging Face"
    digits_safe: bool = True

    @property
    def size(self) -> int:
        return sum(file.size for file in self.files)


GIGAAM = ("istupakov/gigaam-v3-onnx", "322c3b29492673eb7d0b434bfa9dfb8653e34d02")
PII = ("lockR/rubert-base-pii-ner-onnx", "ea7610b22808c509c0c8b7c7b0f6639c19684d08")
SEGMENTATION = ("onnx-community/pyannote-segmentation-3.0", "733a93b6473d019a773298e08cefa686894b1854")
EMBEDDING = ("Luigi/campplus-zh-en-onnx", "aa79cf9b8628a46ca362bf9bf7cde226a470a282")

# Sizes and hashes were read from the repositories' metadata and matched against the
# files the app shipped with, byte for byte. The text files carry no LFS hash, so their
# hash is the one of the copy that matched in size.
MODELS: tuple[ModelSpec, ...] = (
    ModelSpec(
        id="stt",
        title="GigaAM v3 e2e RNN-T (int8)",
        required=True,
        group="stt",
        onnx_name="gigaam-v3-e2e-rnnt",
        quantization="int8",
        folder="gigaam",
        description="По умолчанию: быстрая, с пунктуацией и цифрами (152-ФЗ)",
        digits_safe=True,
        files=(
            ModelFile("gigaam/v3_e2e_rnnt_encoder.int8.onnx", *GIGAAM, "v3_e2e_rnnt_encoder.int8.onnx", 224570477, "4e0e076a6076cd110277e529b8ac8f32cd5297f7fbebad5341ae8ddb7d00817b", hub="s3"),
            ModelFile("gigaam/v3_e2e_rnnt_decoder.int8.onnx", *GIGAAM, "v3_e2e_rnnt_decoder.int8.onnx", 1159170, "89014e134865615b91e037157e46e389b1271e6072460efc010ea08e61e23146", hub="s3"),
            ModelFile("gigaam/v3_e2e_rnnt_joint.int8.onnx", *GIGAAM, "v3_e2e_rnnt_joint.int8.onnx", 687791, "ade116563dbf66e503b0994efab6b5861412743e52bf31c39fc3fffa3783d5d1", hub="s3"),
            ModelFile("gigaam/v3_e2e_rnnt_vocab.txt", *GIGAAM, "v3_e2e_rnnt_vocab.txt", 13354, "39abae20e692998290c574e606f11a9edef2902a1995463fcff63d1490cf22b7", hub="s3"),
            ModelFile("gigaam/config.json", *GIGAAM, "config.json", 135, "0641fcf73f4af791c73f05083e38a658ff5dcbee3534a0c61396c10f4b97f0fe", hub="s3"),
        ),
    ),
    ModelSpec(
        id="stt-gigaam-v3-e2e-rnnt-fp32",
        title="GigaAM v3 e2e RNN-T (fp32)",
        required=False,
        group="stt",
        onnx_name="gigaam-v3-e2e-rnnt",
        quantization=None,
        folder="gigaam-fp32",
        description="Полная точность fp32, пунктуация и цифры (152-ФЗ)",
        source_label="S3 (lazy-to-text)",
        digits_safe=True,
        files=(
            ModelFile("gigaam-fp32/v3_e2e_rnnt_encoder.onnx", *GIGAAM, "v3_e2e_rnnt_encoder.onnx", 885084534, "cd60b3764a832e8560ae6d3ad0b10adc1a42ffae412b9476f25620aae4f4a508", hub="s3"),
            ModelFile("gigaam-fp32/v3_e2e_rnnt_decoder.onnx", *GIGAAM, "v3_e2e_rnnt_decoder.onnx", 4599910, "7b0a16d67fd2cb37061decc93c69e364a9ab27afee3c57495d55b1c974cf7231", hub="s3"),
            ModelFile("gigaam-fp32/v3_e2e_rnnt_joint.onnx", *GIGAAM, "v3_e2e_rnnt_joint.onnx", 2712896, "602ff7017a93311aad34df1437c8d7f49911353c13d6eae7a6ee7b041339465c", hub="s3"),
            ModelFile("gigaam-fp32/v3_e2e_rnnt_vocab.txt", *GIGAAM, "v3_e2e_rnnt_vocab.txt", 13354, "39abae20e692998290c574e606f11a9edef2902a1995463fcff63d1490cf22b7", hub="s3"),
            ModelFile("gigaam-fp32/config.json", *GIGAAM, "config.json", 135, "0641fcf73f4af791c73f05083e38a658ff5dcbee3534a0c61396c10f4b97f0fe", hub="s3"),
        ),
    ),
    ModelSpec(
        id="stt-gigaam-v3-e2e-ctc",
        title="GigaAM v3 e2e CTC (fp32)",
        required=False,
        group="stt",
        onnx_name="gigaam-v3-e2e-ctc",
        quantization=None,
        folder="gigaam-ctc",
        description="Быстрый CTC-декодер с пунктуацией и цифрами (152-ФЗ)",
        source_label="S3 (lazy-to-text)",
        digits_safe=True,
        files=(
            ModelFile("gigaam-ctc/v3_e2e_ctc.onnx", *GIGAAM, "v3_e2e_ctc.onnx", 885950079, "377701bd33568f4733feec2db5b2dc12544fd09a5a5dfa69ccf55d161f84027a", hub="s3"),
            ModelFile("gigaam-ctc/v3_e2e_ctc_vocab.txt", *GIGAAM, "v3_e2e_ctc_vocab.txt", 2007, "142de7570b3de5b3035ce111a89c228e80e6085273731d944093ddf24fa539cd", hub="s3"),
            ModelFile("gigaam-ctc/config.json", *GIGAAM, "config.json", 135, "0641fcf73f4af791c73f05083e38a658ff5dcbee3534a0c61396c10f4b97f0fe", hub="s3"),
        ),
    ),
    ModelSpec(
        id="stt-gigaam-multilingual",
        title="GigaAM Multilingual CTC (int8)",
        required=False,
        group="stt",
        onnx_name="gigaam-multilingual-ctc",
        quantization="int8",
        folder="gigaam-multilingual",
        description="Русский и английский в одном потоке, лёгкая (без нормализации цифр)",
        source_label="S3 (lazy-to-text)",
        digits_safe=False,
        files=(
            ModelFile("gigaam-multilingual/multilingual_ctc.int8.onnx", "istupakov/gigaam-multilingual-ctc-onnx", "458860e1983aef670dd9795fb6af603c82767d5d", "multilingual_ctc.int8.onnx", 224762204, "e08e27ae5669b39f0c378fae101bbbb9a80505f74f9b66719c309bf5b894a480", hub="s3"),
            ModelFile("gigaam-multilingual/multilingual_vocab.txt", "istupakov/gigaam-multilingual-ctc-onnx", "458860e1983aef670dd9795fb6af603c82767d5d", "multilingual_vocab.txt", 393, "4d130287892e1099fedfb3f93c4b4cf8a263151158801680b28977d1be4133f4", hub="s3"),
            ModelFile("gigaam-multilingual/config.json", "istupakov/gigaam-multilingual-ctc-onnx", "458860e1983aef670dd9795fb6af603c82767d5d", "config.json", 152, "d82b4672db0e04db93620ce41081115439ab315abf4f6dbf389a1aa1f0336779", hub="s3"),
        ),
    ),
    ModelSpec(
        id="stt-t-one",
        title="T-one CTC (Т-Банк)",
        required=False,
        group="stt",
        onnx_name="t-tech/t-one",
        quantization=None,
        folder="t-one",
        description="Сверхлёгкая русская модель для телефонии и быстрых созвонов",
        source_label="S3 (lazy-to-text)",
        digits_safe=False,
        files=(
            ModelFile("t-one/model.onnx", "t-tech/T-one", "106f3b0b32a9e107eb613312e4ebc61ff3d53926", "model.onnx", 144193371, "707e4a282d5036304a0b8603ad83945840c3075f53c49911ef88c19bcc5a7d52", hub="s3"),
            ModelFile("t-one/config.json", "t-tech/T-one", "106f3b0b32a9e107eb613312e4ebc61ff3d53926", "config.json", 1821, "8a6272e21a05301afac2686f6066554151f9cd85bd0d817297339e8c3dc778a6", hub="s3"),
            ModelFile("t-one/vocab.json", "t-tech/T-one", "106f3b0b32a9e107eb613312e4ebc61ff3d53926", "vocab.json", 415, "9b5c1255eb3d2e2bcd3021fd9edb606fef735c3a3fc9841e56f3014829ea25a6", hub="s3"),
            ModelFile("t-one/added_tokens.json", "t-tech/T-one", "106f3b0b32a9e107eb613312e4ebc61ff3d53926", "added_tokens.json", 45, "6b74b3c64e8300f2e2b9224733e781869a4dc3ac5816dd4f78f088ff9b1859e6", hub="s3"),
            ModelFile("t-one/special_tokens_map.json", "t-tech/T-one", "106f3b0b32a9e107eb613312e4ebc61ff3d53926", "special_tokens_map.json", 96, "e9f51460cefd9c0211c0f0f346682595d02936f05b2ebd409d9fc05c78e481d5", hub="s3"),
            ModelFile("t-one/tokenizer_config.json", "t-tech/T-one", "106f3b0b32a9e107eb613312e4ebc61ff3d53926", "tokenizer_config.json", 1054, "f87696c65fa9dd61b87daac42c85fb5a8caa17c27bdbb19c4c13c44d2b79871c", hub="s3"),
        ),
    ),
    ModelSpec(
        id="stt-parakeet-v3",
        title="Parakeet TDT 0.6B v3",
        required=False,
        group="stt",
        onnx_name="nemo-parakeet-tdt-0.6b-v3",
        quantization=None,
        folder="parakeet-v3",
        description="25 европейских языков, высокая точность для RU + EN",
        source_label="S3 (lazy-to-text)",
        digits_safe=False,
        files=(
            ModelFile("parakeet-v3/encoder-model.onnx.data", "istupakov/parakeet-tdt-0.6b-v3-onnx", "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce", "encoder-model.onnx.data", 2435420160, "9a22d372c51455c34f13405da2520baefb7125bd16981397561423ed32d24f36", hub="s3"),
            ModelFile("parakeet-v3/encoder-model.onnx", "istupakov/parakeet-tdt-0.6b-v3-onnx", "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce", "encoder-model.onnx", 41770866, "98a74b21b4cc0017c1e7030319a4a96f4a9506e50f0708f3a516d02a77c96bb1", hub="s3"),
            ModelFile("parakeet-v3/decoder_joint-model.onnx", "istupakov/parakeet-tdt-0.6b-v3-onnx", "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce", "decoder_joint-model.onnx", 72520893, "e978ddf6688527182c10fde2eb4b83068421648985ef23f7a86be732be8706c1", hub="s3"),
            ModelFile("parakeet-v3/nemo128.onnx", "istupakov/parakeet-tdt-0.6b-v3-onnx", "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce", "nemo128.onnx", 139764, "a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f", hub="s3"),
            ModelFile("parakeet-v3/vocab.txt", "istupakov/parakeet-tdt-0.6b-v3-onnx", "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce", "vocab.txt", 93939, "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d", hub="s3"),
            ModelFile("parakeet-v3/config.json", "istupakov/parakeet-tdt-0.6b-v3-onnx", "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce", "config.json", 97, "666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466", hub="s3"),
        ),
    ),
    ModelSpec(
        id="stt-whisper-turbo-ru",
        title="Whisper Large v3 Turbo RU",
        required=False,
        group="stt",
        onnx_name="onnx-community/whisper-large-v3-turbo-russian-ONNX",
        quantization=None,
        folder="whisper-turbo-ru",
        description="Дообученный на русском Whisper Turbo, для сложной речи",
        source_label="S3 (lazy-to-text)",
        digits_safe=False,
        files=(
            ModelFile("whisper-turbo-ru/onnx/encoder_model.onnx_data", "onnx-community/whisper-large-v3-turbo-russian-ONNX", "eb0f8fca31076c927cb4ca93a10c8f9150d411eb", "onnx/encoder_model.onnx_data", 2547875840, "bb5691e37d7c1413fccfbc53647e5dd32074c7e8bd8ed9e9e8d1f9d2213ef3f9", hub="s3"),
            ModelFile("whisper-turbo-ru/onnx/decoder_model_merged.onnx", "onnx-community/whisper-large-v3-turbo-russian-ONNX", "eb0f8fca31076c927cb4ca93a10c8f9150d411eb", "onnx/decoder_model_merged.onnx", 953430464, "cbc4351c358efd9743ba7752abbf2b0ab3a78663547a3cb1795c54aab1727a0a", hub="s3"),
            ModelFile("whisper-turbo-ru/onnx/encoder_model.onnx", "onnx-community/whisper-large-v3-turbo-russian-ONNX", "eb0f8fca31076c927cb4ca93a10c8f9150d411eb", "onnx/encoder_model.onnx", 415448, "5abd8e8d8b2860b2f9c469d62fb64929b259355741ef98aa32f6df015514bd82", hub="s3"),
            ModelFile("whisper-turbo-ru/vocab.json", "onnx-community/whisper-large-v3-turbo-russian-ONNX", "eb0f8fca31076c927cb4ca93a10c8f9150d411eb", "vocab.json", 835528, "6788c80b082e9b0d1393147d3a3e62ba19285ac0c82ace8e5ef00f37ead58971", hub="s3"),
            ModelFile("whisper-turbo-ru/added_tokens.json", "onnx-community/whisper-large-v3-turbo-russian-ONNX", "eb0f8fca31076c927cb4ca93a10c8f9150d411eb", "added_tokens.json", 34648, "3c51f66c4c21f9e126970078f11ae77a78c74aee8df606ee9daba86e467108e0", hub="s3"),
            ModelFile("whisper-turbo-ru/config.json", "onnx-community/whisper-large-v3-turbo-russian-ONNX", "eb0f8fca31076c927cb4ca93a10c8f9150d411eb", "config.json", 1193, "252b1df30fbe305ce2f5342436feecae0f338da7c11075ce733b1f0374f6a147", hub="s3"),
        ),
    ),
    ModelSpec(
        id="pii",
        title="Поиск персональных данных (ruBERT)",
        required=True,
        files=(
            ModelFile("rubert-pii/model.optimized.fp16.onnx", *PII, "model.optimized.fp16.onnx", 355541615, "039aba6be0c64f50f37c64ddc6c6d4e2fd91cbdcf5c9291056ec6bc96c70a501", hub="s3"),
            ModelFile("rubert-pii/config.json", *PII, "config.json", 2831, "f4eeba88d1503a56d629195c9307d42c1acf4ce53ab88fdaecfc754fd0745cf9", hub="s3"),
            ModelFile("rubert-pii/tokenizer.json", *PII, "tokenizer.json", 3714701, "f61eee9d0dc18f14c195321a37eadf9e5aeb3a323bc278dec689adeb89dec1b9", hub="s3"),
            ModelFile("rubert-pii/tokenizer_config.json", *PII, "tokenizer_config.json", 322, "ffe381e31042ba94cb077bf7d5b9cee944dbd0c2a85079b095bea7e5a5a6058b", hub="s3"),
        ),
    ),
    ModelSpec(
        id="diarization",
        title="Разделение по говорящим",
        required=True,
        files=(
            ModelFile("diarization/segmentation/model.onnx", *SEGMENTATION, "onnx/model.onnx", 5986908, "057ee564753071c0b09b5b611648b50ac188d50846bff5f01e9f7bbf1591ea25", hub="s3"),
            ModelFile("diarization/segmentation/config.json", *SEGMENTATION, "config.json", 408, "5a4c6bb4f49f1b47c9bd398aac78b8cd4a9f30a0ff91b5c2dc68d05e13e160cf", hub="s3"),
            ModelFile("diarization/embedding.onnx", *EMBEDDING, "campplus_zh_en_fp32.onnx", 28281164, "aa3cfc16963a10586a9393f5035d6d6b57e98d358b347f80c2a30bf4f00ceba2", hub="s3"),
        ),
    ),
)


def root() -> Path:
    return Path(config.MODELS_DIR)


def required_ids() -> list[str]:
    return [spec.id for spec in MODELS if spec.required]


def _complete(base: Path, file: ModelFile) -> bool:
    # Size only, not the hash: hashing 600 MB on every status check would make the
    # first screen wait. The hash is checked once, when the file is fetched.
    target = base / file.path
    return target.is_file() and target.stat().st_size == file.size


def is_ready(items: list[dict]) -> bool:
    """True when at least one STT model and all non-STT required models are installed."""
    stt_ok = any(item.get("group") == "stt" and item["installed"] for item in items)
    if not stt_ok and not any(item.get("group") == "stt" for item in items):
        stt_ok = True
    others_ok = all(item["installed"] for item in items if item["required"] and item.get("group") != "stt")
    return stt_ok and others_ok


def stt_load_params(model_id: str, base: Path | None = None) -> tuple[str, Path, str | None]:
    """Return (onnx_asr_name, model_dir, quantization) for the selected STT catalog entry."""
    base = base or root()
    spec = next((s for s in MODELS if s.id == model_id and s.group == "stt"), None)
    if spec is None:
        spec = next((s for s in MODELS if s.id == "stt"), None)
    if spec is None or not spec.onnx_name:
        return ("gigaam-v3-e2e-rnnt", config.GIGAAM_DIR, "int8")
    folder = base / (spec.folder or "gigaam")
    return (spec.onnx_name, folder, spec.quantization)


def status(base: Path | None = None) -> list[dict]:
    base = base or root()
    items = []
    for spec in MODELS:
        present = [file for file in spec.files if _complete(base, file)]
        # Bytes of an interrupted download count as done for the person deciding what to
        # fetch next: a resume only transfers the rest, so the figure must say so.
        partial_bytes = sum(
            (base / f"{file.path}.part").stat().st_size
            for file in spec.files
            if not _complete(base, file) and (base / f"{file.path}.part").is_file()
        )
        items.append(
            {
                "id": spec.id,
                "title": spec.title,
                "required": spec.required,
                "group": spec.group,
                "description": spec.description,
                "source_label": spec.source_label,
                "digits_safe": spec.digits_safe,
                "installed": len(present) == len(spec.files),
                "size": spec.size,
                "missing": spec.size - sum(file.size for file in present),
                "partial_bytes": partial_bytes,
            }
        )
    return items


def download(ids: list[str], cancel: threading.Event, base: Path | None = None) -> Iterator[dict]:
    """Fetch the missing files of the chosen models, yielding progress as it goes."""
    base = base or root()
    chosen = [spec for spec in MODELS if spec.id in ids]
    pending = [(spec, file) for spec in chosen for file in spec.files if not _complete(base, file)]
    total = sum(file.size for _, file in pending)
    done = 0
    for spec, file in pending:
        if cancel.is_set():
            raise Cancelled("Загрузка остановлена.")
        before = done
        for offset in _fetch(file, base, cancel):
            yield {
                "model": spec.id,
                "file": file.path,
                "file_done": offset,
                "file_size": file.size,
                "done": before + offset,
                "total": total,
            }
        done = before + file.size


def _fetch(file: ModelFile, base: Path, cancel: threading.Event) -> Iterator[int]:
    target = base / file.path
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    offset = part.stat().st_size if part.is_file() else 0
    if offset > file.size:
        part.unlink()
        offset = 0

    # The bytes already on disk count toward the hash, so a resumed file is checked
    # the same way as one fetched in a single go.
    digest = hashlib.sha256()
    if offset:
        with part.open("rb") as existing:
            for block in iter(lambda: existing.read(CHUNK), b""):
                digest.update(block)

    url = (
        f"{S3_ROOT}/{file.repo}/{file.source}"
        if file.hub == "s3"
        else f"{HUB}/{file.repo}/resolve/{file.revision}/{file.source}"
    )
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    try:
        with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=TIMEOUT) as response:
            if offset and response.status_code == 200:
                # The server ignored the Range header and sent the whole file. Start over.
                offset = 0
                digest = hashlib.sha256()
                part.unlink(missing_ok=True)
            elif response.status_code not in (200, 206):
                raise ModelError(f"Сервер моделей ответил {response.status_code}. Попробуйте позже.")
            with part.open("ab" if offset else "wb") as out:
                for block in response.iter_bytes(CHUNK):
                    if cancel.is_set():
                        raise Cancelled("Загрузка остановлена.")
                    out.write(block)
                    digest.update(block)
                    offset += len(block)
                    yield offset
    except httpx.HTTPError as error:
        raise ModelError("Нет связи с сервером моделей. Проверьте подключение и попробуйте снова.") from error

    if offset != file.size or digest.hexdigest() != file.sha256:
        part.unlink(missing_ok=True)
        raise ModelError(f"Файл {file.path} не прошёл проверку. Загрузка начнётся заново.")
    os.replace(part, target)


def delete(model_id: str, base: Path | None = None) -> int:
    """Remove a model's files and partial downloads. Returns the bytes freed."""
    base = base or root()
    spec = next((spec for spec in MODELS if spec.id == model_id), None)
    if spec is None:
        raise ModelError(f"Неизвестная модель: {model_id}")
    freed = 0
    for file in spec.files:
        for candidate in (base / file.path, base / f"{file.path}.part"):
            if candidate.is_file():
                freed += candidate.stat().st_size
                candidate.unlink()
    return freed

