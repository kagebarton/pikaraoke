"""Unit tests for Karaoke queue operations."""

from collections import Counter

import pytest

from pikaraoke.lib.singers import SingerSettings


class TestEnqueue:
    """Tests for the enqueue method."""

    def test_enqueue_adds_song_to_queue(self, mock_karaoke):
        """Test that enqueue adds a song to the queue."""
        result = mock_karaoke.queue_manager.enqueue("/songs/test---dQw4w9WgXcQ.mp4", "TestUser")

        assert len(mock_karaoke.queue_manager.queue) == 1
        assert mock_karaoke.queue_manager.queue[0]["file"] == "/songs/test---dQw4w9WgXcQ.mp4"
        assert mock_karaoke.queue_manager.queue[0]["user"] == "TestUser"
        assert mock_karaoke.queue_manager.queue[0]["title"] == "test"
        assert mock_karaoke.queue_manager.queue[0]["paused"] is False
        assert result[0] is True

    def test_enqueue_duplicate_song_rejected(self, mock_karaoke):
        """Test that the same song cannot be added twice."""
        mock_karaoke.queue_manager.enqueue("/songs/test---abc123.mp4", "User1")
        result = mock_karaoke.queue_manager.enqueue("/songs/test---abc123.mp4", "User2")

        assert isinstance(result, list)
        assert result[0] is False
        assert isinstance(result[1], str)
        assert len(mock_karaoke.queue_manager.queue) == 1

    def test_enqueue_add_to_front(self, mock_karaoke):
        """Test that add_to_front puts song at position 0."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        mock_karaoke.queue_manager.enqueue("/songs/song3---ghi.mp4", "User3", add_to_front=True)

        assert mock_karaoke.queue_manager.queue[0]["file"] == "/songs/song3---ghi.mp4"
        assert len(mock_karaoke.queue_manager.queue) == 3

    def test_enqueue_user_limit_enforced(self, mock_karaoke):
        """Test that user song limit is enforced."""
        mock_karaoke.preferences.set("limit_user_songs_by", 2)

        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "LimitedUser")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "LimitedUser")
        result = mock_karaoke.queue_manager.enqueue("/songs/song3---ghi.mp4", "LimitedUser")

        assert result[0] is False
        assert len(mock_karaoke.queue_manager.queue) == 2

    def test_enqueue_user_limit_not_applied_to_pikaraoke(self, mock_karaoke):
        """Test that Pikaraoke user bypasses song limit."""
        mock_karaoke.preferences.set("limit_user_songs_by", 1)

        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "Pikaraoke")
        result = mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "Pikaraoke")

        assert result[0] is True
        assert len(mock_karaoke.queue_manager.queue) == 2

    def test_enqueue_user_limit_not_applied_to_randomizer(self, mock_karaoke):
        """Test that Randomizer user bypasses song limit."""
        mock_karaoke.preferences.set("limit_user_songs_by", 1)

        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "Randomizer")
        result = mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "Randomizer")

        assert result[0] is True
        assert len(mock_karaoke.queue_manager.queue) == 2


class TestQueueEdit:
    """Tests for the queue_edit method."""

    def test_queue_edit_move_up(self, mock_karaoke):
        """Test moving a song up in the queue."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        mock_karaoke.queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = mock_karaoke.queue_manager.queue_edit("/songs/song3---ghi.mp4", "up")

        assert result is True
        assert mock_karaoke.queue_manager.queue[1]["file"] == "/songs/song3---ghi.mp4"

    def test_queue_edit_move_down(self, mock_karaoke):
        """Test moving a song down in the queue."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        mock_karaoke.queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = mock_karaoke.queue_manager.queue_edit("/songs/song1---abc.mp4", "down")

        assert result is True
        assert mock_karaoke.queue_manager.queue[1]["file"] == "/songs/song1---abc.mp4"

    def test_queue_edit_delete(self, mock_karaoke):
        """Test deleting a song from the queue."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        result = mock_karaoke.queue_manager.queue_edit("/songs/song1---abc.mp4", "delete")

        assert result is True
        assert len(mock_karaoke.queue_manager.queue) == 1
        assert mock_karaoke.queue_manager.queue[0]["file"] == "/songs/song2---def.mp4"

    def test_queue_edit_move_up_first_song_fails(self, mock_karaoke):
        """Test that moving the first song up fails gracefully."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        result = mock_karaoke.queue_manager.queue_edit("/songs/song1---abc.mp4", "up")

        assert result is False
        assert mock_karaoke.queue_manager.queue[0]["file"] == "/songs/song1---abc.mp4"

    def test_queue_edit_move_down_last_song_fails(self, mock_karaoke):
        """Test that moving the last song down fails gracefully."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        result = mock_karaoke.queue_manager.queue_edit("/songs/song2---def.mp4", "down")

        assert result is False
        assert mock_karaoke.queue_manager.queue[1]["file"] == "/songs/song2---def.mp4"

    def test_queue_edit_nonexistent_song_fails(self, mock_karaoke):
        """Test that editing a non-existent song fails."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = mock_karaoke.queue_manager.queue_edit("nonexistent.mp4", "delete")

        assert result is False
        assert len(mock_karaoke.queue_manager.queue) == 1

    def test_queue_edit_invalid_action_fails(self, mock_karaoke):
        """Test that an invalid action fails."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = mock_karaoke.queue_manager.queue_edit("song1---abc.mp4", "invalid")

        assert result is False


class TestQueueAddRandom:
    """Tests for the queue_add_random method."""

    def test_queue_add_random_adds_songs(self, mock_karaoke_with_songs):
        """Test that random songs are added to the queue."""
        result = mock_karaoke_with_songs.queue_manager.queue_add_random(3)

        assert result is True
        assert len(mock_karaoke_with_songs.queue_manager.queue) == 3

    def test_queue_add_random_no_duplicates(self, mock_karaoke_with_songs):
        """Test that random doesn't add songs already in queue."""
        mock_karaoke_with_songs.queue_manager.enqueue(
            "/songs/Artist - Song One---abc123.mp4", "User1"
        )

        mock_karaoke_with_songs.queue_manager.queue_add_random(4)

        files = [item["file"] for item in mock_karaoke_with_songs.queue_manager.queue]
        assert len(files) == len(set(files))  # No duplicates

    def test_queue_add_random_empty_library_fails(self, mock_karaoke):
        """Test that adding random from empty library fails."""
        result = mock_karaoke.queue_manager.queue_add_random(3)

        assert result is False
        assert len(mock_karaoke.queue_manager.queue) == 0

    def test_queue_add_random_partial_when_not_enough_songs(self, mock_karaoke_with_songs):
        """Test that it adds what it can when requesting more than available."""
        result = mock_karaoke_with_songs.queue_manager.queue_add_random(10)

        assert result is False  # Returns False when ran out
        assert len(mock_karaoke_with_songs.queue_manager.queue) == 5  # Added all available

    def test_only_well_known_songs_are_picked(self, mock_karaoke_with_songs):
        """A song below the floor, with no view count, or in a foreign language is never picked."""
        k = mock_karaoke_with_songs
        below, uncounted, foreign = (
            "/songs/Artist - Song One---abc123.mp4",
            "/songs/Artist - Song Two---def456.mp4",
            "/songs/Band - 海闊天空---xyz789.mp4",
        )
        k.song_manager.songs.add(foreign)
        k.view_counts[foreign] = 2_000_000_000
        k.view_counts[below] = 99_999_999
        del k.view_counts[uncounted]

        k.queue_manager.queue_add_random(10)

        picked = {item["file"] for item in k.queue_manager.queue}
        assert picked == {
            "/songs/Artist - Song Three---ghi789.mp4",
            "/songs/Another Artist - Track---jkl012.mp4",
            "/songs/Band - Hit Song---mno345.mp4",
        }

    def test_the_floor_follows_the_setting_at_each_press(self, mock_karaoke_with_songs):
        """Changing the Info page setting applies at the next press, no restart."""
        k = mock_karaoke_with_songs

        k.preferences.set("random_min_views", "1000000000")
        k.queue_manager.queue_add_random(5)

        assert {item["file"] for item in k.queue_manager.queue} == {
            "/songs/Artist - Song One---abc123.mp4",
            "/songs/Artist - Song Two---def456.mp4",
        }  # the second is exactly at the floor

    @pytest.mark.parametrize("saved", ["", "100M"])
    def test_a_floor_that_is_no_number_falls_back_to_the_default(
        self, mock_karaoke_with_songs, saved
    ):
        """A cleared or hand-edited config value must not break the button."""
        k = mock_karaoke_with_songs
        k.view_counts["/songs/Artist - Song One---abc123.mp4"] = 99_999_999

        k.preferences.set("random_min_views", saved)
        k.queue_manager.queue_add_random(5)

        picked = {item["file"] for item in k.queue_manager.queue}
        assert picked and "/songs/Artist - Song One---abc123.mp4" not in picked

    def test_the_songs_are_dealt_to_the_guests_who_joined(self, mock_karaoke_with_songs):
        """Each joined guest gets a song before anyone gets a second one."""
        k = mock_karaoke_with_songs
        for name in ("Alice", "Bob"):
            k.singers.save(None, name, SingerSettings(0, 0.4, "karaoke"))

        k.queue_manager.queue_add_random(3)

        users = [item["user"] for item in k.queue_manager.queue]
        assert sorted(Counter(users).values()) == [1, 2]  # both guests, one with the extra song
        assert set(users) == {"Alice", "Bob"}
        assert users[0] != users[1]  # fair queue is on: each guest's first song comes first

    def test_a_rename_between_the_guest_read_and_the_deal_reads_the_guests_again(
        self, mock_karaoke_with_songs
    ):
        """Songs dealt to the old name would belong to nobody, and to whoever takes it next."""
        k = mock_karaoke_with_songs
        reads = []

        def guests_then_bob_renames():
            reads.append(1)
            if len(reads) == 1:
                k.queue_manager.rename_user("Bob", "Robert")  # finishes before the deal
                return ["Bob"]
            return ["Robert"]

        k.queue_manager._get_guests = guests_then_bob_renames
        k.queue_manager.queue_add_random(2)

        assert len(reads) == 2
        assert [item["user"] for item in k.queue_manager.queue] == ["Robert", "Robert"]

    def test_no_guests_gives_the_songs_to_the_randomizer(self, mock_karaoke_with_songs):
        mock_karaoke_with_songs.queue_manager.queue_add_random(2)

        assert {item["user"] for item in mock_karaoke_with_songs.queue_manager.queue} == {
            "Randomizer"
        }


class TestQueueClear:
    """Tests for the queue_clear method."""

    def test_queue_clear_empties_queue(self, mock_karaoke):
        """Test that queue_clear removes all songs."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        mock_karaoke.queue_manager.queue_clear()

        assert len(mock_karaoke.queue_manager.queue) == 0


class TestIsSongInQueue:
    """Tests for the is_song_in_queue method."""

    def test_is_song_in_queue_true(self, mock_karaoke):
        """Test detection of song in queue."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert mock_karaoke.queue_manager.is_song_in_queue("/songs/song1---abc.mp4") is True

    def test_is_song_in_queue_false(self, mock_karaoke):
        """Test detection of song not in queue."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert mock_karaoke.queue_manager.is_song_in_queue("/songs/other---xyz.mp4") is False

    def test_is_song_in_queue_empty(self, mock_karaoke):
        """Test with empty queue."""
        assert mock_karaoke.queue_manager.is_song_in_queue("/songs/song1---abc.mp4") is False


class TestIsUserLimited:
    """Tests for the is_user_limited method."""

    def test_is_user_limited_disabled(self, mock_karaoke):
        """Test that limit of 0 means no limit."""
        mock_karaoke.preferences.set("limit_user_songs_by", 0)
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User1")

        assert mock_karaoke.queue_manager.is_user_limited("User1") is False

    def test_is_user_limited_under_limit(self, mock_karaoke):
        """Test user under the limit."""
        mock_karaoke.preferences.set("limit_user_songs_by", 3)
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert mock_karaoke.queue_manager.is_user_limited("User1") is False

    def test_is_user_limited_at_limit(self, mock_karaoke):
        """Test user at the limit."""
        mock_karaoke.preferences.set("limit_user_songs_by", 2)
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        mock_karaoke.queue_manager.enqueue("/songs/song2---def.mp4", "User1")

        assert mock_karaoke.queue_manager.is_user_limited("User1") is True

    def test_is_user_limited_counts_now_playing(self, mock_karaoke):
        """Test that currently playing song counts toward limit."""
        mock_karaoke.preferences.set("limit_user_songs_by", 2)
        mock_karaoke.playback_controller.now_playing_user = "User1"
        mock_karaoke.queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert mock_karaoke.queue_manager.is_user_limited("User1") is True


class TestFairQueuePosition:
    """Tests for round-robin fair queue insertion."""

    def test_fair_queue_empty_queue(self, mock_karaoke):
        """Test insertion into empty queue goes to position 0."""
        pos = mock_karaoke.queue_manager._calculate_fair_queue_position("UserA")
        assert pos == 0

    def test_fair_queue_first_song_each_user(self, mock_karaoke):
        """Test that first songs from different users append in order."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---aaa.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/song2---bbb.mp4", "UserB")
        mock_karaoke.queue_manager.enqueue("/songs/song3---ccc.mp4", "UserC")

        users = [item["user"] for item in mock_karaoke.queue_manager.queue]
        assert users == ["UserA", "UserB", "UserC"]

    def test_fair_queue_second_song_goes_after_first_round(self, mock_karaoke):
        """Test that user's second song goes after all first-round songs."""
        mock_karaoke.queue_manager.enqueue("/songs/song1---aaa.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/song2---bbb.mp4", "UserB")
        mock_karaoke.queue_manager.enqueue("/songs/song3---ccc.mp4", "UserA")  # UserA's second

        users = [item["user"] for item in mock_karaoke.queue_manager.queue]
        assert users == ["UserA", "UserB", "UserA"]

    def test_fair_queue_interleaves_users(self, mock_karaoke):
        """Test round-robin interleaving: A1, B1, A2, B2 not A1, A2, B1, B2."""
        mock_karaoke.queue_manager.enqueue("/songs/a1---aaa.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/a2---bbb.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/b1---ccc.mp4", "UserB")
        mock_karaoke.queue_manager.enqueue("/songs/b2---ddd.mp4", "UserB")

        users = [item["user"] for item in mock_karaoke.queue_manager.queue]
        # B's first song should slot in after A's first, before A's second
        assert users == ["UserA", "UserB", "UserA", "UserB"]

    def test_fair_queue_three_users_complex(self, mock_karaoke):
        """Test fair queuing with three users adding multiple songs."""
        # UserA adds 3 songs in a row
        mock_karaoke.queue_manager.enqueue("/songs/a1---a01.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/a2---a02.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/a3---a03.mp4", "UserA")
        # UserB adds 1 song
        mock_karaoke.queue_manager.enqueue("/songs/b1---b01.mp4", "UserB")
        # UserC adds 1 song
        mock_karaoke.queue_manager.enqueue("/songs/c1---c01.mp4", "UserC")

        users = [item["user"] for item in mock_karaoke.queue_manager.queue]
        # Expected: A1, B1, C1, A2, A3 (B and C slot into round 0)
        assert users == ["UserA", "UserB", "UserC", "UserA", "UserA"]

    def test_fair_queue_late_joiner_gets_fair_position(self, mock_karaoke):
        """Test that a new user joining late gets fair position."""
        # UserA adds 2 songs
        mock_karaoke.queue_manager.enqueue("/songs/a1---a01.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/a2---a02.mp4", "UserA")
        # UserB joins and adds their first song
        mock_karaoke.queue_manager.enqueue("/songs/b1---b01.mp4", "UserB")

        users = [item["user"] for item in mock_karaoke.queue_manager.queue]
        # B's first song goes after A's first (round 0), before A's second
        assert users == ["UserA", "UserB", "UserA"]

    def test_fair_queue_preserves_add_to_front(self, mock_karaoke):
        """Test that add_to_front bypasses fair queue logic."""
        mock_karaoke.queue_manager.enqueue("/songs/a1---a01.mp4", "UserA")
        mock_karaoke.queue_manager.enqueue("/songs/b1---b01.mp4", "UserB")
        mock_karaoke.queue_manager.enqueue("/songs/a2---a02.mp4", "UserA", add_to_front=True)

        # add_to_front should still put song at position 0
        assert mock_karaoke.queue_manager.queue[0]["file"] == "/songs/a2---a02.mp4"
