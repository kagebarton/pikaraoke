"""What the TV screens need to know about time: the countdown before each song, the song's play
clock, the settings row that grows under the compact card when the key or vocals change, and the
two ends of a song's fade through black.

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

from pikaraoke.lib.tv.layer import STEP_S

# The settings row grows over ROW_S, holds ROW_HOLD_S from the last change, and shrinks over ROW_S.
# Its progress moves one step per STEP_S, like every fade, so frames are few and exact.
ROW_S = 0.4
ROW_HOLD_S = 4.0
ROW_STEPS = round(ROW_S / STEP_S)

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
    since_start: float = 0.0  # wall seconds since it started, pauses counted; 0 until it has
    starting: bool = False  # the countdown has run out and the song is about to load
    since_ending: float | None = None  # seconds since a skip began; None when none has
    play_s: float = 0.0  # seconds the song has played since it started or was restarted
    row_progress: float = 0.0  # how far the settings row has grown, 0-1, in steps of 1/ROW_STEPS
    row_changed: Setting | None = None  # which setting changed last while the row is up, else None


class TvTimeline:
    """The countdown and the play clock, shared by the run loop, playback and the overlay thread."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._countdown: tuple[str, float, float] | None = None  # key, deadline, seconds
        self._starting = False
        self._started_at: float | None = None  # when the song started; None until it has
        self._ending_since: float | None = None  # when a skip began; None when none has
        self._song = 0  # which song this is; a new number once one is cleared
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

    def song_starting(self) -> None:
        """The countdown has run out: the screen goes black until the song has loaded."""
        with self._lock:
            self._starting = True

    def song_started(self) -> None:
        """The song has loaded and plays: the play clock starts from zero."""
        with self._lock:
            now = self._clock()
            self._starting = False
            self._started_at = now
            self._played = 0.0
            self._running_since = now
            self._row_changed = None

    def song_number(self) -> int:
        """Which song is loading or playing now, or comes next when none is; ``song_ending`` takes it.

        Read before a skip checks a song is playing, so a song that ends after that check, and the
        next one that starts, carry other numbers and the skip cannot pass to them.
        """
        with self._lock:
            return self._song

    def song_ending(self, song: int) -> int | None:
        """A skip of the song numbered ``song`` begins and it fades out. Returns its token.

        None when that song is no longer the one loading or playing, no song is, or a skip has
        already begun. The caller skips only on a token, so a skip that lands just after its song
        ended on its own, even once the next song is loading, or a second skip while the first
        fades, does nothing. Checked under the lock ``song_cleared`` takes, so the song cannot end
        between the check and the mark.
        """
        with self._lock:
            playing = self._starting or self._started_at is not None
            if song != self._song or self._ending_since is not None or not playing:
                return None
            self._ending_since = self._clock()
            return song

    def is_ending(self, token: int) -> bool:
        """Whether the skip ``token`` names still runs: its song has not ended, nor another begun."""
        with self._lock:
            return self._ending_since is not None and self._song == token

    def paused(self) -> None:
        """Stop the play clock, keeping what it has counted."""
        with self._lock:
            if self._running_since is not None:
                self._played += self._clock() - self._running_since
                self._running_since = None

    def resumed(self) -> None:
        """Start the play clock again after a pause."""
        with self._lock:
            if self._started_at is not None and self._running_since is None:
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
        """No song is playing, loading or fading out any more; the next one gets a new number."""
        with self._lock:
            self._song += 1
            self._starting = False
            self._started_at = None
            self._ending_since = None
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
            now = self._clock()
            key, deadline, seconds = self._countdown or (None, now, 0.0)
            started_at, ending_since = self._started_at, self._ending_since
            starting = self._starting
            running = 0.0 if self._running_since is None else now - self._running_since
            play_s = self._played + running
            progress, changed = self._row(now)
        return TimelineSnapshot(
            countdown_key=key,
            countdown_left=max(0.0, deadline - now),
            countdown_s=seconds,
            started=started_at is not None,
            since_start=0.0 if started_at is None else now - started_at,
            starting=starting,
            since_ending=None if ending_since is None else now - ending_since,
            play_s=play_s,
            row_progress=round(progress * ROW_STEPS) / ROW_STEPS,
            row_changed=changed,
        )
