"""The queue as the inter-song screen shows it: who is up next, and the rows behind them.

The numbers match the phone's Queue page, so "3" on the TV is the third song on the phone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from pikaraoke.lib.random_picks import SHOW_ALL, hides_song, mask_item
from pikaraoke.lib.song_manager import split_title
from pikaraoke.lib.tv.timeline import song_key

ROWS_SHOWN = 5

# The queue's ``waiting`` codes as the phone words them. "lyrics" is short for waiting for a
# lyrics pick, which does not fit the slot.
_WAITING_WORDS = {"download": "downloading", "processing": "processing", "pick": "lyrics"}

GETTING_READY = "Getting the first song ready."
ALL_PAUSED = "Every song in the queue is paused."


@dataclass(frozen=True)
class Reveal:
    """The real lines of a hidden random pick, for the countdown screen to show."""

    singer: str
    song: str
    artist: str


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
    items: Sequence[dict[str, Any]], up_next: dict[str, Any] | None, hide: str = SHOW_ALL
) -> QueueView:
    """The view of the queue ``items`` (in queue order) when ``up_next`` plays next.

    ``hide`` is the random-songs setting: the hidden picks show as their masks, in the rows and on
    the next song, which carries the real lines in ``reveal`` for the countdown screen.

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
        up_next=_next_song(up_next, hide) if up_next else None,
        rows=tuple(_row(number, mask_item(item, hide)) for number, item in behind[:ROWS_SHOWN]),
        more=max(0, len(behind) - ROWS_SHOWN),
        waiting=waiting,
    )


def _next_song(item: dict[str, Any], hide: str) -> NextSong:
    # The key comes from the real item: every masked copy has the same empty path
    key = song_key(item)
    shown = mask_item(item, hide)
    artist, song = split_title(shown["title"])
    reveal = None
    if hides_song(item, hide):
        real_artist, real_song = split_title(item["title"])
        reveal = Reveal(item["user"], real_song, real_artist)
    return NextSong(key, shown["user"], song, artist, reveal)


def _row(number: int, item: dict[str, Any]) -> QueueRow:
    artist, song = split_title(item["title"])
    waiting = item.get("waiting")
    if waiting:
        word = _WAITING_WORDS.get(waiting, "waiting")
    else:
        word = "paused" if item.get("paused") else ""
    return QueueRow(number, item["user"], song, artist, word)
