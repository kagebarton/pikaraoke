"""Tests for the countdown the TV shows before each song, and how the run loop uses it."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import pikaraoke.karaoke as karaoke_module
from pikaraoke.lib.playback_controller import PlaybackResult
from pikaraoke.lib.tv.reels import REVEAL_COUNTDOWN_S
from pikaraoke.lib.tv.screens import compute_layers
from pikaraoke.lib.tv.state import OverlayState, ScreenMode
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


class TestHiddenPickCountdown:
    """A hidden random pick counts down for its reveal, whatever song_countdown is; nothing else does."""

    @staticmethod
    def enqueue_pick(mock_karaoke):
        mock_karaoke.queue_manager.enqueue(ANN, "Ann", random_pick=True)
        mock_karaoke.queue_manager.start_random()

    @pytest.mark.parametrize("hide", ["song", "song_and_singer"])
    def test_it_is_the_reveal_and_the_song_waits_that_long(self, mock_karaoke, clock, hide):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.preferences.set("random_hide", hide)
        self.enqueue_pick(mock_karaoke)
        lengths = []
        clock.on_sleep = lambda elapsed: lengths.append(
            timeline_of(mock_karaoke).snapshot().countdown_s
        )

        assert mock_karaoke._count_down() is True

        assert set(lengths) == {REVEAL_COUNTDOWN_S}
        assert REVEAL_COUNTDOWN_S <= clock.now - clock.start < REVEAL_COUNTDOWN_S + 0.5

    def test_with_nothing_hidden_it_is_song_countdown(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        self.enqueue_pick(mock_karaoke)

        assert mock_karaoke._count_down() is True

        assert 3 <= clock.now - clock.start < 3.5

    def test_hiding_the_pick_mid_countdown_starts_the_reveal_over(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 5)
        self.enqueue_pick(mock_karaoke)
        clock.once_at(2, lambda: mock_karaoke.preferences.set("random_hide", "song_and_singer"))

        assert mock_karaoke._count_down() is True

        assert 2 + REVEAL_COUNTDOWN_S <= clock.now - clock.start < 2.5 + REVEAL_COUNTDOWN_S

    def test_hiding_the_singer_mid_reveal_starts_the_reveal_over(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("random_hide", "song")
        self.enqueue_pick(mock_karaoke)
        clock.once_at(2, lambda: mock_karaoke.preferences.set("random_hide", "song_and_singer"))

        assert mock_karaoke._count_down() is True

        assert 2 + REVEAL_COUNTDOWN_S <= clock.now - clock.start < 2.5 + REVEAL_COUNTDOWN_S

    def test_showing_the_pick_mid_reveal_counts_down_song_countdown(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.preferences.set("random_hide", "song")
        self.enqueue_pick(mock_karaoke)
        clock.once_at(2, lambda: mock_karaoke.preferences.set("random_hide", "show"))

        assert mock_karaoke._count_down() is True

        assert 5 <= clock.now - clock.start < 5.5

    def test_a_song_added_by_hand_is_song_countdown_in_every_mode(self, mock_karaoke, clock):
        mock_karaoke.preferences.set("song_countdown", 3)
        mock_karaoke.preferences.set("random_hide", "song_and_singer")
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")

        assert mock_karaoke._count_down() is True

        assert 3 <= clock.now - clock.start < 3.5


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
    def slept(self, monkeypatch):
        """The run loop's own sleeps, which take no time here; ``on_sleep`` runs inside each."""
        taken = SimpleNamespace(seconds=[], on_sleep=lambda: None)

        def sleep(seconds):
            taken.seconds.append(seconds)
            taken.on_sleep()

        monkeypatch.setattr(karaoke_module, "time", SimpleNamespace(sleep=sleep))
        return taken

    @pytest.fixture
    def play_file(self, mock_karaoke, slept):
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


class TestRunLoopStart:
    """The screen goes black for 0.4 s, then the song is taken from the queue and played."""

    @pytest.fixture
    def loop(self, mock_karaoke, monkeypatch):
        """A run loop with a zero countdown that stops once ``play_file`` or a sleep ends it."""
        mock_karaoke.url = "http://test"
        mock_karaoke.handle_run_loop = lambda: None
        mock_karaoke.preferences.set("song_countdown", 0)
        loop = SimpleNamespace(
            order=[], seen_in_sleep=None, on_sleep=lambda: None, result=PlaybackResult(success=True)
        )

        def sleep(seconds):
            loop.order.append(("sleep", seconds))
            loop.seen_in_sleep = (
                timeline_of(mock_karaoke).snapshot().starting,
                mock_karaoke.queue_manager.upcoming(1),
            )
            loop.on_sleep()

        def play_and_stop(*args):
            loop.order.append(("play_file", args[0]))
            mock_karaoke.running = False
            return loop.result

        monkeypatch.setattr(karaoke_module, "time", SimpleNamespace(sleep=sleep))
        mock_karaoke.playback_controller.play_file = MagicMock(side_effect=play_and_stop)
        loop.play_file = mock_karaoke.playback_controller.play_file
        return loop

    def test_the_screen_is_black_for_0_4_seconds_before_the_song_leaves_the_queue(
        self, mock_karaoke, loop
    ):
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")

        mock_karaoke.run()

        starting, queue = loop.seen_in_sleep
        assert starting is True and [item["file"] for item in queue] == [ANN]
        assert loop.order == [("sleep", 0.4), ("play_file", ANN)]

    def test_nothing_plays_and_the_screen_comes_back_when_the_queue_empties_during_the_fade(
        self, mock_karaoke, loop
    ):
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")

        def empty_the_queue():
            mock_karaoke.queue_manager.queue_edit(ANN, "delete")
            mock_karaoke.running = False

        loop.on_sleep = empty_the_queue

        mock_karaoke.run()

        loop.play_file.assert_not_called()
        assert timeline_of(mock_karaoke).snapshot().starting is False

    def test_a_song_re_rolled_during_the_fade_is_counted_down_before_it_plays(
        self, mock_karaoke, loop
    ):
        """Played at once, the screen would have shown one song and played another."""
        qm = mock_karaoke.queue_manager
        qm.enqueue(ANN, "Ann", random_pick=True)
        qm.start_random()

        def swap_once():
            loop.on_sleep = lambda: None
            qm.queue[0]["file"] = BOB  # what a re-roll does to the item

        loop.on_sleep = swap_once

        mock_karaoke.run()

        assert loop.order == [("sleep", 0.4), ("sleep", 0.4), ("play_file", BOB)]

    def test_the_screen_comes_back_when_the_song_fails_to_play(self, mock_karaoke, loop):
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        loop.result = PlaybackResult(success=False, error="Song file not found")

        mock_karaoke.run()

        assert timeline_of(mock_karaoke).snapshot().starting is False

    @pytest.mark.parametrize("behind", [[], [(BOB, "Bob")]], ids=["last song", "song behind"])
    def test_a_frame_between_the_pop_and_the_play_shows_black_and_the_corners(
        self, mock_karaoke, loop, behind
    ):
        """Before the black layer this frame showed the next song's Up next, or the empty screen."""
        mock_karaoke.queue_manager.enqueue(ANN, "Ann")
        for file, user in behind:
            mock_karaoke.queue_manager.enqueue(file, user)
        frames = []
        stop_after_play = loop.play_file.side_effect

        def frame_then_play(*args):
            # The song has left the queue; the player has not yet marked anything as playing.
            state = OverlayState(
                mode=ScreenMode.IDLE,
                screen_h=1080,
                hide_url=False,
                hide_now_playing=False,
                hide_clock=False,
                server_url="http://test",
                song_countdown=0,
                queue=mock_karaoke._build_queue_view(),
                timeline=timeline_of(mock_karaoke).snapshot(),
            )
            frames.append({layer.key for layer in compute_layers(state).layers})
            return stop_after_play(*args)

        loop.play_file.side_effect = frame_then_play

        mock_karaoke.run()

        assert frames == [{"black", "corner:clock", "corner:address"}]
