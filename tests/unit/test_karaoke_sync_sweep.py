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
    """A karaoke mid-sync, recording each sync_finished and whether the lock was held for it."""
    karaoke = SimpleNamespace(
        _scanner=MagicMock(),
        download_path="/songs",
        _apply_scan_result=MagicMock(),
        _sync_lock=threading.Lock(),
        events=EventSystem(),
        finished=[],
    )
    karaoke.events.on(
        "sync_finished",
        lambda problem, changes: karaoke.finished.append(
            (problem, changes, karaoke._sync_lock.locked())
        ),
    )
    karaoke._scanner.scan.side_effect = scan
    karaoke._sync_lock.acquire()  # sync_library() holds it for the thread
    return karaoke


def scan_returning(result):
    return lambda path, force=False: result


def test_a_background_sync_finishes_clean_and_releases_the_lock_after():
    result = ScanResult(1, 2, 3)
    karaoke = make_syncing_karaoke(scan_returning(result))

    Karaoke._background_sync(karaoke)

    karaoke._apply_scan_result.assert_called_once_with(result)
    assert karaoke.finished == [(None, {"added": 1, "moved": 2, "deleted": 3}, True)]
    assert not karaoke._sync_lock.locked()


@pytest.mark.parametrize("halt", list(ScanHalt))
def test_a_halted_sync_finishes_with_its_problem_key_and_the_counts_the_halt_left(halt):
    karaoke = make_syncing_karaoke(scan_returning(ScanResult(4, 1, 0, halt=halt)))

    Karaoke._background_sync(karaoke)

    assert karaoke.finished == [(halt.name.lower(), {"added": 4, "moved": 1, "deleted": 0}, True)]


def test_a_failed_scan_applies_nothing_and_still_releases_the_lock():
    def fail(path, force=False):
        raise OSError("drive gone")

    karaoke = make_syncing_karaoke(fail)

    with pytest.raises(OSError):
        Karaoke._background_sync(karaoke)

    karaoke._apply_scan_result.assert_not_called()
    assert karaoke.finished == [("failed", None, True)]
    assert not karaoke._sync_lock.locked()


def test_the_lock_is_released_even_if_sending_sync_finished_fails():
    karaoke = make_syncing_karaoke(scan_returning(ScanResult(0, 0, 0)))
    karaoke.events.on("sync_finished", MagicMock(side_effect=RuntimeError("socket gone")))

    with pytest.raises(RuntimeError):
        Karaoke._background_sync(karaoke)

    assert not karaoke._sync_lock.locked()


@pytest.mark.parametrize(
    ("problem", "changes"),
    [
        (None, {"added": 0, "moved": 0, "deleted": 0}),
        ("breaker", {"added": 1, "moved": 0, "deleted": 0}),
        ("failed", None),
    ],
)
def test_the_page_gets_the_problem_key_and_the_counts(problem, changes):
    karaoke = SimpleNamespace(socketio=MagicMock())

    Karaoke._send_sync_finished(karaoke, problem, changes)

    karaoke.socketio.emit.assert_called_once_with(
        "sync_finished", {"problem": problem, "changes": changes}, namespace="/"
    )


def test_a_forced_sync_forces_the_scan():
    karaoke = make_syncing_karaoke(scan_returning(ScanResult(0, 0, 0)))

    Karaoke._background_sync(karaoke, force=True)

    karaoke._scanner.scan.assert_called_once_with("/songs", force=True)


def test_a_plain_sync_does_not_force_the_scan():
    karaoke = make_syncing_karaoke(scan_returning(ScanResult(0, 0, 0)))

    Karaoke._background_sync(karaoke)

    karaoke._scanner.scan.assert_called_once_with("/songs", force=False)


def test_a_second_sync_is_refused_while_one_holds_the_lock():
    karaoke = make_syncing_karaoke(scan_returning(ScanResult(0, 0, 0)))

    assert Karaoke.sync_library(karaoke, force=True) is False
