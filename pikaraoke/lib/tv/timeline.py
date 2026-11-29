"""What the TV screens need to know about time: the countdown before each song, and the song's
play clock.

The run loop and the playback controller tell the timeline when things happen; the overlay thread
reads ``snapshot()`` for every frame. Times are stored as deadlines and start points on a
monotonic clock and turned into seconds only in the snapshot, so a frame never sees a
half-updated countdown.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable


def mmss(seconds: int) -> str:
    """``seconds`` as m:ss, the way every TV clock and countdown writes it."""
    return f"{seconds // 60}:{seconds % 60:02d}"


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
    started: bool = False  # the song has loaded and is playing; false while it loads
    play_s: float = 0.0  # seconds the song has played since it started or was restarted


class TvTimeline:
    """The countdown and the play clock, shared by the run loop, playback and the overlay thread."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._countdown: tuple[str, float, float] | None = None  # key, deadline, seconds
        self._started = False
        self._played = 0.0  # playing seconds banked when the play clock last stopped
        self._running_since: float | None = None  # when the play clock last started; None if not

    def start_countdown(self, key: str, seconds: float) -> None:
        """Count ``seconds`` down for the song ``key`` names, replacing any countdown running."""
        with self._lock:
            self._countdown = (key, self._clock() + seconds, seconds)

    def clear_countdown(self) -> None:
        with self._lock:
            self._countdown = None

    def song_started(self) -> None:
        """The song has loaded and plays: the play clock starts from zero."""
        with self._lock:
            self._started = True
            self._played = 0.0
            self._running_since = self._clock()

    def paused(self) -> None:
        """Stop the play clock, keeping what it has counted."""
        with self._lock:
            if self._running_since is not None:
                self._played += self._clock() - self._running_since
                self._running_since = None

    def resumed(self) -> None:
        """Start the play clock again after a pause."""
        with self._lock:
            if self._started and self._running_since is None:
                self._running_since = self._clock()

    def restarted(self) -> None:
        """The song starts over, and so does its play clock; a restart also unpauses."""
        with self._lock:
            self._played = 0.0
            self._running_since = self._clock()

    def song_cleared(self) -> None:
        """No song is playing or loading any more."""
        with self._lock:
            self._started = False
            self._played = 0.0
            self._running_since = None

    def snapshot(self) -> TimelineSnapshot:
        with self._lock:
            countdown = self._countdown
            now = self._clock()
            started = self._started
            running = 0.0 if self._running_since is None else now - self._running_since
            play_s = self._played + running
        if countdown is None:
            return TimelineSnapshot(started=started, play_s=play_s)
        key, deadline, seconds = countdown
        return TimelineSnapshot(
            countdown_key=key,
            countdown_left=max(0.0, deadline - now),
            countdown_s=seconds,
            started=started,
            play_s=play_s,
        )
