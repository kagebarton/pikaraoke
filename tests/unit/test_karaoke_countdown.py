"""Tests for the countdown the TV shows before each song, and how the run loop uses it."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import pikaraoke.karaoke as karaoke_module
from pikaraoke.lib.playback_controller import PlaybackResult
from pikaraoke.lib.tv.timeline import TvTimeline, song_key

ANN = "/songs/Artist - One---dQw4w9WgXcQ.mp4"
BOB = "/songs/Artist - Two---oHg5SJYRHA0.mp4"


class FakeClock:
    """The timeline's clock and the countdown's sleep in one: sleeping moves time on."""

    def __init__(self) -> None:
        self.now = 100.0
        self.start = self.now
        self.on_sleep = lambda elapsed: None

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.on_sleep(self.now - self.start)

    def once_at(self, seconds: float, action) -> None:
        """Run ``action`` in the first sleep that ends ``seconds`` or more into the countdown."""
        done = []

        def maybe(elapsed: float) -> None:
            if elapsed >= seconds and not done:
                done.append(None)
                action()

        self.on_sleep = maybe


@pytest.fixture
def clock(mock_karaoke, monkeypatch):
    """Put the countdown on a fake clock; the run loop's own sleeps stay real (and unused)."""
    clock = FakeClock()
    mock_karaoke.playback_controller.timeline = TvTimeline(clock)
    monkeypatch.setattr(karaoke_module, "time", SimpleNamespace(sleep=clock.sleep))
    return clock


def timeline_of(mock_karaoke) -> TvTimeline:
    return mock_karaoke.playback_controller.timeline


class TestCountDown:
    def test_it_waits_song_countdown_seconds_then_lets_the_song_start(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")

        assert mock_karaoke._count_down() is True

        assert 3 <= clock.now - clock.start < 3.5

    def test_it_publishes_the_song_it_counts_down_for(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        seen = []
        clock.on_sleep = lambda elapsed: seen.append(timeline_of(mock_karaoke).snapshot())

        mock_karaoke._count_down()

        assert {snap.countdown_key for snap in seen} == {song_key({"file": ANN, "user": "Ann"})}
        assert {snap.countdown_s for snap in seen} == {3}

    def test_a_countdown_of_zero_lets_the_song_start_at_once(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 0)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")

        assert mock_karaoke._count_down() is True

        assert clock.now == clock.start

    def test_a_saved_value_above_99_counts_as_99(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 500)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        lengths = []

        def look_then_stop():
            lengths.append(timeline_of(mock_karaoke).snapshot().countdown_s)
            mock_karaoke.running = False

        clock.once_at(0, look_then_stop)
        mock_karaoke._count_down()

        assert lengths == [99]

    def test_it_starts_over_when_the_next_song_is_paused(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        mock_karaoke.queue_manager.enqueue(BOB, "Bob")
        keys = []
        clock.once_at(2, lambda: mock_karaoke.queue_manager.toggle_pause_song(ANN))
        watch_the_key = clock.on_sleep

        def record_the_key(elapsed):
            keys.append(timeline_of(mock_karaoke).snapshot().countdown_key)
            watch_the_key(elapsed)

        clock.on_sleep = record_the_key

        assert mock_karaoke._count_down() is True

        assert keys[0] == song_key({"file": ANN, "user": "Ann"})
        assert keys[-1] == song_key({"file": BOB, "user": "Bob"})
        assert 5 <= clock.now - clock.start < 5.5  # two seconds of Ann's, then Bob's three

    def test_it_keeps_counting_when_a_song_behind_the_next_one_changes(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        clock.once_at(1, lambda: mock_karaoke.queue_manager.enqueue(BOB, "Bob"))

        assert mock_karaoke._count_down() is True

        assert 3 <= clock.now - clock.start < 3.5

    def test_it_stops_and_clears_when_the_queue_empties(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        clock.once_at(1, lambda: mock_karaoke.queue_manager.queue_edit(ANN, "delete"))

        assert mock_karaoke._count_down() is False

        assert timeline_of(mock_karaoke).snapshot().countdown_key is None

    def test_it_stops_and_clears_when_every_song_is_paused(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        clock.once_at(1, lambda: mock_karaoke.queue_manager.toggle_pause_song(ANN))

        assert mock_karaoke._count_down() is False

        assert timeline_of(mock_karaoke).snapshot().countdown_key is None

    def test_it_stops_and_clears_when_the_app_stops(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        clock.once_at(1, lambda: setattr(mock_karaoke, "running", False))

        assert mock_karaoke._count_down() is False

        assert timeline_of(mock_karaoke).snapshot().countdown_key is None


class TestRunLoopCountdown:
    @pytest.fixture
    def play_file(self, mock_karaoke):
        """A run loop that plays one song and stops, with the countdown set to zero."""
        mock_karaoke.url = "http://test"
        mock_karaoke.handle_run_loop = lambda: None
        mock_karaoke.preferences.set("song_countdown", 0)

        def play_and_stop(*args) -> PlaybackResult:
            mock_karaoke.running = False
            return PlaybackResult(success=True)

        mock_karaoke.playback_controller.play_file = MagicMock(side_effect=play_and_stop)
        return mock_karaoke.playback_controller.play_file

    def test_the_countdown_is_cleared_once_the_song_has_started(self, mock_karaoke, play_file):
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")

        mock_karaoke.run()

        play_file.assert_called_once()
        assert timeline_of(mock_karaoke).snapshot().countdown_key is None

    def test_the_countdown_stays_up_while_the_song_loads(self, mock_karaoke, play_file):
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        during_load = []
        original = play_file.side_effect

        def look_then_play(*args):
            during_load.append(timeline_of(mock_karaoke).snapshot().countdown_key)
            return original(*args)

        play_file.side_effect = look_then_play

        mock_karaoke.run()

        assert during_load == [song_key({"file": ANN, "user": "Ann"})]
