"""What the TV screens need to know about time: the countdown before each song, the song's play
clock, and the settings row that grows under the compact card when the key or vocals change.

The run loop and the playback controller tell the timeline when things happen; the overlay thread
reads ``snapshot()`` for every frame. Times are stored as deadlines and start points on a
monotonic clock and turned into seconds only in the snapshot, so a frame never sees a
half-updated countdown.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Literal

# The settings row grows over ROW_S, holds ROW_HOLD_S from the last change, and shrinks over ROW_S.
# Its progress moves in ROW_STEPS steps (one per 50 ms, like every fade) so frames are few and exact.
ROW_S = 0.4
ROW_HOLD_S = 4.0
ROW_STEPS = 8

Setting = Literal["key", "vocals"]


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
    row_progress: float = 0.0  # how far the settings row has grown, 0-1, in steps of 1/ROW_STEPS
    row_changed: Setting | None = None  # which setting changed last while the row is up, else None


class TvTimeline:
    """The countdown and the play clock, shared by the run loop, playback and the overlay thread."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._countdown: tuple[str, float, float] | None = None  # key, deadline, seconds
        self._started = False
        self._played = 0.0  # playing seconds banked when the play clock last stopped
        self._running_since: float | None = None  # when the play clock last started; None if not
        # The row: grown from _row_since (back-dated when it grew from partway), held until
        # _row_hold_until, then shrunk. _row_changed is the setting the highlight is on.
        self._row_since = 0.0
        self._row_hold_until = 0.0
        self._row_changed: Setting | None = None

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
            self._row_changed = None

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

    def setting_changed(self, which: Setting) -> None:
        """The key or the vocal level changed: the row grows, or grows on from where it is.

        Each further change holds the row another ROW_HOLD_S, and one made while it shrinks turns
        it back to growing from the progress it has.
        """
        with self._lock:
            now = self._clock()
            progress, _ = self._row(now)
            self._row_since = now - progress * ROW_S
            self._row_hold_until = now + ROW_HOLD_S
            self._row_changed = which

    def song_cleared(self) -> None:
        """No song is playing or loading any more."""
        with self._lock:
            self._started = False
            self._played = 0.0
            self._running_since = None
            self._row_changed = None

    def _row(self, now: float) -> tuple[float, Setting | None]:
        """(how far the row has grown, 0-1 and not yet stepped, and its setting; None once gone)."""
        if self._row_changed is None:
            return 0.0, None
        if now <= self._row_hold_until:
            return min(1.0, (now - self._row_since) / ROW_S), self._row_changed
        progress = 1.0 - (now - self._row_hold_until) / ROW_S
        return (progress, self._row_changed) if progress > 0 else (0.0, None)

    def snapshot(self) -> TimelineSnapshot:
        with self._lock:
            countdown = self._countdown
            now = self._clock()
            started = self._started
            running = 0.0 if self._running_since is None else now - self._running_since
            play_s = self._played + running
            progress, changed = self._row(now)
        row_progress = round(progress * ROW_STEPS) / ROW_STEPS
        if countdown is None:
            return TimelineSnapshot(
                started=started, play_s=play_s, row_progress=row_progress, row_changed=changed
            )
        key, deadline, seconds = countdown
        return TimelineSnapshot(
            countdown_key=key,
            countdown_left=max(0.0, deadline - now),
            countdown_s=seconds,
            started=started,
            play_s=play_s,
            row_progress=row_progress,
            row_changed=changed,
        )
