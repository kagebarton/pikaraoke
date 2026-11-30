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
from pathlib import Path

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
        self, songs: Callable[[], Iterable[str]], is_processing: Callable[[str], bool]
    ) -> None:
        self._songs = songs
        self._is_processing = is_processing
        self._running = threading.Lock()
        self._measuring: str | None = None

    def is_measuring(self, song_path: str) -> bool:
        """Whether this song's stems are being measured or rewritten right now."""
        return self._measuring == song_path

    def start(self) -> bool:
        """Begin a sweep in the background; False when one is already running."""
        if not self._running.acquire(blocking=False):
            return False
        threading.Thread(target=self._run_and_release, name="loudness-sweep", daemon=True).start()
        return True

    def _run_and_release(self) -> None:
        try:
            outcomes = self.sweep()
            if outcomes:
                logger.info(
                    f"Loudness sweep: {outcomes['tagged']} tagged, {outcomes['failed']} failed, "
                    f"{outcomes['busy']} busy"
                )
        finally:
            self._running.release()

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
        # Claim the song before asking whether a job has it: a regen that starts
        # after this sees the claim in is_busy and refuses, one that started
        # before is seen here.
        self._measuring = song_path
        try:
            if self._is_processing(song_path):
                return "busy"
            write_tag(nonvocal, measure(vocal, nonvocal))
            return "tagged"
        except (MeasureError, OSError) as exc:  # a stem mpv holds open fails on Windows
            logger.warning(f"Loudness sweep skipped {Path(song_path).name}: {exc}")
            return "failed"
        finally:
            self._measuring = None
