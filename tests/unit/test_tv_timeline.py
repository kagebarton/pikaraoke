"""Tests for the TV timeline: the countdown before a song and the song's play clock."""

from pikaraoke.lib.tv.timeline import TimelineSnapshot, TvTimeline, mmss, song_key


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


class TestPlayClock:
    def test_nothing_has_started_before_a_song_does(self):
        snap = TvTimeline(FakeClock()).snapshot()
        assert (snap.started, snap.play_s) == (False, 0.0)

    def test_the_clock_counts_from_the_start(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()

        clock.now += 12.5

        snap = timeline.snapshot()
        assert (snap.started, snap.play_s) == (True, 12.5)

    def test_a_pause_is_not_counted(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        clock.now += 10
        timeline.paused()
        clock.now += 300

        assert timeline.snapshot().play_s == 10

        timeline.resumed()
        clock.now += 5

        assert timeline.snapshot().play_s == 15

    def test_pausing_twice_or_resuming_twice_changes_nothing(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        clock.now += 10
        timeline.paused()
        clock.now += 5
        timeline.paused()
        clock.now += 5
        timeline.resumed()
        clock.now += 2
        timeline.resumed()
        clock.now += 3

        assert timeline.snapshot().play_s == 15

    def test_resuming_before_the_song_has_started_starts_no_clock(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)

        timeline.resumed()
        clock.now += 10

        assert timeline.snapshot().play_s == 0

    def test_a_restart_starts_the_clock_over_and_unpauses_it(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        clock.now += 40
        timeline.paused()

        timeline.restarted()
        clock.now += 4

        assert timeline.snapshot().play_s == 4

    def test_a_new_song_starts_the_clock_over(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        clock.now += 40

        timeline.song_started()
        clock.now += 1

        assert timeline.snapshot().play_s == 1

    def test_clearing_the_song_stops_and_zeroes_the_clock(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        clock.now += 40

        timeline.song_cleared()
        clock.now += 10

        snap = timeline.snapshot()
        assert (snap.started, snap.play_s) == (False, 0.0)

    def test_the_countdown_and_the_play_clock_do_not_disturb_each_other(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        timeline.start_countdown("a:Ann", 8)
        clock.now += 3

        snap = timeline.snapshot()
        assert (snap.countdown_key, snap.countdown_left, snap.play_s) == ("a:Ann", 5, 3)

        timeline.clear_countdown()

        assert timeline.snapshot().play_s == 3


def test_mmss_writes_minutes_and_two_digit_seconds():
    assert [mmss(s) for s in (0, 5, 59, 60, 125, 3599)] == [
        "0:00",
        "0:05",
        "0:59",
        "1:00",
        "2:05",
        "59:59",
    ]
