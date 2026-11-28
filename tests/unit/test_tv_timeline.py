"""Tests for the TV timeline's countdown."""

from pikaraoke.lib.tv.timeline import TimelineSnapshot, TvTimeline, song_key


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class TestCountdown:
    def test_nothing_runs_until_a_countdown_starts(self):
        assert TvTimeline(FakeClock()).snapshot() == TimelineSnapshot()

    def test_the_snapshot_counts_the_time_left_in_seconds(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)

        timeline.start_countdown("a:Ann", 8)
        clock.now += 3

        snap = timeline.snapshot()
        assert (snap.countdown_key, snap.countdown_left, snap.countdown_s) == ("a:Ann", 5, 8)

    def test_the_time_left_stops_at_zero(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.start_countdown("a:Ann", 2)

        clock.now += 30

        assert timeline.snapshot().countdown_left == 0

    def test_a_new_countdown_replaces_the_one_running(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.start_countdown("a:Ann", 8)
        clock.now += 5

        timeline.start_countdown("b:Bob", 8)

        snap = timeline.snapshot()
        assert (snap.countdown_key, snap.countdown_left) == ("b:Bob", 8)

    def test_clear_countdown_leaves_nothing_running(self):
        timeline = TvTimeline(FakeClock())
        timeline.start_countdown("a:Ann", 8)

        timeline.clear_countdown()

        assert timeline.snapshot().countdown_key is None


def test_song_key_tells_two_singers_of_one_file_apart():
    assert song_key({"file": "/s/a.mp4", "user": "Ann"}) != song_key(
        {"file": "/s/a.mp4", "user": "Bob"}
    )
