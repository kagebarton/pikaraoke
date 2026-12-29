"""Tests for pikaraoke.lib.held_note_onsets."""

import numpy as np
import pytest

from pikaraoke.lib.held_note_onsets import heard_first_words, sung_start

SR = 16000


def _tones(*changes: tuple[float, float], total_s: float = 8.0) -> np.ndarray:
    """A tone that changes to each ``(time, hz)``'s pitch at its time; 220 Hz before."""
    t = np.arange(int(total_s * SR)) / SR
    hz = np.full(len(t), 220.0)
    for at, new_hz in changes:
        hz[t >= at] = new_hz
    return (0.3 * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def _sung(start: float, word2: float, heard: float | None, *, may_guess: bool = True):
    return sung_start(TestSungStart.SAMPLES, SR, start, word2, heard, may_guess=may_guess)


def _lines(*lines: list[tuple[str, float]]) -> list[dict]:
    return [{"words": [{"word": w, "start": s} for w, s in line]} for line in lines]


def _heard(*words: tuple[str, float]) -> list[dict]:
    return [{"word": w, "start": s} for w, s in words]


class TestSungStart:
    # A line claimed at 3.0 s with word 2 at 4.5; the voice changes at 4.1.
    SAMPLES = _tones((4.1, 900.0))

    def test_a_heard_time_near_word_2_is_taken(self):
        assert _sung(3.0, 4.5, 3.75, may_guess=False) == (3.75, "heard")

    @pytest.mark.parametrize("heard", [None, 3.65, 2.76])
    def test_no_heard_time_in_reach_guesses_short_of_the_change_of_sound(self, heard):
        at, by = _sung(3.0, 4.5, heard)

        assert by == "sound"
        assert at == pytest.approx(4.1 - 0.25, abs=0.05)

    def test_a_line_that_may_not_be_guessed_is_left(self):
        assert _sung(3.0, 4.5, None, may_guess=False) is None

    @pytest.mark.parametrize("heard, moved", [(2.74, False), (2.76, True)])
    def test_a_word_heard_well_before_the_line_is_not_guessed(self, heard, moved):
        assert (_sung(3.0, 4.5, heard) is not None) == moved

    @pytest.mark.parametrize("start, moved", [(3.04, True), (3.16, False)])
    def test_only_a_gross_guess_is_kept(self, start, moved):
        # The change at 4.1 is 1.06 s past the first start and 0.94 past the second.
        assert (_sung(start, 4.5, None) is not None) == moved

    def test_of_two_changes_the_one_usual_for_a_first_word_wins(self):
        samples = _tones((3.55, 500.0), (4.1, 900.0))

        at, _ = sung_start(samples, SR, 3.0, 4.5, None, may_guess=True)

        assert at == pytest.approx(3.85, abs=0.05)

    @pytest.mark.parametrize("word2, moved", [(3.79, False), (3.81, True)])
    def test_word_2_must_leave_room(self, word2, moved):
        assert (_sung(3.0, word2, 3.6) is not None) == moved

    @pytest.mark.parametrize("heard, moved", [(3.49, False), (3.51, True)])
    def test_a_move_too_short_to_matter_is_not_made(self, heard, moved):
        assert (_sung(3.0, 4.2, heard) is not None) == moved

    @pytest.mark.parametrize("heard, moved", [(4.39, True), (4.41, False), (4.7, False)])
    def test_a_first_word_cannot_land_on_word_2(self, heard, moved):
        assert (_sung(3.0, 4.5, heard) is not None) == moved

    def test_a_stem_that_ends_before_the_line_moves_nothing(self):
        assert _sung(20.0, 21.5, None) is None


class TestHeardFirstWords:
    def test_each_line_gets_its_first_words_heard_time(self):
        lines = _lines([("Hello", 1.0), ("there,", 1.5)], [("Friend!", 3.0)])
        heard = _heard(("hello", 1.2), ("there", 1.6), ("friend", 3.4))

        assert heard_first_words(lines, heard) == {0: 1.2, 1: 3.4}

    def test_a_repeated_word_takes_the_copy_that_fits_its_neighbours(self):
        # The first line ends on the word the second starts with, and the copy nearer
        # the second's claimed start is the first line's.
        lines = _lines([("my", 1.0), ("love", 1.5)], [("love", 3.0), ("me", 4.5)])
        heard = _heard(("my", 1.0), ("love", 2.6), ("love", 4.0), ("me", 4.5))

        assert heard_first_words(lines, heard) == {0: 1.0, 1: 4.0}

    def test_a_word_not_heard_is_absent(self):
        lines = _lines([("one", 1.0)], [], [("two", 3.0)])

        assert heard_first_words(lines, _heard(("two", 3.1), ("...", 1.0))) == {2: 3.1}

    def test_a_copy_far_from_the_line_is_another_word(self):
        assert heard_first_words(_lines([("go", 1.0)]), _heard(("go", 8.5))) == {}

    def test_nothing_heard(self):
        assert heard_first_words(_lines([("go", 1.0)]), []) == {}
