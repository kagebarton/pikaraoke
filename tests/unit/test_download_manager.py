"""Unit tests for download_manager module."""

import threading
from unittest.mock import MagicMock, patch

import pytest

from pikaraoke.lib.download_manager import DownloadManager
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.srt_provenance import is_generated, mark_generated


@pytest.fixture(autouse=True)
def _mock_asr_fetch():
    """Never spawn the real auto-sub yt-dlp subprocess in unit tests.

    ``_execute_download``'s success path calls ``download_auto_en_subs``; stub
    it module-wide so no test hits the network. Tests that assert on it request
    this fixture by name.
    """
    with patch("pikaraoke.lib.download_manager.download_auto_en_subs", return_value=None) as mock:
        yield mock


@pytest.fixture
def events():
    """Create a real EventSystem instance for testing."""
    return EventSystem()


@pytest.fixture
def preferences():
    """Create a real PreferenceManager instance for testing."""
    return PreferenceManager()


@pytest.fixture
def song_manager():
    """Create a mock SongManager."""
    mock = MagicMock()
    mock.songs = MagicMock()
    return mock


@pytest.fixture
def download_manager(events, preferences, song_manager):
    """Create a DownloadManager with real Events/Prefs and mocked managers."""
    return DownloadManager(
        events=events,
        preferences=preferences,
        song_manager=song_manager,
        download_path="/songs",
        youtubedl_proxy=None,
        additional_ytdl_args=None,
    )


class TestDownloadManagerInit:
    """Tests for DownloadManager initialization."""

    def test_init_creates_queue(self, download_manager):
        """Test that init creates an empty queue."""
        assert download_manager.download_queue.empty()
        assert download_manager._is_downloading is False
        assert download_manager._worker_thread is None

    def test_start_creates_worker_thread(self, download_manager):
        """Test that start creates and starts a daemon thread."""
        download_manager.start()

        assert download_manager._worker_thread is not None
        assert download_manager._worker_thread.daemon is True
        assert download_manager._worker_thread.is_alive()


class TestDownloadManagerQueueDownload:
    """Tests for DownloadManager.queue_download method."""

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_queue_download_first_item(self, mock_gettext, download_manager, events):
        """Test queueing first download shows 'starting' message and emits event."""
        notifications = []
        events.on("notification", lambda msg, *args: notifications.append(msg))

        download_manager.queue_download("https://youtube.com/watch?v=test", user="TestUser")

        assert download_manager.download_queue.qsize() == 1
        assert len(notifications) == 1
        assert "Download starting" in notifications[0]

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_queue_download_with_pending(self, mock_gettext, download_manager, events):
        """Test queueing when items are pending shows queue position."""
        notifications = []
        events.on("notification", lambda msg, *args: notifications.append(msg))

        download_manager._is_downloading = True  # Simulate active download

        download_manager.queue_download("https://youtube.com/watch?v=test", user="TestUser")

        assert len(notifications) == 1
        assert "Download queued" in notifications[0]

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_queue_download_with_title(self, mock_gettext, download_manager, events):
        """Test queueing with custom title uses title in message."""
        notifications = []
        events.on("notification", lambda msg, *args: notifications.append(msg))

        download_manager.queue_download(
            "https://youtube.com/watch?v=test",
            title="My Custom Title",
            user="TestUser",
        )

        assert len(notifications) == 1
        assert "My Custom Title" in notifications[0]

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_queue_download_stores_request_data(self, mock_gettext, download_manager):
        """Test that queue stores all request data."""
        download_manager.queue_download(
            "https://youtube.com/watch?v=test123",
            enqueue=True,
            user="TestUser",
            title="Test Song",
        )

        item = download_manager.download_queue.get_nowait()
        assert item["video_url"] == "https://youtube.com/watch?v=test123"
        assert item["enqueue"] is True
        assert item["user"] == "TestUser"
        assert item["title"] == "Test Song"

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_queue_download_strips_playlist_param(self, mock_gettext, download_manager):
        """Test that playlist parameter is stripped from URL."""
        download_manager.queue_download(
            "https://youtube.com/watch?v=test123&list=PLxxx",
            user="TestUser",
        )

        item = download_manager.download_queue.get_nowait()
        assert item["video_url"] == "https://youtube.com/watch?v=test123"

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_second_request_for_a_waiting_video_is_not_queued(
        self, mock_gettext, download_manager, events
    ):
        """A stale page or a second phone must not queue the same video twice, in any link form."""
        queued = []
        events.on("download_queued", queued.append)

        first = download_manager.queue_download("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        again = download_manager.queue_download("https://youtu.be/dQw4w9WgXcQ")

        assert (first, again) == (True, False)
        assert download_manager.download_queue.qsize() == 1
        assert len(download_manager.pending_downloads) == 1
        assert len(queued) == 1

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_request_for_the_video_downloading_now_is_not_queued(
        self, mock_gettext, download_manager
    ):
        download_manager.active_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        queued = download_manager.queue_download("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        assert queued is False
        assert download_manager.download_queue.qsize() == 0

    @patch("flask_babel._", side_effect=lambda x: x)
    def test_a_cancelled_video_can_be_queued_again(self, mock_gettext, download_manager):
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        download_manager.queue_download(url)
        download_manager.cancel_pending_download(url)

        assert download_manager.is_waiting("dQw4w9WgXcQ") is False
        assert download_manager.queue_download(url) is True


class TestDownloadManagerExecuteDownload:
    """Tests for DownloadManager._execute_download method."""

    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_execute_download_success(
        self, mock_build_cmd, mock_popen, mock_gettext, download_manager, song_manager, events
    ):
        """Test successful download execution."""
        notifications = []
        events.on("notification", lambda msg, *args: notifications.append(msg))

        mock_build_cmd.return_value = ["yt-dlp", "-o", "/songs/", "url"]

        mock_process = MagicMock()
        mock_process.communicate.return_value = ("Starting download...", None)
        mock_process.returncode = 0
        mock_popen.return_value = mock_process

        # Mock find_by_id to return a path
        song_manager.songs.find_by_id.return_value = "/songs/Artist - Song---abc12345678.mp4"

        # Mock Path.mkdir to avoid filesystem operations
        with patch("pathlib.Path.mkdir"):
            rc = download_manager._execute_download(
                "https://youtube.com/watch?v=abc12345678", "Title"
            )

        assert rc == 0
        song_manager.songs.find_by_id.assert_called_once_with("/songs", "abc12345678")
        # add_if_valid is no longer called directly; a "song_downloaded" event is emitted instead
        assert any("Downloaded" in n for n in notifications)
        assert not any("Error downloading" in n for n in notifications)

    @pytest.mark.parametrize(
        "output, expected",
        [
            ("[info] done\nPIKARAOKE_VIEW_COUNT 1234567\n", 1234567),
            ("PIKARAOKE_VIEW_COUNT NA\n", None),
            ("Starting download...", None),
        ],
    )
    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_the_printed_view_count_is_stored_before_song_downloaded(
        self,
        mock_build_cmd,
        mock_popen,
        mock_gettext,
        download_manager,
        song_manager,
        events,
        output,
        expected,
    ):
        order = []
        song_manager.register_download.side_effect = lambda *a: order.append(("register", a))
        events.on("song_downloaded", lambda path: order.append(("event", path)))
        mock_build_cmd.return_value = ["yt-dlp", "url"]
        mock_popen.return_value.communicate.return_value = (output, None)
        mock_popen.return_value.returncode = 0
        path = "/songs/Artist - Song---abc12345678.mp4"
        song_manager.songs.find_by_id.return_value = path

        with patch("pathlib.Path.mkdir"):
            download_manager._execute_download("https://youtube.com/watch?v=abc12345678", "T")

        assert order == [("register", (path, expected)), ("event", path)]

    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_a_failed_download_registers_nothing_and_logs_the_output(
        self, mock_build_cmd, mock_popen, mock_gettext, download_manager, song_manager, caplog
    ):
        mock_build_cmd.return_value = ["yt-dlp", "url"]
        mock_popen.return_value.communicate.return_value = ("ERROR: video unavailable", None)
        mock_popen.return_value.returncode = 1

        download_manager._execute_download("https://youtube.com/watch?v=abc12345678", "T")

        song_manager.register_download.assert_not_called()
        assert "ERROR: video unavailable" in caplog.text

    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_execute_download_failure(
        self, mock_build_cmd, mock_popen, mock_gettext, download_manager, events
    ):
        """Test download failure is handled without retry."""
        notifications = []
        events.on("notification", lambda msg, cat="info": notifications.append((msg, cat)))

        mock_build_cmd.return_value = ["yt-dlp", "url"]

        mock_process = MagicMock()
        mock_process.communicate.return_value = ("", None)
        mock_process.returncode = 1
        mock_popen.return_value = mock_process

        rc = download_manager._execute_download("url", "Title")

        assert rc == 1
        # Should have "Error downloading" message with danger category
        assert any("Error downloading" in msg and cat == "danger" for msg, cat in notifications)

    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_user_cancel_suppresses_error_toast(
        self, mock_build_cmd, mock_popen, mock_gettext, download_manager, events
    ):
        """A user cancel kills yt-dlp, so the process exits non-zero — but that
        must surface as silence, not the danger toast / download_error a genuine
        failure raises."""
        notifications = []
        events.on("notification", lambda msg, cat="info": notifications.append((msg, cat)))
        download_errors = []
        events.on("download_error", lambda data: download_errors.append(data))

        mock_build_cmd.return_value = ["yt-dlp", "url"]

        mock_process = MagicMock()

        # Model the real race: the cancel arrives while the download is running,
        # flipping the flag just before communicate() returns the killed rc.
        def _communicate():
            download_manager._cancelling = True
            return ("", None)

        mock_process.communicate.side_effect = _communicate
        mock_process.returncode = 1
        mock_popen.return_value = mock_process

        rc = download_manager._execute_download("url", "Title")

        assert rc == 1
        assert not any(cat == "danger" for _msg, cat in notifications)
        assert download_errors == []
        assert download_manager._cancelling is False  # flag consumed for the next run

    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_execute_download_without_path_emits_download_error(
        self,
        mock_build_cmd,
        mock_popen,
        mock_gettext,
        download_manager,
        song_manager,
        events,
    ):
        """A successful download whose file can't be found ends the tracker row and any held slot."""
        errors = []
        events.on("download_error", errors.append)
        downloaded = []
        events.on("song_downloaded", downloaded.append)
        toasts = []
        events.on("notification", lambda msg, level="info": toasts.append((msg, level)))

        mock_build_cmd.return_value = ["yt-dlp", "url"]

        mock_process = MagicMock()
        mock_process.communicate.return_value = ("No parseable path in output", None)
        mock_process.returncode = 0
        mock_popen.return_value = mock_process

        # Mock find_by_id to return None (file not found)
        song_manager.songs.find_by_id.return_value = None

        url = "https://youtube.com/watch?v=abc"
        download_manager._execute_download(url, "Title")

        assert errors == [{"url": url, "error": "Downloaded file not found"}]
        assert downloaded == []
        assert ("Error downloading song: Title", "danger") in toasts
        assert not any("Downloaded:" in msg for msg, _level in toasts)


class TestDownloadManagerSpecialCharacters:
    """Tests for handling special characters in downloaded filenames.

    These tests prevent regressions where special characters in song titles
    (common in non-English songs) break the hand-off to the rest of the pipeline.
    See commit f399b57 for the original fix.
    """

    @pytest.mark.parametrize(
        "video_id,file_path",
        [
            ("abc12345678", "/songs/Babymetal - ギミチョコ---abc12345678.mp4"),
            ("xyz98765432", "/songs/BTS - 봄날---xyz98765432.mp4"),
            ("def456789ab", "/songs/Tom & Jerry - What's Up---def456789ab.mp4"),
        ],
        ids=["japanese", "korean", "special_chars"],
    )
    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_execute_download_special_characters_emits_song_downloaded(
        self,
        mock_build_cmd,
        mock_popen,
        mock_gettext,
        video_id,
        file_path,
        download_manager,
        song_manager,
        events,
    ):
        """A special-character filename still reaches song_downloaded with the right path."""
        downloaded = []
        events.on("song_downloaded", downloaded.append)
        mock_build_cmd.return_value = ["yt-dlp", "url"]
        mock_process = MagicMock()
        mock_process.communicate.return_value = ("Done", None)
        mock_process.returncode = 0
        mock_popen.return_value = mock_process

        song_manager.songs.find_by_id.return_value = file_path

        # Mock Path.mkdir to avoid filesystem operations
        with patch("pathlib.Path.mkdir"):
            download_manager._execute_download(
                f"https://youtube.com/watch?v={video_id}", title="Test"
            )

        assert downloaded == [file_path]

    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_asr_caption_fetched_after_successful_download(
        self,
        mock_build_cmd,
        mock_popen,
        mock_gettext,
        _mock_asr_fetch,
        download_manager,
        song_manager,
    ):
        """The auto-caption json3 is fetched for the third source at download time."""
        mock_build_cmd.return_value = ["yt-dlp", "url"]
        mock_process = MagicMock()
        mock_process.communicate.return_value = ("done", None)
        mock_process.returncode = 0
        mock_popen.return_value = mock_process
        song_manager.songs.find_by_id.return_value = "/songs/Song---abc12345678.mp4"

        with patch("pathlib.Path.mkdir"):
            download_manager._execute_download("https://youtube.com/watch?v=abc12345678", "Title")

        _mock_asr_fetch.assert_called_once()
        url, subs_dir, stem, info_json = _mock_asr_fetch.call_args.args
        assert url == "https://youtube.com/watch?v=abc12345678"
        assert subs_dir.endswith("subtitles")
        assert stem == "Song---abc12345678"
        assert info_json == "/songs/Song---abc12345678.info.json"

    def test_info_json_is_deleted_after_the_fetch(
        self, _mock_asr_fetch, download_manager, tmp_path
    ):
        """The download's info JSON is a scratch file: gone whether the fetch worked or not."""
        song = tmp_path / "Song---abc12345678.mp4"
        info_json = tmp_path / "Song---abc12345678.info.json"

        info_json.write_text("{}", encoding="utf-8")
        download_manager._fetch_asr_caption("https://youtube.com/watch?v=abc12345678", song)
        assert not info_json.exists()

        info_json.write_text("{}", encoding="utf-8")
        _mock_asr_fetch.side_effect = RuntimeError("yt-dlp exploded")
        download_manager._fetch_asr_caption("https://youtube.com/watch?v=abc12345678", song)
        assert not info_json.exists()

    def test_asr_caption_fetch_failure_is_swallowed(
        self, _mock_asr_fetch, download_manager, tmp_path
    ):
        """A fetch error never fails the download — the song just aligns two-source."""
        _mock_asr_fetch.side_effect = RuntimeError("yt-dlp exploded")
        # Must not raise.
        download_manager._fetch_asr_caption(
            "https://youtube.com/watch?v=x", tmp_path / "Song---abc12345678.mp4"
        )

    def test_move_downloaded_subtitle_bracketed_title(self, download_manager, tmp_path):
        """Subtitle move must handle glob metacharacters in the title (e.g. [Live]).

        Regression: an unescaped glob on video.stem treats '[Live]' as a character
        class, so the .srt is never found/moved and the alignment pipeline gets nothing.
        """
        stem = "Song [Live]---abc12345678"
        video = tmp_path / f"{stem}.mp4"
        video.write_text("x")
        srt = tmp_path / f"{stem}.en.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")

        download_manager._move_downloaded_subtitle(str(video))

        moved = tmp_path / "subtitles" / f"{stem}.srt"
        assert moved.exists(), "subtitle should move into subtitles/ even with [brackets] in title"
        assert not srt.exists(), "original subtitle should be removed after the move"

    def test_move_downloaded_subtitle_clears_stale_generated_marker(
        self, download_manager, tmp_path
    ):
        """A freshly downloaded caption promoted onto a path already holding a
        generated (marked) SRT must not leave the stale marker behind — it
        would misrepresent the new, real caption as pipeline output."""
        stem = "Song---abc12345678"
        video = tmp_path / f"{stem}.mp4"
        video.write_text("x")
        subs = tmp_path / "subtitles"
        subs.mkdir()
        stale_target = subs / f"{stem}.srt"
        stale_target.write_text("stale generated content")
        mark_generated(stale_target)
        srt = tmp_path / f"{stem}.en.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")

        download_manager._move_downloaded_subtitle(str(video))

        moved = subs / f"{stem}.srt"
        assert moved.read_text() == "1\n00:00:00,000 --> 00:00:01,000\nhi\n"
        assert not is_generated(moved)


class TestBilibiliDownload:
    """A Bilibili download finds its file by the BV ID and skips YouTube's caption fetch."""

    @patch("flask_babel._", side_effect=lambda x: x)
    @patch("subprocess.Popen")
    @patch("pikaraoke.lib.download_manager.build_ytdl_download_command")
    def test_a_download_emits_song_downloaded_and_never_asks_for_an_asr_caption(
        self,
        mock_build_cmd,
        mock_popen,
        _gettext,
        download_manager,
        song_manager,
        events,
        _mock_asr_fetch,
        tmp_path,
    ):
        song = tmp_path / "T---BV1Jj411c7zG.mp4"
        song.write_text("x")
        downloaded = []
        events.on("song_downloaded", downloaded.append)
        mock_build_cmd.return_value = ["yt-dlp", "url"]
        mock_popen.return_value = MagicMock(
            communicate=MagicMock(return_value=("", None)), returncode=0
        )
        song_manager.songs.find_by_id.return_value = str(song)

        rc = download_manager._execute_download(
            "https://www.bilibili.com/video/BV1Jj411c7zG?p=1", "T"
        )

        assert rc == 0
        song_manager.songs.find_by_id.assert_called_once_with("/songs", "BV1Jj411c7zG")
        assert downloaded == [str(song)]
        _mock_asr_fetch.assert_not_called()

    def test_cancelling_part_one_keeps_the_finished_part_two(self, download_manager, tmp_path):
        download_manager._download_path = str(tmp_path)
        partial = tmp_path / "T---BV1Jj411c7zG.f30032.mp4.part"
        other_part = tmp_path / "T---BV1Jj411c7zG_p2.mp4"
        for f in (partial, other_part):
            f.write_text("x")

        download_manager._cleanup_partial_downloads("BV1Jj411c7zG")

        assert not partial.exists()
        assert other_part.exists()

    def test_cancelling_part_two_keeps_part_twenty(self, download_manager, tmp_path):
        download_manager._download_path = str(tmp_path)
        partial = tmp_path / "T---BV1Jj411c7zG_p2.f30032.mp4.part"
        part_twenty = tmp_path / "T---BV1Jj411c7zG_p20.mp4"
        for f in (partial, part_twenty):
            f.write_text("x")

        download_manager._cleanup_partial_downloads("BV1Jj411c7zG_p2")

        assert not partial.exists()
        assert part_twenty.exists()

    def test_cancelling_a_youtube_id_keeps_a_bv_song_ending_in_it(self, download_manager, tmp_path):
        download_manager._download_path = str(tmp_path)
        partial = tmp_path / "T---V1Jj411c7zG.f137.mp4.part"
        bv_song = tmp_path / "Other---BV1Jj411c7zG.mp4"
        titled = tmp_path / "About V1Jj411c7zG. Live [abcdefghijk].mp4"
        for f in (partial, bv_song, titled):
            f.write_text("x")

        download_manager._cleanup_partial_downloads("V1Jj411c7zG")

        assert not partial.exists()
        assert bv_song.exists()
        assert titled.exists()


class TestCancelActiveDownload:
    """Tests for cancelling the in-flight download (process kill + partial cleanup)."""

    def test_cancel_kills_process_and_cleans_only_matching_partials(
        self, download_manager, tmp_path
    ):
        """Cancel must kill yt-dlp and delete the active song's partials, leaving the
        rest of the library intact — including songs whose titles contain glob
        metacharacters like '[Live]'.

        Regression: cleanup keyed on a bracketed ``[VIDEOID]`` would be read as a glob
        character class and could match (and unlink) unrelated songs. Matching on the
        bare 11-char ID keeps it literal-safe.
        """
        download_manager._download_path = str(tmp_path)
        active_id = "dQw4w9WgXcQ"
        active_url = f"https://www.youtube.com/watch?v={active_id}"

        active_partials = [
            tmp_path / f"Cancelled Song [{active_id}].mp4.part",
            tmp_path / f"Cancelled Song---{active_id}.webm",
        ]
        keepers = [
            tmp_path / "Keeper [oHg5SJYRHA0].mp4",
            tmp_path / "Live At [Live] [9bZkp7q19f0].mp4",
        ]
        for f in active_partials + keepers:
            f.write_text("x")

        proc = MagicMock()
        download_manager._active_process = proc
        download_manager.active_url = active_url
        download_manager._is_downloading = True

        download_manager.cancel_active_download(active_url)

        proc.kill.assert_called_once()
        assert download_manager._active_process is None
        assert download_manager.active_url is None
        assert download_manager._is_downloading is False
        for f in active_partials:
            assert not f.exists(), f"active partial {f.name} should be cleaned up"
        for f in keepers:
            assert f.exists(), f"unrelated library file {f.name} must survive cancel"

    def test_cancel_cleans_partials_in_separate_temp_dir(self, download_manager, tmp_path):
        """With a separate temp_dir, yt-dlp writes .part/merge intermediates there via
        ``--paths temp:``; cancel must sweep that directory too, keyed on the active id,
        or the partials orphan (unrelated temp files must survive)."""
        songs_dir = tmp_path / "songs"
        temp_dir = tmp_path / "temp"
        songs_dir.mkdir()
        temp_dir.mkdir()
        download_manager._download_path = str(songs_dir)
        download_manager._temp_dir = str(temp_dir)
        active_id = "dQw4w9WgXcQ"
        active_url = f"https://www.youtube.com/watch?v={active_id}"

        temp_partials = [
            temp_dir / f"Cancelled Song [{active_id}].mp4.part",
            temp_dir / f"Cancelled Song---{active_id}.f137.mp4",
        ]
        temp_keeper = temp_dir / "Other [oHg5SJYRHA0].mp4.part"
        for f in temp_partials + [temp_keeper]:
            f.write_text("x")

        download_manager._active_process = MagicMock()
        download_manager.active_url = active_url
        download_manager._is_downloading = True

        download_manager.cancel_active_download(active_url)

        for f in temp_partials:
            assert not f.exists(), f"temp partial {f.name} should be cleaned up"
        assert temp_keeper.exists(), "an unrelated download's temp partial must survive"

    def test_cancel_with_mismatched_url_is_noop(self, download_manager, tmp_path):
        """A stale cancel (target URL no longer the active one) must not kill the
        process or touch the library — the active download has moved on."""
        download_manager._download_path = str(tmp_path)
        active_id = "dQw4w9WgXcQ"
        active_url = f"https://www.youtube.com/watch?v={active_id}"
        partial = tmp_path / f"Now Playing [{active_id}].mp4.part"
        partial.write_text("x")

        proc = MagicMock()
        download_manager._active_process = proc
        download_manager.active_url = active_url
        download_manager._is_downloading = True

        download_manager.cancel_active_download("https://www.youtube.com/watch?v=oHg5SJYRHA0")

        proc.kill.assert_not_called()
        assert download_manager._active_process is proc
        assert download_manager.active_url == active_url
        assert download_manager._is_downloading is True
        assert partial.exists(), "a mismatched cancel must not clean another download's files"


class TestCancelPendingDownload:
    """Tests for cancelling a still-queued download (no process kill)."""

    @staticmethod
    def _request(url):
        return {"video_url": url, "enqueue": True, "user": "User", "title": "Title"}

    def test_cancel_queued_item_drops_it_without_recording_skip(self, download_manager):
        """A queued cancel is satisfied by the queue rebuild alone; the URL must
        NOT land in the skip-set, or a later re-queue of the same song would be
        silently dropped by the worker."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        req = self._request(url)
        download_manager.download_queue.put(req)
        download_manager.pending_downloads.append(req)

        download_manager.cancel_pending_download(url)

        assert download_manager.download_queue.empty()
        assert download_manager.pending_downloads == []
        assert url not in download_manager._cancelled_urls

    def test_cancel_keeps_other_queued_items(self, download_manager):
        """Cancelling one queued URL must leave the rest of the queue intact."""
        cancel_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        keep_url = "https://www.youtube.com/watch?v=oHg5SJYRHA0"
        for u in (cancel_url, keep_url):
            req = self._request(u)
            download_manager.download_queue.put(req)
            download_manager.pending_downloads.append(req)

        download_manager.cancel_pending_download(cancel_url)

        remaining = []
        while not download_manager.download_queue.empty():
            remaining.append(download_manager.download_queue.get_nowait()["video_url"])
        assert remaining == [keep_url]
        assert [d["video_url"] for d in download_manager.pending_downloads] == [keep_url]
        assert cancel_url not in download_manager._cancelled_urls

    def test_cancel_just_dequeued_item_records_skip(self, download_manager):
        """If the worker just dequeued the item (queue empty, not yet active),
        the rebuild can't find it, so the URL is recorded for the worker to skip
        as it starts."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        # Queue empty and nothing active: the item is in the dequeue window.
        assert download_manager.active_url is None
        download_manager.cancel_pending_download(url)

        assert url in download_manager._cancelled_urls

    def test_cancel_active_url_routed_as_pending_kills_instead_of_recording(
        self, download_manager, tmp_path
    ):
        """The tracker flips status to 'active' only lazily, so an in-flight
        download can be routed through the pending path. It must be killed, not
        recorded — a recorded entry would leak (the worker is past its skip
        check and would never discard it)."""
        download_manager._download_path = str(tmp_path)
        active_id = "dQw4w9WgXcQ"
        active_url = f"https://www.youtube.com/watch?v={active_id}"
        proc = MagicMock()
        download_manager._active_process = proc
        download_manager.active_url = active_url
        download_manager._is_downloading = True

        download_manager.cancel_pending_download(active_url)

        proc.kill.assert_called_once()
        assert download_manager.active_url is None
        assert download_manager._is_downloading is False
        assert active_url not in download_manager._cancelled_urls  # killed, not leaked

    def test_worker_skips_and_discards_recorded_url(self, download_manager):
        """End-to-end: the worker skips a request whose URL is in _cancelled_urls
        AND discards that entry, so a recorded in-flight cancel can never leak."""
        executed = []
        processed_keeper = threading.Event()

        def fake_execute(video_url, title):
            executed.append(video_url)
            if video_url == keep_url:
                processed_keeper.set()
            return 0

        download_manager._execute_download = fake_execute  # bypass real subprocess

        cancel_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        keep_url = "https://www.youtube.com/watch?v=oHg5SJYRHA0"
        download_manager._cancelled_urls.add(cancel_url)

        download_manager.start()
        download_manager.download_queue.put(self._request(cancel_url))
        download_manager.download_queue.put(self._request(keep_url))

        assert processed_keeper.wait(timeout=5), "worker never reached the keeper URL"
        assert cancel_url not in executed, "a recorded URL must be skipped, not downloaded"
        assert keep_url in executed
        assert cancel_url not in download_manager._cancelled_urls, "skip must discard (no leak)"

    def test_a_crashing_download_says_so_and_ends_its_row(self, download_manager, events):
        """An exception in the worker is a failed download: a danger toast and download_error,
        so a held queue slot is freed."""
        errors = []
        events.on("download_error", errors.append)
        toasts = []
        events.on("notification", lambda msg, level="info": toasts.append((msg, level)))
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(download_manager, "_execute_download", side_effect=RuntimeError("boom")):
            download_manager.start()
            download_manager.queue_download(url, enqueue=True, user="Alice", title="Title")
            download_manager.download_queue.join()

        assert errors == [{"url": url, "error": "boom"}]
        assert ("Error downloading song: Title", "danger") in toasts

    def test_a_crash_with_no_message_is_named_and_logged_with_its_traceback(
        self, download_manager, events, caplog
    ):
        errors = []
        events.on("download_error", errors.append)
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        with patch.object(download_manager, "_execute_download", side_effect=KeyError()):
            download_manager.start()
            download_manager.queue_download(url, enqueue=True, user="Alice", title="Title")
            download_manager.download_queue.join()

        assert errors == [{"url": url, "error": "KeyError"}]
        assert any(record.exc_info for record in caplog.records)
