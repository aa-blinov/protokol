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
        id='stt-canary-1b-v2',
        title='Canary 1B v2',
        required=False,
        group="stt",
        onnx_name='nemo-canary-1b-v2',
        quantization=None,
        folder='canary-1b-v2',
        description='Мультиязычная модель NVIDIA (EN, RU и др.)',
        digits_safe=False,
        files=(
            ModelFile("canary-1b-v2/config.json", 'istupakov/canary-1b-v2-onnx', '5ebc1520cef7b6b318b3526ad17adbfe00bc1bfc', 'config.json', 68, 'f90ace8e35326dcd47c7330b230644fa0835083ed1e89e2f59aa08ba10d74f54', hub="s3"),
            ModelFile("canary-1b-v2/decoder-model.int8.onnx", 'istupakov/canary-1b-v2-onnx', '5ebc1520cef7b6b318b3526ad17adbfe00bc1bfc', 'decoder-model.int8.onnx', 170040374, '52d83aa7aad41fbbe4f9dfcd341d784735a6eb4c6eb0d3290fc27a0d8ac39abf', hub="s3"),
            ModelFile("canary-1b-v2/encoder-model.int8.onnx", 'istupakov/canary-1b-v2-onnx', '5ebc1520cef7b6b318b3526ad17adbfe00bc1bfc', 'encoder-model.int8.onnx', 859078138, '6d96e9945898e5ace48f4efecd459ca1df81859730be27b8af6b197639403ee1', hub="s3"),
            ModelFile("canary-1b-v2/encoder-model.onnx.data", 'istupakov/canary-1b-v2-onnx', '5ebc1520cef7b6b318b3526ad17adbfe00bc1bfc', 'encoder-model.onnx.data', 3284660224, 'a1711a0b88dc1bda0ff94178f2f8c66b1450990599856982ddc8cc6e155384ec', hub="s3"),
            ModelFile("canary-1b-v2/vocab.txt", 'istupakov/canary-1b-v2-onnx', '5ebc1520cef7b6b318b3526ad17adbfe00bc1bfc', 'vocab.txt', 208022, '2c9efe6104fd29522ea27ce0e3aef5d37c690af4e5a4232e643e23ca403ffea3', hub="s3"),
            ModelFile("canary-1b-v2/decoder-model.onnx", 'istupakov/canary-1b-v2-onnx', '5ebc1520cef7b6b318b3526ad17adbfe00bc1bfc', 'decoder-model.onnx', 676284211, '962dc77709f31c1ed8a55a7518ff4bed7316a87c442e7c79aa3573c4bbc39a72', hub="s3"),
            ModelFile("canary-1b-v2/encoder-model.onnx", 'istupakov/canary-1b-v2-onnx', '5ebc1520cef7b6b318b3526ad17adbfe00bc1bfc', 'encoder-model.onnx', 4762393, 'c8352f7adf033ad4dfcdc42e665eaacb1ee93e1acf6b168e4f1dfc57c26b0195', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-fastconformer-ru',
        title='FastConformer RU RNN-T (int8)',
        required=False,
        group="stt",
        onnx_name='nemo-fastconformer-ru-rnnt',
        quantization='int8',
        folder='fastconformer-ru',
        description='Русская модель с пунктуацией и капитализацией',
        digits_safe=False,
        files=(
            ModelFile("fastconformer-ru/config.json", 'istupakov/stt_ru_fastconformer_hybrid_large_pc_onnx', 'fb6753736c56de3259d78a26a488548c84b9dccb', 'config.json', 123, '942e3177b87f039c172fda0214ae0f6c262589b29cdc6b70c89d8e83ef96ebad', hub="s3"),
            ModelFile("fastconformer-ru/model.int8.onnx", 'istupakov/stt_ru_fastconformer_hybrid_large_pc_onnx', 'fb6753736c56de3259d78a26a488548c84b9dccb', 'model.int8.onnx', 131562193, 'fcf5e202e9a95a895f89033506082f5bcc1e529c9f4f596fcd6673ca0b97e509', hub="s3"),
            ModelFile("fastconformer-ru/vocab.txt", 'istupakov/stt_ru_fastconformer_hybrid_large_pc_onnx', 'fb6753736c56de3259d78a26a488548c84b9dccb', 'vocab.txt', 14791, '17a75016774e067fab164a0e831e32df749a65f7cec03470e78bbe410e84f0e1', hub="s3"),
            ModelFile("fastconformer-ru/decoder_joint-model.int8.onnx", 'istupakov/stt_ru_fastconformer_hybrid_large_pc_onnx', 'fb6753736c56de3259d78a26a488548c84b9dccb', 'decoder_joint-model.int8.onnx', 5364682, 'b77c14835472aa9fbedbf92800fb08b4a192d39f9fb7fcd954ebd024016b8ee3', hub="s3"),
            ModelFile("fastconformer-ru/encoder-model.int8.onnx", 'istupakov/stt_ru_fastconformer_hybrid_large_pc_onnx', 'fb6753736c56de3259d78a26a488548c84b9dccb', 'encoder-model.int8.onnx', 131023030, '034b19ba602354ae8405d4a34e80158d7ae702d34cb7737a1c3b563bd36bb576', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-gigaam-multilingual-large',
        title='GigaAM Multilingual Large CTC (int8)',
        required=False,
        group="stt",
        onnx_name='gigaam-multilingual-large-ctc',
        quantization='int8',
        folder='gigaam-multilingual-large',
        description='Большая мультиязычная GigaAM',
        digits_safe=False,
        files=(
            ModelFile("gigaam-multilingual-large/config.json", 'istupakov/gigaam-multilingual-large-ctc-onnx', '07665ab5e54371dd1ac7b8b10f06478003723573', 'config.json', 152, 'd82b4672db0e04db93620ce41081115439ab315abf4f6dbf389a1aa1f0336779', hub="s3"),
            ModelFile("gigaam-multilingual-large/multilingual_large_ctc.int8.onnx", 'istupakov/gigaam-multilingual-large-ctc-onnx', '07665ab5e54371dd1ac7b8b10f06478003723573', 'multilingual_large_ctc.int8.onnx', 591644782, 'b2ad9c38fc04197ba758105d33f7404fd13d977958722e0f49e3f3e22521f1c6', hub="s3"),
            ModelFile("gigaam-multilingual-large/multilingual_large_ctc.onnx.data", 'istupakov/gigaam-multilingual-large-ctc-onnx', '07665ab5e54371dd1ac7b8b10f06478003723573', 'multilingual_large_ctc.onnx.data', 2343837696, '5a7bf60fd3883a707dda19862b58a9a30777bde3e439ff76b49580da1f18b1f1', hub="s3"),
            ModelFile("gigaam-multilingual-large/multilingual_large_ctc.yaml", 'istupakov/gigaam-multilingual-large-ctc-onnx', '07665ab5e54371dd1ac7b8b10f06478003723573', 'multilingual_large_ctc.yaml', 1180, 'a76e9370be21c0e416d627b59262ae567cbcdd21e58458f58498ea42ce0685a0', hub="s3"),
            ModelFile("gigaam-multilingual-large/multilingual_vocab.txt", 'istupakov/gigaam-multilingual-large-ctc-onnx', '07665ab5e54371dd1ac7b8b10f06478003723573', 'multilingual_vocab.txt', 393, '4d130287892e1099fedfb3f93c4b4cf8a263151158801680b28977d1be4133f4', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-gigaam-v2-ctc',
        title='GigaAM v2 CTC (fp32)',
        required=False,
        group="stt",
        onnx_name='gigaam-v2-ctc',
        quantization=None,
        folder='gigaam-v2-ctc',
        description='Классическая русская модель GigaAM v2',
        digits_safe=False,
        files=(
            ModelFile("gigaam-v2-ctc/config.json", 'istupakov/gigaam-v2-onnx', '272ca4baa32450a3edad2b775e4421ad8d7c6590', 'config.json', 114, 'bb744ce5d179569025ffe1e72d0799cc9746c5779bbfb6768e72550203818a91', hub="s3"),
            ModelFile("gigaam-v2-ctc/v2_ctc.onnx", 'istupakov/gigaam-v2-onnx', '272ca4baa32450a3edad2b775e4421ad8d7c6590', 'v2_ctc.onnx', 932644959, 'd5a0d1b5b6ea9c8b86f194682d48b19304324cb73380b28424bc6370250dd146', hub="s3"),
            ModelFile("gigaam-v2-ctc/v2_vocab.txt", 'istupakov/gigaam-v2-onnx', '272ca4baa32450a3edad2b775e4421ad8d7c6590', 'v2_vocab.txt', 198, 'a9143c30844d3c0bee3e9e927e4084774eb1b9eeaafc473b2c4521e4911a7c07', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-orukeet',
        title='Orukeet TDT (int8)',
        required=False,
        group="stt",
        onnx_name='nemo-conformer-tdt',
        quantization='int8',
        folder='orukeet',
        description='Облегчённый форк Parakeet TDT (RU + EN)',
        digits_safe=False,
        files=(
            ModelFile("orukeet/config.json", 'oruk/orukeet', 'e16be4db62032ac445bd3a20b1a360eeb69f21e5', 'config.json', 97, '666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466', hub="s3"),
            ModelFile("orukeet/encoder-model.int8.onnx", 'oruk/orukeet', 'e16be4db62032ac445bd3a20b1a360eeb69f21e5', 'encoder-model.int8.onnx', 653182378, '7b55f2a504a20a8e462899f5befd45f4a1784948d76ed0127902d9cf39405487', hub="s3"),
            ModelFile("orukeet/decoder_joint-model.int8.onnx", 'oruk/orukeet', 'e16be4db62032ac445bd3a20b1a360eeb69f21e5', 'decoder_joint-model.int8.onnx', 18202844, '95d3b1f53f9aadc5ef58e63664a3681a2184ee228b5010e1ef975a1c4ea8318a', hub="s3"),
            ModelFile("orukeet/vocab.txt", 'oruk/orukeet', 'e16be4db62032ac445bd3a20b1a360eeb69f21e5', 'vocab.txt', 93939, 'd58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d', hub="s3"),
            ModelFile("orukeet/NOTICE.md", 'oruk/orukeet', 'e16be4db62032ac445bd3a20b1a360eeb69f21e5', 'NOTICE.md', 5636, '0a04b1a496cc7af09fbacd03425d49cae64d741bbe6e45d6adca3e550960e1e3', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-parakeet-ctc-0.6b',
        title='Parakeet CTC 0.6B (int8)',
        required=False,
        group="stt",
        onnx_name='nemo-parakeet-ctc-0.6b',
        quantization='int8',
        folder='parakeet-ctc-0.6b',
        description='Английская CTC-модель NVIDIA',
        digits_safe=False,
        files=(
            ModelFile("parakeet-ctc-0.6b/config.json", 'istupakov/parakeet-ctc-0.6b-onnx', '658f956396c5a6e41f23ed50838bdb7d1d1b6056', 'config.json', 96, 'e807f8692efbb65fec1e6356c55e58e9ce023d67f49b0dc36608b1d9d4b59480', hub="s3"),
            ModelFile("parakeet-ctc-0.6b/model.int8.onnx", 'istupakov/parakeet-ctc-0.6b-onnx', '658f956396c5a6e41f23ed50838bdb7d1d1b6056', 'model.int8.onnx', 653436437, '3cfe22e14a7adf70b7b4ab33109a6fad4d7ca61821ca1f37168dc9b3d04b963b', hub="s3"),
            ModelFile("parakeet-ctc-0.6b/model.onnx.data", 'istupakov/parakeet-ctc-0.6b-onnx', '658f956396c5a6e41f23ed50838bdb7d1d1b6056', 'model.onnx.data', 2435002372, 'e1951d4e0bdcde6e3059b8796140d98d73b3b9c7bee1adbc60505ceb09b9473f', hub="s3"),
            ModelFile("parakeet-ctc-0.6b/vocab.txt", 'istupakov/parakeet-ctc-0.6b-onnx', '658f956396c5a6e41f23ed50838bdb7d1d1b6056', 'vocab.txt', 10374, 'ed16e1a4e3a3aa379138c0b1888e5d49f993c9d512b2be4d46e90a87afd54921', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-parakeet-rnnt-0.6b',
        title='Parakeet RNN-T 0.6B (int8)',
        required=False,
        group="stt",
        onnx_name='nemo-parakeet-rnnt-0.6b',
        quantization='int8',
        folder='parakeet-rnnt-0.6b',
        description='Английская RNN-T модель NVIDIA',
        digits_safe=False,
        files=(
            ModelFile("parakeet-rnnt-0.6b/config.json", 'istupakov/parakeet-rnnt-0.6b-onnx', 'e973d3a8e721a5a677b92a2b1b70d2d480e72e76', 'config.json', 128, 'd7898a0cc87ef0bf5f5c702d9c53ca6a049d6734e45023283ac4e0d7408ea93f', hub="s3"),
            ModelFile("parakeet-rnnt-0.6b/decoder_joint-model.int8.onnx", 'istupakov/parakeet-rnnt-0.6b-onnx', 'e973d3a8e721a5a677b92a2b1b70d2d480e72e76', 'decoder_joint-model.int8.onnx', 8995067, 'c9afae5c1d5babb8fbedaf241c45a6b647fdf90f60b357a123d9910151cb58fc', hub="s3"),
            ModelFile("parakeet-rnnt-0.6b/encoder-model.int8.onnx", 'istupakov/parakeet-rnnt-0.6b-onnx', 'e973d3a8e721a5a677b92a2b1b70d2d480e72e76', 'encoder-model.int8.onnx', 652369378, '6032b95cd3cf0e7520368db958fcd4aecba251fbb43fd31c44c1383affdcc87a', hub="s3"),
            ModelFile("parakeet-rnnt-0.6b/encoder-model.onnx.data", 'istupakov/parakeet-rnnt-0.6b-onnx', 'e973d3a8e721a5a677b92a2b1b70d2d480e72e76', 'encoder-model.onnx.data', 2430799872, '795d97b8babec41681d1dce4cc39fce06e6472f1dbcfeb6c9f7d10ef5f647206', hub="s3"),
            ModelFile("parakeet-rnnt-0.6b/vocab.txt", 'istupakov/parakeet-rnnt-0.6b-onnx', 'e973d3a8e721a5a677b92a2b1b70d2d480e72e76', 'vocab.txt', 10374, 'ed16e1a4e3a3aa379138c0b1888e5d49f993c9d512b2be4d46e90a87afd54921', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-parakeet-v2',
        title='Parakeet TDT 0.6B v2',
        required=False,
        group="stt",
        onnx_name='nemo-parakeet-tdt-0.6b-v2',
        quantization=None,
        folder='parakeet-tdt-v2',
        description='Английская TDT-модель NVIDIA v2',
        digits_safe=False,
        files=(
            ModelFile("parakeet-tdt-v2/config.json", 'istupakov/parakeet-tdt-0.6b-v2-onnx', '0bbb45a3365852604aef28b538a8f066f4ccaa85', 'config.json', 97, '666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466', hub="s3"),
            ModelFile("parakeet-tdt-v2/decoder_joint-model.onnx", 'istupakov/parakeet-tdt-0.6b-v2-onnx', '0bbb45a3365852604aef28b538a8f066f4ccaa85', 'decoder_joint-model.onnx', 35792059, 'cbb52a07bd70ab5b67f8439d4b3cd8704b18467b4430bcacb5adabe154b8d191', hub="s3"),
            ModelFile("parakeet-tdt-v2/encoder-model.onnx", 'istupakov/parakeet-tdt-0.6b-v2-onnx', '0bbb45a3365852604aef28b538a8f066f4ccaa85', 'encoder-model.onnx', 41770866, '3987bcd28175d829d12888a996a84e8f62a0e374d9ffd640662c1515adc679d3', hub="s3"),
            ModelFile("parakeet-tdt-v2/encoder-model.onnx.data", 'istupakov/parakeet-tdt-0.6b-v2-onnx', '0bbb45a3365852604aef28b538a8f066f4ccaa85', 'encoder-model.onnx.data', 2435420160, '4dab7362d4874d85965045b1e41b2d61dd2cc0fb25671a7f6b3dc47bf120cc41', hub="s3"),
            ModelFile("parakeet-tdt-v2/nemo128.onnx", 'istupakov/parakeet-tdt-0.6b-v2-onnx', '0bbb45a3365852604aef28b538a8f066f4ccaa85', 'nemo128.onnx', 139764, 'a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f', hub="s3"),
            ModelFile("parakeet-tdt-v2/vocab.txt", 'istupakov/parakeet-tdt-0.6b-v2-onnx', '0bbb45a3365852604aef28b538a8f066f4ccaa85', 'vocab.txt', 9384, 'ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-vosk-ru',
        title='Vosk RU (int8)',
        required=False,
        group="stt",
        onnx_name='alphacep/vosk-model-ru',
        quantization='int8',
        folder='vosk-ru',
        description='Компактная офлайн-модель для русского языка',
        digits_safe=False,
        files=(
            ModelFile("vosk-ru/am-onnx/decoder.int8.onnx", 'alphacep/vosk-model-ru', 'df6a54a4d8e5d43e82675e4f5dba2d507731a0d1', 'am-onnx/decoder.int8.onnx', 1326290, 'd6cb1c78563388bcb7c8a654a768ac2a8518c22542c5b13999b46a08c2557c81', hub="s3"),
            ModelFile("vosk-ru/am-onnx/encoder.int8.onnx", 'alphacep/vosk-model-ru', 'df6a54a4d8e5d43e82675e4f5dba2d507731a0d1', 'am-onnx/encoder.int8.onnx', 70876638, 'eb6c12fbad810d5bc3e427802e604604c69b5943a91feebc43424dd09d9ec407', hub="s3"),
            ModelFile("vosk-ru/am-onnx/joiner.int8.onnx", 'alphacep/vosk-model-ru', 'df6a54a4d8e5d43e82675e4f5dba2d507731a0d1', 'am-onnx/joiner.int8.onnx', 259417, '93f2e1d12b78d53e7802f1606488c14bb3d764b15fadf5ef6c022f6ba1fa40f7', hub="s3"),
            ModelFile("vosk-ru/lang/bpe.model", 'alphacep/vosk-model-ru', 'df6a54a4d8e5d43e82675e4f5dba2d507731a0d1', 'lang/bpe.model', 246184, 'c7a756aeb3550417d6b2ed3efde9a7aa3eea54787d4eac011e9cce6090c9c64a', hub="s3"),
            ModelFile("vosk-ru/lang/tokens.txt", 'alphacep/vosk-model-ru', 'df6a54a4d8e5d43e82675e4f5dba2d507731a0d1', 'lang/tokens.txt', 6388, '93bbbc0bae6b78c0bbb743d4aa9fded3bb5ff3aac5f0200e3a769a5a05e0fdf6', hub="s3"),
            ModelFile("vosk-ru/lang/unigram_500.vocab", 'alphacep/vosk-model-ru', 'df6a54a4d8e5d43e82675e4f5dba2d507731a0d1', 'lang/unigram_500.vocab', 8891, 'b159479dd209823a82698ea4092b2627272d96fbe616b91409ed02bc6cfb8df4', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-vosk-small-ru',
        title='Vosk Small RU (int8)',
        required=False,
        group="stt",
        onnx_name='alphacep/vosk-model-small-ru',
        quantization='int8',
        folder='vosk-small-ru',
        description='Ультралёгкая русская модель (25 МБ)',
        digits_safe=False,
        files=(
            ModelFile("vosk-small-ru/am/decoder.int8.onnx", 'alphacep/vosk-model-small-ru', '4d68c4017bcfa44e2a79581f7933339e916a35da', 'am/decoder.int8.onnx', 1307950, '435752764fb93c3e3e8d2537b9d008700114c7e126461e7808de30ef4aed4696', hub="s3"),
            ModelFile("vosk-small-ru/am/encoder.int8.onnx", 'alphacep/vosk-model-small-ru', '4d68c4017bcfa44e2a79581f7933339e916a35da', 'am/encoder.int8.onnx', 25090964, '75653125bf3621d86a2b140ffd84a1c3b7610fc8cd49f2b6d70cf5786be0d085', hub="s3"),
            ModelFile("vosk-small-ru/am/joiner.int8.onnx", 'alphacep/vosk-model-small-ru', '4d68c4017bcfa44e2a79581f7933339e916a35da', 'am/joiner.int8.onnx', 259572, 'a93e0afc2c82e94d366157b4a8b5f4cba6973ddea8f36ac94010b430be7823f1', hub="s3"),
            ModelFile("vosk-small-ru/lang/bpe.model", 'alphacep/vosk-model-small-ru', '4d68c4017bcfa44e2a79581f7933339e916a35da', 'lang/bpe.model', 246184, 'c7a756aeb3550417d6b2ed3efde9a7aa3eea54787d4eac011e9cce6090c9c64a', hub="s3"),
            ModelFile("vosk-small-ru/lang/tokens.txt", 'alphacep/vosk-model-small-ru', '4d68c4017bcfa44e2a79581f7933339e916a35da', 'lang/tokens.txt', 6388, '93bbbc0bae6b78c0bbb743d4aa9fded3bb5ff3aac5f0200e3a769a5a05e0fdf6', hub="s3"),
            ModelFile("vosk-small-ru/lang/unigram_500.vocab", 'alphacep/vosk-model-small-ru', '4d68c4017bcfa44e2a79581f7933339e916a35da', 'lang/unigram_500.vocab', 8891, 'b159479dd209823a82698ea4092b2627272d96fbe616b91409ed02bc6cfb8df4', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-whisper-base',
        title='Whisper Base (int8)',
        required=False,
        group="stt",
        onnx_name='whisper-base-ort',
        quantization='int8',
        folder='whisper-base',
        description='Быстрый мультиязычный Whisper Base',
        digits_safe=False,
        files=(
            ModelFile("whisper-base/added_tokens.json", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'added_tokens.json', 34604, '9715fd2243b6f06a5858b5e32950d2853f73dd5bc201aafcf76f5082a2d8acd1', hub="s3"),
            ModelFile("whisper-base/config.json", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'config.json', 60, 'de30e642a4a23e8f710b94a85268e91d755ed23ebefeb094e638201ab25a4cc3', hub="s3"),
            ModelFile("whisper-base/merges.txt", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'merges.txt', 493869, '2df2990a395e35e8dfbc7511e08c12d56018d8d04691e0133e5d63b21e154dc6', hub="s3"),
            ModelFile("whisper-base/normalizer.json", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'normalizer.json', 52666, 'bf1c507dc8724ca9cf9903640dacfb69dae2f00edee4f21ceba106a7392f26dd', hub="s3"),
            ModelFile("whisper-base/special_tokens_map.json", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'special_tokens_map.json', 2194, 'e67ae3a0aaa99abcd9f187138e12db1f65c16a14761c50ef10eef2c174a7a691', hub="s3"),
            ModelFile("whisper-base/tokenizer_config.json", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'tokenizer_config.json', 282713, '21a4fc0483c14b87f4e0bbc177a9a357479bfa7c95aaf21ad53d71e9c5afafb9', hub="s3"),
            ModelFile("whisper-base/vocab.json", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'vocab.json', 1036584, '50d6a919f0a0601d56a04eb583c780d18553aa388254ba3158eb6a00f13e2c1a', hub="s3"),
            ModelFile("whisper-base/whisper-base_beamsearch.int8.onnx", 'istupakov/whisper-base-onnx', '998334d3bfe2deba3c8e6821f05388dbf2b706d2', 'whisper-base_beamsearch.int8.onnx', 107166530, '537719570b1b859d5d805283f509bce621d8ebbba8189609d8fb12064a68530c', hub="s3"),
        ),
    ),
    ModelSpec(
        id='stt-whisper-turbo',
        title='Whisper Large v3 Turbo',
        required=False,
        group="stt",
        onnx_name='onnx-community/whisper-large-v3-turbo',
        quantization=None,
        folder='whisper-turbo',
        description='Мультиязычный Whisper Large v3 Turbo',
        digits_safe=False,
        files=(
            ModelFile("whisper-turbo/onnx/encoder_model.onnx", 'onnx-community/whisper-large-v3-turbo', '360ebcde2559d60bb474678be3c1de9ef347d01a', 'onnx/encoder_model.onnx', 439254, '67241dccb6b4023e3e56b87e89a44077577f84c4f6fe3f629e3447dd27eabb59', hub="s3"),
            ModelFile("whisper-turbo/onnx/encoder_model.onnx_data", 'onnx-community/whisper-large-v3-turbo', '360ebcde2559d60bb474678be3c1de9ef347d01a', 'onnx/encoder_model.onnx_data', 2547875840, 'c87f74d17ea85478cd563a614215868eff35a8a7ec4ff692d1edd49413f56f86', hub="s3"),
            ModelFile("whisper-turbo/added_tokens.json", 'onnx-community/whisper-large-v3-turbo', '360ebcde2559d60bb474678be3c1de9ef347d01a', 'added_tokens.json', 34648, '3c51f66c4c21f9e126970078f11ae77a78c74aee8df606ee9daba86e467108e0', hub="s3"),
            ModelFile("whisper-turbo/config.json", 'onnx-community/whisper-large-v3-turbo', '360ebcde2559d60bb474678be3c1de9ef347d01a', 'config.json', 1332, '35cd83669f75bc2867f3b3a4461850392d5e308cd6ea951c3700539883c28df1', hub="s3"),
            ModelFile("whisper-turbo/onnx/decoder_model_merged.onnx", 'onnx-community/whisper-large-v3-turbo', '360ebcde2559d60bb474678be3c1de9ef347d01a', 'onnx/decoder_model_merged.onnx', 688031263, '7f4f078c567a125f91f1fa907a340c82acb74bbb870f6c69068902dbd0984060', hub="s3"),
            ModelFile("whisper-turbo/vocab.json", 'onnx-community/whisper-large-v3-turbo', '360ebcde2559d60bb474678be3c1de9ef347d01a', 'vocab.json', 1036558, 'e2aa043ef015641d363d8288e7c241c85e36a5c761fb303598e0710233344387', hub="s3"),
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
    stt_items = sorted((item for item in items if item["group"] == "stt"), key=lambda item: item["title"].lower())
    other_items = [item for item in items if item["group"] != "stt"]
    return [*stt_items, *other_items]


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

