"""What every TV screen is built from: a layer, the frame that lists them, and the canvas.

A layer is one thing that can fade in and out (the clock pill, a card). The screens list the ones
the state wants; the animator in ``overlay_manager`` fades them and stacks them into the one ASS
string mpv draws. This module holds the types so each screen can build layers without importing
``screens``, which imports them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

FADE_S = 0.4
# How long a song takes to fade to black at its end (and out of black at its start).
BLACK_S = 1.0
# Every fade moves in steps this long, and the animator draws a frame per step while anything
# moves. The black and a skip's music fade take the same BLACK_STEPS, so sound and picture match.
STEP_S = 0.05
BLACK_STEPS = round(BLACK_S / STEP_S)

# The canvas every size on the boards is drawn on; the overlay is sent as 1920 x 1080.
CANVAS_W = 1920
CANVAS_H = 1080

# Stacking: a higher z draws over a lower one.
Z_BLACK, Z_SCREEN, Z_CORNERS = 0, 1, 2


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
    spinning: bool = False  # a reel scrolls, so it comes sooner still
