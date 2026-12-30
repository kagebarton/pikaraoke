"""Event-driven pipeline tracker for monitoring download + stem separation."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from pikaraoke.lib.download_manager import DownloadManager
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.library_regen import RegenJob
from pikaraoke.lib.library_status import song_status
from pikaraoke.lib.metadata_parser import extract_video_id
from pikaraoke.lib.processing_manager import ProcessingManager
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.lib.youtube_dl import video_id_from_url, video_key


class PipelineItem:
    """Represents a single song moving through the download/processing pipeline.

    ``kind`` is ``download`` (a song fetched through the app; cancelling or
    removing it deletes the song), ``regen`` (a library tool regenerating a
    song already in the library) or ``process`` (processing of a song already
    in the library). Regen and process rows never delete files.
    """

    def __init__(
        self,
        title: str,
        url: str,
        user: str,
        kind: str = "download",
        label: str | None = None,
    ) -> None:
        self.id: str = str(uuid.uuid4())
        self.title: str = title
        self.song_path: str | None = None
        self.url: str = url
        self.user: str = user
        self.kind: str = kind  # download | regen | process
        self.label: str | None = label  # the row's kind word, e.g. "Repair"
        self.regen_job: RegenJob | None = None  # kept so a failed regen can be retried
        self.finished_at: float | None = None  # time.time() at complete / error
        self.download_status: str = "pending"  # pending | active | complete | error
        # waiting | pending | active | complete | error | cancelling | needs_pick
        # (needs_pick: downloaded, and waiting for the admin to pick its lyrics)
        self.processing_status: str = "waiting"
        self.processing_phase: str | None = None
        self.error_message: str | None = None
        self.cancelling: bool = False
        # Lyric source + matcher combo recorded at processing completion
        # (e.g. "genius+joint", "srt+cue_align"). Surfaced in the
        # processing-page label so the lyric source is visible at a glance.
        self.lyric_method: str | None = None
        # Set at completion when the song looks poor (see library_status): how
        # many of its lines have no word timing.
        self.guessed: int | None = None
        self.line_count: int | None = None
        # Set at completion: the run timed an admin's word edit of its cue sheet.
        self.lyric_edited: bool = False

    @property
    def is_terminal(self) -> bool:
        """Finished one way or the other: nothing more will happen to this row."""
        return self.processing_status in ("complete", "error")


def _deletes_at_once(item: PipelineItem) -> bool:
    """A row Remove deletes straight away: nothing is processing its song to wind down."""
    return item.processing_status in ("complete", "error", "needs_pick")


class PipelineTracker:
    """Tracks songs through the download and stem-separation pipeline.

    Subscribes to manager events and derives status by reading live state
    from DownloadManager and ProcessingManager.
    """

    def __init__(
        self,
        download_manager: DownloadManager,
        processing_manager: ProcessingManager,
        song_manager: SongManager,
        events: EventSystem,
        on_change: Any | None = None,
    ) -> None:
        self._download_manager = download_manager
        self._processing_manager = processing_manager
        self._song_manager = song_manager
        self._events = events
        self._on_change = on_change
        self._items: list[PipelineItem] = []
        self._lock = threading.Lock()
        self._subscribe_events()

    def _subscribe_events(self) -> None:
        """Wire up event subscriptions."""
        self._events.on("download_queued", self._on_download_queued)
        self._events.on("song_downloaded", self._on_song_downloaded)
        self._events.on("download_error", self._on_download_error)
        self._events.on("regen_queued", self._on_regen_queued)
        self._events.on("processing_queued", self._on_processing_queued)
        self._events.on("needs_pick", self._on_needs_pick)
        self._events.on("processing_complete", self._on_processing_complete)
        self._events.on("processing_cancelled", self._on_processing_cancelled)
        self._events.on("processing_error", self._on_processing_error)
        self._events.on("processing_skipped", self._on_processing_skipped)
        self._events.on("song_deleted", self._on_song_deleted)
        self._events.on("pipeline_stage_changed", self._on_pipeline_stage_changed)

    def get_status(self) -> list[dict[str, Any]]:
        """Return enriched status for all pipeline items, in the order the page shows them.

        Derives processing status from ProcessingManager state and flips
        the active download status by reading DownloadManager.active_url.
        Includes an ``actions`` list per item so the client doesn't have
        to re-derive which buttons to show. Each row also carries its
        ``group`` and, in the active group, its queue ``position`` (see
        :meth:`_in_display_order`). The caller gates access: the page is the
        admin's.
        """
        with self._lock:
            active_job = self._processing_manager.get_active_job()
            active_phase = self._processing_manager.get_active_phase()
            active_elapsed_s = self._processing_manager.get_active_elapsed_s()
            pending_jobs = list(self._processing_manager.pending_jobs)
            active_url = self._download_manager.active_url

            rows = []
            for item in self._items:
                if active_url == item.url and item.download_status == "pending":
                    item.download_status = "active"
                self._derive_processing_status(item, active_job, active_phase, pending_jobs)
                running = item.song_path is not None and item.song_path == active_job
                elapsed_s = active_elapsed_s if running and item.finished_at is None else None
                rows.append((item, self._item_to_dict(item, elapsed_s)))

            return self._in_display_order(rows, active_job, pending_jobs)

    @staticmethod
    def _derive_processing_status(
        item: PipelineItem,
        active_job: str | None,
        active_phase: str | None,
        pending_jobs: list[str],
    ) -> None:
        """Set the item's processing status and phase from the manager's live state."""
        # Cancelling overrides all other processing status
        if item.cancelling:
            item.processing_status = "cancelling"
            # A running job keeps its step lit while it stops; one that never ran has none.
            running = item.song_path is not None and item.song_path == active_job
            item.processing_phase = active_phase if running else None
            return

        # A row its complete or error event finished keeps that status:
        # the manager names the job as running until it has cleaned up.
        if item.finished_at is not None:
            return

        if item.song_path is None:
            # Download not yet complete (a failed one has finished above)
            item.processing_status = "waiting"
            item.processing_phase = None
        elif active_job == item.song_path:
            item.processing_status = "active"
            item.processing_phase = active_phase
        elif item.song_path in pending_jobs:
            item.processing_status = "pending"
            item.processing_phase = None
        else:
            # Download complete and not in processing queues
            # Preserve "complete"/"error"/"needs_pick" already set by events
            if item.processing_status not in ("complete", "error", "needs_pick"):
                item.processing_status = "complete"
            item.processing_phase = None

    @staticmethod
    def _in_display_order(
        rows: list[tuple[PipelineItem, dict[str, Any]]],
        active_job: str | None,
        pending_jobs: list[str],
    ) -> list[dict[str, Any]]:
        """Sort rows for display and stamp each with its ``group`` and ``position``.

        Groups come in this order, each sorted as described:

        - ``active``: the running job; the download in progress; downloads
          waiting to start, in the order they were added; then songs waiting
          for processing in the order the manager will run them (the download
          lane, which holds downloads and process rows, before the regen lane).
          Every active row but the running one gets a ``position`` from 1.
        - ``attention``: downloads and jobs that failed, newest first, and the
          songs waiting for a lyrics pick.
        - ``finished``: complete rows, newest first.
        """

        def group_of(item: PipelineItem) -> str:
            if item.processing_status in ("error", "needs_pick"):
                return "attention"
            return "finished" if item.processing_status == "complete" else "active"

        def is_running(item: PipelineItem) -> bool:
            return item.cancelling or (item.song_path is not None and item.song_path == active_job)

        def active_rank(item: PipelineItem) -> tuple[int, int]:
            """(step, queue order); equal ranks keep the order the rows were added."""
            if is_running(item):
                return 0, 0
            if item.download_status == "active":
                return 1, 0
            if item.download_status == "pending":
                return 2, 0
            queued = pending_jobs.index(item.song_path) if item.song_path in pending_jobs else 0
            return (4 if item.kind == "regen" else 3), queued

        groups: dict[str, list[tuple[PipelineItem, dict[str, Any]]]] = {
            "active": [],
            "attention": [],
            "finished": [],
        }
        for item, result in rows:
            groups[group_of(item)].append((item, result))

        ordered = []
        for group, members in groups.items():
            if group == "active":
                members.sort(key=lambda member: active_rank(member[0]))
            else:
                members.sort(key=lambda member: -(member[0].finished_at or 0.0))
            position = 0
            for item, result in members:
                result["group"] = group
                result["position"] = None
                if group == "active" and not is_running(item):
                    position += 1
                    result["position"] = position
                ordered.append(result)
        return ordered

    def cancel(self, item_id: str) -> bool:
        """Cancel an in-progress download or processing job.

        Cancelling a processing job (pending or active) of a ``download`` item
        also deletes the downloaded song file from the library so the user
        starts clean. A ``regen`` or ``process`` item is a song already in the
        library: its file is never touched.
        File I/O and the ``download_cancelled`` and ``processing_cancelled`` emits
        (QueueHold frees the slot) are done outside the lock to avoid blocking
        get_status().
        """
        song_to_delete: str | None = None
        cancelled_download_url: str | None = None
        cancelled_song: str | None = None
        notify = False
        with self._lock:
            item = self._find_item(item_id)
            if item is None:
                logging.warning("Cancel: item not found (id=%s)", item_id)
                return False

            if item.cancelling:
                logging.debug("Cancel: item already cancelling (id=%s)", item_id)
                return False

            if item.download_status == "active":
                logging.info(
                    "Cancel: aborting active download for '%s' (url=%s)", item.title, item.url
                )
                self._download_manager.cancel_active_download(item.url)
                cancelled_download_url = item.url
                self._remove_item(item_id)
                notify = True
            elif item.download_status == "pending":
                logging.info(
                    "Cancel: removing pending download for '%s' (url=%s)", item.title, item.url
                )
                self._download_manager.cancel_pending_download(item.url)
                cancelled_download_url = item.url
                self._remove_item(item_id)
                notify = True
            elif item.song_path and item.processing_status == "pending":
                logging.info(
                    "Cancel: removing pending processing job for '%s' (%s): %s",
                    item.title,
                    item.kind,
                    item.song_path,
                )
                self._processing_manager.cancel_pending(item.song_path)
                cancelled_song = item.song_path
                if item.kind == "download":
                    # The next attempt starts clean.
                    song_to_delete = item.song_path
                self._remove_item(item_id)
                notify = True
            elif item.song_path and item.processing_status == "active":
                # Delayed cancel: worker finishes current separation before
                # stopping (preserves loaded model). Mark as cancelling so the
                # UI shows the amber pulse until the pipeline exits.
                # _on_processing_cancelled handles item removal + song deletion
                # once the orchestrator emits the event.
                logging.info(
                    "Cancel: requesting cancellation of active processing for '%s'",
                    item.title,
                )
                self._processing_manager.cancel_active(item.song_path)
                item.cancelling = True
                notify = True
            else:
                logging.warning(
                    "Cancel: no cancellable state for '%s' "
                    "(download_status=%s, processing_status=%s)",
                    item.title,
                    item.download_status,
                    item.processing_status,
                )
                return False

        # File I/O outside the lock — song_manager.delete() does DB + disk ops
        # that must not block get_status() callers waiting on _lock.
        if song_to_delete:
            self._delete_song(song_to_delete)
        if cancelled_song:
            self._events.emit("processing_cancelled", cancelled_song)
        if cancelled_download_url:
            self._events.emit("download_cancelled", {"url": cancelled_download_url})
        if notify:
            self._notify_change()
        return True

    def remove(self, item_id: str) -> bool:
        """Remove a ``download`` row still running: cancel it, and the cancel deletes its song.

        A row nothing is processing is not removed here: its song is deleted
        like any library song (:meth:`song_removed_at_once`). That includes a row
        that finished after the caller last looked, which returns False.
        A ``regen`` or ``process`` row is a song already in the library
        (use :meth:`dismiss` to drop the row).
        """
        with self._lock:
            item = self._find_item(item_id)
            if item is None or item.kind != "download" or _deletes_at_once(item):
                return False
        return self.cancel(item_id)

    def song_removed_at_once(self, item_id: str) -> str | None:
        """The song of a ``download`` row nothing is processing, else None.

        Remove deletes it like any library delete, refusal and hold included
        (``song_held_for_change``); ``song_deleted`` then drops its rows. A row
        still running goes to :meth:`remove` instead, and its job has the song.
        """
        with self._lock:
            item = self._find_item(item_id)
            if item is None or item.kind != "download" or item.cancelling:
                return None
            return item.song_path if _deletes_at_once(item) else None

    def dismiss(self, item_id: str) -> bool:
        """Drop a finished row from the list. Never touches files.

        A failed download's queue row goes with it (``download_cancelled``).
        """
        with self._lock:
            item = self._find_item(item_id)
            if item is None or not item.is_terminal:
                return False
            removed = self._remove_item(item_id)
        if removed:
            if item.download_status == "error":
                self._events.emit("download_cancelled", {"url": item.url})
            self._notify_change()
        return removed

    def retry(self, item_id: str) -> bool:
        """Run a failed item again.

        A failed download is downloaded again, as a new row: its queue row, if it
        still has one, waits again (QueueHold), and no new one is made. A
        ``regen`` item queues its job again as a new row; any other item goes
        back to ``waiting`` with its error cleared and is queued for processing.
        False when the item isn't a failed one, or the video is already waiting
        to download, or the song is already queued or its files are in use (the
        item fails again, saying so).
        """
        with self._lock:
            item = self._find_item(item_id)
            if item is None or item.processing_status != "error":
                return False
            download_failed = item.download_status == "error"
            if not download_failed and item.song_path is None:
                return False
            song_path = item.song_path
            regen_job = item.regen_job  # only regen rows carry one
            if not download_failed and regen_job is None:
                item.processing_status = "waiting"
                item.processing_phase = None
                item.error_message = None
                item.finished_at = None

        # Outside the lock: queueing emits events that this tracker handles.
        if download_failed:
            return self._download_manager.queue_download(item.url, user=item.user, title=item.title)
        if regen_job is not None:
            return self._processing_manager.enqueue_regen(regen_job)
        queued = self._processing_manager.enqueue(song_path)
        self._notify_change()
        return queued

    def rename_user(self, old: str, new: str) -> None:
        """Move every row of ``old`` to ``new``, so its rows show the new name."""
        with self._lock:
            moved = [item for item in self._items if item.user == old]
            for item in moved:
                item.user = new
        if moved:
            self._notify_change()

    def song_renamed(self, old_path: str, new_path: str) -> None:
        """Move a renamed song's rows to its new path, so their actions still reach it."""
        title = SongManager.filename_from_path(new_path)
        with self._lock:
            moved = [item for item in self._items if item.song_path == old_path]
            for item in moved:
                item.song_path = new_path
                item.title = title
                if item.regen_job is not None:
                    item.regen_job = item.regen_job.renamed(Path(new_path))
        if moved:
            self._notify_change()

    def tracked_paths(self) -> set[str]:
        """Song paths that have a row, finished or not."""
        with self._lock:
            return {item.song_path for item in self._items if item.song_path}

    def clear_finished(self) -> int:
        """Drop every completed row; returns how many went. Never touches files."""
        with self._lock:
            before = len(self._items)
            self._items = [item for item in self._items if item.processing_status != "complete"]
            cleared = before - len(self._items)
        if cleared:
            self._notify_change()
        return cleared

    # -- Event handlers -----------------------------------------------------

    def _on_download_queued(self, data: dict[str, Any]) -> None:
        item = PipelineItem(
            title=data["title"],
            url=data["video_url"],
            user=data["user"],
        )
        key = video_key(item.url)
        with self._lock:
            # A video downloading again replaces the row its failed download left
            self._items = [
                i
                for i in self._items
                if not (i.download_status == "error" and video_key(i.url) == key)
            ]
            self._items.append(item)
        self._notify_change()

    def _on_song_downloaded(self, song_path: str) -> None:
        path_id = extract_video_id(song_path)
        with self._lock:
            for item in self._items:
                if item.download_status not in ("pending", "active"):
                    continue
                url_id = video_id_from_url(item.url)
                if path_id and url_id and path_id == url_id:
                    item.song_path = song_path
                    item.download_status = "complete"
                    break
        self._notify_change()

    def _on_download_error(self, data: dict[str, Any]) -> None:
        url = data.get("url", "")
        with self._lock:
            for item in self._items:
                if item.url == url and item.download_status in ("pending", "active"):
                    item.download_status = "error"
                    item.processing_status = "error"
                    item.error_message = data.get("error", "Unknown error")
                    item.finished_at = time.time()
                    break
        self._notify_change()

    def _on_regen_queued(self, data: dict[str, Any]) -> None:
        """A library tool queued a regen job: it takes over every row the song has.

        ``enqueue_regen`` refuses a song any job has, so a row still unfinished here is one waiting
        for a pick, and its job is this one. The regen of a download's pick, or its retry, stays
        that download's row: its requester, and cancel or Remove deleting the song, as a Genius
        pick's row does.
        """
        song_path = data["song_path"]
        item = PipelineItem(
            title=SongManager.filename_from_path(song_path),
            url="",
            user="",
            kind="regen",
            label=data["label"],
        )
        item.song_path = song_path
        item.download_status = "complete"
        item.regen_job = data["job"]
        with self._lock:
            download = next(
                (
                    i
                    for i in self._items
                    if i.song_path == song_path
                    and i.kind == "download"
                    and (not i.is_terminal or i.regen_job is not None)
                ),
                None,
            )
            if download is not None:
                item.kind, item.url, item.user = "download", download.url, download.user
            self._items = [i for i in self._items if i.song_path != song_path]
            self._items.append(item)
        self._notify_change()

    def _on_processing_queued(self, song_path: str) -> None:
        """A song was queued for processing: a song with no live row gets a ``process`` row.

        A download already has its row (the tracker hears ``song_downloaded``
        first), and a retried item is back in flight, so neither adds one. A
        row that waited for a lyrics pick goes back to waiting: its pick
        queued it. A status read between those and this event finds the song
        neither running nor waiting and calls its row complete; no complete
        event stamped that row, so it goes back to waiting as this run's row.
        """
        with self._lock:
            unfinished = self._find_unfinished(song_path)
            if unfinished is not None:
                if unfinished.processing_status == "needs_pick":
                    unfinished.processing_status = "waiting"
                return
            called_complete = self._find_called_complete(song_path)
            if called_complete is not None:
                called_complete.processing_status = "waiting"
            else:
                self._drop_terminal_items(song_path)
                item = PipelineItem(
                    title=SongManager.filename_from_path(song_path),
                    url="",
                    user="",
                    kind="process",
                    label="Process",
                )
                item.song_path = song_path
                item.download_status = "complete"
                self._items.append(item)
        self._notify_change()

    def _on_needs_pick(self, song_path: str) -> None:
        """A download has no usable caption: its row waits for the admin to pick lyrics.

        A song with no row (an unprocessed one from a playlist, or one listed
        before a restart) is shown by the Attention list instead. A status read
        while the caption was checked finds the song neither running nor
        waiting and calls its row complete; that row waits for the pick too.
        """
        with self._lock:
            item = self._find_unfinished(song_path) or self._find_called_complete(song_path)
            if item is not None:
                item.processing_status = "needs_pick"
                item.processing_phase = None
        self._notify_change()

    def _on_processing_complete(self, data: dict[str, Any]) -> None:
        song_path = data["song_path"]
        lyric_method = data.get("lyric_method")
        poor, edited = self._finished_status(song_path)  # reads the new bundle; outside the lock
        with self._lock:
            item = self._find_unfinished(song_path)
            if item is not None:
                item.processing_status = "complete"
                item.processing_phase = None
                item.cancelling = False  # a cancel that came too late
                item.finished_at = time.time()
                if lyric_method is not None:
                    item.lyric_method = lyric_method
                item.lyric_edited = edited
                if poor is not None:
                    item.guessed, item.line_count = poor
        self._notify_change()

    def _on_processing_cancelled(self, song_path: str) -> None:
        should_delete = False
        with self._lock:
            for item in self._items:
                if item.song_path == song_path and item.cancelling:
                    self._items.remove(item)
                    # Only a download's file is the tracker's to delete.
                    should_delete = item.kind == "download"
                    break
        # File I/O outside the lock — song_manager.delete() does DB + disk ops
        # that must not block get_status() callers waiting on _lock.
        if should_delete:
            self._delete_song(song_path)
        self._notify_change()

    def _on_processing_error(self, data: dict[str, Any]) -> None:
        song_path = data.get("song_path", "")
        with self._lock:
            item = self._find_unfinished(song_path)
            if item is not None:
                item.processing_status = "error"
                item.processing_phase = None
                item.cancelling = False  # get_status shows a cancelling row as nothing else
                item.error_message = data.get("error", "Unknown error")
                item.finished_at = time.time()
        self._notify_change()

    def _on_song_deleted(self, song_path: str) -> None:
        with self._lock:
            self._items = [item for item in self._items if item.song_path != song_path]
        self._notify_change()

    def _on_processing_skipped(self, song_path: str) -> None:
        """Remove the item from the in-flight set when blocked-words filter rejects it.

        Without this handler the rejected song's badge never clears.
        """
        with self._lock:
            self._items = [item for item in self._items if item.song_path != song_path]
        self._notify_change()

    def _on_pipeline_stage_changed(self) -> None:
        """Push an update when the pipeline transitions between stages.

        The actual phase value is read live by get_status() from
        ProcessingManager.get_active_phase(), so this handler just
        fires _notify_change to trigger a push-driven re-render.
        """
        self._notify_change()

    # -- Internal helpers ---------------------------------------------------

    def _notify_change(self) -> None:
        """Fire the on_change callback (if configured) to push updates to clients."""
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:
                logging.debug("pipeline_tracker on_change callback failed", exc_info=True)

    @staticmethod
    def _finished_status(song_path: str) -> tuple[tuple[int, int] | None, bool]:
        """``(poor, edited)`` for a song whose run just finished, from its new bundle.

        ``poor`` is ``(guessed, line_count)`` when the song looks poor, else None.
        ``edited`` is whether the run timed an admin's word edit of its cue sheet.

        Never raises: an exception from an event handler would reach the
        manager and fail a job that had just succeeded.
        """
        try:
            # poor and guessed do arithmetic on the bundle's counts, so they stay inside too
            status = song_status(Path(song_path))
            poor = (status.guessed, status.line_count) if status.poor else None
            return poor, status.edited
        except (OSError, ValueError, TypeError, AttributeError) as e:
            logging.warning("Could not read the bundle of %s: %s", song_path, e)
            return None, False

    def _delete_song(self, song_path: str) -> None:
        """Delete song file from library. Must be called outside _lock."""
        try:
            self._song_manager.delete(song_path)
        except Exception as e:
            logging.warning(f"Failed to delete cancelled song {song_path}: {e}")

    def _find_item(self, item_id: str) -> PipelineItem | None:
        for item in self._items:
            if item.id == item_id:
                return item
        return None

    def _find_unfinished(self, song_path: str) -> PipelineItem | None:
        """The first row for ``song_path`` that hasn't finished (caller holds _lock)."""
        for item in self._items:
            if item.song_path == song_path and not item.is_terminal:
                return item
        return None

    def _find_called_complete(self, song_path: str) -> PipelineItem | None:
        """The row a status read called complete before any event finished it (caller holds _lock).

        A read between a song landing and its job being queued, or listed for a
        pick, finds the song neither running nor waiting. No complete event
        stamped that row, so it has no ``finished_at``.
        """
        for item in self._items:
            if (
                item.song_path == song_path
                and item.processing_status == "complete"
                and item.finished_at is None
            ):
                return item
        return None

    def _drop_terminal_items(self, song_path: str) -> None:
        """Drop finished rows for ``song_path`` so a new run starts a fresh row (caller holds _lock)."""
        self._items = [
            item for item in self._items if item.song_path != song_path or not item.is_terminal
        ]

    def _remove_item(self, item_id: str) -> bool:
        initial_len = len(self._items)
        self._items = [item for item in self._items if item.id != item_id]
        return len(self._items) < initial_len

    @staticmethod
    def _item_to_dict(item: PipelineItem, elapsed_s: float | None = None) -> dict[str, Any]:
        is_download = item.kind == "download"

        # --- Compute allowed actions (the client does not re-derive them) ---
        actions: list[str] = []

        # Nothing can be done while cancellation is in flight
        if not item.cancelling:
            # Cancel: available when download or processing is in progress
            if item.download_status in ("active", "pending") or item.processing_status in (
                "active",
                "pending",
            ):
                actions.append("cancel")
            # Remove deletes the song, so only a download that has a file offers it.
            if is_download and item.song_path:
                actions.append("remove")
            # Dismiss drops a finished row and touches no file.
            if item.is_terminal:
                actions.append("dismiss")
            # Retry: the download failed, or processing failed on a song in the library.
            if item.processing_status == "error" and (
                item.song_path or item.download_status == "error"
            ):
                actions.append("retry")
            # Pick: the song has no usable caption; its lyrics need choosing.
            if item.processing_status == "needs_pick":
                actions.append("pick")
            if item.song_path:
                actions.append("song_info")

        return {
            "id": item.id,
            "title": item.title,
            "song_path": item.song_path,
            "url": item.url,
            "user": item.user,
            "kind": item.kind,
            "label": item.label,
            "download_status": item.download_status,
            "processing_status": item.processing_status,
            "processing_phase": item.processing_phase,
            "error_message": item.error_message,
            "actions": actions,
            "lyric_method": item.lyric_method,
            "edited": item.lyric_edited,
            "guessed": item.guessed,
            "line_count": item.line_count,
            "finished_ago_s": (
                time.time() - item.finished_at if item.finished_at is not None else None
            ),
            "elapsed_s": elapsed_s,
        }
