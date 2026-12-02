"""The slot-machine scroll: when each reel stops, how far it has gone, and what is in view."""

import pytest

from pikaraoke.lib.tv.reels import (
    REVEAL_S,
    reel_items,
    reel_position,
    reel_window,
    spins,
    stop_times,
)


class TestStops:
    def test_the_reels_stop_evenly_and_the_last_at_the_end_of_the_reveal(self):
        assert stop_times(3) == pytest.approx([REVEAL_S / 3, REVEAL_S * 2 / 3, REVEAL_S])
        assert stop_times(2) == pytest.approx([REVEAL_S / 2, REVEAL_S])

    def test_one_reel_stops_at_the_end(self):
        assert stop_times(1) == [REVEAL_S]

    def test_no_reels_have_no_stops(self):
        assert stop_times(0) == []

    def test_a_reel_passes_at_least_one_name(self):
        assert spins(0.01) == 1


class TestPosition:
    @pytest.mark.parametrize("stop_s", [REVEAL_S / 3, REVEAL_S / 2, REVEAL_S])
    def test_it_starts_at_zero_stops_on_the_count_and_stays(self, stop_s):
        assert reel_position(0, stop_s) == 0
        assert reel_position(stop_s, stop_s) == spins(stop_s)
        assert reel_position(stop_s + 3, stop_s) == spins(stop_s)

    @pytest.mark.parametrize("stop_s", [REVEAL_S / 3, REVEAL_S / 2, REVEAL_S])
    def test_it_never_goes_back_on_the_way_to_the_stop(self, stop_s):
        steps = int(stop_s / 0.05) + 2
        positions = [reel_position(n * 0.05, stop_s) for n in range(steps)]

        assert positions == sorted(positions)
        assert all(0 <= p <= spins(stop_s) for p in positions)

    def test_it_slows_down_as_it_nears_the_stop(self):
        first = reel_position(0.5, REVEAL_S) - reel_position(0.0, REVEAL_S)
        last = reel_position(REVEAL_S, REVEAL_S) - reel_position(REVEAL_S - 0.5, REVEAL_S)

        assert last < first


class TestWindow:
    def test_the_items_cycle_the_names_and_end_with_the_real_one(self):
        assert reel_items(("a", "b", "c"), "REAL", 5) == ["a", "b", "c", "a", "b", "REAL"]

    def test_a_whole_position_shows_one_item_at_its_slot(self):
        assert reel_window(["a", "b", "c"], 1.0) == [("b", 0.0)]

    def test_between_positions_two_items_share_the_slot(self):
        assert reel_window(["a", "b", "c"], 1.5) == [("b", 0.5), ("c", -0.5)]

    def test_the_last_item_has_no_neighbour_after_it(self):
        assert reel_window(["a", "b", "c"], 2.0) == [("c", 0.0)]
        assert reel_window(["a", "b", "c"], 2.5) == [("c", 0.5)]
