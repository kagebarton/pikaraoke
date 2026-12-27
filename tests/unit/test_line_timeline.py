"""Tests for the line timeline: which lines and words Song Info shows as guessed."""

from __future__ import annotations

import pytest

from pikaraoke.lib.line_timeline import GUESSED, REALIGNED, TIMED, line_timeline


def words(*specs: str | tuple[str, float]) -> list[dict]:
    """Aligner words, 0.5 s each; ``(word, 0.0)`` for one left with no duration."""
    out, at = [], 0.0
    for spec in specs:
        text, length = (spec, 0.5) if isinstance(spec, str) else spec
        out.append({"word": text, "start": at, "end": at + length})
        at += length
    return out


def bundle(
    *lines: str,
    method: str = "cue_align",
    repace: dict | None = None,
    sections: dict[int, list[dict]] | None = None,
    realigns: list[tuple[int, list[dict] | None]] = (),
    align: list[str] | None = None,
    n_words: dict[int, int] | None = None,
    **extra,
) -> dict:
    """Line ``i`` runs from 10 * i to 10 * i + 3 s with a word per token."""
    align = list(lines) if align is None else align
    counts = {i: len(line.split()) for i, line in enumerate(align)} | (n_words or {})
    return {
        "pipeline_decisions": {"method_used": method},
        "lyrics": {"lines": list(lines), "align_lines": align},
        "joint_stats": {"repace": {"guessed_word_line_ids": [], **(repace or {})}},
        "cue_inputs": {
            "sections": [{"line_id": i, "words": w} for i, w in (sections or {}).items()],
            "realigns": [{"line_id": i, "words": w} for i, w in realigns],
        },
        "output_line_timings": [
            {"line_id": i, "start": 10.0 * i, "end": 10.0 * i + 3, "n_words": counts[i]}
            for i in range(len(lines))
        ],
        **extra,
    }


def kinds(made: dict) -> list[str]:
    return [line.kind for line in line_timeline(made)]


def amber(made: dict, line: int = 0) -> list[str]:
    """The words of line ``line`` marked as guessed."""
    return [word.text for word in line_timeline(made)[line].words if word.guessed]


class TestCueLines:
    def test_a_repaced_line_is_guessed_whole(self):
        made = bundle("zim zam", "flub blip", repace={"repaced_line_ids": [1]})

        assert kinds(made) == [TIMED, GUESSED]
        assert amber(made, 1) == ["flub", "blip"]

    def test_the_words_with_no_timing_are_the_guessed_ones(self):
        """One the aligner left with no duration, in a line with a word for every token."""
        made = bundle(
            "zim zam zop",
            repace={"guessed_word_line_ids": [0]},
            sections={0: words("zim", ("zam", 0.0), "zop")},
        )

        assert kinds(made) == [GUESSED]
        assert amber(made) == ["zam"]

    def test_a_word_the_aligner_dropped_is_guessed(self):
        made = bundle(
            "zim zam zop",
            repace={"guessed_word_line_ids": [0]},
            sections={0: words("zim", "zop")},
        )

        assert amber(made) == ["zam"]

    def test_a_realigned_line_takes_the_words_of_its_last_realign(self):
        made = bundle(
            "zim zam zop",
            repace={"guessed_word_line_ids": [0], "realigned_line_ids": [0]},
            sections={0: words("zop")},
            realigns=[(0, words("zam", "zop")), (0, words("zim", "zam"))],
        )

        assert amber(made) == ["zop"]

    def test_a_line_kept_where_heard_takes_the_words_of_its_first_realign(self):
        made = bundle(
            "zim zam zop",
            repace={
                "guessed_word_line_ids": [0],
                "realigned_line_ids": [0],
                "heard_aimed_kept_line_ids": [0],
            },
            realigns=[(0, words("zam", "zop")), (0, words("zim", "zam"))],
        )

        assert amber(made) == ["zim"]

    def test_a_realigned_line_with_every_word_timed_is_realigned(self):
        made = bundle("zim zam", "flub", repace={"realigned_line_ids": [0]})

        assert kinds(made) == [REALIGNED, TIMED]
        assert amber(made) == []

    def test_an_added_backing_line_is_marked_like_any_other(self):
        made = bundle(
            "zim zam",
            "(zam)",
            align=["zim zam", "zam"],
            repace={"repaced_line_ids": [1]},
        )
        made["joint_stats"]["backing"] = {"old_line_ids": [0, None]}

        assert kinds(made) == [TIMED, GUESSED]
        assert amber(made, 1) == ["(zam)"]

    def test_lone_punctuation_takes_no_token(self):
        made = bundle(
            "zim - zam zop",
            repace={"guessed_word_line_ids": [0]},
            sections={0: words("zim", ("zam", 0.0), "zop")},
            n_words={0: 3},
        )

        assert amber(made) == ["zam"]

    def test_parentheses_are_shown_on_the_guessed_word(self):
        made = bundle(
            "zim (zam)",
            align=["zim zam"],
            repace={"guessed_word_line_ids": [0]},
            sections={0: words("zim", ("zam", 0.0))},
        )

        assert amber(made) == ["(zam)"]

    @pytest.mark.parametrize(
        "line, aligned, sections",
        [
            ("zim zam", "zim zam", words("zim", "zam")),  # no slot empty
            ("zim zam", "zim zam", words(("zim", 0.0), ("zam", 0.0))),  # every slot empty
            ("zim zam", "zim zam", []),  # no words on record
            ("zim-zam", "zim zam", words("zim", ("zam", 0.0))),  # the lines don't pair
        ],
    )
    def test_a_line_whose_guessed_words_cant_be_told_is_guessed_with_none_marked(
        self, line, aligned, sections
    ):
        made = bundle(
            line,
            align=[aligned],
            repace={"guessed_word_line_ids": [0]},
            sections={0: sections},
        )

        assert kinds(made) == [GUESSED]
        assert amber(made) == []

    def test_an_old_version_lists_the_lines_that_lost_words(self):
        """No record of guessed words: the lines short of their tokens, none of them marked."""
        made = bundle("zim zam zop", "flub blip", n_words={0: 2})
        del made["joint_stats"]["repace"]["guessed_word_line_ids"]
        del made["cue_inputs"]

        assert kinds(made) == [GUESSED, TIMED]
        assert amber(made) == []


class TestOtherRoutes:
    def test_a_joint_line_with_no_words_is_guessed_whole(self):
        made = bundle("zim zam", "flub", method="joint", n_words={1: 0})

        assert kinds(made) == [TIMED, GUESSED]
        assert amber(made, 1) == ["flub"]

    def test_a_chinese_line_the_model_is_unsure_of_is_guessed_whole(self):
        made = bundle("月亮 太阳", "星星", method="ctc", ctc={"long_sweeps": [{"line": 0}]})

        assert kinds(made) == [GUESSED, TIMED]
        assert amber(made) == ["月亮", "太阳"]


class TestLines:
    def test_lines_are_in_time_order_with_their_times(self):
        made = bundle("zim", "zam")
        made["output_line_timings"].reverse()

        assert [(line.start, line.end) for line in line_timeline(made)] == [(0, 3), (10, 13)]

    def test_a_line_that_is_never_on_screen_is_not_listed(self):
        made = bundle("zim", "zam", method="ctc")
        made["output_line_timings"][1].update(start=None, end=None, n_words=0)

        assert [line.words[0].text for line in line_timeline(made)] == ["zim"]

    def test_a_bundle_without_line_timings_has_no_lines(self):
        made = bundle("zim")
        del made["output_line_timings"]

        assert line_timeline(made) == []
