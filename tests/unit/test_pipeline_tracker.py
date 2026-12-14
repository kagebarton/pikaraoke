"""PipelineTracker: a finished download finds the Processing row it came from."""

from unittest.mock import MagicMock

import pytest

from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.pipeline_tracker import PipelineTracker

BILIBILI = "https://www.bilibili.com/video/BV1Jj411c7zG?p="


@pytest.fixture
def events():
    return EventSystem()


@pytest.fixture
def tracker(events):
    return PipelineTracker(
        download_manager=MagicMock(),
        processing_manager=MagicMock(),
        song_manager=MagicMock(),
        events=events,
    )


def queue_download(events, url):
    events.emit("download_queued", {"title": "T", "video_url": url, "user": "Ken"})


def item_for(tracker, url):
    return next(i for i in tracker._items if i.url == url)


def test_a_part_two_download_matches_its_own_file_and_not_part_one(tracker, events):
    queue_download(events, f"{BILIBILI}2")

    events.emit("song_downloaded", "/songs/T---BV1Jj411c7zG.mp4")
    assert item_for(tracker, f"{BILIBILI}2").download_status != "complete"

    events.emit("song_downloaded", "/songs/T---BV1Jj411c7zG_p2.mp4")
    item = item_for(tracker, f"{BILIBILI}2")
    assert (item.download_status, item.song_path) == ("complete", "/songs/T---BV1Jj411c7zG_p2.mp4")


def test_a_youtube_download_still_matches(tracker, events):
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    queue_download(events, url)

    events.emit("song_downloaded", "/songs/T---dQw4w9WgXcQ.mp4")

    assert item_for(tracker, url).download_status == "complete"


def test_a_regen_takes_over_the_row_of_a_download_waiting_for_a_pick(tracker, events):
    path = "/songs/T---BV1Jj411c7zG.mp4"
    other = "/songs/Done---dQw4w9WgXcQ.mp4"
    queue_download(events, f"{BILIBILI}1")
    events.emit("song_downloaded", path)
    events.emit("needs_pick", path)
    events.emit("regen_queued", {"song_path": other, "label": "Repair", "job": MagicMock()})
    events.emit("processing_complete", {"song_path": other})

    events.emit("regen_queued", {"song_path": path, "label": "Process", "job": MagicMock()})
    events.emit("processing_complete", {"song_path": path})

    [row] = [i for i in tracker._items if i.song_path == path]
    assert (row.kind, row.user, row.label, row.processing_status) == (
        "download",
        "Ken",
        "Process",
        "complete",
    )
    assert [i.song_path for i in tracker._items].count(other) == 1


def test_cancelling_a_downloads_pick_regen_deletes_the_song_like_a_genius_pick(tracker, events):
    path = "/songs/T---BV1Jj411c7zG.mp4"
    cancelled = []
    events.on("processing_cancelled", cancelled.append)
    queue_download(events, f"{BILIBILI}1")
    events.emit("song_downloaded", path)
    events.emit("needs_pick", path)
    events.emit("regen_queued", {"song_path": path, "label": "Process", "job": MagicMock()})
    pm = tracker._processing_manager
    pm.get_active_job.return_value = None
    pm.get_active_phase.return_value = None
    pm.get_active_elapsed_s.return_value = None
    pm.pending_jobs = [path]
    tracker._download_manager.active_url = None
    [row] = tracker.get_status()

    assert "remove" in row["actions"]
    assert tracker.cancel(row["id"])
    tracker._song_manager.delete.assert_called_once_with(path)
    assert cancelled == [path]


def test_a_retried_pick_regen_stays_the_downloads_row(tracker, events):
    path = "/songs/T---BV1Jj411c7zG.mp4"
    queue_download(events, f"{BILIBILI}1")
    events.emit("song_downloaded", path)
    events.emit("needs_pick", path)
    job = MagicMock()
    events.emit("regen_queued", {"song_path": path, "label": "Process", "job": job})
    events.emit("processing_error", {"song_path": path, "error": "boom"})

    events.emit("regen_queued", {"song_path": path, "label": "Process", "job": job})

    [row] = tracker._items
    assert (row.kind, row.user, row.processing_status) == ("download", "Ken", "waiting")


def test_a_repair_of_a_finished_download_is_a_regen_row(tracker, events):
    path = "/songs/T---dQw4w9WgXcQ.mp4"
    queue_download(events, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    events.emit("song_downloaded", path)
    events.emit("processing_complete", {"song_path": path})

    events.emit("regen_queued", {"song_path": path, "label": "Repair", "job": MagicMock()})

    [row] = tracker._items
    assert (row.kind, row.user) == ("regen", "")
