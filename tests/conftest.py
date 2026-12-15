"""Pytest fixtures for PiKaraoke tests."""

from unittest.mock import MagicMock

import pytest

from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.popularity import well_known
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.queue_manager import QueueManager
from pikaraoke.lib.singers import SingerRegistry
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.lib.tv.queue_view import RevealCache
from pikaraoke.lib.tv.timeline import TvTimeline


class MockPlaybackController:
    """Minimal mock of PlaybackController for testing queue operations."""

    now_playing: str | None = None
    now_playing_filename: str | None = None
    now_playing_user: str | None = None
    now_playing_transpose: int = 0
    now_playing_vocal_volume: float = 0.0
    now_playing_duration: int | None = None
    now_playing_position: float | None = None
    is_paused: bool = False
    is_playing: bool = False

    def __init__(self) -> None:
        self.timeline = TvTimeline()

    def skip(self, log_action: bool = True) -> bool:
        if self.is_playing:
            self.reset_now_playing()
            return True
        return False

    def set_paused(self, paused: bool) -> bool:
        if self.is_playing:
            self.is_paused = paused
            return True
        return False

    def refresh_overlays(self) -> None:
        pass

    def reset_now_playing(self) -> None:
        self.now_playing = None
        self.now_playing_filename = None
        self.now_playing_user = None
        self.now_playing_transpose = 0
        self.now_playing_vocal_volume = 0.0
        self.now_playing_duration = None
        self.now_playing_position = None
        self.is_paused = False
        self.is_playing = False

    def get_now_playing(self) -> dict:
        return {
            "now_playing": self.now_playing,
            "now_playing_user": self.now_playing_user,
            "now_playing_duration": self.now_playing_duration,
            "now_playing_transpose": self.now_playing_transpose,
            "now_playing_position": self.now_playing_position,
            "is_paused": self.is_paused,
            "vocal_volume": self.now_playing_vocal_volume,
        }

    def restart(self) -> bool:
        """Mock restart."""
        if self.is_playing:
            self.is_paused = False
            return True
        return False

    def set_pitch(self, semitones: int) -> None:
        """Mock set_pitch."""
        self.now_playing_transpose = semitones

    def set_subtitle_delay(self, seconds: float) -> None:
        """Mock set_subtitle_delay."""
        pass

    def broadcast_position(self, socketio) -> None:
        """Mock broadcast_position."""
        pass


class MockSongManager:
    """Minimal mock of SongManager for testing."""

    def __init__(self, songs=None):
        self.songs = MockSongList(songs)
        self.download_path = "/fake/path"

    filename_from_path = SongManager.filename_from_path


class MockKaraoke:
    """Minimal mock of the Karaoke class for testing queue operations.

    This mock isolates the queue logic from external dependencies like
    filesystem, network, subprocess (ffmpeg, yt-dlp), etc.
    """

    def __init__(self, tmp_path):
        self.song_manager = MockSongManager()
        self._socketio = None
        self.events = EventSystem()
        self.preferences = PreferenceManager(
            config_file_path=str(tmp_path / "config.ini"), target=self
        )
        self.playback_controller = MockPlaybackController()
        self.mpv_controller = MagicMock()
        self.mpv_controller.set_system_volume = MagicMock()
        self.mpv_controller.quit = MagicMock()
        self.mpv_controller.is_running = True
        self.volume = 0.85
        self.running = True
        self.now_playing_notification = None
        self.subtitle_delay = 0
        self.temp_dir = ""
        self.processing_manager = MagicMock()
        # What the database's view counts hold
        self.view_counts: dict[str, int] = {}

        # Set preferences that differ from defaults
        self.preferences.set("enable_fair_queue", True)

        # Wire event handlers (mirrors karaoke.py wiring)
        self.events.on("notification", self.log_and_send)
        self.events.on(
            "queue_update",
            lambda: self._socketio.emit("queue_update", namespace="/") if self._socketio else None,
        )
        self.events.on("now_playing_update", self.update_now_playing_socket)
        self.events.on("skip_requested", lambda: self.playback_controller.skip(False))

        # Initialize queue manager
        self._reveals = RevealCache()
        self.queue_manager = QueueManager(
            preferences=self.preferences,
            events=self.events,
            get_now_playing_user=lambda: self.playback_controller.now_playing_user,
            get_now_playing_file=lambda: self.playback_controller.now_playing_filename,
            filename_from_path=SongManager.filename_from_path,
            get_well_known_songs=lambda: well_known(
                self.song_manager.songs,
                self.view_counts,
                self.preferences.get_number("random_min_views", 0, float("inf")),
            ),
            get_guests=lambda: self.singers.names(),
        )
        self.singers = SingerRegistry(self.preferences, on_rename=self._refuse_rename)

    @staticmethod
    def _refuse_rename(old, new):
        """A rename through this mock would move no songs and pass anyway, so it fails."""
        raise AssertionError(
            f"MockKaraoke cannot rename {old!r} to {new!r}: it moves no songs. "
            "Use the `party` fixture in tests/unit/test_karaoke_rename_singer.py."
        )

    @property
    def socketio(self):
        """Get the socketio instance."""
        return self._socketio

    @socketio.setter
    def socketio(self, value):
        """Set the socketio instance."""
        self._socketio = value

    # Import the actual methods we want to test
    from pikaraoke.karaoke import Karaoke

    # Bind the real methods to our mock class
    get_now_playing = Karaoke.get_now_playing
    reset_now_playing = Karaoke.reset_now_playing
    send_notification = Karaoke.send_notification
    log_and_send = Karaoke.log_and_send
    update_now_playing_socket = Karaoke.update_now_playing_socket
    volume_change = Karaoke.volume_change
    restart = Karaoke.restart
    stop = Karaoke.stop
    reset_now_playing_notification = Karaoke.reset_now_playing_notification
    run = Karaoke.run
    _count_down = Karaoke._count_down
    _start_next_song = Karaoke._start_next_song
    _build_queue_view = Karaoke._build_queue_view


class MockSongList:
    """Minimal mock of SongList for testing."""

    def __init__(self, songs=None):
        self._songs = set(songs) if songs else set()

    def __contains__(self, item):
        return item in self._songs

    def __len__(self):
        return len(self._songs)

    def __iter__(self):
        return iter(sorted(self._songs))

    def add(self, song):
        self._songs.add(song)

    def remove(self, song):
        self._songs.discard(song)


@pytest.fixture
def mock_karaoke(tmp_path):
    """Create a MockKaraoke instance for testing."""
    return MockKaraoke(tmp_path)


@pytest.fixture
def mock_karaoke_with_songs(tmp_path):
    """Create a MockKaraoke instance with pre-populated songs."""
    k = MockKaraoke(tmp_path)
    songs = [
        "/songs/Artist - Song One---abc123.mp4",
        "/songs/Artist - Song Two---def456.mp4",
        "/songs/Artist - Song Three---ghi789.mp4",
        "/songs/Another Artist - Track---jkl012.mp4",
        "/songs/Band - Hit Song---mno345.mp4",
    ]
    k.song_manager = MockSongManager(songs)
    # From the biggest to exactly the default floor (100M); 1B takes the first two
    k.view_counts = dict(
        zip(songs, [1_500_000_000, 1_000_000_000, 400_000_000, 150_000_000, 100_000_000])
    )
    return k


@pytest.fixture(autouse=True)
def _no_model_downloads(monkeypatch):
    """A test that picks a Chinese language must not start a real download of the model.

    ``test_chinese_models`` imports the real ``request_download`` at module scope, before this
    patch applies, and tests that.
    """
    from pikaraoke.lib import chinese_models

    monkeypatch.setattr(chinese_models, "request_download", lambda language: False)
