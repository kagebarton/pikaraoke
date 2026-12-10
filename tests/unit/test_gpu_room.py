"""Tests for GpuRoom: the whisper and CTC models are never loaded together."""

import pytest

from pikaraoke.pipeline.gpu_room import GpuRoom


class Card:
    """Which fake models are loaded; records the most that were ever loaded at once."""

    def __init__(self):
        self.loaded: set[str] = set()
        self.history: list[str] = []
        self.most_at_once = 0

    def load(self, name: str) -> None:
        self.loaded.add(name)
        self.history.append(f"+{name}")
        self.most_at_once = max(self.most_at_once, len(self.loaded))

    def unload(self, name: str) -> None:
        self.loaded.discard(name)
        self.history.append(f"-{name}")


class FakeWhisper:
    def __init__(self, card: Card, alive: bool = True):
        self.card = card
        if alive:
            card.load("whisper")

    def is_alive(self) -> bool:
        return "whisper" in self.card.loaded

    def start(self) -> None:
        self.card.load("whisper")

    def stop(self) -> None:
        self.card.unload("whisper")


class FakeCtc:
    def __init__(self, card: Card, language: str, fail_start: bool = False):
        self.card, self.language, self.fail_start = card, language, fail_start
        self.killed = False

    def is_alive(self) -> bool:
        return f"ctc-{self.language}" in self.card.loaded

    def start(self) -> None:
        if self.fail_start:
            raise RuntimeError("load failed")
        self.card.load(f"ctc-{self.language}")

    def stop(self) -> None:
        self.card.unload(f"ctc-{self.language}")

    def kill(self) -> None:
        self.killed = True
        self.stop()


@pytest.fixture
def card():
    return Card()


@pytest.fixture
def room(card):
    made = []

    def make(language):
        made.append(FakeCtc(card, language))
        return made[-1]

    r = GpuRoom(FakeWhisper(card), make)
    r.made = made
    return r


def test_a_chinese_song_stops_whisper_and_loads_its_language(room, card):
    worker = room.for_chinese("zh")

    assert worker.language == "zh"
    assert card.loaded == {"ctc-zh"}


def test_back_to_back_songs_of_one_language_share_one_model_and_one_whisper_stop(room, card):
    first = room.for_chinese("yue")
    second = room.for_chinese("yue")

    assert first is second
    assert card.history == ["+whisper", "-whisper", "+ctc-yue"]


def test_the_other_language_replaces_the_model_before_loading_the_next(room, card):
    room.for_chinese("zh")
    room.for_chinese("yue")

    assert card.history == ["+whisper", "-whisper", "+ctc-zh", "-ctc-zh", "+ctc-yue"]


def test_a_song_that_is_not_chinese_puts_whisper_back(room, card):
    room.for_chinese("zh")

    room.for_whisper()

    assert card.loaded == {"whisper"}
    room.for_whisper()  # nothing to do the second time
    assert card.history == ["+whisper", "-whisper", "+ctc-zh", "-ctc-zh", "+whisper"]


def test_the_idle_queue_gives_the_card_back_only_when_a_model_holds_it(room, card):
    room.release_if_idle()
    assert card.history == ["+whisper"]

    room.for_chinese("zh")
    room.release_if_idle()

    assert card.loaded == {"whisper"}


def test_a_mixed_queue_never_has_two_models_loaded(room, card):
    for kind in ["zh", "en", "yue", "yue", "en", "idle", "zh", "idle"]:
        if kind == "en":
            room.for_whisper()
        elif kind == "idle":
            room.release_if_idle()
        else:
            room.for_chinese(kind)
        room.recover()  # after every job, as the loop does
        assert len(card.loaded) <= 1

    assert card.most_at_once == 1
    assert card.loaded == {"whisper"}


class TestRecover:
    def test_whisper_stays_down_while_a_model_holds_the_card(self, room, card):
        room.for_chinese("zh")

        room.recover()

        assert card.loaded == {"ctc-zh"}  # a deliberate stop is not a crash

    def test_a_crashed_whisper_is_restarted(self, room, card):
        card.unload("whisper")

        room.recover()

        assert card.loaded == {"whisper"}

    def test_a_model_that_died_is_dropped_and_whisper_comes_back(self, room, card):
        room.for_chinese("zh")
        card.unload("ctc-zh")  # the subprocess died (out of memory)

        room.recover()

        assert card.loaded == {"whisper"}

    def test_the_next_chinese_song_starts_a_fresh_model_after_one_died(self, room, card):
        room.for_chinese("zh")
        card.unload("ctc-zh")

        worker = room.for_chinese("zh")

        assert worker is room.made[-1] and len(room.made) == 2
        assert card.loaded == {"ctc-zh"}


def test_a_model_that_fails_to_load_is_killed_and_whisper_is_restored_after_the_job(card):
    broken = FakeCtc(card, "zh", fail_start=True)
    room = GpuRoom(FakeWhisper(card), lambda language: broken)

    with pytest.raises(RuntimeError, match="load failed"):
        room.for_chinese("zh")

    assert broken.killed
    assert card.loaded == set()  # whisper was stopped for the model that never came
    room.recover()
    assert card.loaded == {"whisper"}


def test_stop_unloads_the_model(room, card):
    room.for_chinese("zh")

    room.stop()

    assert card.loaded == set()
    room.stop()
