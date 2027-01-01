"""The TV overlay: one render thread that fades layers and sends them to mpv as one ASS string.

Pipeline: provider() -> OverlayState -> compute_layers() -> Animator -> one ASS string -> mpv
``osd-overlay`` (resent only when it differs from the last one sent). Anything that should show
sooner than the next frame (a new song, a setting change, a resize) calls ``wake()``.
"""

from __future__ import annotations

import logging
import threading
import time
import traceback
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Callable, Sequence

from pikaraoke.lib.tv.layer import STEP_S, Layer
from pikaraoke.lib.tv.reels import REEL_FRAME_S
from pikaraoke.lib.tv.screens import compute_layers, qr_code
from pikaraoke.lib.tv.state import OverlayState

if TYPE_CHECKING:
    from pikaraoke.lib.mpv_controller import MpvController

log = logging.getLogger(__name__)

# The one OSD id every layer is drawn on; the order of events in its string is the stacking order.
OSD_ID = 1

# Opacity moves in STEP_S steps, so a 400 ms fade is 8 steps and 8 resends. The first step is
# drawn on the frame the ramp starts, so a fade answers at once and the last step lands 350 ms in.
# A frame comes every STEP_S while something is moving, every REEL_FRAME_S while a reel spins, and
# every _IDLE_S while nothing moves.
_IDLE_S = 0.25
# The corner code takes this many STEP_S steps (0.6 s) to dissolve into a new one.
_SWAP_STEPS = round(0.6 / STEP_S)
# _qr_shown after a failed send: matches no code, so the next frame sends again.
_QR_UNSENT = ("", -1, -1, -1)
# How long stop() waits for a frame in progress to finish.
_STOP_WAIT_S = 2.0


@dataclass(frozen=True)
class _Swap:
    """A crossfade of the corner code under way."""

    from_text: str = field(repr=False)  # can hold the Wi-Fi password
    turned: bool  # from one kind of code to the other, so the labels' words dissolve too
    start: float


@dataclass
class _Entry:
    """One layer the animator knows about, and the opacity ramp it is on."""

    layer: Layer
    place: int  # its index in the latest list that held it; a leaver keeps its last one
    born: int  # tie-break for equal places, so a newcomer draws over the layer it replaces
    start: float  # when the current ramp began
    from_opacity: float
    to_opacity: float
    fade_s: float  # the length of a full 0-1 ramp, fixed when this ramp began
    shown: float  # the opacity last drawn: a reversal ramps on from here

    def opacity(self, now: float) -> tuple[float, bool]:
        """(opacity at ``now``, whether the ramp is still moving)."""
        span = abs(self.to_opacity - self.from_opacity)
        if self.fade_s <= 0 or span == 0:
            return self.to_opacity, False
        steps = max(1, round(self.fade_s / STEP_S))
        # The epsilon keeps a clock that is exactly n steps in from reading as step n - 1.
        moved = (int((now - self.start) / STEP_S + 1e-9) + 1) / steps
        if moved >= span - 1e-9:
            return self.to_opacity, False
        sign = 1 if self.to_opacity > self.from_opacity else -1
        return self.from_opacity + sign * moved, True

    def ramp_to(self, now: float, to_opacity: float, fade_s: float) -> None:
        """Ramp to ``to_opacity`` from the opacity last drawn."""
        self.from_opacity = self.shown
        self.to_opacity = to_opacity
        self.fade_s = fade_s
        self.start = now


class Animator:
    """Fades layers in and out and stacks them into one ASS string.

    A key that appears ramps from 0 to 1. A key that disappears keeps its last ``draw``, ramps to
    0 and is then dropped. A key that comes back mid-fade ramps up from wherever it is.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._entries: dict[str, _Entry] = {}
        self._born = 0

    def frame(self, layers: Sequence[Layer]) -> tuple[str, bool]:
        """The ASS string to show now, and whether any fade is still running."""
        now = self._clock()
        wanted = {layer.key: (place, layer) for place, layer in enumerate(layers)}

        for key, (place, layer) in wanted.items():
            entry = self._entries.get(key)
            if entry is None:
                self._born += 1
                first = 0.0 if layer.fade_s > 0 else 1.0
                self._entries[key] = _Entry(
                    layer, place, self._born, now, first, 1.0, layer.fade_s, first
                )
            else:
                entry.layer, entry.place = layer, place
                if entry.to_opacity != 1.0:
                    entry.ramp_to(now, 1.0, layer.fade_s)
        for key, entry in self._entries.items():
            if key not in wanted and entry.to_opacity != 0.0:
                entry.ramp_to(now, 0.0, entry.layer.fade_s)

        events: list[str] = []
        moving = False
        gone: list[str] = []
        stacked = sorted(
            self._entries.items(), key=lambda kv: (kv[1].layer.z, kv[1].place, kv[1].born)
        )
        for key, entry in stacked:
            opacity, fading = entry.opacity(now)
            entry.shown = opacity
            moving = moving or fading
            if opacity > 0:
                events.extend(entry.layer.draw(opacity))
            elif entry.to_opacity == 0.0:
                gone.append(key)
        for key in gone:
            del self._entries[key]
        return "\n".join(events), moving


class OverlayManager:
    """Draws the TV overlay on its own thread and keeps the QR bitmap where the state wants it.

    ``render_frame()`` is a plain method, so tests drive frames with a fake clock and never start
    the thread. The state provider runs on the thread: it must not take the playback lock.
    """

    def __init__(self, mpv: MpvController, clock: Callable[[], float] = time.monotonic) -> None:
        self._mpv = mpv
        self._clock = clock
        self._animator = Animator(clock)
        self._provider: Callable[[], OverlayState] | None = None
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.Lock()  # guards _invalidated, which the mpv event thread sets
        self._invalidated = False
        # What the TV shows, as far as known: None after a failed send, so the next frame resends
        self._last_sent: str | None = ""
        self._qr_shown: tuple[str, int, int, int] | None = None
        self._qr_mix_shown = 1.0  # how far into its crossfade _qr_shown was sent
        self._wifi_shown = False  # the last frame's code was the Wi-Fi one
        self._swap: _Swap | None = None
        self._last_error: str | None = None

    def set_state_provider(self, provider: Callable[[], OverlayState]) -> None:
        """Register the callable that builds the current OverlayState for each frame."""
        self._provider = provider

    def start(self) -> None:
        """Start the render thread (once)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="tv-overlay", daemon=True)
        self._thread.start()

    def stop(self) -> bool:
        """Stop the render thread and wait for it, so no frame is sent to a closed player.

        False if the thread is still inside a frame after the wait: the caller must then not free
        the player under it. The thread is kept, so ``start()`` cannot run a second one beside it.
        """
        self._stopping.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=_STOP_WAIT_S)
            if self._thread.is_alive():
                log.warning("TV overlay thread did not stop within %.0f s", _STOP_WAIT_S)
                return False
            self._thread = None
        return True

    def wake(self) -> None:
        """Render the next frame now instead of at the next tick."""
        self._wake.set()

    def invalidate(self) -> None:
        """Resend everything still shown on the next frame (the OSD was resized)."""
        with self._lock:
            self._invalidated = True
        self.wake()

    def render_frame(self) -> float:
        """Draw one frame. Returns the seconds to wait before the next one."""
        if self._provider is None:
            return _IDLE_S
        started = self._clock()
        state = self._provider()
        code = qr_code(state)
        mix = self._follow_swap(state, code)
        if self._swap is not None and self._swap.turned:
            state = replace(state, swap_mix=mix)
        frame = compute_layers(state)
        text, fading = self._animator.frame(frame.layers)
        with self._lock:
            force, self._invalidated = self._invalidated, False

        if text:
            if text != self._last_sent or force:
                self._last_sent = text if self._mpv.osd_overlay(OSD_ID, text) else None
        elif self._last_sent != "":
            if self._mpv.clear_osd(OSD_ID):
                self._last_sent = ""

        self._apply_qr(code, mix, force)
        if frame.spinning:
            # Less what this frame took, which on top of the wait would hold the reels under 30
            return max(0.0, REEL_FRAME_S - (self._clock() - started))
        return STEP_S if frame.animating or fading or self._swap else _IDLE_S

    def _follow_swap(self, state: OverlayState, code: tuple[str, int, int, int] | None) -> float:
        """Start, keep or end the crossfade of the corner code.

        Returns how far it has come, 0-1, and 1 when none is running. Only a change of the text
        alone crossfades: a code that appears, moves or resizes does so at once, and so does the
        one sent again after a failed send.
        """
        now = self._clock()
        shown = self._qr_shown
        is_wifi = code is not None and code[0] == state.wifi_qr
        if code is None or shown is None or code[1:] != shown[1:]:
            self._swap = None
        elif code[0] != shown[0]:
            # A new address or network changes the text without changing which code is up
            self._swap = _Swap(shown[0], is_wifi != self._wifi_shown, now)
        self._wifi_shown = is_wifi

        if self._swap is None:
            return 1.0
        # Steps as a layer's fade takes them: the first on the frame it starts
        mix = (int((now - self._swap.start) / STEP_S + 1e-9) + 1) / _SWAP_STEPS
        if mix < 1:
            return mix
        self._swap = None
        return 1.0

    def _apply_qr(self, code: tuple[str, int, int, int] | None, mix: float, force: bool) -> None:
        """Redraw the QR bitmap only when its text, place, size, blend or visibility changes.

        A send that failed is retried on the next frame.
        """
        if code is None:
            if self._qr_shown is not None and self._mpv.remove_qr_bitmap():
                self._qr_shown = None
        elif force or (code, mix) != (self._qr_shown, self._qr_mix_shown):
            fade = None if self._swap is None else (self._swap.from_text, mix)
            sent = self._mpv.send_qr_bitmap(*code, fade=fade)
            self._qr_shown, self._qr_mix_shown = code if sent else _QR_UNSENT, mix

    def _run(self) -> None:
        while not self._stopping.is_set():
            self._wake.clear()  # before the frame, so a wake during it brings the next one at once
            try:
                wait_s = self.render_frame()
                self._last_error = None
            except Exception as exc:  # the thread must outlive any one bad frame
                wait_s = _IDLE_S
                # Repeats are told apart by type and raise site, not message, so a failure that
                # names a changing value is still logged once rather than on every frame.
                where = traceback.extract_tb(exc.__traceback__)[-1]
                key = f"{type(exc).__name__} at {where.filename}:{where.lineno}"
                if key != self._last_error:
                    log.exception("TV overlay frame failed")
                self._last_error = key
            self._wake.wait(timeout=wait_s)
