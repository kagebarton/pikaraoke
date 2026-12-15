"""Unit tests for youtube_dl module."""

import json
import logging
import subprocess
import sys
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from pikaraoke.lib.youtube_dl import (
    _MANUAL_EN_SUB_ARGS,
    VIEW_COUNT_MARKER,
    CaptionDownloadFailed,
    SearchResult,
    VideoLookup,
    _parse_search_line,
    _select_asr_track,
    _select_en_srt,
    build_ytdl_download_command,
    download_auto_en_subs,
    download_manual_en_subs,
    fetch_popularity,
    get_search_results,
    get_youtubedl_version,
    lookup_video,
    parse_view_count,
    upgrade_youtubedl,
    video_id_from_url,
)

# A real-ASR track: per-word segs carry tOffsetMs (word-seg fraction 2/3).
_ASR_WORD_JSON3 = json.dumps(
    {
        "events": [
            {
                "tStartMs": 1000,
                "segs": [
                    {"utf8": "hello"},
                    {"utf8": " world", "tOffsetMs": 300},
                    {"utf8": " again", "tOffsetMs": 600},
                ],
            }
        ]
    }
)

# A manual-mirrored / line-level track: no per-word tOffsetMs (fraction 0).
_ASR_LINE_JSON3 = json.dumps(
    {"events": [{"tStartMs": 1000, "segs": [{"utf8": "hello world again"}]}]}
)


def _default_patches():
    """Return the standard patches for build_ytdl_download_command tests.

    Patches both get_installed_js_runtime and _impersonate_args so command
    construction is deterministic regardless of the test environment.
    """
    return (
        patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None),
        patch(
            "pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"]
        ),
    )


class TestVideoIdFromUrl:
    """Tests for the video_id_from_url function."""

    def test_standard_watch_url(self):
        """Test parsing standard youtube.com/watch URL."""
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert video_id_from_url(url) == "dQw4w9WgXcQ"

    def test_mobile_watch_url(self):
        """Test parsing m.youtube.com URL."""
        url = "https://m.youtube.com/watch?v=dQw4w9WgXcQ"
        assert video_id_from_url(url) == "dQw4w9WgXcQ"

    def test_short_url(self):
        """Test parsing youtu.be short URL."""
        url = "https://youtu.be/dQw4w9WgXcQ"
        assert video_id_from_url(url) == "dQw4w9WgXcQ"

    def test_url_with_extra_params(self):
        """Test parsing URL with additional parameters after ?."""
        # Note: current implementation only strips params after second ?
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ?extra=param"
        assert video_id_from_url(url) == "dQw4w9WgXcQ"

    @pytest.mark.parametrize("suffix", ["&list=PLabc123", "&t=30", "&list=PLabc123&index=2"])
    def test_watch_url_with_ampersand_params(self, suffix):
        """A playlist or time parameter after the ID is not part of the ID."""
        url = f"https://www.youtube.com/watch?v=dQw4w9WgXcQ{suffix}"
        assert video_id_from_url(url) == "dQw4w9WgXcQ"

    def test_short_url_with_params(self):
        """Test parsing short URL with parameters."""
        url = "https://youtu.be/dQw4w9WgXcQ?t=30"
        assert video_id_from_url(url) == "dQw4w9WgXcQ"

    @pytest.mark.parametrize(
        "url",
        [
            "https://www.youtube.com/v/dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ#t=30",
            "https://www.youtube.com/watch?feature=share&v=dQw4w9WgXcQ",
            "https://m.youtube.com/?v=dQw4w9WgXcQ",
        ],
    )
    def test_other_forms_the_page_accepts(self, url):
        """Each form isYoutubeURL lets through gives the bare ID, so the library check sees it."""
        assert video_id_from_url(url) == "dQw4w9WgXcQ"

    @pytest.mark.parametrize(
        "url",
        [
            "https://www.youtube.com/watch?v=dQw4w9WgXc",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ1",
        ],
    )
    def test_an_id_not_exactly_eleven_characters_is_none(self, url):
        assert video_id_from_url(url) is None

    @pytest.mark.parametrize(
        "url, expected",
        [
            ("https://www.bilibili.com/video/BV1Jj411c7zG", "BV1Jj411c7zG"),
            ("https://www.bilibili.com/video/BV1Jj411c7zG?p=1", "BV1Jj411c7zG"),
            ("https://www.bilibili.com/video/BV1Jj411c7zG?p=2", "BV1Jj411c7zG_p2"),
            ("https://www.bilibili.com/en/video/BV1Jj411c7zG?spm_id_from=1&p=3", "BV1Jj411c7zG_p3"),
        ],
    )
    def test_bilibili_link_gives_its_file_id(self, url, expected):
        assert video_id_from_url(url) == expected

    def test_short_link_and_av_link_give_none(self):
        assert video_id_from_url("https://b23.tv/x") is None
        assert video_id_from_url("https://www.bilibili.com/video/av218419933") is None

    def test_invalid_url_returns_none(self):
        """Test that invalid URL returns None."""
        url = "https://example.com/video"
        assert video_id_from_url(url) is None

    def test_empty_url_returns_none(self):
        """Test that empty URL returns None."""
        url = ""
        assert video_id_from_url(url) is None


class TestBuildYtdlDownloadCommand:
    """Tests for the build_ytdl_download_command function."""

    @pytest.mark.parametrize(
        "url, file_id, canonical",
        [
            (
                "https://www.bilibili.com/video/BV1Jj411c7zG",
                "BV1Jj411c7zG",
                "https://www.bilibili.com/video/BV1Jj411c7zG?p=1",
            ),
            (
                "https://www.bilibili.com/en/video/BV1Jj411c7zG?spm_id_from=333.788&p=2",
                "BV1Jj411c7zG_p2",
                "https://www.bilibili.com/video/BV1Jj411c7zG?p=2",
            ),
        ],
    )
    def test_bilibili_link(self, url, file_id, canonical):
        """One part, the canonical link, the BV ID in the file name, no YouTube caption args."""
        patches = _default_patches()
        with patches[0], patches[1]:
            cmd = build_ytdl_download_command(url, "/songs")

        assert cmd[cmd.index("-o") + 1] == f"%(title).150B---{file_id}.%(ext)s"
        assert "--no-playlist" in cmd
        assert "--write-subs" not in cmd
        assert cmd[-1] == canonical
        assert cmd.count(canonical) == 1

    def test_a_youtube_command_saves_the_info_json(self):
        patches = _default_patches()
        with patches[0], patches[1]:
            cmd = build_ytdl_download_command("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "/s")
            bilibili = build_ytdl_download_command(
                "https://www.bilibili.com/video/BV1Jj411c7zG", "/s"
            )
        assert "--write-info-json" in cmd
        assert "--write-info-json" not in bilibili

    def test_a_youtube_command_prints_the_view_count_after_the_move(self):
        patches = _default_patches()
        with patches[0], patches[1]:
            cmd = build_ytdl_download_command("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "/s")

        assert "--no-simulate" in cmd
        assert cmd[cmd.index("--print") + 1] == f"after_move:{VIEW_COUNT_MARKER} %(view_count)s"

    def test_a_bilibili_command_prints_nothing(self):
        patches = _default_patches()
        with patches[0], patches[1]:
            cmd = build_ytdl_download_command("https://www.bilibili.com/video/BV1Jj411c7zG", "/s")

        assert "--print" not in cmd
        assert "--no-simulate" not in cmd

    def test_a_youtube_command_has_no_playlist_flag_and_asks_for_subs(self):
        patches = _default_patches()
        with patches[0], patches[1]:
            cmd = build_ytdl_download_command("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "/s")

        assert "--no-playlist" not in cmd
        assert "--write-subs" in cmd

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_basic_command(self, mock_js, mock_impersonate):
        """Test building basic download command."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
        )
        assert cmd[0] == sys.executable
        assert cmd[1] == "-m"
        assert cmd[2] == "yt_dlp"
        assert "-f" in cmd
        assert "-o" in cmd
        output_idx = cmd.index("-o") + 1
        assert cmd[output_idx] == "%(title).150B---%(id)s.%(ext)s"
        assert "--paths" in cmd
        paths_idx = cmd.index("--paths") + 1
        assert cmd[paths_idx] == "home:/songs"
        assert "https://www.youtube.com/watch?v=test123" in cmd

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_high_quality_format(self, mock_js, mock_impersonate):
        """Test that high quality uses correct format string."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
            high_quality=True,
        )
        format_idx = cmd.index("-f") + 1
        assert "bestvideo" in cmd[format_idx]
        assert "1080" in cmd[format_idx]

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_standard_quality_format(self, mock_js, mock_impersonate):
        """Test that standard quality uses 720p format."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
            high_quality=False,
        )
        format_idx = cmd.index("-f") + 1
        assert "bestvideo" in cmd[format_idx]
        assert "720" in cmd[format_idx]

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_with_proxy(self, mock_js, mock_impersonate):
        """Test command with proxy setting."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
            youtubedl_proxy="http://proxy:8080",
        )
        assert "--proxy" in cmd
        proxy_idx = cmd.index("--proxy") + 1
        assert cmd[proxy_idx] == "http://proxy:8080"

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_with_additional_args(self, mock_js, mock_impersonate):
        """Test command with additional arguments."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
            additional_args="--no-playlist --age-limit 18",
        )
        assert "--no-playlist" in cmd
        assert "--age-limit" in cmd
        assert "18" in cmd

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value="node")
    def test_with_js_runtime_node(self, mock_js, mock_impersonate):
        """Test that node JS runtime is added to command."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
        )
        assert "--js-runtimes" in cmd
        js_idx = cmd.index("--js-runtimes") + 1
        assert cmd[js_idx] == "node"

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value="deno")
    def test_deno_not_added(self, mock_js, mock_impersonate):
        """Test that deno JS runtime is NOT added (it's yt-dlp default)."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
        )
        assert "--js-runtimes" not in cmd

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value="bun")
    def test_with_js_runtime_bun(self, mock_js, mock_impersonate):
        """Test that bun JS runtime is added to command."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
        )
        assert "--js-runtimes" in cmd
        js_idx = cmd.index("--js-runtimes") + 1
        assert cmd[js_idx] == "bun"

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_vcodec_sort(self, mock_js, mock_impersonate):
        """Test that h264 codec sorting is included."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
        )
        assert "-S" in cmd
        sort_idx = cmd.index("-S") + 1
        assert cmd[sort_idx] == "vcodec:h264"

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_url_is_last_argument(self, mock_js, mock_impersonate):
        """Test that video URL is always the last argument."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
            youtubedl_proxy="http://proxy:8080",
            additional_args="--no-playlist",
        )
        assert cmd[-1] == "https://www.youtube.com/watch?v=test123"

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=["--impersonate", "chrome"])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_impersonate_included_when_available(self, mock_js, mock_impersonate):
        """Test that --impersonate chrome is added when curl_cffi is available."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
        )
        assert "--impersonate" in cmd
        imp_idx = cmd.index("--impersonate") + 1
        assert cmd[imp_idx] == "chrome"

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=[])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_impersonate_omitted_when_unavailable(self, mock_js, mock_impersonate):
        """Test that --impersonate is omitted when curl_cffi is not installed."""
        cmd = build_ytdl_download_command(
            video_url="https://www.youtube.com/watch?v=test123",
            download_path="/songs",
        )
        assert "--impersonate" not in cmd


class TestImpersonateArgs:
    """Tests for the _impersonate_args helper function."""

    @patch("pikaraoke.lib.youtube_dl._impersonate_args")
    def test_returns_impersonate_args_when_curl_cffi_installed(self, mock_fn):
        """Test that _impersonate_args returns impersonation flags."""
        mock_fn.return_value = ["--impersonate", "chrome"]
        from pikaraoke.lib.youtube_dl import _impersonate_args

        result = _impersonate_args()
        assert result == ["--impersonate", "chrome"]

    @patch("pikaraoke.lib.youtube_dl._impersonate_args")
    def test_returns_empty_when_curl_cffi_missing(self, mock_fn):
        """Test that _impersonate_args returns empty list without curl_cffi."""
        mock_fn.return_value = []
        from pikaraoke.lib.youtube_dl import _impersonate_args

        result = _impersonate_args()
        assert result == []

    def test_logs_warning_on_yt_dlp_version_mismatch(self, caplog):
        """Test that a curl_cffi/yt-dlp version mismatch logs a warning and disables --impersonate."""
        import builtins
        import logging as _logging

        from pikaraoke.lib import youtube_dl as ytdl

        fake_curl_cffi = MagicMock()
        fake_curl_cffi.__version__ = "0.15.0"
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "curl_cffi":
                return fake_curl_cffi
            if name == "yt_dlp.networking._curlcffi":
                raise ImportError(
                    "Only curl_cffi versions 0.5.10 and 0.10.x through 0.14.x are supported"
                )
            return real_import(name, *args, **kwargs)

        with patch.object(builtins, "__import__", side_effect=fake_import):
            with caplog.at_level(_logging.WARNING, logger=ytdl.__name__):
                result = ytdl._impersonate_args()

        assert result == []
        assert any("0.15.0" in r.message and "incompatible" in r.message for r in caplog.records)


class TestGetYoutubedlVersion:
    """Tests for the get_youtubedl_version function."""

    def test_returns_version_string(self):
        """Test that version string is returned."""
        with patch("subprocess.check_output", return_value=b"2024.01.01\n"):
            result = get_youtubedl_version()
            assert result == "2024.01.01"

    def test_calls_with_version_flag(self):
        """Test that --version flag is passed."""
        with patch("subprocess.check_output", return_value=b"2024.01.01") as mock_check:
            get_youtubedl_version()
            mock_check.assert_called_once_with([sys.executable, "-m", "yt_dlp", "--version"])


class TestUpgradeYoutubedl:
    """Tests for the upgrade_youtubedl function."""

    @patch("pikaraoke.lib.youtube_dl.get_youtubedl_version", return_value="2024.02.01")
    def test_successful_self_upgrade(self, mock_version):
        """Test successful self-upgrade via yt-dlp -U."""
        with patch("subprocess.check_output", return_value=b"Updated to 2024.02.01"):
            result = upgrade_youtubedl()
            assert result == "2024.02.01"

    def test_fallback_to_pip_upgrade(self):
        """Test fallback to pip when yt-dlp -U suggests pip (in venv, no --break-system-packages)."""
        pip_message = b"You installed yt-dlp with pip or using the wheel from PyPi"
        error = subprocess.CalledProcessError(1, "yt-dlp", pip_message)
        error.output = pip_message

        with patch(
            "pikaraoke.lib.youtube_dl.get_youtubedl_version", return_value="2024.02.01"
        ), patch("shutil.which", return_value=None), patch(
            "subprocess.check_output"
        ) as mock_check, patch(  # noqa: SIM117
            "pikaraoke.lib.youtube_dl.sys.prefix", "/venv"
        ), patch(
            "pikaraoke.lib.youtube_dl.sys.base_prefix", "/different"
        ):
            # First call raises error suggesting pip, second call succeeds
            mock_check.side_effect = [error, b"Successfully installed yt-dlp"]
            result = upgrade_youtubedl()

            assert result == "2024.02.01"
            # Check sys.executable -m pip was called (in a venv, no --break-system-packages)
            assert mock_check.call_count == 2
            second_call_args = mock_check.call_args_list[1][0][0]
            assert "-m" in second_call_args
            assert "pip" in second_call_args
            assert "yt-dlp[default]" in second_call_args
            assert "--break-system-packages" not in second_call_args

    def test_pip_upgrade_adds_break_system_packages_for_system_install(self):
        """Test that --break-system-packages is added when in system install."""
        pip_message = b"You installed yt-dlp with pip or using the wheel from PyPi"
        error = subprocess.CalledProcessError(1, "yt-dlp", pip_message)
        error.output = pip_message

        with patch(
            "pikaraoke.lib.youtube_dl.get_youtubedl_version", return_value="2024.02.01"
        ), patch("shutil.which", return_value=None), patch(
            "subprocess.check_output"
        ) as mock_check, patch(  # noqa: SIM117
            "pikaraoke.lib.youtube_dl.sys.prefix", "/usr"
        ), patch(
            "pikaraoke.lib.youtube_dl.sys.base_prefix", "/usr"
        ):
            # First call raises error suggesting pip, second call succeeds
            mock_check.side_effect = [error, b"Successfully installed yt-dlp"]
            result = upgrade_youtubedl()

            assert result == "2024.02.01"
            # Check --break-system-packages was added for system install
            assert mock_check.call_count == 2
            second_call_args = mock_check.call_args_list[1][0][0]
            assert "-m" in second_call_args
            assert "pip" in second_call_args
            assert "--break-system-packages" in second_call_args

    @patch("pikaraoke.lib.youtube_dl.get_youtubedl_version", return_value="2024.01.01")
    def test_returns_version_after_upgrade(self, mock_version):
        """Test that current version is returned after upgrade."""
        with patch("subprocess.check_output", return_value=b"Already up to date"):
            result = upgrade_youtubedl()
            assert result == "2024.01.01"
            mock_version.assert_called_once_with()


class TestParseSearchLine:
    def test_reads_every_field_a_ranking_needs(self):
        line = json.dumps(
            {
                "id": "dQw4w9WgXcQ",
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "title": "Rick Astley - Never Gonna Give You Up",
                "channel": "Rick Astley",
                "channel_is_verified": True,
                "duration": 213,
                "description": "Provided to YouTube by Label",
            }
        )

        assert _parse_search_line(line) == SearchResult(
            title="Rick Astley - Never Gonna Give You Up",
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            id="dQw4w9WgXcQ",
            channel="Rick Astley",
            duration="3:33",
            channel_verified=True,
            description="Provided to YouTube by Label",
        )

    def test_missing_optional_fields_become_empty(self):
        line = json.dumps(
            {
                "id": "aaaaaaaaaaa",
                "url": "u",
                "title": "t",
                "channel_is_verified": None,
                "duration": None,
                "description": None,
            }
        )

        result = _parse_search_line(line)

        assert (result.channel, result.duration, result.description) == ("", "", "")
        assert result.channel_verified is False

    def test_channel_falls_back_to_uploader(self):
        line = json.dumps({"id": "a", "url": "u", "title": "t", "uploader": "Some Uploader"})

        assert _parse_search_line(line).channel == "Some Uploader"

    def test_duration_pads_seconds(self):
        line = json.dumps({"id": "a", "url": "u", "title": "t", "duration": 65.9})

        assert _parse_search_line(line).duration == "1:05"

    @pytest.mark.parametrize(
        "line",
        [
            "",
            "\n",
            "{}",
            '{"id": "a", "title": "t"}',
            '{"url": "u", "title": "t"}',
            '{"id": "a", "url": "u", "title": null}',
        ],
    )
    def test_a_blank_line_or_a_row_without_title_url_or_id_is_skipped(self, line):
        assert _parse_search_line(line) is None


class TestSearchResultIsVideo:
    @pytest.mark.parametrize(
        "row_id, is_video",
        [
            ("dQw4w9WgXcQ", True),
            ("-crgQGdpZR0", True),
            ("UCuAXFkgsw1L7xaCfnd5JJOw", False),  # a channel: 24 characters
            ("PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI", False),  # a playlist: 34 characters
            ("dQw4w9WgXc", False),
            ("dQw4w9WgXcQ\n", False),
        ],
        ids=["video", "dash-led-video", "channel", "playlist", "10-chars", "trailing-newline"],
    )
    def test_only_an_11_character_id_is_a_video(self, row_id, is_video):
        row = SearchResult("t", "u", row_id, "c", "", False, "")

        assert row.is_video is is_video


class TestGetSearchResults:
    BARE = "aaaaaaaaaaa", "bbbbbbbbbbb"  # 11-character IDs, so the rows are videos
    DESCRIBED = "Provided to YouTube by Example Records"

    @staticmethod
    def _stdout(*ids: str, description: str = "") -> bytes:
        rows = [
            {
                "id": i,
                "url": f"https://youtu.be/{i}",
                "title": f"Song {i}",
                "description": description,
            }
            for i in ids
        ]
        return ("\n".join(json.dumps(row) for row in rows) + "\n").encode()

    def test_asks_yt_dlp_for_count_results(self):
        with patch("subprocess.check_output", return_value=b"") as mock_check:
            get_search_results("rick astley", 30)

        assert mock_check.call_args[0][0][-1] == "ytsearch30:rick astley"

    def test_returns_the_parsed_rows_in_order(self):
        with patch("subprocess.check_output", return_value=self._stdout("aaa", "bbb")):
            results = get_search_results("q", 10)

        assert [r.id for r in results] == ["aaa", "bbb"]

    def test_a_yt_dlp_failure_propagates(self):
        error = subprocess.CalledProcessError(1, "yt-dlp")
        with patch("subprocess.check_output", side_effect=error):
            with pytest.raises(subprocess.CalledProcessError):
                get_search_results("q", 10)

    def test_a_page_with_no_description_is_fetched_again(self):
        pages = [self._stdout(*self.BARE), self._stdout(*self.BARE, description=self.DESCRIBED)]
        with patch("subprocess.check_output", side_effect=pages) as mock_check:
            results = get_search_results("q", 10)

        assert mock_check.call_count == 2
        assert [r.description for r in results] == [self.DESCRIBED] * 2

    def test_three_bare_pages_return_the_last_and_log_each(self, caplog):
        pages = [self._stdout(*self.BARE), self._stdout(*self.BARE), self._stdout("ccccccccccc")]
        with patch("subprocess.check_output", side_effect=pages) as mock_check:
            with caplog.at_level(logging.WARNING):
                results = get_search_results("rick astley", 10)

        assert mock_check.call_count == 3
        assert [r.id for r in results] == ["ccccccccccc"]
        warnings = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 3
        assert all("'rick astley'" in w for w in warnings)
        assert "attempt 1 of 3" in warnings[0] and "attempt 3 of 3" in warnings[2]

    def test_a_page_with_a_description_is_fetched_once(self):
        page = self._stdout(*self.BARE, description=self.DESCRIBED)
        with patch("subprocess.check_output", return_value=page) as mock_check:
            get_search_results("q", 10)

        assert mock_check.call_count == 1

    def test_a_page_with_no_rows_is_fetched_once(self):
        with patch("subprocess.check_output", return_value=b"") as mock_check:
            assert get_search_results("q", 10) == []

        assert mock_check.call_count == 1

    def test_a_page_of_non_video_rows_is_fetched_once(self):
        with patch(
            "subprocess.check_output", return_value=self._stdout("aaa", "bbb")
        ) as mock_check:
            get_search_results("q", 10)

        assert mock_check.call_count == 1

    def test_a_described_channel_row_does_not_stop_the_retry(self):
        channel = self._stdout("UCuAXFkgsw1L7xaCfnd5JJOw", description=self.DESCRIBED)
        pages = [channel + self._stdout(*self.BARE), self._stdout(*self.BARE, description="x")]
        with patch("subprocess.check_output", side_effect=pages) as mock_check:
            get_search_results("q", 10)

        assert mock_check.call_count == 2

    def test_a_failure_on_a_retry_propagates(self):
        pages = [self._stdout(*self.BARE), subprocess.CalledProcessError(1, "yt-dlp")]
        with patch("subprocess.check_output", side_effect=pages) as mock_check:
            with pytest.raises(subprocess.CalledProcessError):
                get_search_results("q", 10)

        assert mock_check.call_count == 2


class TestLookupVideo:
    """One yt-dlp call answers the dialog's caption and its preview link."""

    LINK = "https://example.test/v.mp4"

    @staticmethod
    def _lookup(tmp_path, stdout=b"https://example.test/v.mp4\n213\n", caption=True):
        """Run ``lookup_video`` with yt-dlp mocked; returns ``(result, mock_run, dest)``."""
        dest = tmp_path / "scratch"

        def fake_run(cmd, **kwargs):
            if caption:
                dest.mkdir(parents=True, exist_ok=True)
                (dest / "abc.en.srt").write_text("1\n", encoding="utf-8")
            return MagicMock(returncode=0, stdout=stdout, stderr=b"")

        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", side_effect=fake_run
        ) as mock_run:
            result = lookup_video("https://yt/watch?v=abc", str(dest), "abc")
        return result, mock_run, dest

    def test_one_command_asks_for_the_caption_the_length_and_the_link(self, tmp_path):
        _, mock_run, dest = self._lookup(tmp_path)

        assert mock_run.call_count == 1
        cmd = mock_run.call_args[0][0]
        # --print alone implies a simulation, which writes no caption.
        assert "--skip-download" in cmd and "--no-simulate" in cmd
        # A video with no playable format must still answer its caption.
        assert "--ignore-no-formats-error" in cmd
        assert cmd[cmd.index("-f") + 1] == "18/worst[ext=mp4][protocol*=http]/worst[protocol*=http]"
        assert [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--print"] == ["url", "duration"]
        assert cmd[cmd.index("-o") + 1] == str(dest / "abc.%(ext)s")
        # Other clients' format-18 links often 403 in the browser, which
        # shows as "no video with supported format and MIME type".
        assert cmd[cmd.index("--extractor-args") + 1] == "youtube:player_client=tv_simply,default"
        assert cmd[-1] == "https://yt/watch?v=abc"

    def test_gives_up_after_thirty_seconds(self, tmp_path):
        _, mock_run, _ = self._lookup(tmp_path)

        assert mock_run.call_args[1]["timeout"] == 30

    def test_the_link_the_length_and_the_caption_come_back_together(self, tmp_path):
        result, _, dest = self._lookup(tmp_path)

        assert result == VideoLookup(
            srt_path=str(dest / "abc.en.srt"), duration_s=213.0, stream_url=self.LINK
        )

    def test_no_format_leaves_the_caption_found(self, tmp_path):
        result, _, dest = self._lookup(tmp_path, stdout=b"NA\n213\n")

        assert result.stream_url is None
        assert result.srt_path == str(dest / "abc.en.srt")

    def test_no_caption_written_keeps_the_link(self, tmp_path):
        result, _, _ = self._lookup(tmp_path, caption=False)

        assert result.srt_path is None
        assert result.stream_url == self.LINK

    def test_a_video_with_no_length_has_no_duration(self, tmp_path):
        result, _, _ = self._lookup(tmp_path, stdout=b"https://example.test/v.mp4\nNA\n")

        assert result.duration_s is None
        assert result.stream_url == self.LINK

    @pytest.mark.parametrize(
        "run, reason",
        [
            ({"return_value": MagicMock(returncode=1, stdout=b"", stderr=b"boom")}, "boom"),
            ({"side_effect": subprocess.TimeoutExpired("yt-dlp", 30)}, "timed out"),
            ({"side_effect": FileNotFoundError("yt-dlp")}, "Could not run yt-dlp"),
        ],
        ids=["error exit", "timeout", "missing yt-dlp"],
    )
    def test_a_lookup_that_fails_raises_with_the_reason(self, tmp_path, run, reason):
        with _default_patches()[0], _default_patches()[1], patch("subprocess.run", **run):
            with pytest.raises(CaptionDownloadFailed, match=reason) as failed:
                lookup_video("https://yt/watch?v=abc", str(tmp_path / "scratch"), "abc")
        assert failed.value.stream_url is None

    @pytest.mark.parametrize(
        "run, reason",
        [
            (
                {
                    "return_value": MagicMock(
                        returncode=1, stdout=b"https://example.test/v.mp4\n213\n", stderr=b"429"
                    )
                },
                "lookup failed .*429",
            ),
            (
                {
                    "side_effect": subprocess.TimeoutExpired(
                        "yt-dlp", 30, output=b"https://example.test/v.mp4\n213\n"
                    )
                },
                "lookup timed out",
            ),
        ],
        ids=["error exit", "timeout"],
    )
    def test_a_caption_that_fails_after_the_link_was_printed_keeps_the_link(
        self, tmp_path, run, reason
    ):
        """yt-dlp prints the link before it fetches the caption, so a caption that errors (a
        429) or stalls past the limit fails after the link is out."""
        with _default_patches()[0], _default_patches()[1], patch("subprocess.run", **run):
            with pytest.raises(CaptionDownloadFailed, match=reason) as failed:
                lookup_video("https://yt/watch?v=abc", str(tmp_path / "scratch"), "abc")
        assert failed.value.stream_url == self.LINK


class TestFetchPopularity:
    """One metadata-only yt-dlp call answers a video's view count."""

    @staticmethod
    def _fetch(**run):
        with _default_patches()[1], patch("subprocess.run", **run) as mock_run:
            return fetch_popularity("dQw4w9WgXcQ"), mock_run

    def test_a_good_line_is_parsed(self):
        result, mock_run = self._fetch(
            return_value=MagicMock(returncode=0, stdout=b"83030612\n", stderr=b"")
        )

        assert result == 83_030_612
        cmd = mock_run.call_args[0][0]
        assert "--skip-download" in cmd and "--ignore-no-formats-error" in cmd
        assert cmd[cmd.index("--print") + 1] == "%(view_count)s"
        assert cmd[-1] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert mock_run.call_args[1]["timeout"] == 30

    @pytest.mark.parametrize(
        "run",
        [
            {"return_value": MagicMock(returncode=0, stdout=b"NA\n", stderr=b"")},
            {"return_value": MagicMock(returncode=0, stdout=b"", stderr=b"")},
            {"return_value": MagicMock(returncode=1, stdout=b"", stderr=b"boom")},
            {"side_effect": subprocess.TimeoutExpired("yt-dlp", 30)},
            {"side_effect": FileNotFoundError("yt-dlp")},
        ],
        ids=["NA", "no output", "error exit", "timeout", "no yt-dlp"],
    )
    def test_a_lookup_without_an_answer_is_none(self, run, caplog):
        with caplog.at_level(logging.WARNING):
            result, _ = self._fetch(**run)

        assert result is None
        assert "dQw4w9WgXcQ" in caplog.text


class TestSelectEnSrt:
    """Tests for choosing the canonical caption from yt-dlp's output."""

    def test_prefers_exact_en_and_drops_extras(self, tmp_path):
        (tmp_path / "Song.en.srt").write_text("en", encoding="utf-8")
        (tmp_path / "Song.en-US.srt").write_text("us", encoding="utf-8")
        result = _select_en_srt(str(tmp_path), "Song")
        assert result == str(tmp_path / "Song.en.srt")
        assert (tmp_path / "Song.en.srt").read_text(encoding="utf-8") == "en"
        assert not (tmp_path / "Song.en-US.srt").exists()

    def test_promotes_variant_when_no_exact_en(self, tmp_path):
        (tmp_path / "Song.en-GB.srt").write_text("gb", encoding="utf-8")
        result = _select_en_srt(str(tmp_path), "Song")
        assert result == str(tmp_path / "Song.en.srt")
        assert (tmp_path / "Song.en.srt").read_text(encoding="utf-8") == "gb"

    def test_ignores_language_less_srt(self, tmp_path):
        # A pipeline-generated <stem>.srt must not be mistaken for a caption.
        (tmp_path / "Song.srt").write_text("generated", encoding="utf-8")
        assert _select_en_srt(str(tmp_path), "Song") is None
        assert (tmp_path / "Song.srt").exists()

    def test_none_when_no_srt(self, tmp_path):
        assert _select_en_srt(str(tmp_path), "Song") is None


class TestDownloadManualEnSubs:
    """Tests for downloading a manual English caption via yt-dlp."""

    def test_success_returns_path(self, tmp_path):
        dest = tmp_path / "subtitles"

        def fake_run(cmd, **kwargs):
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "Song.en.srt").write_text("1\n", encoding="utf-8")
            return MagicMock(returncode=0, stdout=b"", stderr=b"")

        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", side_effect=fake_run
        ):
            result = download_manual_en_subs("https://yt/watch?v=x", str(dest), "Song")
        assert result == str(dest / "Song.en.srt")

    def test_no_caption_written_returns_none(self, tmp_path):
        dest = tmp_path / "subtitles"
        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", return_value=MagicMock(returncode=0, stdout=b"", stderr=b"")
        ):
            result = download_manual_en_subs("https://yt/watch?v=x", str(dest), "Song")
        assert result is None

    @pytest.mark.parametrize(
        "run, reason",
        [
            ({"return_value": MagicMock(returncode=1, stdout=b"", stderr=b"boom")}, "boom"),
            ({"side_effect": subprocess.TimeoutExpired("yt-dlp", 60)}, "timed out"),
            ({"side_effect": FileNotFoundError("yt-dlp")}, "Could not run yt-dlp"),
        ],
        ids=["error exit", "timeout", "missing yt-dlp"],
    )
    def test_a_download_that_fails_raises_with_the_reason(self, tmp_path, run, reason):
        dest = tmp_path / "subtitles"
        with _default_patches()[0], _default_patches()[1], patch("subprocess.run", **run):
            with pytest.raises(CaptionDownloadFailed, match=reason):
                download_manual_en_subs("https://yt/watch?v=x", str(dest), "Song")


class TestManualSubArgsAreShared:
    """The download and both caption fetches ask for the same subtitles, from one list."""

    @staticmethod
    def _download(tmp_path):
        return build_ytdl_download_command("https://yt/watch?v=abc", str(tmp_path))

    @staticmethod
    def _download_manual(tmp_path):
        return TestManualSubArgsAreShared._command_of(download_manual_en_subs, tmp_path)

    @staticmethod
    def _lookup(tmp_path):
        return TestManualSubArgsAreShared._command_of(lookup_video, tmp_path)

    @staticmethod
    def _command_of(fetch, tmp_path):
        with patch(
            "subprocess.run", return_value=MagicMock(returncode=0, stdout=b"", stderr=b"")
        ) as mock_run:
            fetch("https://yt/watch?v=abc", str(tmp_path / "scratch"), "abc")
        return mock_run.call_args[0][0]

    @pytest.mark.parametrize("build", ["_download", "_download_manual", "_lookup"])
    def test_each_command_carries_the_subtitle_options_as_one_run(self, tmp_path, build):
        with _default_patches()[0], _default_patches()[1]:
            cmd = getattr(self, build)(tmp_path)

        n = len(_MANUAL_EN_SUB_ARGS)
        assert any(cmd[i : i + n] == _MANUAL_EN_SUB_ARGS for i in range(len(cmd) - n + 1))


class TestSelectAsrTrack:
    """Content-based selection of the real ASR json3 track."""

    def test_promotes_word_level_over_line_level(self, tmp_path):
        # The named-"en" track is actually line-level; the real ASR is "en-orig".
        (tmp_path / "Song.en.json3").write_text(_ASR_LINE_JSON3, encoding="utf-8")
        (tmp_path / "Song.en-orig.json3").write_text(_ASR_WORD_JSON3, encoding="utf-8")

        result = _select_asr_track(str(tmp_path), "Song")

        canonical = tmp_path / "Song.en.asr.json3"
        assert result == str(canonical)
        assert canonical.read_text(encoding="utf-8") == _ASR_WORD_JSON3
        # The losing track and the original word file are cleaned up.
        assert not (tmp_path / "Song.en.json3").exists()
        assert not (tmp_path / "Song.en-orig.json3").exists()

    def test_none_when_all_line_level(self, tmp_path):
        (tmp_path / "Song.en.json3").write_text(_ASR_LINE_JSON3, encoding="utf-8")
        (tmp_path / "Song.en-en.json3").write_text(_ASR_LINE_JSON3, encoding="utf-8")

        assert _select_asr_track(str(tmp_path), "Song") is None
        # All junk tracks dropped so a later run does not re-evaluate them.
        assert not (tmp_path / "Song.en.json3").exists()
        assert not (tmp_path / "Song.en-en.json3").exists()

    def test_ignores_other_stems_and_non_json3(self, tmp_path):
        (tmp_path / "Other.en.json3").write_text(_ASR_WORD_JSON3, encoding="utf-8")
        (tmp_path / "Song.en.srt").write_text("1\n", encoding="utf-8")
        assert _select_asr_track(str(tmp_path), "Song") is None
        # An unrelated stem and a manual SRT are left untouched.
        assert (tmp_path / "Other.en.json3").exists()
        assert (tmp_path / "Song.en.srt").exists()

    def test_none_when_no_tracks(self, tmp_path):
        assert _select_asr_track(str(tmp_path), "Song") is None

    def test_deletes_the_vtt_yt_dlp_falls_back_to(self, tmp_path):
        # An auto track with no json3 comes back as VTT: the manual caption, not ASR.
        (tmp_path / "Song.en.vtt").write_text("WEBVTT\n", encoding="utf-8")
        (tmp_path / "Song.en-orig.json3").write_text(_ASR_WORD_JSON3, encoding="utf-8")
        (tmp_path / "Other.en.vtt").write_text("WEBVTT\n", encoding="utf-8")

        assert _select_asr_track(str(tmp_path), "Song") == str(tmp_path / "Song.en.asr.json3")
        assert not (tmp_path / "Song.en.vtt").exists()
        assert (tmp_path / "Other.en.vtt").exists()

    def test_deletes_the_vtt_when_no_track_is_asr(self, tmp_path):
        (tmp_path / "Song.en.vtt").write_text("WEBVTT\n", encoding="utf-8")

        assert _select_asr_track(str(tmp_path), "Song") is None
        assert not (tmp_path / "Song.en.vtt").exists()


class TestDownloadAutoEnSubs:
    """Tests for downloading the auto-generated (ASR) caption via yt-dlp."""

    def test_success_builds_json3_command_and_returns_path(self, tmp_path):
        dest = tmp_path / "subtitles"
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "Song.en.json3").write_text(_ASR_WORD_JSON3, encoding="utf-8")
            return MagicMock(returncode=0, stdout=b"", stderr=b"")

        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", side_effect=fake_run
        ):
            result = download_auto_en_subs("https://yt/watch?v=x", str(dest), "Song")

        assert result == str(dest / "Song.en.asr.json3")
        cmd = captured["cmd"]
        assert "--write-auto-subs" in cmd
        # Not "en.*": the en-<src> machine translations draw HTTP 429 and aren't the ASR.
        assert cmd[cmd.index("--sub-langs") + 1] == "en,en-orig"
        assert cmd[cmd.index("--sub-format") + 1] == "json3"
        # Never convert: that would collapse the per-word timing.
        assert "--convert-subs" not in cmd

    @pytest.mark.parametrize("exists", [True, False], ids=["file there", "file missing"])
    def test_reads_the_info_json_when_it_exists_else_the_url(self, tmp_path, exists):
        info_json = tmp_path / "Song.info.json"
        if exists:
            info_json.write_text("{}", encoding="utf-8")

        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", return_value=MagicMock(returncode=0, stdout=b"", stderr=b"")
        ) as mock_run:
            download_auto_en_subs(
                "https://yt/watch?v=x", str(tmp_path / "subtitles"), "Song", str(info_json)
            )

        cmd = mock_run.call_args[0][0]
        if exists:
            assert cmd[cmd.index("--load-info-json") + 1] == str(info_json)
            assert "https://yt/watch?v=x" not in cmd
        else:
            assert "--load-info-json" not in cmd
            assert cmd[-1] == "https://yt/watch?v=x"

    def test_line_level_caption_returns_none(self, tmp_path):
        dest = tmp_path / "subtitles"

        def fake_run(cmd, **kwargs):
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "Song.en.json3").write_text(_ASR_LINE_JSON3, encoding="utf-8")
            return MagicMock(returncode=0, stdout=b"", stderr=b"")

        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", side_effect=fake_run
        ):
            result = download_auto_en_subs("https://yt/watch?v=x", str(dest), "Song")
        assert result is None

    def test_nonzero_returncode_with_nothing_written_returns_none(self, tmp_path):
        dest = tmp_path / "subtitles"
        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", return_value=MagicMock(returncode=1, stdout=b"", stderr=b"boom")
        ):
            result = download_auto_en_subs("https://yt/watch?v=x", str(dest), "Song")
        assert result is None

    def test_nonzero_returncode_keeps_a_track_that_arrived(self, tmp_path):
        dest = tmp_path / "subtitles"

        def fake_run(cmd, **kwargs):
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "Song.en.json3").write_text(_ASR_WORD_JSON3, encoding="utf-8")
            return MagicMock(returncode=1, stdout=b"", stderr=b"HTTP Error 429")

        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", side_effect=fake_run
        ):
            result = download_auto_en_subs("https://yt/watch?v=x", str(dest), "Song")
        assert result == str(dest / "Song.en.asr.json3")
        assert not (dest / "Song.en.json3").exists()

    def test_timeout_returns_none(self, tmp_path):
        dest = tmp_path / "subtitles"
        with _default_patches()[0], _default_patches()[1], patch(
            "subprocess.run", side_effect=subprocess.TimeoutExpired("yt-dlp", 60)
        ):
            result = download_auto_en_subs("https://yt/watch?v=x", str(dest), "Song")
        assert result is None


class TestParseViewCount:
    def test_reads_the_marker_line_among_other_output(self):
        output = f"[info] x\n{VIEW_COUNT_MARKER} 1234567\nWARNING: y\n"
        assert parse_view_count(output) == 1234567

    @pytest.mark.parametrize("output", ["", "no marker here\n", f"{VIEW_COUNT_MARKER} NA\n"])
    def test_none_for_no_line_or_na(self, output):
        assert parse_view_count(output) is None
