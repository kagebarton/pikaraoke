"""Unit tests for the cue-anchored windowed alignment core (pure logic)."""

from types import SimpleNamespace

import numpy as np
import pytest

from pikaraoke.lib.cue_align import (
    SOURCE,
    SOURCE_FILL,
    SOURCE_REALIGN,
    Section,
    align_song,
    fit_offset,
    repace_bad_lines,
    segment_by_gaps,
    split_section_to_lines,
)
from pikaraoke.lib.onset_snap import HOP_S
from pikaraoke.lib.srt_cues import ParenCue, ParenGroup
from pikaraoke.lib.token_align import INSTANT_WORD_DUR_S


def _words(*spans: tuple[str, float, float]) -> list[dict]:
    return [{"word": w, "start": s, "end": e} for w, s, e in spans]


def _line(lid: int, text: str, *spans: tuple[str, float, float]) -> dict:
    words = _words(*spans)
    return {
        "line_id": lid,
        "text": text,
        "words": words,
        "start": words[0]["start"] if words else None,
        "end": words[-1]["end"] if words else None,
        "source": SOURCE,
    }


def _anchor_lines(n: int = 4, offset: float = 0.0) -> tuple[list[dict], list, list[str]]:
    """n cleanly-aligned two-word lines at cues (2i, 2i+1), aligned ``offset`` late."""
    objs, cues, lines = [], [], []
    for i in range(n):
        c0 = 2.0 * i
        cues.append((c0, c0 + 1.0))
        lines.append("a a")
        objs.append(
            _line(
                i,
                "a a",
                ("a", c0 + offset, c0 + offset + 0.3),
                ("a", c0 + offset + 0.4, c0 + offset + 0.8),
            )
        )
    return objs, cues, lines


class TestSegmentByGaps:
    def test_empty(self):
        assert segment_by_gaps([]) == []

    def test_single_section_when_no_wide_gap(self):
        # Three back-to-back lines (gaps < SECTION_GAP_S) stay one section.
        cues = [(0.0, 2.0), (2.3, 4.0), (4.2, 6.0)]
        sections = segment_by_gaps(cues, duration=7.0)
        assert sections == [Section(0, 2, 0.0, 6.75)]

    def test_splits_at_wide_gap(self):
        # A 5 s instrumental gap between line 1 and line 2 cuts a boundary.
        cues = [(0.0, 2.0), (2.5, 4.0), (9.0, 11.0), (11.4, 13.0)]
        sections = segment_by_gaps(cues, gap_s=1.5, pad_s=0.75, duration=14.0)
        assert [(s.lid_lo, s.lid_hi) for s in sections] == [(0, 1), (2, 3)]

    def test_pad_clamped_to_gap_midpoint(self):
        # 5 s gap (4.0 -> 9.0): each side pads only the 0.75 cap, not the half.
        cues = [(0.0, 2.0), (2.5, 4.0), (9.0, 11.0), (11.4, 13.0)]
        first, second = segment_by_gaps(cues, gap_s=1.5, pad_s=0.75, duration=14.0)
        assert first.t1 == 4.75
        assert second.t0 == 8.25
        # Adjacent sections never claim the same audio.
        assert first.t1 < second.t0

    def test_narrow_gap_pads_to_midpoint_only(self):
        # A 1 s gap (within a section) is not a boundary, but if it *were* the
        # split edge the pad would clamp to the 0.5 s midpoint. Here force the
        # split with a tiny gap_s to exercise the clamp.
        cues = [(0.0, 2.0), (3.0, 5.0)]
        first, second = segment_by_gaps(cues, gap_s=0.5, pad_s=0.75, duration=6.0)
        assert first.t1 == 2.5  # 2.0 + min(0.75, 1.0/2)
        assert second.t0 == 2.5  # 3.0 - 0.5

    def test_song_edges_use_full_pad_and_duration_clamp(self):
        cues = [(0.3, 2.0), (2.4, 4.0)]
        (only,) = segment_by_gaps(cues, pad_s=0.75, duration=4.5)
        assert only.t0 == 0.0  # max(0, 0.3 - 0.75)
        assert only.t1 == 4.5  # min(4.5, 4.0 + 0.75)

    def test_zero_gap_90s_splits_at_widest_internal_gap(self):
        # No gap reaches gap_s (1.5s default), so this is one section by the
        # phrase-gap rule alone -- but its 90s raw span forces one cap split,
        # at the wider of the two candidate gaps (1.0s beats 0.5s).
        cues = [(0.0, 40.0), (40.5, 41.0), (42.0, 90.0)]
        sections = segment_by_gaps(cues, duration=90.75)
        assert [(s.lid_lo, s.lid_hi) for s in sections] == [(0, 1), (2, 2)]
        for lo, hi in ((0, 1), (2, 2)):
            assert cues[hi][1] - cues[lo][0] <= 60.0

    def test_recursive_split_respects_cap(self):
        # One 151.8s zero-gap run needs two cuts: the first (at the wider,
        # 1.0s gap) still leaves a 100.8s half, which needs a second cut.
        cues = [(0.0, 50.0), (50.8, 100.8), (101.8, 151.8)]
        sections = segment_by_gaps(cues, duration=152.5)
        assert [(s.lid_lo, s.lid_hi) for s in sections] == [(0, 0), (1, 1), (2, 2)]
        for lo, hi in ((0, 0), (1, 1), (2, 2)):
            assert cues[hi][1] - cues[lo][0] <= 60.0

    def test_two_line_oversized_section_splits_one_and_one(self):
        cues = [(0.0, 35.0), (35.8, 70.0)]
        sections = segment_by_gaps(cues, duration=70.75)
        assert [(s.lid_lo, s.lid_hi) for s in sections] == [(0, 0), (1, 1)]

    def test_tied_widest_gap_breaks_toward_section_midpoint(self):
        # Two 1.0s gaps tie exactly for widest (binary-exact endpoints, so the
        # tie is real, not a float-rounding artifact). The first (near time
        # 10.5) sits closer to the section's 35.0s midpoint than the second
        # (near time 60.5), so it wins even though it's the less even cut.
        cues = [(0.0, 10.0), (11.0, 20.0), (20.5, 60.0), (61.0, 70.0)]
        sections = segment_by_gaps(cues, duration=70.75)
        assert [(s.lid_lo, s.lid_hi) for s in sections] == [(0, 0), (1, 3)]

    def test_cap_split_survives_stacked_cue_negative_gaps(self):
        # Stacked duet cues overlap, making inter-cue gaps negative; a first
        # gap of exactly -1.0s once collided with a widest-gap sentinel and
        # crashed the tie-break. It must split cleanly like any other value.
        cues = [(0.0, 61.0), (60.0, 62.0)]
        sections = segment_by_gaps(cues, duration=62.5)
        assert [(s.lid_lo, s.lid_hi) for s in sections] == [(0, 0), (1, 1)]

    def test_all_negative_gaps_split_at_least_negative(self):
        # Fully-overlapped oversized run: the widest gap is the least
        # negative one (-2.0s, at index 1), not the leftmost.
        cues = [(0.0, 20.0), (16.0, 40.0), (38.0, 64.0), (61.0, 90.0)]
        sections = segment_by_gaps(cues, duration=90.75)
        assert [(s.lid_lo, s.lid_hi) for s in sections] == [(0, 1), (2, 3)]

    def test_negative_gap_boundary_pads_zero_not_inverted(self):
        # A cap split inside cue overlap has no silence to share: each window
        # keeps its own cues' full span instead of inverting the pad and
        # truncating the boundary lines' audio.
        cues = [(0.0, 30.5), (30.0, 62.0)]
        first, second = segment_by_gaps(cues, duration=62.5)
        assert first.t1 == 30.5
        assert second.t0 == 30.0

    def test_a_duet_sections_end_follows_its_latest_ending_line(self):
        # Line 0 (singer A, held to 6.0) outlasts line 1 (singer B).
        first, _ = segment_by_gaps([(0.0, 6.0), (1.0, 3.0), (10.0, 12.0)], duration=13.0)
        assert first.t1 == 6.75


def _env(duration_s: float, sung: list[tuple[float, float]]) -> np.ndarray:
    """A dB envelope that is sung (-20) inside ``sung`` and silent (-70) elsewhere."""
    env = np.full(int(duration_s / HOP_S) + 1, -70.0)
    for a, b in sung:
        env[int(a / HOP_S) : int(b / HOP_S)] = -20.0
    return env


class TestSplitSectionToLines:
    def test_splits_words_to_lines_by_token_count(self):
        section = Section(0, 1, 0.0, 4.0)
        display = ["hello world", "goodbye now"]
        aligned = _words(
            ("hello", 0.1, 0.5),
            ("world", 0.6, 1.0),
            ("goodbye", 2.0, 2.5),
            ("now", 2.6, 3.0),
        )
        objs = split_section_to_lines(section, aligned, display, display, [(0.0, 1.0), (2.0, 3.0)])
        assert [o["line_id"] for o in objs] == [0, 1]
        assert [w["word"] for w in objs[0]["words"]] == ["hello", "world"]
        assert [w["word"] for w in objs[1]["words"]] == ["goodbye", "now"]
        assert objs[0]["start"] == 0.1 and objs[0]["end"] == 1.0
        assert objs[1]["start"] == 2.0 and objs[1]["end"] == 3.0
        assert objs[0]["source"] == "cue_align"

    def test_display_text_comes_from_display_line_not_aligned_word(self):
        # align_lines may differ from display_lines (bracket stripping); the
        # rendered word text follows the lyric sheet, timing follows the audio.
        section = Section(0, 0, 0.0, 2.0)
        objs = split_section_to_lines(
            section,
            _words(("oh", 0.1, 0.4), ("yeah", 0.5, 0.9)),
            display_lines=["Oh yeah"],
            align_lines=["oh yeah"],
            cue_spans=[(0.0, 1.0)],
        )
        assert objs[0]["text"] == "Oh yeah"
        assert [w["word"] for w in objs[0]["words"]] == ["oh", "yeah"]

    def test_word_sweep_capped(self):
        section = Section(0, 0, 0.0, 30.0)
        # A 10 s "forever" sweep is clamped, anchored at its start.
        objs = split_section_to_lines(
            section,
            _words(("forever", 5.0, 15.0)),
            ["forever"],
            ["forever"],
            [(5.0, 15.0)],
            max_word_dur=1.5,
        )
        word = objs[0]["words"][0]
        assert word["start"] == 5.0
        assert word["end"] == 6.5

    def test_low_coverage_line_is_hidden(self):
        # Only 1 of 4 tokens aligned -> below the 0.5 gate -> hidden.
        section = Section(0, 0, 0.0, 4.0)
        objs = split_section_to_lines(
            section,
            _words(("the", 0.1, 0.3)),
            ["the quick brown fox"],
            ["the quick brown fox"],
            [(0.0, 4.0)],
            min_coverage=0.5,
        )
        assert objs[0]["words"] == []
        assert objs[0]["start"] is None and objs[0]["end"] is None

    def test_display_only_line_has_no_words(self):
        # A line with no alignable tokens (e.g. punctuation) is hidden, and
        # consumes no aligned words so the next line still maps correctly.
        section = Section(0, 1, 0.0, 3.0)
        objs = split_section_to_lines(
            section,
            _words(("real", 1.0, 1.4), ("line", 1.5, 1.9)),
            display_lines=["...", "real line"],
            align_lines=["...", "real line"],
            cue_spans=[(0.0, 0.5), (1.0, 2.0)],
        )
        assert objs[0]["words"] == []
        assert [w["word"] for w in objs[1]["words"]] == ["real", "line"]

    def test_dropped_interior_word_does_not_shift_later_lines(self):
        # The aligner dropped "world" (a failed/instant word). The normalised
        # match skips that token instead of letting every later word slide up
        # by one, so line 2 still gets its own words.
        section = Section(0, 1, 0.0, 4.0)
        display = ["hello big world", "goodbye now"]
        aligned = _words(
            ("hello", 0.1, 0.5),
            ("big", 0.6, 1.0),
            # "world" missing
            ("goodbye", 2.0, 2.5),
            ("now", 2.6, 3.0),
        )
        objs = split_section_to_lines(section, aligned, display, display, [(0.0, 1.2), (2.0, 3.0)])
        assert [w["word"] for w in objs[0]["words"]] == ["hello", "big"]
        assert [w["word"] for w in objs[1]["words"]] == ["goodbye", "now"]

    def test_unmatchable_word_does_not_stall_later_lines(self):
        # The aligner emitted a standalone "-" whose token the tokeniser
        # dropped (normalises to empty). Greedy head-matching would stall on
        # it and hide every later line; the assignment just skips it.
        section = Section(0, 1, 0.0, 4.0)
        display = ["hello world", "goodbye now"]
        aligned = _words(
            ("hello", 0.1, 0.5),
            ("world", 0.6, 1.0),
            ("-", 1.4, 1.5),
            ("goodbye", 2.0, 2.5),
            ("now", 2.6, 3.0),
        )
        objs = split_section_to_lines(section, aligned, display, display, [(0.0, 1.0), (2.0, 3.0)])
        assert [w["word"] for w in objs[0]["words"]] == ["hello", "world"]
        assert [w["word"] for w in objs[1]["words"]] == ["goodbye", "now"]

    def test_dropped_repeat_line_does_not_steal_twins_words(self):
        # Lines 0 and 1 are the same refrain; the aligner dropped ALL of line
        # 0's words. Text-only greedy matching would hand line 1's words to
        # line 0 and shift every later repeat up a line; the time tiebreak
        # keeps them on line 1 and leaves line 0 for the cue rescue.
        section = Section(0, 1, 0.0, 6.0)
        display = ["la la", "la la"]
        aligned = _words(("la", 3.1, 3.5), ("la", 3.9, 4.4))
        objs = split_section_to_lines(section, aligned, display, display, [(0.0, 2.0), (3.0, 5.0)])
        assert objs[0]["words"] == []
        assert [w["start"] for w in objs[1]["words"]] == [3.1, 3.9]


class TestRepaceBadLines:
    def test_hidden_line_is_repaced_across_offset_corrected_cue(self):
        # Four good lines fix the offset; one hidden line is filled from its cue.
        cue_spans = [(0.0, 1.0), (2.0, 3.0), (4.0, 5.0), (6.0, 7.0), (8.0, 10.0)]
        lines = ["a a", "b b", "c c", "d d", "ee ff"]
        # Good lines aligned 0.5s after their cue starts -> offset = +0.5.
        objs = [
            {
                "line_id": 0,
                "text": "a a",
                "words": _words(("a", 0.5, 0.8), ("a", 0.85, 1.1)),
                "start": 0.5,
                "end": 1.1,
                "source": SOURCE,
            },
            {
                "line_id": 1,
                "text": "b b",
                "words": _words(("b", 2.5, 2.8), ("b", 2.85, 3.1)),
                "start": 2.5,
                "end": 3.1,
                "source": SOURCE,
            },
            {
                "line_id": 2,
                "text": "c c",
                "words": _words(("c", 4.5, 4.8), ("c", 4.85, 5.1)),
                "start": 4.5,
                "end": 5.1,
                "source": SOURCE,
            },
            {
                "line_id": 3,
                "text": "d d",
                "words": _words(("d", 6.5, 6.8), ("d", 6.85, 7.1)),
                "start": 6.5,
                "end": 7.1,
                "source": SOURCE,
            },
            {
                "line_id": 4,
                "text": "ee ff",
                "words": [],
                "start": None,
                "end": None,
                "source": SOURCE,
            },
        ]
        out, stats = repace_bad_lines(objs, cue_spans, lines, lines)
        assert stats["offset_s"] == 0.5
        assert stats["n_repaced"] == 1
        filled = out[4]
        assert filled["source"] == SOURCE_FILL
        # Cue (8.0, 10.0) shifted by +0.5 -> words span [8.5, 10.5].
        assert filled["start"] == 8.5
        assert filled["end"] == 10.5
        assert [w["word"] for w in filled["words"]] == ["ee", "ff"]
        # Good lines are untouched (passed through by identity).
        assert out[0] is objs[0]

    def test_drifted_line_is_repaced(self):
        # A parked tail: a 5 s internal gap whose far word overruns the cue
        # span. That is drift -> re-paced.
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 10.0))
        lines.append("gg hh")
        objs.append(_line(4, "gg hh", ("gg", 8.0, 8.3), ("hh", 13.5, 13.8)))  # 5.2 s gap
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert stats["n_repaced"] == 1
        assert out[4]["source"] == SOURCE_FILL
        gaps = [b["start"] - a["end"] for a, b in zip(out[4]["words"], out[4]["words"][1:])]
        assert all(g < 2.0 for g in gaps)

    def test_mostly_instant_line_is_repaced(self):
        # A line of near-zero-duration words has no big gap but a broken sweep.
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 10.0))
        lines.append("ii jj")
        objs.append(_line(4, "ii jj", ("ii", 8.0, 8.01), ("jj", 8.02, 8.03)))  # both instant
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert stats["n_repaced"] == 1
        assert out[4]["source"] == SOURCE_FILL
        # Re-paced words have real (non-instant) durations.
        assert all(w["end"] - w["start"] > 0.05 for w in out[4]["words"])

    def test_offset_falls_back_to_zero_with_too_few_anchors(self):
        cue_spans = [(0.0, 1.0), (5.0, 7.0)]
        lines = ["a a", "bb cc"]
        objs = [
            {
                "line_id": 0,
                "text": "a a",
                "words": _words(("a", 0.9, 1.1), ("a", 1.15, 1.4)),
                "start": 0.9,
                "end": 1.4,
                "source": SOURCE,
            },
            {
                "line_id": 1,
                "text": "bb cc",
                "words": [],
                "start": None,
                "end": None,
                "source": SOURCE,
            },
        ]
        out, stats = repace_bad_lines(objs, cue_spans, lines, lines, min_anchors=4)
        assert stats["offset_s"] == 0.0  # one anchor < 4 -> no offset
        assert out[1]["start"] == 5.0  # raw cue start

    def test_a_given_offset_is_used_and_not_fitted(self):
        # Four lines aligned 0.5 s late fit a lead of 0.5; a hidden fifth is filled from its
        # cue moved by whichever lead the caller gave.
        objs, cues, lines = _anchor_lines(4, offset=0.5)
        cues.append((8.0, 10.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))

        fitted_out, fitted = repace_bad_lines(objs, cues, lines, lines)
        given_out, given = repace_bad_lines(objs, cues, lines, lines, offset=0.0)
        assert fitted["offset_s"] == 0.5 and fitted_out[4]["start"] == 8.5
        assert given["offset_s"] == 0.0 and given_out[4]["start"] == 8.0

    def test_display_only_bad_line_stays_hidden(self):
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 9.0))
        lines.append("...")
        objs.append(_line(4, "..."))
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert stats["n_repaced"] == 0
        assert out[4]["words"] == []  # no alignable tokens -> nothing to sweep

    def test_covered_pause_is_not_drift(self):
        # A 5 s internal gap *inside* the line's cue span is a caption-covered
        # pause: the aligned timing is right, re-pacing would smear the words
        # evenly across it.
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 15.0))
        lines.append("gg hh")
        objs.append(_line(4, "gg hh", ("gg", 8.0, 8.3), ("hh", 13.5, 13.8)))
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert stats["n_repaced"] == 0
        assert out[4] is objs[4]

    def test_repace_clamped_to_duration(self):
        objs, cues, lines = _anchor_lines(4, offset=0.5)
        cues.append((8.0, 10.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))
        out, _stats = repace_bad_lines(objs, cues, lines, lines, duration=9.2)
        # Cue end 10.0 + offset 0.5 clamps to the 9.2 s song end.
        assert out[4]["end"] == pytest.approx(9.2)

    def test_fill_weights_longer_tokens_longer(self):
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 11.0))
        lines.append("hi wonderful")
        objs.append(_line(4, "hi wonderful"))
        out, _stats = repace_bad_lines(objs, cues, lines, lines)
        hi, wonderful = out[4]["words"]
        # "wonderful" (9 chars) gets the lion's share of the 3 s span.
        assert wonderful["start"] - hi["start"] == pytest.approx(3.0 * 2 / 11)
        assert wonderful["end"] - wonderful["start"] > hi["end"] - hi["start"]

    def test_realign_rescues_before_fill(self):
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 10.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))
        calls = []

        def realign(lid, t0, t1):
            calls.append((lid, t0, t1))
            return _words(("ee", 8.1, 8.5), ("ff", 8.6, 9.0))

        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=realign)
        assert calls == [(4, 7.25, 10.75)]  # the cue window, padded
        assert out[4]["source"] == SOURCE_REALIGN
        assert [w["start"] for w in out[4]["words"]] == [8.1, 8.6]
        assert stats["n_realigned"] == 1 and stats["n_repaced"] == 0

    def test_realign_failure_falls_back_to_fill(self):
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 10.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda lid, t0, t1: None)
        assert out[4]["source"] == SOURCE_FILL
        assert stats["n_realigned"] == 0 and stats["n_repaced"] == 1

    def test_realign_bad_result_rejected(self):
        # The per-line align parked "ff" far past the cue span -- the same
        # drift the rescue exists to fix. Keep the paced fill instead.
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 10.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))

        def parked(lid, t0, t1):
            return _words(("ee", 8.1, 8.4), ("ff", 19.5, 19.8))

        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=parked)
        assert out[4]["source"] == SOURCE_FILL
        assert stats["n_realigned"] == 0 and stats["n_repaced"] == 1

    def test_realign_displaced_tight_result_rejected(self):
        # A tightly-packed re-align result parked wholly past the cue end has
        # no internal gap for a drift test to catch -- containment alone must
        # reject it.
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 10.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))

        def displaced(lid, t0, t1):
            return _words(("ee", 10.7, 10.75), ("ff", 10.8, 10.9))

        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=displaced)
        assert out[4]["source"] == SOURCE_FILL
        assert stats["n_realigned"] == 0 and stats["n_repaced"] == 1

    def test_displaced_tight_split_line_is_trusted(self):
        # A cleanly-aligned line sitting a second past its cue span stays:
        # caption cue times carry per-line jitter, and the audio timing wins.
        # (Only a re-align *result* is gated on containment.)
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 10.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff", ("ee", 11.0, 11.3), ("ff", 11.4, 11.8)))
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert out[4] is objs[4]
        assert stats["n_repaced"] == 0 and stats["n_realigned"] == 0

    def test_displaced_identical_repeat_is_flagged(self):
        # Six identical chant lines; line 2's words landed two repeat periods
        # late (on line 4's occurrence). It is internally clean, so clean-trust
        # would keep it stacked on its twin -- identical-text runs demand
        # containment instead, and the line falls to the cue fill.
        objs, cues, lines = _anchor_lines(6)
        objs[2] = _line(2, "a a", ("a", 8.0, 8.3), ("a", 8.4, 8.8))
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert out[2]["source"] == SOURCE_FILL
        assert out[2]["start"] == pytest.approx(4.0)
        assert out[2]["end"] == pytest.approx(5.0)
        assert stats["n_repaced"] == 1
        assert out[1] is objs[1]  # correctly-placed repeats untouched

    def test_jittered_identical_repeat_stays_trusted(self):
        # Within a repeat run the containment slack is half the repeat period
        # (1.0 s here), not PAUSE_SLACK_S: a line 0.7 s past its cue is
        # ordinary caption jitter, far from the aliasing boundary, and stays.
        objs, cues, lines = _anchor_lines(6)
        objs[2] = _line(2, "a a", ("a", 4.7, 5.0), ("a", 5.1, 5.5))
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert out[2] is objs[2]
        assert stats["n_repaced"] == 0 and stats["n_realigned"] == 0

    def test_fill_for_cue_past_duration_stays_inside_audio(self):
        # SRT cue starts after the media ends (trimmed video): the fill must
        # not emit words past the real song end.
        objs, cues, lines = _anchor_lines(4)
        cues.append((100.0, 101.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))
        out, _stats = repace_bad_lines(objs, cues, lines, lines, duration=95.0)
        assert out[4]["start"] == pytest.approx(94.5)
        assert out[4]["end"] == pytest.approx(95.0)

    def test_a_line_past_the_cues_is_passed_through(self):
        # More line objects than cues and lyric lines: the driver never makes one, but a
        # direct caller can, and nothing reads the missing line's tokens.
        objs, cues, lines = _anchor_lines(4)
        objs.append(_line(4, "zz", ("zz", 8.0, 8.3)))
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        assert out[4] is objs[4] and stats["n_guessed_words"] == 0


class TestPartialLines:
    """A line the align timed only partly is rescued, and never shown with words missing."""

    def _song(self, *words: tuple[str, float, float], text: str = "ee ff gg"):
        """Four anchors plus line 4 (cue 8-9) with ``words`` timed out of ``text``."""
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 9.0))
        lines.append(text)
        objs.append(_line(4, text, *words))
        return objs, cues, lines

    def test_a_realign_timing_fewer_words_keeps_the_line_and_guesses_the_rest(self):
        objs, cues, lines = self._song(
            ("ee", 8.0, 8.3), ("ff", 8.4, 8.7), ("gg", 8.8, 9.1), text="ee ff gg hh"
        )

        def realign(lid, t0, t1):
            return _words(("ee", 8.0, 8.3), ("ff", 8.4, 8.7))

        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=realign)
        assert out[4]["source"] == SOURCE
        assert [w["word"] for w in out[4]["words"]] == ["ee", "ff", "gg", "hh"]
        assert out[4]["words"][3]["start"] == pytest.approx(9.1)  # runs on from "gg"
        assert stats["n_realigned"] == 0 and stats["n_repaced"] == 0
        assert stats["n_guessed_words"] == 1 and stats["guessed_word_line_ids"] == [4]

    def test_a_guessed_tail_keeps_the_lines_pace(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), text="ee ff gg")
        out, _stats = repace_bad_lines(objs, cues, lines, lines)
        _ee, ff, gg = out[4]["words"]
        assert (ff["start"], ff["end"]) == pytest.approx((8.3, 8.6))
        assert (gg["start"], gg["end"]) == pytest.approx((8.6, 8.9))
        assert out[4]["end"] == pytest.approx(8.9)

    def test_a_guessed_tail_ends_by_the_next_lines_first_word(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), text="ee ff gg")
        cues.append((8.7, 9.5))
        lines.append("a a")
        objs.append(_line(5, "a a", ("a", 8.7, 9.0), ("a", 9.1, 9.4)))
        out, _stats = repace_bad_lines(objs, cues, lines, lines)
        _ee, ff, gg = out[4]["words"]
        assert (ff["start"], gg["start"], gg["end"]) == pytest.approx((8.3, 8.5, 8.7))

    def test_a_guessed_tail_ends_by_the_lines_window(self):
        # Cue 8.0-8.4: its window ends a pad after, at 9.15, short of the tail's 9.5.
        objs, cues, lines = self._song(("ee", 8.0, 8.3), text="ee ff gg hh ii")
        cues[4] = (8.0, 8.4)
        out, _stats = repace_bad_lines(objs, cues, lines, lines)
        assert out[4]["end"] == pytest.approx(9.15)

    def test_a_guessed_word_is_capped_at_the_longest_word(self):
        objs, cues, lines = self._song(("ee", 8.0, 9.0), text="ee ff")
        cues[4] = (8.0, 12.0)
        out, _stats = repace_bad_lines(objs, cues, lines, lines, max_word_dur=0.6)
        ff = out[4]["words"][1]
        assert ff["end"] - ff["start"] == pytest.approx(0.6)

    def test_a_guessed_head_runs_back_no_further_than_the_previous_line(self):
        objs, cues, lines = self._song(("ff", 8.3, 8.6), ("gg", 8.7, 9.0), text="ee ff gg")
        ee = repace_bad_lines(objs, cues, lines, lines)[0][4]["words"][0]
        assert (ee["start"], ee["end"]) == pytest.approx((8.0, 8.3))
        lines[3] = "b b"  # its own text, so no repeat-run containment applies
        objs[3] = _line(3, "b b", ("b", 6.0, 6.3), ("b", 6.4, 8.2))  # held to 8.2
        ee = repace_bad_lines(objs, cues, lines, lines)[0][4]["words"][0]
        assert (ee["start"], ee["end"]) == pytest.approx((8.2, 8.3))

    def test_a_guessed_middle_word_sits_between_its_neighbours(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), ("gg", 8.8, 9.0), text="ee ff gg")
        out, _stats = repace_bad_lines(objs, cues, lines, lines)
        ff = out[4]["words"][1]
        assert ff["word"] == "ff"
        assert 8.3 <= ff["start"] and ff["end"] <= 8.8

    def test_a_guessed_middle_word_between_touching_neighbours_shares_the_first(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), ("gg", 8.3, 8.6), text="ee ff gg")
        ee, ff, gg = repace_bad_lines(objs, cues, lines, lines)[0][4]["words"]
        assert (ee["start"], ee["end"]) == pytest.approx((8.0, 8.15))
        assert (ff["start"], ff["end"]) == pytest.approx((8.15, 8.3))
        assert (gg["start"], gg["end"]) == (8.3, 8.6)

    def test_a_guessed_tail_past_a_timed_word_overrunning_the_bound_shares_its_slot(self):
        # A duet partner's line starts at 8.7, while "ff" is still held to 8.9.
        objs, cues, lines = self._song(("ee", 8.0, 8.3), ("ff", 8.4, 8.9), text="ee ff gg hh")
        cues.append((8.7, 9.5))
        lines.append("a a")
        objs.append(_line(5, "a a", ("a", 8.7, 9.0), ("a", 9.1, 9.4)))
        words = repace_bad_lines(objs, cues, lines, lines)[0][4]["words"]
        assert [w["word"] for w in words] == ["ee", "ff", "gg", "hh"]
        assert [w["start"] for w in words[1:]] == pytest.approx([8.4, 8.5, 8.6])
        assert all(w["end"] - w["start"] == pytest.approx(0.1) for w in words[1:])
        assert words[-1]["end"] == pytest.approx(8.7)

    def test_a_guessed_head_before_a_word_at_the_previous_lines_end_shares_its_slot(self):
        objs, cues, lines = self._song(("ff", 8.2, 8.6), ("gg", 8.7, 9.0), text="ee ff gg")
        lines[3] = "b b"
        objs[3] = _line(3, "b b", ("b", 6.0, 6.3), ("b", 6.4, 8.2))  # held to ff's start
        ee, ff, _gg = repace_bad_lines(objs, cues, lines, lines)[0][4]["words"]
        assert (ee["start"], ee["end"]) == pytest.approx((8.2, 8.4))
        assert (ff["start"], ff["end"]) == pytest.approx((8.4, 8.6))

    def test_a_repeated_phrase_missing_its_tail_is_guessed_after_the_timed_words(self):
        # "no more" twice, the second pair untimed, and the timed pair late in the cue.
        # Matched by expected time the timed words take the second pair's tokens, and the
        # guesses fill the first pair ahead of them; in order, they are the first pair.
        objs, cues, lines = self._song(
            ("no", 8.7, 8.8), ("more,", 8.9, 9.0), text="no more, no more"
        )
        out, stats = repace_bad_lines(objs, cues, lines, lines)
        words = out[4]["words"]
        assert [w["word"] for w in words] == ["no", "more,", "no", "more"]
        assert [(w["start"], w["end"]) for w in words[:2]] == [(8.7, 8.8), (8.9, 9.0)]
        assert words[2]["start"] == pytest.approx(9.0)
        assert words[3]["end"] == pytest.approx(9.2)
        assert stats["n_guessed_words"] == 2

    def test_a_guessed_tail_after_a_kept_line_past_its_window_is_not_shown_for_no_time(self):
        # A clean line sung 1.9 s after its cue is kept off-cue; its words end past the
        # window (9.75), so the window alone would leave "gg" no room at all.
        objs, cues, lines = self._song(("ee", 9.9, 10.2), ("ff", 10.3, 10.6))
        _ee, ff, gg = repace_bad_lines(objs, cues, lines, lines)[0][4]["words"]
        assert (ff["start"], ff["end"]) == pytest.approx((10.3, 10.45))
        assert (gg["start"], gg["end"]) == pytest.approx((10.45, 10.6))

    def test_guessed_words_keep_the_lyrics_own_spelling(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), text="ee Ff,")
        out, _stats = repace_bad_lines(objs, cues, lines, lines)
        assert out[4]["words"][1]["word"] == "Ff,"

    def test_an_unplaced_line_is_filled_over_its_cue_not_its_window(self):
        objs, cues, lines = self._song(text="ee ff")
        env = _env(14.0, [(8.3, 10.6)])
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: None, env=env)
        assert out[4]["source"] == SOURCE_FILL
        assert (out[4]["start"], out[4]["end"]) == pytest.approx((8.0, 9.0))
        assert stats["n_guessed_words"] == 0

    def test_a_first_word_dragged_into_the_lead_in_is_cut_to_the_bound(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), ("ff", 8.4, 8.8))
        dragged = _words(("ee", 7.0, 7.9), ("ff", 8.0, 8.4), ("gg", 8.5, 9.0))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: dragged)
        assert out[4]["source"] == SOURCE_REALIGN
        first = out[4]["words"][0]
        assert (first["start"], first["end"]) == pytest.approx((7.5, 7.9))  # cue start - slack
        assert out[4]["start"] == pytest.approx(7.5)
        assert stats["n_realigned"] == 1

    def test_a_first_word_with_too_little_left_past_the_bound_is_still_rejected(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), ("ff", 8.4, 8.8))
        before_the_line = _words(("ee", 7.0, 7.52), ("ff", 8.0, 8.4), ("gg", 8.5, 9.0))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: before_the_line)
        assert out[4]["source"] == SOURCE
        assert stats["n_realigned"] == 0

    def test_a_last_word_past_the_end_bound_is_still_rejected(self):
        objs, cues, lines = self._song(("ee", 8.0, 8.3), ("ff", 8.4, 8.8))
        parked = _words(("ee", 8.0, 8.3), ("ff", 8.4, 8.8), ("gg", 9.6, 10.2))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: parked)
        assert out[4]["source"] == SOURCE
        assert stats["n_realigned"] == 0 and stats["n_guessed_words"] == 1


class TestCrammedLines:
    """A word for every token is not enough: zero-length words count as missing, and the
    ones a rescue leaves are shown with guessed timing."""

    CRAMMED = (("ee", 8.0, 8.3), ("ff", 8.3, 8.3), ("gg", 8.3, 8.3), ("hh", 8.3, 8.8))
    TIMED = (("ee", 8.0, 8.3), ("ff", 8.3, 8.5), ("gg", 8.5, 8.7), ("hh", 8.7, 8.9))

    def _song(self, *words: tuple[str, float, float]):
        """Four anchors plus line 4 (cue 8-9, "ee ff gg hh") with ``words``."""
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 9.0))
        lines.append("ee ff gg hh")
        objs.append(_line(4, "ee ff gg hh", *words))
        return objs, cues, lines

    def test_a_line_with_zero_length_words_asks_a_realign_and_keeps_one_that_times_more(self):
        objs, cues, lines = self._song(*self.CRAMMED)
        calls = []

        def realign(lid, w0, w1):
            calls.append(lid)
            return _words(*self.TIMED)

        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=realign)
        assert calls == [4]
        assert out[4]["source"] == SOURCE_REALIGN
        assert [(w["start"], w["end"]) for w in out[4]["words"]] == [
            (8.0, 8.3),
            (8.3, 8.5),
            (8.5, 8.7),
            (8.7, 8.9),
        ]
        assert stats["n_realigned"] == 1 and stats["crammed_line_ids"] == [4]

    def test_it_keeps_its_own_words_when_the_realign_times_no_more(self):
        objs, cues, lines = self._song(*self.CRAMMED)
        out, stats = repace_bad_lines(
            objs, cues, lines, lines, realign=lambda *_: _words(*self.CRAMMED)
        )
        assert out[4]["source"] == SOURCE
        assert [w["word"] for w in out[4]["words"]] == ["ee", "ff", "gg", "hh"]
        # "hh" keeps its time; the zero-length words share the 0.3 s slot of "ee" with it.
        assert [(w["start"], w["end"]) for w in out[4]["words"]] == [
            (8.0, pytest.approx(8.1)),
            (pytest.approx(8.1), pytest.approx(8.2)),
            (pytest.approx(8.2), pytest.approx(8.3)),
            (8.3, 8.8),
        ]
        assert stats["n_realigned"] == 0 and stats["crammed_line_ids"] == [4]
        assert stats["n_repaced"] == 0

    def _guessed(self, text: str, cue: tuple[float, float], *words: tuple[str, float, float]):
        """Four anchors plus line 4 (``text``, cued over ``cue``, ``words`` timed by the align,
        no re-align answer); returns ``(line 4, stats)``."""
        objs, cues, lines = _anchor_lines(4)
        cues.append(cue)
        lines.append(text)
        objs.append(_line(4, text, *words))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: None)
        return out[4], stats

    def test_a_zero_length_middle_word_is_timed_between_its_neighbours(self):
        line, stats = self._guessed(
            "ee ff gg", (8.0, 9.5), ("ee", 8.0, 8.3), ("ff", 8.9, 8.9), ("gg", 9.0, 9.4)
        )
        # The 0.7 s gap, at the line's pace (the median of 0.3 and 0.4 s).
        assert [(w["start"], w["end"]) for w in line["words"]] == [
            (8.0, 8.3),
            (pytest.approx(8.3), pytest.approx(8.65)),
            (9.0, 9.4),
        ]
        assert line["source"] == SOURCE
        assert stats["crammed_line_ids"] == [4]
        assert stats["n_guessed_words"] == 1 and stats["guessed_word_line_ids"] == [4]

    def test_a_zero_length_word_between_touching_neighbours_shares_a_slot_not_none(self):
        line, _ = self._guessed(
            "ee ff gg", (8.0, 9.5), ("ee", 8.0, 8.3), ("ff", 8.3, 8.3), ("gg", 8.3, 8.7)
        )
        starts_ends = [(w["start"], w["end"]) for w in line["words"]]
        assert starts_ends == [
            (8.0, pytest.approx(8.15)),
            (pytest.approx(8.15), pytest.approx(8.3)),
            (8.3, 8.7),
        ]
        assert all(w["end"] - w["start"] >= INSTANT_WORD_DUR_S for w in line["words"])

    def test_a_zero_length_first_and_last_word_are_timed_around_the_rest(self):
        line, stats = self._guessed(
            "ee ff gg hh",
            (8.0, 10.0),
            ("ee", 8.4, 8.4),
            ("ff", 8.4, 8.8),
            ("gg", 8.9, 9.3),
            ("hh", 9.3, 9.3),
        )
        # The head runs back from "ff" by the line's pace (0.4 s); the tail on from "gg".
        assert [(w["start"], w["end"]) for w in line["words"]] == [
            (pytest.approx(8.0), pytest.approx(8.4)),
            (8.4, 8.8),
            (8.9, 9.3),
            (pytest.approx(9.3), pytest.approx(9.7)),
        ]
        assert stats["n_guessed_words"] == 2

    def test_a_zero_length_word_in_a_partial_line_stays_as_it_is_and_sets_no_pace(self):
        # "hh" was dropped; "ff" is zero-length but the line does not have a word per token.
        line, stats = self._guessed(
            "ee ff gg hh", (8.0, 10.0), ("ee", 8.0, 8.3), ("ff", 8.4, 8.4), ("gg", 8.6, 9.1)
        )
        assert [(w["word"], w["start"], w["end"]) for w in line["words"][:3]] == [
            ("ee", 8.0, 8.3),
            ("ff", 8.4, 8.4),
            ("gg", 8.6, 9.1),
        ]
        # Paced from the timed words (0.3 and 0.5 s), not the zero-length one with them.
        hh = line["words"][3]
        assert hh["word"] == "hh" and (hh["start"], hh["end"]) == pytest.approx((9.1, 9.5))
        assert stats["crammed_line_ids"] == [] and stats["n_guessed_words"] == 1

    def test_a_fill_keeps_its_paced_words_though_one_is_shorter_than_an_instant(self):
        # No words from the align: "I" gets 1/16 of the 0.5 s cue, under INSTANT_WORD_DUR_S,
        # but a fill's word was never aligned, so its shortness is not a failed alignment.
        line, stats = self._guessed("I extraordinarily", (8.0, 8.5))
        assert line["source"] == SOURCE_FILL and line["start"] == 8.0
        assert line["words"][0]["end"] - line["words"][0]["start"] < INSTANT_WORD_DUR_S
        assert stats["n_repaced"] == 1 and stats["n_guessed_words"] == 0

    def test_a_line_with_every_word_timed_asks_nothing(self):
        objs, cues, lines = self._song(*self.TIMED)

        def realign(lid, w0, w1):
            raise AssertionError("no re-align expected")

        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=realign)
        assert out[4]["source"] == SOURCE
        assert stats["crammed_line_ids"] == [] and stats["n_windows"] == 0

    def test_only_the_line_with_a_word_for_every_token_is_crammed(self):
        objs, cues, lines = self._song(*self.CRAMMED)
        cues.append((10.0, 11.0))
        lines.append("ii jj")
        objs.append(_line(5, "ii jj", ("ii", 10.0, 10.3)))  # a word short, none zero-length
        _out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: None)
        assert stats["crammed_line_ids"] == [4]
        # Line 5 is a word short; line 4's zero-length words are guessed too.
        assert stats["guessed_word_line_ids"] == [4, 5]


def _scored(score: float, words: list[dict]) -> list[dict]:
    return [{**word, "score": score} for word in words]


class TestUnsureLines:
    """A line with all its words timed but a low score is looked for again (``min_score``)."""

    PLACED = (("ee", 8.1, 8.4), ("ff", 8.5, 8.8))
    RETRY = (("ee", 8.2, 8.5), ("ff", 8.6, 8.9))

    def _rescue(self, retry_score: float = 0.9, **kwargs):
        """Line 4 (cue 8-9) is timed in full and scored 0.2; the re-align answers
        :data:`RETRY` scored ``retry_score``. Returns ``(objs, out, stats, calls)``."""
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 9.0))
        lines.append("ee ff")
        line = _line(4, "ee ff", *self.PLACED)
        objs.append({**line, "words": _scored(0.2, line["words"])})
        calls = []

        def realign(lid, w0, w1):
            calls.append(lid)
            return _scored(retry_score, _words(*self.RETRY))

        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=realign, **kwargs)
        return objs, out, stats, calls

    def test_without_a_cutoff_no_score_is_read(self):
        objs, out, stats, calls = self._rescue()
        assert out[4] is objs[4] and calls == []
        assert "unsure_line_ids" not in stats and "unsure_kept_line_ids" not in stats

    def test_a_line_scored_at_the_cutoff_is_left_alone(self):
        objs, out, stats, calls = self._rescue(min_score=0.2)
        assert out[4] is objs[4] and calls == []
        assert stats["unsure_line_ids"] == []

    def test_an_unsure_line_takes_a_surer_retry(self):
        # The retry times no more words than the line has: only its score counts.
        _objs, out, stats, calls = self._rescue(0.26, min_score=0.5)
        assert calls == [4] and out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 8.2
        assert [w["score"] for w in out[4]["words"]] == [0.26, 0.26]
        assert stats["unsure_line_ids"] == [4] and stats["unsure_kept_line_ids"] == []
        assert stats["realigned_line_ids"] == [4]

    def test_it_keeps_itself_against_a_retry_not_surer_by_enough(self):
        objs, out, stats, calls = self._rescue(0.24, min_score=0.5)
        assert calls == [4] and out[4] is objs[4]
        assert stats["unsure_line_ids"] == [4] and stats["unsure_kept_line_ids"] == [4]
        assert stats["n_realigned"] == 0 and stats["n_repaced"] == 0

    def test_a_line_the_transcriber_confirms_is_left_alone(self):
        objs, out, stats, calls = self._rescue(min_score=0.5, heard_words=_words(*self.PLACED))
        assert out[4] is objs[4] and calls == []
        assert stats["unsure_line_ids"] == []

    def test_the_section_aligns_scores_reach_the_rescue(self):
        def words_for(t0, t1, text, label):
            words = _on_cue_words()
            if label == "line 3":
                return _scored(0.8, words[6:])
            return _scored(0.9, words[:6]) + _scored(0.2, words[6:])

        aligner = _stub_aligner(words_for)
        objs, stats, _inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 8.0, aligner, min_score=0.5
        )

        assert stats["repace"]["unsure_line_ids"] == [3]
        assert [o["source"] for o in objs] == [SOURCE] * 3 + [SOURCE_REALIGN]


class TestStartAfterPrevious:
    """A re-aligned first word may not start while the previous line's last word still sounds."""

    def _song(self, *realigned: tuple[str, float, float], cue3: tuple[float, float] = (6.0, 7.0)):
        """Line 3 (cue ``cue3``)'s last word ends at 8.2; line 4 (cue 8-9, "ee ff gg") has
        only "ff" timed. Returns the rescue's output for ``realign`` answering with
        ``realigned``."""
        objs, cues, lines = _anchor_lines(3)
        cues.append(cue3)
        lines.append("bb cc")
        objs.append(_line(3, "bb cc", ("bb", 6.0, 6.3), ("cc", 7.0, 8.2)))
        cues.append((8.0, 9.0))
        lines.append("ee ff gg")
        objs.append(_line(4, "ee ff gg", ("ff", 8.5, 8.7)))
        return repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: _words(*realigned))

    def test_a_first_word_on_the_previous_lines_last_word_starts_where_it_ends(self):
        out, stats = self._song(("ee", 8.0, 8.5), ("ff", 8.5, 8.7), ("gg", 8.7, 8.9))
        assert out[4]["source"] == SOURCE_REALIGN and stats["n_realigned"] == 1
        first = out[4]["words"][0]
        assert (first["start"], first["end"]) == pytest.approx((8.2, 8.5))
        assert out[4]["start"] == pytest.approx(8.2)

    def test_with_too_little_of_the_word_left_the_line_keeps_its_own_words(self):
        out, stats = self._song(("ee", 8.0, 8.22), ("ff", 8.5, 8.7), ("gg", 8.7, 8.9))
        assert out[4]["source"] == SOURCE and stats["n_realigned"] == 0
        ff = next(w for w in out[4]["words"] if w["word"] == "ff")
        assert (ff["start"], ff["end"]) == (8.5, 8.7)
        assert [w["word"] for w in out[4]["words"]] == ["ee", "ff", "gg"]  # the rest guessed

    def test_a_caption_sung_over_this_one_does_not_bound_it(self):
        # Line 3's caption runs 1.5 s into line 4's: a duet, so line 4 starts on it.
        out, stats = self._song(("ee", 8.0, 8.22), ("ff", 8.5, 8.7), cue3=(6.0, 9.5))
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 8.0

    def test_a_caption_shown_a_little_into_this_one_still_bounds_it(self):
        out, stats = self._song(("ee", 8.0, 8.22), ("ff", 8.5, 8.7), cue3=(6.0, 8.3))
        assert out[4]["source"] == SOURCE and stats["n_realigned"] == 0

    def test_a_filled_previous_line_does_not_bound_it(self):
        objs, cues, lines = _anchor_lines(3)
        cues.append((6.0, 8.4))
        lines.append("bb cc")
        objs.append(_line(3, "bb cc"))  # nothing timed: paced across its cue, to 8.4
        cues.append((8.0, 9.0))
        lines.append("ee ff gg")
        objs.append(_line(4, "ee ff gg", ("ff", 8.5, 8.7)))

        def realign(lid, w0, w1):
            return _words(("ee", 8.0, 8.22), ("ff", 8.5, 8.7)) if lid == 4 else None

        out, _stats = repace_bad_lines(objs, cues, lines, lines, realign=realign)
        assert out[3]["source"] == SOURCE_FILL and out[3]["end"] == pytest.approx(8.4)
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 8.0

    def test_a_first_word_after_the_previous_lines_end_is_untouched(self):
        out, stats = self._song(("ee", 8.3, 8.5), ("ff", 8.5, 8.7), ("gg", 8.7, 8.9))
        assert out[4]["source"] == SOURCE_REALIGN and stats["n_realigned"] == 1
        assert out[4]["words"][0]["start"] == 8.3


class TestHeardWords:
    """The transcriber's words outrank the cue: a line they confirm is kept (rule A)."""

    @staticmethod
    def _repeat_song():
        """Four anchors plus a repeated line at lines 4 and 5, cued at 12 and 14 but sung
        3 s earlier, which is where the first pass put it."""
        objs, cues, lines = _anchor_lines(4)
        for lid, (cue, sung) in enumerate(((12.0, 9.0), (14.0, 11.0)), start=4):
            cues.append((cue, cue + 1.0))
            lines.append("zim zam")
            objs.append(
                _line(lid, "zim zam", ("zim", sung, sung + 0.3), ("zam", sung + 0.4, sung + 0.8))
            )
        return objs, cues, lines

    REPEAT_HEARD = (
        ("zim", 9.05, 9.35),
        ("zam", 9.45, 9.85),
        ("zim", 11.05, 11.35),
        ("zam", 11.45, 11.85),
    )

    def test_a_repeat_heard_where_the_first_pass_put_it_is_kept_not_spaced_from_its_cue(self):
        objs, cues, lines = self._repeat_song()

        def realign(lid, w0, w1):
            raise AssertionError("a confirmed line asks for no re-align")

        out, stats = repace_bad_lines(
            objs, cues, lines, lines, realign=realign, heard_words=_words(*self.REPEAT_HEARD)
        )
        assert out[4] is objs[4] and out[5] is objs[5]
        assert stats["heard_kept_line_ids"] == [4, 5]
        assert stats["n_repaced"] == 0 and stats["n_realigned"] == 0

    def test_the_same_repeat_with_one_of_the_two_unheard_is_spaced_from_its_cue_as_before(self):
        objs, cues, lines = self._repeat_song()
        out, stats = repace_bad_lines(
            objs,
            cues,
            lines,
            lines,
            realign=lambda *_: None,
            heard_words=_words(*self.REPEAT_HEARD[:2]),
        )
        assert stats["n_heard_lines"] == 1 and stats["heard_kept_line_ids"] == []
        assert [out[4]["source"], out[5]["source"]] == [SOURCE_FILL, SOURCE_FILL]
        assert out[4]["start"] == 12.0 and out[5]["start"] == 14.0

    def test_a_line_with_a_long_inner_pause_before_its_cue_is_kept_where_it_was_heard(self):
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 11.0))
        lines.append("ee ff gg hh")
        sung = (("ee", 7.0, 7.3), ("ff", 7.4, 7.7), ("gg", 10.2, 10.5), ("hh", 10.6, 10.9))
        objs.append(_line(4, "ee ff gg hh", *sung))  # 2.5 s pause; starts before its cue
        calls = []

        def realign(lid, w0, w1):
            calls.append(lid)

        heard = _words(*((w, s + 0.05, e + 0.05) for w, s, e in sung))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=realign, heard_words=heard)
        assert out[4] is objs[4] and calls == [] and stats["heard_kept_line_ids"] == [4]
        # Without the heard words the cue test fails it and the rescue goes looking.
        repace_bad_lines(objs, cues, lines, lines, realign=realign)
        assert calls == [4]

    def test_heard_words_that_match_no_line_leave_the_output_as_it_was(self):
        objs, cues, lines = self._repeat_song()
        unrelated = _words(("flub", 3.0, 3.3), ("blip", 4.0, 4.3))
        plain = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: None)
        for heard in (None, [], unrelated):
            out, stats = repace_bad_lines(
                objs, cues, lines, lines, realign=lambda *_: None, heard_words=heard
            )
            assert out == plain[0]
            assert stats["n_heard_lines"] == 0 and stats["heard_kept_line_ids"] == []


class TestGuardLift:
    """A re-align the transcriber confirms is not cut to the previous line's last word."""

    @staticmethod
    def _rescue(realigned, heard):
        """Line 3's last word ends at 8.2; line 4 (cue 7.5-9.0, "ee ff") has no timed word,
        and the re-align answers ``realigned`` for it."""
        objs, cues, lines = _anchor_lines(3)
        cues.append((6.0, 7.0))
        lines.append("bb cc")
        objs.append(_line(3, "bb cc", ("bb", 6.0, 6.3), ("cc", 7.0, 8.2)))
        cues.append((7.5, 9.0))
        lines.append("ee ff")
        objs.append(_line(4, "ee ff"))
        return repace_bad_lines(
            objs, cues, lines, lines, realign=lambda *_: _words(*realigned), heard_words=heard
        )

    SHORT_FIRST = (("ee", 7.3, 7.7), ("ff", 7.8, 8.6))  # starts 0.9 s before line 3 ends
    SHORT_HEARD = (("ee", 7.35, 7.75), ("ff", 7.85, 8.65))

    def test_two_words_heard_where_they_start_are_kept_untrimmed(self):
        out, stats = self._rescue(self.SHORT_FIRST, _words(*self.SHORT_HEARD))
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 7.3
        assert [w["word"] for w in out[4]["words"]] == ["ee", "ff"]
        assert stats["guard_lifted_line_ids"] == [4]

    def test_the_same_words_unheard_leave_too_little_of_the_first_word_and_the_line_is_filled(self):
        out, stats = self._rescue(self.SHORT_FIRST, None)
        assert out[4]["source"] == SOURCE_FILL
        assert stats["n_realigned"] == 0 and stats["guard_lifted_line_ids"] == []

    def test_a_first_word_that_outlasts_the_previous_line_is_trimmed_unless_heard(self):
        long_first = (("ee", 7.3, 8.6), ("ff", 8.6, 8.9))
        out, stats = self._rescue(long_first, None)
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == pytest.approx(8.2)
        out, stats = self._rescue(long_first, _words(("ee", 7.35, 8.0), ("ff", 8.6, 8.9)))
        assert out[4]["start"] == 7.3 and stats["guard_lifted_line_ids"] == [4]

    def test_a_re_align_the_heard_words_disagree_with_is_still_cut_as_before(self):
        far = _words(("ee", 10.35, 10.75), ("ff", 10.85, 11.65))
        out, stats = self._rescue(self.SHORT_FIRST, far)
        assert out[4]["source"] == SOURCE_FILL and stats["guard_lifted_line_ids"] == []

    def test_the_slices_lead_in_still_bounds_a_confirmed_re_align(self):
        # Dragged back to 6.8, before the 7.0 lead-in: cut to it, though not to line 3's end.
        dragged = (("ee", 6.8, 7.7), ("ff", 7.8, 8.6))
        out, stats = self._rescue(dragged, _words(("ee", 6.85, 7.7), ("ff", 7.85, 8.65)))
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == pytest.approx(7.0)
        assert stats["guard_lifted_line_ids"] == [4]


class TestHeardAimedRetry:
    """Rule B: a line heard far from its cue is first looked for where it was heard."""

    @staticmethod
    def _sung(start: float) -> tuple[tuple[str, float, float], ...]:
        """ "ee ff gg" sung from ``start``."""
        return (
            ("ee", start, start + 0.3),
            ("ff", start + 0.4, start + 0.7),
            ("gg", start + 0.8, start + 1.1),
        )

    @staticmethod
    def _song(
        cue: tuple[float, float] = (8.0, 12.0),
        *placed: tuple[str, float, float],
        after: tuple[float, float] | None = None,
    ):
        """Four anchors plus line 4 ("ee ff gg"), cued over ``cue`` and holding ``placed``
        words; it is the song's last unless ``after`` cues a clean line 5 ("a a") over it."""
        objs, cues, lines = _anchor_lines(4)
        cues.append(cue)
        lines.append("ee ff gg")
        objs.append(_line(4, "ee ff gg", *placed))
        if after is not None:
            c0, _c1 = after
            cues.append(after)
            lines.append("a a")
            objs.append(_line(5, "a a", ("a", c0 + 0.1, c0 + 0.4), ("a", c0 + 0.5, c0 + 0.9)))
        return objs, cues, lines

    @staticmethod
    def _rescue(song, answer, heard, line=4, **kwargs):
        """``repace_bad_lines`` with a stub aligner answering ``answer(w0, w1)``; returns
        ``(out, stats, calls)`` with the ``(w0, w1)`` of every align call, which must all be
        for line ``line``."""
        calls: list[tuple[float, float]] = []

        def realign(lid, w0, w1):
            assert lid == line
            calls.append((w0, w1))
            return answer(w0, w1)

        objs, cues, lines = song
        out, stats = repace_bad_lines(
            objs, cues, lines, lines, realign=realign, heard_words=heard, **kwargs
        )
        return out, stats, calls

    def test_a_line_with_no_words_heard_4_6_s_after_its_cue_is_kept_where_it_was_heard(self):
        # Only the window around the heard words has an answer, as with a line the aligner
        # could not place in its caption (the cue-aimed slice is 7.25-10.25).
        song = self._song((8.0, 9.5))
        heard = _words(*self._sung(12.6))

        def answer(w0, w1):
            return _words(*self._sung(12.65)) if w0 > 11 else None

        out, stats, calls = self._rescue(song, answer, heard)
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 12.65
        assert calls == [(pytest.approx(11.85), pytest.approx(14.85))]
        assert stats["heard_aimed_line_ids"] == [4] and stats["heard_aimed_kept_line_ids"] == [4]
        assert stats["realigned_line_ids"] == [4] and stats["n_repaced"] == 0
        assert stats["windows_unmeasured_line_ids"] == [4]
        # Without the heard words the retry looks only in the caption, finds nothing, and the
        # line is spaced from its cue.
        out, stats, calls = self._rescue(song, answer, None)
        assert out[4]["source"] == SOURCE_FILL and len(calls) == 1
        assert stats["heard_aimed_line_ids"] == []

    def test_an_added_line_is_never_looked_for_where_it_was_heard(self):
        # The scenario above, with line 4 an added line: its words may be another line's
        # audio, so the one call is the cue-aimed slice and, finding nothing, the line is spaced.
        song = self._song((8.0, 9.5))
        heard = _words(*self._sung(12.6))

        def answer(w0, w1):
            return _words(*self._sung(12.65)) if w0 > 11 else None

        out, stats, calls = self._rescue(song, answer, heard, added_lines=[4])
        assert calls == [(7.25, 10.25)]
        assert stats["heard_aimed_line_ids"] == [] and stats["heard_aimed_kept_line_ids"] == []
        assert out[4]["source"] == SOURCE_FILL and stats["repaced_line_ids"] == [4]

    def test_a_result_the_heard_words_do_not_confirm_falls_back_to_the_cue_aimed_retry(self):
        # In the moved window the stub answers 2 s off the heard words, inside the moved span.
        def answer(w0, w1):
            return _words(*self._sung(14.6 if w0 > 11 else 8.1))

        out, stats, calls = self._rescue(self._song(), answer, _words(*self._sung(12.6)))
        assert len(calls) == 2 and calls[0][0] > 11 and calls[1][0] == 7.25
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 8.1
        assert stats["heard_aimed_line_ids"] == [4] and stats["heard_aimed_kept_line_ids"] == []
        assert stats["realigned_line_ids"] == [4]

    @pytest.mark.parametrize(
        "heard_start, tried", [(9.2, False), (9.4, False), (9.5, True), (9.6, True)]
    )
    def test_a_line_is_looked_for_where_heard_from_1_5_s_off_its_cue(self, heard_start, tried):
        out, stats, calls = self._rescue(
            self._song(), lambda w0, w1: _words(*self._sung(8.1)), _words(*self._sung(heard_start))
        )
        assert stats["heard_aimed_line_ids"] == ([4] if tried else [])
        assert len(calls) == (2 if tried else 1)
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 8.1

    def test_a_line_heard_before_its_cue_is_looked_for_there(self):
        # Cued over 12-14, heard from 9.6: the moved slice starts at 8.85, the cue's at 11.25.
        def answer(w0, w1):
            return _words(*self._sung(9.65)) if w0 < 10 else None

        out, stats, calls = self._rescue(self._song((12.0, 14.0)), answer, _words(*self._sung(9.6)))
        assert out[4]["start"] == 9.65 and stats["heard_aimed_kept_line_ids"] == [4]
        assert len(calls) == 1

    def test_a_line_whose_first_word_was_not_heard_gets_no_heard_aimed_retry(self):
        heard = _words(*self._sung(12.6)[1:])  # "ff gg" heard, "ee" not
        out, stats, calls = self._rescue(self._song(), lambda w0, w1: None, heard)
        assert stats["n_heard_lines"] == 1 and stats["heard_aimed_line_ids"] == []
        assert calls == [(7.25, 12.75)]

    def test_a_line_in_a_run_not_heard_in_full_gets_no_heard_aimed_retry(self):
        # Lines 4 and 5 have the same words; one "ee ff gg" was heard, 2.6 s past line 5's
        # cue. It cannot say which line it was, so no re-align there could be confirmed.
        objs, cues, lines = self._song((8.0, 9.5), *self._sung(8.1))
        cues.append((10.0, 11.5))
        lines.append("ee ff gg")
        objs.append(_line(5, "ee ff gg"))
        out, stats, calls = self._rescue(
            (objs, cues, lines), lambda w0, w1: None, _words(*self._sung(12.6)), line=5
        )
        assert stats["n_heard_lines"] == 1 and stats["heard_aimed_line_ids"] == []
        assert calls == [(pytest.approx(9.25), pytest.approx(12.25))]
        assert out[5]["source"] == SOURCE_FILL

    def test_without_an_aligner_nothing_is_tried_where_heard(self):
        objs, cues, lines = self._song()
        out, stats = repace_bad_lines(
            objs, cues, lines, lines, realign=None, heard_words=_words(*self._sung(12.6))
        )
        assert stats["heard_aimed_line_ids"] == [] and out[4]["source"] == SOURCE_FILL

    def test_the_song_s_last_line_looks_for_its_singing_end_from_the_moved_span(self):
        env = _env(17.0, [(12.6, 15.2)])
        out, stats, calls = self._rescue(
            self._song((8.0, 9.5)),
            lambda w0, w1: _words(*self._sung(12.65)),
            _words(*self._sung(12.6)),
            env=env,
        )
        assert len(calls) == 1
        w0, w1 = calls[0]
        # The stem's last sung frame + the pad, not the caption's 9.5 + the pad.
        assert w0 == pytest.approx(11.85) and w1 == pytest.approx(15.95, abs=0.03)
        assert stats["windows_widened_line_ids"] == [4]
        assert out[4]["start"] == 12.65

    def test_a_result_outside_the_moved_span_is_refused_though_the_heard_words_confirm_it(self):
        # Moved span 12.6-13.6; the result ends at 14.6, past its slack, yet every start is
        # within 1 s of the heard words'.
        def answer(w0, w1):
            return _words(*self._sung(13.5)) if w0 > 11 else None

        out, stats, calls = self._rescue(self._song((8.0, 9.0)), answer, _words(*self._sung(12.6)))
        assert len(calls) == 2 and stats["heard_aimed_kept_line_ids"] == []
        assert out[4]["source"] == SOURCE_FILL and out[4]["start"] == 8.0

    def test_the_start_bound_follows_the_moved_span(self):
        # Dragged back to 11.9, before the moved slice's lead-in (12.1, the cue's 8.0 + 4.6
        # - 0.5): cut to it.
        dragged = _words(("ee", 11.9, 12.7), ("ff", 12.8, 13.1), ("gg", 13.2, 13.5))
        out, stats, _ = self._rescue(
            self._song(), lambda w0, w1: dragged if w0 > 11 else None, _words(*self._sung(12.6))
        )
        assert out[4]["start"] == pytest.approx(12.1)
        assert stats["heard_aimed_kept_line_ids"] == [4]

    def test_a_partial_line_on_its_cue_is_replaced_by_the_re_align_where_it_was_heard(self):
        song = self._song((8.0, 9.5), ("ee", 8.0, 8.3), ("ff", 8.4, 8.7))
        heard = _words(*self._sung(12.6))

        def three(w0, w1):
            return _words(*self._sung(12.65)) if w0 > 11 else None

        def two(w0, w1):
            return _words(*self._sung(12.65)[:2]) if w0 > 11 else None

        out, stats, calls = self._rescue(song, three, heard)
        assert out[4]["source"] == SOURCE_REALIGN and out[4]["start"] == 12.65
        assert stats["heard_aimed_kept_line_ids"] == [4]
        # A heard-aimed result that times no more words than the line has is no gain.
        out, stats, calls = self._rescue(song, two, heard)
        assert len(calls) == 2 and stats["heard_aimed_kept_line_ids"] == []
        assert out[4]["source"] == SOURCE and out[4]["start"] == 8.0

    @pytest.mark.parametrize(
        "dragged_start, start, lifted",
        [
            # 1.2 s off the heard start: not confirmed as returned, so cut to line 4's end.
            (8.2, 9.4, []),
            # 0.45 s off: confirmed as returned, so kept untrimmed and listed as freed.
            (8.95, 8.95, [5]),
        ],
    )
    def test_a_line_heard_early_is_still_held_to_the_previous_line_unless_confirmed(
        self, dragged_start, start, lifted
    ):
        # Line 4's caption ends 1.1 s past where line 5 was heard to start but 0.5 s before
        # line 5's own caption: the two are not sung over each other, whatever the move.
        objs, cues, lines = _anchor_lines(4)
        cues += [(8.0, 10.5), (11.0, 13.0)]
        lines += ["bb cc dd", "ee ff gg"]
        objs += [
            _line(4, "bb cc dd", ("bb", 8.0, 8.3), ("cc", 8.4, 8.7), ("dd", 8.8, 9.4)),
            _line(5, "ee ff gg"),
        ]
        heard = _words(("bb", 8.0, 8.3), ("cc", 8.4, 8.7), ("dd", 8.8, 9.1), *self._sung(9.4))
        # The aligner drags the first word back onto line 4's last word.
        dragged = _words(("ee", dragged_start, 9.7), ("ff", 9.8, 10.1), ("gg", 10.2, 10.5))
        out, stats, calls = self._rescue(
            (objs, cues, lines), lambda w0, w1: dragged if w0 < 10 else None, heard, line=5
        )
        assert len(calls) == 1 and stats["heard_aimed_kept_line_ids"] == [5]
        assert out[5]["source"] == SOURCE_REALIGN
        assert out[5]["start"] == pytest.approx(start)
        assert stats["guard_lifted_line_ids"] == lifted

    def test_a_heard_aimed_line_with_a_line_after_it_looks_for_its_singing_end_from_the_moved_span(
        self,
    ):
        # Cued 8.0-9.5, heard from 12.6 (moved span 12.6-14.1), the next line cued at 16. The
        # note is held to 15.2: found from the moved span, missed from the cue's, whose
        # quiet stretch (15.2-16) lies more than 4 s past the caption.
        env = _env(20.0, [(0, 7.0), (12.6, 15.2), (16.0, 17.0)])
        held = _words(("ee", 12.65, 13.0), ("ff", 13.1, 13.5), ("gg", 13.6, 15.0))
        song = self._song((8.0, 9.5), after=(16.0, 17.0))
        out, stats, calls = self._rescue(
            song, lambda w0, w1: held, _words(*self._sung(12.6)), env=env, duration=20.0
        )
        (w0, w1) = calls[0]
        assert len(calls) == 1 and w0 == pytest.approx(11.85)
        assert w1 == pytest.approx(15.6, abs=0.03)
        assert stats["windows_widened_line_ids"] == [4]
        assert stats["heard_aimed_kept_line_ids"] == [4]
        assert out[4]["start"] == 12.65 and out[4]["end"] == 15.0
        assert out[5] == song[0][5]


class TestRescueWindow:
    """A line missing words is re-aligned over a window out to where its own singing stops."""

    def _song(self, next_cue: tuple[float, float] | None = None):
        """Four anchors, line 4 ("ee ff gg", cue 8-9) timed only in part, and optionally a
        clean line 5 after it."""
        objs, cues, lines = _anchor_lines(4)
        cues.append((8.0, 9.0))
        lines.append("ee ff gg")
        objs.append(_line(4, "ee ff gg", ("ee", 8.0, 8.3), ("ff", 8.4, 8.8)))
        if next_cue is not None:
            c0, _c1 = next_cue
            cues.append(next_cue)
            lines.append("hh ii")
            objs.append(_line(5, "hh ii", ("hh", c0 + 0.1, c0 + 0.4), ("ii", c0 + 0.5, c0 + 0.9)))
        return objs, cues, lines

    @staticmethod
    def _window(song, env=None, duration=None) -> tuple[float, float]:
        """The ``(w0, w1)`` the re-align of line 4 is handed."""
        calls = []

        def realign(lid, w0, w1):
            calls.append((lid, w0, w1))
            return None

        objs, cues, lines = song
        repace_bad_lines(objs, cues, lines, lines, realign=realign, env=env, duration=duration)
        assert [lid for lid, *_ in calls] == [4]
        return calls[0][1:]

    def test_without_an_envelope_the_window_is_the_cue_padded(self):
        assert self._window(self._song((14.0, 15.0))) == (7.25, 9.75)

    def test_a_hold_into_silence_ends_the_window_a_pad_into_the_silence(self):
        env = _env(16.0, [(8.3, 10.6), (14.2, 15.0)])
        window = self._window(self._song((14.0, 15.0)), env)
        assert window == pytest.approx((7.25, 11.35), abs=0.03)  # the hold's end + the pad

    def test_singing_straight_into_the_next_caption_ends_the_window_at_its_start(self):
        # The 0.2 s breath at 9.8 is no release, so the line sang up to the next cue.
        env = _env(14.0, [(8.3, 9.8), (10.0, 12.0)])
        window = self._window(self._song((10.0, 12.0)), env)
        assert window == pytest.approx((7.25, 10.0), abs=0.03)

    def test_where_singing_stops_is_searched_on_the_audio_clock(self):
        # The audio runs 0.6 s ahead of the captions: the next line's singing starts at
        # 9.4, not at its cue's 10.0, so the window ends there and not inside it.
        objs, cues, lines = self._song((10.0, 12.0))
        anchors, _cues, _lines = _anchor_lines(4, offset=-0.6)
        objs[:4] = anchors
        env = _env(14.0, [(7.7, 9.2), (9.4, 11.4)])
        window = self._window((objs, cues, lines), env)
        assert window == pytest.approx((6.65, 9.4), abs=0.03)

    def test_a_pause_inside_the_held_line_is_not_its_end(self):
        env = _env(16.0, [(8.3, 9.3), (9.8, 10.6), (14.2, 15.0)])  # a 0.5 s pause
        window = self._window(self._song((14.0, 15.0)), env)
        assert window == pytest.approx((7.25, 11.35), abs=0.03)

    def test_a_long_breath_inside_the_line_is_not_its_end(self):
        # Quiet 9.0-10.0 is over RELEASE_QUIET_S, but "gg" is sung after it: the singing
        # stops at 11.0, in the quiet that runs into the next cue.
        env = _env(16.0, [(8.3, 9.0), (10.0, 11.0), (14.2, 15.0)])
        window = self._window(self._song((14.0, 15.0)), env)
        assert window == pytest.approx((7.25, 11.75), abs=0.03)

    def test_a_next_singer_coming_in_early_does_not_take_the_release(self):
        # The next line is sung from 11.7, 0.3 s before its cue: the quiet before it still
        # ends this line, and the window stays out of the next line's singing.
        env = _env(16.0, [(8.3, 10.6), (11.7, 13.0)])
        window = self._window(self._song((12.0, 13.0)), env)
        assert window == pytest.approx((7.25, 11.15), abs=0.03)  # the quiet's midpoint

    def test_a_blip_inside_the_release_does_not_split_it(self):
        env = _env(16.0, [(8.3, 10.6), (11.5, 11.55), (12.0, 13.0)])
        window = self._window(self._song((12.0, 13.0)), env)
        assert window == pytest.approx((7.25, 11.3), abs=0.03)

    def test_a_long_breath_inside_a_line_that_sings_into_the_next_caption(self):
        env = _env(16.0, [(8.3, 9.0), (10.0, 13.0)])
        window = self._window(self._song((12.0, 13.0)), env)
        assert window == pytest.approx((7.25, 12.0), abs=0.03)

    @pytest.mark.parametrize(
        "sung",
        [
            [(8.3, 13.5), (20.2, 21.0)],  # stops 4.5 s past the caption
            [(8.3, 20.0)],  # never stops; the next cue is 11 s on
        ],
    )
    def test_singing_on_past_the_hold_cap_keeps_the_caption_window(self, sung):
        window = self._window(self._song((20.0, 21.0)), _env(22.0, sung))
        assert window == (7.25, 9.75)

    def test_a_line_that_stopped_before_its_caption_ended_keeps_the_caption_window(self):
        env = _env(16.0, [(8.3, 8.6), (14.2, 15.0)])
        assert self._window(self._song((14.0, 15.0)), env) == (7.25, 9.75)

    def test_a_silent_envelope_has_no_singing_to_measure(self):
        assert self._window(self._song((14.0, 15.0)), _env(16.0, [])) == (7.25, 9.75)

    def test_an_envelope_ending_before_the_next_cue_falls_back(self):
        env = _env(10.0, [(8.3, 10.0)])
        assert self._window(self._song((14.0, 15.0)), env) == (7.25, 9.75)

    def test_a_next_line_starting_before_this_one_ends_leaves_nothing_to_measure(self):
        env = _env(14.0, [(8.3, 12.0)])
        assert self._window(self._song((8.2, 12.0)), env) == (7.25, 9.75)

    def test_the_last_line_reaches_a_long_final_hold(self):
        # Past the 4 s hold cap and through a 1.2 s pause: nothing follows to take the audio.
        env = _env(20.0, [(8.3, 12.0), (13.2, 15.0)])
        window = self._window(self._song(), env, duration=20.0)
        assert window == pytest.approx((7.25, 15.75), abs=0.03)

    def test_a_final_hold_to_the_end_of_the_audio_stops_at_the_duration(self):
        env = _env(12.0, [(8.3, 12.0)])
        assert self._window(self._song(), env, duration=12.0) == pytest.approx((7.25, 12.0))

    def test_a_held_tail_inside_the_window_is_kept(self):
        env = _env(16.0, [(8.3, 10.6), (14.2, 15.0)])
        objs, cues, lines = self._song((14.0, 15.0))
        held = _words(("ee", 8.0, 8.3), ("ff", 8.4, 8.8), ("gg", 9.8, 10.6))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: held, env=env)
        assert out[4]["source"] == SOURCE_REALIGN
        assert [w["word"] for w in out[4]["words"]] == ["ee", "ff", "gg"]
        assert stats["n_realigned"] == 1 and stats["n_guessed_words"] == 0
        assert stats["n_windows"] == 1 and stats["windows_widened_line_ids"] == [4]
        assert stats["windows_unmeasured_line_ids"] == []

    def test_the_same_tail_overruns_the_caption_window_without_an_envelope(self):
        # The check aims at the window the slice was cut to, so only a measured hold passes.
        objs, cues, lines = self._song((14.0, 15.0))
        held = _words(("ee", 8.0, 8.3), ("ff", 8.4, 8.8), ("gg", 9.8, 10.6))
        out, stats = repace_bad_lines(objs, cues, lines, lines, realign=lambda *_: held)
        assert out[4]["source"] == SOURCE
        assert stats["n_realigned"] == 0 and stats["n_guessed_words"] == 1
        assert stats["windows_widened_line_ids"] == [] and stats["windows_unmeasured_line_ids"] == [
            4
        ]


class TestFitOffset:
    def test_prefers_full_coverage_anchors(self):
        # Four full-coverage lines aligned +0.5 late; four partial lines whose
        # dropped first word makes them start +2.0 late. With align_lines the
        # partials are excluded from the fit; without, they drag the median.
        cues = [(2.0 * i, 2.0 * i + 1.0) for i in range(8)]
        lines = ["a b"] * 8
        objs = []
        for i in range(4):
            c0 = cues[i][0]
            objs.append(_line(i, "a b", ("a", c0 + 0.5, c0 + 0.8), ("b", c0 + 0.9, c0 + 1.2)))
        for i in range(4, 8):
            c0 = cues[i][0]
            objs.append(_line(i, "a b", ("b", c0 + 2.0, c0 + 2.3)))
        assert fit_offset(objs, cues, lines) == 0.5
        assert fit_offset(objs, cues) == pytest.approx(1.25)

    def test_zero_when_too_few_anchors(self):
        cues = [(0.0, 1.0)]
        objs = [_line(0, "a", ("a", 0.4, 0.7))]
        assert fit_offset(objs, cues, ["a"]) == 0.0


def _stub_aligner(words_for):
    """Injectable slice_align that records its calls and returns ``words_for``."""
    calls: list[tuple] = []

    def slice_align(t0, t1, text, label):
        calls.append((t0, t1, text, label))
        return words_for(t0, t1, text, label)

    slice_align.calls = calls
    return slice_align


# Four "a a" lines at cues 1 s apart -> a single section (gaps < SECTION_GAP_S).
_SONG_CUES = [(0.0, 1.0), (2.0, 3.0), (4.0, 5.0), (6.0, 7.0)]
_SONG_LINES = ["a a", "a a", "a a", "a a"]


def _on_cue_words(shift: float = 0.0) -> list[dict]:
    """Two words per line placed inside each (shifted) cue span."""
    return _words(
        *[
            (tok, c0 + shift + 0.5 * k, c0 + shift + 0.5 * k + 0.4)
            for c0, _c1 in _SONG_CUES
            for k, tok in enumerate(("a", "a"))
        ]
    )


class TestAlignSong:
    """The cue-align driver: sectioning, offset re-section, and re-pace, with
    the forced aligner injected so the orchestration is exercised purely."""

    def test_clean_song_uses_aligned_words_one_pass(self):
        aligner = _stub_aligner(lambda *_: _on_cue_words())
        objs, stats, _inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 8.0, aligner
        )

        assert [o["line_id"] for o in objs] == [0, 1, 2, 3]
        assert all(o["source"] == SOURCE for o in objs)
        assert stats["n_sections"] == 1
        assert stats["resectioned"] is False
        assert stats["repace"]["n_repaced"] == 0
        assert stats["repace"]["n_realigned"] == 0
        # One section pass, no per-line rescue; label names the section.
        assert len(aligner.calls) == 1
        assert "section" in aligner.calls[0][3]
        assert aligner.calls[0][1] == 7.75  # the caption tail

    def test_a_slice_the_aligner_gave_up_on_is_named_apart_from_a_check_that_refused_one(self):
        def words_for(t0, t1, text, label):
            if "section" in label:
                return _on_cue_words()[:-1]  # the last line's last word untimed: a rescue follows
            return None  # the aligner fails on the re-align

        _objs, stats, inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 8.0, _stub_aligner(words_for)
        )

        assert stats["aligner_failed"] == ["line 3"]
        assert [r["words"] for r in inputs["realigns"]] == [None]

    def test_a_clean_song_has_no_aligner_failures(self):
        _objs, stats, _inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 8.0, _stub_aligner(lambda *_: _on_cue_words())
        )

        assert stats["aligner_failed"] == []

    def test_an_envelope_leaves_the_section_window_on_the_caption(self):
        # The last line is held to 9.0, two seconds past its cue: only a rescue follows it.
        aligner = _stub_aligner(lambda *_: _on_cue_words())
        env = _env(12.0, [(0.0, 9.0)])
        _objs, stats, _inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 12.0, aligner, env=env
        )

        assert len(aligner.calls) == 1
        assert aligner.calls[0][1] == 7.75
        assert "edges" not in stats

    def test_a_tail_the_section_align_missed_is_realigned_out_to_the_held_note(self):
        def words_for(t0, t1, text, label):
            if "section" in label:
                return _on_cue_words()[:-1]  # the last line's last word untimed
            return _words(("a", 6.0, 6.4), ("a", 8.5, 9.4))

        aligner = _stub_aligner(words_for)
        env = _env(12.0, [(0.0, 9.0)])
        objs, stats, _inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 12.0, aligner, env=env
        )

        # The section ended at its caption (7.75); the line's own window runs out to the
        # note's end plus the pad.
        assert aligner.calls[0][1] == 7.75
        assert aligner.calls[1][:2] == pytest.approx((5.25, 9.75), abs=0.03)
        assert objs[3]["source"] == SOURCE_REALIGN
        assert objs[3]["end"] == pytest.approx(9.4)
        assert stats["repace"]["n_realigned"] == 1

    def test_the_rescues_inputs_come_back_with_the_song(self):
        held = _words(("a", 6.0, 6.4), ("a", 8.5, 9.4))

        def words_for(t0, t1, text, label):
            return _on_cue_words()[:-1] if "section" in label else held

        aligner = _stub_aligner(words_for)
        env = _env(12.0, [(0.0, 9.0)])
        objs, _stats, inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 12.0, aligner, env=env
        )

        assert inputs["spans"] == _SONG_CUES
        # The section's lines as they came out of the align: line 3 still a word short.
        assert [o["line_id"] for o in inputs["sections"]] == [0, 1, 2, 3]
        assert [len(o["words"]) for o in inputs["sections"]] == [2, 2, 2, 1]
        assert all(o["source"] == SOURCE for o in inputs["sections"])
        assert objs[3]["source"] == SOURCE_REALIGN and len(objs[3]["words"]) == 2
        (realign,) = inputs["realigns"]
        assert realign["line_id"] == 3
        assert (realign["w0"], realign["w1"]) == aligner.calls[1][:2]
        assert realign["words"] == held

    def test_a_failed_realign_is_recorded_as_none(self):
        aligner = _stub_aligner(lambda *_: None)
        _objs, _stats, inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 8.0, aligner
        )

        assert [r["line_id"] for r in inputs["realigns"]] == [0, 1, 2, 3]
        assert all(r["words"] is None for r in inputs["realigns"])
        assert [o["words"] for o in inputs["sections"]] == [[], [], [], []]

    def test_the_returned_inputs_are_copies(self):
        held = _words(("a", 6.0, 6.4), ("a", 8.5, 9.4))

        def words_for(t0, t1, text, label):
            return _on_cue_words()[:-1] if "section" in label else held

        aligner = _stub_aligner(words_for)
        env = _env(12.0, [(0.0, 9.0)])
        objs, _stats, inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 12.0, aligner, env=env
        )
        objs[0]["words"][0]["start"] = 99.0  # a caller editing its lines must not change the record
        held[0]["start"] = 99.0

        assert inputs["sections"][0]["words"][0]["start"] == 0.0
        assert inputs["realigns"][0]["words"][0]["start"] == 6.0

    def test_large_display_lead_triggers_resection(self):
        # Aligner reports every line ~1.5 s late (> SECTION_PAD_S): the driver
        # re-sections once on offset-shifted cues, after which the words match.
        aligner = _stub_aligner(lambda *_: _on_cue_words(shift=1.5))
        objs, stats, inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 12.0, aligner
        )

        assert stats["resectioned"] is True
        assert stats["offset_s"] == pytest.approx(1.5, abs=0.05)
        # The rescue ran on the shifted cues, so those are the ones recorded.
        shifted = [(c0 + 1.5, c1 + 1.5) for c0, c1 in _SONG_CUES]
        assert inputs["spans"] == [pytest.approx(span, abs=0.05) for span in shifted]
        # Two section passes (initial + re-section), no per-line rescue needed.
        assert len(aligner.calls) == 2
        assert all(o["source"] == SOURCE for o in objs)

    def test_unplaceable_section_repaces_from_cues(self):
        # Aligner can place nothing: every line is rescued by a per-line realign
        # (also None) and then filled from its cue span.
        aligner = _stub_aligner(lambda *_: None)
        objs, stats, _inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, 8.0, aligner
        )

        assert all(o["source"] == SOURCE_FILL for o in objs)
        assert stats["repace"]["n_repaced"] == 4
        # One section pass + one per-line realign attempt for each of 4 lines.
        assert len(aligner.calls) == 1 + 4
        assert any("line" in c[3] for c in aligner.calls)

    def test_unreadable_duration_still_produces_output(self):
        # duration=None (stem duration unreadable) must not crash; the fill
        # windows simply lose their audio-end clamp.
        aligner = _stub_aligner(lambda *_: None)
        objs, stats, _inputs, _lines = align_song(
            _SONG_CUES, _SONG_LINES, _SONG_LINES, None, aligner
        )

        assert [o["line_id"] for o in objs] == [0, 1, 2, 3]
        assert all(o["source"] == SOURCE_FILL for o in objs)


# Five lines in two sections: lines 0-2 (gaps of 1 s) and lines 3-4, 4 s later.
_B_LINES = ["hold me now", "never let go", "stay with me", "take my hand", "walk away"]
_B_CUES = [(0.0, 2.0), (3.0, 5.0), (6.0, 8.0), (12.0, 14.0), (15.0, 17.0)]


def _at(start: float, n: int) -> list[tuple[float, float]]:
    """``n`` words from ``start``, 0.5 s apart and 0.4 s long."""
    return [(start + 0.5 * k, start + 0.5 * k + 0.4) for k in range(n)]


def _sung(shift: float = 0.0, **over) -> dict:
    """Each line of the song sung at its cue (``shift`` s late), by its text; ``over`` adds
    or replaces lines, a list of word spans or a function of the window ``(t0, t1)``."""
    script = {line: _at(cue[0] + shift, len(line.split())) for line, cue in zip(_B_LINES, _B_CUES)}
    return script | {k.replace("_", " "): v for k, v in over.items()}


def _singer(script: dict):
    """A slice_align stub that sings each line of the text as ``script`` says and drops the
    lines it holds nothing for, as the aligner drops what it cannot time."""

    def words_for(_t0, _t1, text, _label):
        words = []
        for line in text.split("\n"):
            spec = script.get(line)
            spans = spec(_t0, _t1) if callable(spec) else spec
            words += [
                {"word": tok, "start": s, "end": e}
                for tok, (s, e) in zip(line.split(), spans or ())
            ]
        return words or None

    return _stub_aligner(words_for)


def _backing_run(script, parens=(), heard=(), **kwargs):
    aligner = _singer(script)
    lines = list(_B_LINES)
    objs, stats, inputs, timed = align_song(
        list(_B_CUES), lines, list(lines), 20.0, aligner, heard_words=heard, parens=parens, **kwargs
    )
    return SimpleNamespace(objs=objs, stats=stats, inputs=inputs, timed=timed, aligner=aligner)


def _echo(index: int, span: tuple[float, float], before: int, text: str = "oh, oh") -> ParenCue:
    """A cue of only ``(text)``, captioned between lines, to go before line ``before``."""
    return ParenCue(index, span, False, before, (ParenGroup(text, 0),))


def _inline(index: int, line: int, at: int, text: str) -> ParenCue:
    return ParenCue(index, _B_CUES[line], True, line, (ParenGroup(text, at),))


_ECHO_SPAN = (5.2, 5.8)  # between lines 1 and 2, touching neither


class TestAlignSongBacking:
    """Kept backing vocals join the song's lines and are timed with them."""

    def test_no_parens_no_transcript_or_nothing_kept_is_the_song_as_before(self):
        base = _backing_run(_sung())
        stage_direction = _echo(2, _ECHO_SPAN, 2, "upbeat music")
        sung = _echo(2, _ECHO_SPAN, 2)
        for parens, heard in [
            ([stage_direction], []),  # judged and dropped
            ([sung], None),  # no transcript: not judged
            ([], []),
        ]:
            run = _backing_run(_sung(), parens, heard)
            assert run.objs == base.objs
            assert run.aligner.calls == base.aligner.calls
            assert run.timed == (_B_LINES, _B_LINES)
            assert run.inputs == base.inputs
            assert {k: v for k, v in run.stats.items() if k != "backing"} == base.stats
        assert "backing" not in _backing_run(_sung(), [sung], None).stats
        dropped = _backing_run(_sung(), [stage_direction], []).stats["backing"]
        assert dropped["groups"][0]["verdict"] == "not_heard"
        assert dropped["groups"][0]["line_id"] is None and "old_line_ids" not in dropped

    def test_an_inline_keep_sends_only_its_section_back_with_the_echo_words_bare(self):
        base = _backing_run(_sung())
        hey = _inline(5, 4, 2, "hey")
        run = _backing_run(
            _sung(**{"walk_away_hey": _at(15.0, 3)}),
            [hey],
            [{"word": "hey", "start": 16.0, "end": 16.4}],
        )

        # Two section calls as before, then the second section again on its unchanged window.
        window = base.aligner.calls[1][:2]
        assert [c[:3] for c in run.aligner.calls] == [
            base.aligner.calls[0][:3],
            base.aligner.calls[1][:3],
            (*window, "take my hand\nwalk away hey"),
        ]
        assert run.objs[:3] == base.objs[:3]
        assert run.objs[4]["text"] == "walk away (hey)"
        assert [w["word"] for w in run.objs[4]["words"]] == ["walk", "away", "hey"]
        assert run.objs[4]["source"] == SOURCE
        assert run.timed == (
            [*_B_LINES[:4], "walk away (hey)"],
            [*_B_LINES[:4], "walk away hey"],
        )
        backing = run.stats["backing"]
        assert backing["old_line_ids"] == [0, 1, 2, 3, 4] and backing["aligned_sections"] == [
            [3, 4]
        ]
        assert backing["groups"][0]["line_id"] == 4 and backing["groups"][0]["tokens"] == [2, 3]
        assert "rescue_offset" in run.inputs

    def test_a_failed_section_re_align_keeps_the_first_pass_words_of_lines_that_gained_none(self):
        base = _backing_run(_sung())
        sing = _singer(_sung(**{"walk_away_hey": _at(15.0, 3)}))
        aligner = _stub_aligner(
            lambda t0, t1, text, label: (
                None if text == "take my hand\nwalk away hey" else sing(t0, t1, text, label)
            )
        )
        lines = list(_B_LINES)
        objs, stats, _inputs, _timed = align_song(
            list(_B_CUES),
            lines,
            list(lines),
            20.0,
            aligner,
            heard_words=[{"word": "hey", "start": 16.0, "end": 16.4}],
            parens=[_inline(5, 4, 2, "hey")],
        )

        assert aligner.calls[2][2] == "take my hand\nwalk away hey"
        assert objs[3] == base.objs[3]  # gained nothing: the first pass's line, not re-aligned
        assert not any(call[2] == "take my hand" for call in aligner.calls)
        # The line that gained went to the rescue with no words, which timed it alone.
        assert [w["word"] for w in objs[4]["words"]] == ["walk", "away", "hey"]
        assert objs[4]["text"] == "walk away (hey)"
        assert stats["backing"]["aligned_sections"] == [[3, 4]]

    def test_a_paren_only_keep_inside_a_section_is_one_line_call_and_no_section_call(self):
        base = _backing_run(_sung())
        run = _backing_run(
            _sung(**{"oh,_oh": [(5.25, 5.45), (5.5, 5.7)]}), [_echo(2, _ECHO_SPAN, 2)]
        )

        assert run.aligner.calls[:2] == base.aligner.calls
        (call,) = run.aligner.calls[2:]
        assert call[2] == "oh, oh" and call[3] == "line 2"
        assert call[:2] == pytest.approx((5.2 - 0.75, 5.8 + 0.75))
        echo = run.objs[2]
        assert (echo["line_id"], echo["text"], echo["source"]) == (2, "(oh, oh)", SOURCE_REALIGN)
        assert [w["word"] for w in echo["words"]] == ["oh,", "oh"]
        # The lines after it are the same lines, renumbered.
        for new, old in [(3, 2), (4, 3), (5, 4)]:
            assert run.objs[new] == {**base.objs[old], "line_id": new}
        assert run.stats["backing"]["old_line_ids"] == [0, 1, None, 2, 3, 4]
        assert run.stats["backing"]["aligned_sections"] == []
        assert run.stats["backing"]["groups"][0]["tokens"] == [0, 2]

    def test_the_rescue_is_given_the_added_line_with_no_words_and_the_lead(self):
        run = _backing_run(
            _sung(**{"oh,_oh": [(5.25, 5.45), (5.5, 5.7)]}), [_echo(2, _ECHO_SPAN, 2)]
        )

        assert [len(o["words"]) for o in run.inputs["sections"]] == [3, 3, 0, 3, 3, 2]
        assert run.inputs["sections"][2]["text"] == "(oh, oh)"
        assert run.inputs["spans"][2] == _ECHO_SPAN and len(run.inputs["spans"]) == 6
        assert run.inputs["rescue_offset"] == 0.0
        assert [r["line_id"] for r in run.inputs["realigns"]] == [2]
        assert run.stats["repace"]["realigned_line_ids"] == [2]

    def test_a_paren_only_keep_in_the_gap_between_two_sections_merges_neither(self):
        base = _backing_run(_sung())
        run = _backing_run(
            _sung(**{"oh,_oh": [(9.6, 9.8), (10.0, 10.2)]}), [_echo(2, (9.5, 10.5), 3)]
        )

        assert run.aligner.calls[:2] == base.aligner.calls  # both windows as before
        assert [c[3] for c in run.aligner.calls[2:]] == ["line 3"]
        assert run.objs[:3] == base.objs[:3]
        assert run.objs[3]["text"] == "(oh, oh)"
        assert [o["line_id"] for o in run.objs[4:]] == [4, 5]
        assert run.stats["backing"]["old_line_ids"] == [0, 1, 2, None, 3, 4]
        assert run.stats["n_sections"] == 2

    def test_an_added_line_the_aligner_gives_nothing_for_is_paced_across_its_cue(self):
        run = _backing_run(_sung(), [_echo(2, _ECHO_SPAN, 2)])

        echo = run.objs[2]
        assert echo["source"] == SOURCE_FILL
        assert echo["start"] == pytest.approx(5.2) and echo["end"] <= 5.8 + 1e-6
        assert [w["word"] for w in echo["words"]] == ["oh,", "oh"]

    def test_an_added_line_that_starts_on_the_line_before_is_cut_to_start_after_it(self):
        script = _sung(
            never_let_go=[(3.0, 3.4), (3.5, 3.9), (4.9, 5.3)],
            **{"oh,_oh": [(5.0, 5.5), (5.55, 5.75)]},
        )
        run = _backing_run(script, [_echo(2, _ECHO_SPAN, 2)])

        assert run.objs[1]["end"] == 5.3
        assert run.objs[2]["source"] == SOURCE_REALIGN
        assert run.objs[2]["start"] == pytest.approx(5.3)

    def test_an_added_line_heard_two_seconds_before_its_cue_is_aimed_at_its_cue_only(self):
        # The transcript has the echo's words 2 s before its cue, and the aligner would time
        # them there; the line is still looked for in its own cue window and nowhere else.
        heard = [
            {"word": "oh", "start": 3.2, "end": 3.4},
            {"word": "oh", "start": 3.5, "end": 3.7},
        ]
        script = _sung(
            **{
                "oh,_oh": lambda t0, _t1: (
                    [(3.25, 3.45), (3.5, 3.7)] if t0 < 4 else [(5.25, 5.45), (5.5, 5.7)]
                )
            }
        )
        run = _backing_run(script, [_echo(2, _ECHO_SPAN, 2)], heard)

        assert [c[:2] for c in run.aligner.calls[2:]] == [pytest.approx((4.45, 6.55))]
        assert run.stats["repace"]["heard_aimed_line_ids"] == []
        assert run.objs[2]["source"] == SOURCE_REALIGN and run.objs[2]["start"] == 5.25

    def test_an_unheard_row_repeating_its_lead_leaves_the_lead_its_heard_words(self):
        # The lead is cued at 10 and sung at 13; an edited sheet's unheard row of the same
        # words is cued over it and must not be dealt the words heard at 13.
        lines = ["hold me now", "never let go"]
        cues = [(0.0, 2.0), (10.0, 12.4)]
        script = {
            "hold me now": _at(0.0, 3),
            "never let go": lambda t0, _t1: _at(13.0, 3) if t0 > 11 else None,
        }
        heard = _words(("never", 13.0, 13.4), ("let", 13.5, 13.9), ("go", 14.0, 14.4))
        row = ParenCue(1, (10.5, 12.5), False, 2, (ParenGroup("never let go", 0),))

        def run(parens):
            return align_song(
                cues,
                lines,
                list(lines),
                20.0,
                _singer(script),
                heard_words=heard,
                parens=parens,
                keep_all_parens=True,
            )

        without, *_ = run([])
        objs, stats, *_ = run([row])

        assert stats["backing"]["groups"][0]["verdict"] == "edited"
        assert objs[1] == without[1]
        assert (objs[1]["start"], objs[1]["source"]) == (13.0, SOURCE_REALIGN)
        assert (objs[2]["start"], objs[2]["source"]) == (10.5, SOURCE_FILL)

    def test_an_unheard_row_between_identical_leads_leaves_their_run_and_slacks(self):
        # The section align puts both leads on the first one's audio; only the containment
        # asked of a run of identical lines sends the second back to the aligner. Only one
        # of the two is heard, so neither is looked for where heard.
        lines = ["hold me now", "hold me now"]
        cues = [(3.0, 4.6), (6.0, 7.6)]
        script = {"hold me now": lambda t0, _t1: _at(3.0 if t0 < 3 else 6.0, 3)}
        heard = _words(("hold", 9.0, 9.4), ("me", 9.5, 9.9), ("now", 10.0, 10.4))
        row = ParenCue(1, (4.8, 5.4), False, 1, (ParenGroup("all right", 0),))

        def run(parens):
            return align_song(
                cues,
                lines,
                list(lines),
                20.0,
                _singer(script),
                heard_words=heard,
                parens=parens,
                keep_all_parens=True,
            )

        without, without_stats, *_ = run([])
        objs, stats, *_ = run([row])

        assert stats["backing"]["groups"][0]["verdict"] == "edited"
        assert [objs[0], objs[2]] == [without[0], {**without[1], "line_id": 2}]
        assert (objs[2]["start"], objs[2]["source"]) == (6.0, SOURCE_REALIGN)
        assert stats["repace"]["heard_aimed_line_ids"] == []
        assert without_stats["repace"]["heard_aimed_line_ids"] == []

    def test_the_rescue_keeps_the_lead_of_todays_lines_though_the_regained_section_would_move_it(
        self,
    ):
        # Lines 2-4 are 0.4 s late, so the lead is 0.4 s. Their section aligned again with the
        # echo comes back on time, and a lead fitted on those lines would be 0.0.
        late = _sung()
        for line, cue in list(zip(_B_LINES, _B_CUES))[2:]:
            late[line] = _at(cue[0] + 0.4, len(line.split()))
        late["walk away hey"] = _at(15.0, 3)
        run = _backing_run(late, [_inline(5, 4, 2, "hey")], [])

        assert run.stats["offset_s"] == pytest.approx(0.4, abs=0.01)
        assert run.inputs["rescue_offset"] == pytest.approx(0.4, abs=0.01)
        assert run.stats["repace"]["offset_s"] == pytest.approx(0.4, abs=0.01)

    def test_a_re_sectioned_song_shifts_the_added_lines_span_with_the_others(self):
        script = _sung(shift=1.5, **{"oh,_oh": [(6.75, 6.95), (7.0, 7.2)]})
        run = _backing_run(script, [_echo(2, _ECHO_SPAN, 2)])

        assert run.stats["resectioned"] is True
        spans = run.inputs["spans"]
        assert spans[2] == pytest.approx((5.2 + 1.5, 5.8 + 1.5))
        assert spans[3] == pytest.approx((6.0 + 1.5, 8.0 + 1.5))
        assert run.objs[2]["source"] == SOURCE_REALIGN
