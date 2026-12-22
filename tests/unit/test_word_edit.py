"""Tests for editing a cue sheet's words line by line (lib/word_edit.py)."""

import pytest
import srt

from pikaraoke.lib.library_regen import RegenError
from pikaraoke.lib.srt_cues import cue_spans_from_srt, cues_to_srt, sheet_parens
from pikaraoke.lib.word_edit import (
    EDIT_LINE_MAX_CHARS,
    STALE_MESSAGE,
    WordsCleaned,
    WordSheet,
    edited_srt,
    sheet_rows,
)

LINES = [
    "Moon over the river",
    "Carry me home",
    "Down by the old mill",
    "Carry me home",
    "Sing it again",
]
SPANS = [(1.0, 3.5), (4.0, 6.25), (7.0, 9.5), (10.0, 12.125), (13.0, 15.0)]


@pytest.fixture
def sheet():
    return WordSheet(kind="lrclib_edited", lines=list(LINES), spans=list(SPANS), edited=False)


def edit(sheet, **changed):
    """The page's boxes: the sheet's lines with the ``{index: text}`` changes."""
    boxes = list(sheet.lines)
    for index, text in changed.items():
        boxes[int(index[1:])] = text
    return boxes


class TestARefusedSave:
    @pytest.mark.parametrize(
        "original",
        [
            None,
            "Moon over the river",
            tuple(LINES),
            LINES[:-1],
            [*LINES[:-1], "Sing it once more"],
            [*LINES[:-1], 5],
        ],
        ids=["none", "text", "tuple", "shorter", "other_words", "not_text"],
    )
    def test_a_page_opened_on_other_lyrics_is_stale(self, sheet, original):
        with pytest.raises(RegenError) as refused:
            edited_srt(sheet, original, edit(sheet, l0="Moon on the river"))

        assert str(refused.value) == STALE_MESSAGE

    @pytest.mark.parametrize(
        "boxes",
        [
            None,
            "Moon on the river",
            LINES[:-1],
            [*LINES, "One more"],
            [None, *LINES[1:]],
            [["Moon"], *LINES[1:]],
        ],
        ids=["none", "text", "short", "long", "none_box", "list_box"],
    )
    def test_boxes_that_are_not_one_text_per_line_are_stale(self, sheet, boxes):
        with pytest.raises(RegenError) as refused:
            edited_srt(sheet, LINES, boxes)

        assert str(refused.value) == STALE_MESSAGE

    def test_a_line_over_the_limit_is_refused_by_its_number(self, sheet):
        boxes = edit(sheet, l2="a" * (EDIT_LINE_MAX_CHARS + 1))

        with pytest.raises(RegenError) as refused:
            edited_srt(sheet, LINES, boxes)

        assert str(refused.value) == "Line 3 is too long."

    def test_a_line_of_exactly_the_limit_is_taken(self, sheet):
        text = "a" * EDIT_LINE_MAX_CHARS

        assert text in edited_srt(sheet, LINES, edit(sheet, l2=text))

    def test_the_limit_counts_a_line_after_its_spaces_collapse(self, sheet):
        padded = "Down  " + " " * 400 + "by\nthe old mill"

        saved = edited_srt(sheet, LINES, edit(sheet, l2=padded, l0="Moon on the river"))

        assert "Down by the old mill" in saved

    def test_a_save_that_changes_nothing_is_refused(self, sheet):
        with pytest.raises(RegenError) as refused:
            edited_srt(sheet, LINES, list(LINES))

        assert str(refused.value) == "No line was changed."

    def test_a_change_of_spacing_alone_is_no_change(self, sheet):
        with pytest.raises(RegenError) as refused:
            edited_srt(sheet, LINES, edit(sheet, l1="  Carry   me\thome "))

        assert str(refused.value) == "No line was changed."

    @pytest.mark.parametrize("blank", ["", "   ", "\n\t "])
    def test_clearing_every_line_is_refused(self, sheet, blank):
        with pytest.raises(RegenError) as refused:
            edited_srt(sheet, LINES, [blank] * len(LINES))

        assert str(refused.value) == (
            "Every line is cleared. To replace the lyrics, use Repair lyrics."
        )

    def test_the_checks_run_in_order(self, sheet):
        # Stale wins over everything else wrong with the save...
        boxes = edit(sheet, l0="a" * (EDIT_LINE_MAX_CHARS + 1))
        with pytest.raises(RegenError) as stale:
            edited_srt(sheet, [*LINES[:-1], "Other"], boxes)
        assert str(stale.value) == STALE_MESSAGE

        # ...too long wins over a cleaning change...
        boxes = edit(sheet, l0="a" * (EDIT_LINE_MAX_CHARS + 1), l1="Carry me (home)")
        with pytest.raises(RegenError) as too_long:
            edited_srt(sheet, LINES, boxes)
        assert str(too_long.value) == "Line 1 is too long."

        # ...and cleared lines are dropped before the cleaning is checked.
        boxes = [""] * 4 + ["Sing it (again)"]
        with pytest.raises(WordsCleaned) as cleaned:
            edited_srt(sheet, LINES, boxes)
        assert cleaned.value.cleaned == {4: "Sing it"}


class TestACleaningChange:
    def test_parentheses_and_a_singer_label_come_back_cleaned(self, sheet):
        boxes = edit(sheet, l1="Carry me (oh oh) home", l2="MARA: Down by the old mill")

        with pytest.raises(WordsCleaned) as refused:
            edited_srt(sheet, LINES, boxes)

        assert refused.value.cleaned == {1: "Carry me home", 2: "Down by the old mill"}

    def test_a_line_that_cleans_to_nothing_comes_back_empty(self, sheet):
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(sheet, LINES, edit(sheet, l3="(la la la)", l0="Moon on the river"))

        assert refused.value.cleaned == {3: ""}

    def test_a_line_with_no_letters_cleans_to_nothing(self, sheet):
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(sheet, LINES, edit(sheet, l3="1 2 3 4"))

        assert refused.value.cleaned == {3: ""}

    def test_the_indexes_count_the_lines_cleared_before_them(self, sheet):
        boxes = ["", "", "Down by (the) old mill", "", "MARA: Sing it again"]

        with pytest.raises(WordsCleaned) as refused:
            edited_srt(sheet, LINES, boxes)

        assert refused.value.cleaned == {2: "Down by old mill", 4: "Sing it again"}

    def test_it_is_a_regen_error_for_a_caller_that_only_knows_those(self, sheet):
        with pytest.raises(RegenError):
            edited_srt(sheet, LINES, edit(sheet, l0="Moon (on) the river"))

    def test_untouched_lines_are_never_listed(self, sheet):
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(sheet, LINES, edit(sheet, l4="Sing it (again)"))

        assert list(refused.value.cleaned) == [4]


class TestASavedEdit:
    def test_every_kept_line_keeps_its_span(self, sheet):
        saved = edited_srt(sheet, LINES, edit(sheet, l0="Moon on the river", l3="Carry us home"))

        assert cue_spans_from_srt(saved) == (
            [
                "Moon on the river",
                "Carry me home",
                "Down by the old mill",
                "Carry us home",
                "Sing it again",
            ],
            SPANS,
        )

    def test_a_cleared_line_is_dropped_with_its_span(self, sheet):
        saved = edited_srt(sheet, LINES, edit(sheet, l2="", l1="Carry us home"))

        texts, spans = cue_spans_from_srt(saved)

        assert texts == ["Moon over the river", "Carry us home", "Carry me home", "Sing it again"]
        assert spans == [SPANS[0], SPANS[1], SPANS[3], SPANS[4]]

    def test_spaces_are_collapsed_in_what_is_saved(self, sheet):
        saved = edited_srt(sheet, LINES, edit(sheet, l0="  Moon   on\tthe river "))

        assert cue_spans_from_srt(saved)[0][0] == "Moon on the river"

    def test_clearing_the_last_line_drops_it_and_keeps_the_others(self, sheet):
        saved = edited_srt(sheet, LINES, edit(sheet, l2="Down by the new mill", l4=""))

        assert cue_spans_from_srt(saved) == (
            ["Moon over the river", "Carry me home", "Down by the new mill", "Carry me home"],
            SPANS[:4],
        )

    def test_a_second_edit_of_the_saved_sheet_works_the_same(self, sheet):
        texts, spans = cue_spans_from_srt(
            edited_srt(sheet, LINES, edit(sheet, l0="Moon on the river"))
        )
        again = WordSheet(kind=sheet.kind, lines=texts, spans=spans, edited=True)

        saved = edited_srt(again, texts, ["Moon on the water", *texts[1:]])

        assert cue_spans_from_srt(saved) == (["Moon on the water", *texts[1:]], SPANS)

    def test_a_label_that_sat_behind_a_tag_does_not_make_untouched_lines_refused(self):
        raw = (
            "1\n00:00:01,000 --> 00:00:03,500\n(softly) MARA: hey there\n\n"
            "2\n00:00:04,000 --> 00:00:06,250\n<i>MEN:</i> go now\n\n"
            "3\n00:00:07,000 --> 00:00:09,500\nSing it again\n"
        )
        texts, spans = cue_spans_from_srt(raw)
        sheet = WordSheet(kind="caption_edited", lines=texts, spans=spans, edited=False)
        boxes = [texts[0], texts[1], "Sing it once more"]

        saved = edited_srt(sheet, texts, boxes)

        assert texts == ["hey there", "go now", "Sing it again"]
        assert cue_spans_from_srt(saved) == (boxes, spans)

    def test_a_song_typed_in_capitals_edits_as_cleaned_sentence_case(self):
        capitals = cues_to_srt(
            ["MOON OVER THE RIVER", "CARRY ME HOME", "DOWN BY THE OLD MILL"], SPANS[:3]
        )
        texts, spans = cue_spans_from_srt(capitals)
        sheet = WordSheet(kind="caption_edited", lines=texts, spans=spans, edited=False)

        saved = edited_srt(sheet, texts, ["Moon over the river", "Carry us home", texts[2]])

        assert cue_spans_from_srt(saved) == (
            ["Moon over the river", "Carry us home", "Down by the old mill"],
            SPANS[:3],
        )


# A sheet whose regen judges parentheses, as the page opens it: one line with an inline kept
# group, one paren-only row, then ordinary lines.
BACKED = ["Moon (oh) over the river", "(la la la)", "Carry me home", "Down by the old mill"]
BACKED_SPANS = [(1.0, 3.5), (3.5, 4.0), (4.0, 6.25), (7.0, 9.5)]


@pytest.fixture
def backed():
    return WordSheet(
        kind="lrclib_edited",
        lines=list(BACKED),
        spans=list(BACKED_SPANS),
        edited=False,
        keeps_groups=True,
    )


def groups_of(saved):
    """Every group of the saved sheet as (cue, text, inline, at), as the regen reads it."""
    return [
        (cue.index, group.text, cue.inline, group.at)
        for cue in sheet_parens(saved)
        for group in cue.groups
    ]


class TestKeptGroups:
    def test_an_unchanged_group_is_saved_as_typed_and_the_regen_places_it(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l2="Carry us home"))

        assert cue_spans_from_srt(saved) == (
            ["Moon over the river", "Carry us home", "Down by the old mill"],
            [BACKED_SPANS[0], BACKED_SPANS[2], BACKED_SPANS[3]],
        )
        assert groups_of(saved) == [(0, "oh", True, 1), (1, "la la la", False, 0)]

    def test_the_paren_only_row_keeps_its_cue_time(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l3="Down by the new mill"))

        assert [sub.start.total_seconds() for sub in srt.parse(saved)] == [1.0, 3.5, 4.0, 7.0]

    def test_a_group_can_be_edited_in_place(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l0="Moon (ooh ooh) over the river"))

        assert groups_of(saved)[0] == (0, "ooh ooh", True, 1)

    def test_a_cleared_group_is_gone_from_the_saved_sheet(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l0="Moon over the river", l1=""))

        assert groups_of(saved) == []
        assert cue_spans_from_srt(saved)[0][0] == "Moon over the river"

    def test_a_typed_group_is_kept_and_placed(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l3="Down by (hey) the old mill"))

        assert groups_of(saved)[-1] == (3, "hey", True, 2)
        assert cue_spans_from_srt(saved)[0][-1] == "Down by the old mill"

    def test_a_box_of_only_a_group_saves_as_a_paren_only_cue(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l0="(oh oh)"))

        assert groups_of(saved)[0] == (0, "oh oh", False, 0)
        assert cue_spans_from_srt(saved)[0][0] == "Carry me home"

    def test_a_paren_only_row_typed_with_words_becomes_an_ordinary_line(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l1="la la la"))

        assert groups_of(saved) == [(0, "oh", True, 1)]
        texts, spans = cue_spans_from_srt(saved)
        assert (texts[1], spans[1]) == ("la la la", BACKED_SPANS[1])

    def test_two_groups_in_one_line_come_back_in_order(self, backed):
        boxes = edit(backed, l2="Carry (oh) me (hey) home")

        saved = edited_srt(backed, BACKED, boxes)

        assert groups_of(saved)[2:] == [(2, "oh", True, 1), (2, "hey", True, 2)]

    @pytest.mark.parametrize(
        "typed, cleaned",
        [
            ("Carry me(oh)home", "Carry mehome"),
            ("1, 2 (hey) go", "1, 2 go"),
        ],
        ids=["glued_inside_a_word", "after_text_with_no_letter"],
    )
    def test_a_group_the_regen_could_not_place_is_refused_as_cleaned(self, backed, typed, cleaned):
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(backed, BACKED, edit(backed, l2=typed))

        assert refused.value.cleaned == {2: cleaned}

    def test_a_group_glued_to_one_word_still_places_and_comes_back_spaced(self, backed):
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(backed, BACKED, edit(backed, l2="Carry me(oh) home"))

        assert refused.value.cleaned == {2: "Carry me (oh) home"}
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(backed, BACKED, edit(backed, l2="Carry me (oh)home"))
        assert refused.value.cleaned == {2: "Carry me (oh) home"}

    def test_a_group_with_stray_spacing_comes_back_as_the_song_writes_it(self, backed):
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(backed, BACKED, edit(backed, l2="Carry ( oh  oh ) me home"))

        assert refused.value.cleaned == {2: "Carry (oh oh) me home"}

    def test_a_label_is_cleaned_and_the_group_beside_it_stays(self, backed):
        with pytest.raises(WordsCleaned) as refused:
            edited_srt(backed, BACKED, edit(backed, l0="MARA: Moon (oh) over the river"))

        assert refused.value.cleaned == {0: "Moon (oh) over the river"}

    def test_an_edit_that_changes_only_the_groups_is_a_change(self, backed):
        saved = edited_srt(backed, BACKED, edit(backed, l1="(la la)"))

        assert groups_of(saved)[1] == (1, "la la", False, 0)

    def test_a_sheet_whose_regen_never_reads_groups_cleans_them_away(self):
        movie = WordSheet(kind="movie_edited", lines=list(LINES), spans=list(SPANS), edited=False)

        with pytest.raises(WordsCleaned) as refused:
            edited_srt(movie, LINES, edit(movie, l1="Carry (oh) me home"))

        assert refused.value.cleaned == {1: "Carry me home"}


BACKED_SRT = (
    "1\n00:00:01,000 --> 00:00:03,500\nMoon (oh) over the river\n\n"
    "2\n00:00:03,500 --> 00:00:04,000\n(la la la)\n\n"
    "3\n00:00:04,000 --> 00:00:06,250\nCarry me home\n\n"
    "4\n00:00:06,500 --> 00:00:06,900\n(upbeat music)\n\n"
    "5\n00:00:07,000 --> 00:00:09,500\nDown by (not heard) the old mill\n"
)


def verdict(cue, group, kind, name):
    return {"cue": cue, "group": group, "kind": kind, "verdict": name, "share": 1.0}


KEPT_RECORD = {
    "backing": {
        "groups": [
            verdict(0, 0, "inline", "heard"),
            verdict(1, 0, "paren_only", "vocable"),
            verdict(3, 0, "paren_only", "not_heard"),
            verdict(4, 0, "inline", "not_heard"),
        ]
    }
}


BACKED_LINES_AS_SUNG = [
    "Moon (oh) over the river",
    "(la la la)",
    "Carry me home",
    "Down by the old mill",
]


class TestOpeningRows:
    def bundle(self, lines=BACKED_LINES_AS_SUNG, **joint):
        return {"lyrics": {"lines": list(lines)}, "joint_stats": joint or KEPT_RECORD}

    def test_the_rows_are_the_lines_the_song_shows_with_their_groups(self):
        lines, spans = sheet_rows(BACKED_SRT, "lrclib_srt", self.bundle())

        assert lines == [
            "Moon (oh) over the river",
            "(la la la)",
            "Carry me home",
            "Down by the old mill",
        ]
        assert spans == [(1.0, 3.5), (3.5, 4.0), (4.0, 6.25), (7.0, 9.5)]

    def test_a_group_kept_only_because_the_sheet_is_edited_is_shown(self):
        record = {"backing": {"groups": [verdict(4, 0, "inline", "edited")]}}
        lines = ["Moon over the river", "Carry me home", "Down by (not heard) the old mill"]

        shown, _ = sheet_rows(BACKED_SRT, "srt", self.bundle(lines, **record))

        assert shown == lines

    @pytest.mark.parametrize(
        "bundle",
        [
            None,
            {},
            {"lyrics": {"lines": BACKED_LINES_AS_SUNG}},
            {"lyrics": {"lines": BACKED_LINES_AS_SUNG}, "joint_stats": {"backing": {"groups": []}}},
            {
                "lyrics": {"lines": BACKED_LINES_AS_SUNG},
                "joint_stats": {"backing": {"groups": [{}]}},
            },
        ],
        ids=["no_bundle", "empty", "no_joint_stats", "no_groups", "unreadable_group"],
    )
    def test_a_bundle_with_no_usable_backing_record_adds_no_group(self, bundle):
        lines, spans = sheet_rows(BACKED_SRT, "lrclib_srt", bundle)

        assert lines == ["Moon over the river", "Carry me home", "Down by the old mill"]
        assert spans == [(1.0, 3.5), (4.0, 6.25), (7.0, 9.5)]

    def test_a_bundle_of_another_sheet_adds_no_group_and_says_so(self, caplog):
        other = self.bundle(lines=["Moon (oh) over the stream", "(la la la)", "Carry me home"])

        lines, _ = sheet_rows(BACKED_SRT, "srt", other)

        assert lines == ["Moon over the river", "Carry me home", "Down by the old mill"]
        assert "not this sheet's" in caplog.text

    def test_a_kept_group_the_sheet_can_no_longer_place_adds_no_group(self, caplog):
        glued = "1\n00:00:01,000 --> 00:00:03,500\nlove(oh)you\n"
        stale = {
            "lyrics": {"lines": ["love (oh) you"]},
            "joint_stats": {"backing": {"groups": [verdict(0, 0, "inline", "heard")]}},
        }

        lines, spans = sheet_rows(glued, "lrclib_srt", stale)

        assert (lines, spans) == cue_spans_from_srt(glued)
        assert "not this sheet's" in caplog.text

    def test_a_sheet_whose_regen_never_reads_groups_shows_none(self):
        lines, _ = sheet_rows(BACKED_SRT, "movie_srt", self.bundle())

        assert lines == ["Moon over the river", "Carry me home", "Down by the old mill"]

    def test_a_sheet_with_no_groups_is_read_as_it_is(self):
        lines, spans = sheet_rows(cues_to_srt(LINES, SPANS), "srt", None)

        assert (lines, spans) == (LINES, SPANS)
