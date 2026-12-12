"""Chinese lyric lines as timed units, and the units' timings as the writer's line objects.

Pure (no torch): the align stage hands the units to the CTC worker and the worker's spans come
back here. A unit is one Han character or one Latin word; everything else on a line (spaces,
punctuation, brackets) is untimed text that rides with a unit, so the lines the writer draws are
the lyric text exactly as the source gives it. Reimplements the probe's ``sheet.py``, ``arms.py``
(``fill_untimed``) and ``track.py`` (``write_ass``) from ``chinese_karaoke``.
"""

import re
from dataclasses import dataclass
from typing import NamedTuple

from pikaraoke.lib.chinese_text import HAN_CHARS

_UNIT_RE = re.compile(f"[{HAN_CHARS}]|[A-Za-z]+(?:'[A-Za-z]+)*")

FALLBACK_S = 0.25  # width given to an untimed unit at the edge of a song
LAST_SWEEP_MIN_S = 0.2  # a CTC model times a character as a spike, too short to see a sweep
LONG_SWEEP_S = 5.0  # a character swept for longer than this inside a line gets a warning
# A line whose timed units' mean score is under this counts as unsure (ruling 34): its
# characters are not sung where the text puts them. One value for Mandarin and Cantonese,
# read off unrounded scores, so the bundle keeps them to ``SCORE_PLACES``.
LOW_CONFIDENCE_MEAN = 0.002
SCORE_PLACES = 6  # 3 places would move a score by up to a quarter of the cutoff

SOURCE = "ctc"

# One unit's (start, end) in seconds
Timing = tuple[float, float]


@dataclass(frozen=True)
class Unit:
    text: str
    pre: str  # untimed text between the previous unit on the line and this one


@dataclass(frozen=True)
class Sheet:
    lines: tuple[str, ...]
    units: tuple[tuple[Unit, ...], ...]  # per line
    tails: tuple[str, ...]  # untimed text after each line's last unit

    def texts(self) -> list[str]:
        """Every unit's text, in song order: what the CTC worker times."""
        return [unit.text for line in self.units for unit in line]


class LongSweep(NamedTuple):
    line: int  # 0-based line index
    unit: int  # 0-based unit index inside the line
    gap: float  # seconds the character is swept for


def split_units(line: str) -> tuple[tuple[Unit, ...], str]:
    """A line as its timed units and the untimed text after the last one.

    The line rebuilt from them (``pre + text`` per unit, then the tail) equals the line.
    """
    units, cursor = [], 0
    for match in _UNIT_RE.finditer(line):
        units.append(Unit(match.group(), line[cursor : match.start()]))
        cursor = match.end()
    return tuple(units), line[cursor:]


def parse_lines(lines: list[str]) -> Sheet:
    """Split lyric display lines into units. Lines stay in step with ``lines``: one with no unit
    keeps its place and is never timed (see :func:`unshown_lines`)."""
    stripped = [line.strip() for line in lines]
    split = [split_units(line) for line in stripped]
    return Sheet(
        tuple(stripped), tuple(units for units, _ in split), tuple(tail for _, tail in split)
    )


def unshown_lines(sheet: Sheet) -> list[int]:
    """The 0-based lines with no unit to time, such as a Korean or Japanese kana line.

    The writer draws no line without words, so these never reach the screen.
    """
    return [n for n, units in enumerate(sheet.units) if not units]


def _place_between(prev: Timing | None, nxt: Timing | None, n: int) -> list[Timing]:
    """Spread ``n`` untimed units between the onsets of their timed neighbours."""
    if prev is None and nxt is None:
        raise ValueError("no unit got a timing")
    if nxt is None:
        points, first = [prev[0] + FALLBACK_S * m for m in range(n + 2)], 1
    elif prev is None:
        lo = max(0.0, nxt[0] - FALLBACK_S * n)
        points, first = [lo + (nxt[0] - lo) * m / n for m in range(n + 1)], 0
    else:
        points = [prev[0] + (nxt[0] - prev[0]) * m / (n + 1) for m in range(n + 2)]
        first = 1
    return [(points[first + k], points[first + k + 1]) for k in range(n)]


def fill_untimed(spans: list[Timing | None]) -> list[Timing]:
    """Place each unit the model gave no timing evenly between its timed neighbours.

    A run at either edge of the song takes ``FALLBACK_S`` per unit. Raises ``ValueError`` when
    no unit has a timing at all.
    """
    out = list(spans)
    i = 0
    while i < len(out):
        if out[i] is not None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j] is None:
            j += 1
        out[i:j] = _place_between(
            out[i - 1] if i else None, out[j] if j < len(out) else None, j - i
        )
        i = j
    return out


def line_objects(sheet: Sheet, timings: list[Timing]) -> list[dict]:
    """The writer's line objects: each unit a word that ends where the next one starts.

    A line's last unit ends at its own end, at least ``LAST_SWEEP_MIN_S`` after it starts. Starts
    never run backwards across the song (a stray unit cannot send time back). Each word's text
    carries the untimed text before it, and the line's last word the text after it. Lines are
    marked ``cjk`` for the writer.
    """
    if len(timings) != sum(len(line) for line in sheet.units):
        raise ValueError("one timing per unit")
    out, first, prev_start = [], 0, 0.0
    for n, (line, units, tail) in enumerate(zip(sheet.lines, sheet.units, sheet.tails)):
        starts = []
        for timing in timings[first : first + len(units)]:
            prev_start = max(prev_start, timing[0])
            starts.append(prev_start)
        words = []
        for i, unit in enumerate(units):
            last = i + 1 == len(units)
            if last:
                end = max(timings[first + i][1], starts[i] + LAST_SWEEP_MIN_S)
            else:
                end = starts[i + 1]
            text = unit.pre + unit.text + (tail if last else "")
            words.append({"word": text, "start": starts[i], "end": end})
        first += len(units)
        out.append(
            {
                "line_id": n,
                "text": line,
                "words": words,
                "start": words[0]["start"] if words else None,
                "end": words[-1]["end"] if words else None,
                "source": SOURCE,
                "cjk": True,
            }
        )
    return out


def long_sweeps(lines: list[dict], threshold_s: float = LONG_SWEEP_S) -> list[LongSweep]:
    """Characters swept for longer than ``threshold_s`` inside their line.

    A long sweep marks a gap the lyrics do not cover (a missing line, a long instrumental the
    sheet skipped): the karaoke fills it at one character's pace. A prompt to check the lyrics,
    not a failure. The last word of a line is not swept to the next line, so it never counts.
    """
    found = []
    for n, obj in enumerate(lines):
        words = obj["words"]
        for i, word in enumerate(words[:-1]):
            if (gap := word["end"] - word["start"]) > threshold_s:
                found.append(LongSweep(n, i, gap))
    return found


def bundle_units(
    spans: list[tuple[float, float, float] | None],
) -> list[list[float] | None]:
    """The model's (start, end, score) spans as the bundle's ``ctc.units`` keeps them: times to
    the millisecond, the score to ``SCORE_PLACES``."""
    return [
        None
        if span is None
        else [round(span[0], 3), round(span[1], 3), round(span[2], SCORE_PLACES)]
        for span in spans
    ]


def low_confidence_lines(sheet: Sheet, scores: list[float | None]) -> list[int]:
    """The 0-based lines the model is unsure of: their timed units' mean score is under
    ``LOW_CONFIDENCE_MEAN``, or the model timed none of their units.

    ``scores`` is one entry per unit in song order, None for a unit the model gave no span. A
    line with no unit at all is never listed: it is not shown.
    """
    if len(scores) != sum(len(line) for line in sheet.units):
        raise ValueError("one score per unit")
    found, first = [], 0
    for n, units in enumerate(sheet.units):
        timed = [score for score in scores[first : first + len(units)] if score is not None]
        first += len(units)
        if units and (not timed or sum(timed) / len(timed) < LOW_CONFIDENCE_MEAN):
            found.append(n)
    return found
