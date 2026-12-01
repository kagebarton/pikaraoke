"""How well known a library song is, from its YouTube view count."""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from pikaraoke.lib.genius_query import CJK
from pikaraoke.lib.metadata_parser import extract_youtube_id
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.lib.youtube_dl import fetch_popularity

if TYPE_CHECKING:
    from pikaraoke.lib.events import EventSystem
    from pikaraoke.lib.karaoke_database import KaraokeDatabase


def is_foreign_language(path: str) -> bool:
    """Whether a song's title is in Chinese, Japanese or Korean.

    Only the title part of the file name is read (after the first " - "), so an artist's
    native-script name on an English song (BTS 방탄소년단 - Butter) does not count. A song in a
    Latin-script language is not caught.
    """
    name = SongManager.filename_from_path(path, tidy=False)
    title = name.partition(" - ")[2] or name
    return CJK.search(title) is not None


def well_known(paths: Iterable[str], popularity: dict[str, int], min_views: int) -> list[str]:
    """The given library songs with at least `min_views` views that are not foreign-language.

    A song with no view count is left out, so is a path not in `paths` (a deleted file whose
    row lingers in `popularity`).
    """
    return [
        path
        for path in paths
        if path in popularity and popularity[path] >= min_views and not is_foreign_language(path)
    ]


class PopularityFiller:
    """Looks up each library song's view count in the background, one lookup at a time.

    Fills every song with a YouTube ID and no view count: at startup, after each library sync
    and after each download. The count is read once and never refreshed. A failed lookup stays
    empty and is tried again at the next startup or sync. The lookups are spaced out so YouTube
    sees one every few seconds.
    """

    def __init__(
        self,
        db: KaraokeDatabase,
        events: EventSystem,
        fetch: Callable[[str], int | None] = fetch_popularity,
        spacing_s: float = 4.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._db = db
        self._fetch = fetch
        self._spacing_s = spacing_s
        self._sleep = sleep
        self._paths: queue.Queue[str] = queue.Queue()
        self._pending: set[str] = set()  # queued or in flight
        self._lock = threading.Lock()
        events.on("song_downloaded", self._enqueue)
        events.on("sync_finished", self._enqueue_missing)

    def start(self) -> None:
        """Start the worker and queue every song that has no view count yet."""
        threading.Thread(target=self._run, name="popularity-fill", daemon=True).start()
        self._enqueue_missing()

    def _enqueue(self, path: str) -> None:
        with self._lock:
            if path in self._pending:
                return
            self._pending.add(path)
        self._paths.put(path)

    def _enqueue_missing(self) -> None:
        for path in self._db.get_paths_missing_popularity():
            self._enqueue(path)

    def _run(self) -> None:
        while True:
            path = self._paths.get()
            try:
                self._fill(path)
            finally:
                with self._lock:
                    self._pending.discard(path)
            if self._paths.empty():
                logging.info("Popularity fill: queue empty")

    def _fill(self, path: str) -> None:
        video_id = extract_youtube_id(path)
        if video_id is None:
            return
        views = self._fetch(video_id)
        if views is not None:
            self._db.set_popularity(path, views)
            logging.info(f"Popularity: {views:,} views ({os.path.basename(path)})")
        self._sleep(self._spacing_s)
