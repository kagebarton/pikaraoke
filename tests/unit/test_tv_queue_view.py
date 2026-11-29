"""The queue as the inter-song screen shows it: the next song, the rows behind it, the words."""

import pytest

from pikaraoke.lib.tv import queue_view as queue_view_module
from pikaraoke.lib.tv.queue_view import (
    ALL_PAUSED,
    GETTING_READY,
    ROWS_SHOWN,
    NextSong,
    QueueRow,
    QueueView,
    queue_view,
)
from pikaraoke.lib.tv.timeline import song_key


def item(user, title, *, paused=False, waiting=None):
    return {
        "user": user,
        "file": f"/songs/{title}.mp4",
        "title": title,
        "paused": paused,
        "waiting": waiting,
    }


def numbers(view):
    return [row.number for row in view.rows]


class TestUpNext:
    def test_the_next_song_has_its_singer_artist_and_song(self):
        queue = [item("Mina", "Queen - Bohemian Rhapsody")]

        view = queue_view(queue, queue[0])

        assert view.up_next == NextSong(song_key(queue[0]), "Mina", "Bohemian Rhapsody", "Queen")

    def test_a_title_with_no_artist_shows_whole_as_the_song(self):
        queue = [item("Mina", "Bohemian Rhapsody")]

        assert queue_view(queue, queue[0]).up_next.artist == ""
        assert queue_view(queue, queue[0]).up_next.song == "Bohemian Rhapsody"

    def test_no_next_song_when_none_is_given(self):
        assert queue_view([item("Mina", "Queen - Radio Ga Ga", paused=True)], None).up_next is None


class TestRows:
    def test_the_rows_after_the_next_song_are_numbered_from_two(self):
        queue = [item("A", "X - One"), item("B", "X - Two"), item("C", "X - Three")]

        view = queue_view(queue, queue[0])

        assert numbers(view) == [2, 3]
        assert [row.singer for row in view.rows] == ["B", "C"]
        assert view.rows[0] == QueueRow(2, "B", "Two", "X", "")

    def test_a_number_is_skipped_when_a_held_song_lost_its_turn(self):
        """The first song is still downloading, so its singer's later song plays in its place."""
        held, later, other = (
            item("A", "X - One", waiting="download"),
            item("A", "X - Two"),
            item("B", "X - Three"),
        )
        queue = [held, later, other]

        view = queue_view(queue, later)

        assert [(row.number, row.singer) for row in view.rows] == [(1, "A"), (3, "B")]

    def test_a_failed_song_is_not_shown_and_not_counted(self):
        queue = [
            item("A", "X - One"),
            item("B", "X - Two", waiting="failed"),
            item("C", "X - Three"),
        ]

        view = queue_view(queue, queue[0])

        assert [(row.number, row.singer) for row in view.rows] == [(2, "C")]

    def test_only_the_first_five_show_and_more_counts_the_rest(self):
        queue = [item(f"S{i}", f"X - Song {i}") for i in range(10)]

        view = queue_view(queue, queue[0])

        assert len(view.rows) == ROWS_SHOWN == 5
        assert numbers(view) == [2, 3, 4, 5, 6]
        assert view.more == 4

    def test_exactly_five_after_the_next_leaves_nothing_more(self):
        queue = [item(f"S{i}", f"X - Song {i}") for i in range(6)]

        assert queue_view(queue, queue[0]).more == 0


class TestWords:
    @pytest.mark.parametrize(
        ("waiting", "paused", "word"),
        [
            (None, False, ""),
            (None, True, "paused"),
            ("download", False, "downloading"),
            ("processing", False, "processing"),
            ("pick", False, "lyrics"),
            ("download", True, "downloading"),  # a waiting word beats paused, as on the phone
        ],
    )
    def test_the_slot_word(self, waiting, paused, word):
        queue = [item("A", "X - One"), item("B", "X - Two", paused=paused, waiting=waiting)]

        assert queue_view(queue, queue[0]).rows[0].word == word


class TestWaitingMessage:
    def test_a_song_still_being_made_ready_is_the_first_song_getting_ready(self):
        queue = [item("A", "X - One", waiting="processing"), item("B", "X - Two", paused=True)]

        view = queue_view(queue, None)

        assert view.waiting == GETTING_READY
        assert view.up_next is None and len(view.rows) == 2

    def test_when_every_song_is_paused_it_says_so(self):
        queue = [item("A", "X - One", paused=True), item("B", "X - Two", paused=True)]

        assert queue_view(queue, None).waiting == ALL_PAUSED

    def test_a_held_song_that_is_paused_is_not_getting_ready(self):
        queue = [item("A", "X - One", paused=True, waiting="download")]

        assert queue_view(queue, None).waiting == ALL_PAUSED

    def test_a_song_getting_ready_beyond_the_rows_shown_still_counts(self):
        queue = [item(f"S{i}", f"X - Song {i}", paused=True) for i in range(6)]
        queue.append(item("Late", "X - Late", waiting="download"))

        assert queue_view(queue, None).waiting == GETTING_READY

    def test_no_message_when_a_song_is_next(self):
        queue = [item("A", "X - One"), item("B", "X - Two", paused=True)]

        assert queue_view(queue, queue[0]).waiting == ""


class TestEmpty:
    def test_an_empty_queue_is_the_default_view(self):
        assert queue_view([], None) == QueueView()

    def test_a_queue_of_failed_songs_is_empty_too(self):
        assert queue_view([item("A", "X - One", waiting="failed")], None) == QueueView()


def test_only_the_titles_that_show_are_split(monkeypatch):
    """The overlay thread builds this up to 20 times a second, so a long queue costs no more."""
    calls = []
    real = queue_view_module.split_title
    monkeypatch.setattr(queue_view_module, "split_title", lambda t: calls.append(t) or real(t))
    queue = [item(f"S{i}", f"X - Song {i}") for i in range(40)]

    queue_view(queue, queue[0])

    assert len(calls) == 1 + ROWS_SHOWN


def test_building_the_view_leaves_the_queue_alone():
    queue = [item("A", "X - One"), item("B", "X - Two")]
    before = [dict(entry) for entry in queue]

    queue_view(queue, queue[0])

    assert queue == before


class TestBuiltFromTheRealQueue:
    """The view Karaoke hands the overlay thread: the queue and its next song, read under the lock."""

    def test_the_next_song_is_the_one_the_queue_would_play(self, mock_karaoke):
        manager = mock_karaoke.queue_manager
        manager.enqueue("/songs/A - Held.mp4", "Ann", waiting="download")
        manager.enqueue("/songs/A - Ready.mp4", "Ann")
        manager.enqueue("/songs/B - Other.mp4", "Bob")

        view = mock_karaoke._build_queue_view()

        assert (view.up_next.singer, view.up_next.song) == ("Ann", "Ready")
        assert [(row.number, row.singer, row.word) for row in view.rows][:1] == [
            (1, "Ann", "downloading")
        ]

    def test_nothing_is_next_when_no_song_can_play(self, mock_karaoke):
        mock_karaoke.queue_manager.enqueue("/songs/A - One.mp4", "Ann")
        mock_karaoke.queue_manager.toggle_pause_song("/songs/A - One.mp4")

        view = mock_karaoke._build_queue_view()

        assert view.up_next is None and view.waiting == ALL_PAUSED
