"""Pure ASS helpers for the TV screens: colours, escaping, text events and vector shapes.

Everything returns plain strings, so a screen is a list of events that tests can read. Sizes are
the design boards' CSS px, which map 1:1 to the 1920 x 1080 canvas the overlay is sent on.
Every function that paints takes a final ``opacity`` (0-1): a layer fading at 0.5 passes
``fill_opacity * 0.5``, so a 70% black panel comes out at 35%.
"""

from __future__ import annotations

from pikaraoke.lib.tv.fonts import FONT_NAME, FONT_NAME_BLACK

# libass draws a Lato line 1.2 em tall, so ``\fs`` is the board's CSS px times this.
LINE_BOX = 1.2

# Bezier control-point distance for a quarter circle, as a share of its radius.
_ARC_K = 0.5523

# CSS font-weight -> the ``\fn`` / ``\b`` tags that select the bundled file.
_FONT_TAGS = {
    400: f"\\fn{FONT_NAME}\\b0",
    700: f"\\fn{FONT_NAME}\\b1",
    900: f"\\fn{FONT_NAME_BLACK}\\b0",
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
    weight: int = 400,
    opacity: float = 1.0,
    spacing: float = 0.0,
    line_height: float = LINE_BOX,
) -> str:
    """One line of text with its top-left corner at (x, ``top``).

    ``top`` is the top of a CSS line box of ``line_height`` times ``px``; the text is centred
    in it the way CSS centres it. ``text`` is escaped here. Wrapping is off, so the caller
    measures and cuts lines itself.
    """
    y = top + (line_height - LINE_BOX) * px / 2
    return (
        f"{{\\an7\\pos({_n(x)},{_n(y)})\\q2{_FONT_TAGS[weight]}\\fs{_n(px * LINE_BOX)}"
        f"\\fsp{_n(spacing)}\\bord0\\shad0\\c{ass_color(color)}\\1a{ass_alpha(opacity)}}}"
        f"{ass_escape(text)}"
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


def ring_path(w: float, h: float, r: float, t: float) -> str:
    """A border ``t`` thick inside a w x h rounded box, as a rounded rect with a hole.

    Drawn as a ring, not with ``\\bord``: libass fills an outline as one shape under the fill,
    which tints a see-through fill.
    """
    inner = rrect_path(w - 2 * t, h - 2 * t, max(0.0, r - t), dx=t, dy=t, reverse=True)
    return f"{rrect_path(w, h, r)} {inner}"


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
