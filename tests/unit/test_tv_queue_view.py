"""The queue as the inter-song screen shows it: the next song, the rows behind it, the words."""

import pytest

from pikaraoke.lib.random_picks import ReelPool
from pikaraoke.lib.tv import queue_view as queue_view_module
from pikaraoke.lib.tv.queue_view import (
    ALL_PAUSED,
    GETTING_READY,
    ROWS_SHOWN,
    NextSong,
    QueueRow,
    QueueView,
    Reveal,
    RevealCache,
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

        view = queue_view(queue, queue[0], reveals=RevealCache())

        assert view.up_next == NextSong(song_key(queue[0]), "Mina", "Bohemian Rhapsody", "Queen")

    def test_a_title_with_no_artist_shows_whole_as_the_song(self):
        queue = [item("Mina", "Bohemian Rhapsody")]

        assert queue_view(queue, queue[0], reveals=RevealCache()).up_next.artist == ""
        assert (
            queue_view(queue, queue[0], reveals=RevealCache()).up_next.song == "Bohemian Rhapsody"
        )

    def test_no_next_song_when_none_is_given(self):
        assert (
            queue_view(
                [item("Mina", "Queen - Radio Ga Ga", paused=True)], None, reveals=RevealCache()
            ).up_next
            is None
        )


class TestRows:
    def test_the_rows_after_the_next_song_are_numbered_from_two(self):
        queue = [item("A", "X - One"), item("B", "X - Two"), item("C", "X - Three")]

        view = queue_view(queue, queue[0], reveals=RevealCache())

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

        view = queue_view(queue, later, reveals=RevealCache())

        assert [(row.number, row.singer) for row in view.rows] == [(1, "A"), (3, "B")]

    def test_a_failed_song_is_not_shown_and_not_counted(self):
        queue = [
            item("A", "X - One"),
            item("B", "X - Two", waiting="failed"),
            item("C", "X - Three"),
        ]

        view = queue_view(queue, queue[0], reveals=RevealCache())

        assert [(row.number, row.singer) for row in view.rows] == [(2, "C")]

    def test_only_the_first_five_show_and_more_counts_the_rest(self):
        queue = [item(f"S{i}", f"X - Song {i}") for i in range(10)]

        view = queue_view(queue, queue[0], reveals=RevealCache())

        assert len(view.rows) == ROWS_SHOWN == 5
        assert numbers(view) == [2, 3, 4, 5, 6]
        assert view.more == 4

    def test_exactly_five_after_the_next_leaves_nothing_more(self):
        queue = [item(f"S{i}", f"X - Song {i}") for i in range(6)]

        assert queue_view(queue, queue[0], reveals=RevealCache()).more == 0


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

        assert queue_view(queue, queue[0], reveals=RevealCache()).rows[0].word == word


class TestWaitingMessage:
    def test_a_song_still_being_made_ready_is_the_first_song_getting_ready(self):
        queue = [item("A", "X - One", waiting="processing"), item("B", "X - Two", paused=True)]

        view = queue_view(queue, None, reveals=RevealCache())

        assert view.waiting == GETTING_READY
        assert view.up_next is None and len(view.rows) == 2

    def test_when_every_song_is_paused_it_says_so(self):
        queue = [item("A", "X - One", paused=True), item("B", "X - Two", paused=True)]

        assert queue_view(queue, None, reveals=RevealCache()).waiting == ALL_PAUSED

    def test_a_held_song_that_is_paused_is_not_getting_ready(self):
        queue = [item("A", "X - One", paused=True, waiting="download")]

        assert queue_view(queue, None, reveals=RevealCache()).waiting == ALL_PAUSED

    def test_a_song_getting_ready_beyond_the_rows_shown_still_counts(self):
        queue = [item(f"S{i}", f"X - Song {i}", paused=True) for i in range(6)]
        queue.append(item("Late", "X - Late", waiting="download"))

        assert queue_view(queue, None, reveals=RevealCache()).waiting == GETTING_READY

    def test_no_message_when_a_song_is_next(self):
        queue = [item("A", "X - One"), item("B", "X - Two", paused=True)]

        assert queue_view(queue, queue[0], reveals=RevealCache()).waiting == ""


def pick(user, title):
    return {**item(user, title), "random_pick": True}


MASK = "????? ????? ???? ?? ???"


class TestHiddenPicks:
    """A hidden random pick shows as its mask everywhere but in `reveal`, which the countdown reads."""

    def test_the_rows_show_the_masks_and_the_plain_rows_are_as_they_are(self):
        queue = [item("A", "X - One"), pick("B", "Queen - Don't Stop Me Now")]

        view = queue_view(queue, queue[0], "song_and_singer", reveals=RevealCache())

        assert view.rows == (QueueRow(2, "?????", MASK, "", ""),)

    def test_in_song_only_the_singer_is_real(self):
        queue = [item("A", "X - One"), pick("B", "Queen - Don't Stop Me Now")]

        view = queue_view(queue, queue[0], "song", reveals=RevealCache())

        assert view.rows == (QueueRow(2, "B", MASK, "", ""),)

    def test_every_held_pick_is_masked_while_the_picks_wait(self):
        queue = [pick("A", "Queen - Don't Stop Me Now"), pick("B", "ABBA - Dancing Queen")]
        for entry in queue:
            entry["paused"] = True

        view = queue_view(queue, None, "song_and_singer", reveals=RevealCache())

        assert view.waiting == ALL_PAUSED
        assert [(row.singer, row.artist, row.word) for row in view.rows] == [
            ("?????", "", "paused"),
            ("?????", "", "paused"),
        ]
        assert "Queen" not in repr(view) and "Dancing" not in repr(view)

    def test_a_hidden_next_song_holds_the_masks_and_the_real_lines_in_reveal(self):
        queue = [pick("Mina", "Queen - Don't Stop Me Now")]

        view = queue_view(queue, queue[0], "song_and_singer", reveals=RevealCache())

        assert view.up_next == NextSong(
            song_key(queue[0]),
            "?????",
            MASK,
            "",
            Reveal(
                "Mina",
                "Don't Stop Me Now",
                "Queen",
                artists=("?????",),
                songs=("????? ???? ?? ???",),
                singers=("?????",),
            ),
        )

    def test_in_song_only_the_singer_is_real_in_both(self):
        queue = [pick("Mina", "Queen - Don't Stop Me Now")]

        up_next = queue_view(queue, queue[0], "song", reveals=RevealCache()).up_next

        assert (up_next.singer, up_next.song, up_next.artist) == ("Mina", MASK, "")
        assert up_next.reveal.singer == "Mina"

    @pytest.mark.parametrize("hide", ["show", "bogus"])
    def test_with_nothing_hidden_there_is_no_reveal(self, hide):
        queue = [pick("Mina", "Queen - Don't Stop Me Now")]

        up_next = queue_view(queue, queue[0], hide, reveals=RevealCache()).up_next

        assert up_next.reveal is None and up_next.song == "Don't Stop Me Now"

    def test_a_song_somebody_chose_has_no_reveal_in_any_mode(self):
        queue = [item("Mina", "Queen - Don't Stop Me Now")]

        assert (
            queue_view(queue, queue[0], "song_and_singer", reveals=RevealCache()).up_next.reveal
            is None
        )

    def test_two_masked_rows_both_stay_listed_behind_the_next_song(self):
        """Every masked copy has the same empty path, so the rows' keys must come from the real items."""
        queue = [pick("A", "X - One"), pick("B", "X - Two"), pick("C", "X - Three")]

        view = queue_view(queue, queue[0], "song_and_singer", reveals=RevealCache())

        assert numbers(view) == [2, 3]


POOL = ReelPool(
    artists=tuple(f"Artist {n}" for n in range(30)) + ("Queen",),
    songs=tuple(f"Song {n}" for n in range(30)) + ("Don't Stop Me Now",),
    singers=("Mina", "Alice", "Bob", "Cy"),
)


class TestReelNames:
    """What each hidden line spins through before it stops on the real name."""

    def reveal(self, hide="song_and_singer", pool=POOL, title="Queen - Don't Stop Me Now"):
        queue = [pick("Mina", title)]
        return queue_view(queue, queue[0], hide, pool, reveals=RevealCache()).up_next.reveal

    def test_each_reel_leaves_out_its_real_line_and_comes_from_the_pool(self):
        reveal = self.reveal()

        assert "Queen" not in reveal.artists and set(reveal.artists) <= set(POOL.artists)
        assert "Don't Stop Me Now" not in reveal.songs and set(reveal.songs) <= set(POOL.songs)
        assert "Mina" not in reveal.singers and set(reveal.singers) <= set(POOL.singers)

    def test_a_reel_has_at_most_twelve_names(self):
        reveal = self.reveal()

        assert len(reveal.artists) == len(reveal.songs) == 12
        assert len(reveal.singers) == 3  # all the other guests

    def test_two_views_of_the_same_song_spin_the_same_names(self):
        assert self.reveal() == self.reveal()

    def test_another_song_spins_other_names(self):
        assert self.reveal().songs != self.reveal(title="ABBA - Dancing Queen").songs

    def test_a_title_with_no_artist_has_no_artist_reel(self):
        assert self.reveal(title="Bohemian Rhapsody").artists == ()

    def test_with_the_singer_shown_the_singer_does_not_spin(self):
        reveal = self.reveal(hide="song")

        assert reveal.singers == ()
        assert reveal.artists and reveal.songs

    def test_a_pool_with_no_other_name_gives_the_mask(self):
        reveal = self.reveal(pool=ReelPool(songs=("Don't Stop Me Now",), singers=("Mina",)))

        assert reveal.artists == ("?????",)
        assert reveal.songs == ("????? ???? ?? ???",)
        assert reveal.singers == ("?????",)

    def test_the_default_pool_is_empty_so_every_reel_is_its_mask(self):
        queue = [pick("Mina", "Queen - Don't Stop Me Now")]

        reveal = queue_view(
            queue, queue[0], "song_and_singer", reveals=RevealCache()
        ).up_next.reveal

        assert (reveal.artists, reveal.singers) == (("?????",), ("?????",))


class TestRevealCache:
    """The TV keeps the next pick's reveal from frame to frame."""

    OTHER_POOL = ReelPool(artists=("ABBA",), songs=("Waterloo",), singers=("Zed",))

    @staticmethod
    def reveal(cache, queue, hide="song_and_singer", pool=POOL):
        return queue_view(queue, queue[0], hide, pool, reveals=cache).up_next.reveal

    def test_a_new_pool_mid_countdown_keeps_the_spinning_names(self):
        cache, queue = RevealCache(), [pick("Mina", "Queen - Don't Stop Me Now")]
        first = self.reveal(cache, queue)

        assert self.reveal(cache, queue, pool=self.OTHER_POOL) is first

    def test_another_song_next_gets_its_own_reveal(self):
        cache = RevealCache()
        self.reveal(cache, [pick("Mina", "Queen - Don't Stop Me Now")])

        reveal = self.reveal(cache, [pick("Mina", "ABBA - Dancing Queen")])

        assert (reveal.artist, reveal.song) == ("ABBA", "Dancing Queen")

    def test_a_changed_hide_setting_gets_its_own_reveal(self):
        cache, queue = RevealCache(), [pick("Mina", "Queen - Don't Stop Me Now")]
        self.reveal(cache, queue)

        assert self.reveal(cache, queue, hide="song").singers == ()


class TestEmpty:
    def test_an_empty_queue_is_the_default_view(self):
        assert queue_view([], None, reveals=RevealCache()) == QueueView()

    def test_a_queue_of_failed_songs_is_empty_too(self):
        assert (
            queue_view([item("A", "X - One", waiting="failed")], None, reveals=RevealCache())
            == QueueView()
        )


def test_only_the_titles_that_show_are_split(monkeypatch):
    """The overlay thread builds this up to 20 times a second, so a long queue costs no more."""
    calls = []
    real = queue_view_module.split_title
    monkeypatch.setattr(queue_view_module, "split_title", lambda t: calls.append(t) or real(t))
    queue = [item(f"S{i}", f"X - Song {i}") for i in range(40)]

    queue_view(queue, queue[0], reveals=RevealCache())

    assert len(calls) == 1 + ROWS_SHOWN


def test_building_the_view_leaves_the_queue_alone():
    queue = [item("A", "X - One"), item("B", "X - Two")]
    before = [dict(entry) for entry in queue]

    queue_view(queue, queue[0], reveals=RevealCache())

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

    def test_the_hide_setting_masks_the_view(self, mock_karaoke):
        mock_karaoke.preferences.set("random_hide", "song_and_singer")
        manager = mock_karaoke.queue_manager
        manager.enqueue("/songs/A - Pick.mp4", "Ann", random_pick=True)
        manager.start_random()

        view = mock_karaoke._build_queue_view()

        assert (view.up_next.singer, view.up_next.song) == ("?????", "? ????")
        assert (view.up_next.reveal.singer, view.up_next.reveal.song) == ("Ann", "Pick")
