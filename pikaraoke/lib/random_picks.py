"""How a random pick is hidden from the guests and the TV until it plays.

The admin's "Random songs" setting says how much of a pick (a queue item with the `random_pick`
mark) stays secret: nothing, the song, or the song and the singer. The server sends guests the
mask instead of the title, so a page's data never holds the real one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from pikaraoke.lib.singers import SINGER_MASK
from pikaraoke.lib.song_manager import split_title

SHOW_ALL, HIDE_SONG, HIDE_SONG_AND_SINGER = "show", "song", "song_and_singer"


def song_mask(title: str) -> str:
    """A title with every character but the spaces turned to ``?``, and the artist's " - " dropped.

    "Queen - Don't Stop Me Now" gives "????? ????? ???? ?? ???". It splits as no artist and the
    whole mask as the song, as any title with no " - " does.
    """
    return re.sub(r"\S", "?", title.replace(" - ", " ", 1))


def hides_song(item: dict[str, Any], mode: str) -> bool:
    """Whether this item's song is hidden: a random pick, with the setting on a hiding choice."""
    return bool(item.get("random_pick")) and mode in (HIDE_SONG, HIDE_SONG_AND_SINGER)


def hides_singer(item: dict[str, Any], mode: str) -> bool:
    """Whether this item's singer is hidden as well."""
    return bool(item.get("random_pick")) and mode == HIDE_SONG_AND_SINGER


def mask_item(item: dict[str, Any], mode: str) -> dict[str, Any]:
    """The item as a viewer who may not see it reads it: ``item`` itself when nothing is hidden.

    Otherwise a copy with the title masked, the path cleared (it holds the title) and `masked` set,
    and the singer masked too when the setting hides it. ``item`` is never changed.
    """
    if not hides_song(item, mode):
        return item
    masked = {**item, "title": song_mask(item["title"]), "file": "", "masked": True}
    if hides_singer(item, mode):
        masked["user"] = SINGER_MASK
    return masked


@dataclass(frozen=True)
class ReelPool:
    """The names the countdown screen's reels spin through: real artists, songs and guests."""

    artists: tuple[str, ...] = ()
    songs: tuple[str, ...] = ()
    singers: tuple[str, ...] = ()


def reel_pool(
    paths: Iterable[str], guests: Iterable[str], title_of: Callable[[str], str]
) -> ReelPool:
    """The pool for songs at ``paths`` (titles from ``title_of``) and the guests, each name once."""
    artists: dict[str, None] = {}
    songs: dict[str, None] = {}
    for path in paths:
        artist, song = split_title(title_of(path))
        if artist:
            artists[artist] = None
        songs[song] = None
    return ReelPool(tuple(artists), tuple(songs), tuple(guests))
