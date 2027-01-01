"""What the TV shows, as layers computed from an OverlayState alone.

A layer is one thing that can fade in and out (the clock pill, a card). ``compute_layers`` lists
the ones the state wants; the animator in ``overlay_manager`` fades them and stacks them into the
one ASS string mpv draws.
"""

from __future__ import annotations

from dataclasses import dataclass

from pikaraoke.lib.tv.draw import (
    BLACK,
    LINE_BOX,
    TEAL,
    WHITE,
    rrect_path,
    shape_event,
    text_event,
)
from pikaraoke.lib.tv.during_song import during_song_layers, row_moving
from pikaraoke.lib.tv.fonts import W_BOLD, W_REGULAR
from pikaraoke.lib.tv.inter_song import (
    counting,
    footer_box,
    inter_song_layers,
    reels_spinning,
)
from pikaraoke.lib.tv.layer import (
    BLACK_S,
    BLACK_STEPS,
    CANVAS_H,
    CANVAS_W,
    Z_BLACK,
    Z_CORNERS,
    Frame,
    Layer,
)
from pikaraoke.lib.tv.state import OverlayState, ScreenMode
from pikaraoke.lib.tv.text_fit import fit, text_width

_QR_SIZE = 180

_PILL_OPACITY = 0.4
_PILL_RADIUS = 10

# Board sizes, each times overlay_scale.
_CLOCK_PX, _CLOCK_PAD_X = 52, 12
_ADDRESS_LABEL = "Add a song"
_ADDRESS_PX, _ADDRESS_PAD_X, _ADDRESS_GAP = 34, 12, 14
_CORNER_GAP = 16  # the least room between the two bottom pills
# The two boxes under the QR code while two codes take turns: the top one names the code that
# is up, the lower one the other. At scale 1 they end above the column between songs up to an
# overlay margin of 18; past that, and at larger scales, they overlap it, which is accepted.
_WIFI_STEP = "Join Wi-Fi"  # the other step is _ADDRESS_LABEL
_STEP_PX, _STEP_H, _STEP_RADIUS = 24, 28, 8
_STEP_GAP, _STEP_SPLIT = 4, 2  # under the code, and between the two boxes
# (box colour, box opacity, word colour, word opacity), the top box first
_STEP_LOOKS = ((WHITE, 1.0, BLACK, 1.0), (BLACK, _PILL_OPACITY, WHITE, 0.7))

# The black layer moves in BLACK_STEPS steps, one per frame. Before a natural end the frames speed
# up this long ahead (a little over the idle cadence of 250 ms), so the first step is not late.
_BLACK_LEAD_S = 0.3
_FULL_SCREEN = rrect_path(CANVAS_W, CANVAS_H, 0)


def _pill(x: float, y: float, w: float, h: float, scale: float, opacity: float) -> str:
    return shape_event(x, y, rrect_path(w, h, _PILL_RADIUS * scale), BLACK, _PILL_OPACITY * opacity)


def _clock_width(state: OverlayState) -> float:
    s = state.overlay_scale
    return text_width(state.clock_text, _CLOCK_PX * s, W_BOLD) + 2 * _CLOCK_PAD_X * s


def _clock_layer(state: OverlayState) -> Layer:
    """Bottom-left pill: the time of day in Bold 52."""
    s = state.overlay_scale
    px, pad_x, line_height = _CLOCK_PX * s, _CLOCK_PAD_X * s, 1.15
    w = _clock_width(state)
    h = px * line_height
    x, y = state.overlay_margin, CANVAS_H - state.overlay_margin - h

    def draw(opacity: float) -> list[str]:
        return [
            _pill(x, y, w, h, s, opacity),
            text_event(
                x + pad_x,
                y,
                state.clock_text,
                px=px,
                color=WHITE,
                weight=W_BOLD,
                opacity=opacity,
                line_height=line_height,
            ),
        ]

    return Layer("corner:clock", Z_CORNERS, draw)


@dataclass(frozen=True)
class _AddressPill:
    """The bottom-right pill laid out: its box, and the URL as it fits."""

    x: float
    y: float
    w: float
    h: float
    url: str

    def overlaps(self, box: tuple[float, float, float, float]) -> bool:
        bx, by, bw, bh = box
        return (
            self.x < bx + bw and bx < self.x + self.w and self.y < by + bh and by < self.y + self.h
        )


def _address_pill(state: OverlayState) -> _AddressPill:
    """The URL is cut short to keep the pill clear of the clock (a long ``--url`` near scale 2)."""
    s = state.overlay_scale
    px, pad_x, pad_y, gap = _ADDRESS_PX * s, _ADDRESS_PAD_X * s, 2 * s, _ADDRESS_GAP * s
    right = CANVAS_W - state.overlay_margin
    left = state.overlay_margin + (0 if state.hide_clock else _clock_width(state) + _CORNER_GAP * s)
    fixed = 2 * pad_x + text_width(_ADDRESS_LABEL, px, W_BOLD) + gap
    url = fit(state.server_url, right - left - fixed, px, W_REGULAR)
    w = fixed + text_width(url, px, W_REGULAR)
    h = 2 * pad_y + px * LINE_BOX
    return _AddressPill(right - w, CANVAS_H - state.overlay_margin - h, w, h, url)


def _address_layer(state: OverlayState, pill: _AddressPill) -> Layer:
    """Bottom-right pill: "Add a song" in Bold, then the server's URL in teal."""
    s = state.overlay_scale
    px, pad_x, pad_y, gap = _ADDRESS_PX * s, _ADDRESS_PAD_X * s, 2 * s, _ADDRESS_GAP * s
    label, line_height = _ADDRESS_LABEL, LINE_BOX
    label_w = text_width(label, px, W_BOLD)
    x, y, w, h = pill.x, pill.y, pill.w, pill.h

    def draw(opacity: float) -> list[str]:
        top = y + pad_y
        return [
            _pill(x, y, w, h, s, opacity),
            text_event(
                x + pad_x,
                top,
                label,
                px=px,
                color=WHITE,
                weight=W_BOLD,
                opacity=opacity,
                line_height=line_height,
            ),
            text_event(
                x + pad_x + label_w + gap,
                top,
                pill.url,
                px=px,
                color=TEAL,
                weight=W_REGULAR,
                opacity=opacity,
                line_height=line_height,
            ),
        ]

    return Layer("corner:address", Z_CORNERS, draw)


def _step_layer(state: OverlayState) -> Layer:
    """The two boxes under the QR code that say which of the codes is up, and which is next.

    The boxes stay put and only their words change places, dissolving by ``state.swap_mix``.
    """
    s = state.overlay_scale
    px, w, h = _STEP_PX * s, _QR_SIZE * s, _STEP_H * s
    x = state.overlay_margin
    top = state.overlay_margin + w + _STEP_GAP * s
    box = rrect_path(w, h, _STEP_RADIUS * s)
    words = (_WIFI_STEP, _ADDRESS_LABEL) if state.wifi_turn else (_ADDRESS_LABEL, _WIFI_STEP)
    mix = state.swap_mix

    def draw(opacity: float) -> list[str]:
        events = []
        for i, (box_color, box_opacity, color, word_opacity) in enumerate(_STEP_LOOKS):
            y = top + i * (h + _STEP_SPLIT * s)
            events.append(shape_event(x, y, box, box_color, box_opacity * opacity))
            # This box's words, and before the swap they were the other box's
            for word, share in ((words[1 - i], 1 - mix), (words[i], mix)):
                if share > 0:
                    events.append(
                        text_event(
                            x + (w - text_width(word, px, W_BOLD)) / 2,
                            y,
                            word,
                            px=px,
                            color=color,
                            weight=W_BOLD,
                            opacity=word_opacity * share * opacity,
                            line_height=_STEP_H / _STEP_PX,
                        )
                    )
        return events

    return Layer("corner:step", Z_CORNERS, draw)


def qr_code(state: OverlayState) -> tuple[str, int, int, int] | None:
    """The QR bitmap to show: (its text, x, y, side) in screen px, or None when it is hidden.

    The bitmap overlay works in screen px, not on the 1920 x 1080 canvas, so canvas sizes are
    multiplied by the screen's height over 1080.
    """
    if state.hide_url:
        return None
    k = state.screen_h / CANVAS_H
    edge = round(state.overlay_margin * k)
    text = state.wifi_qr if state.wifi_qr and state.wifi_turn else state.server_url
    return text, edge, edge, round(_QR_SIZE * state.overlay_scale * k)


def _black_level(state: OverlayState) -> tuple[float, bool]:
    """How far the screen is faded to black, 0-1 in 50 ms steps, and whether that is changing.

    Black is total from the moment a song starts to load until it has started, and from there
    it lifts over BLACK_S. A song that plays to its end fades it in over the last BLACK_S. A skip
    darkens it at the same pace from wherever those had it when the skip began, and holds it until
    the song is gone, so the video never flashes back. Anywhere else the video shows.
    """
    timeline, song = state.timeline, state.song
    if timeline.starting:
        return 1.0, False
    skipped = timeline.since_ending
    # The song's own fades, in seconds into BLACK_S, as they stood when the skip began (now if none).
    back = skipped or 0.0
    lifting = (
        BLACK_S - (timeline.since_start - back) if song is not None and timeline.started else 0.0
    )
    ending = BLACK_S - (song.time_left + back) if song is not None else 0.0
    if skipped is not None:
        level = min(max(lifting, ending, 0.0) + skipped, BLACK_S)
        moving = level < BLACK_S
    else:
        level = max(lifting, ending)
        # A paused song's end fade holds still, and one past its end has nothing left to move.
        near_end = song is not None and 0 < song.time_left <= BLACK_S + _BLACK_LEAD_S
        moving = lifting > 0 or near_end and state.mode is not ScreenMode.PAUSED
    return round(min(max(level / BLACK_S, 0.0), 1.0) * BLACK_STEPS) / BLACK_STEPS, moving


def _black_layer(level: float) -> Layer:
    """A full-screen black rect under the cards and the corners; its level is its own opacity."""

    def draw(opacity: float) -> list[str]:
        return [shape_event(0, 0, _FULL_SCREEN, BLACK, level * opacity)]

    return Layer("black", Z_BLACK, draw, fade_s=0)


def compute_layers(state: OverlayState) -> Frame:
    """The layers the TV shows for ``state``, in no particular order (the animator stacks them)."""
    layers: list[Layer] = []
    pill = None if state.hide_url else _address_pill(state)

    if state.mode is not ScreenMode.IDLE:
        layers.extend(during_song_layers(state))
    elif not state.timeline.starting:
        # A big overlay_scale grows the pill over the footer logo; the logo gives way.
        show_footer = pill is None or not pill.overlaps(footer_box())
        layers.extend(inter_song_layers(state, show_footer=show_footer))

    level, black_moving = _black_level(state)
    if level > 0:
        layers.append(_black_layer(level))

    if not state.hide_clock:
        layers.append(_clock_layer(state))
    if pill is not None:
        layers.append(_address_layer(state, pill))
        if state.wifi_qr:
            layers.append(_step_layer(state))

    idle = state.mode is ScreenMode.IDLE
    moving = counting(state) if idle else row_moving(state)
    return Frame(
        tuple(layers),
        animating=moving or black_moving,
        spinning=idle and reels_spinning(state),
    )
