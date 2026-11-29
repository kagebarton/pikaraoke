"""Measure and cut TV text without asking libass, so a layout can be built in one pass.

Widths come from the bundled Lato files through Pillow. East Asian wide characters (CJK, Hangul,
most emoji) are not in Lato; libass draws them from the fallback font, Noto Sans CJK, which it
sizes by a taller line box than Lato's, so each is ``WIDE_EM`` of ``px`` wide. Widths are
estimates: a few px of overrun into a card's padding is possible.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

from PIL import ImageFont

from pikaraoke.lib.tv.fonts import FONT_FILES

ELLIPSIS = "…"

# A wide character's width in ems. libass sizes every font so that its line box (win ascent plus
# descent) equals ``\fs``: 1.2 em in Lato, 1.448 em in Noto Sans CJK, so a CJK glyph comes out at
# 1.2 / 1.448 of Lato's em. Holds only while Noto Sans CJK is the fallback (plan, Accepted edge 5).
WIDE_EM = 0.83

# Pillow measures at this size and the result is scaled down: a large size makes the advance
# widths effectively unhinted, as libass draws them, and any size works for fractional px.
_MEASURE_PX = 1000


@lru_cache(maxsize=None)
def _font(weight: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_FILES[weight]), _MEASURE_PX)


def _is_wide(char: str) -> bool:
    return unicodedata.east_asian_width(char) in ("W", "F")


@lru_cache(maxsize=8192)
def _narrow_em(run: str, weight: int) -> float:
    """The width of a run of narrow characters, in ems."""
    return _font(weight).getlength(run) / _MEASURE_PX


def text_width(text: str, px: float, weight: int, spacing: float = 0.0) -> float:
    """The width of ``text`` on one line at ``px`` (CSS px), plus ``spacing`` after each character."""
    ems = 0.0
    run: list[str] = []
    for char in text:
        if _is_wide(char):
            if run:
                ems += _narrow_em("".join(run), weight)
                run = []
            ems += WIDE_EM
        else:
            run.append(char)
    if run:
        ems += _narrow_em("".join(run), weight)
    return ems * px + spacing * len(text)


def fit(text: str, max_w: float, px: float, weight: int, spacing: float = 0.0) -> str:
    """``text`` if it fits in ``max_w``, else its longest start that fits followed by ``…``."""
    if text_width(text, px, weight, spacing) <= max_w:
        return text
    lo, hi = 0, len(text)  # the longest prefix length whose cut-off form fits
    while lo < hi:
        mid = (lo + hi + 1) // 2
        cut = text[:mid].rstrip() + ELLIPSIS
        if text_width(cut, px, weight, spacing) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ELLIPSIS


def fit_tail(text: str, room: float, px: float, weight: int) -> str:
    """``text`` cut to ``room``, or "" when not even an ellipsis fits: a line's last part yields."""
    return fit(text, room, px, weight) if room >= text_width(ELLIPSIS, px, weight) else ""


def fit_pair(
    first: str, rest: str, room: float, px: float, first_weight: int, rest_weight: int
) -> tuple[str, str]:
    """``first · rest`` on one line ``room`` wide, as (first, rest) each cut to fit.

    ``first`` takes what it needs and ``rest`` gets what is left, so ``rest`` is cut first and
    goes ("") when not even ``· …`` fits. The caller draws ``rest`` as `` · rest``, the
    separator measured at ``rest_weight``.
    """
    head = fit(first, room, px, first_weight)
    if not rest:
        return head, ""
    left = room - text_width(head, px, first_weight) - text_width(" · ", px, rest_weight)
    return head, fit_tail(rest, left, px, rest_weight)


def _words(text: str) -> list[tuple[str, bool]]:
    """(word, preceded by a space) pairs; every wide character is a word of its own."""
    words: list[tuple[str, bool]] = []
    current: list[str] = []
    spaced = False
    pending_space = False

    def flush() -> None:
        nonlocal spaced
        if current:
            words.append(("".join(current), spaced))
            current.clear()

    for char in text:
        if char.isspace():
            flush()
            pending_space = True
        elif _is_wide(char):
            flush()
            words.append((char, pending_space))
            pending_space = False
        else:
            if not current:
                spaced = pending_space
                pending_space = False
            current.append(char)
    flush()
    return words


def wrap(
    text: str, max_w: float, lines: int, px: float, weight: int, spacing: float = 0.0
) -> list[str]:
    """Break ``text`` into at most ``lines`` lines of ``max_w``, cutting the last with ``…``.

    Lines break at spaces and between wide characters. A word longer than a whole line is cut
    with ``…`` where it stands.
    """
    words = _words(text)
    out: list[str] = []
    i = 0
    while i < len(words) and len(out) < lines:
        if len(out) == lines - 1:  # the last line takes everything left, cut to fit
            rest = "".join(
                (" " if spaced and n else "") + w for n, (w, spaced) in enumerate(words[i:])
            )
            out.append(fit(rest, max_w, px, weight, spacing))
            break
        line = ""
        while i < len(words):
            word, spaced = words[i]
            joined = line + (" " if spaced and line else "") + word
            if text_width(joined, px, weight, spacing) <= max_w:
                line = joined
                i += 1
            elif not line:  # a word wider than the line: cut it and move on
                line = fit(word, max_w, px, weight, spacing)
                i += 1
                break
            else:
                break
        out.append(line)
    return out
