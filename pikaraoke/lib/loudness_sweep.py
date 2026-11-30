"""Background sweep that tags every song whose stems have no loudness measurements yet.

The pipeline tags songs it processes; this catches the rest (imports, songs
processed before tags existed, runs that skipped the stage). It is not a
``ProcessingManager`` job: the processing pages would list hundreds of rows and
regens would wait behind them.
"""

import logging
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from pathlib import Path

from mutagen import MutagenError

from pikaraoke.lib.stem_loudness import (
    MeasureError,
    measure,
    read_tag,
    stem_paths,
    write_tag,
)

logger = logging.getLogger(__name__)


class LoudnessSweep:
    """Measures untagged stem pairs one song at a time, off the request threads."""

    def __init__(
        self,
        songs: Callable[[], Iterable[str]],
        hold: Callable[[str], AbstractContextManager[bool]],
    ) -> None:
        """``hold`` is ``ProcessingManager.hold``: it keeps jobs, renames and deletes off a song."""
        self._songs = songs
        self._hold = hold
        self._running = threading.Lock()
        self._again = threading.Event()

    def start(self) -> bool:
        """Begin a sweep in the background; False when one is running (it sweeps again after)."""
        self._again.set()
        if not self._running.acquire(blocking=False):
            return False
        threading.Thread(target=self._run_and_release, name="loudness-sweep", daemon=True).start()
        return True

    def _run_and_release(self) -> None:
        while True:
            try:
                while self._again.is_set():
                    self._again.clear()
                    try:
                        self._log(self.sweep())
                    # The thread's boundary: log it, and still sweep again if a start() asked.
                    except Exception:  # pylint: disable=broad-exception-caught
                        logger.exception("Loudness sweep stopped early")
            finally:
                self._running.release()
            # A start() between the last check and the release found the lock still taken.
            if not (self._again.is_set() and self._running.acquire(blocking=False)):
                return

    @staticmethod
    def _log(outcomes: Counter[str]) -> None:
        if outcomes:
            logger.info(
                f"Loudness sweep: {outcomes['tagged']} tagged, {outcomes['failed']} failed, "
                f"{outcomes['busy']} busy"
            )

    def sweep(self) -> Counter[str]:
        """Tag every untagged song, one after another; the count of each outcome."""
        outcomes: Counter[str] = Counter()
        for song in list(self._songs()):
            outcome = self._tag(song)
            if outcome:
                outcomes[outcome] += 1
        return outcomes

    def _tag(self, song_path: str) -> str | None:
        """Measure one song. None when there is nothing to do, else tagged, busy or failed."""
        vocal, nonvocal = stem_paths(Path(song_path))
        if not (vocal.is_file() and nonvocal.is_file()) or read_tag(nonvocal) is not None:
            return None
        with self._hold(song_path) as held:
            if not held:
                return "busy"
            try:
                write_tag(nonvocal, measure(vocal, nonvocal))
            # OSError: a stem mpv holds open, or one renamed or deleted since the check above.
            except (MeasureError, OSError, MutagenError) as exc:
                logger.warning(f"Loudness sweep skipped {Path(song_path).name}: {exc}")
                return "failed"
            return "tagged"
