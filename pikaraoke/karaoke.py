"""Core karaoke engine for managing songs, queue, and playback."""

import logging
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import qrcode
from flask_babel import _
from qrcode.image.pure import PyPNGImage

from pikaraoke.lib.download_manager import DownloadManager
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.ffmpeg import get_ffmpeg_version, is_transpose_enabled
from pikaraoke.lib.genius import GeniusClient
from pikaraoke.lib.get_platform import (
    get_data_directory,
    get_default_dl_dir,
    get_os_version,
    get_platform,
    get_temp_directory,
    is_raspberry_pi,
)
from pikaraoke.lib.karaoke_database import KaraokeDatabase
from pikaraoke.lib.library_scanner import LibraryScanner, ScanPreview, ScanResult
from pikaraoke.lib.library_tools import LibraryTools
from pikaraoke.lib.mpv_controller import MpvController
from pikaraoke.lib.network import get_ip
from pikaraoke.lib.pipeline_tracker import PipelineTracker
from pikaraoke.lib.playback_controller import PlaybackController
from pikaraoke.lib.popularity import PopularityFiller, well_known
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.processing_manager import ProcessingManager
from pikaraoke.lib.queue_hold import QueueHold
from pikaraoke.lib.queue_manager import QueueManager
from pikaraoke.lib.random_picks import hides_singer, hides_song, mask_item
from pikaraoke.lib.singers import SingerRegistry
from pikaraoke.lib.song_manager import SongManager, split_title
from pikaraoke.lib.tv.layer import FADE_S
from pikaraoke.lib.tv.queue_view import QueueView, RevealCache, queue_view
from pikaraoke.lib.tv.reels import REVEAL_COUNTDOWN_S
from pikaraoke.lib.tv.timeline import song_key
from pikaraoke.lib.youtube_dl import get_youtubedl_version, upgrade_youtubedl
from pikaraoke.version import __version__ as VERSION

# How often the countdown before a song looks at the queue, so a change shows within this long.
_COUNTDOWN_POLL_S = 0.1


class Karaoke:
    """Main karaoke engine managing songs, queue, and playback.

    This class handles all core karaoke functionality including:
    - Song queue management
    - YouTube video downloading
    - Playback coordination via PlaybackController
    - User preferences
    - QR code generation

    Attributes:
        available_songs: List of available song file paths.
        queue_manager: Queue management for songs.
        playback_controller: Playback state and stream coordination.
        volume: Current volume level (0.0 to 1.0).
    """

    song_manager: SongManager
    queue_manager: QueueManager
    playback_controller: PlaybackController
    pipeline_tracker: PipelineTracker
    library_tools: LibraryTools
    queue_hold: QueueHold
    popularity: PopularityFiller

    now_playing_notification: str | None = None
    _volume: float  # backing field; access via .volume property

    qr_code_path: str | None = None
    base_path: str = os.path.dirname(__file__)
    loop_interval: int = 500  # in milliseconds
    default_logo_path: str = os.path.join(base_path, "static", "images", "logo.png")

    normalize_audio: bool
    hide_clock: bool

    # Download manager for serialized downloads
    download_manager: DownloadManager

    # Event system and preferences
    events: EventSystem
    preferences: PreferenceManager

    def __init__(
        self,
        # Non-preference parameters (keep their own defaults)
        additional_ytdl_args: str | None = None,
        config_file_path: str = "config.ini",
        download_path: str | None = None,
        log_level: int = logging.DEBUG,
        logo_path: str | None = None,
        port: int = 5555,
        preferred_language: str | None = None,
        socketio=None,
        url: str | None = None,
        youtubedl_proxy: str | None = None,
        # Preference parameters (defaults from PreferenceManager.DEFAULTS)
        hide_notifications: bool | None = None,
        hide_now_playing_overlay: bool | None = None,
        hide_url: bool | None = None,
        high_quality: bool | None = None,
        limit_user_songs_by: int | None = None,
        normalize_audio: bool | None = None,
        hide_clock: bool | None = None,
        song_countdown: int | None = None,
        blocked_processing_words: str | None = None,
        subtitle_delay: float | None = None,
        audio_delay: float | None = None,
        genius_token: str | None = None,
        temp_dir: str | None = None,
        volume: float | None = None,
        vocal_volume: float | None = None,
    ) -> None:
        """Initialize the Karaoke instance.

        Args:
            port: HTTP server port number.
            download_path: Directory for downloaded songs. If None, falls back
                to config.ini download_path, then the platform default.
            hide_url: Hide URL and QR code on splash screen.
            hide_notifications: Disable notification popups.
            high_quality: Download higher quality videos (up to 1080p).
            volume: Default volume level (0.0 to 1.0).
            normalize_audio: Apply loudness normalization.
            log_level: Logging level (e.g., logging.DEBUG).
            song_countdown: Seconds the TV counts down before the next song starts.
            youtubedl_proxy: Proxy URL for yt-dlp.
            logo_path: Custom logo image path.
            hide_now_playing_overlay: Hide now playing and up next overlays.
            url: Override auto-detected URL.
            limit_user_songs_by: Max songs per user in queue (0 = unlimited).
            subtitle_delay: Subtitle timing delay in seconds (negative = earlier).
            config_file_path: Path to config.ini file.
            additional_ytdl_args: Additional yt-dlp command arguments.
            socketio: SocketIO instance for real-time event emission.
            preferred_language: Language code for UI (e.g., 'en', 'de_DE').
        """
        logging.basicConfig(
            format="[%(asctime)s] %(levelname)s: %(message)s",
            datefmt="%H:%M:%S",
            level=int(log_level),
        )

        # Initialize event system and preferences (foundation for all components)
        self.events = EventSystem()
        self.preferences = PreferenceManager(config_file_path, target=self)
        # Seed blank placeholders for config-only settings (download_path,
        # admin_password) so they're discoverable in config.ini.
        self.preferences.scaffold_hidden_settings()
        self.preferences.migrate_splash_delay()

        # Platform-specific initializations
        self.platform = get_platform()
        self.os_version = get_os_version()
        self.ffmpeg_version = get_ffmpeg_version()
        self.is_transpose_enabled = is_transpose_enabled()
        self.youtubedl_version = get_youtubedl_version()
        self.is_raspberry_pi = is_raspberry_pi()

        logging.info("PiKaraoke version: " + VERSION)

        # Set non-preference attributes (not stored in config)
        self.port = port
        # download_path precedence: CLI flag > config file > platform default.
        # Read directly (not via DEFAULTS/apply_all) so it has no Web UI field;
        # users set it by hand-editing config.ini.
        self.download_path = os.path.expanduser(
            download_path
            or self.preferences.get("download_path", "")
            or get_default_dl_dir(self.platform)
        )
        if not os.path.exists(self.download_path):
            logging.info(f"Creating download path: {self.download_path}")
            os.makedirs(self.download_path, exist_ok=True)
        self.log_level = log_level
        self.youtubedl_proxy = youtubedl_proxy
        self.additional_ytdl_args = additional_ytdl_args
        self.logo_path = self.default_logo_path if logo_path is None else logo_path
        self.socketio = socketio
        self.url_override = url
        self.url = self.get_url()

        # Load all preference-driven attributes from config (with CLI overrides as fallback)
        cli_args = {k: v for k, v in locals().items() if k != "self"}
        self._load_preferences(**cli_args)

        # The temp folder in use until restart, and the one quitting deletes. Kept apart from
        # self.temp_dir, which PreferenceManager rewrites with the raw setting on every save.
        self.scratch_dir = get_temp_directory(self.temp_dir)

        # Log the settings to debug level
        self.log_settings_to_debug()

        # Initialize database, scanner, and song manager (startup runs at end of __init__)
        self.db = KaraokeDatabase()
        self.song_manager = SongManager(self.download_path, db=self.db, events=self.events)
        self._scanner = LibraryScanner(self.db)
        self._sync_lock = threading.Lock()

        self.generate_qr_code()

        # Set preferred language from command line if provided (persists to config)
        if preferred_language:
            self.preferences.set("preferred_language", preferred_language)
            logging.info(f"Setting preferred language to: {preferred_language}")

        # Initialize MPV controller
        self.mpv_controller = MpvController()
        self.mpv_controller._server_url = self.url
        self.mpv_controller._preferences = self.preferences

        # Initialize playback controller before wiring callbacks (callbacks reference it)
        self.playback_controller = PlaybackController(
            preferences=self.preferences,
            events=self.events,
            filename_from_path=SongManager.filename_from_path,
            mpv=self.mpv_controller,
        )

        self.mpv_controller.set_callbacks(
            on_song_end=lambda: self.playback_controller.end_song(reason="complete")
        )

        audio_device = self.preferences.get_or_default("audio_device")
        self.mpv_controller.start(audio_device=audio_device, audio_delay=self.audio_delay)
        # Apply the loaded volume preference to the system now that MPV is running.
        # self.volume was set by _load_preferences() before mpv_controller existed,
        # so the property setter's is_running guard did not fire — this explicit call
        # bridges that gap so the actual system volume matches the saved default.
        pct = max(0, min(100, int(self.volume * 100)))
        self.mpv_controller.set_system_volume(pct)

        # Event bridging: the coordinator wires manager events to the UI (SocketIO/notifications).
        self.events.on("notification", self.log_and_send)
        self.events.on(
            "queue_update",
            lambda: self.socketio.emit("queue_update", namespace="/") if self.socketio else None,
        )
        self.events.on("now_playing_update", self.update_now_playing_socket)
        self.events.on("playback_started", self.update_now_playing_socket)
        self.events.on("song_ended", self.update_now_playing_socket)
        self.events.on("skip_requested", lambda: self.playback_controller.skip(False))
        self.events.on("song_downloaded", self.song_manager.register_download)
        self.events.on(
            "sync_started",
            lambda: self.socketio.emit("sync_started", namespace="/") if self.socketio else None,
        )
        self.events.on("sync_finished", self._send_sync_finished)

        # Initialize queue manager
        self._reveals = RevealCache()
        self.queue_manager = QueueManager(
            preferences=self.preferences,
            events=self.events,
            get_now_playing_user=lambda: self.playback_controller.now_playing_user,
            get_now_playing_file=lambda: self.playback_controller.now_playing_filename,
            filename_from_path=SongManager.filename_from_path,
            # Read at each press, so a changed random-songs setting applies at the next one
            get_well_known_songs=lambda: well_known(
                self.song_manager.songs,
                self.db.get_popularity(),
                self.preferences.get_number("random_min_views", 0, float("inf")),
            ),
            get_guests=lambda: self.singers.names(),
        )
        self.singers = SingerRegistry(self.preferences, self.rename_singer)

        # Initialize and start download manager
        self.download_manager = DownloadManager(
            events=self.events,
            preferences=self.preferences,
            song_manager=self.song_manager,
            download_path=self.download_path,
            youtubedl_proxy=self.youtubedl_proxy,
            additional_ytdl_args=self.additional_ytdl_args,
            temp_dir=self.scratch_dir,
        )
        self.download_manager.start()

        # Initialize and start stem separation processor
        self.genius_client = GeniusClient(api_token=self.genius_token or "")
        self.processing_manager = ProcessingManager(
            events=self.events,
            preferences=self.preferences,
            song_manager=self.song_manager,
            genius_client=self.genius_client,
            temp_dir=self.scratch_dir,
            log_level=self.log_level,
            is_playing=lambda path: self.playback_controller.now_playing_filename == path,
        )
        self.processing_manager.start()

        # Initialize pipeline tracker for processing page
        self.pipeline_tracker = PipelineTracker(
            download_manager=self.download_manager,
            processing_manager=self.processing_manager,
            song_manager=self.song_manager,
            events=self.events,
        )
        self.library_tools = LibraryTools(
            processing_manager=self.processing_manager,
            song_manager=self.song_manager,
            download_path=self.download_path,
            genius_client=self.genius_client,
            state_path=Path(get_data_directory()) / "library_tools" / "state.json",
            events=self.events,
            download_manager=self.download_manager,
        )
        self.queue_hold = QueueHold(
            queue_manager=self.queue_manager,
            events=self.events,
            library_tools=self.library_tools,
            song_manager=self.song_manager,
        )
        # After the tracker and the queue hold: their song_downloaded handlers run
        # first (handlers run in registration order), so the tracker row and the
        # held queue item have their song path when LibraryTools emits
        # processing_queued, needs_pick or processing_skipped.
        self.events.on("song_downloaded", self.library_tools.on_song_downloaded)
        # Before the library startup block, so it hears the warm start's sync_finished.
        self.popularity = PopularityFiller(self.db, self.events)

        # Wire the overlay state provider so the overlay thread can render the TV screens
        if self.mpv_controller.is_running:
            self.playback_controller._get_queue_view = self._build_queue_view
            self.mpv_controller.set_overlay_state_provider(
                self.playback_controller.build_overlay_state
            )

        # Song library startup: warm cache from DB or blocking cold scan
        paths = self.db.get_all_song_paths()
        if paths:
            self.song_manager.songs.update(paths)
            logging.info("Loaded songs from database, syncing in the background")
            self.sync_library()
        else:
            logging.info("No existing database found, scanning song directory")
            result = self._scanner.scan(self.download_path)
            self._apply_scan_result(result)
        self.popularity.start()

    def _build_queue_view(self) -> QueueView:
        """The queue as the TV's screen between songs shows it, read in one go under the lock."""
        hide = self.preferences.get_or_default("random_hide")
        with self.queue_manager.lock:
            upcoming = self.queue_manager.upcoming(1)
            return queue_view(
                self.queue_manager.queue,
                upcoming[0] if upcoming else None,
                hide,
                self.queue_manager.reel_pool,
                reveals=self._reveals,
            )

    def _apply_scan_result(self, result: ScanResult) -> None:
        """Update SongList, emit notifications and start the loudness sweep after a scan.

        Both the cold start scan and the background sync end here, so the sweep
        cannot be skipped by whichever path a start takes.
        """
        if result.added or result.moved or result.deleted:
            self.song_manager.songs.update(self.db.get_all_song_paths())
            parts = [
                label
                for count, label in [
                    (result.added, f"{result.added} added"),
                    (result.moved, f"{result.moved} moved"),
                    (result.deleted, f"{result.deleted} removed"),
                ]
                if count
            ]
            self.events.emit("notification", f"Library updated: {', '.join(parts)}", "success")

        if result.halt is not None:
            self.events.emit(
                "notification",
                f"Song scan removed nothing: {result.halt.value}. "
                f"Song folder: {self.download_path}",
                "danger",
            )
            return

        logging.info(f"Scan complete: {result}")
        self.library_tools.start_loudness_sweep()

    def sync_library(self, force: bool = False) -> bool:
        """Trigger a background library scan.

        Used for warm startup reconciliation, admin 'Sync Now' and, with
        ``force``, 'Force Sync' (removes missing songs past the safety check).
        Returns False if a sync is already in progress.
        """
        if not self._sync_lock.acquire(blocking=False):
            return False
        self.events.emit("sync_started")
        thread = threading.Thread(target=self._background_sync, args=(force,), daemon=True)
        thread.start()
        return True

    def preview_library_sync(self) -> ScanPreview:
        """What a sync would do now, for the Force Sync confirmation."""
        return self._scanner.preview(self.download_path)

    def _background_sync(self, force: bool = False) -> None:
        # The lock is held until sync_finished is out, so a sync started next
        # never sees this one's result arrive after its own sync_started.
        problem: str | None = "failed"
        changes: dict[str, int] | None = None
        try:
            logging.info(f"Background library scan starting: {self.download_path}")
            result = self._scanner.scan(self.download_path, force=force)
            changes = {"added": result.added, "moved": result.moved, "deleted": result.deleted}
            self._apply_scan_result(result)
            problem = result.halt.name.lower() if result.halt else None
        finally:
            try:
                self.events.emit("sync_finished", problem, changes)
            finally:
                self._sync_lock.release()

    def _send_sync_finished(
        self, problem: str | None = None, changes: dict[str, int] | None = None
    ) -> None:
        """Tell the admin page a sync ended, what went wrong if anything did, and what it changed.

        ``problem`` is a ``ScanHalt`` name in lower case, "failed", or None for
        a clean run; the page turns it into its own translated message.
        ``changes`` holds the scan's ``added``, ``moved`` and ``deleted`` counts
        (what a halted scan left, deletes included), or None when the scan raised.
        """
        if self.socketio:
            self.socketio.emit(
                "sync_finished", {"problem": problem, "changes": changes}, namespace="/"
            )

    def _load_preferences(self, **cli_overrides: Any) -> None:
        """Load preference-driven attributes from config file.

        Priority: CLI argument (if provided) > config file > PreferenceManager.DEFAULTS
        """
        self.preferences.apply_all(**cli_overrides)

    def get_url(self):
        """Get the URL for accessing the PiKaraoke web interface.

        On Raspberry Pi, retries getting the IP address for up to 30 seconds
        in case the network is still initializing at startup.

        Returns:
            URL string in format http://ip:port
        """
        if self.is_raspberry_pi:
            # retry in case pi is still starting up
            # and doesn't have an IP yet (occurs when launched from /etc/rc.local)
            end_time = int(time.time()) + 30
            while int(time.time()) < end_time:
                addresses_str = (
                    subprocess.check_output(["hostname", "-I"]).strip().decode("utf-8", "ignore")
                )
                addresses = addresses_str.split(" ")
                self.ip = addresses[0]
                if len(self.ip) < 7:
                    logging.debug("Couldn't get IP, retrying....")
                else:
                    break
        else:
            self.ip = get_ip(self.platform)

        logging.debug("IP address (for QR code and splash screen): " + self.ip)

        if self.url_override != None:
            logging.debug("Overriding URL with " + self.url_override)
            url = self.url_override
        else:
            url = f"http://{self.ip}:{self.port}"
        return url

    def log_settings_to_debug(self) -> None:
        """Log all current settings at debug level."""
        output = ""
        for key, value in sorted(vars(self).items()):
            output += f"  {key}: {value}\n"
        logging.debug("\n\n" + output)

    def generate_qr_code(self) -> None:
        """Generate a QR code image for the web interface URL."""
        logging.debug("Generating URL QR code")
        qr = qrcode.QRCode(
            version=1,
            box_size=1,
            border=4,
        )
        qr.add_data(self.url)
        qr.make()
        img = qr.make_image(image_factory=PyPNGImage)
        # Use writable data directory instead of program directory
        data_dir = get_data_directory()
        self.qr_code_path = os.path.join(data_dir, "qrcode.png")
        img.save(self.qr_code_path)  # type: ignore[arg-type]

    def send_notification(self, message: str, color: str = "primary") -> None:
        """Send a notification to the web interface.

        Args:
            message: Notification message text.
            color: Bulma color class (primary, warning, success, danger).
        """
        # Color should be bulma compatible: primary, warning, success, danger
        hide_notifications = self.preferences.get_or_default("hide_notifications")
        if not hide_notifications:
            # don't allow new messages to clobber existing commands, one message at a time
            # other commands have a higher priority
            if self.now_playing_notification != None:
                return
            self.now_playing_notification = message + "::is-" + color
            # Emit notification via SocketIO for event-driven architecture
            if self.socketio:
                self.socketio.emit("notification", self.now_playing_notification, namespace="/")

    def log_and_send(self, message: str, category: str = "info") -> None:
        """Log a message and send it as a notification.

        Args:
            message: Message to log and display.
            category: Message category (info, success, warning, danger).
        """
        # Category should be one of: info, success, warning, danger
        if category == "success":
            logging.info(message)
            self.send_notification(message, "success")
        elif category == "warning":
            logging.warning(message)
            self.send_notification(message, "warning")
        elif category == "danger":
            logging.error(message)
            self.send_notification(message, "danger")
        else:
            logging.info(message)
            self.send_notification(message, "primary")

    def transpose_current(self, semitones: int) -> None:
        """Live pitch change on current song (no restart, no re-enqueue).

        Args:
            semitones: Number of semitones to transpose.
        """
        if not self.playback_controller.is_playing:
            logging.warning("Cannot transpose: no song currently playing")
            return
        self.log_and_send(
            _("Transposing by %s semitones: %s") % (semitones, self.playback_controller.now_playing)
        )
        self.playback_controller.set_pitch(semitones)
        self.update_now_playing_socket()

    @property
    def volume(self) -> float:
        """Current volume level (0.0 to 1.0).

        The setter automatically applies the value to the system audio sink
        whenever MPV is running, keeping the UI and system volume in sync
        regardless of whether the write comes from the slider, a preference
        save, or startup initialization.
        """
        return getattr(self, "_volume", 0.85)

    @volume.setter
    def volume(self, value: float) -> None:
        self._volume = value
        if getattr(self, "mpv_controller", None) and self.mpv_controller.is_running:
            pct = max(0, min(100, int(value * 100)))
            self.mpv_controller.set_system_volume(pct)

    def volume_change(self, vol_level: float) -> bool:
        """Set system volume level, log, and notify clients.

        Args:
            vol_level: Volume level (0.0 to 1.0).

        Returns:
            True after setting volume.
        """
        self.volume = vol_level  # property setter applies to system volume
        self.log_and_send(_("Volume: %s") % int(vol_level * 100))
        self.update_now_playing_socket()
        return True

    def set_subtitle_delay(self, delay: float) -> None:
        """Set subtitle delay -- applies live to MPV.

        Args:
            delay: Subtitle delay in seconds (negative = earlier, positive = later).
        """
        self.subtitle_delay = delay
        self.playback_controller.set_subtitle_delay(delay)
        self.log_and_send(_("Subtitle delay: %s seconds") % delay)
        self.update_now_playing_socket()

    def set_vocal_volume(self, volume: float) -> None:
        """Set vocal volume for dual-stem playback.

        Args:
            volume: Vocal volume level (0.0 to 1.0).
        """
        self.playback_controller.set_vocal_volume(volume)
        # MSG: Message shown on the TV when the original vocals level changes
        self.log_and_send(_("Original vocals: %s%%") % int(volume * 100))
        self.update_now_playing_socket()

    def set_sub_mode(self, mode: str) -> None:
        """Set subtitle mode for current song.

        Args:
            mode: One of 'karaoke', 'srt', 'off'.
        """
        self.playback_controller.set_sub_mode(mode)
        mode_labels = {
            # MSG: Lyric style where each word lights up as it is sung
            "karaoke": _("Karaoke"),
            # MSG: Lyric style that shows the song's words a whole line at a time
            "srt": _("Subtitles"),
            # MSG: Lyric style that shows no words
            "off": _("Off"),
        }
        # MSG: Message shown on the TV when the lyric style changes. %s is Karaoke, Subtitles or Off
        self.log_and_send(_("Lyrics: %s") % mode_labels.get(mode, mode))
        self.update_now_playing_socket()

    def restart(self) -> bool:
        """Restart current song from beginning."""
        if self.playback_controller.is_playing:
            now_playing = self.playback_controller.now_playing
            logging.info("Restarting: " + (now_playing or "unknown song"))
            self.playback_controller.restart()
            self.update_now_playing_socket()
            return True
        else:
            logging.warning("Tried to restart, but no file is playing!")
            return False

    def stop(self) -> None:
        """Stop the karaoke run loop and shut down MPV."""
        self.running = False
        self.processing_manager.stop()
        self.mpv_controller.quit()

    def handle_run_loop(self) -> None:
        """Handle one iteration of the main run loop with a sleep interval."""
        time.sleep(self.loop_interval / 1000)

    def reset_now_playing_notification(self) -> None:
        """Clear the current notification."""
        self.now_playing_notification = None

    def reset_now_playing(self) -> None:
        """Reset all now playing state to defaults."""
        self.playback_controller.reset_now_playing()
        self.volume = self.preferences.get_or_default("volume")
        # Reset subtitle delay to config default for next song
        self.subtitle_delay = self.preferences.get_or_default("subtitle_delay")
        self.update_now_playing_socket()

    def rename_singer(self, old: str, new: str) -> None:
        """Move a renamed guest's songs (queued, held, in processing, playing) to the new name.

        Called by SingerRegistry.save with the registry lock held, so each step takes its
        own lock and releases it before the next: none may take the registry lock. Every copy
        of the name moves first and the pages are told after. A notification that raises is
        logged and not raised: the songs have all moved, so the save must still return the new
        name to the phone. The notifications after the failing one are skipped; the TV overlay
        re-renders on its own poll and the pages catch up on their next push.
        """
        queue_moved = self.queue_manager.rename_user(old, new)
        self.pipeline_tracker.rename_user(old, new)
        playing_moved = self.playback_controller.rename_singer(old, new)
        try:
            if queue_moved:
                self.events.emit("queue_update")
            if playing_moved:
                self.playback_controller.refresh_overlays()
            if queue_moved or playing_moved:
                # Up Next and Now Playing show the singer's name
                self.events.emit("now_playing_update")
        except Exception:
            logging.exception("Telling the pages about the rename %r -> %r failed", old, new)

    def get_now_playing(self) -> dict[str, Any]:
        """Get the current playback state.

        Returns:
            Dictionary with now playing info, queue preview, and volume.
        """
        upcoming = self.queue_manager.upcoming(1)
        # Masked for every viewer, admins included: this one payload reaches every phone
        hide = self.preferences.get_or_default("random_hide")
        next_song = mask_item(upcoming[0], hide) if upcoming else None

        # Get playback state from PlaybackController
        playback_state = self.playback_controller.get_now_playing()
        title = playback_state["now_playing"]
        artist, song = split_title(title) if title else (None, None)

        return {
            **playback_state,
            "now_playing_artist": artist,
            "now_playing_song": song,
            "up_next": next_song["title"] if next_song else None,
            "next_user": next_song["user"] if next_song else None,
            "volume": self.volume,
            "subtitle_delay": self.subtitle_delay,
        }

    def update_now_playing_socket(self) -> None:
        """Emit now_playing state change via SocketIO."""
        if self.socketio:
            self.socketio.emit("now_playing", self.get_now_playing(), namespace="/")

    def _count_down(self) -> bool:
        """Count down on the TV before the next song, and say whether the song may start.

        The countdown starts over whenever a different song becomes next (the queue was
        reordered, the next song was paused or removed) or the hide setting hides or shows it, or
        its singer, since a hidden singer adds a reel and moves every stop of the reveal.
        Returns False, with the countdown cleared, when no song can play any more or the app is
        stopping.
        """
        timeline = self.playback_controller.timeline
        counting: tuple[str, bool, bool] | None = None
        while self.running:
            upcoming = self.queue_manager.upcoming(1)
            if not upcoming:
                break
            key = song_key(upcoming[0])
            mode = self.preferences.get_or_default("random_hide")
            hidden = hides_song(upcoming[0], mode)
            next_up = (key, hidden, hides_singer(upcoming[0], mode))
            if counting != next_up:
                # A hidden random pick's countdown is its reveal, whatever song_countdown is
                if hidden:
                    seconds = REVEAL_COUNTDOWN_S
                else:
                    seconds = self.preferences.get_number("song_countdown", 0, 99)
                timeline.start_countdown(key, seconds)
                counting = next_up
            if timeline.snapshot().countdown_left <= 0:
                return True
            time.sleep(_COUNTDOWN_POLL_S)
        timeline.clear_countdown()
        return False

    def _start_next_song(self) -> None:
        """Fade the inter-song screen to black, then pop the next song and play it.

        The black holds the screen from the first fade step until ``play_file`` has started the
        song (it lifts then), or until ``song_cleared`` when no song plays after all. The song is
        popped before it plays, so the frame drawn in between shows black, not the queue without it.
        A song that is no longer the one counted down (re-rolled or moved during the fade) is not
        played: the screen comes back and counts down the new next song.
        """
        timeline = self.playback_controller.timeline
        counted = timeline.snapshot().countdown_key
        timeline.song_starting()
        self.playback_controller.refresh_overlays()
        time.sleep(FADE_S)

        song = None
        with self.queue_manager.lock:
            upcoming = self.queue_manager.upcoming(1)
            if upcoming and song_key(upcoming[0]) == counted:
                song = self.queue_manager.pop_next()
        result = None
        if song:
            singer = self.singers.settings_for(song["user"])
            result = self.playback_controller.play_file(
                song["file"],
                song["user"],
                singer.semitones,
                singer.vocal_volume,
                singer.sub_mode,
            )
            if not result.success and result.error:
                self.log_and_send(result.error, "danger")
        if result is None or not result.success:
            timeline.song_cleared()
        # This countdown is spent: the song after this one gets its own
        timeline.clear_countdown()

    def run(self) -> None:
        """Main run loop - processes queue and plays songs.

        This method blocks until stop() is called or KeyboardInterrupt.
        """
        if not self.mpv_controller.is_running:
            logging.error("Cannot start run loop: MPV is not running")
            return

        logging.debug("Starting PiKaraoke run loop")
        logging.info(f"PiKaraoke started at: {self.url}")
        self.running = True
        while self.running:
            try:
                # Clean up if playback ended but state wasn't reset
                if (
                    not self.playback_controller.is_playing
                    and self.playback_controller.now_playing is not None
                ):
                    self.reset_now_playing()

                # Broadcast position to remote UI clients
                self.playback_controller.broadcast_position(self.socketio)

                # Start next song from queue if not currently playing
                if (
                    self.queue_manager.has_playable_song()
                    and not self.playback_controller.is_playing
                ):
                    self.reset_now_playing()
                    if self._count_down():
                        self._start_next_song()
                self.handle_run_loop()
            except KeyboardInterrupt:
                logging.warning("Keyboard interrupt: Exiting pikaraoke...")
                self.running = False
