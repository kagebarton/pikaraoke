"""Tests for the TV timeline: the countdown, the song's play clock and the settings row."""

import pytest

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


class TestSettingsRow:
    def row(self, timeline):
        snap = timeline.snapshot()
        return snap.row_progress, snap.row_changed

    def changed(self, which="key"):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        timeline.setting_changed(which)
        return clock, timeline

    def test_there_is_no_row_until_something_changes(self):
        timeline = TvTimeline(FakeClock())
        timeline.song_started()
        assert self.row(timeline) == (0.0, None)

    def test_it_grows_over_400_ms_in_eight_steps(self):
        clock, timeline = self.changed()
        seen = []
        for _ in range(9):
            seen.append(self.row(timeline)[0])
            clock.now += 0.05
        assert seen == [0.0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0]

    def test_it_names_the_setting_that_changed(self):
        _, timeline = self.changed("vocals")
        assert self.row(timeline)[1] == "vocals"

    def test_it_holds_four_seconds_from_the_change_then_shrinks_over_400_ms_and_goes(self):
        clock, timeline = self.changed()
        clock.now += 4.0
        assert self.row(timeline) == (1.0, "key")
        clock.now += 0.2
        assert self.row(timeline) == (0.5, "key")
        clock.now += 0.15
        assert self.row(timeline) == (0.125, "key")
        clock.now += 0.06
        assert self.row(timeline) == (0.0, None)

    def test_a_second_change_holds_it_four_seconds_from_that_change(self):
        clock, timeline = self.changed("key")
        clock.now += 3.0
        timeline.setting_changed("vocals")
        clock.now += 3.9  # 6.9 s after the first change, past its 4.4 s
        assert self.row(timeline) == (1.0, "vocals")
        clock.now += 0.3  # 4.2 s after the second: halfway down
        assert self.row(timeline) == (0.5, "vocals")

    def test_a_change_during_the_growth_goes_on_from_where_it_is(self):
        clock, timeline = self.changed()
        clock.now += 0.2
        timeline.setting_changed("key")
        assert self.row(timeline)[0] == 0.5
        clock.now += 0.2
        assert self.row(timeline)[0] == 1.0

    def test_a_change_during_the_shrink_grows_back_from_where_it_was(self):
        clock, timeline = self.changed()
        clock.now += 4.2  # halfway down
        timeline.setting_changed("vocals")
        assert self.row(timeline) == (0.5, "vocals")
        clock.now += 0.1
        assert self.row(timeline) == (0.75, "vocals")
        clock.now += 0.2
        assert self.row(timeline)[0] == 1.0
        clock.now += 3.6  # 3.9 s after the change: the new four seconds, not the old
        assert self.row(timeline)[0] == 1.0

    def test_a_change_after_the_row_has_gone_starts_a_new_row_from_nothing(self):
        clock, timeline = self.changed()
        clock.now += 10
        timeline.setting_changed("key")
        assert self.row(timeline) == (0.0, "key")

    def test_a_new_song_and_a_cleared_song_have_no_row(self):
        clock, timeline = self.changed()
        timeline.song_started()
        assert self.row(timeline) == (0.0, None)
        timeline.setting_changed("key")
        timeline.song_cleared()
        assert self.row(timeline) == (0.0, None)

    def test_the_row_is_in_the_snapshot_with_or_without_a_countdown(self):
        clock, timeline = self.changed()
        timeline.start_countdown("a:Ann", 8)
        clock.now += 0.2
        snap = timeline.snapshot()
        assert (snap.row_progress, snap.row_changed, snap.countdown_key) == (0.5, "key", "a:Ann")


def test_mmss_writes_minutes_and_two_digit_seconds():
    assert [mmss(s) for s in (0, 5, 59, 60, 125, 3599)] == [
        "0:00",
        "0:05",
        "0:59",
        "1:00",
        "2:05",
        "59:59",
    ]


class TestSongSwitches:
    """The two ends of a song's fade through black: the start's and a skip's."""

    def test_nothing_is_starting_or_ending_by_default(self):
        snap = TvTimeline(FakeClock()).snapshot()
        assert (snap.starting, snap.since_start, snap.since_ending) == (False, 0.0, None)

    def test_the_song_is_starting_until_it_has_started(self):
        timeline = TvTimeline(FakeClock())

        timeline.song_starting()
        assert timeline.snapshot().starting is True

        timeline.song_started()
        assert timeline.snapshot().starting is False

    def test_since_start_counts_wall_seconds_pauses_included(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        clock.now += 2
        timeline.paused()
        clock.now += 3

        snap = timeline.snapshot()
        assert (snap.since_start, snap.play_s) == (5, 2)

    def test_a_restart_does_not_start_the_fade_in_again(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()
        clock.now += 30

        timeline.restarted()

        assert timeline.snapshot().since_start == 30

    def test_the_first_call_to_song_ending_begins_it_and_the_second_does_not(self):
        clock = FakeClock()
        timeline = TvTimeline(clock)
        timeline.song_started()

        token = timeline.song_ending(timeline.song_number())
        clock.now += 0.4
        assert timeline.song_ending(timeline.song_number()) is None

        assert token is not None and timeline.is_ending(token)
        assert timeline.snapshot().since_ending == pytest.approx(0.4)

    def test_with_no_song_loading_or_playing_nothing_is_ending(self):
        timeline = TvTimeline(FakeClock())

        assert timeline.song_ending(timeline.song_number()) is None
        assert timeline.snapshot().since_ending is None

    def test_a_skip_that_lands_after_the_song_ended_on_its_own_marks_nothing(self):
        # The skip saw the song playing, then the song ended and cleared before it marked.
        timeline = TvTimeline(FakeClock())
        timeline.song_started()
        timeline.song_cleared()

        assert timeline.song_ending(timeline.song_number()) is None
        assert timeline.snapshot().since_ending is None

    def test_a_skip_that_saw_its_song_cannot_pass_to_the_next_one_loading(self):
        # The skip read the song's number, the song ended on its own, and with no countdown the
        # next one was loading before the skip marked.
        timeline = TvTimeline(FakeClock())
        timeline.song_started()
        song = timeline.song_number()

        timeline.song_cleared()
        timeline.song_starting()

        assert timeline.song_ending(song) is None
        assert timeline.snapshot().since_ending is None
        assert timeline.song_ending(timeline.song_number()) is not None  # its own skip still runs

    def test_a_skip_token_stops_running_when_its_song_ends_and_stays_stopped(self):
        timeline = TvTimeline(FakeClock())
        timeline.song_started()
        first = timeline.song_ending(timeline.song_number())

        timeline.song_cleared()
        timeline.song_started()
        second = timeline.song_ending(timeline.song_number())

        assert not timeline.is_ending(first)  # the next song's skip is not the first one's
        assert timeline.is_ending(second)

    def test_a_skip_during_the_load_is_still_ending_once_the_song_has_started(self):
        timeline = TvTimeline(FakeClock())
        timeline.song_starting()
        timeline.song_ending(timeline.song_number())

        timeline.song_started()

        assert timeline.snapshot().since_ending is not None

    def test_clearing_the_song_clears_starting_and_ending(self):
        timeline = TvTimeline(FakeClock())
        timeline.song_starting()
        timeline.song_ending(timeline.song_number())

        timeline.song_cleared()

        snap = timeline.snapshot()
        assert (snap.starting, snap.since_ending, snap.since_start) == (False, None, 0.0)
        timeline.song_starting()
        assert (
            timeline.song_ending(timeline.song_number()) is not None
        )  # the next song can be skipped
