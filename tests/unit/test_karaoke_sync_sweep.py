"""A scan ends by starting the loudness sweep, on the cold start and the background sync alike."""

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pikaraoke.karaoke import Karaoke
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.library_scanner import ScanHalt, ScanResult


def make_karaoke():
    steps: list[str] = []
    song_manager = SimpleNamespace(songs=MagicMock())
    song_manager.songs.update.side_effect = lambda paths: steps.append("songs")
    library_tools = MagicMock()
    library_tools.start_loudness_sweep.side_effect = lambda: steps.append("sweep")
    return (
        SimpleNamespace(
            db=MagicMock(),
            song_manager=song_manager,
            library_tools=library_tools,
            events=EventSystem(),
            download_path="/songs",
        ),
        steps,
    )


def test_the_sweep_starts_once_the_song_list_is_updated():
    karaoke, steps = make_karaoke()

    Karaoke._apply_scan_result(karaoke, ScanResult(249, 0, 0))

    assert steps == ["songs", "sweep"]


def test_a_scan_that_changed_nothing_still_starts_the_sweep():
    karaoke, steps = make_karaoke()

    Karaoke._apply_scan_result(karaoke, ScanResult(0, 0, 0))

    assert steps == ["sweep"]


def test_a_tripped_circuit_breaker_starts_no_sweep_and_says_so():
    karaoke, steps = make_karaoke()
    notices = []
    karaoke.events.on("notification", lambda *args: notices.append(args))

    Karaoke._apply_scan_result(karaoke, ScanResult(0, 0, 0, halt=ScanHalt.BREAKER))

    assert "sweep" not in steps
    assert [category for _message, category in notices] == ["danger"]
    assert ScanHalt.BREAKER.value in notices[0][0]


def make_syncing_karaoke(scan):
    karaoke = SimpleNamespace(
        _scanner=MagicMock(),
        download_path="/songs",
        _apply_scan_result=MagicMock(),
        _sync_lock=threading.Lock(),
        events=MagicMock(),
    )
    karaoke._scanner.scan.side_effect = scan
    karaoke._sync_lock.acquire()  # sync_library() holds it for the thread
    return karaoke


def test_a_background_sync_applies_the_scan_and_releases_the_lock():
    karaoke = make_syncing_karaoke(lambda path, force=False: "result")

    Karaoke._background_sync(karaoke)

    karaoke._apply_scan_result.assert_called_once_with("result")
    karaoke.events.emit.assert_called_once_with("sync_finished")
    assert not karaoke._sync_lock.locked()


def test_a_failed_scan_applies_nothing_and_still_releases_the_lock():
    def fail(path, force=False):
        raise OSError("drive gone")

    karaoke = make_syncing_karaoke(fail)

    with pytest.raises(OSError):
        Karaoke._background_sync(karaoke)

    karaoke._apply_scan_result.assert_not_called()
    assert not karaoke._sync_lock.locked()


def test_a_forced_sync_forces_the_scan():
    karaoke = make_syncing_karaoke(lambda path, force=False: "result")

    Karaoke._background_sync(karaoke, force=True)

    karaoke._scanner.scan.assert_called_once_with("/songs", force=True)


def test_a_plain_sync_does_not_force_the_scan():
    karaoke = make_syncing_karaoke(lambda path, force=False: "result")

    Karaoke._background_sync(karaoke)

    karaoke._scanner.scan.assert_called_once_with("/songs", force=False)


def test_a_second_sync_is_refused_while_one_holds_the_lock():
    karaoke = make_syncing_karaoke(lambda path, force=False: "result")

    assert Karaoke.sync_library(karaoke, force=True) is False
