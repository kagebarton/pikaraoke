"""Tests for the Chinese timing models' files and background download."""

import threading
from unittest.mock import patch

import pytest

from pikaraoke.lib import chinese_models
from pikaraoke.lib.chinese_models import (
    request_download,  # the real one: conftest patches the module attribute per test
)
from pikaraoke.lib.chinese_models import (
    DOWNLOADING,
    FAILED,
    MISSING,
    MODELS,
    READY,
    SMALL_FILES,
)


@pytest.fixture(autouse=True)
def models_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(chinese_models, "MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(chinese_models, "_pending", {})
    return tmp_path


def fill_model(language: str, weights_bytes: int | None = None) -> None:
    model, folder = MODELS[language], chinese_models.model_folder(language)
    folder.mkdir(parents=True, exist_ok=True)
    for name in SMALL_FILES:
        (folder / name).write_text("{}")
    size = model.weights_bytes if weights_bytes is None else weights_bytes
    with open(folder / model.weights, "wb") as f:
        f.truncate(size)


def fake_hub(language: str, events: list | None = None):
    """A stand-in for ``hf_hub_download`` that writes the file it is asked for."""

    def download(repo, name, revision, local_dir):
        if events is not None:
            events.append((repo, name, revision))
        model = MODELS[language]
        path = local_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            f.truncate(model.weights_bytes if name == model.weights else 2)

    return download


def wait_until_settled(language: str) -> tuple[str, str | None]:
    for thread in threading.enumerate():
        if thread.name == f"zh-model-{language}":
            thread.join(timeout=5)
    return chinese_models.status(language)


def test_each_language_has_its_own_folder_under_zh_align(models_dir):
    assert chinese_models.model_folder("zh") == models_dir / "zh-align" / "mandarin"
    assert chinese_models.model_folder("yue") == models_dir / "zh-align" / "cantonese"


def test_a_model_is_ready_only_with_every_file_at_full_size(models_dir):
    assert chinese_models.status("zh") == (MISSING, None)
    fill_model("zh", weights_bytes=10)
    assert not chinese_models.is_ready("zh")
    fill_model("zh")
    assert chinese_models.status("zh") == (READY, None)
    (chinese_models.model_folder("zh") / "vocab.json").unlink()
    assert not chinese_models.is_ready("zh")


def test_a_request_downloads_the_pinned_files_only():
    events: list = []
    with patch("huggingface_hub.hf_hub_download", fake_hub("yue", events)):
        assert request_download("yue") is True
        assert wait_until_settled("yue") == (READY, None)
    model = MODELS["yue"]
    assert events == [(model.repo, name, model.revision) for name in (*SMALL_FILES, model.weights)]


def test_a_second_request_while_one_runs_starts_nothing():
    release = threading.Event()
    inner = fake_hub("zh")

    def slow(repo, name, revision, local_dir):
        release.wait(5)
        inner(repo, name, revision, local_dir)

    with patch("huggingface_hub.hf_hub_download", slow):
        assert request_download("zh") is True
        assert chinese_models.status("zh") == (DOWNLOADING, None)
        assert chinese_models.is_downloading("zh")
        assert request_download("zh") is False
        release.set()
        assert wait_until_settled("zh") == (READY, None)
    assert request_download("zh") is False  # on disk now


def test_a_failed_download_is_kept_until_the_next_request():
    with patch("huggingface_hub.hf_hub_download", side_effect=OSError("no space left")):
        request_download("zh")
        assert wait_until_settled("zh") == (FAILED, "no space left")
    with patch("huggingface_hub.hf_hub_download", fake_hub("zh")):
        assert request_download("zh") is True
        assert wait_until_settled("zh") == (READY, None)


def test_files_that_end_short_count_as_a_failure():
    def short(repo, name, revision, local_dir):
        (local_dir).mkdir(parents=True, exist_ok=True)
        (local_dir / name).write_text("x")

    with patch("huggingface_hub.hf_hub_download", short):
        request_download("zh")
        state, message = wait_until_settled("zh")
    assert state == FAILED and "incomplete" in message
