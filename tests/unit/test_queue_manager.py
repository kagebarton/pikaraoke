"""Unit tests for QueueManager in isolation.

These tests verify the QueueManager class independently of the Karaoke class,
ensuring queue logic is correct and maintainable.
"""

import threading

import pytest

from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.queue_manager import QueueManager
from pikaraoke.lib.tv.queue_view import ALL_PAUSED, ROWS_SHOWN, RevealCache, queue_view


def extract_title(path: str, *args) -> str:
    """Extract title from song path for testing."""
    return path.split("/")[-1].split("---")[0]


@pytest.fixture
def events():
    """Create an EventSystem instance."""
    return EventSystem()


@pytest.fixture
def preferences(tmp_path):
    """Create a PreferenceManager with a temporary config file."""
    return PreferenceManager(config_file_path=str(tmp_path / "config.ini"))


def random_queue(preferences, events, songs, guests):
    """A QueueManager whose well-known library has `songs` songs and whose guests are `guests`."""
    return QueueManager(
        preferences=preferences,
        events=events,
        get_well_known_songs=lambda: [f"/songs/song{n}---{n:03d}.mp4" for n in range(songs)],
        get_guests=lambda: list(guests),
    )


@pytest.fixture
def queue_manager(preferences, events):
    """Create a QueueManager instance with real dependencies."""
    return QueueManager(
        preferences=preferences,
        events=events,
        get_now_playing_user=lambda: None,
        filename_from_path=extract_title,
        get_well_known_songs=lambda: [
            "/songs/song1---abc.mp4",
            "/songs/song2---def.mp4",
            "/songs/song3---ghi.mp4",
        ],
    )


class TestQueueManagerInitialization:
    """Test QueueManager initialization."""

    def test_initializes_with_empty_queue(self, queue_manager):
        """QueueManager should start with an empty queue."""
        assert queue_manager.queue == []


class TestQueueManagerEnqueue:
    """Test enqueue functionality."""

    def test_enqueue_adds_song_to_empty_queue(self, queue_manager):
        """Enqueuing a song should add it to the queue."""
        result = queue_manager.enqueue("/songs/test---abc.mp4", "User1")

        assert isinstance(result, list)
        assert result[0] is True
        assert len(queue_manager.queue) == 1
        assert queue_manager.queue[0]["file"] == "/songs/test---abc.mp4"
        assert queue_manager.queue[0]["user"] == "User1"

    def test_enqueue_prevents_duplicates(self, queue_manager):
        """Enqueuing the same song twice should fail."""
        queue_manager.enqueue("/songs/test---abc.mp4", "User1")
        result = queue_manager.enqueue("/songs/test---abc.mp4", "User2")

        assert isinstance(result, list)
        assert result[0] is False
        assert "already in" in result[1].lower()
        assert len(queue_manager.queue) == 1

    @pytest.mark.parametrize("hide", ["song", "song_and_singer"])
    def test_a_duplicate_of_a_hidden_pick_does_not_say_it_is_queued(
        self, queue_manager, preferences, hide
    ):
        preferences.set("random_hide", hide)
        queue_manager.enqueue("/songs/test---abc.mp4", "Randomizer", random_pick=True)

        result = queue_manager.enqueue("/songs/test---abc.mp4", "User2")

        assert result == [False, "Can't add this song right now: test"]
        assert len(queue_manager.queue) == 1

    def test_a_duplicate_of_a_shown_pick_says_it_is_queued(self, queue_manager):
        queue_manager.enqueue("/songs/test---abc.mp4", "Randomizer", random_pick=True)

        result = queue_manager.enqueue("/songs/test---abc.mp4", "User2")

        assert result == [False, "Song is already in the queue: test"]

    @pytest.mark.parametrize("hide, shown", [("show", True), ("song", False)])
    def test_guests_see_a_pick_queued_only_when_it_is_not_hidden(
        self, queue_manager, preferences, hide, shown
    ):
        preferences.set("random_hide", hide)
        queue_manager.enqueue("/songs/test---abc.mp4", "Randomizer", random_pick=True)

        assert queue_manager.shows_as_queued("/songs/test---abc.mp4") is shown
        assert queue_manager.shows_as_queued("/songs/other---def.mp4") is False

    def test_enqueue_respects_user_limit(self, preferences, events):
        """Enqueuing should fail when user limit is reached."""
        preferences.set("limit_user_songs_by", 2)
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=extract_title,
        )

        qm.enqueue("/songs/song1---abc.mp4", "LimitedUser")
        qm.enqueue("/songs/song2---def.mp4", "LimitedUser")
        result = qm.enqueue("/songs/song3---ghi.mp4", "LimitedUser")

        assert isinstance(result, list)
        assert result[0] is False
        assert len(qm.queue) == 2

    def test_enqueue_to_front_inserts_at_beginning(self, queue_manager):
        """Enqueuing with add_to_front should insert at position 0."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2", add_to_front=True)

        assert len(queue_manager.queue) == 2
        assert queue_manager.queue[0]["file"] == "/songs/song2---def.mp4"
        assert queue_manager.queue[1]["file"] == "/songs/song1---abc.mp4"

    def test_enqueue_emits_queue_update(self, queue_manager):
        """Enqueuing should emit queue_update event."""
        captured = []
        queue_manager._events.on("queue_update", lambda: captured.append(True))
        queue_manager.enqueue("/songs/test---abc.mp4", "User1")

        assert len(captured) == 1

    def test_enqueue_emits_now_playing_update(self, queue_manager):
        """Enqueuing should emit now_playing_update event."""
        captured = []
        queue_manager._events.on("now_playing_update", lambda: captured.append(True))
        queue_manager.enqueue("/songs/test---abc.mp4", "User1")

        assert len(captured) == 1


class TestQueueManagerFairQueue:
    """Test fair queue algorithm."""

    def test_fair_queue_interleaves_users(self, preferences, events):
        """Fair queue should interleave songs from different users."""
        preferences.set("enable_fair_queue", True)
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=extract_title,
        )

        qm.enqueue("/songs/a1---aaa.mp4", "UserA")
        qm.enqueue("/songs/a2---bbb.mp4", "UserA")
        qm.enqueue("/songs/b1---ccc.mp4", "UserB")

        users = [item["user"] for item in qm.queue]
        assert users == ["UserA", "UserB", "UserA"]

    def test_fair_queue_handles_multiple_users(self, preferences, events):
        """Fair queue should work with multiple users adding multiple songs."""
        preferences.set("enable_fair_queue", True)
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=extract_title,
        )

        qm.enqueue("/songs/a1---aaa.mp4", "UserA")
        qm.enqueue("/songs/b1---bbb.mp4", "UserB")
        qm.enqueue("/songs/c1---ccc.mp4", "UserC")
        qm.enqueue("/songs/a2---ddd.mp4", "UserA")
        qm.enqueue("/songs/b2---eee.mp4", "UserB")

        users = [item["user"] for item in qm.queue]
        assert users == ["UserA", "UserB", "UserC", "UserA", "UserB"]


class TestQueueManagerEdit:
    """Test queue editing functionality."""

    def test_queue_edit_move_up(self, queue_manager):
        """Moving a song up should shift it forward in queue."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = queue_manager.queue_edit("/songs/song3---ghi.mp4", "up")

        assert result is True
        assert queue_manager.queue[1]["file"] == "/songs/song3---ghi.mp4"
        assert queue_manager.queue[2]["file"] == "/songs/song2---def.mp4"

    def test_queue_edit_move_down(self, queue_manager):
        """Moving a song down should shift it backward in queue."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = queue_manager.queue_edit("/songs/song1---abc.mp4", "down")

        assert result is True
        assert queue_manager.queue[0]["file"] == "/songs/song2---def.mp4"
        assert queue_manager.queue[1]["file"] == "/songs/song1---abc.mp4"

    def test_queue_edit_delete(self, queue_manager):
        """Deleting a song should remove it from queue."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        result = queue_manager.queue_edit("/songs/song1---abc.mp4", "delete")

        assert result is True
        assert len(queue_manager.queue) == 1
        assert queue_manager.queue[0]["file"] == "/songs/song2---def.mp4"

    def test_queue_edit_nonexistent_song(self, queue_manager):
        """Editing a nonexistent song should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = queue_manager.queue_edit("/songs/nonexistent---xyz.mp4", "delete")

        assert result is False
        assert len(queue_manager.queue) == 1

    def test_queue_edit_requires_exact_match(self, queue_manager):
        """Queue edit should require exact path match, not partial match."""
        queue_manager.enqueue("/songs/love---abc.mp4", "User1")
        queue_manager.enqueue("/songs/love_shack---def.mp4", "User2")

        # Partial match should fail - "love" should not match "love_shack"
        result = queue_manager.queue_edit("love", "delete")
        assert result is False
        assert len(queue_manager.queue) == 2

        # Exact match should succeed
        result = queue_manager.queue_edit("/songs/love---abc.mp4", "delete")
        assert result is True
        assert len(queue_manager.queue) == 1
        assert queue_manager.queue[0]["file"] == "/songs/love_shack---def.mp4"

    def test_queue_edit_emits_events(self, queue_manager):
        """Successful queue edit should emit queue_update and now_playing_update."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        queue_updates = []
        now_playing_updates = []
        queue_manager._events.on("queue_update", lambda: queue_updates.append(True))
        queue_manager._events.on("now_playing_update", lambda: now_playing_updates.append(True))

        queue_manager.queue_edit("/songs/song1---abc.mp4", "delete")

        assert len(queue_updates) == 1
        assert len(now_playing_updates) == 1


class TestQueueManagerMoveToTopBottom:
    """Test move_to_top and move_to_bottom functionality."""

    def test_move_to_top_moves_song_to_front(self, queue_manager):
        """Moving a song to top should place it at index 0."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = queue_manager.move_to_top("/songs/song3---ghi.mp4")

        assert result is True
        assert queue_manager.queue[0]["file"] == "/songs/song3---ghi.mp4"
        assert queue_manager.queue[1]["file"] == "/songs/song1---abc.mp4"
        assert queue_manager.queue[2]["file"] == "/songs/song2---def.mp4"

    def test_move_to_top_fails_if_already_at_top(self, queue_manager):
        """Moving first song to top should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        result = queue_manager.move_to_top("/songs/song1---abc.mp4")

        assert result is False
        assert queue_manager.queue[0]["file"] == "/songs/song1---abc.mp4"

    def test_move_to_top_fails_if_not_found(self, queue_manager):
        """Moving nonexistent song to top should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = queue_manager.move_to_top("/songs/nonexistent---xyz.mp4")

        assert result is False

    def test_move_to_bottom_moves_song_to_end(self, queue_manager):
        """Moving a song to bottom should place it at last index."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = queue_manager.move_to_bottom("/songs/song1---abc.mp4")

        assert result is True
        assert queue_manager.queue[0]["file"] == "/songs/song2---def.mp4"
        assert queue_manager.queue[1]["file"] == "/songs/song3---ghi.mp4"
        assert queue_manager.queue[2]["file"] == "/songs/song1---abc.mp4"

    def test_move_to_bottom_fails_if_already_at_bottom(self, queue_manager):
        """Moving last song to bottom should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        result = queue_manager.move_to_bottom("/songs/song2---def.mp4")

        assert result is False
        assert queue_manager.queue[1]["file"] == "/songs/song2---def.mp4"

    def test_move_to_bottom_fails_if_not_found(self, queue_manager):
        """Moving nonexistent song to bottom should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = queue_manager.move_to_bottom("/songs/nonexistent---xyz.mp4")

        assert result is False

    def test_move_to_top_emits_events(self, queue_manager):
        """Successful move_to_top should emit queue_update and now_playing_update."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        queue_updates = []
        now_playing_updates = []
        queue_manager._events.on("queue_update", lambda: queue_updates.append(True))
        queue_manager._events.on("now_playing_update", lambda: now_playing_updates.append(True))

        queue_manager.move_to_top("/songs/song2---def.mp4")

        assert len(queue_updates) == 1
        assert len(now_playing_updates) == 1

    def test_move_to_bottom_emits_events(self, queue_manager):
        """Successful move_to_bottom should emit queue_update and now_playing_update."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        queue_updates = []
        now_playing_updates = []
        queue_manager._events.on("queue_update", lambda: queue_updates.append(True))
        queue_manager._events.on("now_playing_update", lambda: now_playing_updates.append(True))

        queue_manager.move_to_bottom("/songs/song1---abc.mp4")

        assert len(queue_updates) == 1
        assert len(now_playing_updates) == 1


class TestQueueManagerReorder:
    """Test queue reordering functionality."""

    def test_reorder_moves_song_forward(self, queue_manager):
        """Reordering should move a song from later position to earlier position."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = queue_manager.reorder(2, 0)

        assert result is True
        assert queue_manager.queue[0]["file"] == "/songs/song3---ghi.mp4"
        assert queue_manager.queue[1]["file"] == "/songs/song1---abc.mp4"
        assert queue_manager.queue[2]["file"] == "/songs/song2---def.mp4"

    def test_reorder_moves_song_backward(self, queue_manager):
        """Reordering should move a song from earlier position to later position."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")

        result = queue_manager.reorder(0, 2)

        assert result is True
        assert queue_manager.queue[0]["file"] == "/songs/song2---def.mp4"
        assert queue_manager.queue[1]["file"] == "/songs/song3---ghi.mp4"
        assert queue_manager.queue[2]["file"] == "/songs/song1---abc.mp4"

    def test_reorder_same_index_succeeds(self, queue_manager):
        """Reordering to the same index should succeed without changes."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        result = queue_manager.reorder(1, 1)

        assert result is True
        assert queue_manager.queue[0]["file"] == "/songs/song1---abc.mp4"
        assert queue_manager.queue[1]["file"] == "/songs/song2---def.mp4"

    def test_reorder_invalid_old_index(self, queue_manager):
        """Reordering with invalid old_index should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = queue_manager.reorder(5, 0)

        assert result is False
        assert len(queue_manager.queue) == 1

    def test_reorder_invalid_new_index(self, queue_manager):
        """Reordering with invalid new_index should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = queue_manager.reorder(0, 5)

        assert result is False
        assert len(queue_manager.queue) == 1

    def test_reorder_negative_index(self, queue_manager):
        """Reordering with negative index should return False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = queue_manager.reorder(-1, 0)

        assert result is False

    def test_reorder_emits_events(self, queue_manager):
        """Successful reorder should emit queue_update and now_playing_update."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        queue_updates = []
        now_playing_updates = []
        queue_manager._events.on("queue_update", lambda: queue_updates.append(True))
        queue_manager._events.on("now_playing_update", lambda: now_playing_updates.append(True))

        queue_manager.reorder(1, 0)

        assert len(queue_updates) == 1
        assert len(now_playing_updates) == 1


class TestQueueManagerPopNext:
    """Test pop_next functionality."""

    def test_pop_next_returns_first_song(self, queue_manager):
        """Popping next should return the first song in queue."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        song = queue_manager.pop_next()

        assert song is not None
        assert song["file"] == "/songs/song1---abc.mp4"
        assert song["user"] == "User1"
        assert len(queue_manager.queue) == 1
        assert queue_manager.queue[0]["file"] == "/songs/song2---def.mp4"

    def test_pop_next_from_empty_queue(self, queue_manager):
        """Popping from empty queue should return None."""
        song = queue_manager.pop_next()

        assert song is None
        assert len(queue_manager.queue) == 0

    def test_pop_next_does_not_emit_queue_update(self, queue_manager):
        """Popping next should NOT emit queue_update to avoid UI flicker.

        Queue updates during playback transitions are handled by the now_playing
        event from the playback controller.
        """
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        captured = []
        queue_manager._events.on("queue_update", lambda: captured.append(True))

        queue_manager.pop_next()

        assert len(captured) == 0

    def test_pop_next_preserves_song_data(self, queue_manager):
        """Popping next should preserve all song data."""
        queue_manager.enqueue("/songs/test---abc.mp4", "TestUser")

        song = queue_manager.pop_next()

        assert song is not None
        assert song["file"] == "/songs/test---abc.mp4"
        assert song["user"] == "TestUser"
        assert song["title"] == "test"

    def test_pop_next_skips_paused_songs(self, queue_manager):
        """Popping next should skip paused songs and return the first non-paused one."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "User3")
        # Pause the first song
        queue_manager.queue[0]["paused"] = True

        song = queue_manager.pop_next()

        assert song is not None
        assert song["file"] == "/songs/song2---def.mp4"
        assert len(queue_manager.queue) == 2
        # The paused song should still be in the queue
        assert queue_manager.queue[0]["file"] == "/songs/song1---abc.mp4"
        assert queue_manager.queue[0]["paused"] is True

    def test_pop_next_returns_none_when_all_paused(self, queue_manager):
        """Popping next should return None when all songs are paused."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.queue[0]["paused"] = True
        queue_manager.queue[1]["paused"] = True

        song = queue_manager.pop_next()

        assert song is None
        assert len(queue_manager.queue) == 2

    def test_pop_next_waits_for_the_queue_lock(self, queue_manager):
        """A worker thread holding the lock sees the queue change in one step."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        finished = threading.Event()

        def pop():
            queue_manager.pop_next()
            finished.set()

        with queue_manager.lock:
            threading.Thread(target=pop, daemon=True).start()
            assert not finished.wait(0.1)

        assert finished.wait(1)


class TestQueueManagerClear:
    """Test queue clearing."""

    def test_queue_clear_empties_queue(self, queue_manager):
        """Clearing the queue should remove all songs."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        queue_manager.queue_clear()

        assert len(queue_manager.queue) == 0

    def test_queue_clear_emits_skip_requested(self, queue_manager):
        """Clearing the queue should emit skip_requested event."""
        captured = []
        queue_manager._events.on("skip_requested", lambda: captured.append(True))
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        queue_manager.queue_clear()

        assert len(captured) == 1

    def test_queue_clear_emits_queue_update(self, queue_manager):
        """Clearing the queue should emit queue_update event."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        captured = []
        queue_manager._events.on("queue_update", lambda: captured.append(True))

        queue_manager.queue_clear()

        assert len(captured) == 1

    def test_queue_clear_emits_skip_requested_after_releasing_the_lock(self, queue_manager):
        """skip_requested takes the playback lock, so the queue lock must be free by then."""
        lock_free = []

        def probe():
            acquired = queue_manager.lock.acquire(blocking=False)
            if acquired:
                queue_manager.lock.release()
            lock_free.append(acquired)

        def on_skip():
            thread = threading.Thread(target=probe)
            thread.start()
            thread.join()

        queue_manager._events.on("skip_requested", on_skip)
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        queue_manager.queue_clear()

        assert lock_free == [True]


class TestQueueManagerHasPlayableSong:
    """Test has_playable_song functionality."""

    def test_has_playable_song_true_with_unpaused_songs(self, queue_manager):
        """has_playable_song should return True when there are unpaused songs."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert queue_manager.has_playable_song() is True

    def test_has_playable_song_false_with_empty_queue(self, queue_manager):
        """has_playable_song should return False when queue is empty."""
        assert queue_manager.has_playable_song() is False

    def test_has_playable_song_false_when_all_paused(self, queue_manager):
        """has_playable_song should return False when all songs are paused."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.queue[0]["paused"] = True

        assert queue_manager.has_playable_song() is False

    def test_has_playable_song_true_with_mixed_pause_state(self, queue_manager):
        """has_playable_song should return True when at least one song is not paused."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")
        queue_manager.queue[0]["paused"] = True

        assert queue_manager.has_playable_song() is True


class TestQueueManagerTogglePause:
    """Test toggle_pause_song (admin per-song) and set_paused_user (step-away) functionality."""

    def test_toggle_pause_sets_song_to_paused(self, queue_manager):
        """Toggling pause on an unpaused song should set paused to True."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        result = queue_manager.toggle_pause_song("/songs/song1---abc.mp4")

        assert result is True
        assert queue_manager.queue[0]["paused"] is True

    def test_toggle_pause_unpauses_song(self, queue_manager):
        """Toggling pause on a paused song should set paused to False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.queue[0]["paused"] = True

        result = queue_manager.toggle_pause_song("/songs/song1---abc.mp4")

        assert result is True
        assert queue_manager.queue[0]["paused"] is False

    def test_toggle_pause_returns_false_for_nonexistent_song(self, queue_manager):
        """Toggling pause on a nonexistent song should return False."""
        result = queue_manager.toggle_pause_song("/songs/nonexistent---xyz.mp4")

        assert result is False

    def test_toggle_pause_emits_queue_update(self, queue_manager):
        """Toggling pause should emit queue_update event."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        captured = []
        queue_manager._events.on("queue_update", lambda: captured.append(True))

        queue_manager.toggle_pause_song("/songs/song1---abc.mp4")

        assert len(captured) == 1

    def test_toggle_pause_emits_now_playing_update(self, queue_manager):
        """Toggling pause should emit now_playing_update event."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        captured = []
        queue_manager._events.on("now_playing_update", lambda: captured.append(True))

        queue_manager.toggle_pause_song("/songs/song1---abc.mp4")

        assert len(captured) == 1

    # set_paused_user tests

    def test_set_paused_user_pauses_all_songs(self, queue_manager):
        """set_paused_user pauses all of a user's songs when any are unpaused."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User1")

        result = queue_manager.set_paused_user("User1", True)

        assert result is True
        assert all(item["paused"] is True for item in queue_manager.queue)

    def test_set_paused_user_unpauses_all_songs(self, queue_manager):
        """set_paused_user unpauses all songs when all are already paused."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User1")
        for item in queue_manager.queue:
            item["paused"] = True

        result = queue_manager.set_paused_user("User1", False)

        assert result is True
        assert all(item["paused"] is False for item in queue_manager.queue)

    def test_set_paused_user_only_affects_that_user(self, queue_manager):
        """set_paused_user does not affect other users' songs."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.enqueue("/songs/song2---def.mp4", "User2")

        queue_manager.set_paused_user("User1", True)

        assert queue_manager.queue[0]["paused"] is True
        assert queue_manager.queue[1]["paused"] is False

    def test_set_paused_user_ignores_a_failed_song_when_unpausing(self, queue_manager):
        """A failed song cannot be paused, so it must not keep the rest from unpausing."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1", waiting="failed")
        queue_manager.enqueue("/songs/song2---def.mp4", "User1")
        queue_manager.queue[1]["paused"] = True

        result = queue_manager.set_paused_user("User1", False)

        assert result is True
        assert [item["paused"] for item in queue_manager.queue] == [False, False]

    def test_set_paused_user_pauses_a_failed_song_with_the_rest(self, queue_manager):
        """A failed song retried while its singer is away must come back paused."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1", waiting="failed")
        queue_manager.enqueue("/songs/song2---def.mp4", "User1")

        queue_manager.set_paused_user("User1", True)
        assert [item["paused"] for item in queue_manager.queue] == [True, True]

        # The retry works: QueueHold clears `waiting` and nothing else
        queue_manager.queue[0]["waiting"] = None
        assert queue_manager.pop_next() is None

    def test_set_paused_user_with_only_failed_songs_does_nothing(self, queue_manager):
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1", waiting="failed")

        assert queue_manager.set_paused_user("User1", True) is False
        assert queue_manager.queue[0]["paused"] is False

    def test_set_paused_user_returns_false_for_unknown_user(self, queue_manager):
        """set_paused_user returns False when the user has no queued songs."""
        result = queue_manager.set_paused_user("Ghost", True)

        assert result is False

    def test_set_paused_user_emits_notification(self, queue_manager):
        """set_paused_user emits a notification when pausing."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        captured = []
        queue_manager._events.on("notification", lambda msg, cat: captured.append((msg, cat)))

        queue_manager.set_paused_user("User1", True)

        assert len(captured) == 1
        assert "paused" in captured[0][0].lower()

    def test_set_paused_user_unpause_notification(self, queue_manager):
        """set_paused_user emits a notification when unpausing."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")
        queue_manager.queue[0]["paused"] = True
        captured = []
        queue_manager._events.on("notification", lambda msg, cat: captured.append((msg, cat)))

        queue_manager.set_paused_user("User1", False)

        assert len(captured) == 1
        assert "back" in captured[0][0].lower()


class TestQueueManagerEnqueuePausedField:
    """Test that enqueue initializes the paused field."""

    def test_enqueue_initializes_paused_false(self, queue_manager):
        """Enqueue should initialize paused field to False."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert queue_manager.queue[0]["paused"] is False

    def test_enqueue_paused_field_present(self, queue_manager):
        """Enqueue should include paused field in queue item."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert "paused" in queue_manager.queue[0]


class TestQueueManagerHeldItems:
    """Held items keep a slot without being playable; a singer's ready song takes their turn."""

    @pytest.fixture(params=[True, False], ids=["round-robin", "plain"])
    def qm(self, request, preferences, events):
        preferences.set("enable_fair_queue", request.param)
        return QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=extract_title,
        )

    def test_every_new_item_has_waiting(self, queue_manager):
        queue_manager.enqueue("/songs/a---aaa.mp4", "User1")
        queue_manager.enqueue("https://youtu.be/x", "User1", waiting="download")

        assert [item["waiting"] for item in queue_manager.queue] == [None, "download"]

    def test_enqueue_uses_the_given_title(self, queue_manager):
        queue_manager.enqueue("https://youtu.be/x", "User1", waiting="download", title="Given")

        assert queue_manager.queue[0]["title"] == "Given"

    def test_enqueue_derives_the_title_without_one(self, queue_manager):
        queue_manager.enqueue("/songs/Derived---aaa.mp4", "User1")

        assert queue_manager.queue[0]["title"] == "Derived"

    def test_is_playable_needs_neither_pause_nor_hold(self):
        assert QueueManager.is_playable({"paused": False, "waiting": None}) is True
        assert QueueManager.is_playable({"paused": True, "waiting": None}) is False
        assert QueueManager.is_playable({"paused": False, "waiting": "pick"}) is False
        assert QueueManager.is_playable({"paused": False, "waiting": "failed"}) is False
        assert QueueManager.is_playable({"user": "U", "file": "f"}) is True

    def test_pop_next_skips_a_held_item_and_leaves_it(self, qm):
        qm.enqueue("https://youtu.be/x", "User1", waiting="download")
        qm.enqueue("/songs/b---bbb.mp4", "User2")

        song = qm.pop_next()

        assert song["file"] == "/songs/b---bbb.mp4"
        assert [item["file"] for item in qm.queue] == ["https://youtu.be/x"]

    def test_pop_next_returns_none_when_only_held_items_remain(self, qm):
        qm.enqueue("https://youtu.be/x", "User1", waiting="processing")

        assert qm.pop_next() is None
        assert len(qm.queue) == 1

    def test_has_playable_song_ignores_held_items(self, qm):
        qm.enqueue("https://youtu.be/x", "User1", waiting="download")
        assert qm.has_playable_song() is False

        qm.enqueue("/songs/b---bbb.mp4", "User2")
        assert qm.has_playable_song() is True

    def test_ready_song_takes_the_singers_earliest_held_turn(self, qm):
        qm.enqueue("/songs/held---hhh.mp4", "User1", waiting="processing")
        qm.enqueue("/songs/b1---bbb.mp4", "User2")
        qm.enqueue("/songs/a2---aaa.mp4", "User1")

        song = qm.pop_next()

        assert song["file"] == "/songs/a2---aaa.mp4"
        assert [item["file"] for item in qm.queue] == [
            "/songs/b1---bbb.mp4",
            "/songs/held---hhh.mp4",
        ]

    def test_a_held_song_with_no_later_ready_song_of_its_singer_stays_first(self, qm):
        qm.enqueue("/songs/held---hhh.mp4", "User1", waiting="processing")
        qm.enqueue("/songs/b1---bbb.mp4", "User2")
        qm.enqueue("/songs/b2---ccc.mp4", "User2")

        assert qm.pop_next()["file"] == "/songs/b1---bbb.mp4"
        assert [item["file"] for item in qm.queue] == [
            "/songs/held---hhh.mp4",
            "/songs/b2---ccc.mp4",
        ]

    def test_round_robin_plays_the_ready_song_and_the_held_one_takes_its_slot(
        self, preferences, events
    ):
        preferences.set("enable_fair_queue", True)
        qm = QueueManager(preferences=preferences, events=events, filename_from_path=extract_title)
        qm.enqueue("/songs/held---hhh.mp4", "UserA", waiting="download")
        qm.enqueue("/songs/a2---aaa.mp4", "UserA")
        qm.enqueue("/songs/b1---bbb.mp4", "UserB")
        qm.enqueue("/songs/c1---ccc.mp4", "UserC")
        assert [item["file"] for item in qm.queue] == [
            "/songs/held---hhh.mp4",
            "/songs/b1---bbb.mp4",
            "/songs/c1---ccc.mp4",
            "/songs/a2---aaa.mp4",
        ]

        assert qm.pop_next()["file"] == "/songs/a2---aaa.mp4"
        assert [item["file"] for item in qm.queue] == [
            "/songs/b1---bbb.mp4",
            "/songs/c1---ccc.mp4",
            "/songs/held---hhh.mp4",
        ]

    def test_held_song_moves_back_to_the_ready_songs_slot(self, preferences, events):
        preferences.set("enable_fair_queue", False)
        qm = QueueManager(
            preferences=preferences,
            events=events,
            filename_from_path=extract_title,
        )
        qm.enqueue("/songs/held-a---aaa.mp4", "User1", waiting="processing")
        qm.enqueue("/songs/held-b---bbb.mp4", "User2", waiting="processing")
        qm.enqueue("/songs/a2---ccc.mp4", "User1")
        qm.enqueue("/songs/c1---ddd.mp4", "User3")

        song = qm.pop_next()

        assert song["file"] == "/songs/a2---ccc.mp4"
        assert [item["file"] for item in qm.queue] == [
            "/songs/held-b---bbb.mp4",
            "/songs/held-a---aaa.mp4",
            "/songs/c1---ddd.mp4",
        ]

    def test_a_failed_item_never_plays_has_no_turn_and_keeps_its_place(self, qm):
        qm.enqueue("/songs/failed---fff.mp4", "User1", waiting="failed")
        qm.enqueue("/songs/b1---bbb.mp4", "User2")
        qm.enqueue("/songs/a2---aaa.mp4", "User1")

        assert qm.pop_next()["file"] == "/songs/b1---bbb.mp4"
        assert [item["file"] for item in qm.queue] == [
            "/songs/failed---fff.mp4",
            "/songs/a2---aaa.mp4",
        ]
        assert qm.pop_next()["file"] == "/songs/a2---aaa.mp4"
        assert qm.pop_next() is None
        assert [item["file"] for item in qm.queue] == ["/songs/failed---fff.mp4"]
        assert qm.has_playable_song() is False

    def test_no_swap_for_another_singers_held_item(self, qm):
        qm.enqueue("/songs/held---hhh.mp4", "User2", waiting="processing")
        qm.enqueue("/songs/a1---aaa.mp4", "User1")

        assert qm.pop_next()["file"] == "/songs/a1---aaa.mp4"
        assert [item["file"] for item in qm.queue] == ["/songs/held---hhh.mp4"]

    def test_no_swap_for_a_paused_held_item(self, preferences, events):
        preferences.set("enable_fair_queue", False)
        qm = QueueManager(preferences=preferences, events=events, filename_from_path=extract_title)
        qm.enqueue("/songs/held---hhh.mp4", "User1", waiting="processing")
        qm.enqueue("/songs/a2---aaa.mp4", "User1")
        qm.queue[0]["paused"] = True

        assert qm.pop_next()["file"] == "/songs/a2---aaa.mp4"
        assert qm.queue[0]["file"] == "/songs/held---hhh.mp4"

    def test_the_earliest_of_two_held_items_moves(self, preferences, events):
        preferences.set("enable_fair_queue", False)
        qm = QueueManager(preferences=preferences, events=events, filename_from_path=extract_title)
        qm.enqueue("/songs/h1---111.mp4", "User1", waiting="processing")
        qm.enqueue("/songs/h2---222.mp4", "User1", waiting="pick")
        qm.enqueue("/songs/a3---333.mp4", "User1")

        assert qm.pop_next()["file"] == "/songs/a3---333.mp4"
        assert [item["file"] for item in qm.queue] == [
            "/songs/h2---222.mp4",
            "/songs/h1---111.mp4",
        ]

    def test_round_robin_counts_a_held_item_in_its_singers_round(self, preferences, events):
        preferences.set("enable_fair_queue", True)
        qm = QueueManager(preferences=preferences, events=events, filename_from_path=extract_title)
        qm.enqueue("https://youtu.be/x", "UserA", waiting="download", title="Held")
        qm.enqueue("/songs/a2---aaa.mp4", "UserA")
        qm.enqueue("/songs/b1---bbb.mp4", "UserB")

        assert [item["user"] for item in qm.queue] == ["UserA", "UserB", "UserA"]

    def test_upcoming_is_what_pop_next_will_play_and_changes_nothing(self, preferences, events):
        preferences.set("enable_fair_queue", False)
        qm = QueueManager(preferences=preferences, events=events, filename_from_path=extract_title)
        qm.enqueue("/songs/ha1---111.mp4", "User1", waiting="processing")
        qm.enqueue("/songs/pb1---222.mp4", "User2")
        qm.enqueue("/songs/hc1---333.mp4", "User3", waiting="pick")
        qm.enqueue("/songs/a2---444.mp4", "User1")
        qm.enqueue("/songs/b2---555.mp4", "User2")
        qm.enqueue("/songs/b3---666.mp4", "User2")
        qm.queue[1]["paused"] = True
        before = list(qm.queue)

        upcoming = qm.upcoming(10)

        assert qm.queue == before
        assert all(a is b for a, b in zip(qm.queue, before))
        assert [song["file"] for song in qm.upcoming(2)] == [s["file"] for s in upcoming[:2]]
        popped = []
        while (song := qm.pop_next()) is not None:
            popped.append(song)
        assert upcoming == popped
        assert [song["file"] for song in popped] == [
            "/songs/a2---444.mp4",
            "/songs/b2---555.mp4",
            "/songs/b3---666.mp4",
        ]


class TestQueueManagerRandom:
    """Test random song addition."""

    def test_queue_add_random_adds_songs(self, queue_manager):
        """Adding random songs should populate the queue."""
        result = queue_manager.queue_add_random(2)

        assert result is True
        assert len(queue_manager.queue) == 2

    def test_queue_add_random_avoids_duplicates(self, queue_manager):
        """Random songs should not duplicate existing queue items."""
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        queue_manager.queue_add_random(2)

        files = [item["file"] for item in queue_manager.queue]
        assert "/songs/song1---abc.mp4" in files
        assert len(files) == 3
        assert len(set(files)) == 3  # No duplicates

    def test_the_song_playing_now_is_not_dealt(self, preferences, events):
        qm = random_queue(preferences, events, songs=3, guests=[])
        qm._get_now_playing_file = lambda: "/songs/song1---001.mp4"

        assert qm.queue_add_random(3) is False

        assert sorted(item["file"] for item in qm.queue) == [
            "/songs/song0---000.mp4",
            "/songs/song2---002.mp4",
        ]

    def test_the_song_popped_to_play_is_not_dealt_before_it_plays(self, preferences, events):
        """Between pop_next and play_file the song is neither queued nor marked playing."""
        qm = random_queue(preferences, events, songs=3, guests=[])
        qm.enqueue("/songs/song1---001.mp4", "Alice")
        qm.pop_next()

        assert qm.queue_add_random(3) is False

        assert sorted(item["file"] for item in qm.queue) == [
            "/songs/song0---000.mp4",
            "/songs/song2---002.mp4",
        ]

    def test_queue_add_random_with_insufficient_songs(self, preferences, events):
        """Adding more random songs than available should return False."""
        qm = random_queue(preferences, events, songs=2, guests=[])

        result = qm.queue_add_random(5)

        assert result is False
        assert len(qm.queue) == 2

    def test_no_guests_gives_every_song_to_the_randomizer(self, preferences, events):
        qm = random_queue(preferences, events, songs=3, guests=[])

        qm.queue_add_random(3)

        assert [item["user"] for item in qm.queue] == ["Randomizer"] * 3

    def test_three_guests_and_three_songs_give_one_each(self, preferences, events):
        qm = random_queue(preferences, events, songs=3, guests=["Alice", "Bob", "Cy"])

        qm.queue_add_random(3)

        assert sorted(item["user"] for item in qm.queue) == ["Alice", "Bob", "Cy"]

    def test_nobody_gets_a_second_song_before_everyone_has_one(self, preferences, events):
        qm = random_queue(preferences, events, songs=4, guests=["Alice", "Bob", "Cy"])

        qm.queue_add_random(4)

        users = [item["user"] for item in qm.queue]  # fair queue is off: the order dealt
        assert len(set(users[:3])) == 3
        assert users[3] in users[:3]

    def test_the_rotation_goes_on_after_a_guest_is_passed_over(self, preferences, events):
        preferences.set("limit_user_songs_by", 1)
        qm = random_queue(preferences, events, songs=3, guests=["Alice", "Bob", "Cy"])
        qm.enqueue("/songs/own---own.mp4", "Alice")  # Alice is at the limit

        qm.queue_add_random(3)

        dealt = [item["user"] for item in qm.queue[1:]]
        assert sorted(dealt) == ["Bob", "Cy", "Randomizer"]
        assert dealt[2] == "Randomizer"  # Bob and Cy are at the limit by then

    def test_every_guest_at_the_limit_sends_the_rest_to_the_randomizer(self, preferences, events):
        preferences.set("limit_user_songs_by", 1)
        qm = random_queue(preferences, events, songs=3, guests=["Alice", "Bob"])

        result = qm.queue_add_random(3)

        assert result is True  # the button still adds the number asked for
        assert sorted(item["user"] for item in qm.queue) == ["Alice", "Bob", "Randomizer"]

    def test_random_songs_post_no_notification(self, preferences, events):
        notifications = []
        events.on("notification", lambda *args: notifications.append(args))
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])

        qm.queue_add_random(2)

        assert len(qm.queue) == 2
        assert notifications == []

    def test_both_reads_come_with_the_queue_lock_free(self, preferences, events):
        """The registry's lock comes before the queue's, so the guest read can't be under it."""
        free = {}

        def free_to_another_thread():
            got = []

            def probe():
                if qm.lock.acquire(timeout=0.2):
                    got.append(True)
                    qm.lock.release()

            thread = threading.Thread(target=probe)
            thread.start()
            thread.join()
            return bool(got)

        def read(name, value):
            free[name] = free_to_another_thread()
            return value

        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_well_known_songs=lambda: read("songs", ["/songs/a---aaa.mp4"]),
            get_guests=lambda: read("guests", ["Alice"]),
        )

        qm.queue_add_random(1)

        assert free == {"songs": True, "guests": True}


class TestQueueManagerRandomReveal:
    """Random picks wait paused, marked, until start_random releases them."""

    def test_every_pick_is_added_paused_and_marked_the_randomizers_too(self, preferences, events):
        preferences.set("limit_user_songs_by", 1)
        qm = random_queue(preferences, events, songs=3, guests=["Alice"])

        qm.queue_add_random(3)

        assert {item["user"] for item in qm.queue} == {"Alice", "Randomizer"}
        assert all(item["paused"] is True and item["held_random"] is True for item in qm.queue)

    def test_a_song_added_by_hand_is_not_marked(self, queue_manager):
        queue_manager.enqueue("/songs/song1---abc.mp4", "User1")

        assert "held_random" not in queue_manager.queue[0]

    def test_start_random_releases_the_picks_and_drops_the_mark(self, preferences, events):
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])
        qm.queue_add_random(2)

        assert qm.start_random() == 2

        assert all(item["paused"] is False and "held_random" not in item for item in qm.queue)

    def test_a_song_paused_for_another_reason_stays_paused(self, preferences, events):
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])
        qm.enqueue("/songs/own---own.mp4", "Alice")
        qm.toggle_pause_song("/songs/own---own.mp4")
        qm.queue_add_random(2)

        assert qm.start_random() == 2

        assert qm.queue[0]["file"] == "/songs/own---own.mp4"
        assert qm.queue[0]["paused"] is True

    def test_start_random_tells_the_pages_once_and_a_second_call_says_nothing(
        self, preferences, events
    ):
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])
        qm.queue_add_random(2)
        heard = []
        events.on("queue_update", lambda: heard.append("queue_update"))
        events.on("now_playing_update", lambda: heard.append("now_playing_update"))

        qm.start_random()
        assert heard == ["queue_update", "now_playing_update"]

        heard.clear()
        assert qm.start_random() == 0
        assert heard == []

    def test_pausing_a_pick_by_hand_takes_it_back(self, preferences, events):
        """Unpaused and paused again by hand, the pick stays the way the toggles left it."""
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])
        qm.queue_add_random(2)
        song = qm.queue[0]["file"]
        qm.toggle_pause_song(song)
        qm.toggle_pause_song(song)

        assert qm.start_random() == 1

        assert qm.queue[0]["paused"] is True
        assert "held_random" not in qm.queue[0]

    def test_a_guest_stepping_away_takes_their_pick_back(self, preferences, events):
        qm = random_queue(preferences, events, songs=2, guests=["Alice", "Bob"])
        qm.queue_add_random(2)
        qm.set_paused_user("Alice", False)  # a held pick starts paused: unpauses
        qm.set_paused_user("Alice", True)  # steps away

        assert qm.start_random() == 1

        by_user = {item["user"]: item for item in qm.queue}
        assert by_user["Alice"]["paused"] is True
        assert by_user["Bob"]["paused"] is False

    @pytest.mark.parametrize("picks,rows", [(3, 3), (7, ROWS_SHOWN)])
    def test_the_tv_shows_the_picks_waiting_until_they_are_started(
        self, preferences, events, picks, rows
    ):
        qm = random_queue(preferences, events, songs=picks, guests=["Alice", "Bob"])

        def tv_view():
            upcoming = qm.upcoming(1)
            return queue_view(qm.queue, upcoming[0] if upcoming else None, reveals=RevealCache())

        qm.queue_add_random(picks)

        waiting = tv_view()
        assert waiting.up_next is None
        assert waiting.waiting == ALL_PAUSED
        assert len(waiting.rows) == rows
        assert {row.word for row in waiting.rows} == {"paused"}

        qm.start_random()

        assert tv_view().up_next is not None


class TestQueueManagerRandomPick:
    """A random pick keeps its mark until it plays, and no song is dealt twice in a run."""

    def test_every_pick_is_marked_the_randomizers_too_and_a_hand_added_song_is_not(
        self, preferences, events
    ):
        preferences.set("limit_user_songs_by", 1)
        qm = random_queue(preferences, events, songs=3, guests=["Alice"])
        qm.enqueue("/songs/own---own.mp4", "Bob")

        qm.queue_add_random(3)

        picks = [item for item in qm.queue if item["file"] != "/songs/own---own.mp4"]
        assert {item["user"] for item in picks} == {"Alice", "Randomizer"}
        assert all(item["random_pick"] is True for item in picks)
        assert "random_pick" not in next(i for i in qm.queue if i["user"] == "Bob")

    def test_start_and_both_toggles_leave_the_mark_on(self, preferences, events):
        qm = random_queue(preferences, events, songs=2, guests=["Alice", "Bob"])
        qm.queue_add_random(2)
        song = qm.queue[0]["file"]

        qm.start_random()
        qm.toggle_pause_song(song)
        qm.set_paused_user(qm.queue[1]["user"], True)

        assert all(item["random_pick"] is True for item in qm.queue)

    @pytest.mark.parametrize("clear_between", [False, True])
    def test_no_song_is_dealt_twice_even_after_the_queue_is_cleared(
        self, preferences, events, clear_between
    ):
        qm = random_queue(preferences, events, songs=4, guests=["Alice"])
        dealt = set()

        for _press in range(2):
            assert qm.queue_add_random(2) is True
            now = {item["file"] for item in qm.queue}
            assert len(now - dealt) == 2
            dealt |= now
            if clear_between:
                qm.queue_clear()

        assert len(dealt) == 4
        size = len(qm.queue)
        assert qm.queue_add_random(1) is False
        assert len(qm.queue) == size

    def test_a_pick_removed_from_the_queue_is_not_dealt_again(self, preferences, events):
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])
        qm.queue_add_random(1)
        gone = qm.queue[0]["file"]
        qm.queue_edit(gone, "delete")

        assert qm.queue_add_random(2) is False

        assert [item["file"] for item in qm.queue] != [gone]
        assert gone not in [item["file"] for item in qm.queue]


class TestReelPool:
    def test_a_press_stores_the_artists_and_songs_it_read_and_its_guests(self, preferences, events):
        titles = {
            "/songs/a---aaa.mp4": "Queen - Radio Ga Ga",
            "/songs/b---bbb.mp4": "Queen - Bohemian Rhapsody",
            "/songs/c---ccc.mp4": "Africa",
        }
        qm = QueueManager(
            preferences=preferences,
            events=events,
            filename_from_path=lambda path, _title=True: titles[path],
            get_well_known_songs=lambda: list(titles),
            get_guests=lambda: ["Alice", "Bob"],
        )
        assert qm.reel_pool.songs == ()

        qm.queue_add_random(1)

        pool = qm.reel_pool
        assert pool.artists == ("Queen",)
        assert pool.songs == ("Radio Ga Ga", "Bohemian Rhapsody", "Africa")
        assert sorted(pool.singers) == ["Alice", "Bob"]

    def test_re_roll_leaves_the_pool_as_it_is(self, preferences, events):
        qm = random_queue(preferences, events, songs=3, guests=["Alice"])
        qm.queue_add_random(1)
        pool = qm.reel_pool

        qm.reroll(qm.queue[0]["file"])

        assert qm.reel_pool is pool


class TestToggleUserLeavesHiddenPicksAlone:
    """With the singer hidden the guest was not told the pick exists, so their pause can't carry it."""

    @staticmethod
    def party(preferences, events, hide):
        preferences.set("random_hide", hide)
        qm = random_queue(preferences, events, songs=1, guests=["Alice"])
        qm.enqueue("/songs/own---own.mp4", "Alice")
        qm.queue_add_random(1)
        return qm

    def test_the_guests_own_song_pauses_and_unpauses_and_the_held_pick_stays(
        self, preferences, events
    ):
        qm = self.party(preferences, events, "song_and_singer")
        own, pick = qm.queue

        assert qm.set_paused_user("Alice", True) is True
        assert (own["paused"], pick["paused"], pick["held_random"]) == (True, True, True)

        assert qm.set_paused_user("Alice", False) is True
        assert (own["paused"], pick["paused"], pick["held_random"]) == (False, True, True)

    def test_a_guest_with_only_a_hidden_pick_has_nothing_to_pause(self, preferences, events):
        qm = self.party(preferences, events, "song_and_singer")
        qm.queue_edit("/songs/own---own.mp4", "delete")

        assert qm.set_paused_user("Alice", True) is False
        assert qm.queue[0]["held_random"] is True

    @pytest.mark.parametrize("hide", ["song", "show"])
    def test_with_the_singer_shown_the_pick_flips_with_the_rest(self, preferences, events, hide):
        qm = self.party(preferences, events, hide)
        qm.start_random()

        assert qm.set_paused_user("Alice", True) is True

        assert [item["paused"] for item in qm.queue] == [True, True]


class TestQueueManagerReroll:
    """Re-roll swaps a random pick for a song nobody has been dealt, in the same place."""

    @staticmethod
    def titled_queue(preferences, events, songs, guests):
        qm = random_queue(preferences, events, songs, guests)
        qm._filename_from_path = lambda path, _title=True: extract_title(path)
        return qm

    def test_the_song_is_swapped_in_place_and_the_rest_of_the_item_stays(self, preferences, events):
        qm = self.titled_queue(preferences, events, songs=4, guests=["Alice", "Bob"])
        qm.queue_add_random(2)
        qm.toggle_pause_song(qm.queue[1]["file"])  # a hand toggle: held_random goes
        before = [dict(item) for item in qm.queue]
        dealt_before = set(qm._dealt)

        new_title = qm.reroll(before[1]["file"])

        after = qm.queue[1]
        assert new_title == after["title"] == extract_title(after["file"])
        assert after["file"] not in dealt_before
        assert after["file"] in qm._dealt
        assert {k: v for k, v in after.items() if k not in ("file", "title")} == {
            k: v for k, v in before[1].items() if k not in ("file", "title")
        }
        assert qm.queue[0] == before[0]

    def test_the_song_rerolled_away_is_never_dealt_again(self, preferences, events):
        qm = random_queue(preferences, events, songs=3, guests=["Alice"])
        qm.queue_add_random(1)
        old = qm.queue[0]["file"]
        qm.reroll(old)

        assert qm.queue_add_random(5) is False

        assert old not in [item["file"] for item in qm.queue]
        assert len(qm.queue) == 2  # the swapped-in pick, and the one song never dealt

    def test_a_song_with_no_mark_stays_as_it_was(self, preferences, events):
        qm = random_queue(preferences, events, songs=3, guests=["Alice"])
        qm.enqueue("/songs/own---own.mp4", "Alice")
        heard = []
        events.on("queue_update", lambda: heard.append("queue_update"))

        with pytest.raises(LookupError):
            qm.reroll("/songs/own---own.mp4")
        with pytest.raises(LookupError):
            qm.reroll("/songs/gone---gon.mp4")

        assert [item["file"] for item in qm.queue] == ["/songs/own---own.mp4"]
        assert heard == []

    def test_with_nothing_eligible_the_item_is_unchanged_and_nothing_is_said(
        self, preferences, events
    ):
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])
        qm.queue_add_random(2)
        before = [dict(item) for item in qm.queue]
        heard = []
        events.on("queue_update", lambda: heard.append("queue_update"))
        events.on("now_playing_update", lambda: heard.append("now_playing_update"))

        assert qm.reroll(before[0]["file"]) is None

        assert qm.queue == before
        assert heard == []

    def test_the_song_playing_now_is_never_swapped_in(self, preferences, events):
        qm = random_queue(preferences, events, songs=2, guests=["Alice"])
        qm.queue_add_random(1)
        free = ({f"/songs/song{n}---{n:03d}.mp4" for n in range(2)} - {qm.queue[0]["file"]}).pop()
        qm._get_now_playing_file = lambda: free

        assert qm.reroll(qm.queue[0]["file"]) is None

    def test_a_swap_tells_the_pages_and_not_the_tv(self, preferences, events):
        qm = random_queue(preferences, events, songs=3, guests=["Alice"])
        qm.queue_add_random(1)
        heard = []
        for name in ("queue_update", "now_playing_update", "notification"):
            events.on(name, lambda *args, name=name: heard.append(name))

        qm.reroll(qm.queue[0]["file"])

        assert heard == ["queue_update", "now_playing_update"]

    def test_the_well_known_list_is_read_with_the_queue_lock_free(self, preferences, events):
        free = []

        def read():
            got = []

            def probe():
                if qm.lock.acquire(timeout=0.2):
                    got.append(True)
                    qm.lock.release()

            thread = threading.Thread(target=probe)
            thread.start()
            thread.join()
            free.append(bool(got))
            return ["/songs/a---aaa.mp4", "/songs/b---bbb.mp4"]

        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_well_known_songs=read,
            get_guests=lambda: ["Alice"],
        )
        qm.queue_add_random(1)
        free.clear()

        qm.reroll(qm.queue[0]["file"])

        assert free == [True]


class TestQueueManagerHelpers:
    """Test helper methods."""

    def test_is_song_in_queue_returns_true_for_queued_song(self, queue_manager):
        """is_song_in_queue should return True for queued songs."""
        queue_manager.enqueue("/songs/test---abc.mp4", "User1")

        assert queue_manager.is_song_in_queue("/songs/test---abc.mp4") is True

    def test_is_song_in_queue_returns_false_for_new_song(self, queue_manager):
        """is_song_in_queue should return False for non-queued songs."""
        assert queue_manager.is_song_in_queue("/songs/test---abc.mp4") is False

    def test_is_user_limited_returns_false_for_pikaraoke_user(self, preferences, events):
        """Pikaraoke system user should never be limited."""
        preferences.set("limit_user_songs_by", 1)
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=extract_title,
        )

        assert qm.is_user_limited("Pikaraoke") is False
        assert qm.is_user_limited("Randomizer") is False

    def test_is_user_limited_respects_limit(self, preferences, events):
        """is_user_limited should respect the configured limit."""
        preferences.set("limit_user_songs_by", 2)
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=extract_title,
        )

        qm.enqueue("/songs/song1---abc.mp4", "LimitedUser")
        assert qm.is_user_limited("LimitedUser") is False

        qm.enqueue("/songs/song2---def.mp4", "LimitedUser")
        assert qm.is_user_limited("LimitedUser") is True

    def test_is_user_limited_includes_now_playing(self, preferences, events):
        """is_user_limited should count currently playing song."""
        preferences.set("limit_user_songs_by", 2)
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: "LimitedUser",
            filename_from_path=extract_title,
        )

        qm.enqueue("/songs/song1---abc.mp4", "LimitedUser")
        assert qm.is_user_limited("LimitedUser") is True


class TestQueueManagerRenameUser:
    """rename_user moves a renamed guest's songs, held ones included."""

    @pytest.fixture
    def pushed(self, events):
        """Names of the queue events emitted after this fixture is requested."""
        names = []
        events.on("queue_update", lambda: names.append("queue_update"))
        events.on("now_playing_update", lambda: names.append("now_playing_update"))
        return names

    def test_every_song_of_the_old_name_moves_held_ones_included(self, queue_manager):
        queue_manager.enqueue("/songs/song1---abc.mp4", "Mike")
        queue_manager.enqueue("/songs/song2---def.mp4", "Mike", waiting="download")
        queue_manager.enqueue("/songs/song3---ghi.mp4", "Mike", waiting="processing")

        queue_manager.rename_user("Mike", "Michael")

        assert [item["user"] for item in queue_manager.queue] == ["Michael"] * 3

    def test_other_guests_songs_stay(self, queue_manager):
        queue_manager.enqueue("/songs/song1---abc.mp4", "Mike")
        queue_manager.enqueue("/songs/song2---def.mp4", "Sue")

        queue_manager.rename_user("Mike", "Michael")

        assert [item["user"] for item in queue_manager.queue] == ["Michael", "Sue"]

    def test_a_case_change_moves_the_songs_too(self, queue_manager):
        queue_manager.enqueue("/songs/song1---abc.mp4", "mike")

        queue_manager.rename_user("mike", "Mike")

        assert queue_manager.queue[0]["user"] == "Mike"

    def test_the_guest_runs_their_songs_under_the_new_name_afterwards(self, queue_manager):
        queue_manager.enqueue("/songs/song1---abc.mp4", "Mike")
        queue_manager.rename_user("Mike", "Michael")

        assert queue_manager.set_paused_user("Mike", True) is False
        assert queue_manager.set_paused_user("Michael", True) is True
        assert queue_manager.queue[0]["paused"] is True

    def test_it_reports_whether_any_song_moved(self, queue_manager):
        queue_manager.enqueue("/songs/song1---abc.mp4", "Mike")

        assert queue_manager.rename_user("Mike", "Michael") is True
        assert queue_manager.rename_user("Mike", "Michael") is False

    def test_it_tells_nobody_because_the_caller_does(self, queue_manager, pushed):
        queue_manager.enqueue("/songs/song1---abc.mp4", "Mike")
        queue_manager.enqueue("/songs/song2---def.mp4", "Mike")
        pushed.clear()

        queue_manager.rename_user("Mike", "Michael")

        assert pushed == []
