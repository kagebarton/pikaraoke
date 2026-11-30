"""Unit tests for the background popularity fill."""

import threading
import time

import pytest

from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.karaoke_database import KaraokeDatabase
from pikaraoke.lib.library_scanner import build_song_record
from pikaraoke.lib.popularity import PopularityFiller

SONG_A = "/songs/Alpha---aaaaaaaaaaa.mp4"
SONG_B = "/songs/Bravo [bbbbbbbbbbb].mp4"
SONG_C = "/songs/Charlie---ccccccccccc.mp4"
NO_ID = "/songs/Imported song.mp4"


def _wait_for(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out waiting for the fill"
        time.sleep(0.005)


def _song(path):
    return build_song_record(path, pipeline_state="ready")


@pytest.fixture
def db(tmp_path):
    d = KaraokeDatabase(str(tmp_path / "test.db"))
    yield d
    d.close()


@pytest.fixture
def events():
    return EventSystem()


class Fill:
    """A filler with a fake network: records each lookup and each sleep."""

    def __init__(self, db, events, answers=None, spacing_s=1.5):
        self.looked_up: list[str] = []
        self.slept: list[float] = []
        self._answers = answers or {}
        self.filler = PopularityFiller(
            db,
            events,
            fetch=self._fetch,
            spacing_s=spacing_s,
            sleep=self.slept.append,
        )

    def _fetch(self, video_id):
        self.looked_up.append(video_id)
        return self._answers.get(video_id, 1_000)

    def wait_for_sleeps(self, count):
        _wait_for(lambda: len(self.slept) >= count)


def test_start_fills_every_song_with_an_id_and_no_data(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B), _song(NO_ID)])
    fill = Fill(db, events, answers={"aaaaaaaaaaa": 5_000})

    fill.filler.start()
    fill.wait_for_sleeps(2)

    assert sorted(fill.looked_up) == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert db.get_popularity() == {SONG_A: 5_000, SONG_B: 1_000}


def test_a_download_queues_its_song(db, events):
    fill = Fill(db, events)
    fill.filler.start()

    db.insert_songs([_song(SONG_A)])
    events.emit("song_downloaded", SONG_A)
    fill.wait_for_sleeps(1)

    assert fill.looked_up == ["aaaaaaaaaaa"]
    assert SONG_A in db.get_popularity()


def test_a_finished_sync_queues_the_songs_it_added(db, events):
    fill = Fill(db, events)
    fill.filler.start()

    db.insert_songs([_song(SONG_A)])
    events.emit("sync_finished")
    fill.wait_for_sleeps(1)

    assert fill.looked_up == ["aaaaaaaaaaa"]
    assert SONG_A in db.get_popularity()


def test_a_song_queued_twice_before_the_worker_runs_is_looked_up_once(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    fill = Fill(db, events)

    events.emit("song_downloaded", SONG_A)
    events.emit("song_downloaded", SONG_A)
    fill.filler.start()  # queues A and B again
    fill.wait_for_sleeps(2)

    assert sorted(fill.looked_up) == ["aaaaaaaaaaa", "bbbbbbbbbbb"]


def test_a_song_whose_lookup_is_running_is_not_queued_again(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    started, release = threading.Event(), threading.Event()
    looked_up = []

    def slow_fetch(video_id):
        looked_up.append(video_id)
        started.set()
        assert release.wait(5)
        return 1_000

    slept = []
    filler = PopularityFiller(db, events, fetch=slow_fetch, sleep=slept.append, spacing_s=0)
    events.emit("song_downloaded", SONG_A)
    filler.start()
    assert started.wait(5)

    events.emit("song_downloaded", SONG_A)  # A is in flight
    release.set()
    _wait_for(lambda: len(slept) >= 2)

    assert sorted(looked_up) == ["aaaaaaaaaaa", "bbbbbbbbbbb"]


def test_a_failed_lookup_leaves_the_row_empty_for_the_next_try(db, events):
    db.insert_songs([_song(SONG_A)])
    fill = Fill(db, events, answers={"aaaaaaaaaaa": None})

    fill.filler.start()
    fill.wait_for_sleeps(1)

    assert db.get_popularity() == {}
    assert db.get_paths_missing_popularity() == [SONG_A]


def test_a_song_with_no_id_is_skipped_without_a_lookup(db, events):
    db.insert_songs([_song(NO_ID), _song(SONG_C)])
    fill = Fill(db, events)
    fill.filler.start()

    events.emit("song_downloaded", NO_ID)  # a download with no ID in its name
    events.emit("song_downloaded", SONG_C)
    fill.wait_for_sleeps(1)

    assert fill.looked_up == ["ccccccccccc"]


def test_every_lookup_is_followed_by_the_spacing_pause(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    fill = Fill(db, events, answers={"aaaaaaaaaaa": None}, spacing_s=2.5)

    fill.filler.start()
    fill.wait_for_sleeps(2)

    assert fill.slept == [2.5, 2.5]  # one after the failed lookup, one after the good one
