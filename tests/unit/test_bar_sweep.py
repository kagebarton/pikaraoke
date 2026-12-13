"""Unit tests for the background black-bar sweep."""

import logging
import threading
import time
from pathlib import Path

import pytest

from pikaraoke.lib.bar_detect import DETECTOR_VERSION, BarDetectError, Box, Detection
from pikaraoke.lib.bar_sweep import BarSweep
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.karaoke_database import KaraokeDatabase
from pikaraoke.lib.library_scanner import build_song_record

LETTERBOX = Detection(656, 480, Box(8, 102, 632, 274))
PILLARBOX = Detection(1280, 720, Box(130, 0, 1018, 720))

SONG_A = "/songs/Alpha---aaaaaaaaaaa.mp4"
SONG_B = "/songs/Bravo [bbbbbbbbbbb].mp4"
SONG_C = "/songs/Charlie---ccccccccccc.mp4"


def _wait_for(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out waiting for the sweep"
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


class FakeDetect:
    """A detector answering by path: records each call, can raise, can hold a scan open.

    A list answer is given one item per call, for a file that changes between scans.
    """

    def __init__(self, answers):
        self.answers = answers
        self.calls = []
        self.gate: threading.Event | None = None
        self.started = threading.Event()

    def __call__(self, path: Path):
        self.calls.append(str(path))
        self.started.set()
        if self.gate is not None:
            assert self.gate.wait(5.0)
        answer = self.answers.get(str(path))
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _idle(sweep):
    return not sweep._pending


def test_start_stores_a_detection_and_an_empty_marker(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    detect = FakeDetect({SONG_A: LETTERBOX, SONG_B: None})
    sweep = BarSweep(db, events, detect)
    sweep.start()
    _wait_for(lambda: _idle(sweep) and len(detect.calls) == 2)
    assert db.get_video_crop(SONG_A) == "656x480:632x274+8+102"
    assert db.get_video_crop(SONG_B) == ""
    assert db.get_songs_needing_crop_scan(DETECTOR_VERSION, {"mp4"}) == []


def test_an_unreadable_file_stays_unscanned_and_the_worker_carries_on(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    detect = FakeDetect({SONG_A: BarDetectError("bad"), SONG_B: LETTERBOX})
    sweep = BarSweep(db, events, detect)
    sweep.start()
    _wait_for(lambda: _idle(sweep) and len(detect.calls) == 2)
    assert db.get_video_crop(SONG_A) is None
    assert db.get_video_crop(SONG_B) == LETTERBOX.to_db()


def test_an_unexpected_error_does_not_kill_the_worker(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    detect = FakeDetect({SONG_A: RuntimeError("boom"), SONG_B: LETTERBOX})
    sweep = BarSweep(db, events, detect)
    sweep.start()
    _wait_for(lambda: db.get_video_crop(SONG_B) is not None)


def test_a_current_row_is_not_scanned_and_a_stale_one_is(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    db.set_video_crop(SONG_A, LETTERBOX.to_db(), DETECTOR_VERSION)
    db.set_video_crop(SONG_B, LETTERBOX.to_db(), DETECTOR_VERSION - 1)
    detect = FakeDetect({SONG_B: PILLARBOX})
    sweep = BarSweep(db, events, detect)
    sweep.start()
    _wait_for(lambda: _idle(sweep) and detect.calls)
    assert detect.calls == [SONG_B]
    assert db.get_video_crop(SONG_B) == PILLARBOX.to_db()


def test_a_sync_queues_a_newly_inserted_row(db, events):
    detect = FakeDetect({SONG_A: LETTERBOX})
    sweep = BarSweep(db, events, detect)
    sweep.start()
    db.insert_songs([_song(SONG_A)])
    events.emit("sync_finished", None)
    _wait_for(lambda: db.get_video_crop(SONG_A) == LETTERBOX.to_db())


def test_a_download_over_a_scanned_file_clears_and_rescans_it(db, events):
    db.insert_songs([_song(SONG_A)])
    db.set_video_crop(SONG_A, LETTERBOX.to_db(), DETECTOR_VERSION)
    detect = FakeDetect({SONG_A: PILLARBOX})
    sweep = BarSweep(db, events, detect)
    sweep.start()
    events.emit("song_downloaded", SONG_A)
    _wait_for(lambda: db.get_video_crop(SONG_A) == PILLARBOX.to_db())
    assert detect.calls == [SONG_A]


def test_a_download_during_its_scan_scans_it_again(db, events):
    # The scan in flight may have read the old file: its result must not stand.
    db.insert_songs([_song(SONG_A)])
    detect = FakeDetect({SONG_A: [LETTERBOX, PILLARBOX]})
    detect.gate = threading.Event()
    sweep = BarSweep(db, events, detect)
    sweep.start()
    assert detect.started.wait(5.0)
    events.emit("song_downloaded", SONG_A)
    detect.gate.set()
    _wait_for(lambda: _idle(sweep) and len(detect.calls) == 2)
    assert detect.calls == [SONG_A, SONG_A]
    assert db.get_video_crop(SONG_A) == PILLARBOX.to_db()


def test_a_download_during_its_scan_rescans_it_ahead_of_the_backlog(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B), _song(SONG_C)])
    detect = FakeDetect({})
    detect.gate = threading.Event()
    sweep = BarSweep(db, events, detect)
    sweep.start()
    assert detect.started.wait(5.0)
    in_flight = detect.calls[0]
    events.emit("song_downloaded", in_flight)
    detect.gate.set()
    _wait_for(lambda: _idle(sweep) and len(detect.calls) == 4)
    assert detect.calls[:2] == [in_flight, in_flight]


def test_a_new_download_is_scanned_ahead_of_the_backlog(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B), _song(SONG_C)])
    detect = FakeDetect({})
    detect.gate = threading.Event()
    sweep = BarSweep(db, events, detect)
    sweep.start()
    assert detect.started.wait(5.0)
    downloaded = "/songs/Delta---ddddddddddd.mp4"
    db.insert_songs([_song(downloaded)])
    events.emit("song_downloaded", downloaded)
    detect.gate.set()
    _wait_for(lambda: _idle(sweep) and len(detect.calls) == 4)
    assert detect.calls[1] == downloaded


def test_a_download_of_a_queued_backlog_song_moves_it_up_without_a_second_scan(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B), _song(SONG_C)])
    detect = FakeDetect({})
    detect.gate = threading.Event()
    sweep = BarSweep(db, events, detect)
    sweep.start()
    assert detect.started.wait(5.0)
    last = sweep._songs[-1]
    events.emit("song_downloaded", last)
    detect.gate.set()
    _wait_for(lambda: _idle(sweep) and len(detect.calls) == 3)
    assert detect.calls[1] == last
    assert sorted(detect.calls) == sorted([SONG_A, SONG_B, SONG_C])


def test_a_second_enqueue_during_a_scan_does_not_scan_it_twice(db, events):
    db.insert_songs([_song(SONG_A)])
    detect = FakeDetect({SONG_A: LETTERBOX})
    detect.gate = threading.Event()
    sweep = BarSweep(db, events, detect)
    sweep.start()
    assert detect.started.wait(5.0)
    sweep._enqueue_missing()
    events.emit("sync_finished", None)
    detect.gate.set()
    _wait_for(lambda: _idle(sweep))
    assert detect.calls == [SONG_A]


def test_a_row_deleted_during_its_scan_leaves_nothing_behind(db, events):
    db.insert_songs([_song(SONG_A), _song(SONG_B)])
    detect = FakeDetect({SONG_A: LETTERBOX, SONG_B: LETTERBOX})
    detect.gate = threading.Event()
    sweep = BarSweep(db, events, detect)
    sweep.start()
    assert detect.started.wait(5.0)
    db.delete_by_path(detect.calls[0])
    detect.gate.set()
    _wait_for(lambda: _idle(sweep) and len(detect.calls) == 2)
    assert db.get_all_song_paths() == [detect.calls[1]]
    assert db.get_video_crop(detect.calls[1]) == LETTERBOX.to_db()


def test_the_queue_emptying_logs_the_counts(db, events, caplog):
    db.insert_songs([_song(SONG_A), _song(SONG_B), _song(SONG_C)])
    detect = FakeDetect({SONG_A: LETTERBOX, SONG_B: PILLARBOX, SONG_C: BarDetectError("bad")})
    sweep = BarSweep(db, events, detect)
    with caplog.at_level(logging.INFO):
        sweep.start()
        _wait_for(lambda: any("Bar sweep:" in r.message for r in caplog.records))
    line = next(r.message for r in caplog.records if r.message.startswith("Bar sweep:"))
    assert line == "Bar sweep: 2 scanned, 1 worth cropping, 0 could not decide, 1 unreadable"
