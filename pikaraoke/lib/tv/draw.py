"""Pure ASS helpers for the TV screens: colours, escaping, text events and vector shapes.

Everything returns plain strings, so a screen is a list of events that tests can read. Sizes are
the design boards' CSS px, which map 1:1 to the 1920 x 1080 canvas the overlay is sent on.
Every function that paints takes a final ``opacity`` (0-1): a layer fading at 0.5 passes
``fill_opacity * 0.5``, so a 70% black panel comes out at 35%.
"""

from __future__ import annotations

from pikaraoke.lib.tv.fonts import (
    FONT_NAME,
    FONT_NAME_BLACK,
    W_BLACK,
    W_BOLD,
    W_REGULAR,
)

# The boards' colours.
WHITE = "#ffffff"
BLACK = "#000000"
AMBER = "#f1b70e"  # song titles
GREEN = "#2ecc71"  # singers
TEAL = "#1abc9c"  # the address
BLUE = "#3298dc"  # progress
MUTED = "#b5bfc0"  # labels
SOFT = "#dbdee0"  # secondary text
TRACK = "#282f2f"  # an empty bar, a ready slot
PANEL = "#1f2424"  # the queue panel
DASH = "#8c9b9d"  # the dashed border of a slot that is not ready

# libass draws a Lato line 1.2 em tall, so ``\fs`` is the board's CSS px times this.
LINE_BOX = 1.2
# How far Lato's baseline sits below the top of that line box, as a share of the font size. Lets
# texts of different sizes share one baseline.
ASCENT = 0.987

# Bezier control-point distance for a quarter circle, as a share of its radius.
_ARC_K = 0.5523

# CSS font-weight -> the ``\fn`` / ``\b`` tags that select the bundled file.
_FONT_TAGS = {
    W_REGULAR: f"\\fn{FONT_NAME}\\b0",
    W_BOLD: f"\\fn{FONT_NAME}\\b1",
    W_BLACK: f"\\fn{FONT_NAME_BLACK}\\b0",
}


def _n(value: float) -> str:
    """A coordinate or size with at most two decimals and no trailing zeros."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def ass_color(rgb: str) -> str:
    """``#2ecc71`` as the ASS colour ``&H71CC2E&`` (ASS stores blue first)."""
    h = rgb.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ass_alpha(opacity: float) -> str:
    """Opacity 0-1 as an ASS alpha, which counts transparency: 1 is ``&H00&``, 0 is ``&HFF&``."""
    opacity = min(1.0, max(0.0, opacity))
    return f"&H{round((1.0 - opacity) * 255):02X}&"


def ass_escape(text: str) -> str:
    """Neutralize ASS-events metacharacters in user-supplied text.

    Song titles and singer names may contain ``{`` or ``}`` (which delimit override blocks) or
    ``\\`` (which forms ``\\N`` and ``\\h`` codes). Braces become parens and a backslash becomes
    a look-alike glyph, so the text still reads literally. A newline would start a new event in
    the one string the overlay is sent as, so it becomes a space.
    """
    for old, new in (("\\", "⧵"), ("{", "("), ("}", ")"), ("\r", " "), ("\n", " ")):
        text = text.replace(old, new)
    return text


def text_event(
    x: float,
    top: float,
    text: str,
    *,
    px: float,
    color: str,
    weight: int = W_REGULAR,
    opacity: float = 1.0,
    spacing: float = 0.0,
    line_height: float = LINE_BOX,
    clip: str | None = None,
) -> str:
    """One line of text with its top-left corner at (x, ``top``).

    ``top`` is the top of a CSS line box of ``line_height`` times ``px``; the text is centred
    in it the way CSS centres it. ``text`` is escaped here. Wrapping is off, so the caller
    measures and cuts lines itself. ``clip`` is a drawing in screen coordinates, as for
    ``shape_event``; only the part of the text inside it is painted.
    """
    y = top + (line_height - LINE_BOX) * px / 2
    clip_tag = f"\\clip({clip})" if clip else ""
    return (
        f"{{\\an7\\pos({_n(x)},{_n(y)})\\q2{_FONT_TAGS[weight]}\\fs{_n(px * LINE_BOX)}"
        f"\\fsp{_n(spacing)}\\bord0\\shad0\\c{ass_color(color)}\\1a{ass_alpha(opacity)}"
        f"{clip_tag}}}{ass_escape(text)}"
    )


def shape_event(
    x: float,
    y: float,
    path: str,
    color: str,
    opacity: float = 1.0,
    clip: str | None = None,
) -> str:
    """A filled vector shape whose drawing origin sits at (x, y).

    ``clip`` is a drawing in screen coordinates (``rrect_path(..., dx, dy)``); only the part of
    the shape inside it is painted.
    """
    clip_tag = f"\\clip({clip})" if clip else ""
    return (
        f"{{\\an7\\pos({_n(x)},{_n(y)})\\bord0\\shad0\\c{ass_color(color)}"
        f"\\1a{ass_alpha(opacity)}{clip_tag}\\p1}}{path}"
    )


def rrect_path(
    w: float,
    h: float,
    r: float,
    *,
    dx: float = 0.0,
    dy: float = 0.0,
    reverse: bool = False,
) -> str:
    """A rounded rectangle from (dx, dy), wound clockwise on screen (``reverse``: the other way).

    Opposite windings cancel where they overlap, which is how ``ring_path`` cuts its hole.
    """
    r = max(0.0, min(r, w / 2, h / 2))
    k = _ARC_K * r
    x0, y0, x1, y1 = dx, dy, dx + w, dy + h

    def pt(x: float, y: float) -> str:
        return f"{_n(x)} {_n(y)}"

    if not reverse:
        return (
            f"m {pt(x0 + r, y0)} l {pt(x1 - r, y0)} "
            f"b {pt(x1 - r + k, y0)} {pt(x1, y0 + r - k)} {pt(x1, y0 + r)} "
            f"l {pt(x1, y1 - r)} "
            f"b {pt(x1, y1 - r + k)} {pt(x1 - r + k, y1)} {pt(x1 - r, y1)} "
            f"l {pt(x0 + r, y1)} "
            f"b {pt(x0 + r - k, y1)} {pt(x0, y1 - r + k)} {pt(x0, y1 - r)} "
            f"l {pt(x0, y0 + r)} "
            f"b {pt(x0, y0 + r - k)} {pt(x0 + r - k, y0)} {pt(x0 + r, y0)}"
        )
    return (
        f"m {pt(x0 + r, y0)} "
        f"b {pt(x0 + r - k, y0)} {pt(x0, y0 + r - k)} {pt(x0, y0 + r)} "
        f"l {pt(x0, y1 - r)} "
        f"b {pt(x0, y1 - r + k)} {pt(x0 + r - k, y1)} {pt(x0 + r, y1)} "
        f"l {pt(x1 - r, y1)} "
        f"b {pt(x1 - r + k, y1)} {pt(x1, y1 - r + k)} {pt(x1, y1 - r)} "
        f"l {pt(x1, y0 + r)} "
        f"b {pt(x1, y0 + r - k)} {pt(x1 - r + k, y0)} {pt(x1 - r, y0)} "
        f"l {pt(x0 + r, y0)}"
    )


def ring_path(w: float, h: float, r: float, t: float, *, dx: float = 0.0, dy: float = 0.0) -> str:
    """A border ``t`` thick inside a w x h rounded box, as a rounded rect with a hole.

    Drawn as a ring, not with ``\\bord``: libass fills an outline as one shape under the fill,
    which tints a see-through fill.
    """
    inner = rrect_path(w - 2 * t, h - 2 * t, max(0.0, r - t), dx=dx + t, dy=dy + t, reverse=True)
    return f"{rrect_path(w, h, r, dx=dx, dy=dy)} {inner}"


def _corner_ring(cx: float, cy: float, r: float, t: float, quarter: int) -> str:
    """One corner of a border: a quarter ring about (cx, cy), turned ``quarter`` x 90 degrees.

    Quarter 0 is the top-left corner; each step turns clockwise.
    """
    ri = max(0.0, r - t)

    def turn(x: float, y: float) -> str:
        for _ in range(quarter):
            x, y = -y, x
        return f"{_n(cx + x)} {_n(cy + y)}"

    k, ki = _ARC_K * r, _ARC_K * ri
    return (
        f"m {turn(-r, 0)} b {turn(-r, -k)} {turn(-k, -r)} {turn(0, -r)} "
        f"l {turn(0, -ri)} b {turn(-ki, -ri)} {turn(-ri, -ki)} {turn(-ri, 0)}"
    )


def _dashes(start: float, length: float, dash: float, gap: float) -> list[tuple[float, float]]:
    """(offset, size) pairs: whole dashes spread evenly over ``length``, gaps as close to ``gap``."""
    if length <= 0:
        return []
    n = max(1, round((length + gap) / (dash + gap)))
    size = (length - (n - 1) * gap) / n
    if size <= 0:
        return [(start, length)]
    return [(start + i * (size + gap), size) for i in range(n)]


def dashed_ring_path(
    w: float, h: float, r: float, t: float, dash: float = 6.0, gap: float = 5.0
) -> str:
    """A dashed ``t``-thick border: solid corners, dashes along the straight edges.

    The dash count is whole, so the dashes and gaps end flush against the corners. This is not
    the CSS dashed border exactly.
    """
    r = max(0.0, min(r, w / 2, h / 2))
    parts = [
        _corner_ring(r, r, r, t, 0),
        _corner_ring(w - r, r, r, t, 1),
        _corner_ring(w - r, h - r, r, t, 2),
        _corner_ring(r, h - r, r, t, 3),
    ]
    for x, size in _dashes(r, w - 2 * r, dash, gap):
        for y in (0.0, h - t):
            parts.append(
                f"m {_n(x)} {_n(y)} l {_n(x + size)} {_n(y)} {_n(x + size)} {_n(y + t)} {_n(x)} {_n(y + t)}"
            )
    for y, size in _dashes(r, h - 2 * r, dash, gap):
        for x in (0.0, w - t):
            parts.append(
                f"m {_n(x)} {_n(y)} l {_n(x + t)} {_n(y)} {_n(x + t)} {_n(y + size)} {_n(x)} {_n(y + size)}"
            )
    return " ".join(parts)


def _circle_path(cx: float, cy: float, r: float) -> str:
    """A circle wound clockwise on screen, like ``rrect_path``, so overlapping shapes join."""
    k = _ARC_K * r

    def pt(x: float, y: float) -> str:
        return f"{_n(x)} {_n(y)}"

    return (
        f"m {pt(cx - r, cy)} b {pt(cx - r, cy - k)} {pt(cx - k, cy - r)} {pt(cx, cy - r)} "
        f"b {pt(cx + k, cy - r)} {pt(cx + r, cy - k)} {pt(cx + r, cy)} "
        f"b {pt(cx + r, cy + k)} {pt(cx + k, cy + r)} {pt(cx, cy + r)} "
        f"b {pt(cx - k, cy + r)} {pt(cx - r, cy + k)} {pt(cx - r, cy)}"
    )


def _cup_path(cx: float, cy: float, outer: float, inner: float) -> str:
    """The lower half of a ring about (cx, cy), wound clockwise on screen."""
    ko, ki = _ARC_K * outer, _ARC_K * inner

    def pt(x: float, y: float) -> str:
        return f"{_n(x)} {_n(y)}"

    return (
        f"m {pt(cx - outer, cy)} l {pt(cx - inner, cy)} "
        f"b {pt(cx - inner, cy + ki)} {pt(cx - ki, cy + inner)} {pt(cx, cy + inner)} "
        f"b {pt(cx + ki, cy + inner)} {pt(cx + inner, cy + ki)} {pt(cx + inner, cy)} "
        f"l {pt(cx + outer, cy)} "
        f"b {pt(cx + outer, cy + ko)} {pt(cx + ko, cy + outer)} {pt(cx, cy + outer)} "
        f"b {pt(cx - ko, cy + outer)} {pt(cx - outer, cy + ko)} {pt(cx - outer, cy)}"
    )


def mic_path(size: float) -> str:
    """The singer's mic, ``size`` px square, as one shape with its origin at the top-left.

    The boards' SVG (a 24-unit box, strokes 2.2 wide with round caps) as filled outlines: a
    capsule ring, a cup under it with a round cap on each end, and a stem. Every piece is wound
    the same way, so where they touch they join instead of cancelling.
    """
    k = size / 24
    half = 1.1  # half the stroke
    capsule = ring_path(8.2 * k, 14.2 * k, 4.1 * k, 2.2 * k, dx=7.9 * k, dy=0.9 * k)
    cup = _cup_path(12 * k, 10 * k, (7 + half) * k, (7 - half) * k)
    caps = f"{_circle_path(5 * k, 10 * k, half * k)} {_circle_path(19 * k, 10 * k, half * k)}"
    stem = rrect_path(2.2 * k, 7.2 * k, half * k, dx=10.9 * k, dy=15.9 * k)
    return f"{capsule} {cup} {caps} {stem}"


def pause_path(size: float) -> str:
    """The pause icon, ``size`` px square: two rounded bars, from the boards' 24-unit SVG."""
    k = size / 24
    return " ".join(rrect_path(5 * k, 16 * k, 1.5 * k, dx=x * k, dy=4 * k) for x in (5, 14))


# The logo's bars as (x, y, width, height, radius) on a 200-unit box: the amber ones, then the
# teal ones that sit under them. The wide mark has five bars, the footer's has four.
_LOGO_FIVE = (
    (
        (16, 60, 24, 24, 12),
        (52, 30, 24, 50, 12),
        (88, 10, 24, 76, 12),
        (124, 40, 24, 36, 12),
        (160, 65, 24, 16, 8),
    ),
    (
        (16, 90, 24, 50, 12),
        (52, 86, 24, 84, 12),
        (88, 92, 24, 98, 12),
        (124, 82, 24, 78, 12),
        (160, 87, 24, 48, 12),
    ),
)
_LOGO_FOUR = (
    ((16, 56, 28, 28, 14), (56, 26, 28, 54, 14), (96, 8, 28, 78, 14), (136, 40, 28, 36, 14)),
    ((16, 94, 28, 50, 14), (56, 90, 28, 84, 14), (96, 96, 28, 96, 14), (136, 86, 28, 76, 14)),
)


def logo_events(x: float, y: float, size: float, bars: int, opacity: float = 1.0) -> list[str]:
    """The logo's stem bars with its top-left corner at (x, y), in a ``size`` px square.

    ``bars`` is 5 for the big mark on the empty screen and 4 for the footer's.
    """
    k = size / 200
    amber, teal = _LOGO_FIVE if bars == 5 else _LOGO_FOUR
    return [
        shape_event(
            x,
            y,
            " ".join(
                rrect_path(w * k, h * k, r * k, dx=bx * k, dy=by * k) for bx, by, w, h, r in group
            ),
            color,
            opacity,
        )
        for group, color in ((amber, AMBER), (teal, TEAL))
    ]
