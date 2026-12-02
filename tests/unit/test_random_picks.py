"""How a random pick is hidden until it plays: the mask, who it applies to, and the masked copy."""

import pytest

from pikaraoke.lib.random_picks import (
    HIDE_SONG,
    HIDE_SONG_AND_SINGER,
    SHOW_ALL,
    hides_singer,
    hides_song,
    mask_item,
    song_mask,
)
from pikaraoke.lib.singers import SINGER_MASK
from pikaraoke.lib.song_manager import split_title

TITLES = [
    "Queen - Don't Stop Me Now",
    "Rent (2005) - Seasons of Love",
    "Jessie J - Price Tag ft. B.o.B",
    "Moana (2016) - How Far I'll Go",
    "Bohemian Rhapsody",
]


def pick(**overrides):
    item = {
        "user": "Alice",
        "file": "/songs/Queen - Don't Stop Me Now---HgzGwKwLmgM.mp4",
        "title": "Queen - Don't Stop Me Now",
        "paused": True,
        "random_pick": True,
    }
    item.update(overrides)
    return item


class TestSongMask:
    def test_every_character_but_the_spaces_is_a_question_mark(self):
        assert song_mask("Queen - Don't Stop Me Now") == "????? ????? ???? ?? ???"

    def test_only_the_first_artist_separator_goes(self):
        assert song_mask("Ab - Cd - Ef") == "?? ?? ? ??"

    def test_a_title_with_no_separator_keeps_its_spaces(self):
        assert song_mask("Bohemian Rhapsody") == "???????? ????????"

    @pytest.mark.parametrize("title", TITLES)
    def test_a_mask_splits_as_all_song(self, title):
        mask = song_mask(title)

        assert split_title(mask) == ("", mask)


class TestWhatHides:
    @pytest.mark.parametrize(
        "mode,song,singer",
        [
            (SHOW_ALL, False, False),
            (HIDE_SONG, True, False),
            (HIDE_SONG_AND_SINGER, True, True),
            ("typo-in-config-ini", False, False),
        ],
    )
    def test_each_mode_hides_what_it_says_and_an_unknown_mode_shows_everything(
        self, mode, song, singer
    ):
        assert hides_song(pick(), mode) is song
        assert hides_singer(pick(), mode) is singer

    @pytest.mark.parametrize("mode", [SHOW_ALL, HIDE_SONG, HIDE_SONG_AND_SINGER])
    def test_a_song_somebody_chose_is_never_hidden(self, mode):
        chosen = pick(random_pick=None)
        del chosen["random_pick"]

        assert not hides_song(chosen, mode)
        assert not hides_singer(chosen, mode)
        assert mask_item(chosen, mode) is chosen


class TestMaskItem:
    def test_the_item_itself_comes_back_when_nothing_is_hidden(self):
        item = pick()

        assert mask_item(item, SHOW_ALL) is item

    def test_hide_song_masks_the_title_and_path_and_keeps_the_singer(self):
        masked = mask_item(pick(), HIDE_SONG)

        assert masked["title"] == "????? ????? ???? ?? ???"
        assert masked["file"] == ""
        assert masked["masked"] is True
        assert masked["user"] == "Alice"
        assert masked["paused"] is True

    def test_hide_song_and_singer_masks_the_singer_too(self):
        assert mask_item(pick(), HIDE_SONG_AND_SINGER)["user"] == SINGER_MASK == "?????"

    def test_the_original_is_left_as_it_was(self):
        item = pick()
        before = dict(item)

        mask_item(item, HIDE_SONG_AND_SINGER)

        assert item == before
