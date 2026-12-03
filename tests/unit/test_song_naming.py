"""Tests for song_naming.

``tests/unit/data/song_naming/renames.jsonl`` holds one row per song: the title or file name
(``input``), the name Ken wants (``expected``) and the song's Genius pick, if its bundle has one.
``source: "ken"`` rows come from the renames Ken made by hand in his library; ``source: "rule"``
rows pin the naming rules he has not applied yet. ``expect: "manual"`` rows need knowledge no
title holds (``why`` says which); they are listed, not asserted. ``library.txt`` is the library's
file names, so each row gets the hints the real library gives it, minus the row's own file.
"""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from pikaraoke.lib.metadata_parser import extract_youtube_id, youtube_id_suffix
from pikaraoke.lib.song_naming import GeniusPick, LibraryHints, suggest_name

DATA = Path(__file__).parent / "data" / "song_naming"
ROWS = [json.loads(line) for line in (DATA / "renames.jsonl").read_text("utf-8").splitlines()]
LIBRARY = (DATA / "library.txt").read_text("utf-8").splitlines()


def _display_name(stem: str) -> str:
    return stem.removesuffix(youtube_id_suffix(f"{stem}.mp4"))


def _hints_without(song_id: str) -> LibraryHints:
    return LibraryHints.from_names(
        _display_name(stem) for stem in LIBRARY if extract_youtube_id(f"{stem}.mp4") != song_id
    )


def _pick(row: dict) -> Callable[[], GeniusPick | None]:
    pick = GeniusPick(**row["genius"]) if row["genius"] else None
    return lambda: pick


def _ids(rows: list[dict]) -> list[str]:
    return [row["id"] for row in rows]


EXACT = [row for row in ROWS if row["expect"] == "exact"]
MANUAL = [row for row in ROWS if row["expect"] == "manual"]


@pytest.mark.parametrize("row", EXACT, ids=_ids(EXACT))
def test_every_exact_row_gets_the_name_ken_wants(row):
    assert suggest_name(row["input"], _hints_without(row["id"]), _pick(row)) == row["expected"]


@pytest.mark.parametrize("row", ROWS, ids=_ids(ROWS))
def test_a_finished_name_stays_put(row):
    assert suggest_name(row["expected"], _hints_without(row["id"]), _pick(row)) == row["expected"]


def test_every_manual_row_says_why():
    assert MANUAL and all(row["why"] for row in MANUAL)


class TestLibraryHints:
    def test_years_come_from_film_first_names_only(self):
        hints = LibraryHints.from_names(
            ["Mulan (1998) - Honor to Us All", "Christina Aguilera - Reflection (Mulan, 2020)"]
        )
        assert hints.year_of("Mulan") == 1998
        assert not hints.is_artist("Mulan")

    def test_two_years_for_one_film_give_none(self):
        hints = LibraryHints.from_names(
            ["Aladdin (1992) - Friend Like Me", "Aladdin (2019) - Prince Ali"]
        )
        assert hints.is_film("Aladdin")
        assert hints.year_of("Aladdin") is None

    def test_artists_are_the_left_side_of_names_that_are_not_film_first(self):
        hints = LibraryHints.from_names(
            ["Ariana Grande, John Legend - Beauty and the Beast", "Frozen (2013) - Let It Go"]
        )
        assert hints.is_artist("John Legend")
        assert hints.is_artist("ariana grande")
        assert not hints.is_artist("Frozen")


class TestSuggestName:
    hints = LibraryHints.from_names(
        ["Frozen (2013) - Let It Go", "Ingrid Michaelson - The Way I Am", "Wicked (2003) - Popular"]
    )

    def test_nothing_that_reads_as_a_song_gives_none(self):
        assert suggest_name("Official Music Video", self.hints) is None

    def test_a_title_keeps_the_dots_before_it_and_the_artist_does_not(self):
        assert (
            suggest_name("Britney Spears - ...Baby One More Time (Official Video)", self.hints)
            == "Britney Spears - ...Baby One More Time"
        )

    def test_a_film_song_goes_film_first_with_the_year_the_library_knows(self):
        assert (
            suggest_name("Idina Menzel - Let It Go (from Frozen) (Official Video)", self.hints)
            == "Frozen (2013) - Let It Go"
        )

    def test_a_film_with_no_known_year_leaves_it_out(self):
        assert suggest_name("Mandy Moore - Title (From 'Tangled')", self.hints) == "Tangled - Title"

    def test_a_film_first_title_whose_own_name_is_in_the_library_is_not_swapped(self):
        """The page's hints hold the song's own name, which reads 'Title' as an artist."""
        hints = LibraryHints.from_names(["Take Me Or Leave Me - Rent (2005) (Subtitled)"])
        assert (
            suggest_name("Take Me Or Leave Me - Rent (2005) (Subtitled)", hints)
            == "Rent (2005) - Take Me Or Leave Me"
        )

    def test_a_studio_tie_in_bracket_is_dropped_with_the_singer_kept(self):
        name = "Justin Timberlake - CAN'T STOP THE FEELING! (from DreamWorks Animation's 'TROLLS') (Official Video)"
        assert suggest_name(name, self.hints) == "Justin Timberlake - CAN'T STOP THE FEELING!"

    def test_a_curated_singer_first_name_keeps_its_film_and_year(self):
        name = "Céline Dion - My Heart Will Go On (Titanic, 1997)"
        assert suggest_name(name, self.hints) == name

    def test_a_title_then_a_known_artist_is_swapped(self):
        assert (
            suggest_name("You and I - Ingrid Michaelson", self.hints)
            == "Ingrid Michaelson - You and I"
        )

    def test_the_genius_artist_fills_in_a_title_that_names_none(self):
        pick = GeniusPick(artist="The Lonely Island", title="Here I Go")
        assert (
            suggest_name(
                "Here I Go (ft. Charli xcx) - Uncensored Version", self.hints, lambda: pick
            )
            == "The Lonely Island - Here I Go (feat. Charli xcx)"
        )

    def test_the_genius_artist_never_replaces_the_titles(self):
        pick = GeniusPick(artist="Someone Else", title="Perfect")
        assert (
            suggest_name("Ed Sheeran - Perfect", self.hints, lambda: pick) == "Ed Sheeran - Perfect"
        )

    def test_the_genius_title_supplies_a_missing_translation(self):
        pick = GeniusPick(artist="陳奕迅 (Eason Chan)", title="明年今日 (Next Year Today)")
        assert (
            suggest_name("陳奕迅 Eason Chan《明年今日》[Official MV]", self.hints, lambda: pick)
            == "Eason Chan 陳奕迅 - 明年今日 (Next Year Today)"
        )

    @pytest.mark.parametrize(
        "title",
        [
            "Title ft. Sia",
            "Title (feat. Sia)",
            "Title featuring Sia",
            "Title w/ Sia",
            "Title w_ Sia",
        ],
    )
    def test_every_featured_artist_form_becomes_feat(self, title):
        assert suggest_name(f"Artist - {title} (Official Video)", self.hints) == (
            "Artist - Title (feat. Sia)"
        )

    def test_several_artists_use_commas_and_an_ampersand_before_the_last(self):
        assert (
            suggest_name("A One, B Two, C Three - Song", self.hints)
            == "A One, B Two & C Three - Song"
        )

    def test_file_name_characters_windows_refuses_are_dropped(self):
        assert (
            suggest_name("*NSYNC - Do You Want It? (Official Video)", self.hints)
            == "NSYNC - Do You Want It"
        )

    def test_the_genius_pick_is_not_read_when_the_name_does_not_need_it(self):
        def unread():
            raise AssertionError("bundle read")

        assert suggest_name("Ed Sheeran - Perfect", self.hints, unread) == "Ed Sheeran - Perfect"

    def test_a_genius_tag_is_dropped_from_the_artist(self):
        pick = GeniusPick(artist="A-Lin (TWN)", title="幸福在歌唱 (Happiness Is Singing)")
        assert (
            suggest_name("幸福在歌唱", self.hints, lambda: pick)
            == "A-Lin - 幸福在歌唱 (Happiness Is Singing)"
        )

    def test_a_genius_translation_page_is_no_pick(self):
        pick = GeniusPick(artist="Genius English Translations", title="Let It Go")
        assert suggest_name("Let It Go (Official Video)", self.hints, lambda: pick) == "Let It Go"

    def test_a_cjk_bracket_of_upload_words_is_dropped(self):
        assert suggest_name("周杰倫 - 晴天【官方MV】", self.hints) == "周杰倫 - 晴天"

    def test_a_film_whose_name_holds_a_dash_keeps_its_suggestion(self):
        name = "Cast of Camp Rock 2 - It's On (From 'Camp Rock 2 - The Final Jam'_Sing-Along)"
        suggestion = suggest_name(name, self.hints)
        assert suggestion == "Camp Rock 2 The Final Jam - It's On (Sing-Along)"
        assert suggest_name(suggestion, self.hints) == suggestion


def test_every_library_suggestion_suggests_itself():
    hints = LibraryHints.from_names(_display_name(stem) for stem in LIBRARY)
    for stem in LIBRARY:
        suggestion = suggest_name(_display_name(stem), hints)
        if suggestion:
            assert suggest_name(suggestion, hints) == suggestion, stem
