"""Playback controller for managing video playback state and coordination."""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from flask_babel import _

from pikaraoke.lib import bar_detect
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.song_manager import split_title
from pikaraoke.lib.stem_loudness import (
    LOUDNESS_TARGET_RANGE,
    gain_db,
    read_tag,
    stem_paths,
)
from pikaraoke.lib.tv.layer import BLACK_STEPS, STEP_S
from pikaraoke.lib.tv.queue_view import QueueView
from pikaraoke.lib.tv.state import NowSong, OverlayState, ScreenMode
from pikaraoke.lib.tv.timeline import TvTimeline

if TYPE_CHECKING:
    from pikaraoke.lib.mpv_controller import MpvController

# The lyric styles a song can play in: karaoke (the .ass file), srt (the captions) or off.
SUB_MODES = ("karaoke", "srt", "off")
# How long each of the TV's two QR codes shows while they take turns (Wi-Fi, then the remote).
_QR_TURN_S = 15


def initial_sub_mode(chosen: str, has_ass: bool, has_srt: bool) -> str:
    """The chosen lyric style if the song has its file, else the other lyrics it has, else off."""
    has = {"karaoke": has_ass, "srt": has_srt}
    tries = {"karaoke": ("karaoke", "srt"), "srt": ("srt", "karaoke"), "off": ()}[chosen]
    return next((mode for mode in tries if has[mode]), "off")


@dataclass
class PlaybackResult:
    """Result of a playback operation.

    Attributes:
        success: Whether playback started successfully.
        error: Error message if playback failed.
    """

    success: bool
    error: str | None = None


class PlaybackController:
    """Controller for managing playback state and MPV coordination.

    Owns all "now playing" state and coordinates with MpvController for
    native MPV playback.

    Attributes:
        now_playing: Title of the currently playing song.
        now_playing_filename: File path of the currently playing song.
        now_playing_user: User who queued the current song.
        now_playing_transpose: Semitones to transpose current song.
        now_playing_duration: Duration of current song in seconds.
        now_playing_position: Current playback position in seconds.
        is_paused: Whether playback is paused.
        is_playing: Whether a song is currently playing.
    """

    now_playing: str | None = None
    now_playing_filename: str | None = None
    now_playing_user: str | None = None
    now_playing_transpose: int = 0
    now_playing_duration: int | None = None
    now_playing_position: float | None = None
    now_playing_sub_mode: str = "off"
    now_playing_subs_available: dict[str, bool] | None = None  # set in __init__
    now_playing_dual_stem: bool = False
    now_playing_vocal_volume: float = 0.0
    is_playing: bool = False

    def __init__(
        self,
        preferences: PreferenceManager,
        events: EventSystem,
        filename_from_path: Callable[[str, bool], str],
        mpv: MpvController,
        stored_crop: Callable[[str], str | None] = lambda _path: None,
        forget_crop: Callable[[str], None] = lambda _path: None,
    ) -> None:
        """Initialize the playback controller.

        Args:
            preferences: PreferenceManager instance for configuration.
            events: EventSystem instance for event emission.
            filename_from_path: Function to extract display name from path.
            mpv: MpvController instance for MPV IPC.
            stored_crop: A song's stored black-bar detection (``video_crop`` column), by path.
            forget_crop: Clears that detection, so the bar sweep measures the song again.
        """
        self.preferences = preferences
        self.events = events
        self.filename_from_path = filename_from_path
        self.mpv = mpv
        self._stored_crop = stored_crop
        self._forget_crop = forget_crop
        self._playback_lock = threading.Lock()
        self.timeline = TvTimeline()
        # Injected by Karaoke after queue_manager is available
        self._get_queue_view: Callable[[], QueueView] = QueueView
        self._get_server_url: Callable[[], str] = str
        self._get_wifi_qr: Callable[[], str | None] = lambda: None
        # Subtitle availability (mutable dict, not class-level default)
        self.now_playing_subs_available: dict[str, bool] = {"ass": False, "srt": False}

    @property
    def is_paused(self) -> bool:
        """mpv's pause state; a second copy here drifted (restart left it inverted)."""
        return self.mpv.is_paused

    def play_file(
        self, file_path: str, user: str, semitones: int, vocal_volume: float, sub_mode: str
    ) -> PlaybackResult:
        """Start playback of a media file. Non-blocking -- MPV plays immediately.

        Args:
            file_path: Path to the media file to play.
            user: User who queued the song.
            semitones: Number of semitones to transpose (0 = no change).
            vocal_volume: Vocal level from 0.0 to 1.0; used only for dual-stem songs.
            sub_mode: The lyric style the song starts in (one of SUB_MODES); a song without that
                style's file starts in the other one it has, else with no lyrics.

        Returns:
            PlaybackResult with success status and optional error message.
        """
        if not os.path.isfile(file_path):
            error_msg = _("Song file not found: %s") % file_path
            logging.warning(error_msg)
            return PlaybackResult(success=False, error=error_msg)

        logging.info(
            f"Playing file: {file_path} for user: {user}, transposed {semitones} semitones"
        )

        # Find subtitle files (.ass in karaoke/ subfolder, .srt in subtitles/ subfolder)
        subs = self._find_subtitles(file_path)
        subtitle_delay = self.preferences.get_or_default("subtitle_delay")
        subtitle_scale = self.preferences.get_or_default("subtitle_scale")
        subtitle_pos_offset = self.preferences.get_or_default("subtitle_pos_offset")

        has_ass = subs["ass"] is not None and os.path.exists(subs["ass"])
        has_srt = subs["srt"] is not None and os.path.exists(subs["srt"])
        start_sub_mode = initial_sub_mode(sub_mode, has_ass, has_srt)

        # Find dual-stem companion files (vocal + nonvocal)
        vocal_path, nonvocal_path = self._find_companions(file_path)
        normalization_db = self._normalization_db(nonvocal_path)
        video_crop = self._video_crop(file_path)

        with self._playback_lock:
            # 1. Set all PC state that doesn't depend on mpv.play having run
            self.now_playing = self.filename_from_path(file_path, remove_youtube_id=True)
            self.now_playing_filename = file_path
            self.now_playing_user = user
            self.now_playing_transpose = semitones
            self.now_playing_position = 0.0
            self.now_playing_sub_mode = start_sub_mode
            self.now_playing_subs_available = {"ass": has_ass, "srt": has_srt}
            self.now_playing_dual_stem = vocal_path is not None and nonvocal_path is not None
            self.now_playing_vocal_volume = vocal_volume
            self.is_playing = True

            try:
                # 2. Run MPV loadfile + filter setup (no inner render now)
                self.mpv.play(
                    file_path,
                    semitones=semitones,
                    ass_path=subs["ass"],
                    srt_path=subs["srt"],
                    initial_sub_mode=start_sub_mode,
                    subtitle_delay=subtitle_delay,
                    subtitle_scale=subtitle_scale,
                    subtitle_pos_offset=subtitle_pos_offset,
                    normalization_db=normalization_db,
                    vocal_path=vocal_path,
                    nonvocal_path=nonvocal_path,
                    vocal_volume=vocal_volume,
                    video_crop=video_crop,
                )

                # 3. Duration is only known after mpv.play completes the duration wait
                self.now_playing_duration = int(self.mpv.duration) if self.mpv.duration else None
                self.timeline.song_started()
                # A pause during the load found no clock to stop. Checked after the start, so a
                # pause landing between the two is still caught by pause() or by this.
                if self.is_paused:
                    self.timeline.paused()

                # 4. Single render with fully-consistent state
                self.mpv.tick_overlays()
            except Exception:
                logging.exception("mpv.play() failed — rolling back PC state")
                self.reset_now_playing()
                self.timeline.song_cleared()
                self.events.emit("song_ended")
                return PlaybackResult(success=False, error="MPV playback failed")

        self.events.emit("playback_started")

        logging.debug("MPV playback started")
        return PlaybackResult(success=True)

    def _video_crop(self, file_path: str) -> str | None:
        """The crop that removes the song's baked-in black bars, or None.

        None when the setting is off, the song has no usable detection, the crop would not
        make the picture show noticeably larger in the window it plays in, or the file is no
        longer the size it was measured at: replaced outside the app or downloaded over, where a
        crop for the old frame would show only a corner of the new one.
        """
        if not self.preferences.get_or_default("auto_crop_bars"):
            return None
        detection = bar_detect.Detection.from_db(self._stored_crop(file_path))
        if detection is None:
            return None
        crop = bar_detect.video_crop(detection, *self.mpv.osd_size)
        if crop is None:
            return None
        name = os.path.basename(file_path)
        try:
            probe = bar_detect.probe_video(Path(file_path))
        except bar_detect.BarDetectError as exc:
            logging.warning(f"Playing {name} uncropped: {exc}")
            return None
        if probe is None or probe[:2] != (detection.frame_w, detection.frame_h):
            logging.info(
                f"Playing {name} uncropped: it changed since its black bars were measured, "
                "which happens again at the next library sync"
            )
            self._forget_crop(file_path)
            return None
        return crop

    def _normalization_db(self, nonvocal_path: str | None) -> float | None:
        """The remix gain for a song's stems, or None.

        None when normalization is off, the song has no stems, or its backing stem has
        not been measured yet (the library sweep tags it; it plays as it is until then).
        """
        if nonvocal_path is None or not self.preferences.get_or_default("normalize_audio"):
            return None
        values = read_tag(Path(nonvocal_path))
        if values is None:
            return None
        target = self.preferences.get_number("loudness_target", *LOUDNESS_TARGET_RANGE)
        return gain_db(values, target)

    def refresh_normalization(self) -> None:
        """Re-apply the normalization gain to the song playing now (the setting changed)."""
        if self.is_playing and self.now_playing_filename:
            _, nonvocal_path = self._find_companions(self.now_playing_filename)
            self.mpv.set_normalization(self._normalization_db(nonvocal_path))

    def _find_subtitles(self, file_path: str) -> dict[str, str | None]:
        """Find companion subtitle files for a media file.

        Looks for .ass in karaoke/ subfolder and .srt in subtitles/ subfolder.

        Args:
            file_path: Path to the media file.

        Returns:
            Dict with 'ass' and 'srt' keys; values are paths or None.
        """
        base_name = os.path.splitext(os.path.basename(file_path))[0]
        parent = os.path.dirname(file_path)

        ass_path = os.path.join(parent, "karaoke", base_name + ".ass")
        srt_path = os.path.join(parent, "subtitles", base_name + ".srt")

        result: dict[str, str | None] = {"ass": None, "srt": None}
        if os.path.exists(ass_path):
            logging.debug(f"ASS subtitle file found: {ass_path}")
            result["ass"] = ass_path
        if os.path.exists(srt_path):
            logging.debug(f"SRT subtitle file found: {srt_path}")
            result["srt"] = srt_path
        return result

    def _find_companions(self, file_path: str) -> tuple[str | None, str | None]:
        """Find dual-stem companion audio files for a media file.

        Both stems must exist (half-stem playback is not supported).

        Args:
            file_path: Path to the media file.

        Returns:
            Tuple of (vocal_path, nonvocal_path), or (None, None) if missing.
        """
        vocal, nonvocal = stem_paths(Path(file_path))
        if vocal.exists() and nonvocal.exists():
            logging.debug(f"Dual-stem companions found: {vocal}, {nonvocal}")
            return (str(vocal), str(nonvocal))
        return (None, None)

    def end_song(self, reason: str | None = None) -> None:
        """End the current song, waiting out a load in progress.

        The one way in for the mpv end-of-file callback and the remote's force-end; a song that
        ends twice at once ends once.

        Args:
            reason: Optional reason for ending (e.g., 'complete', 'skip').
        """
        with self._playback_lock:
            self._end_song(reason)

    def _end_song(self, reason: str | None) -> None:
        """``end_song`` with ``_playback_lock`` already held."""
        # Guard: prevent double end_song
        if not self.is_playing:
            return

        logging.info(f"Song ending: {self.now_playing}")
        if reason:
            logging.info(f"Reason: {reason}")
            if reason not in ("complete", "skip"):
                logging.error("Song ended abnormally: %s", reason)

        # 1. Clear PC state before any render observes it
        self.reset_now_playing()

        try:
            # 2. Stop MPV playback (filter clear, pause clear, counters reset)
            self.mpv.stop()
        except Exception:
            logging.exception("mpv.stop() failed in end_song — attempting partial cleanup")
            # Force MpvController to a safe idle state even if stop() failed partway
            self.mpv.is_idle = True
            self.mpv.is_paused = False
            self.mpv.position = 0.0
            self.mpv.duration = 0.0

        try:
            # 3. Show splash (best-effort — cosmetic if this fails)
            self.mpv.load_placeholder()
            self.mpv.tick_overlays()
        except Exception:
            logging.exception("load_placeholder/tick_overlays failed in end_song — cosmetic only")

        self.timeline.song_cleared()
        self.events.emit("song_ended")
        logging.debug("Cleanup complete")

    def skip(self, log_action: bool = True) -> bool:
        """Skip the currently playing song: music and picture fade out together, then it ends.

        Returns at once; the fade runs on a thread of its own. A second skip during the fade, or
        one that lands as the song ends on its own, does nothing.

        Args:
            log_action: Whether to log the skip.

        Returns:
            True if the skip began, False if nothing was playing or a skip already runs.
        """
        song = self.timeline.song_number()  # before the check, so a later song is not this one
        if not self.is_playing:
            logging.warning("Tried to skip, but no file is playing!")
            return False
        token = self.timeline.song_ending(song)
        if token is None:
            return False
        if log_action:
            logging.info("Skip: %s", self.now_playing)
        self.mpv.tick_overlays()
        threading.Thread(
            target=self._fade_out_and_end, args=(token,), name="skip-fade", daemon=True
        ).start()
        return True

    def _fade_out_and_end(self, token: int) -> None:
        """Take the music down over BLACK_S, then end the song as skipped.

        Each step first checks the skip ``token`` still runs. A song that ends on its own clears
        it, and the song after it may be playing by then, so neither the volume steps nor the end
        are for that one, even once it is skipped in turn.
        """
        try:
            for step in range(1, BLACK_STEPS + 1):
                if not self.timeline.is_ending(token):
                    return
                self.mpv.set_player_volume(100 - 100 * step // BLACK_STEPS)
                time.sleep(STEP_S)
            self._end_skipped(token)
        except Exception:  # the thread's top: nothing above it would log the failure
            # Left running, the song would play on under black with every later skip refused.
            logging.exception("Skip fade failed; ending the song now")
            self._end_skipped(token)

    def _end_skipped(self, token: int) -> None:
        with self._playback_lock:
            if self.timeline.is_ending(token):
                self._end_song(reason="skip")

    def set_paused(self, paused: bool) -> bool:
        """Pause or resume the current song; asking for the state it is in changes nothing.

        Returns:
            True if a song is playing, False if nothing is.
        """
        if not self.is_playing:
            logging.warning("Tried to pause, but no file is playing!")
            return False
        if not self.mpv.set_paused(paused):
            return True
        if paused:
            self.timeline.paused()
            logging.info("Pause: %s", self.now_playing)
        else:
            self.timeline.resumed()
            logging.info("Resume: %s", self.now_playing)
        self.mpv.tick_overlays()  # an end fade runs on at once, not at the next idle frame
        self.events.emit("now_playing_update")
        return True

    def get_now_playing(self) -> dict[str, str | int | float | bool | None]:
        """Get the current playback state.

        Returns:
            Dictionary with now playing information.
        """
        return {
            "now_playing": self.now_playing,
            "now_playing_user": self.now_playing_user,
            "now_playing_duration": self.now_playing_duration,
            "now_playing_transpose": self.now_playing_transpose,
            "now_playing_position": self.mpv.position,
            "is_paused": self.mpv.is_paused,
            "sub_mode": self.now_playing_sub_mode,
            "subs_available": self.now_playing_subs_available,
            "dual_stem": self.now_playing_dual_stem,
            "vocal_volume": self.now_playing_vocal_volume,
        }

    def reset_now_playing(self) -> None:
        """Reset all now playing state to defaults."""
        self.now_playing = None
        self.now_playing_filename = None
        self.now_playing_user = None
        self.now_playing_transpose = 0
        self.now_playing_duration = None
        self.now_playing_position = None
        self.now_playing_sub_mode = "off"
        self.now_playing_subs_available = {"ass": False, "srt": False}
        self.now_playing_dual_stem = False
        self.now_playing_vocal_volume = 0.0
        self.is_playing = False

    def build_overlay_state(self) -> OverlayState:
        """Snapshot all data needed by compute_layers into one immutable record.

        Called for every frame on the overlay thread, so it must not take ``_playback_lock``
        (``play_file`` holds it through the whole load). Frames therefore run during the load,
        but no card shows over the song until ``play_file`` calls ``timeline.song_started()``.
        """
        if self.is_playing:
            mode = ScreenMode.PAUSED if self.mpv.is_paused else ScreenMode.PLAYING
        else:
            mode = ScreenMode.IDLE
        # Asked of the preference too, so switching it off shows at once
        wifi_qr = self._get_wifi_qr() if self.preferences.get_or_default("show_wifi_qr") else None

        return OverlayState(
            mode=mode,
            song=self._now_song(),
            screen_h=self.mpv.osd_size[1],
            hide_url=self.preferences.get_or_default("hide_url"),
            hide_now_playing=self.preferences.get_or_default("hide_now_playing_overlay"),
            hide_clock=self.preferences.get_or_default("hide_clock"),
            server_url=self._get_server_url(),
            wifi_qr=wifi_qr,
            wifi_turn=wifi_qr is not None and int(time.monotonic() // _QR_TURN_S) % 2 == 0,
            overlay_scale=self.preferences.get_number("overlay_scale", 0.5, 2.0),
            overlay_margin=int(self.preferences.get_number("overlay_margin", 0, 40)),
            clock_text=datetime.now().strftime("%I:%M %p").lstrip("0"),
            queue=self._get_queue_view(),
            timeline=self.timeline.snapshot(),
            song_countdown=int(self.preferences.get_number("song_countdown", 0, 99)),
        )

    def _now_song(self) -> NowSong | None:
        """The song on screen, or None between songs (a read that can land mid ``play_file``)."""
        title = self.now_playing  # read once: reset_now_playing clears it before is_playing
        if not self.is_playing or not title:
            return None
        artist, song = split_title(title)
        return NowSong(
            song=song,
            artist=artist,
            singer=self.now_playing_user or "",
            semitones=self.now_playing_transpose,
            dual_stem=self.now_playing_dual_stem,
            vocal_volume=self.now_playing_vocal_volume,
            position=self.mpv.position,
            duration=self.mpv.duration,
        )

    def refresh_overlays(self) -> None:
        """Force an immediate overlay re-render outside the poll cycle.

        Call this after toggling any overlay-related preference so the change
        is visible at once rather than at the overlay thread's next tick.
        """
        self.mpv.tick_overlays()

    def broadcast_position(self, socketio) -> None:
        """Emit current playback position to all Socket.IO clients."""
        if self.is_playing and socketio:
            socketio.emit("playback_position", self.mpv.position, namespace="/")

    def rename_singer(self, old: str, new: str) -> bool:
        """Name the song playing now ``new``, if it is ``old``'s. Returns whether it moved.

        It refreshes nothing: the caller does, once every copy of the name has moved.
        """
        with self._playback_lock:
            if self.now_playing_user != old:
                return False
            self.now_playing_user = new
            return True

    def set_pitch(self, semitones: int) -> None:
        """Live pitch change on current song."""
        if self.is_playing:
            self.mpv.set_pitch(semitones)
            changed = semitones != self.now_playing_transpose
            self.now_playing_transpose = semitones
            if changed:
                self.timeline.setting_changed("key")
            self.events.emit("now_playing_update")

    def set_subtitle_delay(self, seconds: float) -> None:
        """Forward subtitle delay to MPV."""
        if self.is_playing:
            self.mpv.set_subtitle_delay(seconds)

    def set_subtitle_style(self, scale: float, pos_offset: float) -> None:
        """Forward subtitle size/position to MPV."""
        if self.is_playing:
            self.mpv.set_subtitle_style(scale, pos_offset)

    def set_sub_mode(self, mode: str) -> None:
        """Change subtitle mode for the current song."""
        if self.is_playing:
            self.mpv.set_sub_mode(mode)
            self.now_playing_sub_mode = mode
            self.events.emit("now_playing_update")

    def set_vocal_volume(self, volume: float) -> None:
        """Change vocal volume for the current song (dual-stem only)."""
        if self.is_playing:
            self.mpv.set_vocal_volume(volume)
            changed = self.now_playing_dual_stem and volume != self.now_playing_vocal_volume
            self.now_playing_vocal_volume = volume
            if changed:
                self.timeline.setting_changed("vocals")
            self.events.emit("now_playing_update")

    def seek(self, position: float) -> None:
        """Seek to absolute position in seconds."""
        if self.is_playing:
            self.mpv.seek(position)

    def restart(self) -> bool:
        """Restart current song from beginning (seek 0 + unpause)."""
        if self.is_playing:
            self.mpv.restart()
            self.timeline.restarted()
            self.events.emit("now_playing_update")
            return True
        logging.warning("Tried to restart, but no file is playing!")
        return False
