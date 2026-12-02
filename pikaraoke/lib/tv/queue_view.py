"""The queue as the inter-song screen shows it: who is up next, and the rows behind them.

The numbers match the phone's Queue page, so "3" on the TV is the third song on the phone.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Sequence

from pikaraoke.lib.random_picks import (
    SHOW_ALL,
    ReelPool,
    hides_singer,
    hides_song,
    mask_item,
    song_mask,
)
from pikaraoke.lib.singers import SINGER_MASK
from pikaraoke.lib.song_manager import split_title
from pikaraoke.lib.tv.timeline import song_key

ROWS_SHOWN = 5
# How many names, at most, each line of the reveal spins through before its real one.
_REEL_NAMES = 12

# The queue's ``waiting`` codes as the phone words them. "lyrics" is short for waiting for a
# lyrics pick, which does not fit the slot.
_WAITING_WORDS = {"download": "downloading", "processing": "processing", "pick": "lyrics"}

GETTING_READY = "Getting the first song ready."
ALL_PAUSED = "Every song in the queue is paused."


@dataclass(frozen=True)
class Reveal:
    """The real lines of a hidden random pick, and what each line's reel spins through.

    A line whose names are () does not spin: the singer when it is shown, or an empty artist.
    """

    singer: str
    song: str
    artist: str
    artists: tuple[str, ...] = ()
    songs: tuple[str, ...] = ()
    singers: tuple[str, ...] = ()


@dataclass(frozen=True)
class NextSong:
    key: str  # ``song_key`` of the queue item, which the countdown is keyed by
    singer: str  # the mask, for a hidden random pick (so are ``song`` and ``artist``)
    song: str
    artist: str  # "" when the title has no artist in it
    reveal: Reveal | None = None  # set for a hidden random pick: what the countdown screen shows


@dataclass(frozen=True)
class QueueRow:
    number: int
    singer: str
    song: str
    artist: str
    word: str  # why the song can't play yet (downloading, processing, lyrics, paused); "" if ready


@dataclass(frozen=True)
class QueueView:
    up_next: NextSong | None = None
    rows: tuple[QueueRow, ...] = ()  # the first ROWS_SHOWN songs after the next one
    more: int = 0  # how many songs are left out of ``rows``
    waiting: str = ""  # what to say when songs are queued but none can play yet


def queue_view(
    items: Sequence[dict[str, Any]],
    up_next: dict[str, Any] | None,
    hide: str = SHOW_ALL,
    pool: ReelPool = ReelPool(),
) -> QueueView:
    """The view of the queue ``items`` (in queue order) when ``up_next`` plays next.

    ``hide`` is the random-songs setting: the hidden picks show as their masks, in the rows and on
    the next song, which carries the real lines in ``reveal`` for the countdown screen, with the
    names from ``pool`` for its reels.

    A failed song is not shown and not counted, as on the phone. The row of the next song is left
    out, so its number can be missing from the list: a held song that is still being made ready
    lets a later song of its singer take its turn.
    """
    counted = [item for item in items if item.get("waiting") != "failed"]
    next_key = song_key(up_next) if up_next else None
    behind = [
        (number, item) for number, item in enumerate(counted, start=1) if song_key(item) != next_key
    ]

    waiting = ""
    if up_next is None and behind:
        preparing = any(item.get("waiting") and not item.get("paused") for item in counted)
        waiting = GETTING_READY if preparing else ALL_PAUSED

    return QueueView(
        up_next=_next_song(up_next, hide, pool) if up_next else None,
        rows=tuple(_row(number, mask_item(item, hide)) for number, item in behind[:ROWS_SHOWN]),
        more=max(0, len(behind) - ROWS_SHOWN),
        waiting=waiting,
    )


def _next_song(item: dict[str, Any], hide: str, pool: ReelPool) -> NextSong:
    # The key comes from the real item: every masked copy has the same empty path
    key = song_key(item)
    shown = mask_item(item, hide)
    artist, song = split_title(shown["title"])
    reveal = None
    if hides_song(item, hide):
        real_artist, real_song = split_title(item["title"])
        # Seeded by the song, so every frame spins the same names with no state kept
        rng = random.Random(key)
        reveal = Reveal(
            item["user"],
            real_song,
            real_artist,
            _reel(pool.artists, real_artist, song_mask(real_artist), rng) if real_artist else (),
            _reel(pool.songs, real_song, song_mask(real_song), rng),
            _reel(pool.singers, item["user"], SINGER_MASK, rng) if hides_singer(item, hide) else (),
        )
    return NextSong(key, shown["user"], song, artist, reveal)


def _reel(names: tuple[str, ...], real: str, mask: str, rng: random.Random) -> tuple[str, ...]:
    """Up to ``_REEL_NAMES`` of ``names`` other than ``real``; ``(mask,)`` when none is left."""
    others = [name for name in names if name != real]
    if not others:
        return (mask,)
    return tuple(rng.sample(others, min(len(others), _REEL_NAMES)))


def _row(number: int, item: dict[str, Any]) -> QueueRow:
    artist, song = split_title(item["title"])
    waiting = item.get("waiting")
    if waiting:
        word = _WAITING_WORDS.get(waiting, "waiting")
    else:
        word = "paused" if item.get("paused") else ""
    return QueueRow(number, item["user"], song, artist, word)
