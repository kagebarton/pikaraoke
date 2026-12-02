"""Queue management for PiKaraoke.

Handles song queue operations including enqueueing, editing, clearing,
and fair queue algorithm.
"""

from __future__ import annotations

import functools
import itertools
import logging
import random
import threading
from typing import Any, Callable

from flask_babel import _

from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.random_picks import ReelPool, hides_singer, hides_song, reel_pool
from pikaraoke.lib.singers import RESERVED_NAMES


def _locked(method: Callable[..., Any]) -> Callable[..., Any]:
    """Run a queue change under the queue lock.

    QueueHold changes held items from the download and processing threads
    while routes and the run loop change the queue.
    """

    @functools.wraps(method)
    def locked(self: QueueManager, *args: Any, **kwargs: Any) -> Any:
        with self.lock:
            return method(self, *args, **kwargs)

    return locked


class QueueManager:
    """Manages the song queue: enqueueing, editing, reordering, and fair queue logic."""

    def __init__(
        self,
        preferences: PreferenceManager,
        events: EventSystem,
        get_now_playing_user: Callable[[], str | None] | None = None,
        get_now_playing_file: Callable[[], str | None] | None = None,
        filename_from_path: Callable[[str, bool], str] | None = None,
        get_well_known_songs: Callable[[], list[str]] | None = None,
        get_guests: Callable[[], list[str]] | None = None,
    ) -> None:
        self.queue: list[dict[str, Any]] = []
        # QueueHold changes held items from worker threads, so queue changes take this lock
        self.lock = threading.RLock()
        self._preferences = preferences
        self._events = events
        self._get_now_playing_user = get_now_playing_user
        self._get_now_playing_file = get_now_playing_file
        self._filename_from_path = filename_from_path
        self._get_well_known_songs = get_well_known_songs
        self._get_guests = get_guests
        # Bumped by each rename_user, so a deal can tell its guest list went stale
        self._renames = 0
        # Every path dealt as a random pick this run, so none is dealt twice. Never cleared.
        self._dealt: set[str] = set()
        # The last song popped to play. It is neither queued nor marked playing until play_file
        # has started it, so a deal in between must still pass it over.
        self._popped: str | None = None
        # The names the TV's reveal spins through, from the last press
        self.reel_pool = ReelPool()

    def is_song_in_queue(self, song_path: str) -> bool:
        """Check if a song is already in the queue."""
        return any(item["file"] == song_path for item in self.queue)

    def already_queued_message(self, song_path: str, title: str) -> str | None:
        """Why ``song_path`` can't be queued again, or None when it isn't queued. Lock held.

        A hidden random pick gets an answer that doesn't say the song is queued, since the guest
        asking can't see it in the queue and would learn the pick before the TV reveals it.
        """
        index = self._find_song_index(song_path)
        if index == -1:
            return None
        if hides_song(self.queue[index], self._preferences.get_or_default("random_hide")):
            # MSG: Shown when a guest tries to queue a song that is a hidden random pick
            return _("Can't add this song right now: %s") % title
        return _("Song is already in the queue: %s") % title

    def shows_as_queued(self, song_path: str) -> bool:
        """Whether guests see ``song_path`` in the queue: queued, and not a hidden random pick."""
        mode = self._preferences.get_or_default("random_hide")
        with self.lock:
            index = self._find_song_index(song_path)
            return index != -1 and not hides_song(self.queue[index], mode)

    def is_user_limited(self, user: str) -> bool:
        """Check if a user has reached their queue limit."""
        limit = self._preferences.get_or_default("limit_user_songs_by")
        if limit == 0 or user in RESERVED_NAMES:
            return False

        now_playing_user = self._get_now_playing_user() if self._get_now_playing_user else None
        count = sum(1 for item in self.queue if item["user"] == user) + (
            1 if now_playing_user == user else 0
        )
        return count >= int(limit)

    def _resolve_title(self, song_path: str) -> str:
        """Get a display title from a song path."""
        if self._filename_from_path:
            return self._filename_from_path(song_path, True)
        return song_path

    def _find_song_index(self, song_path: str) -> int:
        """Find a song's index in the queue by exact path match. Returns -1 if not found."""
        for idx, item in enumerate(self.queue):
            if song_path == item["file"]:
                return idx
        return -1

    def _calculate_fair_queue_position(self, user: str) -> int:
        """Calculate insertion position using Nagle Fair Queuing.

        Users take turns in rounds: a user's Nth song is placed after all
        other users' Nth songs (or at queue end).
        """
        # Count how many songs this user already has in queue
        user_song_count = sum(1 for item in self.queue if item["user"] == user)

        # Find position after the last song in "round N" where N = user_song_count
        # Round 0 = first song from each user, Round 1 = second song, etc.
        target_round = user_song_count
        songs_seen_per_user: dict[str, int] = {}

        for idx, item in enumerate(self.queue):
            queue_user = item["user"]
            songs_seen_per_user[queue_user] = songs_seen_per_user.get(queue_user, 0) + 1
            # This song is in round (count - 1) for its user
            song_round = songs_seen_per_user[queue_user] - 1
            if song_round == target_round:
                # Found a song in the target round, insert after it
                # Keep scanning to find the LAST song in this round
                pass
            elif song_round > target_round:
                # We've moved past target round, insert here
                return idx

        # All songs are in rounds <= target_round, append to end
        return len(self.queue)

    @_locked
    def enqueue(
        self,
        song_path: str,
        user: str = "Pikaraoke",
        add_to_front: bool = False,
        log_action: bool = True,
        waiting: str | None = None,
        title: str | None = None,
        random_pick: bool = False,
    ) -> list[bool | str]:
        """Add a song to the queue. Returns [success, message].

        `waiting` holds the slot for a song that is not ready to play yet
        ("download", "processing" or "pick"; QueueHold also sets "failed" on a song
        whose processing failed); see QueueHold. `title` overrides the title
        derived from the path, for a held song whose path is still a URL.
        `random_pick` adds a random pick: paused and held until start_random releases it, and
        marked for good (until it plays) so re-roll and the hide setting can tell it from a
        song somebody chose.
        """
        title = title or self._resolve_title(song_path)

        refusal = self.already_queued_message(song_path, title)
        if refusal:
            logging.warning("Song is already in queue, will not add: " + song_path)
            return [False, refusal]

        if self.is_user_limited(user):
            limit = self._preferences.get_or_default("limit_user_songs_by")
            logging.debug("User limited by: " + str(limit))
            return [
                False,
                _("You reached the limit of %s song(s) from an user in queue!") % (str(limit)),
            ]

        queue_item = {
            "user": user,
            "file": song_path,
            "title": title,
            "paused": random_pick,
            "waiting": waiting,
        }
        if random_pick:
            queue_item["held_random"] = True
            queue_item["random_pick"] = True
        if add_to_front:
            # MSG: Message shown after the song is added to the top of the queue
            self._events.emit(
                "notification",
                _("%s added to top of queue: %s") % (user, queue_item["title"]),
                "info",
            )
            self.queue.insert(0, queue_item)
        else:
            if log_action:
                # MSG: Message shown after the song is added to the queue
                self._events.emit(
                    "notification",
                    _("%s added to the queue: %s") % (user, queue_item["title"]),
                    "info",
                )
            if self._preferences.get_or_default("enable_fair_queue"):
                insert_pos = self._calculate_fair_queue_position(user)
                self.queue.insert(insert_pos, queue_item)
            else:
                self.queue.append(queue_item)
        self._events.emit("queue_update")
        self._events.emit("now_playing_update")
        return [
            True,
            _("Song added to the queue: %s") % title,
        ]

    def queue_add_random(self, amount: int) -> bool:
        """Add well-known songs to the queue, dealt round robin to the guests.

        Returns False if there were fewer songs than asked for. With no guests, or every guest at
        the song limit, the rest go to the Randomizer.
        """
        logging.info("Adding %d random songs to queue" % amount)

        if not self._get_well_known_songs:
            logging.error("No well-known songs callback provided!")
            return False

        while True:
            renames_seen = self._renames
            # Both reads come before the queue lock: the registry's lock comes first, and the
            # song list reads the database
            guests = self._get_guests() if self._get_guests else []
            random.shuffle(guests)
            well_known = self._get_well_known_songs()
            pool = reel_pool(well_known, guests, self._resolve_title)
            with self.lock:
                # A rename that moved the queue after the read would leave the dealt songs
                # under a name nobody holds, so read again. One still to come moves them too.
                if self._renames == renames_seen:
                    self.reel_pool = pool
                    added = self._deal(amount, guests, well_known)
                    break

        if added < amount:
            logging.warning(f"Ran out of well-known songs! Only added {added}")
            return False
        return True

    def _undealt(self, well_known: list[str]) -> list[str]:
        """The well-known songs free to deal: not queued, playing or starting, not dealt this run.

        Lock held.
        """
        playing = self._get_now_playing_file() if self._get_now_playing_file else None
        taken = {item["file"] for item in self.queue} | self._dealt | {playing, self._popped}
        return [s for s in well_known if s not in taken]

    def _deal(self, amount: int, guests: list[str], well_known: list[str]) -> int:
        """Queue up to `amount` of the free songs; returns how many. Lock held."""
        eligible_songs = self._undealt(well_known)
        selected = random.sample(eligible_songs, min(amount, len(eligible_songs)))

        # The rotation keeps its place from song to song, so nobody gets a second song before
        # everyone has one. A guest at the song limit is passed over.
        rotation = itertools.cycle(guests)
        for song in selected:
            user = next(
                (g for g in itertools.islice(rotation, len(guests)) if not self.is_user_limited(g)),
                "Randomizer",
            )
            self.enqueue(song, user, log_action=False, random_pick=True)
            self._dealt.add(song)
        return len(selected)

    def reroll(self, song_path: str) -> str | None:
        """Swap a random pick for another well-known song, in place; returns the new title.

        The singer, the place and the held or paused state stay. Returns None, changing nothing,
        when no free song is left. Raises LookupError, changing nothing, when the song is not a
        random pick in the queue (it may have started playing since the admin opened its menu).
        """
        if not self._get_well_known_songs:
            logging.error("No well-known songs callback provided!")
            return None

        # Read before the queue lock, as queue_add_random does: it reads the database
        well_known = self._get_well_known_songs()
        with self.lock:
            index = self._find_song_index(song_path)
            if index == -1 or not self.queue[index].get("random_pick"):
                raise LookupError("Not a random pick in the queue, can't re-roll: " + song_path)
            eligible = self._undealt(well_known)
            if not eligible:
                logging.warning("No well-known songs left to re-roll to")
                return None
            new_song = random.choice(eligible)
            self._dealt.add(new_song)
            item = self.queue[index]
            item["file"] = new_song
            item["title"] = self._resolve_title(new_song)
            logging.info(f"Re-rolled {song_path} -> {new_song}")
            self._events.emit("queue_update")
            self._events.emit("now_playing_update")
            return item["title"]

    @_locked
    def start_random(self) -> int:
        """Release the random picks still waiting paused; returns how many.

        Only picks nobody has toggled by hand: a hand toggle drops the mark, so a song
        paused for any other reason stays paused.
        """
        released = 0
        for item in self.queue:
            if item.pop("held_random", False):
                item["paused"] = False
                released += 1
        if released:
            logging.info(f"Started {released} random songs")
            self._events.emit("queue_update")
            self._events.emit("now_playing_update")
        return released

    def queue_clear(self) -> None:
        """Clear all songs from the queue and skip current song."""
        # MSG: Message shown after the queue is cleared
        self._events.emit("notification", _("Clear queue"), "danger")
        with self.lock:
            self.queue = []
        # The events go out with the queue lock free: play_file holds the playback lock while
        # it reads the queue, so a handler taking the playback lock under it could deadlock
        self._events.emit("queue_update")
        self._events.emit("now_playing_update")
        self._events.emit("skip_requested")

    @_locked
    def reorder(self, old_index: int, new_index: int) -> bool:
        """Move a song from old_index to new_index. Returns False if indices are invalid."""
        if not (0 <= old_index < len(self.queue) and 0 <= new_index < len(self.queue)):
            logging.error(
                f"Invalid reorder indices: old={old_index}, new={new_index}, queue_len={len(self.queue)}"
            )
            return False

        if old_index == new_index:
            return True

        item = self.queue.pop(old_index)
        self.queue.insert(new_index, item)
        logging.info(f"Reordered queue: moved index {old_index} to {new_index}")
        self._events.emit("queue_update")
        self._events.emit("now_playing_update")
        return True

    @_locked
    def move_to_top(self, song_path: str) -> bool:
        """Move a song to the top of the queue (index 0). Returns False if not found or already at top."""
        index = self._find_song_index(song_path)
        if index < 1:  # Not found (-1) or already at top (0)
            if index == -1:
                logging.error("Song not found in queue: " + song_path)
            else:
                logging.warning("Song is already at top of queue: " + song_path)
            return False
        return self.reorder(index, 0)

    @_locked
    def move_to_bottom(self, song_path: str) -> bool:
        """Move a song to the bottom of the queue. Returns False if not found or already at bottom."""
        index = self._find_song_index(song_path)
        if index < 0:
            logging.error("Song not found in queue: " + song_path)
            return False
        if index >= len(self.queue) - 1:
            logging.warning("Song is already at bottom of queue: " + song_path)
            return False
        return self.reorder(index, len(self.queue) - 1)

    @staticmethod
    def is_playable(item: dict[str, Any]) -> bool:
        """Neither paused by its singer nor held (downloading, processing, a lyrics pick, failed)."""
        return not item.get("paused", False) and not item.get("waiting")

    @_locked
    def pop_next(self) -> dict[str, Any] | None:
        """Remove and return the next song to play from the queue.

        Paused and held songs stay in place; see _take_next for how a held
        song's turn is used. Returns None if no remaining song is playable.

        Does not emit queue_update to avoid UI flicker during song transitions.
        The playback system emits now_playing events which trigger queue UI updates.
        """
        song = self._take_next(self.queue)
        if song is not None:
            self._popped = song["file"]
            logging.info(f"Popped song from queue: {song['title']}")
        return song

    @_locked
    def upcoming(self, count: int) -> list[dict[str, Any]]:
        """The next ``count`` songs in the order pop_next will play them, as the queue stands."""
        remaining = list(self.queue)
        songs: list[dict[str, Any]] = []
        while len(songs) < count and (song := self._take_next(remaining)) is not None:
            songs.append(song)
        return songs

    @staticmethod
    def _take_next(queue: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Remove and return the song that plays next from ``queue``.

        Turns are taken in queue order. A playable song plays in its own turn.
        An unpaused held song's turn goes to its singer's first later playable
        song, which swaps places with it: turns belong to singers, so the ready
        song plays now and the held one moves back to its slot. A failed song,
        like a paused one, has no turn: it stays where it is, so a retry that
        works finds it in its place.
        """
        for turn, item in enumerate(queue):
            if QueueManager.is_playable(item):
                return queue.pop(turn)
            waiting = item.get("waiting")
            if waiting and waiting != "failed" and not item.get("paused", False):
                later = next(
                    (
                        idx
                        for idx in range(turn + 1, len(queue))
                        if queue[idx]["user"] == item["user"]
                        and QueueManager.is_playable(queue[idx])
                    ),
                    None,
                )
                if later is not None:
                    queue[turn], queue[later] = queue[later], queue[turn]
                    return queue.pop(turn)
        return None

    def has_playable_song(self) -> bool:
        """True if the queue has at least one playable song."""
        return any(self.is_playable(item) for item in self.queue)

    @_locked
    def toggle_pause_song(self, song_path: str) -> bool:
        """Toggle the paused flag on a single queued song. Used by admins. Returns False if not found."""
        index = self._find_song_index(song_path)
        if index == -1:
            logging.error("Song not found in queue: " + song_path)
            return False
        item = self.queue[index]
        item["paused"] = not item.get("paused", False)
        item.pop("held_random", None)
        state = "paused" if item["paused"] else "unpaused"
        logging.info(f"Song {state}: {song_path}")
        self._events.emit("queue_update")
        self._events.emit("now_playing_update")
        return True

    def toggle_pause_user(self, user: str) -> bool:
        """Toggle pause on all queued songs for a user (step-away mode).

        Pauses all if any are unpaused; unpauses all if all are paused. A failed
        song is left out of that check, since it cannot play either way, but is
        flipped with the rest, so a retry while its singer is away stays paused.
        Returns False if the user has no song that can play in the queue. A random pick whose
        singer is hidden is left alone: its guest was not told it exists, so their pause must
        not carry it. Only the admin pauses it.
        """
        # Read before the queue lock: it reads config.ini, and the TV's frames wait on the lock
        mode = self._preferences.get_or_default("random_hide")
        with self.lock:
            user_items = [
                item for item in self.queue if item["user"] == user and not hides_singer(item, mode)
            ]
            counted = [item for item in user_items if item.get("waiting") != "failed"]
            if not counted:
                logging.error(f"No queued songs found for user: {user}")
                return False
            new_state = not all(item.get("paused", False) for item in counted)
            for item in user_items:
                item["paused"] = new_state
                item.pop("held_random", None)
            logging.info(f"All songs for {user} {'paused' if new_state else 'unpaused'}")
            # MSG: Shown when a user pauses/unpauses all their queued songs
            msg = _("%s paused their songs") % user if new_state else _("%s is back") % user
            self._events.emit("notification", msg, "info")
            self._events.emit("queue_update")
            self._events.emit("now_playing_update")
            return True

    @_locked
    def rename_user(self, old: str, new: str) -> bool:
        """Move every queued song of ``old``, held ones included, to ``new``.

        Returns whether any moved. It tells nobody: the caller does, once every copy of the
        name has moved.
        """
        self._renames += 1
        moved = [item for item in self.queue if item["user"] == old]
        for item in moved:
            item["user"] = new
        return bool(moved)

    @_locked
    def queue_edit(self, song_path: str, action: str) -> bool:
        """Move or remove a song in the queue. Action: 'up', 'down', or 'delete'."""
        index = self._find_song_index(song_path)
        if index == -1:
            logging.error("Song not found in queue: " + song_path)
            return False

        if action == "up":
            if index < 1:
                logging.warning("Song is up next, can't bump up in queue: " + song_path)
                return False
            return self.reorder(index, index - 1)

        if action == "down":
            if index == len(self.queue) - 1:
                logging.warning("Song is already last, can't bump down in queue: " + song_path)
                return False
            return self.reorder(index, index + 1)

        if action == "delete":
            logging.info("Deleting song from queue: " + song_path)
            del self.queue[index]
            self._events.emit("queue_update")
            self._events.emit("now_playing_update")
            return True

        logging.error("Unrecognized action: " + action)
        return False
