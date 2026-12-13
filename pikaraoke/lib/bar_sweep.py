"""Detects black bars on each library video in the background."""

from __future__ import annotations

import logging
import os
import threading
from collections import deque
from collections.abc import Callable
from pathlib import Path

from pikaraoke.lib import bar_detect
from pikaraoke.lib.bar_detect import DETECTOR_VERSION, BarDetectError, Detection
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.karaoke_database import KaraokeDatabase
from pikaraoke.lib.library_regen import VIDEO_EXTS

# The TV's shape, for the log line only: "worth cropping" depends on the window, and the
# window is not known until a song plays.
_TV_WINDOW = (1920, 1080)


class BarSweep:
    """Scans library videos for black bars one at a time, storing each result.

    Fills every video row with no result or a result from an older detector: at startup, after
    each library sync and after each download. It is not a ProcessingManager job and takes no
    hold, because it only reads the video and writes its own two columns; a hold would make the
    queue refuse a regen or rename mid-sweep. A video ffmpeg cannot read stores nothing and is
    retried at the next sync or download; one that was read but has no usable box stores ''
    and is not retried until the detector version goes up. A new download goes to the front of
    the line, ahead of a startup or sync backlog.
    """

    def __init__(
        self,
        db: KaraokeDatabase,
        events: EventSystem,
        detect: Callable[[Path], Detection | None] = bar_detect.detect,
    ) -> None:
        self._db = db
        self._detect = detect
        self._formats = {ext.lstrip(".") for ext in VIDEO_EXTS}
        self._lock = threading.Lock()
        self._work = threading.Condition(self._lock)
        self._songs: deque[str] = deque()  # next to scan on the left
        self._pending: set[str] = set()  # queued or in flight
        self._rescan: set[str] = set()  # in-flight paths downloaded over since they were queued
        self._counts = {"scanned": 0, "croppable": 0, "undecided": 0, "unreadable": 0}
        events.on("song_downloaded", self._on_song_downloaded)
        events.on("sync_finished", lambda *_: self._enqueue_missing())

    def start(self) -> None:
        """Start the worker and queue every video that needs a scan."""
        threading.Thread(target=self._run, name="bar-sweep", daemon=True).start()
        self._enqueue_missing()

    def _on_song_downloaded(self, path: str) -> None:
        # A download over an existing file keeps its row, whose resolution may differ now. If its
        # scan is under way, that scan may have read the old file, so it runs again afterwards.
        # One still waiting has not read anything yet, so it only moves up the line.
        with self._lock:
            if path in self._songs:
                self._songs.remove(path)
                self._songs.appendleft(path)
            elif path in self._pending:
                self._rescan.add(path)
        self._db.clear_video_crop(path)
        self._enqueue_missing(first=path)

    def _enqueue_missing(self, first: str | None = None) -> None:
        """Queue every row needing a scan; `first`, if among them, goes ahead of the line."""
        for path in self._db.get_songs_needing_crop_scan(DETECTOR_VERSION, self._formats):
            with self._work:
                if path in self._pending:
                    continue
                self._pending.add(path)
                if path == first:
                    self._songs.appendleft(path)
                else:
                    self._songs.append(path)
                self._work.notify()

    def _run(self) -> None:
        while True:
            with self._work:
                while not self._songs:
                    self._work.wait()
                path = self._songs.popleft()
            try:
                self._scan(path)
            except Exception:
                # The only worker: dying here would stop every later scan until restart
                logging.exception(f"Bar sweep failed for {os.path.basename(path)}")
            with self._work:
                again = path in self._rescan
                self._rescan.discard(path)
                if again:
                    # Still pending, so nothing else queues it; a download goes first
                    self._songs.appendleft(path)
                    self._work.notify()
                else:
                    self._pending.discard(path)
                idle = not self._songs
            if idle:
                self._log_counts()

    def _scan(self, path: str) -> None:
        try:
            detection = self._detect(Path(path))
        except BarDetectError as exc:
            logging.warning(f"Could not read {os.path.basename(path)} for black bars: {exc}")
            self._counts["unreadable"] += 1
            return
        # A row renamed or deleted meanwhile is simply not matched by the update
        self._db.set_video_crop(path, detection.to_db() if detection else "", DETECTOR_VERSION)
        self._counts["scanned"] += 1
        if detection is None:
            self._counts["undecided"] += 1
        elif bar_detect.video_crop(detection, *_TV_WINDOW):
            self._counts["croppable"] += 1

    def _log_counts(self) -> None:
        counts, self._counts = self._counts, dict.fromkeys(self._counts, 0)
        logging.info(
            f"Bar sweep: {counts['scanned']} scanned, {counts['croppable']} worth cropping, "
            f"{counts['undecided']} could not decide, {counts['unreadable']} unreadable"
        )
