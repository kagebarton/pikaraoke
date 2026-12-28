"""The CTC slice align of the cue-align first look (scripts/ctc_cue/first_look.py)."""

import pytest
import torch

from scripts.ctc_cue import first_look

DICTIONARY = {c: i for i, c in enumerate("-abcdefghijklmnopqrstuvwxyz'")}


def _emission(frames: int, letters: dict[int, str]) -> torch.Tensor:
    """Log-probabilities of a song that is blank except for ``letters``, by frame."""
    out = torch.full((frames, len(DICTIONARY)), -20.0)
    out[:, first_look.BLANK] = -0.001
    for frame, letter in letters.items():
        out[frame, first_look.BLANK] = -20.0
        out[frame, DICTIONARY[letter]] = -0.001
    return out


def _align(letters: dict[int, str], text: str, t0: float = 0.0, t1: float = 4.0):
    return first_look.ctc_slice_align(_emission(200, letters), DICTIONARY, t0, t1, text)


def _spans(words: list[dict]) -> list[tuple[float, float]]:
    return [(round(w["start"], 2), round(w["end"], 2)) for w in words]


class TestShortWords:
    def test_a_one_frame_word_is_shown_a_tenth_of_a_second(self):
        words = _align({60: "a", 100: "i"}, "a I", t0=1.0)

        assert [w["word"] for w in words] == ["a", "I"]
        assert _spans(words) == [(1.2, 1.3), (2.0, 2.1)]
        assert all(w["score"] == pytest.approx(1.0, abs=0.01) for w in words)

    def test_it_stops_where_the_next_word_starts_if_that_is_sooner(self):
        assert _spans(_align({10: "a", 13: "b"}, "a b"))[0] == (0.2, 0.26)

    def test_a_longer_word_keeps_the_aligners_own_end(self):
        assert _spans(_align({10: "a", 30: "b"}, "ab")) == [(0.2, 0.62)]


class TestWordsTheModelCannotRead:
    def test_a_word_with_nothing_left_is_missing_from_the_answer(self):
        words = _align({10: "a", 40: "b"}, "a 1999 b")

        assert [w["word"] for w in words] == ["a", "b"]

    def test_accents_and_curly_apostrophes_are_folded_and_the_word_kept_as_written(self):
        assert first_look.model_form("(Caf\u00e9\u2019s,") == "cafe's"

    def test_a_window_with_too_few_frames_for_its_letters_answers_none(self):
        # "aa" needs a blank between its letters: three frames.
        assert _align({}, "aa", t1=0.04) is None
        assert _align({}, "ab", t1=0.04) is not None
