"""MPV controller using python-mpv (libmpv) bindings."""

from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from typing import Callable

import mpv
import qrcode
from PIL import Image

from pikaraoke.lib.overlay_manager import OverlayManager
from pikaraoke.lib.tv.fonts import FONT_NAME, FONTS_DIR, KARAOKE_PLAYBACK_PX
from pikaraoke.lib.tv.state import OverlayState

# ── Lyric style ────────────────────────────────────────────────────────────────
# Karaoke .ass files keep the style they were generated with (Arial 60). Playback redraws it in
# Lato Bold 66 (Lato's lowercase runs ~10% shorter per size, so 66 matches Arial 60), so no file
# needs regenerating.
KARAOKE_STYLE_OVERRIDES = (
    f"Karaoke.Fontname={FONT_NAME},Karaoke.Fontsize={KARAOKE_PLAYBACK_PX},Karaoke.Bold=-1"
)

# SRT lines get the same look. mpv sizes them in pixels of a 720-line window, so 44 draws like
# the .ass files' 66 on their 1080 canvas.
SRT_STYLE = {
    "sub-ass-override": "no",
    "sub-font": FONT_NAME,
    "sub-font-size": 44,
    "sub-color": "#FFD700",
    "sub-border-color": "#000000",
    "sub-border-size": 3,
    "sub-shadow-offset": 2,
    "sub-shadow-color": "#80000000",
    "sub-bold": "yes",
    "sub-margin-y": 100,
}

# The karaoke sweep runs this far ahead of the timed words, so a singer sees each one coming.
# Applied at playback only: the .ass files and the pipeline keep the true timing.
KARAOKE_SWEEP_LEAD_S = 0.1

log = logging.getLogger(__name__)

# One `xrandr --listmonitors` row: " 1: +HDMI-A-0 1920/521x1080/293+0+0  HDMI-A-0",
# where a `*` before the name marks the primary monitor.
_MONITOR_ROW = re.compile(r"^\s*(\d+):\s+\+?(\*?)\S")


def _tv_screen_index() -> int | None:
    """mpv screen index of the first non-primary monitor, or None with fewer than two.

    The TV is the second screen on a box that also has its own display; mpv numbers
    X11 screens in `xrandr --listmonitors` order. None (no xrandr, one monitor, or a
    failed query) leaves the window where the window manager puts it.
    """
    if not shutil.which("xrandr"):
        return None
    try:
        out = subprocess.run(
            ["xrandr", "--listmonitors"], capture_output=True, text=True, timeout=2, check=True
        ).stdout
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Could not list monitors (%s); opening the player windowed", e)
        return None
    rows = [m for m in map(_MONITOR_ROW.match, out.splitlines()) if m]
    if len(rows) < 2:
        return None
    return next((int(m.group(1)) for m in rows if not m.group(2)), None)


# ── Rubberband filter presets ───────────────────────────────────────────────
# smoothing=536870912 is 0x20000000, RubberBandOptionEngineFiner: the R3 engine. FFmpeg's
# filter has no engine option, but ORs the raw smoothing int into the flags it passes on.
# Needs librubberband 3+; an older one ignores the bit and silently stays on R2.
_RB_R3 = "pitchq=quality:channels=together:smoothing=536870912"
_RB_PRESERVED = f"{_RB_R3}:formant=preserved"  # vocal stem and full mix
_RB_SHIFTED = f"{_RB_R3}:formant=shifted"  # nonvocal stem


def _semiround(val: float, decimals: int = 4) -> float:
    """Round to avoid floating-point noise in filter strings."""
    return round(val, decimals)


def _safe(method):
    """Catch and log exceptions from mpv calls; return None on failure.

    Applied to every public method that touches the player so a transient
    libmpv error or a ShutdownError during teardown does not crash the caller.
    Not applied to start/quit (failures there are fatal and must propagate).
    """

    def wrapper(self, *args, **kwargs):
        if self._player is None:
            return None
        try:
            return method(self, *args, **kwargs)
        except mpv.ShutdownError:
            return None
        except Exception:
            log.exception("MpvController.%s failed", method.__name__)
            return None

    wrapper.__name__ = method.__name__
    return wrapper


def _qr_image(text: str, side: int) -> Image.Image:
    """``text`` as an RGBA QR code ``side`` px square."""
    # box_size 10 makes a source bigger than it is shown, so it is scaled down and stays crisp
    qr = qrcode.QRCode(version=1, box_size=10, border=2)
    qr.add_data(text)
    qr.make(fit=True)
    code = qr.make_image(fill_color="black", back_color="white").get_image()
    return code.convert("RGBA").resize((side, side))


class MpvController:
    """Thin wrapper around a libmpv instance and its property observers.

    Manages the MPV lifecycle, sends commands via python-mpv, and owns the
    TV overlay's render thread. Does not contain business
    logic -- PlaybackController orchestrates.
    """

    def __init__(self) -> None:
        self._player: mpv.MPV | None = None
        self._lock = threading.RLock()  # guards filter rebuilds and pause writes
        self._duration_ready = threading.Event()
        self.is_running = False
        self._video_crop_supported = False  # set by start(): libmpv before 0.38 has no video-crop

        # Observer-tracked state (read by PlaybackController)
        self.position: float = 0.0
        self.duration: float = 0.0
        self.is_idle: bool = True
        # Not observed: written wherever this class sets mpv's pause, so a
        # caller reading it right after a change never sees the old value.
        self.is_paused: bool = False

        # OSD dimensions (coalesced from two observers)
        self._current_osd_dim: list[int | None] = [None, None]
        self._fired_osd_dim: tuple[int | None, int | None] = (None, None)

        # Playback filter state (needed for live rebuild)
        self._current_pitch: float = 1.0
        self._current_normalization_db: float | None = None
        self._dual_stem: bool = False
        self._current_vocal_volume: float = 1.0

        # Subtitle mode state
        self._available_subs: dict[str, str | None] = {"ass": None, "srt": None}
        self._current_sub_mode: str = "off"
        self._subtitle_delay: float = 0.0
        self._subtitle_scale: float = 1.0
        self._subtitle_pos_offset: float = 0.0

        # Audio backend
        self._audio_backend: str | None = None

        # The TV overlay's render thread; started by start(), stopped by quit()
        self._overlay_manager = OverlayManager(self)

        # Callback -- set via set_callbacks() before start()
        self._on_song_end: Callable[[], None] | None = None

        # Preferences -- set by Karaoke before calling start()
        self._preferences = None

        self._placeholder_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "static",
            "images",
            "placeholder.png",
        )

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def set_callbacks(self, on_song_end: Callable[[], None]) -> None:
        """Register the application callback. Call before start()."""
        self._on_song_end = on_song_end

    def set_overlay_state_provider(self, provider: Callable[[], OverlayState]) -> None:
        """Register a callable that builds the current OverlayState for each overlay frame.

        Called once by Karaoke during wiring. The provider runs on the overlay thread, so it
        must not take the playback lock.
        """
        self._overlay_manager.set_state_provider(provider)

    @property
    def osd_size(self) -> tuple[int, int]:
        """Current (width, height) of the mpv OSD, defaulting to 1920x1080.

        Returns the last values received via osd-width/osd-height observers
        rather than querying the player, so it is safe to call at any time.
        """
        w, h = self._current_osd_dim
        return (int(w) if w else 1920, int(h) if h else 1080)

    @property
    def duration_ready(self) -> threading.Event:
        """Event set when duration > 0 is known; cleared on each play()."""
        return self._duration_ready

    _AUTO_DEVICE = {"name": "auto", "description": "Autoselect device"}

    def list_audio_devices(self) -> list[dict[str, str]]:
        """Available libmpv audio output devices for the running player.

        Reads ``audio-device-list`` from the active mpv instance. Returns a
        single ``auto`` entry when the player is not yet running or libmpv
        cannot enumerate devices.
        """
        if self._player is None:
            return [dict(self._AUTO_DEVICE)]
        try:
            raw = self._player.audio_device_list or []
        except (AttributeError, RuntimeError, OSError) as e:
            log.warning("Failed to enumerate audio devices: %s", e)
            return [dict(self._AUTO_DEVICE)]
        return [
            {"name": str(dev.get("name", "")), "description": str(dev.get("description", ""))}
            for dev in raw
        ]

    def start(self, audio_device: str | None = None, audio_delay: float = 0.0) -> None:
        """Create the libmpv instance, register observers, load placeholder.

        Args:
            audio_device: Optional libmpv audio device name (e.g. ``pipewire/xrdp-sink``).
                When ``None`` or ``"auto"`` the OS default is used. Names that are
                not present in ``audio-device-list`` fall back to auto with a warning.
            audio_delay: Global A/V sync offset in seconds. Negative delays the
                video so externally-routed audio (e.g. SPDIF loop through a mixer)
                lines up at the TV.
        """
        tv = _tv_screen_index()
        # Fullscreen on the TV when there is a second screen; `f` still toggles it.
        tv_opts = {"screen": tv, "fs_screen": tv, "fullscreen": True} if tv is not None else {}
        self._player = mpv.MPV(
            idle=True,
            force_window=True,
            image_display_duration="inf",
            osd_margin_x=0,
            osd_margin_y=0,
            # Size and place karaoke (.ass) lyrics against the screen, not the
            # video picture, so a letterboxed video doesn't shrink and raise them.
            sub_ass_scale_with_window=True,
            sub_ass_force_margins=True,
            sub_ass_style_overrides=KARAOKE_STYLE_OVERRIDES,
            # Load the bundled Lato, so no font has to be installed on the host.
            osd_fonts_dir=str(FONTS_DIR),
            sub_fonts_dir=str(FONTS_DIR),
            terminal=False,
            input_vo_keyboard=True,
            **tv_opts,
        )
        p = self._player
        self._video_crop_supported = p.mpv_version_tuple >= (0, 38, 0)
        if not self._video_crop_supported:
            log.info("This libmpv is older than 0.38: black bars will not be cropped")

        if audio_device and audio_device != "auto":
            available = {d["name"] for d in self.list_audio_devices()}
            if audio_device in available:
                p["audio-device"] = audio_device
            else:
                log.warning(
                    "Saved audio device %r not available; falling back to auto", audio_device
                )
        if audio_delay:
            p["audio-delay"] = float(audio_delay)
        p.observe_property("time-pos", self._on_time_pos)
        p.observe_property("duration", self._on_duration)
        p.observe_property("idle-active", self._on_idle_active)
        p.observe_property("osd-width", self._on_osd_dim)
        p.observe_property("osd-height", self._on_osd_dim)

        @p.on_key_press("f")
        def _toggle_fullscreen():
            p.fullscreen = not p.fullscreen

        self.load_placeholder()
        self.apply_srt_style()

        try:
            self._audio_backend = self._detect_audio_backend()
        except RuntimeError:
            log.warning("No audio server found (wpctl/pactl/amixer). Volume controls disabled.")
            self._audio_backend = None

        self.is_running = True
        self._overlay_manager.start()
        log.info("MPV started successfully (python-mpv / libmpv)")

    def quit(self) -> None:
        """Shut down the libmpv instance cleanly."""
        self.is_running = False
        # Before the player goes: no frame may reach a closed mpv. A render thread stuck in a
        # frame may still be using the handle, so it is left for process exit, not terminated.
        overlay_stopped = self._overlay_manager.stop()
        p = self._player
        if p is not None:
            self._player = None
            try:
                p.quit(0)
                p.wait_for_shutdown()
            except Exception:
                log.debug("mpv quit/wait_for_shutdown raised during teardown", exc_info=True)
            if overlay_stopped:
                try:
                    p.terminate()
                except Exception:
                    log.debug("mpv terminate raised during teardown", exc_info=True)
        log.info("MPV stopped")

    # ── Observer callbacks ─────────────────────────────────────────────────────
    # All run on python-mpv's event-dispatch thread. Must NOT call blocking
    # primitives (wait_for_property, wait_for_event) -- that would deadlock.

    def _on_time_pos(self, _name, value):
        try:
            if value is None:
                return
            self.position = float(value)
        except Exception:
            log.exception("_on_time_pos error")

    def _on_duration(self, _name, value):
        try:
            if value is not None and float(value) > 0:
                self.duration = float(value)
                self._duration_ready.set()
        except Exception:
            log.exception("_on_duration error")

    def _on_idle_active(self, _name, value):
        # not self.is_idle guards against re-entry: placeholder loads and
        # programmatic stop() both set is_idle = True before triggering mpv idle.
        try:
            if value is True and not self.is_idle:
                self.is_idle = True
                if self._on_song_end:
                    self._on_song_end()
        except Exception:
            log.exception("_on_idle_active error")

    def _on_osd_dim(self, name, value):
        # Each observer delivers one dimension at a time. Coalesce into a pair
        # and fire resize only when the complete (w, h) pair changes.
        try:
            if value is None:
                return
            if "width" in name:
                self._current_osd_dim[0] = value
            else:
                self._current_osd_dim[1] = value
            w, h = self._current_osd_dim
            if w is None or h is None:
                return
            pair = (w, h)
            if pair == self._fired_osd_dim:
                return
            self._fired_osd_dim = pair
            self._overlay_manager.invalidate()
        except Exception:
            log.exception("_on_osd_dim error")

    # ── Playback ───────────────────────────────────────────────────────────────

    def play(
        self,
        file_path: str,
        semitones: int = 0,
        *,
        ass_path: str | None = None,
        srt_path: str | None = None,
        initial_sub_mode: str = "off",
        subtitle_delay: float = 0.0,
        subtitle_scale: float = 1.0,
        subtitle_pos_offset: float = 0.0,
        normalization_db: float | None = None,
        vocal_path: str | None = None,
        nonvocal_path: str | None = None,
        vocal_volume: float = 1.0,
        video_crop: str | None = None,
    ) -> None:
        """Load a file and start playback with pitch/normalization/subtitles.

        ``video_crop`` is an mpv ``video-crop`` value (``WxH+X+Y``) that crops black bars baked
        into the picture; ignored on a libmpv too old to have it.
        """
        p = self._player
        if p is None:  # never started, or torn down on another thread
            return
        pitch = 2 ** (semitones / 12)
        self._current_pitch = pitch
        self._current_normalization_db = normalization_db

        # Store available subtitle paths and resolve initial mode
        self._available_subs = {"ass": ass_path, "srt": srt_path}
        self._current_sub_mode = initial_sub_mode
        self._subtitle_delay = subtitle_delay
        self._subtitle_scale = subtitle_scale
        self._subtitle_pos_offset = subtitle_pos_offset

        # Dual-stem state
        self._dual_stem = bool(vocal_path and nonvocal_path)
        self._current_vocal_volume = vocal_volume

        # Set before loadfile to guard _on_idle_active
        self.is_idle = False

        try:
            with self._lock:
                p.pause = False  # also clear MPV's pause property (pause-on-start fix)
                self.is_paused = False
            p.volume = 100  # a skip's fade left it at 0
            self.position = 0.0

            # Reset duration alongside the readiness event: if _on_duration never
            # fires for the new file (the wait below times out) self.duration must
            # not retain the previous song's value. play() and the observer are the
            # only writers.
            self.duration = 0.0
            self._duration_ready.clear()
            self._fired_osd_dim = (None, None)  # force overlay refresh on resize
            # A per-file option ends with the file, so the idle screen and the next song
            # start uncropped without anything having to clear it.
            options = (
                {"video_crop": video_crop} if video_crop and self._video_crop_supported else {}
            )
            if options:
                log.info("Cropping black bars: %s", video_crop)
            p.loadfile(file_path, **options)

            if not self._duration_ready.wait(timeout=5):
                log.warning("Duration not ready after 5s -- proceeding anyway")

            # Add audio tracks for dual-stem playback. audio-add is processed
            # asynchronously by the libmpv core, so wait for both tracks to
            # register before building a filter that references [aid2]/[aid3] --
            # a fixed sleep races the core (too short drops the filter inputs).
            if self._dual_stem:
                before = self._audio_track_count()
                p.command("audio-add", vocal_path, "auto")
                p.command("audio-add", nonvocal_path, "auto")
                self._wait_for_audio_tracks(before + 2, timeout=2.0)

            filter_str = self.build_filter(
                pitch,
                normalization_db,
                dual_stem=self._dual_stem,
                vocal_volume=vocal_volume,
            )
            with self._lock:
                p.lavfi_complex = filter_str

            # Apply subtitle mode after lavfi-complex is set (skip_remove=True
            # on initial play to avoid segfault when lavfi-complex is active)
            self._apply_subtitle_mode(
                initial_sub_mode, skip_remove=True, subtitle_delay=subtitle_delay
            )

            # Final synchronous read as a fallback; keep the observer's value if the
            # read isn't ready (don't clobber a known-good duration with 0.0).
            synced_duration = float(p.duration or 0.0)
            if synced_duration > 0:
                self.duration = synced_duration
        except mpv.ShutdownError:
            # quit() ran on another thread mid-play; abort cleanly.
            log.debug("play() aborted: mpv shutting down")
            return
        # no set_mode — caller decides when to render

    def _audio_track_count(self) -> int:
        """Number of audio tracks libmpv currently reports (0 if unavailable)."""
        p = self._player
        if p is None:
            return 0
        try:
            return sum(1 for t in (p.track_list or []) if t.get("type") == "audio")
        except Exception:
            return 0

    def _wait_for_audio_tracks(self, target: int, timeout: float) -> None:
        """Block until libmpv reports at least ``target`` audio tracks, or timeout.

        Replaces a fixed post-``audio-add`` sleep: the libmpv core registers
        added tracks asynchronously, so polling the track list is both faster
        on a quick core and safe on a slow one.
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._audio_track_count() >= target:
                return
            time.sleep(0.01)
        log.warning(
            "Dual-stem audio tracks not ready after %.1fs (have %d, want %d)",
            timeout,
            self._audio_track_count(),
            target,
        )

    def stop(self) -> None:
        """Stop playback and return to idle/placeholder."""
        p = self._player
        if p is None:  # already torn down
            return
        # is_idle must be set True BEFORE clearing lavfi_complex. The
        # _on_idle_active observer fires on the MPV event thread when the
        # filter clear causes the player to go idle, and its guard
        # `if value is True and not self.is_idle` is what keeps it from
        # re-entering on_song_end. self._lock serializes the clear, so a second
        # on_song_end on the event thread would block on it while stop() runs.
        self.is_idle = True
        try:
            with self._lock:
                p.lavfi_complex = ""
                self.position = 0.0
                self.duration = 0.0
                self.is_paused = False
                p.pause = False  # also clear MPV's pause property (pause-on-start fix)
        except mpv.ShutdownError:
            # quit() ran on another thread; the player is gone, nothing to stop.
            pass
        # no set_mode — caller decides when to render/load placeholder

    @_safe
    def seek(self, position: float) -> None:
        """Seek to absolute position in seconds."""
        self._player.command("seek", position, "absolute")

    @_safe
    def set_paused(self, paused: bool) -> bool:
        """Set the pause state; returns whether it changed.

        Set, not cycled: two requests for the same state (a phone's retry) must not undo each
        other.
        """
        with self._lock:
            if bool(self._player.pause) == paused:
                return False
            self._player.pause = paused
            self.is_paused = paused
            return True

    @_safe
    def set_pitch(self, semitones: int) -> None:
        """Live mid-song pitch change: rebuild lavfi-complex with new pitch."""
        self._current_pitch = 2 ** (semitones / 12)
        self._rebuild_lavfi_complex()

    @_safe
    def set_vocal_volume(self, volume: float) -> None:
        """Live vocal volume change: rebuild lavfi-complex with the new volume.

        Only works when dual-stem is active; no-op otherwise. The UI debounces
        the slider, so this fires once per adjustment rather than per drag step.
        """
        if not self._dual_stem:
            return
        self._current_vocal_volume = volume
        self._rebuild_lavfi_complex()

    @_safe
    def set_normalization(self, db: float | None) -> None:
        """Live gain change for the stem remix (the target or the switch changed).

        A song without stems has no gain stage, so there is no graph to rebuild.
        """
        self._current_normalization_db = db
        if self._dual_stem:
            self._rebuild_lavfi_complex()

    def _rebuild_lavfi_complex(self) -> None:
        """Rebuild lavfi-complex from current pitch/normalization/vocal state.

        The shared tail of set_pitch(), set_vocal_volume() and set_normalization():
        each mutates one piece of live filter state, then calls this to rebuild the
        whole graph from the current state and swap it in under the player lock.
        """
        filter_str = self.build_filter(
            self._current_pitch,
            self._current_normalization_db,
            dual_stem=self._dual_stem,
            vocal_volume=self._current_vocal_volume,
        )
        with self._lock:
            self._player.lavfi_complex = filter_str

    @_safe
    def _apply_subtitle_mode(
        self, mode: str, *, skip_remove: bool = False, subtitle_delay: float = 0.0
    ) -> None:
        """Atomic: update state, remove current sub, add new, apply delay.

        Invariant: with a subtitle file showing, sub_delay is -KARAOKE_SWEEP_LEAD_S for
        'karaoke' and the user's delay for 'srt'; otherwise it is 0.0.

        Args:
            mode: One of 'karaoke', 'srt', 'off'.
            skip_remove: When True, keep mpv's current track until a new one
                is added. Used on initial play, where sub_add(..., "select")
                replaces whatever mpv picked by itself. With no file to add,
                the track is deselected anyway: mpv selects a video's embedded
                track on its own, which would show in any mode.
            subtitle_delay: The user's delay, applied only when mode is 'srt'.
        """
        prev_mode = self._current_sub_mode
        self._current_sub_mode = mode
        path = None
        if mode == "karaoke":
            path = self._available_subs.get("ass")
        elif mode == "srt":
            path = self._available_subs.get("srt")

        has_file = bool(path and os.path.exists(path))
        if not skip_remove or not has_file:
            # sid="no" is safe with lavfi-complex active; sub-remove segfaults libmpv.
            self._player.sid = "no"

        if has_file:
            self._player.sub_add(path, "select")
            if mode == "srt":
                self.apply_srt_style()
                self._player.sub_delay = float(subtitle_delay)
            else:
                self._player.sub_delay = -KARAOKE_SWEEP_LEAD_S
            self._apply_subtitle_style()
        else:
            self._player.sub_delay = 0.0

    @_safe
    def set_sub_mode(self, mode: str) -> None:
        """Public wrapper for subtitle mode changes (skip_remove=False).

        When switching to 'srt' mode, applies the current subtitle delay.
        """
        self._apply_subtitle_mode(mode, skip_remove=False, subtitle_delay=self._subtitle_delay)

    @_safe
    def set_subtitle_delay(self, seconds: float) -> None:
        """Store the user's subtitle delay, applying it now if SRT is showing.

        The delay is for SRT only; writing it in karaoke mode would cancel the sweep lead.
        """
        self._subtitle_delay = float(seconds)
        if self._current_sub_mode == "srt":
            self._player.sub_delay = float(seconds)

    @_safe
    def set_subtitle_style(self, scale: float, pos_offset: float) -> None:
        """Set subtitle size scale and vertical offset on the running player."""
        self._subtitle_scale = float(scale)
        self._subtitle_pos_offset = float(pos_offset)
        self._apply_subtitle_style()

    @_safe
    def _apply_subtitle_style(self) -> None:
        """Push subtitle size/position to mpv for the active subtitle mode.

        `sub-scale` multiplies the font size. `sub-pos` is mpv's vertical line
        position (0 = top, 100 = default bottom, 150 = below frame), so a
        positive offset raises the subtitle by lowering sub-pos.

        For karaoke (.ass) the script defines its own style, so `sub-ass-override`
        must be raised to 'scale' for size/position to take effect; that level
        leaves the karaoke fill (\\k) timing tags intact. SRT is plain text and
        honours the options directly, so override stays 'no'.
        """
        self._player.sub_scale = self._subtitle_scale
        self._player.sub_pos = max(0, min(150, int(round(100 - self._subtitle_pos_offset))))
        self._player.sub_ass_override = "scale" if self._current_sub_mode == "karaoke" else "no"

    @_safe
    def set_audio_delay(self, seconds: float) -> None:
        """Set global A/V sync offset on the running player.

        Negative values delay the video relative to audio, compensating for
        externally-routed audio loops (e.g. SPDIF out → mixer → SPDIF in).
        """
        self._player["audio-delay"] = float(seconds)

    @_safe
    def restart(self) -> None:
        """Seek to 0 and unpause."""
        self._player.command("seek", 0, "absolute")
        with self._lock:
            self._player.pause = False
            self.is_paused = False

    # ── Overlay rendering ─────────────────────────────────────────────────────

    def tick_overlays(self) -> None:
        """Draw the overlay now instead of at the render thread's next tick."""
        self._overlay_manager.wake()

    # ── OSD / Overlay ──────────────────────────────────────────────────────────

    @_safe
    def osd_overlay(
        self, overlay_id: int, data: str, res_x: int = 1920, res_y: int = 1080
    ) -> bool | None:
        """Send an ASS-events OSD overlay. True once sent, None if the call failed."""
        self._player.command(
            "osd-overlay",
            id=overlay_id,
            format="ass-events",
            data=data,
            res_x=res_x,
            res_y=res_y,
        )
        return True

    @_safe
    def clear_osd(self, overlay_id: int, res_x: int = 1920, res_y: int = 1080) -> bool | None:
        """Clear an OSD overlay slot. True once cleared, None if the call failed."""
        self._player.command(
            "osd-overlay",
            id=overlay_id,
            format="none",
            data="",
            res_x=res_x,
            res_y=res_y,
        )
        return True

    @_safe
    def overlay_add(
        self,
        overlay_id: int,
        x: int,
        y: int,
        path: str,
        offset: int,
        fmt: str,
        w: int,
        h: int,
        stride: int,
    ) -> bool | None:
        """Add a raw BGRA bitmap overlay. True once added, None if the call failed."""
        self._player.command(
            "overlay-add",
            overlay_id,
            x,
            y,
            path,
            offset,
            fmt,
            w,
            h,
            stride,
        )
        return True

    @_safe
    def overlay_remove(self, overlay_id: int) -> bool | None:
        """Remove a bitmap overlay slot. True once removed, None if the call failed."""
        self._player.command("overlay-remove", overlay_id)
        return True

    def load_placeholder(self) -> None:
        """Load the placeholder image into the running mpv instance."""
        if os.path.exists(self._placeholder_path):
            self._player.loadfile(self._placeholder_path)

    @_safe
    def apply_srt_style(self) -> None:
        """Push SRT subtitle style properties to the player."""
        for prop, val in SRT_STYLE.items():
            setattr(self._player, prop.replace("-", "_"), val)

    @_safe
    def send_qr_bitmap(
        self, text: str, x: int, y: int, qr_h: int, fade: tuple[str, float] | None = None
    ) -> bool | None:
        """Send ``text`` as a QR code (qr_h px square) to mpv overlay slot 0 at (x, y).

        ``fade`` is (the text of the code being replaced, how far the new one has come in, 0-1),
        for one frame of a crossfade. The two are blended here because one slot holds one bitmap,
        and the result stays opaque, so the video never shows through.

        True once shown, None if the call failed.
        """
        qr_img = _qr_image(text, qr_h)
        if fade is not None:
            from_text, mix = fade
            qr_img = Image.blend(_qr_image(from_text, qr_h), qr_img, mix)
        r, g, b, a = qr_img.split()
        bgra = Image.merge("RGBA", (b, g, r, a))
        bgra_bytes = bgra.tobytes()

        from pikaraoke.lib.get_platform import get_temp_directory

        overlay_path = os.path.join(get_temp_directory(), "qr_overlay.bgra")
        try:
            with open(overlay_path, "wb") as f:
                f.write(bgra_bytes)
            return self.overlay_add(0, x, y, overlay_path, 0, "bgra", qr_h, qr_h, qr_h * 4)
        finally:
            # The code can hold the Wi-Fi password, and mpv is done with the file by now
            with contextlib.suppress(FileNotFoundError):
                os.remove(overlay_path)

    def remove_qr_bitmap(self) -> bool | None:
        """Remove the QR bitmap overlay from mpv (overlay slot 0). True once removed."""
        return self.overlay_remove(0)

    # ── Filter Builder ─────────────────────────────────────────────────────────

    @staticmethod
    def build_filter(
        pitch: float,
        normalization_db: float | None = None,
        dual_stem: bool = False,
        vocal_volume: float = 1.0,
    ) -> str:
        """Build the lavfi-complex string for single-stem or dual-stem playback.

        Single-stem: [aid1] -> rubberband(_RB_PRESERVED) -> [ao]
        Dual-stem:   [aid2] -> volume(vocal) -> rubberband(_RB_PRESERVED) -> [vocal];
                     [aid3] -> volume(1.0) -> rubberband(_RB_SHIFTED) -> [nonvocal];
                     amix -> volume(norm) -> [ao]

        ``normalization_db`` is the stem remix's gain (see stem_loudness.gain_db); a
        song without stems plays un-normalized.

        Vocal volume is baked into the graph; set_vocal_volume() rebuilds it on
        change. There is no live ZMQ channel, so the graph stays portable to
        ffmpeg/libmpv builds without the azmq filter (e.g. the Windows libmpv DLL).
        """
        pitch = _semiround(pitch)

        if dual_stem:
            # Nonvocal volume is always 1.0 (fixed)
            nonvocal_vol = 1.0
            amix_out = (
                f"[vocal][nonvocal]amix=inputs=2:normalize=0[mixed];"
                f"[mixed]volume={normalization_db}dB[ao]"
                if normalization_db is not None
                else "[vocal][nonvocal]amix=inputs=2:normalize=0[ao]"
            )
            return (
                f"[aid2]volume={vocal_volume}"
                f",rubberband@vocalrb=pitch={pitch}:{_RB_PRESERVED}[vocal];"
                f"[aid3]volume={nonvocal_vol}"
                f",rubberband@nonvocalrb=pitch={pitch}:{_RB_SHIFTED}[nonvocal];"
                f"{amix_out}"
            )

        return f"[aid1]rubberband@rb=pitch={pitch}:{_RB_PRESERVED}[ao]"

    # ── Volume (Audio Server Abstraction) ──────────────────────────────────────

    @staticmethod
    def _detect_audio_backend() -> str:
        """Detect available audio backend."""
        if shutil.which("wpctl"):
            return "wpctl"
        if shutil.which("pactl"):
            return "pactl"
        if shutil.which("amixer"):
            return "amixer"
        raise RuntimeError("No audio backend found (wpctl, pactl, amixer)")

    def get_system_volume(self) -> int:
        """Query system default sink volume as 0-100."""
        if not self._audio_backend:
            return 100
        try:
            if self._audio_backend == "wpctl":
                r = subprocess.run(
                    ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
                    capture_output=True,
                    text=True,
                    timeout=1,
                )
                # wpctl appends "[MUTED]" when the sink is muted but still prints
                # the underlying (non-zero) volume; report 0 so a muted sink isn't
                # read as audible.
                if "MUTED" in r.stdout:
                    return 0
                m = re.search(r"(\d+(?:\.\d+)?)", r.stdout)
                return round(float(m.group(1)) * 100) if m else 100
            elif self._audio_backend == "pactl":
                r = subprocess.run(
                    ["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
                    capture_output=True,
                    text=True,
                    timeout=1,
                )
                m = re.search(r"(\d+)%", r.stdout)
                return int(m.group(1)) if m else 100
            elif self._audio_backend == "amixer":
                r = subprocess.run(
                    ["amixer", "get", "Master"],
                    capture_output=True,
                    text=True,
                    timeout=1,
                )
                m = re.search(r"(\d+)%", r.stdout)
                return int(m.group(1)) if m else 100
        except Exception as e:
            log.warning("Failed to read system volume (%s); assuming 100", e)
        return 100

    @_safe
    def set_player_volume(self, percent: int) -> None:
        """Set mpv's own volume (0-100), which only a skip's music fade moves.

        The master volume is the system mixer (``set_system_volume``), so ``play`` puts this back
        to 100 for every song.
        """
        self._player.volume = max(0, min(100, percent))

    def set_system_volume(self, percent: int) -> None:
        """Set system volume (0-100)."""
        if not self._audio_backend:
            return
        pct = max(0, min(100, int(percent)))
        try:
            if self._audio_backend == "wpctl":
                subprocess.run(
                    ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct / 100:.2f}"],
                    check=False,
                    timeout=2,
                )
            elif self._audio_backend == "pactl":
                subprocess.run(
                    ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"],
                    check=False,
                    timeout=2,
                )
            elif self._audio_backend == "amixer":
                subprocess.run(
                    ["amixer", "set", "Master", f"{pct}%"],
                    check=False,
                    timeout=2,
                )
        except Exception as e:
            log.warning("Failed to set system volume: %s", e)
