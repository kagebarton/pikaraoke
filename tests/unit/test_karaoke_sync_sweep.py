"""A library sync ends by starting the loudness sweep."""

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pikaraoke.karaoke import Karaoke


def make_karaoke(scan_side_effect=None):
    steps: list[str] = []
    scanner = MagicMock()
    scanner.scan.side_effect = lambda path: (
        steps.append("scan"),
        scan_side_effect() if scan_side_effect else "result",
    )[1]
    library_tools = MagicMock()
    library_tools.start_loudness_sweep.side_effect = lambda: steps.append("sweep")
    events = MagicMock()
    karaoke = SimpleNamespace(
        _scanner=scanner,
        download_path="/songs",
        _apply_scan_result=lambda result: steps.append("apply"),
        library_tools=library_tools,
        _sync_lock=threading.Lock(),
        events=events,
    )
    karaoke._sync_lock.acquire()  # sync_library() holds it for the thread
    return karaoke, steps


def test_the_sweep_starts_once_the_scan_is_applied():
    karaoke, steps = make_karaoke()

    Karaoke._background_sync(karaoke)

    assert steps == ["scan", "apply", "sweep"]
    karaoke.events.emit.assert_called_once_with("sync_finished")
    assert not karaoke._sync_lock.locked()


def test_a_failed_scan_starts_no_sweep_and_still_releases_the_lock():
    def fail():
        raise OSError("drive gone")

    karaoke, steps = make_karaoke(scan_side_effect=fail)

    with pytest.raises(OSError):
        Karaoke._background_sync(karaoke)

    assert steps == ["scan"]
    assert not karaoke._sync_lock.locked()
