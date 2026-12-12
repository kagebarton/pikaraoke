"""Tests for Chinese lyric units, untimed fill, line objects and long sweeps."""

import pytest

from pikaraoke.lib.chinese_timing import (
    FALLBACK_S,
    LAST_SWEEP_MIN_S,
    LOW_CONFIDENCE_MEAN,
    bundle_units,
    fill_untimed,
    line_objects,
    long_sweeps,
    low_confidence_lines,
    parse_lines,
    split_units,
)

# Line shapes from the sixteen probe songs' sheets: spaces, brackets, Latin words, digits.
LINES = [
    "周杰倫 晴天",
    "(啊)你好, world!",
    "Don't stop 愛 2 you",
    "【副歌】",
    "...",
    "我們   的 故事",
]


class TestSplit:
    @pytest.mark.parametrize("line", LINES)
    def test_a_line_is_rebuilt_from_its_units_and_tail(self, line):
        units, tail = split_units(line)

        assert "".join(u.pre + u.text for u in units) + tail == line

    def test_units_are_han_characters_and_latin_words_with_their_apostrophes(self):
        units, tail = split_units("Don't stop 愛 2 you")

        assert [u.text for u in units] == ["Don't", "stop", "愛", "you"]
        assert [u.pre for u in units] == ["", " ", " ", " 2 "]  # a digit is untimed text
        assert tail == ""

    def test_punctuation_and_brackets_ride_with_the_unit_they_touch(self):
        units, tail = split_units("(啊)你好, world!")

        assert [(u.pre, u.text) for u in units] == [
            ("(", "啊"),
            (")", "你"),
            ("", "好"),
            (", ", "world"),
        ]
        assert tail == "!"

    def test_kana_is_not_a_unit(self):
        assert [u.text for u in split_units("愛の歌")[0]] == ["愛", "歌"]

    def test_lines_stay_in_step_and_a_line_with_no_unit_keeps_its_place(self):
        sheet = parse_lines(["  你好  ", "...", "再見"])

        assert sheet.lines == ("你好", "...", "再見")
        assert [len(units) for units in sheet.units] == [2, 0, 2]
        assert sheet.texts() == ["你", "好", "再", "見"]


class TestFill:
    def test_timed_units_are_left_alone(self):
        assert fill_untimed([(1.0, 1.5), (2.0, 2.5)]) == [(1.0, 1.5), (2.0, 2.5)]

    def test_untimed_units_spread_evenly_between_their_timed_neighbours(self):
        out = fill_untimed([(1.0, 1.1), None, None, (4.0, 4.1)])

        assert out[1] == pytest.approx((2.0, 3.0))
        assert out[2] == pytest.approx((3.0, 4.0))

    def test_a_run_after_the_last_timed_unit_takes_a_fixed_width_each(self):
        out = fill_untimed([(1.0, 1.1), None, None])

        assert out[1:] == [
            (pytest.approx(1.0 + FALLBACK_S), pytest.approx(1.0 + 2 * FALLBACK_S)),
            (pytest.approx(1.0 + 2 * FALLBACK_S), pytest.approx(1.0 + 3 * FALLBACK_S)),
        ]

    def test_a_run_before_the_first_timed_unit_ends_at_its_onset(self):
        out = fill_untimed([None, None, (2.0, 2.1)])

        assert out[0] == pytest.approx((1.5, 1.75))
        assert out[1] == pytest.approx((1.75, 2.0))

    def test_a_run_before_the_first_unit_is_clamped_to_the_start_of_the_song(self):
        out = fill_untimed([None, None, (0.1, 0.2)])

        assert out[0][0] == 0.0

    def test_a_song_with_no_timed_unit_raises(self):
        with pytest.raises(ValueError):
            fill_untimed([None, None])


class TestLineObjects:
    @staticmethod
    def build(lines, timings):
        return line_objects(parse_lines(lines), timings)

    def test_each_word_ends_where_the_next_one_starts(self):
        [obj] = self.build(["你好嗎"], [(1.0, 1.02), (1.5, 1.52), (2.25, 2.27)])

        assert [(w["start"], w["end"]) for w in obj["words"]] == [
            (1.0, 1.5),
            (1.5, 2.25),
            (2.25, 2.45),
        ]

    def test_the_last_word_ends_at_its_own_end_but_not_before_a_minimum_sweep(self):
        [long_end] = self.build(["你"], [(1.0, 3.0)])
        [spike] = self.build(["你"], [(1.0, 1.02)])

        assert long_end["words"][0]["end"] == 3.0
        assert spike["words"][0]["end"] == pytest.approx(1.0 + LAST_SWEEP_MIN_S)

    def test_starts_never_run_backwards_across_lines(self):
        first, second = self.build(["你好", "嗎"], [(5.0, 5.1), (6.0, 6.1), (4.0, 4.1)])

        assert second["words"][0]["start"] == 6.0
        assert first["end"] == 6.2  # the last word's own end (6.1) is under the minimum sweep

    def test_words_carry_the_text_around_them_and_the_line_is_unchanged(self):
        [obj] = self.build(["(啊)你好, world!"], [(1, 1.1), (2, 2.1), (3, 3.1), (4, 4.1)])

        assert [w["word"] for w in obj["words"]] == ["(啊", ")你", "好", ", world!"]
        assert obj["text"] == "(啊)你好, world!"
        assert "".join(w["word"] for w in obj["words"]) == obj["text"]

    def test_a_line_object_has_the_shape_the_snap_and_the_writer_read(self):
        [obj] = self.build(["你好"], [(1.0, 1.1), (2.0, 2.1)])

        assert obj["line_id"] == 0
        assert (obj["start"], obj["end"]) == (1.0, 2.2)
        assert obj["source"] == "ctc"
        assert obj["cjk"] is True

    def test_a_line_with_no_unit_is_kept_with_no_words(self):
        first, blank, last = self.build(["你", "...", "好"], [(1.0, 1.1), (2.0, 2.1)])

        assert blank["words"] == [] and blank["start"] is None and blank["line_id"] == 1
        assert last["line_id"] == 2

    def test_the_timings_must_be_one_per_unit(self):
        with pytest.raises(ValueError):
            self.build(["你好"], [(1.0, 1.1)])


class TestLongSweeps:
    @staticmethod
    def lines(*ends):
        words = [{"word": "字", "start": 0.0, "end": e} for e in ends]
        return [{"words": words}]

    def test_a_character_swept_past_the_limit_is_listed_with_where_it_is(self):
        assert long_sweeps(self.lines(1.0, 6.5, 1.0)) == [(0, 1, 6.5)]

    def test_the_limit_itself_is_not_a_long_sweep(self):
        assert long_sweeps(self.lines(5.0, 1.0)) == []

    def test_the_last_word_of_a_line_is_never_counted(self):
        assert long_sweeps(self.lines(1.0, 9.0)) == []

    def test_a_line_with_no_words_is_skipped(self):
        assert long_sweeps([{"words": []}]) == []


class TestLowConfidenceLines:
    SHEET = parse_lines(["你好嗎", "再見", "..."])

    def test_a_line_whose_mean_is_under_the_cutoff_is_listed(self):
        scores = [0.0, 0.003, 0.0, 0.5, 0.5]
        assert low_confidence_lines(self.SHEET, scores) == [0]

    def test_the_cutoff_itself_is_not_low(self):
        scores = [LOW_CONFIDENCE_MEAN] * 3 + [0.5, 0.5]
        assert low_confidence_lines(self.SHEET, scores) == []

    def test_only_timed_units_are_averaged(self):
        # Line 0: 0.9, None, 0.9 averages 0.9.
        scores = [0.9, None, 0.9, 0.5, None]
        assert low_confidence_lines(self.SHEET, scores) == []

    def test_a_line_with_no_timed_unit_is_listed(self):
        scores = [0.9, 0.9, 0.9, None, None]
        assert low_confidence_lines(self.SHEET, scores) == [1]

    def test_a_line_with_no_unit_is_never_listed(self):
        assert 2 not in low_confidence_lines(self.SHEET, [0.0] * 5)

    def test_a_score_count_that_differs_from_the_units_is_refused(self):
        with pytest.raises(ValueError):
            low_confidence_lines(self.SHEET, [0.0])


class TestBundleUnits:
    def test_times_keep_3_places_and_the_score_keeps_enough_for_the_cutoff(self):
        # 0.00149 at 3 places would read 0.001; kept, it stays distinct from 0.0015.
        units = bundle_units([(1.23456, 2.34567, 0.00149), None])
        assert units == [[1.235, 2.346, 0.00149], None]
