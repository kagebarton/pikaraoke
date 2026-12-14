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
    assert (row.kind, row.label, row.processing_status) == ("regen", "Process", "complete")
    assert [i.song_path for i in tracker._items].count(other) == 1
