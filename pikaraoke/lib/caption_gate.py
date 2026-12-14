"""The length gate for a caption: too few words for the song's length is not lyrics.

Its own module so the pipeline stages, which can't import ``library_regen``, gate a caption
the same way the download check and the regen tools do.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import srt

from pikaraoke.lib.srt_cues import cue_spans_from_srt

logger = logging.getLogger(__name__)

# A caption whose cleaned words-per-minute of song falls below this is treated as
# not-really-lyrics (a dialog-only track, or ``[Music]`` tags).
MIN_CAPTION_WPM = 15.0


def srt_word_count(srt_path: Path) -> int | None:
    """Cleaned-cue word count for an SRT, or None if it can't be read or parsed.

    Counts the same cleaned cue text the matcher consumes, so a dialog-only
    caption (few sung words) scores low. A caption that isn't UTF-8
    (``UnicodeDecodeError``) or holds an out-of-range timestamp
    (``OverflowError``) can't be measured, and the gate passes what it can't measure.
    """
    try:
        raw = srt_path.read_text(encoding="utf-8")
        texts, _ = cue_spans_from_srt(raw)
    except (OSError, ValueError, OverflowError, srt.SRTParseError) as e:
        logger.warning("Cannot read SRT %s: %s", srt_path, e)
        return None
    return sum(len(t.split()) for t in texts)


def measure_wpm(srt_path: Path, duration: Callable[[], float | None], name: str) -> float | None:
    """Words per minute of song for ``srt_path``, or None if not measurable; ``duration`` is
    read only for a readable caption."""
    words = srt_word_count(srt_path)
    if words is None:
        return None
    seconds = duration()
    if not seconds:
        logger.warning("No duration for %s; skipping length check", name)
        return None
    return words / (seconds / 60.0)


def caption_passes(wpm: float | None) -> bool:
    """The length gate. A caption whose length can't be measured passes."""
    return wpm is None or wpm >= MIN_CAPTION_WPM
