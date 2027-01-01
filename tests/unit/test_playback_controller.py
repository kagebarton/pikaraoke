"""Unit tests for playback_controller module."""

import logging
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from pikaraoke.lib import bar_detect
from pikaraoke.lib import playback_controller as pc_module
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.playback_controller import (
    PlaybackController,
    PlaybackResult,
    initial_sub_mode,
)
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.stem_loudness import StemLoudness, gain_db, stem_paths, write_tag
from pikaraoke.lib.tv.queue_view import NextSong, QueueView
from pikaraoke.lib.tv.state import NowSong
from pikaraoke.lib.tv.timeline import TvTimeline

TINY_STEM = Path(__file__).parent / "data" / "stem_loudness" / "tiny.m4a"


@pytest.fixture
def test_prefs():
    """Create a PreferenceManager for testing."""
    return PreferenceManager("/nonexistent/test_config.ini")


@pytest.fixture
def mock_mpv():
    """Create a mock MpvController."""
    mpv = MagicMock()
    mpv.position = 0.0
    mpv.duration = 180.0
    mpv.is_idle = True
    mpv.is_paused = False
    mpv.play = MagicMock()
    mpv.stop = MagicMock()
    mpv.seek = MagicMock()

    def set_paused(paused):
        changed = mpv.is_paused != paused
        mpv.is_paused = paused
        return changed

    mpv.set_paused = MagicMock(side_effect=set_paused)
    mpv.set_pitch = MagicMock()
    mpv.set_subtitle_delay = MagicMock()
    mpv.restart = MagicMock()
    mpv.tick_overlays = MagicMock()
    mpv.load_placeholder = MagicMock()
    mpv.build_filter = MagicMock(return_value="[aid1]rubberband@rb=pitch=1.0[ao]")
    mpv.osd_size = (1920, 1080)
    return mpv


class TestPlaybackResult:
    """Tests for PlaybackResult dataclass."""

    def test_success_result(self):
        """Test successful playback result."""
        result = PlaybackResult(success=True)

        assert result.success is True
        assert result.error is None

    def test_failure_result(self):
        """Test failed playback result."""
        result = PlaybackResult(success=False, error="File not found")

        assert result.success is False
        assert result.error == "File not found"


class TestPlaybackControllerInit:
    """Tests for PlaybackController initialization."""

    def test_init_sets_attributes(self, test_prefs, mock_mpv):
        """Test that init sets expected attributes."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)

        assert pc.preferences == test_prefs
        assert pc.events == events
        assert pc.filename_from_path == filename_fn
        assert pc.mpv == mock_mpv
        assert pc.now_playing is None
        assert pc.now_playing_filename is None
        assert pc.now_playing_user is None
        assert pc.is_playing is False


class TestPlaybackControllerPlayFile:
    """Tests for PlaybackController.play_file method."""

    @patch("pikaraoke.lib.playback_controller.os.path.isfile", return_value=True)
    def test_play_file_success(self, mock_isfile, test_prefs, mock_mpv):
        """Test successful playback."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: "Test Song"

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        mock_mpv.duration = 180

        result = pc.play_file("/songs/test.mp4", "TestUser", 2, 0.4, "karaoke")

        assert result.success is True
        assert pc.now_playing == "Test Song"
        assert pc.now_playing_filename == "/songs/test.mp4"
        assert pc.now_playing_user == "TestUser"
        assert pc.now_playing_transpose == 2
        assert pc.now_playing_duration == 180
        assert pc.is_playing is True
        mock_mpv.play.assert_called_once()
        # State is set before mpv.play and tick_overlays called once after
        mock_mpv.tick_overlays.assert_called_once()
        # Verify ordering: state-set happens before mpv.play
        play_call_index = None
        tick_call_index = None
        for i, call in enumerate(mock_mpv.method_calls):
            if call[0] == "play":
                play_call_index = i
            elif call[0] == "tick_overlays":
                tick_call_index = i
        assert play_call_index is not None, "mpv.play should have been called"
        assert tick_call_index is not None, "mpv.tick_overlays should have been called"
        assert tick_call_index > play_call_index, "tick_overlays must come after mpv.play"

    @patch("pikaraoke.lib.playback_controller.os.path.isfile", return_value=True)
    def test_play_file_uses_the_given_key_and_vocal_volume_not_the_preference(
        self, mock_isfile, tmp_path, mock_mpv
    ):
        """The singer's values start the song, whatever the house vocal_volume preference says."""
        prefs = PreferenceManager(config_file_path=str(tmp_path / "config.ini"))
        prefs.set("vocal_volume", 0.9)
        pc = PlaybackController(
            prefs, EventSystem(), lambda x, remove_youtube_id=True: "Song", mock_mpv
        )

        result = pc.play_file("/songs/test.mp4", "TestUser", -2, 0.15, "karaoke")

        assert result.success is True
        play_kwargs = mock_mpv.play.call_args[1]
        assert play_kwargs["semitones"] == -2
        assert play_kwargs["vocal_volume"] == 0.15
        assert pc.now_playing_transpose == -2
        assert pc.now_playing_vocal_volume == 0.15

    @patch("pikaraoke.lib.playback_controller.os.path.isfile", return_value=True)
    def test_play_file_stream_failure(self, mock_isfile, test_prefs, mock_mpv):
        """Test playback when stream manager fails."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: "Test Song"

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)

        # No need to mock stream_manager -- MPV plays directly
        # This test is now about MPV play failure
        result = pc.play_file("/songs/test.mp4", "TestUser", 0, 0.4, "karaoke")

        assert result.success is True  # MPV play is fire-and-forget in this mock


class TestInitialSubMode:
    """The lyric style a song starts in: the chosen one if the song has its file, else the other."""

    @pytest.mark.parametrize(
        "chosen, has_ass, has_srt, expected",
        [
            ("karaoke", True, True, "karaoke"),
            ("karaoke", True, False, "karaoke"),
            ("karaoke", False, True, "srt"),
            ("karaoke", False, False, "off"),
            ("srt", True, True, "srt"),
            ("srt", True, False, "karaoke"),
            ("srt", False, True, "srt"),
            ("srt", False, False, "off"),
            ("off", True, True, "off"),
            ("off", True, False, "off"),
            ("off", False, True, "off"),
            ("off", False, False, "off"),
        ],
    )
    def test_the_chosen_style_then_the_other_lyrics_then_off(
        self, chosen, has_ass, has_srt, expected
    ):
        assert initial_sub_mode(chosen, has_ass, has_srt) == expected

    @patch("pikaraoke.lib.playback_controller.os.path.isfile", return_value=True)
    def test_play_file_starts_a_song_with_both_files_in_the_chosen_style(
        self, mock_isfile, test_prefs, mock_mpv, tmp_path
    ):
        song = tmp_path / "song.mp4"
        song.write_text("fake")
        (tmp_path / "karaoke").mkdir()
        (tmp_path / "karaoke" / "song.ass").write_text("ass")
        (tmp_path / "subtitles").mkdir()
        (tmp_path / "subtitles" / "song.srt").write_text("srt")
        pc = PlaybackController(
            test_prefs, EventSystem(), lambda x, remove_youtube_id=True: "Song", mock_mpv
        )

        result = pc.play_file(str(song), "TestUser", 0, 0.4, "srt")

        assert result.success is True
        assert mock_mpv.play.call_args[1]["initial_sub_mode"] == "srt"
        assert pc.now_playing_sub_mode == "srt"
        assert pc.now_playing_subs_available == {"ass": True, "srt": True}


class TestPlaybackControllerMissingFile:
    """Tests for file-existence guard in play_file."""

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_returns_error_for_nonexistent_file(self, mock_gettext, test_prefs, mock_mpv):
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)

        result = pc.play_file("/nonexistent/song.mp4", "TestUser", 0, 0.4, "karaoke")

        assert result.success is False
        assert "not found" in result.error

    @patch("pikaraoke.lib.playback_controller.os.path.isfile", return_value=True)
    def test_existing_file_proceeds_normally(self, mock_isfile, test_prefs, mock_mpv, tmp_path):
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: "Test Song"

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)

        song = tmp_path / "song.mp4"
        song.write_text("fake")

        result = pc.play_file(str(song), "TestUser", 0, 0.4, "karaoke")

        assert result.success is True
        mock_mpv.play.assert_called_once()


class TestPlaybackControllerEndSong:
    """Tests for PlaybackController.end_song method."""

    def test_end_song_cleans_up(self, test_prefs, mock_mpv):
        """Test that end_song cleans up resources."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.now_playing = "Test Song"
        pc.is_playing = True

        # Track emitted events
        emitted_events = []
        events.on("song_ended", lambda: emitted_events.append("song_ended"))

        pc.end_song()

        assert pc.is_playing is False
        assert pc.now_playing is None
        mock_mpv.stop.assert_called_once()
        mock_mpv.load_placeholder.assert_called_once()
        mock_mpv.tick_overlays.assert_called_once()
        assert "song_ended" in emitted_events

    def test_end_song_holds_the_playback_lock(self, test_prefs, mock_mpv):
        """A skip's fade, end of file and the remote's force-end can land together: one ends it."""
        pc = PlaybackController(test_prefs, EventSystem(), lambda x, **kw: x, mock_mpv)
        pc.is_playing = True
        held = []
        mock_mpv.stop.side_effect = lambda: held.append(pc._playback_lock.locked())

        pc.end_song(reason="error")

        assert held == [True]

    def test_end_song_prevents_double_end(self, test_prefs, mock_mpv):
        """Test that end_song doesn't double-end."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.is_playing = False

        pc.end_song()

        mock_mpv.stop.assert_not_called()


class TestPlaybackControllerSkip:
    """A skip fades the picture and the music out together, then ends the song."""

    @pytest.fixture
    def threads(self, monkeypatch):
        """Threads skip() starts, held back so the test decides when the fade runs."""
        started = []

        class HeldThread:
            def __init__(self, target, args=(), name=None, daemon=None):
                self.target, self.args = target, args

            def start(self):
                started.append(self)

            def run(self):
                self.target(*self.args)

        monkeypatch.setattr(pc_module, "threading", SimpleNamespace(Thread=HeldThread))
        return started

    @pytest.fixture
    def sleeps(self, monkeypatch):
        """Every sleep the fade makes, with no waiting; ``on_sleep`` runs inside each."""
        taken = SimpleNamespace(seconds=[], on_sleep=lambda: None)

        def sleep(seconds):
            taken.seconds.append(seconds)
            taken.on_sleep()

        monkeypatch.setattr(pc_module, "time", SimpleNamespace(sleep=sleep))
        return taken

    @pytest.fixture
    def pc(self, test_prefs, mock_mpv):
        controller = PlaybackController(
            test_prefs, EventSystem(), lambda p, remove_youtube_id=True: p, mock_mpv
        )
        controller.now_playing = "Test Song"
        controller.is_playing = True
        controller.timeline.song_started()
        return controller

    def test_skip_when_not_playing(self, test_prefs, mock_mpv):
        pc = PlaybackController(test_prefs, EventSystem(), lambda p, **kw: p, mock_mpv)

        assert pc.skip() is False
        assert pc.timeline.snapshot().since_ending is None

    def test_it_returns_at_once_with_the_song_still_playing_and_the_picture_fading(
        self, pc, mock_mpv, threads
    ):
        assert pc.skip() is True

        assert pc.is_playing is True
        mock_mpv.stop.assert_not_called()
        assert pc.timeline.snapshot().since_ending is not None
        mock_mpv.tick_overlays.assert_called()  # the fade shows now, not at the next idle frame
        assert len(threads) == 1

    def test_the_music_steps_down_to_silence_in_twenty_steps_over_a_second(
        self, pc, mock_mpv, threads, sleeps
    ):
        pc.skip()
        threads[0].run()

        assert [c.args[0] for c in mock_mpv.set_player_volume.call_args_list] == list(
            range(95, -1, -5)
        )
        assert sleeps.seconds == [pytest.approx(0.05)] * 20
        assert sum(sleeps.seconds) == pytest.approx(1.0)

    def test_the_song_ends_as_skipped_after_the_last_step(self, pc, mock_mpv, threads, sleeps):
        pc.skip()

        threads[0].run()

        assert pc.is_playing is False
        calls = [c[0] for c in mock_mpv.mock_calls]
        assert calls.index("set_player_volume") < calls.index("stop")
        assert mock_mpv.set_player_volume.call_args_list[-1].args == (0,)
        mock_mpv.stop.assert_called_once()
        assert pc.timeline.snapshot().since_ending is None  # end_song cleared it

    def test_a_second_skip_during_the_fade_does_nothing(
        self, pc, mock_mpv, threads, sleeps, caplog
    ):
        caplog.set_level(logging.INFO)

        assert pc.skip() is True
        assert pc.skip() is False
        threads[0].run()

        assert len(threads) == 1
        assert sum(r.getMessage().startswith("Skip:") for r in caplog.records) == 1
        mock_mpv.stop.assert_called_once()

    def test_skipping_by_the_queue_says_nothing(self, pc, threads, caplog):
        caplog.set_level(logging.INFO)

        pc.skip(log_action=False)

        assert "Skip:" not in caplog.text
        assert len(threads) == 1

    def test_a_song_that_ends_on_its_own_during_the_fade_ends_once(
        self, pc, mock_mpv, threads, sleeps
    ):
        steps = []
        sleeps.on_sleep = lambda: (
            steps.append(None),
            pc.end_song(reason="complete") if len(steps) == 10 else None,
        )
        pc.skip()

        threads[0].run()

        mock_mpv.stop.assert_called_once()
        assert mock_mpv.set_player_volume.call_count == 10  # no more steps once it is gone

    def test_the_next_song_is_left_alone_when_the_skipped_one_ended_on_its_own(
        self, pc, mock_mpv, threads, sleeps
    ):
        def ends_and_the_next_one_starts_and_is_skipped_too():
            if mock_mpv.set_player_volume.call_count == 10:
                pc.end_song(reason="complete")
                pc.is_playing = True  # the run loop has started the next song
                pc.timeline.song_started()
                pc.skip()

        sleeps.on_sleep = ends_and_the_next_one_starts_and_is_skipped_too
        pc.skip()

        threads[0].run()  # the first song's fade, its song gone and the next one fading

        assert pc.is_playing is True
        mock_mpv.stop.assert_called_once()
        assert mock_mpv.set_player_volume.call_count == 10
        assert len(threads) == 2 and pc.timeline.snapshot().since_ending is not None

    def test_a_skip_that_lands_as_the_song_ends_on_its_own_leaves_nothing_behind(
        self, pc, mock_mpv, threads, monkeypatch
    ):
        # skip() read the song's number; the song then ended on its own and, with no countdown,
        # the run loop began loading the next one before the skip marked.
        read = pc.timeline.song_number

        def the_song_ends_and_the_next_one_loads():
            song = read()
            pc.end_song(reason="complete")
            pc.timeline.song_starting()
            pc.is_playing = True
            return song

        monkeypatch.setattr(pc.timeline, "song_number", the_song_ends_and_the_next_one_loads)

        assert pc.skip() is False

        assert threads == []
        assert pc.timeline.snapshot().since_ending is None
        monkeypatch.setattr(pc.timeline, "song_number", read)
        assert pc.skip() is True
        assert len(threads) == 1  # so the next song can still be skipped

    def test_a_fade_that_fails_is_logged_and_still_ends_the_song(
        self, pc, mock_mpv, threads, sleeps, caplog
    ):
        mock_mpv.set_player_volume.side_effect = RuntimeError("mpv gone")
        pc.skip()

        threads[0].run()

        assert "Skip fade failed" in caplog.text
        assert pc.is_playing is False  # not left playing under black with skip refused
        assert pc.timeline.snapshot().since_ending is None


class TestPlaybackControllerPause:
    """Tests for PlaybackController.pause method."""

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_pause_when_playing(self, mock_gettext, test_prefs, mock_mpv):
        """Test pause pauses the song."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.is_playing = True
        mock_mpv.is_paused = False

        result = pc.set_paused(True)

        assert result is True
        mock_mpv.set_paused.assert_called_once_with(True)

    def test_a_pause_for_a_paused_song_is_a_no_op(self, test_prefs, mock_mpv):
        """Regression: a timed-out Pause tapped again toggled playback back on."""
        events = EventSystem()
        pushed: list[bool] = []
        events.on("now_playing_update", lambda: pushed.append(True))
        pc = PlaybackController(test_prefs, events, lambda x, **kw: x, mock_mpv)
        pc.is_playing = True

        pc.set_paused(True)
        pc.set_paused(True)

        assert mock_mpv.is_paused is True
        assert len(pushed) == 1

    def test_a_pause_or_resume_draws_a_frame_at_once(self, test_prefs, mock_mpv):
        """Paused, the overlay idles; an end fade must not wait out that idle on resume."""
        pc = PlaybackController(test_prefs, EventSystem(), lambda x, **kw: x, mock_mpv)
        pc.is_playing = True

        pc.set_paused(True)
        pc.set_paused(False)

        assert mock_mpv.tick_overlays.call_count == 2

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_pause_reports_mpv_state_after_restart_while_paused(
        self, mock_gettext, test_prefs, mock_mpv, caplog
    ):
        """Regression: restart unpaused mpv but not the controller's own copy, so
        the next pause said "Resume" and every later push had the icon inverted.
        """
        events = EventSystem()
        caplog.set_level(logging.INFO)
        pushed: list[bool] = []

        def last_word() -> str:
            words = [r.getMessage().split(":")[0] for r in caplog.records]
            return [word for word in words if word in ("Pause", "Resume")][-1]

        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        events.on("now_playing_update", lambda: pushed.append(pc.get_now_playing()["is_paused"]))
        pc.is_playing = True

        def restart():
            mock_mpv.is_paused = False

        mock_mpv.restart.side_effect = restart

        pc.set_paused(True)
        assert (pushed[-1], last_word()) == (True, "Pause")

        pc.restart()
        pc.set_paused(True)
        assert (pushed[-1], last_word()) == (True, "Pause")

    def test_pause_when_not_playing(self, test_prefs, mock_mpv):
        """Test pause when nothing is playing."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)

        result = pc.set_paused(True)

        assert result is False


class TestPlaybackControllerGetNowPlaying:
    """Tests for PlaybackController.get_now_playing method."""

    def test_get_now_playing_returns_state(self, test_prefs, mock_mpv):
        """Test that get_now_playing returns current state."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.now_playing = "Test Song"
        pc.now_playing_user = "TestUser"
        pc.now_playing_transpose = 2
        mock_mpv.position = 45.0
        mock_mpv.is_paused = False

        state = pc.get_now_playing()

        assert state["now_playing"] == "Test Song"
        assert state["now_playing_user"] == "TestUser"
        assert state["now_playing_transpose"] == 2
        assert state["is_paused"] is False
        assert state["now_playing_position"] == 45.0


class TestPlaybackControllerResetNowPlaying:
    """Tests for PlaybackController.reset_now_playing method."""

    def test_reset_clears_all_state(self, test_prefs, mock_mpv):
        """Test that reset clears all now playing state."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.now_playing = "Test Song"
        pc.now_playing_user = "TestUser"
        pc.is_playing = True

        pc.reset_now_playing()

        assert pc.now_playing is None
        assert pc.now_playing_user is None
        assert pc.is_playing is False


class TestRenameSinger:
    """rename_singer shows a renamed guest's new name on the song playing now."""

    @pytest.fixture
    def events(self):
        return EventSystem()

    @pytest.fixture
    def pushed(self, events):
        """Names of the events the phones are told about, after this fixture is requested."""
        names = []
        events.on("now_playing_update", lambda: names.append("now_playing_update"))
        return names

    @pytest.fixture
    def controller(self, test_prefs, events, mock_mpv):
        pc = PlaybackController(test_prefs, events, lambda x, remove_youtube_id=True: x, mock_mpv)
        pc.is_playing = True
        pc.now_playing_user = "Mike"
        return pc

    def test_the_song_of_the_old_name_takes_the_new_one(self, controller):
        moved = controller.rename_singer("Mike", "Michael")

        assert moved is True
        assert controller.now_playing_user == "Michael"
        assert controller.get_now_playing()["now_playing_user"] == "Michael"

    def test_it_refreshes_nothing_because_the_caller_does(self, controller, mock_mpv, pushed):
        controller.rename_singer("Mike", "Michael")

        mock_mpv.tick_overlays.assert_not_called()
        assert pushed == []

    def test_another_guests_song_is_left_alone(self, controller):
        moved = controller.rename_singer("Sue", "Susan")

        assert moved is False
        assert controller.now_playing_user == "Mike"

    def test_nothing_playing_is_left_alone(self, controller):
        controller.reset_now_playing()

        moved = controller.rename_singer("Mike", "Michael")

        assert moved is False
        assert controller.now_playing_user is None


class TestPlaybackControllerNewMethods:
    """Tests for methods added in MPV migration."""

    def test_set_pitch(self, test_prefs, mock_mpv):
        """Test set_pitch changes pitch."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.is_playing = True

        pc.set_pitch(3)

        mock_mpv.set_pitch.assert_called_once_with(3)
        assert pc.now_playing_transpose == 3

    def test_restart(self, test_prefs, mock_mpv):
        """Test restart restarts song."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.is_playing = True

        result = pc.restart()

        assert result is True
        mock_mpv.restart.assert_called_once()

    def test_restart_not_playing(self, test_prefs, mock_mpv):
        """Test restart when not playing returns False."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.is_playing = False

        result = pc.restart()

        assert result is False

    def test_set_subtitle_delay(self, test_prefs, mock_mpv):
        """Test set_subtitle_delay forwards to MPV."""
        events = EventSystem()
        filename_fn = lambda x, remove_youtube_id=True: x

        pc = PlaybackController(test_prefs, events, filename_fn, mock_mpv)
        pc.is_playing = True

        pc.set_subtitle_delay(1.5)

        mock_mpv.set_subtitle_delay.assert_called_once_with(1.5)


class TestPlaybackControllerNormalization:
    """The remix gain comes from the loudness tags on the song's backing stem."""

    MEASURED = StemLoudness(backing_lufs=-18.0, mix50_lufs=-15.6, mix_peak_dbtp=-1.4)

    @staticmethod
    def make_song(folder, *, stems=True, values=None) -> str:
        song = folder / "Test Song---abcdefghijk.mp4"
        song.touch()
        if stems:
            for stem in stem_paths(song):
                stem.parent.mkdir(exist_ok=True)
                shutil.copy(TINY_STEM, stem)
            if values is not None:
                write_tag(stem_paths(song)[1], values)
        return str(song)

    @staticmethod
    def start(test_prefs, mock_mpv, song: str) -> PlaybackController:
        pc = PlaybackController(
            test_prefs, EventSystem(), lambda x, remove_youtube_id=True: "Test Song", mock_mpv
        )
        mock_mpv.duration = 180
        assert pc.play_file(song, "TestUser", 0, 0.4, "karaoke").success is True
        return pc

    def played_gain(self, test_prefs, mock_mpv, song: str):
        self.start(test_prefs, mock_mpv, song)
        return mock_mpv.play.call_args[1]["normalization_db"]

    def test_the_gain_is_forwarded_when_normalize_is_on(self, tmp_path, test_prefs, mock_mpv):
        test_prefs.set("normalize_audio", True)
        song = self.make_song(tmp_path, values=self.MEASURED)

        gain = self.played_gain(test_prefs, mock_mpv, song)

        assert gain == pytest.approx(gain_db(self.MEASURED, -24.0))
        assert gain == pytest.approx(-6.4)

    def test_the_target_preference_moves_the_gain(self, tmp_path, test_prefs, mock_mpv):
        test_prefs.set("normalize_audio", True)
        test_prefs.set("loudness_target", -20.0)
        song = self.make_song(tmp_path, values=self.MEASURED)

        assert self.played_gain(test_prefs, mock_mpv, song) == pytest.approx(-2.4)

    @pytest.mark.parametrize(
        ("saved", "used"),
        [(-5.0, -20.0), (-60.0, -30.0), ("", -24.0)],
        ids=["high", "low", "blank"],
    )
    def test_a_target_outside_the_range_is_held_to_it(
        self, tmp_path, test_prefs, mock_mpv, saved, used
    ):
        test_prefs.set("normalize_audio", True)
        test_prefs.set("loudness_target", saved)
        song = self.make_song(tmp_path, values=self.MEASURED)

        gain = self.played_gain(test_prefs, mock_mpv, song)

        assert gain == pytest.approx(gain_db(self.MEASURED, used))

    def test_nothing_is_read_when_normalize_is_off(self, tmp_path, test_prefs, mock_mpv):
        test_prefs.set("normalize_audio", False)
        song = self.make_song(tmp_path, values=self.MEASURED)

        with patch.object(pc_module, "read_tag") as read_tag:
            gain = self.played_gain(test_prefs, mock_mpv, song)

        assert gain is None
        read_tag.assert_not_called()

    def test_a_song_not_measured_yet_plays_as_it_is(self, tmp_path, test_prefs, mock_mpv):
        test_prefs.set("normalize_audio", True)
        song = self.make_song(tmp_path)  # stems, but no tag yet

        assert self.played_gain(test_prefs, mock_mpv, song) is None

    def test_a_song_without_stems_plays_un_normalized(self, tmp_path, test_prefs, mock_mpv):
        test_prefs.set("normalize_audio", True)
        song = self.make_song(tmp_path, stems=False)

        assert self.played_gain(test_prefs, mock_mpv, song) is None

    def test_a_new_target_reaches_the_song_playing_now(self, tmp_path, test_prefs, mock_mpv):
        test_prefs.set("normalize_audio", True)
        song = self.make_song(tmp_path, values=self.MEASURED)
        pc = self.start(test_prefs, mock_mpv, song)

        test_prefs.set("loudness_target", -20.0)
        pc.refresh_normalization()

        mock_mpv.set_normalization.assert_called_once_with(pytest.approx(-2.4))

    def test_switching_normalize_off_removes_the_gain_mid_song(
        self, tmp_path, test_prefs, mock_mpv
    ):
        test_prefs.set("normalize_audio", True)
        song = self.make_song(tmp_path, values=self.MEASURED)
        pc = self.start(test_prefs, mock_mpv, song)

        test_prefs.set("normalize_audio", False)
        pc.refresh_normalization()

        mock_mpv.set_normalization.assert_called_once_with(None)

    def test_nothing_is_applied_when_no_song_is_playing(self, test_prefs, mock_mpv):
        pc = PlaybackController(test_prefs, EventSystem(), lambda x, y=True: x, mock_mpv)

        pc.refresh_normalization()

        mock_mpv.set_normalization.assert_not_called()


class TestBuildOverlayState:
    """The snapshot the TV overlay thread draws each frame from."""

    @pytest.fixture
    def pc(self, tmp_path, mock_mpv):
        prefs = PreferenceManager(str(tmp_path / "config.ini"))
        return PlaybackController(
            prefs, EventSystem(), lambda p, remove_youtube_id=True: p, mock_mpv
        )

    def test_defaults(self, pc):
        state = pc.build_overlay_state()
        assert state.overlay_scale == 1.0
        assert state.overlay_margin == 16
        assert state.server_url == ""

    def test_the_address_is_asked_for_at_every_frame(self, pc):
        address = {"url": "http://192.168.1.5:5555"}
        pc._get_server_url = lambda: address["url"]
        assert pc.build_overlay_state().server_url == "http://192.168.1.5:5555"
        address["url"] = "http://10.0.0.9:5555"
        assert pc.build_overlay_state().server_url == "http://10.0.0.9:5555"

    @pytest.mark.parametrize(
        ("seconds", "wifi_turn"), [(0, True), (14.9, True), (15, False), (29.9, False), (30, True)]
    )
    def test_the_two_codes_take_turns(self, pc, monkeypatch, seconds, wifi_turn):
        pc.preferences.set("show_wifi_qr", True)
        pc._get_wifi_qr = lambda: "WIFI:T:nopass;S:Home;;"
        monkeypatch.setattr(pc_module.time, "monotonic", lambda: 3000.0 + seconds)
        state = pc.build_overlay_state()
        assert state.wifi_qr == "WIFI:T:nopass;S:Home;;"
        assert state.wifi_turn is wifi_turn

    def test_no_wifi_code_while_the_switch_is_off(self, pc):
        pc._get_wifi_qr = lambda: "WIFI:T:nopass;S:Home;;"
        state = pc.build_overlay_state()
        assert state.wifi_qr is None and state.wifi_turn is False

    def test_no_turn_without_a_wifi_code(self, pc, monkeypatch):
        pc.preferences.set("show_wifi_qr", True)
        monkeypatch.setattr(pc_module.time, "monotonic", lambda: 3000.0)
        assert pc.build_overlay_state().wifi_turn is False

    def test_the_password_is_not_in_the_state_as_printed(self, pc):
        pc.preferences.set("show_wifi_qr", True)
        pc._get_wifi_qr = lambda: "WIFI:T:WPA;S:Home;P:s3cret;;"
        assert "s3cret" not in repr(pc.build_overlay_state())

    @pytest.mark.parametrize(
        ("saved", "expected"), [("3", 2.0), ("2", 2.0), ("1.5", 1.5), ("0.2", 0.5), ("0.5", 0.5)]
    )
    def test_overlay_scale_is_held_to_half_to_double(self, pc, saved, expected):
        pc.preferences.set("overlay_scale", saved)
        assert pc.build_overlay_state().overlay_scale == expected

    @pytest.mark.parametrize(("saved", "expected"), [("80", 40), ("40", 40), ("0", 0), ("-5", 0)])
    def test_overlay_margin_is_held_to_zero_to_forty(self, pc, saved, expected):
        pc.preferences.set("overlay_margin", saved)
        assert pc.build_overlay_state().overlay_margin == expected

    @pytest.mark.parametrize("saved", ["", "abc", "1e1", "yes"])
    def test_a_saved_value_that_is_no_number_reads_as_the_default(self, pc, saved):
        # A cleared number box on the settings page saves "".
        pc.preferences.set("overlay_scale", saved)
        pc.preferences.set("overlay_margin", saved)
        state = pc.build_overlay_state()
        assert (state.overlay_scale, state.overlay_margin) == (1.0, 16)

    def test_the_countdown_setting_defaults_to_eight_seconds(self, pc):
        assert pc.build_overlay_state().song_countdown == 8

    @pytest.mark.parametrize(
        ("saved", "expected"), [("3", 3), ("0", 0), ("500", 99), ("-2", 0), ("", 8), ("soon", 8)]
    )
    def test_the_countdown_setting_is_held_to_zero_to_99_and_no_number_reads_as_the_default(
        self, pc, saved, expected
    ):
        pc.preferences.set("song_countdown", saved)
        assert pc.build_overlay_state().song_countdown == expected

    def test_the_state_carries_the_queue_the_karaoke_wired_in(self, pc):
        view = QueueView(up_next=NextSong("k", "Mina", "Song", "Artist"))
        pc._get_queue_view = lambda: view
        assert pc.build_overlay_state().queue is view

    def test_the_state_has_an_empty_queue_until_one_is_wired_in(self, pc):
        assert pc.build_overlay_state().queue == QueueView()

    def test_the_state_carries_a_snapshot_of_the_countdown(self, pc):
        pc.timeline.start_countdown("k", 8)
        snap = pc.build_overlay_state().timeline
        assert (snap.countdown_key, snap.countdown_s) == ("k", 8)
        assert 7 < snap.countdown_left <= 8

    def test_clock_text_has_no_leading_zero(self, pc):
        with patch("pikaraoke.lib.playback_controller.datetime") as clock:
            clock.now.return_value.strftime.return_value = "09:42 PM"
            assert pc.build_overlay_state().clock_text == "9:42 PM"
            clock.now.return_value.strftime.assert_called_once_with("%I:%M %p")

    def test_building_the_state_does_not_take_the_playback_lock(self, pc):
        # play_file holds the lock through the whole load; the overlay thread must not wait.
        with pc._playback_lock:
            assert pc.build_overlay_state() is not None


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class TestPlayClockWiring:
    """The timeline hears about every start, pause, restart and end, so the cards can time stages."""

    @pytest.fixture
    def clock(self):
        return FakeClock()

    @pytest.fixture
    def pc(self, tmp_path, mock_mpv, clock):
        prefs = PreferenceManager(str(tmp_path / "config.ini"))
        controller = PlaybackController(
            prefs, EventSystem(), lambda p, remove_youtube_id=True: "Artist - Title", mock_mpv
        )
        controller.timeline = TvTimeline(clock)
        return controller

    @patch("pikaraoke.lib.playback_controller.os.path.isfile", return_value=True)
    def play(self, pc, mock_isfile):
        assert pc.play_file("/songs/a.mp4", "Ann", 0, 0.4, "off").success

    def test_a_song_starts_the_clock_once_mpv_has_loaded_it(self, pc, mock_mpv, clock):
        seen = []
        mock_mpv.play.side_effect = lambda *a, **k: seen.append(pc.timeline.snapshot().started)

        self.play(pc)
        clock.now += 7

        assert seen == [False]  # not started while mpv was still loading
        snap = pc.timeline.snapshot()
        assert (snap.started, snap.play_s) == (True, 7)

    def test_the_screen_stops_being_black_for_the_start_once_the_song_has_started(self, pc):
        pc.timeline.song_starting()

        self.play(pc)

        assert pc.timeline.snapshot().starting is False

    @patch("pikaraoke.lib.playback_controller.os.path.isfile", return_value=True)
    def test_a_start_that_fails_after_the_song_started_is_rolled_back(
        self, mock_isfile, pc, mock_mpv
    ):
        mock_mpv.tick_overlays.side_effect = RuntimeError("player gone")

        result = pc.play_file("/songs/a.mp4", "Ann", 0, 0.4, "off")

        assert not result.success and pc.timeline.snapshot().started is False

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_pausing_stops_the_clock_and_resuming_starts_it(self, _, pc, mock_mpv, clock):
        self.play(pc)
        clock.now += 10

        pc.set_paused(True)
        clock.now += 60

        assert pc.timeline.snapshot().play_s == 10

        pc.set_paused(False)
        clock.now += 5

        assert pc.timeline.snapshot().play_s == 15

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_a_pause_while_the_song_loads_holds_the_clock_at_zero(self, _, pc, mock_mpv, clock):
        def pause_mid_load(*args, **kwargs):
            pc.set_paused(True)  # is_playing is already set, so the phone's pause lands

        mock_mpv.is_paused = False
        mock_mpv.play.side_effect = pause_mid_load
        self.play(pc)
        clock.now += 20

        assert pc.timeline.snapshot().play_s == 0

        pc.set_paused(False)
        clock.now += 3

        assert pc.timeline.snapshot().play_s == 3

    def test_a_restart_starts_the_clock_over(self, pc, clock):
        self.play(pc)
        clock.now += 90

        pc.restart()
        clock.now += 2

        assert pc.timeline.snapshot().play_s == 2

    def test_seeking_does_not_move_the_clock(self, pc, clock):
        self.play(pc)
        clock.now += 4

        pc.seek(200.0)

        assert pc.timeline.snapshot().play_s == 4

    def test_ending_a_song_clears_the_timeline(self, pc):
        self.play(pc)

        pc.end_song(reason="complete")

        snap = pc.timeline.snapshot()
        assert (snap.started, snap.play_s) == (False, 0.0)


class TestNowSongInTheOverlayState:
    @pytest.fixture
    def pc(self, tmp_path, mock_mpv):
        prefs = PreferenceManager(str(tmp_path / "config.ini"))
        return PlaybackController(
            prefs, EventSystem(), lambda p, remove_youtube_id=True: p, mock_mpv
        )

    def test_there_is_no_song_between_songs(self, pc):
        assert pc.build_overlay_state().song is None

    def test_the_song_carries_the_split_title_the_singer_and_the_settings(self, pc, mock_mpv):
        pc.is_playing = True
        pc.now_playing = "Queen - Bohemian Rhapsody"
        pc.now_playing_user = "Mina"
        pc.now_playing_transpose = -2
        pc.now_playing_dual_stem = True
        pc.now_playing_vocal_volume = 0.4
        mock_mpv.position, mock_mpv.duration = 42.5, 355.0

        assert pc.build_overlay_state().song == NowSong(
            song="Bohemian Rhapsody",
            artist="Queen",
            singer="Mina",
            semitones=-2,
            dual_stem=True,
            vocal_volume=0.4,
            position=42.5,
            duration=355.0,
        )

    def test_a_title_with_no_artist_is_all_song(self, pc):
        pc.is_playing = True
        pc.now_playing = "Halo"
        song = pc.build_overlay_state().song
        assert (song.artist, song.song) == ("", "Halo")

    def test_a_song_with_no_singer_yet_reads_as_an_empty_name(self, pc):
        # The overlay thread can land between the steps of play_file / reset_now_playing.
        pc.is_playing = True
        pc.now_playing = "Halo"
        pc.now_playing_user = None
        assert pc.build_overlay_state().song.singer == ""

    def test_no_song_while_reset_now_playing_has_cleared_the_title_but_not_yet_the_flag(self, pc):
        pc.is_playing = True
        pc.now_playing = None
        assert pc.build_overlay_state().song is None


class TestSettingChangesReachTheTimeline:
    """A key or vocal change grows the settings row; a repeat of the same value does not."""

    @pytest.fixture
    def pc(self, tmp_path, mock_mpv):
        prefs = PreferenceManager(str(tmp_path / "config.ini"))
        controller = PlaybackController(
            prefs, EventSystem(), lambda p, remove_youtube_id=True: p, mock_mpv
        )
        controller.is_playing = True
        controller.now_playing = "Artist - Title"
        controller.now_playing_transpose = 2
        controller.now_playing_vocal_volume = 0.4
        controller.now_playing_dual_stem = True
        return controller

    def changed(self, pc):
        return pc.timeline.snapshot().row_changed

    def test_a_new_key_is_a_key_change(self, pc):
        pc.set_pitch(3)
        assert self.changed(pc) == "key"

    def test_the_same_key_again_is_not(self, pc):
        pc.set_pitch(2)
        assert self.changed(pc) is None

    def test_a_new_vocal_level_is_a_vocals_change(self, pc):
        pc.set_vocal_volume(0.7)
        assert self.changed(pc) == "vocals"

    def test_the_same_vocal_level_again_is_not(self, pc):
        pc.set_vocal_volume(0.4)
        assert self.changed(pc) is None

    def test_a_song_with_one_track_has_no_vocal_level_to_change(self, pc):
        pc.now_playing_dual_stem = False
        pc.set_vocal_volume(0.7)
        assert self.changed(pc) is None

    def test_nothing_changes_when_no_song_is_playing(self, pc):
        pc.is_playing = False
        pc.set_pitch(5)
        pc.set_vocal_volume(0.9)
        assert self.changed(pc) is None


class TestVideoCrop:
    """The song's stored black-bar box becomes mpv's crop when the setting is on."""

    LETTERBOX = "656x480:632x274+8+102"
    PILLARBOX = "1280x720:1018x720+130+0"

    @pytest.fixture(autouse=True)
    def probe(self, monkeypatch):
        """The file's size as ffprobe reports it at song start: the letterbox's frame."""
        probe = MagicMock(return_value=(656, 480, 205.0))
        monkeypatch.setattr(bar_detect, "probe_video", probe)
        return probe

    def played_crop(self, test_prefs, mock_mpv, tmp_path, stored, on=True, forgotten=None):
        test_prefs.set("auto_crop_bars", on)
        song = tmp_path / "Song---aaaaaaaaaaa.mp4"
        song.touch()
        pc = PlaybackController(
            test_prefs,
            EventSystem(),
            lambda x, remove_youtube_id=True: "Test Song",
            mock_mpv,
            stored_crop=lambda path: stored if path == str(song) else None,
            forget_crop=(forgotten.append if forgotten is not None else lambda _path: None),
        )
        assert pc.play_file(str(song), "TestUser", 0, 0.4, "karaoke").success is True
        return mock_mpv.play.call_args[1]["video_crop"]

    def test_off_by_default_even_with_a_stored_letterbox(self, test_prefs, mock_mpv, tmp_path):
        crop = self.played_crop(test_prefs, mock_mpv, tmp_path, self.LETTERBOX, on=False)
        assert crop is None

    def test_on_gives_the_crop_for_a_letterbox(self, test_prefs, mock_mpv, tmp_path):
        crop = self.played_crop(test_prefs, mock_mpv, tmp_path, self.LETTERBOX)
        assert crop == "632x274+8+102"

    @pytest.mark.parametrize(
        "stored", ["", None, PILLARBOX], ids=["undecided", "unscanned", "pillar"]
    )
    def test_on_gives_none_without_a_gain(self, test_prefs, mock_mpv, tmp_path, stored):
        assert self.played_crop(test_prefs, mock_mpv, tmp_path, stored) is None

    def test_a_4_3_window_gives_none_for_the_letterbox(self, test_prefs, mock_mpv, tmp_path):
        mock_mpv.osd_size = (1440, 1080)
        assert self.played_crop(test_prefs, mock_mpv, tmp_path, self.LETTERBOX) is None

    def test_no_crop_to_apply_needs_no_probe(self, test_prefs, mock_mpv, tmp_path, probe):
        self.played_crop(test_prefs, mock_mpv, tmp_path, self.PILLARBOX)
        probe.assert_not_called()

    @pytest.mark.parametrize("size", [(1920, 1080, 205.0), None], ids=["resized", "no-video"])
    def test_a_file_changed_since_measuring_plays_uncropped_and_is_forgotten(
        self, test_prefs, mock_mpv, tmp_path, probe, size
    ):
        probe.return_value = size
        forgotten = []
        crop = self.played_crop(test_prefs, mock_mpv, tmp_path, self.LETTERBOX, forgotten=forgotten)
        assert crop is None
        assert forgotten == [str(tmp_path / "Song---aaaaaaaaaaa.mp4")]

    def test_an_unreadable_file_plays_uncropped_and_keeps_its_row(
        self, test_prefs, mock_mpv, tmp_path, probe
    ):
        probe.side_effect = bar_detect.BarDetectError("ffprobe exited 1")
        forgotten = []
        crop = self.played_crop(test_prefs, mock_mpv, tmp_path, self.LETTERBOX, forgotten=forgotten)
        assert crop is None
        assert forgotten == []

    def test_the_default_stored_crop_keeps_old_constructors_working(self, test_prefs, mock_mpv):
        test_prefs.set("auto_crop_bars", True)
        pc = PlaybackController(test_prefs, EventSystem(), lambda x, y=True: x, mock_mpv)
        assert pc._video_crop("/songs/a.mp4") is None
