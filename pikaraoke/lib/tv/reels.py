"""The slot-machine scroll that reveals a hidden random pick on the countdown screen.

Pure functions: each reel is worked out from the seconds elapsed in the countdown, so no
animation state is kept between frames. A reel moves down, the next name coming in from above, and
slows to a stop on the real name.
"""

from __future__ import annotations

REVEAL_S = 13.0  # the reels run through the first this many seconds of a hidden pick's countdown
HOLD_S = 5.0  # then the real lines stay up this long before the song starts
# A hidden pick's whole countdown, whatever ``song_countdown`` is
REVEAL_COUNTDOWN_S = REVEAL_S + HOLD_S
REEL_RATE = 6.0  # names a second as a reel starts
# Seconds between frames while a reel spins: at the fades' STEP_S it visibly steps
REEL_FRAME_S = 1 / 30


def stop_times(count: int) -> list[float]:
    """When each of ``count`` reels stops, evenly through the reveal, the last at ``REVEAL_S``."""
    return [REVEAL_S * (i + 1) / count for i in range(count)]


def spins(stop_s: float) -> int:
    """How many names a reel passes before its real one, so it starts at about ``REEL_RATE``."""
    return max(1, round(REEL_RATE * stop_s / 2))


def reel_position(elapsed: float, stop_s: float) -> float:
    """How far a reel has gone, in names, from 0 to ``spins(stop_s)``, easing out to its stop."""
    u = min(1.0, max(0.0, elapsed / stop_s))
    return spins(stop_s) * (1 - (1 - u) ** 2)


def reel_items(names: tuple[str, ...], real: str, count: int) -> list[str]:
    """``count`` names, cycling through ``names``, then the real one."""
    return [names[i % len(names)] for i in range(count)] + [real]


def reel_window(items: list[str], position: float) -> list[tuple[str, float]]:
    """The one or two items in view at ``position``, each with its offset in slot heights.

    An item is drawn at the slot's top plus its offset times the slot's height, so the reel moves
    down and the next name comes in from above.
    """
    k = min(int(position), len(items) - 1)
    f = position - k
    window = [(items[k], f)]
    if f > 0 and k + 1 < len(items):
        window.append((items[k + 1], f - 1))
    return window
