"""The two Chinese character-timing models: where they live and how they are fetched.

Each is downloaded as its weights files only, pinned to a revision, when its language is first
picked, never while a song is processing (a pipeline job only waits for a download already
running). Mandarin is the character-CTC model the probe called H, Cantonese the one it called
Hal (``chinese_karaoke``'s plans/chinese-character-timing.md).
"""

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from pikaraoke.pipeline.config import MODELS_DIR

logger = logging.getLogger(__name__)

# What a download of a language is doing; ``ready`` and ``missing`` are read off the disk.
READY = "ready"
MISSING = "missing"
DOWNLOADING = "downloading"
FAILED = "failed"

# Small files every model needs next to its weights. The repositories also hold a Flax copy
# and, for Cantonese, an optimizer state (2.1 GB); none of that is fetched.
SMALL_FILES = ("config.json", "preprocessor_config.json", "special_tokens_map.json", "vocab.json")


@dataclass(frozen=True)
class ChineseModel:
    language: str
    label: str  # what the user sees
    repo: str
    revision: str
    weights: str  # the weights file's name in the repository
    weights_bytes: int  # its exact size: a partial download is not ready
    frame_s: float  # seconds of audio per output frame
    folder: str  # under ``models/zh-align/``


MODELS: dict[str, ChineseModel] = {
    "zh": ChineseModel(
        language="zh",
        label="Mandarin",
        repo="jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn",
        revision="99ccb2737be22b8bb50dcfcc39ad4d567fb90cfd",
        weights="pytorch_model.bin",
        weights_bytes=1276296151,
        frame_s=0.02,
        folder="mandarin",
    ),
    "yue": ChineseModel(
        language="yue",
        label="Cantonese",
        repo="alvanlii/wav2vec2-BERT-cantonese",
        revision="5644c5d64120b3110af5b4f761d3ffa5c02dd1f0",
        weights="model.safetensors",
        weights_bytes=2433880476,
        frame_s=0.04,
        folder="cantonese",
    ),
}

_lock = threading.Lock()
_pending: dict[
    str, str | None
] = {}  # language -> None while a download waits or runs, else the failure
_one_at_a_time = threading.Lock()


def model_folder(language: str) -> Path:
    return Path(MODELS_DIR) / "zh-align" / MODELS[language].folder


def is_ready(language: str) -> bool:
    """Whether every file of the model is on disk, the weights at their full size."""
    model, folder = MODELS[language], model_folder(language)
    weights = folder / model.weights
    return (
        weights.is_file()
        and weights.stat().st_size == model.weights_bytes
        and all((folder / name).is_file() for name in SMALL_FILES)
    )


def status(language: str) -> tuple[str, str | None]:
    """``(state, message)``: the state is ``ready``, ``downloading``, ``failed`` or ``missing``."""
    if is_ready(language):
        return READY, None
    with _lock:
        if language in _pending:
            error = _pending[language]
            return (DOWNLOADING, None) if error is None else (FAILED, error)
    return MISSING, None


def is_downloading(language: str) -> bool:
    return status(language)[0] == DOWNLOADING


def request_download(language: str) -> bool:
    """Start fetching a language's model in the background; True when a download was started.

    Idempotent: nothing starts when the model is on disk or its download is already waiting or
    running. Downloads run one at a time. A failure is kept for :func:`status` until the next
    request.
    """
    if is_ready(language):
        return False
    with _lock:
        if language in _pending and _pending[language] is None:
            return False
        _pending[language] = None
    threading.Thread(
        target=_download, args=(language,), name=f"zh-model-{language}", daemon=True
    ).start()
    return True


def _download(language: str) -> None:
    from huggingface_hub import hf_hub_download

    model, folder = MODELS[language], model_folder(language)
    error = None
    with _one_at_a_time:
        logger.info("Downloading the %s timing model (%s)", model.label, model.repo)
        try:
            for name in (*SMALL_FILES, model.weights):
                hf_hub_download(model.repo, name, revision=model.revision, local_dir=folder)
            if not is_ready(language):
                error = "The download finished but the files are incomplete."
        except Exception as e:  # network, disk and Hub errors all end the same way: failed
            logger.exception("Download of the %s timing model failed", model.label)
            error = str(e) or type(e).__name__
    with _lock:
        if error is None:
            del _pending[language]
            logger.info("The %s timing model is ready", model.label)
        else:
            _pending[language] = error
