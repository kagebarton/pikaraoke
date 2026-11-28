"""The immutable snapshot the TV screens are drawn from."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from pikaraoke.lib.tv.queue_view import QueueView
from pikaraoke.lib.tv.timeline import TimelineSnapshot


class ScreenMode(Enum):
    IDLE = "idle"  # placeholder loaded; splash overlays visible
    PLAYING = "playing"  # video playing
    PAUSED = "paused"  # video paused


@dataclass(frozen=True)
class QueuedSong:
    """Minimal queue entry consumed by overlays.

    Decoupled from the queue dict so overlay logic stays pure. The future
    "next N songs" overlay will receive a list of these.
    """

    title: str
    singer: str


@dataclass(frozen=True)
class OverlayState:
    """Immutable snapshot of all data compute_layers needs.

    Built once per frame by PlaybackController.build_overlay_state().
    """

    mode: ScreenMode
    now_playing_title: str | None
    queue_preview: tuple[QueuedSong, ...]
    semitones: int
    position: float
    duration: float
    screen_h: int
    # preference snapshot
    hide_url: bool
    hide_now_playing: bool
    hide_clock: bool
    server_url: str
    song_countdown: int  # seconds, as saved: what the screen shows before its countdown starts
    # dual-stem vocal volume (for timecode overlay)
    dual_stem: bool = False
    vocal_volume: float = 0.0
    singer_name: str = ""
    # user-facing multiplier scaling every overlay (1.0 = default size)
    overlay_scale: float = 1.0
    # px in from every screen edge, on the 1920 x 1080 canvas; not scaled by overlay_scale
    overlay_margin: int = 16
    # the wall clock as shown in the corner ("9:42 PM"), read by the caller so frames stay pure
    clock_text: str = ""
    # the queue as the screen between songs shows it, and the countdown running on it
    queue: QueueView = QueueView()
    timeline: TimelineSnapshot = TimelineSnapshot()
