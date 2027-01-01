"""The immutable snapshot the TV screens are drawn from."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

from pikaraoke.lib.tv.queue_view import QueueView
from pikaraoke.lib.tv.timeline import TimelineSnapshot


class ScreenMode(Enum):
    IDLE = "idle"  # placeholder loaded; the screen between songs
    PLAYING = "playing"  # video playing
    PAUSED = "paused"  # video paused


@dataclass(frozen=True)
class NowSong:
    """The song on screen, as the cards show it."""

    song: str
    artist: str  # "" when the title has no artist in it
    singer: str
    semitones: int
    dual_stem: bool  # has separate vocal and music tracks, so a vocal level to show
    vocal_volume: float  # 0.0-1.0, meaningful only when dual_stem
    position: float  # seconds into the video, as mpv reports it
    duration: float  # 0 until mpv reports one

    @property
    def time_left(self) -> float:
        """Seconds to the end; infinite until mpv reports a duration, so nothing near the end
        ever shows for a song of unknown length."""
        return self.duration - self.position if self.duration > 0 else math.inf


@dataclass(frozen=True)
class OverlayState:
    """Immutable snapshot of all data compute_layers needs.

    Built once per frame by PlaybackController.build_overlay_state().
    """

    mode: ScreenMode
    screen_h: int
    # preference snapshot
    hide_url: bool
    hide_now_playing: bool
    hide_clock: bool
    server_url: str
    song_countdown: int  # seconds, as saved: what the screen shows before its countdown starts
    # the code that joins the host's Wi-Fi, while it takes turns with the remote's; holds the
    # password, so it is left out of the repr
    wifi_qr: str | None = field(default=None, repr=False)
    wifi_turn: bool = False  # the Wi-Fi code's turn; else the remote's
    # how far the labels under the code have dissolved into this turn's words, 0-1; the overlay
    # thread sets it while it crossfades the codes
    swap_mix: float = 1.0
    # the song playing or loading; None between songs
    song: NowSong | None = None
    # user-facing multiplier scaling the corners and the cards (1.0 = default size)
    overlay_scale: float = 1.0
    # px in from every screen edge, on the 1920 x 1080 canvas; not scaled by overlay_scale
    overlay_margin: int = 16
    # the wall clock as shown in the corner ("9:42 PM"), read by the caller so frames stay pure
    clock_text: str = ""
    # the queue as the screens show it, and the clocks running on it
    queue: QueueView = QueueView()
    timeline: TimelineSnapshot = TimelineSnapshot()
