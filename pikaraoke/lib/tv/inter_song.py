"""The screen between songs: who sings next with a countdown, the queue behind them, or the empty
queue. Sizes are the boards' (``Main.dc.html``, ``Empty.dc.html``); a CSS ``line-height: normal`` is
Lato's 1.2.

It sits on the black placeholder and ignores ``overlay_scale`` and the now-playing setting: only
the corners follow those.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from pikaraoke.lib.tv.draw import (
    AMBER,
    BLUE,
    DASH,
    GREEN,
    LINE_BOX,
    MUTED,
    PANEL,
    SOFT,
    TRACK,
    WHITE,
    dashed_ring_path,
    logo_events,
    mic_path,
    rrect_path,
    shape_event,
    text_event,
)
from pikaraoke.lib.tv.fonts import W_BLACK, W_BOLD, W_REGULAR
from pikaraoke.lib.tv.layer import CANVAS_H, CANVAS_W, Z_SCREEN, Layer
from pikaraoke.lib.tv.queue_view import QueueRow, Reveal
from pikaraoke.lib.tv.reels import (
    REVEAL_COUNTDOWN_S,
    REVEAL_S,
    reel_items,
    reel_position,
    reel_window,
    spins,
    stop_times,
)
from pikaraoke.lib.tv.state import OverlayState
from pikaraoke.lib.tv.text_fit import fit, fit_pair, text_width, wrap
from pikaraoke.lib.tv.timeline import mmss

# The left column: Up next, or the waiting message. It is centred in this box.
_COL_X, _COL_W = 88, 1116
_COL_TOP, _COL_BOTTOM = 260, 930

# The panel on the right, from the top margin down to the same bottom.
_PANEL_W, _PANEL_PAD, _PANEL_RADIUS, _PANEL_GAP = 620, 32, 20, 26
_SLOT, _SLOT_RADIUS, _SLOT_GAP = 80, 14, 22

# A queue row: the singer's line, a gap, then the song's line.
_ROW_SINGER_H, _ROW_GAP, _ROW_SONG_H = 44 * 1.1, 6, 30 * LINE_BOX
_ROW_H = _ROW_SINGER_H + _ROW_GAP + _ROW_SONG_H
_MORE_H = 28 * LINE_BOX  # the "+ N more in the queue" line

_FOOTER_BOTTOM = 20  # the footer logo's distance from the bottom edge
_EMPTY_TOP = 200  # the empty screen centres its column between here and _COL_BOTTOM

_WAITING_LINES = 2


def counting(state: OverlayState) -> bool:
    """Whether the countdown runs for the song that is next."""
    up_next, timeline = state.queue.up_next, state.timeline
    return (
        up_next is not None
        and timeline.countdown_key == up_next.key
        and timeline.countdown_left > 0
    )


def reels_spinning(state: OverlayState) -> bool:
    """Whether a hidden pick's reveal is scrolling; the last reel stops at ``REVEAL_S``."""
    if not counting(state) or state.queue.up_next.reveal is None:
        return False
    return state.timeline.countdown_s - state.timeline.countdown_left < REVEAL_S


def inter_song_layers(state: OverlayState, *, show_footer: bool) -> list[Layer]:
    """The layers of the screen between songs, for the queue ``state`` holds.

    ``show_footer`` is False when a corner would cover the footer logo (a big ``overlay_scale``).
    """
    view = state.queue
    if view.up_next is not None:
        layers = [_up_next_layer(state)]
    elif view.rows:
        layers = [_waiting_layer(view.waiting)]
    else:
        return [_empty_layer(state)]

    if view.rows:
        title = "AFTER THAT" if view.up_next is not None else "IN THE QUEUE"
        layers.append(_panel_layer(state, title))
    if show_footer:
        layers.append(_footer_layer())
    return layers


@dataclass(frozen=True)
class _Spot:
    """One line of the up-next column: its box, and how to draw a text in it."""

    top: float
    height: float
    clip: str  # the box as a clip drawing, so a moving reel shows only inside it
    draw: Callable[[str, float, float, str | None], list[str]]  # text, top, opacity, clip -> events


def _line_events(
    spot: _Spot,
    real: str,
    reel: tuple[tuple[str, ...], float] | None,
    elapsed: float,
    opacity: float,
) -> list[str]:
    """The line as the plain screen draws it, or, until its stop, as a reel of names.

    ``reel`` is the names it spins through and when it stops, in seconds into the countdown.
    """
    if reel is None or elapsed >= reel[1]:
        return spot.draw(real, spot.top, opacity, None)
    names, stop_s = reel
    items = reel_items(names, real, spins(stop_s))
    events: list[str] = []
    for text, offset in reel_window(items, reel_position(elapsed, stop_s)):
        events.extend(spot.draw(text, spot.top + offset * spot.height, opacity, spot.clip))
    return events


def _reels(reveal: Reveal | None) -> dict[str, tuple[tuple[str, ...], float]]:
    """Each spinning line's names and stop time: the artist stops first, then the title, then the
    singer, so the singer is the punchline."""
    if reveal is None:
        return {}
    lines = [
        (line, names)
        for line, names in (
            ("artist", reveal.artists),
            ("song", reveal.songs),
            ("singer", reveal.singers),
        )
        if names
    ]
    stops = stop_times(len(lines))
    return {line: (names, stop) for (line, names), stop in zip(lines, stops)}


# The up-next column, top to bottom: the label, the mic and singer, the title, the artist, then
# the countdown bar with "Starts in".
_LABEL_H = 36 * LINE_BOX
_SINGER_PX, _MIC = 150, 104
_SINGER_X = _COL_X + _MIC + 28
_SINGER_W = _COL_X + _COL_W - _SINGER_X
_TITLE_PX, _TITLE_LINE_H = 76, 76 * 1.1
_ARTIST_PX, _ARTIST_H = 52, 52 * 1.1
_COUNT_ROW_H = 40 * LINE_BOX


def _up_next_layer(state: OverlayState) -> Layer:
    nxt = state.queue.up_next
    timeline = state.timeline
    if timeline.countdown_key == nxt.key:
        left, length = timeline.countdown_left, timeline.countdown_s
        share = 1.0 - left / length if length > 0 else 1.0
        elapsed = length - left
    else:  # the run loop has not started this song's countdown yet
        left = REVEAL_COUNTDOWN_S if nxt.reveal else float(state.song_countdown)
        share, elapsed = 0.0, 0.0
    starts_in = f"Starts in {mmss(math.ceil(left))}"

    # A hidden random pick shows its real lines here: this screen is where it is revealed
    shown = nxt.reveal or nxt
    reels = _reels(nxt.reveal)
    title_lines = len(wrap(shown.song, _COL_W, 2, _TITLE_PX, W_BOLD))
    title_h = title_lines * _TITLE_LINE_H
    artist_h = 10 + _ARTIST_H if shown.artist else 0

    total = _LABEL_H + 28 + _SINGER_PX + 28 + title_h + artist_h + 28 + 24 + _COUNT_ROW_H
    top = _COL_TOP + (_COL_BOTTOM - _COL_TOP - total) / 2

    def draw_title(text: str, y: float, opacity: float, clip: str | None) -> list[str]:
        return _draw_title(text, title_lines, y, opacity, clip)

    def draw(opacity: float) -> list[str]:
        y = top
        events = [
            text_event(
                _COL_X,
                y,
                "UP NEXT",
                px=36,
                color=MUTED,
                weight=W_BOLD,
                opacity=opacity,
                spacing=6,
            )
        ]
        y += _LABEL_H + 28
        events.append(
            shape_event(_COL_X, y + (_SINGER_PX - _MIC) / 2, mic_path(_MIC), GREEN, opacity)
        )
        spot = _spot(_SINGER_X, y, _SINGER_W, _SINGER_PX, _draw_singer)
        events.extend(_line_events(spot, shown.singer, reels.get("singer"), elapsed, opacity))
        y += _SINGER_PX + 28
        spot = _spot(_COL_X, y, _COL_W, title_h, draw_title)
        events.extend(_line_events(spot, shown.song, reels.get("song"), elapsed, opacity))
        y += title_h
        if shown.artist:
            y += 10
            spot = _spot(_COL_X, y, _COL_W, _ARTIST_H, _draw_artist)
            events.extend(_line_events(spot, shown.artist, reels.get("artist"), elapsed, opacity))
            y += _ARTIST_H
        events.extend(_countdown_row(y + 28 + 24, share, starts_in, opacity))
        return events

    return Layer(f"inter:upnext:{nxt.key}", Z_SCREEN, draw)


def _spot(
    x: float,
    y: float,
    w: float,
    h: float,
    draw: Callable[[str, float, float, str | None], list[str]],
) -> _Spot:
    return _Spot(y, h, _box(x, y, w, h), draw)


def _draw_singer(text: str, y: float, opacity: float, clip: str | None) -> list[str]:
    singer = fit(text, _SINGER_W, _SINGER_PX, W_BLACK)
    return [
        text_event(
            _SINGER_X,
            y,
            singer,
            px=_SINGER_PX,
            color=GREEN,
            weight=W_BLACK,
            opacity=opacity,
            line_height=1.0,
            clip=clip,
        )
    ]


def _draw_title(text: str, lines: int, y: float, opacity: float, clip: str | None) -> list[str]:
    return [
        text_event(
            _COL_X,
            y + i * _TITLE_LINE_H,
            line,
            px=_TITLE_PX,
            color=AMBER,
            weight=W_BOLD,
            opacity=opacity,
            line_height=1.1,
            clip=clip,
        )
        for i, line in enumerate(wrap(text, _COL_W, lines, _TITLE_PX, W_BOLD))
    ]


def _draw_artist(text: str, y: float, opacity: float, clip: str | None) -> list[str]:
    artist = fit(text, _COL_W, _ARTIST_PX, W_REGULAR)
    return [
        text_event(
            _COL_X,
            y,
            artist,
            px=_ARTIST_PX,
            color=SOFT,
            weight=W_REGULAR,
            opacity=opacity,
            line_height=1.1,
            clip=clip,
        )
    ]


def _countdown_row(y: float, share: float, starts_in: str, opacity: float) -> list[str]:
    """The countdown bar, filled ``share`` of the way, with "Starts in" at its right."""
    text_w = text_width(starts_in, 40, W_BOLD)
    bar_w = _COL_W - 28 - text_w
    bar_y = y + (_COUNT_ROW_H - 14) / 2
    events = [shape_event(_COL_X, bar_y, rrect_path(bar_w, 14, 7), TRACK, opacity)]
    if share > 0:
        events.append(shape_event(_COL_X, bar_y, rrect_path(bar_w * share, 14, 7), BLUE, opacity))
    events.append(
        text_event(
            _COL_X + _COL_W - text_w,
            y,
            starts_in,
            px=40,
            color=MUTED,
            weight=W_BOLD,
            opacity=opacity,
        )
    )
    return events


def _box(x: float, y: float, w: float, h: float) -> str:
    """A rectangle as a clip drawing."""
    return rrect_path(w, h, 0, dx=x, dy=y)


def _waiting_layer(message: str) -> Layer:
    px, line_height = 76, 1.15
    lines = wrap(message, _COL_W, _WAITING_LINES, px, W_BOLD)
    top = _COL_TOP + (_COL_BOTTOM - _COL_TOP - len(lines) * px * line_height) / 2

    def draw(opacity: float) -> list[str]:
        return [
            text_event(
                _COL_X,
                top + i * px * line_height,
                line,
                px=px,
                color=WHITE,
                weight=W_BOLD,
                opacity=opacity,
                line_height=line_height,
            )
            for i, line in enumerate(lines)
        ]

    return Layer(f"inter:wait:{message}", Z_SCREEN, draw)


def _rows_that_fit(total: int, first_row: float, bottom: float) -> int:
    """How many of ``total`` queue rows fit between ``first_row`` and ``bottom``.

    When some are left out, the "+ N more" line takes the last line's room.
    """

    def fit_above(limit: float) -> int:
        return max(0, int((limit - first_row + _PANEL_GAP) // (_ROW_H + _PANEL_GAP)))

    if total <= fit_above(bottom):
        return total
    return fit_above(bottom - _MORE_H - _PANEL_GAP)


def _panel_layer(state: OverlayState, title: str) -> Layer:
    view = state.queue
    x = CANVAS_W - state.overlay_margin - _PANEL_W
    y = state.overlay_margin
    h = _COL_BOTTOM - y
    heading_h = 28 * LINE_BOX
    first_row = y + _PANEL_PAD + heading_h + _PANEL_GAP
    text_x = x + _PANEL_PAD + _SLOT + _SLOT_GAP
    text_w = _PANEL_W - 2 * _PANEL_PAD - _SLOT - _SLOT_GAP
    shown = _rows_that_fit(len(view.rows), first_row, y + h - _PANEL_PAD)
    more = len(view.rows) - shown

    def draw(opacity: float) -> list[str]:
        events = [
            shape_event(x, y, rrect_path(_PANEL_W, h, _PANEL_RADIUS), PANEL, opacity),
            text_event(
                x + _PANEL_PAD,
                y + _PANEL_PAD,
                title,
                px=28,
                color=MUTED,
                weight=W_BOLD,
                opacity=opacity,
                spacing=5,
            ),
        ]
        for i, row in enumerate(view.rows[:shown]):
            top = first_row + i * (_ROW_H + _PANEL_GAP)
            events.extend(_row_events(row, x + _PANEL_PAD, top, text_x, text_w, opacity))
        if more:
            events.append(
                text_event(
                    x + _PANEL_PAD,
                    y + h - _PANEL_PAD - _MORE_H,
                    f"+ {more} more in the queue",
                    px=28,
                    color=MUTED,
                    weight=W_REGULAR,
                    opacity=opacity,
                )
            )
        return events

    return Layer("inter:panel", Z_SCREEN, draw)


def _row_events(
    row: QueueRow,
    slot_x: float,
    top: float,
    text_x: float,
    text_w: float,
    opacity: float,
) -> list[str]:
    """One queue row: the numbered slot, then the singer and the song."""
    slot_y = top + (_ROW_H - _SLOT) / 2
    ready = not row.word
    # The number and, when the song is not ready, its word are one block centred in the slot.
    block = 38 + 4 + (0 if ready else 14)
    number_y = slot_y + (_SLOT - block) / 2
    ink = WHITE if ready else MUTED
    number = str(row.number)
    events = []
    if ready:
        events.append(
            shape_event(slot_x, slot_y, rrect_path(_SLOT, _SLOT, _SLOT_RADIUS), TRACK, opacity)
        )
    else:
        events.append(
            shape_event(
                slot_x, slot_y, dashed_ring_path(_SLOT, _SLOT, _SLOT_RADIUS, 2), DASH, opacity
            )
        )
    events.append(
        text_event(
            slot_x + (_SLOT - text_width(number, 38, W_BLACK)) / 2,
            number_y,
            number,
            px=38,
            color=ink,
            weight=W_BLACK,
            opacity=opacity,
            line_height=1.0,
        )
    )
    if row.word:
        events.append(
            text_event(
                slot_x + (_SLOT - text_width(row.word, 14, W_REGULAR)) / 2,
                number_y + 38 + 4,
                row.word,
                px=14,
                color=ink,
                weight=W_REGULAR,
                opacity=opacity,
                line_height=1.0,
            )
        )

    # A song that is not ready shows dimmed; its slot stays at full strength.
    text_opacity = opacity if ready else opacity * 0.4
    song, artist = fit_pair(row.song, row.artist, text_w, 30, W_REGULAR, W_REGULAR)
    events.append(
        text_event(
            text_x,
            top,
            fit(row.singer, text_w, 44, W_BLACK),
            px=44,
            color=GREEN,
            weight=W_BLACK,
            opacity=text_opacity,
            line_height=1.1,
        )
    )
    events.append(
        text_event(
            text_x,
            top + _ROW_SINGER_H + _ROW_GAP,
            f"{song} · {artist}" if artist else song,
            px=30,
            color=SOFT,
            weight=W_REGULAR,
            opacity=text_opacity,
        )
    )
    return events


_FOOTER_ICON, _FOOTER_GAP, _FOOTER_PX, _FOOTER_SPACING = 52, 14, 38, -1


def footer_box() -> tuple[float, float, float, float]:
    """(x, y, width, height) of the footer logo and wordmark: the logo's box, the text inside it."""
    word_w = sum(  # drawn as two texts, so measured as two
        text_width(word, _FOOTER_PX, W_BLACK, _FOOTER_SPACING) for word in ("gpu", "karaoke")
    )
    w = _FOOTER_ICON + _FOOTER_GAP + word_w
    return (CANVAS_W - w) / 2, CANVAS_H - _FOOTER_BOTTOM - _FOOTER_ICON, w, _FOOTER_ICON


def _footer_layer() -> Layer:
    """The small logo and wordmark at the bottom centre."""
    icon, gap, px, spacing = _FOOTER_ICON, _FOOTER_GAP, _FOOTER_PX, _FOOTER_SPACING
    gpu_w = text_width("gpu", px, W_BLACK, spacing)
    x, top, _, _ = footer_box()
    text_top = top + (icon - px * LINE_BOX) / 2

    def draw(opacity: float) -> list[str]:
        return [
            *logo_events(x, top, icon, 4, opacity),
            *_wordmark(x + icon + gap, text_top, px, spacing, gpu_w, opacity),
        ]

    return Layer("inter:footer", Z_SCREEN, draw)


def _wordmark(
    x: float,
    top: float,
    px: float,
    spacing: float,
    gpu_w: float,
    opacity: float,
    line_height: float = LINE_BOX,
) -> list[str]:
    """ "gpu" in amber and "karaoke" in white, side by side from ``x``."""
    return [
        text_event(
            x,
            top,
            word,
            px=px,
            color=color,
            weight=W_BLACK,
            opacity=opacity,
            spacing=spacing,
            line_height=line_height,
        )
        for word, color, x in (("gpu", AMBER, x), ("karaoke", WHITE, x + gpu_w))
    ]


def _empty_layer(state: OverlayState) -> Layer:
    """The big logo, the wordmark and a line on how to add a song, centred on the screen."""
    icon, word_px, message_px, gap, spacing = 240, 120, 48, 40, -3
    if state.hide_url:
        message = "The queue is empty. Add a song from your phone."
    elif state.wifi_qr:
        message = "Join the Wi-Fi, then scan the code to add a song."
    else:
        message = "The queue is empty. Scan the code to add a song."
    gpu_w = text_width("gpu", word_px, W_BLACK, spacing)
    word_w = gpu_w + text_width("karaoke", word_px, W_BLACK, spacing)
    message_w = text_width(message, message_px, W_REGULAR)
    total = icon + gap + word_px + gap + message_px * LINE_BOX
    top = _EMPTY_TOP + (_COL_BOTTOM - _EMPTY_TOP - total) / 2

    def draw(opacity: float) -> list[str]:
        word_top = top + icon + gap
        return [
            *logo_events((CANVAS_W - icon) / 2, top, icon, 5, opacity),
            *_wordmark((CANVAS_W - word_w) / 2, word_top, word_px, spacing, gpu_w, opacity, 1.0),
            text_event(
                (CANVAS_W - message_w) / 2,
                word_top + word_px + gap,
                message,
                px=message_px,
                color=SOFT,
                weight=W_REGULAR,
                opacity=opacity,
            ),
        ]

    return Layer("inter:empty", Z_SCREEN, draw)
