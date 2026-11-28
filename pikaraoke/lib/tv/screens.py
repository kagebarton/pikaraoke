"""What the TV shows, as layers computed from an OverlayState alone.

A layer is one thing that can fade in and out (the clock pill, a card). ``compute_layers`` lists
the ones the state wants; the animator in ``overlay_manager`` fades them and stacks them into the
one ASS string mpv draws.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from pikaraoke.lib.tv.draw import rrect_path, shape_event, text_event
from pikaraoke.lib.tv.legacy import legacy_events
from pikaraoke.lib.tv.state import OverlayState
from pikaraoke.lib.tv.text_fit import text_width

FADE_S = 0.4

# The canvas every size on the boards is drawn on; the overlay is sent as 1920 x 1080.
CANVAS_W = 1920
CANVAS_H = 1080

# Stacking: a higher z draws over a lower one.
Z_BLACK, Z_SCREEN, Z_CORNERS = 0, 1, 2

_QR_SIZE = 180

_WHITE = "#ffffff"
_TEAL = "#1abc9c"
_PILL_OPACITY = 0.4
_PILL_RADIUS = 10

_BOLD, _REGULAR = 700, 400


@dataclass(frozen=True)
class Layer:
    key: str  # identity: a new key fades in, a vanished one fades out
    z: int
    draw: Callable[[float], list[str]]  # opacity 0-1 -> ASS events
    fade_s: float = FADE_S  # 0 = appears and goes at once


@dataclass(frozen=True)
class Frame:
    layers: tuple[Layer, ...]
    animating: bool = False  # something moves on its own, so the next frame comes soon


def _pill(x: float, y: float, w: float, h: float, scale: float, opacity: float) -> str:
    return shape_event(
        x, y, rrect_path(w, h, _PILL_RADIUS * scale), "#000000", _PILL_OPACITY * opacity
    )


def _clock_layer(state: OverlayState) -> Layer:
    """Bottom-left pill: the time of day in Bold 52."""
    s = state.overlay_scale
    px, pad_x, line_height = 52 * s, 12 * s, 1.15
    w = text_width(state.clock_text, px, _BOLD) + 2 * pad_x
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
                color=_WHITE,
                weight=_BOLD,
                opacity=opacity,
                line_height=line_height,
            ),
        ]

    return Layer("corner:clock", Z_CORNERS, draw)


def _address_layer(state: OverlayState) -> Layer:
    """Bottom-right pill: "Add a song" in Bold, then the server's URL in teal."""
    s = state.overlay_scale
    px, pad_x, pad_y, gap, line_height = 34 * s, 12 * s, 2 * s, 14 * s, 1.2
    label = "Add a song"
    label_w = text_width(label, px, _BOLD)
    w = pad_x + label_w + gap + text_width(state.server_url, px, _REGULAR) + pad_x
    h = 2 * pad_y + px * line_height
    x, y = CANVAS_W - state.overlay_margin - w, CANVAS_H - state.overlay_margin - h

    def draw(opacity: float) -> list[str]:
        top = y + pad_y
        return [
            _pill(x, y, w, h, s, opacity),
            text_event(
                x + pad_x,
                top,
                label,
                px=px,
                color=_WHITE,
                weight=_BOLD,
                opacity=opacity,
                line_height=line_height,
            ),
            text_event(
                x + pad_x + label_w + gap,
                top,
                state.server_url,
                px=px,
                color=_TEAL,
                weight=_REGULAR,
                opacity=opacity,
                line_height=line_height,
            ),
        ]

    return Layer("corner:address", Z_CORNERS, draw)


def qr_placement(state: OverlayState) -> tuple[int, int, int] | None:
    """Where the QR bitmap goes: (x, y, side) in screen px, or None when it is hidden.

    The bitmap overlay works in screen px, not on the 1920 x 1080 canvas, so canvas sizes are
    multiplied by the screen's height over 1080.
    """
    if state.hide_url:
        return None
    k = state.screen_h / CANVAS_H
    edge = round(state.overlay_margin * k)
    return edge, edge, round(_QR_SIZE * state.overlay_scale * k)


def compute_layers(state: OverlayState) -> Frame:
    """The layers the TV shows for ``state``, in no particular order (the animator stacks them)."""
    layers: list[Layer] = []

    events = legacy_events(state)
    if events:
        layers.append(Layer("legacy", Z_SCREEN, lambda _opacity: events, fade_s=0))

    if not state.hide_clock:
        layers.append(_clock_layer(state))
    if not state.hide_url:
        layers.append(_address_layer(state))

    return Frame(tuple(layers))
