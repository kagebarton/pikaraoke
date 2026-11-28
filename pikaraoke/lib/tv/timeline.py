"""What the TV screens need to know about time: the countdown before each song.

The run loop and the playback controller tell the timeline when things happen; the overlay thread
reads ``snapshot()`` for every frame. Times are stored as deadlines on a monotonic clock and
turned into seconds only in the snapshot, so a frame never sees a half-updated countdown.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable


def song_key(item: dict[str, Any]) -> str:
    """Which song a queue item is, for the countdown and the layer that shows it.

    A file is queued once, so it names the song. The singer counts too: when a guest is renamed
    the next song shows under a new name, so the screen crossfades to it and the countdown starts
    over.
    """
    return f"{item['file']}:{item['user']}"


@dataclass(frozen=True)
class TimelineSnapshot:
    """The timeline as one frame sees it."""

    countdown_key: str | None = None  # which song the countdown is for; None when none runs
    countdown_left: float = 0.0  # seconds until it runs out
    countdown_s: float = 0.0  # how long it was set for


class TvTimeline:
    """The countdown before the next song, shared by the run loop and the overlay thread."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._countdown: tuple[str, float, float] | None = None  # key, deadline, seconds

    def start_countdown(self, key: str, seconds: float) -> None:
        """Count ``seconds`` down for the song ``key`` names, replacing any countdown running."""
        with self._lock:
            self._countdown = (key, self._clock() + seconds, seconds)

    def clear_countdown(self) -> None:
        with self._lock:
            self._countdown = None

    def snapshot(self) -> TimelineSnapshot:
        with self._lock:
            countdown = self._countdown
            now = self._clock()
        if countdown is None:
            return TimelineSnapshot()
        key, deadline, seconds = countdown
        return TimelineSnapshot(
            countdown_key=key, countdown_left=max(0.0, deadline - now), countdown_s=seconds
        )
