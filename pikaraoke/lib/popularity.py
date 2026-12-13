"""How well known a library song is, from its YouTube view count."""

from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from pikaraoke.lib.genius_query import CJK
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.lib.youtube_dl import fetch_popularity

if TYPE_CHECKING:
    from pikaraoke.lib.events import EventSystem
    from pikaraoke.lib.karaoke_database import KaraokeDatabase

# What YouTube titles put between the artist and the title, as file names hold it: the
# downloader's filename-sanitization turns "|" into "_"
_ARTIST_SEPARATOR = re.compile(r" [-\u2013\u2014_] ")


def is_foreign_language(path: str) -> bool:
    """Whether a song's title is in Chinese, Japanese or Korean.

    Only the title part of the file name is read (after the first " - ", en or em dash, or
    " _ "), so an artist's native-script name on an English song (BTS 방탄소년단 - Butter)
    does not count. A name with no separator is read whole, artist included. A song in a
    Latin-script language is not caught.
    """
    name = SongManager.filename_from_path(path, tidy=False)
    title = _ARTIST_SEPARATOR.split(name, maxsplit=1)[-1]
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
    empty and is not tried again until the next startup (a deleted video would fail at every
    sync). The lookups are spaced out so YouTube sees one every few seconds.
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
        self._songs: queue.Queue[tuple[str, str]] = queue.Queue()  # (path, YouTube ID)
        self._pending: set[str] = set()  # queued or in flight
        self._failed: set[str] = set()  # failed this run
        self._lock = threading.Lock()
        # The download manager registers the row before the event, with the view count the
        # download printed, so the database alone says which songs still need a lookup
        events.on("song_downloaded", lambda _path: self._enqueue_missing())
        events.on("sync_finished", lambda *_: self._enqueue_missing())

    def start(self) -> None:
        """Start the worker and queue every song that has no view count yet."""
        threading.Thread(target=self._run, name="popularity-fill", daemon=True).start()
        self._enqueue_missing()

    def _enqueue_missing(self) -> None:
        for path, video_id in self._db.get_songs_missing_popularity():
            with self._lock:
                if path in self._pending or path in self._failed:
                    continue
                self._pending.add(path)
            self._songs.put((path, video_id))

    def _run(self) -> None:
        while True:
            path, video_id = self._songs.get()
            try:
                self._fill(path, video_id)
            except Exception:
                # The only worker: dying here would stop every later lookup until restart
                logging.exception(f"Popularity fill failed for {os.path.basename(path)}")
            finally:
                with self._lock:
                    self._pending.discard(path)
            self._sleep(self._spacing_s)
            if self._songs.empty():
                logging.info("Popularity fill: queue empty")

    def _fill(self, path: str, video_id: str) -> None:
        views = self._fetch(video_id)
        if views is None:
            with self._lock:
                self._failed.add(path)
            return
        self._db.set_popularity(path, views)
        logging.info(f"Popularity: {views:,} views ({os.path.basename(path)})")
