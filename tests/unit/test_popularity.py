"""Unit tests for the background popularity fill."""

import sqlite3
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pikaraoke.karaoke import Karaoke
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.karaoke_database import KaraokeDatabase
from pikaraoke.lib.library_scanner import ScanResult, build_song_record
from pikaraoke.lib.popularity import PopularityFiller, is_foreign_language, well_known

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


def _sync(events):
    """Run a Sync Now through the real emitter, so listeners get the payload a sync sends."""
    karaoke = SimpleNamespace(
        _scanner=MagicMock(**{"scan.return_value": ScanResult(1, 0, 0)}),
        download_path="/songs",
        _apply_scan_result=MagicMock(),
        _sync_lock=threading.Lock(),
        events=events,
    )
    karaoke._sync_lock.acquire()  # sync_library() holds it for the thread
    Karaoke._background_sync(karaoke)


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
    _sync(events)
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
    assert db.get_songs_missing_popularity() == [(SONG_A, "aaaaaaaaaaa")]


def test_a_failed_lookup_waits_for_the_next_startup_not_the_next_sync(db, events):
    """A deleted video fails every time: each Sync Now would ask YouTube again for nothing."""
    db.insert_songs([_song(SONG_A)])
    fill = Fill(db, events, answers={"aaaaaaaaaaa": None})
    fill.filler.start()
    fill.wait_for_sleeps(1)

    db.insert_songs([_song(SONG_B)])
    _sync(events)
    fill.wait_for_sleeps(2)
    assert fill.looked_up == ["aaaaaaaaaaa", "bbbbbbbbbbb"]

    restarted = Fill(db, EventSystem())
    restarted.filler.start()
    restarted.wait_for_sleeps(1)
    assert restarted.looked_up == ["aaaaaaaaaaa"]


def test_an_error_while_filling_does_not_stop_later_lookups(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    set_popularity = db.set_popularity

    def disk_full_for_a(path, views):
        if path == SONG_A:
            raise sqlite3.OperationalError("database or disk is full")
        set_popularity(path, views)

    db.set_popularity = disk_full_for_a
    fill = Fill(db, events)
    fill.filler.start()
    fill.wait_for_sleeps(2)

    assert db.get_popularity() == {SONG_B: 1_000}


def test_the_lookup_uses_the_id_the_database_holds(db, events):
    """The database decides which songs have an ID, so the path is not read for one."""
    song = _song(NO_ID)
    song["youtube_id"] = "eeeeeeeeeee"
    db.insert_songs([song])
    fill = Fill(db, events)

    fill.filler.start()
    fill.wait_for_sleeps(1)

    assert fill.looked_up == ["eeeeeeeeeee"]
    assert db.get_popularity() == {NO_ID: 1_000}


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


@pytest.mark.parametrize(
    "path",
    [
        "/songs/Beyond - 海闊天空 (Official Music Video)---ddddddddddd.mp4",
        "/songs/富士山下---ddddddddddd.mp4",  # no " - ": the whole name is the title
        "/songs/YOASOBI - アイドル---ddddddddddd.mp4",
        "/songs/BLACKPINK - 뚜두뚜두---ddddddddddd.mp4",
    ],
)
def test_a_title_in_chinese_japanese_or_korean_is_foreign_language(path):
    assert is_foreign_language(path)


@pytest.mark.parametrize(
    "path",
    [
        "/songs/BTS 방탄소년단 - Butter---ddddddddddd.mp4",  # only the artist is in Hangul
        "/songs/BTS 방탄소년단 \u2013 Butter---ddddddddddd.mp4",  # en dash
        "/songs/BTS 방탄소년단 \u2014 Butter---ddddddddddd.mp4",  # em dash
        "/songs/BTS 방탄소년단 _ Butter---ddddddddddd.mp4",  # a "|" in the YouTube title
        "/songs/Jung Kook 정국 - Seven (feat. Latto)---ddddddddddd.mp4",
        "/songs/Queen - Bohemian Rhapsody---ddddddddddd.mp4",
    ],
)
def test_an_english_title_is_not_foreign_language(path):
    assert not is_foreign_language(path)


def test_well_known_keeps_a_song_exactly_at_the_floor_and_drops_one_just_below():
    popularity = {SONG_A: 100_000_000, SONG_B: 99_999_999}

    assert well_known([SONG_A, SONG_B], popularity, 100_000_000) == [SONG_A]


def test_well_known_leaves_out_songs_with_no_count_even_at_a_floor_of_zero():
    assert well_known([SONG_A, NO_ID], {SONG_A: 5}, 0) == [SONG_A]


def test_well_known_leaves_out_a_path_that_is_not_in_the_library():
    """The database keeps the row of a file deleted by hand until the next sync."""
    popularity = {SONG_A: 500_000_000, SONG_C: 500_000_000}

    assert well_known([SONG_A], popularity, 100_000_000) == [SONG_A]


def test_well_known_drops_a_foreign_language_song_above_the_floor():
    chinese = "/songs/Beyond - 海闊天空---ddddddddddd.mp4"

    assert well_known([SONG_A, chinese], {SONG_A: 200, chinese: 900}, 100) == [SONG_A]
