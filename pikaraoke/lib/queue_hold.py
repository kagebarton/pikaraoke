"""Holds a searched song's queue slot from the tap until the song is ready to play.

Invariant: a held item's ``file`` is a URL until its download lands, and ``waiting`` is
cleared only once ``file`` is a library path, so the run loop never pops a URL.
Wiring: construct it before LibraryTools' ``song_downloaded`` handler is registered, because
that handler can emit processing events synchronously and they must find the item's path set.
A song whose download or processing fails stays on the queue as ``waiting == "failed"``: it
never plays, and a retry, a new request, a lyrics pick, or the song's deletion settles it through
the same events as any held item.
"""

from __future__ import annotations

import logging
from typing import Any, NamedTuple

from pikaraoke.lib.download_manager import DownloadManager
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.library_tools import LibraryTools
from pikaraoke.lib.metadata_parser import extract_video_id
from pikaraoke.lib.queue_manager import QueueManager
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.lib.youtube_dl import video_key


class SlotAnswer(NamedTuple):
    """What a tap that asked to queue a downloading video is told."""

    queued: bool = True
    message: str = ""
    already_queued: bool = False


class QueueHold:
    """Follows a held queue item through download and processing until it can play."""

    def __init__(
        self,
        queue_manager: QueueManager,
        events: EventSystem,
        library_tools: LibraryTools,
        song_manager: SongManager,
        download_manager: DownloadManager,
    ) -> None:
        self._queue_manager = queue_manager
        self._events = events
        self._library_tools = library_tools
        self._song_manager = song_manager
        self._download_manager = download_manager
        events.on("download_queued", self._on_download_queued)
        events.on("song_downloaded", self._on_song_downloaded)
        events.on("needs_pick", self._on_needs_pick)
        events.on("processing_queued", self._on_processing_queued)
        events.on("regen_queued", self._on_regen_queued)
        events.on("processing_complete", self._on_processing_complete)
        events.on("processing_skipped", self._release)
        events.on("processing_error", self._on_processing_error)
        events.on("processing_cancelled", self._drop)
        events.on("song_deleted", self._drop)
        events.on("download_error", self._on_download_error)
        events.on("download_cancelled", self._on_download_cancelled)

    def hold_download(self, video_url: str, user: str, title: str) -> SlotAnswer:
        """Give a tap that asked to queue a downloading video its slot.

        Call it after ``queue_download``, whatever that answered: a video already downloading
        without a slot gets one, and a row the video already has stays with its first singer.
        """
        key = video_key(video_url)
        with self._queue_manager.lock:
            item = self._download_row(key, "download", "failed")
            if item is not None:
                refusal = self._queue_manager.already_queued_message(item["file"], item["title"])
                return self._already_held(item, user, refusal)
            refusal = self._queue_manager.over_limit_message(user)
            if refusal:
                return SlotAnswer(False, refusal)
            self._queue_manager.enqueue(video_url, user, waiting="download", title=title)
        return self._catch_up(video_url, key)

    @staticmethod
    def _already_held(item: dict[str, Any], user: str, refusal: str) -> SlotAnswer:
        """The answer to ``user``'s tap when ``item`` already holds the video's place."""
        if item["user"] == user:
            return SlotAnswer()
        return SlotAnswer(False, refusal, already_queued=True)

    def _catch_up(self, video_url: str, key: str) -> SlotAnswer:
        """Bring a row just made for a download up to date, if the download ended first.

        Its event then found no row. Returns the tap's answer. Read outside the queue lock, which
        stays a leaf.
        """
        # Asked before the song list is read: a download lists its song before it stops waiting
        waiting = self._download_manager.is_waiting(key)
        # The song list, not find_by_id, which can match a part-written file
        song_path = next(
            (path for path in self._song_manager.songs if extract_video_id(path) == key), None
        )
        if song_path:
            answer = self._land(song_path)
            self.settle(song_path)
            return answer
        if not waiting:
            self._on_download_error({"url": video_url})
        return SlotAnswer()

    def waiting_for(self, song_path: str) -> str | None:
        """What a library song that is not ready is still waiting on: "pick", "processing" or None.

        None means nothing will finish it, so a manual Add must not hold a slot for it.
        """
        if self._library_tools.is_waiting_for_pick(song_path):
            return "pick"
        if self._library_tools.is_busy(song_path):
            return "processing"
        return None

    def add_outcome(self, song_path: str, state: str | None) -> str:
        """What a manual Add does with a library song in this pipeline ``state``.

        "ready": queue it as playable. "pick" or "processing": a pending song takes a held slot
        until that finishes. "refused": the song failed, or is pending with nothing to finish it.
        A failed song stays ``failed`` until its retry ends, so one with a retry running is
        processing, not refused.
        """
        if state not in ("failed", "pending"):
            return "ready"
        return self.waiting_for(song_path) or "refused"

    def settle(self, song_path: str) -> None:
        """Bring a song a manual Add has just held up to date, if its event came first.

        The Add reads the song's state and then holds it. In between, the song can
        be deleted, finish or fail processing, or move to a lyrics pick, and its
        event then finds nothing to change.
        """
        state = self._song_manager.get_pipeline_state(song_path)
        if state is None:
            self._drop(song_path)
        elif state == "failed":
            # A retry still running keeps the row as it is: a job stays active a moment after
            # its failure event, so "running" here can also be the failure the event reported.
            if not self.waiting_for(song_path):
                self._on_processing_error({"song_path": song_path})
        elif state != "pending":
            self._release(song_path)
        elif waiting := self.waiting_for(song_path):
            # Read outside the queue lock, which must stay a leaf.
            self._set_waiting(song_path, waiting)

    def _held(self, file: str) -> dict[str, Any] | None:
        """The held item with this ``file``; a ready item is never returned."""
        return next(
            (
                item
                for item in self._queue_manager.queue
                if item["file"] == file and item.get("waiting")
            ),
            None,
        )

    def _download_row(self, key: str | None, *states: str) -> dict[str, Any] | None:
        """The item holding a slot for the download ``key`` names, in one of ``states``.

        Its ``file`` is still the link, in whatever form, so it is matched by ``video_key``. A song
        that failed processing is ``failed`` too, but its path is no link's key.
        """
        if not key:
            return None
        return next(
            (
                item
                for item in self._queue_manager.queue
                if item.get("waiting") in states and video_key(item["file"]) == key
            ),
            None,
        )

    def _changed(self) -> None:
        self._events.emit("queue_update")
        self._events.emit("now_playing_update")

    def _set_waiting(self, song_path: str, waiting: str | None) -> None:
        with self._queue_manager.lock:
            item = self._held(song_path)
            if item is None or item["waiting"] == waiting:
                return
            item["waiting"] = waiting
            self._changed()

    def _remove(self, item: dict[str, Any]) -> None:
        self._queue_manager.queue_edit(item["file"], "delete")

    def _on_download_queued(self, data: dict[str, Any]) -> None:
        """A video asked for again, by Retry or by a tap: its failed row waits again in place."""
        with self._queue_manager.lock:
            item = self._download_row(video_key(data["video_url"]), "failed")
            if item is not None:
                item["file"] = data["video_url"]
                item["waiting"] = "download"
                self._changed()

    def _on_song_downloaded(self, song_path: str) -> None:
        self._land(song_path)

    def _land(self, song_path: str) -> SlotAnswer:
        """Give the landed download's row its path, unless another row already has the song.

        Then the held row is dropped, and the answer is what its guest's tap is told.
        """
        with self._queue_manager.lock:
            item = self._download_row(extract_video_id(song_path), "download")
            if item is None:
                return SlotAnswer()
            refusal = self._queue_manager.already_queued_message(song_path, item["title"])
            if refusal:
                queued = next(i for i in self._queue_manager.queue if i["file"] == song_path)
                self._remove(item)
                logging.warning(refusal)
                return self._already_held(queued, item["user"], refusal)
            # file first, then waiting: the item stays unplayable throughout
            item["file"] = song_path
            item["waiting"] = "processing"
            self._changed()
            return SlotAnswer()

    def _on_needs_pick(self, song_path: str) -> None:
        self._set_waiting(song_path, "pick")

    def _on_processing_queued(self, song_path: str) -> None:
        self._set_waiting(song_path, "processing")

    def _on_regen_queued(self, data: dict[str, Any]) -> None:
        """A pick queued as a repair: the held slot stops waiting for a pick."""
        self._set_waiting(data["song_path"], "processing")

    def _on_processing_complete(self, data: dict[str, Any]) -> None:
        self._release(data["song_path"])

    def _release(self, song_path: str) -> None:
        self._set_waiting(song_path, None)

    def _on_processing_error(self, data: dict[str, Any]) -> None:
        with self._queue_manager.lock:
            item = self._held(data["song_path"])
            # An already failed row ignores a repeat: settle() can follow the event.
            if item is None or item["waiting"] == "failed":
                return
            item["waiting"] = "failed"
            self._changed()
            logging.error("%s couldn't be processed", item["title"])

    def _drop(self, song_path: str) -> None:
        with self._queue_manager.lock:
            item = self._held(song_path)
            if item is not None:
                self._remove(item)

    def _on_download_error(self, data: dict[str, Any]) -> None:
        """A failed download keeps its slot, for a retry to bring back in place."""
        with self._queue_manager.lock:
            item = self._download_row(video_key(data["url"]), "download")
            if item is not None:
                item["waiting"] = "failed"
                self._changed()

    def _on_download_cancelled(self, data: dict[str, Any]) -> None:
        """A cancelled download, or a dismissed failed one, frees its slot."""
        with self._queue_manager.lock:
            item = self._download_row(video_key(data["url"]), "download", "failed")
            if item is not None:
                self._remove(item)
