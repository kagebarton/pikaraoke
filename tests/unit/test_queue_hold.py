"""Unit tests for QueueHold: a searched song's queue slot from the click until it is ready."""

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pikaraoke.lib.download_manager import DownloadManager
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.pipeline_tracker import PipelineTracker
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.queue_hold import QueueHold, SlotAnswer
from pikaraoke.lib.queue_manager import QueueManager

URL = "https://www.youtube.com/watch?v=abc12345678"
SHORT_URL = "https://youtu.be/abc12345678"
SONG = "/songs/New Song---abc12345678.mp4"


def extract_title(path: str, *args) -> str:
    return path.split("/")[-1].split("---")[0]


@pytest.fixture
def events():
    return EventSystem()


@pytest.fixture
def preferences(tmp_path):
    return PreferenceManager(config_file_path=str(tmp_path / "config.ini"))


@pytest.fixture
def queue_manager(preferences, events):
    return QueueManager(
        preferences=preferences,
        events=events,
        get_now_playing_user=lambda: None,
        filename_from_path=extract_title,
    )


@pytest.fixture
def song_manager():
    return MagicMock()


@pytest.fixture
def library_tools():
    """A song still processing."""
    tools = MagicMock()
    tools.is_waiting_for_pick.return_value = False
    tools.is_busy.return_value = True
    return tools


@pytest.fixture
def downloads():
    """The video still downloading."""
    manager = MagicMock()
    manager.is_waiting.return_value = True
    return manager


@pytest.fixture
def hold(queue_manager, events, library_tools, song_manager, downloads):
    return QueueHold(queue_manager, events, library_tools, song_manager, downloads)


@pytest.fixture
def logged(caplog):
    """What QueueHold has logged in this test, as (message, level); call it."""
    return lambda: [
        (r.getMessage(), r.levelname) for r in caplog.records if r.module == "queue_hold"
    ]


@pytest.fixture
def queue_events(events):
    """Names of the queue events emitted after this fixture is requested."""
    captured = []
    events.on("queue_update", lambda: captured.append("queue_update"))
    events.on("now_playing_update", lambda: captured.append("now_playing_update"))
    return captured


def click(hold, user="Alice", title="New Song", url=URL):
    """A tap with "Add to queue" ticked on a video that is downloading."""
    return hold.hold_download(url, user, title)


def announce(events, url=URL, user="Alice"):
    """The download manager taking a video up, as queue_download does."""
    events.emit("download_queued", {"video_url": url, "user": user, "title": "Other"})


def hold_item(queue_manager, waiting, file=SONG, user="Alice"):
    queue_manager.enqueue(file, user, waiting=waiting, title="New Song", log_action=False)
    return queue_manager.queue[-1]


class TestWaitingFor:
    @pytest.mark.parametrize(
        "waiting_for_pick,busy,expected",
        [(True, False, "pick"), (False, True, "processing"), (False, False, None)],
    )
    def test_names_what_the_song_is_waiting_on(
        self, queue_manager, events, waiting_for_pick, busy, expected
    ):
        library_tools = MagicMock()
        library_tools.is_waiting_for_pick.return_value = waiting_for_pick
        library_tools.is_busy.return_value = busy

        hold = QueueHold(queue_manager, events, library_tools, MagicMock(), MagicMock())

        assert hold.waiting_for(SONG) == expected

    def test_the_pick_is_checked_before_busy(self, queue_manager, events):
        library_tools = MagicMock()
        library_tools.is_waiting_for_pick.return_value = True
        library_tools.is_busy.return_value = True

        hold = QueueHold(queue_manager, events, library_tools, MagicMock(), MagicMock())

        assert hold.waiting_for(SONG) == "pick"


class TestAddOutcome:
    """One rule for what a manual Add does with a library song, shared by Queue and Browse."""

    @pytest.mark.parametrize(
        "state,waiting_for_pick,busy,expected",
        [
            ("failed", False, False, "refused"),
            ("failed", False, True, "processing"),
            ("pending", True, False, "pick"),
            ("pending", False, True, "processing"),
            ("pending", False, False, "refused"),
            ("ready", False, False, "ready"),
            ("ready", False, True, "ready"),
            ("skipped", False, False, "ready"),
            ("skipped", False, True, "ready"),
            (None, False, False, "ready"),
            (None, False, True, "ready"),
        ],
    )
    def test_the_outcome_by_state_pick_and_busy(
        self, queue_manager, events, state, waiting_for_pick, busy, expected
    ):
        library_tools = MagicMock()
        library_tools.is_waiting_for_pick.return_value = waiting_for_pick
        library_tools.is_busy.return_value = busy
        hold = QueueHold(queue_manager, events, library_tools, MagicMock(), MagicMock())

        assert hold.add_outcome(SONG, state) == expected


class TestHoldDownload:
    def test_holds_a_slot_keyed_by_the_url(self, hold, queue_manager):
        answer = click(hold)

        assert answer == SlotAnswer(queued=True, message="", already_queued=False)
        [item] = queue_manager.queue
        assert (item["file"], item["waiting"]) == (URL, "download")
        assert (item["user"], item["title"]) == ("Alice", "New Song")

    def test_a_download_alone_adds_nothing(self, hold, queue_manager, events):
        announce(events)

        assert queue_manager.queue == []

    @pytest.mark.parametrize("url", [URL, SHORT_URL])
    def test_the_guests_own_row_is_a_success(self, url, hold, queue_manager):
        click(hold)

        assert click(hold, url=url) == SlotAnswer()
        assert len(queue_manager.queue) == 1

    @pytest.mark.parametrize("url", [URL, SHORT_URL])
    def test_another_guest_is_told_it_is_already_in_the_queue(self, url, hold, queue_manager):
        click(hold)

        answer = click(hold, user="Bob", title="Other", url=url)

        assert answer == SlotAnswer(False, "Song is already in the queue: New Song", True)
        assert [i["user"] for i in queue_manager.queue] == ["Alice"]

    @pytest.mark.parametrize(
        "user,answer",
        [
            ("Alice", SlotAnswer()),
            ("Bob", SlotAnswer(False, "Song is already in the queue: New Song", True)),
        ],
    )
    def test_a_failed_row_asked_for_again_answers_by_its_first_singer(
        self, user, answer, hold, queue_manager, events
    ):
        click(hold)
        fail(events)
        announce(events, SHORT_URL, user)

        assert click(hold, user=user, url=SHORT_URL) == answer
        [item] = queue_manager.queue
        assert (item["user"], item["waiting"]) == ("Alice", "download")

    def test_over_the_limit_the_song_is_for_the_library_only(
        self, hold, queue_manager, preferences
    ):
        preferences.set("limit_user_songs_by", 1)
        queue_manager.enqueue("/songs/Other---zzz11111111.mp4", "Alice")

        answer = click(hold)

        assert answer == SlotAnswer(
            False,
            "Added to the library only. You're at the limit of 1 songs in the queue.",
        )
        assert [item["file"] for item in queue_manager.queue] == ["/songs/Other---zzz11111111.mp4"]

    def test_a_failed_row_leaves_room_under_the_limit(self, hold, queue_manager, preferences):
        preferences.set("limit_user_songs_by", 1)
        queue_manager.enqueue("/songs/Other---zzz11111111.mp4", "Alice", waiting="failed")

        assert click(hold).queued is True
        assert len(queue_manager.queue) == 2


class TestTheDownloadEndedFirst:
    """The row is made after queue_download, so the download can end before it: no event comes."""

    @pytest.mark.parametrize("state,waiting", [("pending", "processing"), ("ready", None)])
    def test_a_song_that_landed_gives_the_row_its_path(
        self, state, waiting, hold, queue_manager, song_manager, downloads
    ):
        downloads.is_waiting.return_value = False
        song_manager.songs = ["/songs/Else---zzz11111111.mp4", SONG]
        song_manager.get_pipeline_state.return_value = state

        assert click(hold).queued is True

        [item] = queue_manager.queue
        assert (item["file"], item["waiting"]) == (SONG, waiting)
        downloads.is_waiting.assert_called_once_with("abc12345678")

    @pytest.mark.parametrize(
        "user,answer",
        [
            ("Alice", SlotAnswer()),
            ("Bob", SlotAnswer(False, "Song is already in the queue: New Song", True)),
        ],
    )
    def test_a_song_that_landed_and_was_queued_meanwhile_keeps_that_row_alone(
        self, user, answer, hold, queue_manager, song_manager, downloads
    ):
        downloads.is_waiting.return_value = False
        song_manager.songs = [SONG]
        song_manager.get_pipeline_state.return_value = "ready"
        queue_manager.enqueue(SONG, "Alice")

        assert click(hold, user=user) == answer

        [item] = queue_manager.queue
        assert (item["file"], item["user"]) == (SONG, "Alice")

    def test_a_download_that_failed_leaves_a_failed_row(
        self, hold, queue_manager, song_manager, downloads
    ):
        downloads.is_waiting.return_value = False
        song_manager.songs = []

        click(hold)

        [item] = queue_manager.queue
        assert (item["file"], item["waiting"]) == (URL, "failed")

    def test_a_download_still_running_is_left_to_its_event(self, hold, queue_manager, song_manager):
        song_manager.songs = []

        click(hold)

        assert queue_manager.queue[0]["waiting"] == "download"

    def test_the_two_reads_come_with_the_queue_lock_free(
        self, hold, queue_manager, song_manager, downloads
    ):
        def waiting(key):
            got = []

            def probe():
                if queue_manager.lock.acquire(timeout=0.2):
                    got.append(True)
                    queue_manager.lock.release()

            thread = threading.Thread(target=probe)
            thread.start()
            thread.join()
            assert got
            return True

        song_manager.songs = []
        downloads.is_waiting.side_effect = waiting

        click(hold)

        downloads.is_waiting.assert_called_once()


class TestSongDownloaded:
    def test_the_item_takes_the_library_path_and_waits_for_processing(
        self, hold, queue_manager, events, queue_events
    ):
        click(hold)
        del queue_events[:]

        events.emit("song_downloaded", SONG)

        [item] = queue_manager.queue
        assert (item["file"], item["waiting"]) == (SONG, "processing")
        assert queue_events == ["queue_update", "now_playing_update"]

    def test_a_download_nobody_holds_a_slot_for_changes_nothing(self, hold, queue_manager, events):
        click(hold)

        events.emit("song_downloaded", "/songs/Else---zzz11111111.mp4")

        assert [(i["file"], i["waiting"]) for i in queue_manager.queue] == [(URL, "download")]

    def test_a_bilibili_download_hands_its_slot_to_its_own_part_file(
        self, hold, queue_manager, events
    ):
        url = "https://www.bilibili.com/video/BV1Jj411c7zG?p=2"
        click(hold, url=url)

        events.emit("song_downloaded", "/songs/T---BV1Jj411c7zG.mp4")
        assert queue_manager.queue[0]["file"] == url

        events.emit("song_downloaded", "/songs/T---BV1Jj411c7zG_p2.mp4")
        [item] = queue_manager.queue
        assert (item["file"], item["waiting"]) == ("/songs/T---BV1Jj411c7zG_p2.mp4", "processing")

    def test_a_path_with_no_video_id_matches_nothing(self, hold, queue_manager, events):
        click(hold)

        events.emit("song_downloaded", "/songs/No Id.mp4")

        assert queue_manager.queue[0]["file"] == URL

    def test_a_song_already_in_the_queue_frees_the_held_slot(
        self, hold, queue_manager, events, logged, caplog
    ):
        click(hold)
        queue_manager.enqueue(SONG, "Bob")
        caplog.clear()

        events.emit("song_downloaded", SONG)

        assert [(i["file"], i["user"]) for i in queue_manager.queue] == [(SONG, "Bob")]
        assert logged() == [("Song is already in the queue: New Song", "WARNING")]

    def test_a_hidden_random_pick_of_the_song_is_not_given_away(
        self, hold, queue_manager, events, preferences, logged, caplog
    ):
        preferences.set("random_hide", "song")
        click(hold)
        queue_manager.enqueue(SONG, "Bob", random_pick=True)
        caplog.clear()

        events.emit("song_downloaded", SONG)

        assert [i["file"] for i in queue_manager.queue] == [SONG]
        assert logged() == [("Can't add this song right now: New Song", "WARNING")]


class TestProcessingEvents:
    def test_needs_pick_then_processing_queued_after_the_pick(self, hold, queue_manager, events):
        item = hold_item(queue_manager, "processing")

        events.emit("needs_pick", SONG)
        assert item["waiting"] == "pick"

        events.emit("processing_queued", SONG)
        assert item["waiting"] == "processing"

    def test_a_regen_queued_by_the_pick_turns_the_slot_to_processing(
        self, hold, queue_manager, events
    ):
        item = hold_item(queue_manager, "pick")

        events.emit("regen_queued", {"song_path": SONG, "label": "Process", "job": MagicMock()})

        assert item["waiting"] == "processing"

    def test_a_regen_of_a_song_with_no_held_slot_changes_nothing(self, hold, queue_manager, events):
        item = hold_item(queue_manager, "pick", file="/songs/Other---zzzzzzzzzzz.mp4")

        events.emit("regen_queued", {"song_path": SONG, "label": "Repair", "job": MagicMock()})

        assert item["waiting"] == "pick"

    def test_processing_complete_releases_the_item(self, hold, queue_manager, events, queue_events):
        hold_item(queue_manager, "processing")
        del queue_events[:]

        events.emit("processing_complete", {"song_path": SONG, "lyric_method": None})

        assert queue_manager.queue[0]["waiting"] is None
        assert queue_events == ["queue_update", "now_playing_update"]
        assert queue_manager.pop_next()["file"] == SONG

    def test_processing_skipped_releases_the_item(self, hold, queue_manager, events):
        hold_item(queue_manager, "processing")

        events.emit("processing_skipped", SONG)

        assert queue_manager.queue[0]["waiting"] is None

    def test_processing_error_keeps_the_item_as_failed_and_logs_it(
        self, hold, queue_manager, events, logged, queue_events
    ):
        item = hold_item(queue_manager, "processing")
        del queue_events[:]

        events.emit("processing_error", {"song_path": SONG, "error": "boom"})

        assert queue_manager.queue == [item]
        assert item["waiting"] == "failed"
        assert queue_events == ["queue_update", "now_playing_update"]
        assert logged() == [("New Song couldn't be processed", "ERROR")]

    @pytest.mark.parametrize("event", ["processing_cancelled", "song_deleted"])
    @pytest.mark.parametrize("waiting", ["processing", "failed"])
    def test_cancel_and_delete_remove_the_item_quietly(
        self, event, waiting, hold, queue_manager, events, logged
    ):
        hold_item(queue_manager, waiting)

        events.emit(event, SONG)

        assert queue_manager.queue == []
        assert logged() == []

    def test_another_songs_event_leaves_the_item_alone(self, hold, queue_manager, events):
        item = hold_item(queue_manager, "processing")

        events.emit("processing_complete", {"song_path": "/songs/Else---zzz11111111.mp4"})
        events.emit("processing_error", {"song_path": "/songs/Else---zzz11111111.mp4"})

        assert queue_manager.queue == [item]
        assert item["waiting"] == "processing"


class TestFailedItem:
    """A song that fails processing keeps its slot; a retry or the song's end settles it."""

    @pytest.fixture
    def failed(self, hold, queue_manager, events):
        """Three songs queued, the middle one failed; returns the three items."""
        queue_manager.enqueue("/songs/First---aaa11111111.mp4", "Bob", log_action=False)
        item = hold_item(queue_manager, "processing")
        queue_manager.enqueue("/songs/Last---ccc11111111.mp4", "Cy", log_action=False)
        events.emit("processing_error", {"song_path": SONG, "error": "boom"})
        return list(queue_manager.queue), item

    def test_a_retry_that_works_brings_the_row_back_in_its_place(
        self, failed, queue_manager, events
    ):
        items, item = failed

        events.emit("processing_queued", SONG)
        assert item["waiting"] == "processing"

        events.emit("processing_complete", {"song_path": SONG, "lyric_method": None})
        assert item["waiting"] is None
        assert queue_manager.queue == items
        assert queue_manager.queue[1] is item

    def test_a_retry_that_fails_again_says_so_again(self, failed, queue_manager, events, logged):
        _, item = failed

        events.emit("processing_queued", SONG)
        events.emit("processing_error", {"song_path": SONG, "error": "boom again"})

        assert item["waiting"] == "failed"
        assert logged() == [("New Song couldn't be processed", "ERROR")]

    def test_a_skipped_job_makes_it_ready(self, failed, events):
        _, item = failed

        events.emit("processing_skipped", SONG)

        assert item["waiting"] is None

    def test_a_lyrics_pick_turns_it_to_waiting_for_lyrics(self, failed, events):
        _, item = failed

        events.emit("needs_pick", SONG)

        assert item["waiting"] == "pick"

    def test_a_second_error_event_changes_nothing(self, failed, events, logged, queue_events):
        """A failed row is reported once even if the same failure is reported twice."""
        del queue_events[:]

        events.emit("processing_error", {"song_path": SONG, "error": "boom"})

        assert logged() == []
        assert queue_events == []


class TestReadyItemsAreNeverTouched:
    """processing_complete also fires for regen jobs of songs already in the queue."""

    @pytest.mark.parametrize(
        "event,payload",
        [
            ("processing_complete", {"song_path": SONG, "lyric_method": None}),
            ("processing_skipped", SONG),
            ("processing_error", {"song_path": SONG, "error": "boom"}),
            ("processing_cancelled", SONG),
            ("song_deleted", SONG),
            ("needs_pick", SONG),
            ("processing_queued", SONG),
        ],
    )
    def test_a_ready_item_ignores_every_processing_event(
        self, event, payload, hold, queue_manager, events, logged, queue_events
    ):
        item = hold_item(queue_manager, None)
        del queue_events[:]

        events.emit(event, payload)

        assert queue_manager.queue == [item]
        assert item["waiting"] is None
        assert queue_events == []
        assert logged() == []


class TestSettle:
    """A manual Add holds a song after reading its state; settle re-reads it."""

    @pytest.mark.parametrize("state", ["ready", "skipped"])
    def test_a_song_that_finished_meanwhile_is_released(
        self, state, hold, queue_manager, song_manager
    ):
        item = hold_item(queue_manager, "processing")
        song_manager.get_pipeline_state.return_value = state

        hold.settle(SONG)

        assert item["waiting"] is None
        song_manager.get_pipeline_state.assert_called_once_with(SONG)

    def test_a_song_that_failed_meanwhile_leaves_a_failed_row_and_an_error(
        self, hold, queue_manager, song_manager, library_tools, logged
    ):
        item = hold_item(queue_manager, "processing")
        song_manager.get_pipeline_state.return_value = "failed"
        library_tools.is_busy.return_value = False

        hold.settle(SONG)

        assert queue_manager.queue == [item]
        assert item["waiting"] == "failed"
        assert logged() == [("New Song couldn't be processed", "ERROR")]

    def test_a_failed_song_with_a_retry_running_stays_held(
        self, hold, queue_manager, song_manager, logged
    ):
        """A failed song keeps its state until the retry ends, which is still processing."""
        item = hold_item(queue_manager, "processing")
        song_manager.get_pipeline_state.return_value = "failed"

        hold.settle(SONG)

        assert item["waiting"] == "processing"
        assert logged() == []

    def test_a_failure_the_event_already_reported_is_not_reported_twice(
        self, hold, queue_manager, events, song_manager, logged
    ):
        """The event can land between the Add's enqueue and its settle."""
        item = hold_item(queue_manager, "processing")
        events.emit("processing_error", {"song_path": SONG, "error": "boom"})
        song_manager.get_pipeline_state.return_value = "failed"

        hold.settle(SONG)

        assert item["waiting"] == "failed"
        assert logged() == [("New Song couldn't be processed", "ERROR")]

    def test_a_song_still_pending_stays_held(self, hold, queue_manager, song_manager, logged):
        item = hold_item(queue_manager, "processing")
        song_manager.get_pipeline_state.return_value = "pending"

        hold.settle(SONG)

        assert queue_manager.queue == [item]
        assert item["waiting"] == "processing"
        assert logged() == []

    def test_a_song_deleted_meanwhile_is_removed(self, hold, queue_manager, song_manager):
        hold_item(queue_manager, "processing")
        song_manager.get_pipeline_state.return_value = None

        hold.settle(SONG)

        assert queue_manager.queue == []

    def test_a_song_moved_to_a_pick_meanwhile_is_held_for_the_pick(
        self, hold, queue_manager, song_manager, library_tools
    ):
        item = hold_item(queue_manager, "processing")
        song_manager.get_pipeline_state.return_value = "pending"
        library_tools.is_waiting_for_pick.return_value = True
        library_tools.is_busy.return_value = False

        hold.settle(SONG)

        assert item["waiting"] == "pick"

    def test_a_pending_song_nothing_will_finish_stays_held(
        self, hold, queue_manager, song_manager, library_tools
    ):
        """Between a pick and its job's enqueue nothing claims the song; that is no reason to drop it."""
        item = hold_item(queue_manager, "pick")
        song_manager.get_pipeline_state.return_value = "pending"
        library_tools.is_busy.return_value = False

        hold.settle(SONG)

        assert item["waiting"] == "pick"


class TestQueueLock:
    def test_a_release_waits_for_the_queue_lock(self, hold, queue_manager, events):
        item = hold_item(queue_manager, "processing")
        finished = threading.Event()

        def release():
            events.emit("processing_complete", {"song_path": SONG, "lyric_method": None})
            finished.set()

        with queue_manager.lock:
            threading.Thread(target=release, daemon=True).start()
            assert not finished.wait(0.1)
            assert item["waiting"] == "processing"

        assert finished.wait(1)
        assert item["waiting"] is None


def fail(events, url=URL):
    events.emit("download_error", {"url": url, "error": "boom"})


class TestDownloadFailed:
    def test_a_failed_download_keeps_its_row_marked_failed(
        self, hold, queue_manager, events, queue_events
    ):
        click(hold)
        [item] = queue_manager.queue
        del queue_events[:]

        fail(events)

        assert queue_manager.queue == [item]
        assert (item["file"], item["waiting"]) == (URL, "failed")
        assert queue_events == ["queue_update", "now_playing_update"]

    @pytest.mark.parametrize("failed_first", [False, True])
    def test_a_cancelled_download_removes_the_item(self, failed_first, hold, queue_manager, events):
        click(hold)
        if failed_first:
            fail(events)

        events.emit("download_cancelled", {"url": URL})

        assert queue_manager.queue == []

    @pytest.mark.parametrize("event", ["download_error", "download_cancelled"])
    def test_the_video_is_matched_whatever_form_its_link_takes(
        self, event, hold, queue_manager, events
    ):
        click(hold)

        events.emit(event, {"url": SHORT_URL, "error": "boom"})

        assert [i["waiting"] for i in queue_manager.queue] in ([], ["failed"])

    @pytest.mark.parametrize("user", ["Alice", "Bob"])
    def test_asked_for_again_the_row_waits_again_under_its_first_singer(
        self, user, hold, queue_manager, events
    ):
        queue_manager.enqueue("/songs/First---aaa11111111.mp4", "Cy")
        click(hold)
        queue_manager.enqueue("/songs/Last---ccc11111111.mp4", "Cy")
        item = queue_manager.queue[1]
        fail(events)

        announce(events, SHORT_URL, user)

        assert queue_manager.queue[1] is item
        assert len(queue_manager.queue) == 3
        assert (item["file"], item["waiting"]) == (SHORT_URL, "download")
        assert (item["user"], item["title"]) == ("Alice", "New Song")

    def test_a_link_with_no_video_id_is_matched_as_it_stands(self, hold, queue_manager, events):
        url = "https://www.youtube.com/watch?v=abc"
        click(hold, url=url)

        fail(events, url)

        assert [(i["file"], i["waiting"]) for i in queue_manager.queue] == [(url, "failed")]

    def test_another_videos_failure_leaves_the_item_alone(self, hold, queue_manager, events):
        click(hold)

        fail(events, "https://www.youtube.com/watch?v=zzz11111111")

        assert [(i["file"], i["waiting"]) for i in queue_manager.queue] == [(URL, "download")]

    def test_a_song_that_failed_processing_is_left_to_its_processing(
        self, hold, queue_manager, events
    ):
        item = hold_item(queue_manager, "failed")

        events.emit("download_cancelled", {"url": URL})
        announce(events)

        assert queue_manager.queue == [item]
        assert (item["file"], item["waiting"]) == (SONG, "failed")


class TestSlotOnARunningDownload:
    def test_a_library_only_download_takes_a_slot_from_a_later_tap(
        self, queue_manager, events, preferences
    ):
        downloads = DownloadManager(events, preferences, MagicMock(), "/songs")
        hold = QueueHold(queue_manager, events, MagicMock(), MagicMock(), downloads)
        downloads.queue_download(URL, user="Cy", title="New Song")

        assert downloads.queue_download(SHORT_URL, user="Alice", title="New Song") is False
        assert hold.hold_download(SHORT_URL, "Alice", "New Song") == SlotAnswer()

        events.emit("song_downloaded", SONG)
        [item] = queue_manager.queue
        assert (item["file"], item["user"], item["waiting"]) == (SONG, "Alice", "processing")


class TestFailedDownloadOnBothPages:
    """The real download manager and tracker, with yt-dlp faked: fail once, then land."""

    @pytest.fixture
    def rig(self, queue_manager, events, preferences):
        downloads = DownloadManager(events, preferences, MagicMock(), "/songs")
        tracker = PipelineTracker(downloads, MagicMock(), MagicMock(), events)
        hold = QueueHold(queue_manager, events, MagicMock(), MagicMock(), downloads)
        attempts = iter(
            [
                lambda url, title: downloads._report_download_failure(url, title, "boom"),
                lambda url, title: events.emit("song_downloaded", SONG),
            ]
        )
        # A real download outlasts the call that queued it, so each attempt waits to be let go
        go = threading.Semaphore(0)

        def execute(url, title):
            assert go.acquire(timeout=5)
            next(attempts)(url, title)

        def finish():
            go.release()
            downloads.download_queue.join()

        downloads._execute_download = execute
        downloads.start()

        queue_manager.enqueue("/songs/First---aaa11111111.mp4", "Bob")
        downloads.queue_download(URL, user="Alice", title="New Song")
        hold.hold_download(URL, "Alice", "New Song")
        queue_manager.enqueue("/songs/Last---ccc11111111.mp4", "Cy")
        finish()
        [row] = tracker._items
        assert [i["waiting"] for i in queue_manager.queue] == [None, "failed", None]
        return SimpleNamespace(tracker=tracker, row=row, finish=finish)

    def test_a_retry_lands_in_the_same_place(self, rig, queue_manager):
        assert rig.tracker.retry(rig.row.id) is True
        rig.finish()

        assert [(i["file"], i["user"]) for i in queue_manager.queue] == [
            ("/songs/First---aaa11111111.mp4", "Bob"),
            (SONG, "Alice"),
            ("/songs/Last---ccc11111111.mp4", "Cy"),
        ]
        [row] = rig.tracker._items
        assert (row.user, row.download_status) == ("Alice", "complete")

    def test_dismissing_the_processing_row_removes_the_queue_row(self, rig, queue_manager):
        assert rig.tracker.dismiss(rig.row.id) is True

        assert rig.tracker._items == []
        assert [i["user"] for i in queue_manager.queue] == ["Bob", "Cy"]

    def test_after_only_the_queue_row_is_dismissed_a_retry_is_for_the_library(
        self, rig, queue_manager
    ):
        queue_manager.queue_edit(URL, "delete")
        assert rig.tracker._items == [rig.row]

        assert rig.tracker.retry(rig.row.id) is True
        rig.finish()

        assert [i["user"] for i in queue_manager.queue] == ["Bob", "Cy"]
        [row] = rig.tracker._items
        assert row.download_status == "complete"


class TestWiringOrder:
    def test_an_event_emitted_inside_song_downloaded_finds_the_path_set(
        self, queue_manager, events
    ):
        """LibraryTools emits processing events synchronously from its song_downloaded handler."""
        hold = QueueHold(queue_manager, events, MagicMock(), MagicMock(), MagicMock())
        events.on("song_downloaded", lambda path: events.emit("processing_skipped", path))
        click(hold)

        events.emit("song_downloaded", SONG)

        [item] = queue_manager.queue
        assert (item["file"], item["waiting"]) == (SONG, None)
