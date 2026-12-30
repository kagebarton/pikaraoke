"""Unit tests for batch_song_renamer route-level logic."""

import json
import os
import re
from contextlib import contextmanager
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

import pikaraoke
from pikaraoke.lib.song_list import SongList
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.routes.admin import admin_bp
from pikaraoke.routes.batch_song_renamer import (
    RESULTS_PER_PAGE,
    _names_match,
    batch_song_renamer_bp,
)

SONG = "/songs/Artist - Song---abc123def45.mp4"

# Endpoints base.html and the renamer page resolve that these blueprints don't provide.
_STUB_ENDPOINTS = (
    "home.home",
    "queue.queue",
    "search.search",
    "files.browse",
    "info.info",
    "processing.processing",
    "song_info.song_info",
)


@pytest.fixture
def client():
    pkg_dir = os.path.dirname(pikaraoke.__file__)
    app = Flask(
        __name__,
        template_folder=os.path.join(pkg_dir, "templates"),
        static_folder=os.path.join(pkg_dir, "static"),
    )
    app.config["ADMIN_PASSWORD"] = None  # admin_bp's context processor reads it
    app.config["SITE_NAME"] = "PiKaraoke"
    app.register_blueprint(batch_song_renamer_bp)
    app.register_blueprint(admin_bp)
    for endpoint in _STUB_ENDPOINTS:
        app.add_url_rule(f"/__stub/{endpoint}", endpoint=endpoint, view_func=lambda: "")
    Babel(app)
    return app.test_client()


class TestNamesMatch:
    """Tests for the _names_match comparison function."""

    def test_identical_names_match(self):
        assert _names_match("Artist - Song", "Artist - Song") is True

    def test_case_insensitive(self):
        assert _names_match("artist - song", "Artist - Song") is True

    def test_dash_variants_match(self):
        assert _names_match("Artist \u2013 Song", "Artist - Song") is True

    def test_whitespace_normalized(self):
        assert _names_match("Artist  -  Song", "Artist - Song") is True

    def test_accent_insensitive(self):
        assert _names_match("C\u00e9line Dion - Song", "Celine Dion - Song") is True

    def test_none_correct_name(self):
        assert _names_match("Artist - Song", None) is False

    def test_different_names(self):
        assert _names_match("Artist - Song A", "Artist - Song B") is False

    def test_empty_strings(self):
        assert _names_match("", "") is True


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=False)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_guest_cannot_rename_a_song(mock_get, _admin, client):
    k = MagicMock()
    k.queue_manager.is_song_in_queue.return_value = False
    mock_get.return_value = k

    resp = client.post(
        "/batch-song-renamer/rename-song", data={"old_name": SONG, "new_name": "Stolen Name"}
    )

    assert resp.get_json()["success"] is False
    k.song_manager.rename.assert_not_called()


def _admin_karaoke():
    k = MagicMock()
    k.queue_manager.is_song_in_queue.return_value = False
    k.playback_controller.now_playing_filename = None
    k.song_manager.filename_from_path = SongManager.filename_from_path
    k.library_tools.is_busy.return_value = False
    k.library_tools.pick_blocks_rename.return_value = False
    return k


def _rename(client, new_name):
    return client.post(
        "/batch-song-renamer/rename-song", data={"old_name": SONG, "new_name": new_name}
    ).get_json()


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_rename_returns_the_path_the_manager_made(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.return_value = "/songs/Musicals/Better---abc123def45.mp4"

    result = _rename(client, "Better---abc123def45")

    k.song_manager.rename.assert_called_once_with(SONG, "Better---abc123def45")
    assert result == {
        "success": True,
        "new_file_name": "/songs/Musicals/Better---abc123def45.mp4",
        "name": "Better",
        "info_url": "/__stub/song_info.song_info?song=/songs/Musicals/Better---abc123def45.mp4",
    }


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_the_info_url_survives_a_name_with_url_characters(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    new_path = "/songs/Rock & Roll #1 100% Caf\u00e9---abc123def45.mp4"
    k.song_manager.rename.return_value = new_path

    result = _rename(client, "Rock & Roll #1 100% Caf\u00e9")

    query = parse_qs(urlsplit(result["info_url"]).query)
    assert query["song"] == [new_path]


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_rename_keeps_the_songs_youtube_id(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.return_value = "/songs/Better---abc123def45.mp4"

    _rename(client, "Better")

    k.song_manager.rename.assert_called_once_with(SONG, "Better---abc123def45")


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_rename_keeps_a_bilibili_id_and_its_part(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    song = "/songs/Artist - Song---BV1Jj411c7zG_p2.mp4"
    k.song_manager.rename.return_value = "/songs/Better---BV1Jj411c7zG_p2.mp4"

    client.post("/batch-song-renamer/rename-song", data={"old_name": song, "new_name": "Better"})

    k.song_manager.rename.assert_called_once_with(song, "Better---BV1Jj411c7zG_p2")


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_rename_keeps_a_bracketed_youtube_id(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    song = "/songs/Artist - Song [abc123def45].mp4"
    k.song_manager.rename.return_value = "/songs/Better [abc123def45].mp4"

    client.post("/batch-song-renamer/rename-song", data={"old_name": song, "new_name": "Better"})

    k.song_manager.rename.assert_called_once_with(song, "Better [abc123def45]")


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_case_only_rename_of_an_id_file_goes_through_the_temp_name(mock_get, _admin, client):
    """The suggestion has no ID, so the case-only check needs the ID added first."""
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.side_effect = ["/songs/tmp.mp4", "/songs/artist - song---abc123def45.mp4"]

    _rename(client, "artist - song")

    (_, first), (_, second) = (c.args for c in k.song_manager.rename.call_args_list)
    assert first.startswith("artist - song---abc123def45_temp_")
    assert second == "artist - song---abc123def45"


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_rename_of_a_file_without_an_id_is_unchanged(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    song = "/songs/Artist - Song.mp4"
    k.song_manager.rename.return_value = "/songs/Better.mp4"

    client.post("/batch-song-renamer/rename-song", data={"old_name": song, "new_name": "Better"})

    k.song_manager.rename.assert_called_once_with(song, "Better")


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_case_only_rename_goes_through_a_temp_name_the_manager_chose(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.side_effect = ["/songs/Sub/tmp.mp4", "/songs/Sub/artist - song.mp4"]

    result = _rename(client, "artist - song---abc123def45")

    (_, first), (second_old, second_new) = (c.args for c in k.song_manager.rename.call_args_list)
    assert first.startswith("artist - song---abc123def45_temp_")
    assert (second_old, second_new) == ("/songs/Sub/tmp.mp4", "artist - song---abc123def45")
    assert result["new_file_name"] == "/songs/Sub/artist - song.mp4"


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_case_only_rename_onto_a_taken_name_puts_the_song_back(mock_get, _admin, client):
    """On a case-sensitive disk the other-case name can belong to another song."""
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.side_effect = ["/songs/tmp.mp4", FileExistsError("taken"), SONG]

    result = _rename(client, "artist - song---abc123def45")

    assert k.song_manager.rename.call_args_list[-1].args == (
        "/songs/tmp.mp4",
        "Artist - Song---abc123def45",
    )
    assert result["success"] is False
    assert "Filename already exists" in result["message"]


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_rename_onto_a_taken_name_says_it_exists(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.side_effect = FileExistsError("taken")

    result = _rename(client, "Taken")

    assert result["success"] is False
    assert "Filename already exists" in result["message"]
    k.library_tools.song_renamed.assert_not_called()


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_rename_moves_the_songs_pick_listing_to_the_new_path(mock_get, _admin, client):
    """A processed song listed for its language can be renamed; its listing follows it."""
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.return_value = "/songs/Musicals/Better---abc123def45.mp4"

    _rename(client, "Better---abc123def45")

    k.library_tools.song_renamed.assert_called_once_with(
        SONG, "/songs/Musicals/Better---abc123def45.mp4"
    )
    k.pipeline_tracker.song_renamed.assert_called_once_with(
        SONG, "/songs/Musicals/Better---abc123def45.mp4"
    )


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_keeping_the_current_name_is_accepted_without_a_rename(mock_get, _admin, client):
    """A box typed back to the song's own name is an accept, so Accept all doesn't stop there."""
    mock_get.return_value = k = _admin_karaoke()

    result = _rename(client, "Artist - Song")

    k.song_manager.rename.assert_not_called()
    assert (result["success"], result["new_file_name"], result["name"]) == (
        True,
        SONG,
        "Artist - Song",
    )


@pytest.mark.parametrize("blank", ["", "   "])
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_rename_to_a_blank_name_says_it_is_empty(mock_get, _admin, client, blank):
    """The manager gets the blank name without the ID, so it refuses rather than
    naming the file after its ID."""
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.side_effect = ValueError("blank")

    result = _rename(client, blank)

    assert result["success"] is False
    assert result["message"].startswith("The new name can't be empty")
    k.song_manager.rename.assert_called_once_with(SONG, "")


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_failed_rename_is_reported_not_raised(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.side_effect = PermissionError("locked")

    result = _rename(client, "Better")

    assert result["success"] is False
    assert "locked" in result["message"]


@contextmanager
def _refused_hold(_song):
    yield False


@pytest.mark.parametrize("reason", ["is_busy", "pick_blocks_rename", "held"])
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_rename_refuses_a_song_still_processing(mock_get, _admin, client, reason):
    mock_get.return_value = k = _admin_karaoke()
    if reason in ("held", "is_busy"):  # the real hold refuses a song a job has
        k.processing_manager.hold = _refused_hold
    if reason != "held":  # "held" alone: the loudness sweep has the song's files
        getattr(k.library_tools, reason).return_value = True

    result = _rename(client, "Better")

    assert result["success"] is False
    assert SONG in result["message"]
    k.song_manager.rename.assert_not_called()


@pytest.mark.parametrize("reason", ["playing", "queued"])
@patch("pikaraoke.routes.batch_song_renamer._", new=lambda text: text)
@patch("pikaraoke.routes.files._", new=lambda text: text)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_rename_refuses_a_song_that_is_playing_or_queued(mock_get, _admin, client, reason):
    mock_get.return_value = k = _admin_karaoke()
    if reason == "playing":
        k.playback_controller.now_playing_filename = SONG
    else:
        k.queue_manager.is_song_in_queue.return_value = True

    result = _rename(client, "Better")

    assert result["success"] is False
    assert result["message"].endswith(": " + SONG)
    assert ("playing now" in result["message"], "in the queue" in result["message"]) == (
        reason == "playing",
        reason == "queued",
    )
    k.song_manager.rename.assert_not_called()


def _library(tmp_path, *stems, bundles=None):
    """Song files named ``stems`` under ``tmp_path``; ``bundles`` maps a stem to its bundle."""
    songs = [str(tmp_path / f"{stem}.mp4") for stem in stems]
    (tmp_path / "alignment_debug").mkdir()
    for stem, bundle in (bundles or {}).items():
        (tmp_path / "alignment_debug" / f"{stem}.json").write_text(json.dumps(bundle), "utf-8")
    return songs


VIEWS = {"to-rename": "get-songs-to-rename", "all": "get-all-songs"}


def _song_list(paths):
    songs = SongList()
    songs.update(paths)
    return songs


def _load(client, k, songs, view="to-rename", after=None):
    """One load of a view: the JSON the page's script reads."""
    k.song_manager.songs = songs if isinstance(songs, SongList) else _song_list(songs)
    with patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance", return_value=k):
        query = {} if after is None else {"after": after}
        return client.get(f"/batch-song-renamer/{VIEWS[view]}", query_string=query).get_json()


def _songs_to_rename(client, k, songs):
    return _load(client, k, songs)


def _rows(html):
    """Each row of a load as (class list, attributes, inner html)."""
    return [
        (cls.split(), dict(re.findall(r'data-([\w-]+)="([^"]*)"', attrs)), inner)
        for cls, attrs, inner in re.findall(
            r'<div class="(sr-row rn-row[^"]*)"([^>]*)>(.*?)\n</div>', html, flags=re.S
        )
    ]


def _flagged_library(tmp_path, count):
    """``count`` songs, every one flagged: its name carries a tag the suggestion drops."""
    return _library(
        tmp_path,
        *(f"Artist - Song {i:03d} (Official Music Video)---{i:011d}" for i in range(count)),
    )


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_name_that_differs_from_the_suggestion_is_flagged_and_a_match_is_not(
    _admin, client, tmp_path
):
    songs = _library(
        tmp_path,
        "Artist - Song (Official Music Video)---abc123def45",
        "Artist - Other---bcd234efg56",
    )

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    [(classes, attrs, inner)] = _rows(html)
    assert attrs["suggestion"] == "Artist - Song"
    assert '<span class="rn-old">Artist - Song (Official Music Video)</span>' in inner
    assert 'value="Artist - Song"' in inner
    assert "Artist - Other" not in html


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_differing_row_has_a_name_box_and_a_check_button(_admin, client, tmp_path):
    songs = _library(tmp_path, "Artist - Song (Official Music Video)---abc123def45")

    [(classes, attrs, inner)] = _rows(_songs_to_rename(client, _admin_karaoke(), songs)["html"])

    assert classes == ["sr-row", "rn-row"]
    assert attrs["file"] == songs[0]
    assert re.search(r'<input class="input rn-name"[^>]*value="Artist - Song"', inner)
    assert 'placeholder="Type a new name"' in inner
    assert 'aria-label="New name for Artist - Song (Official Music Video)"' in inner
    button = re.search(r'<button[^>]*class="button sr-btn rn-accept"[^>]*>', inner).group(0)
    assert 'aria-label="Accept new name"' in button and "disabled" not in button
    assert 'class="icon icon-ok"' in inner


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_name_that_already_matches_shows_just_its_name_in_the_all_songs_view(
    _admin, client, tmp_path
):
    songs = _library(tmp_path, "Artist - Other---bcd234efg56")

    [(classes, _attrs, inner)] = _rows(_load(client, _admin_karaoke(), songs, "all")["html"])

    assert classes == ["sr-row", "rn-row", "is-done"]
    assert inner.strip() == '<span class="rn-final">Artist - Other</span>'


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_song_with_no_suggestion_gets_an_empty_box_and_a_disabled_check(_admin, client, tmp_path):
    songs = _library(tmp_path, "Official Music Video---abc123def45")

    [(classes, attrs, inner)] = _rows(_songs_to_rename(client, _admin_karaoke(), songs)["html"])

    assert "is-none" in classes and attrs["suggestion"] == ""
    assert 'value=""' in inner and "N/A" not in inner
    assert re.search(r'<button[^>]*class="button sr-btn rn-accept"[^>]* disabled', inner)
    assert "No suggestion: type a name to rename it" in inner


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_row_has_no_number_column(_admin, client, tmp_path):
    songs = _library(tmp_path, "Artist - Song (Official Music Video)---abc123def45")

    for view in VIEWS:
        html = _load(client, _admin_karaoke(), songs, view)["html"]
        assert "col-num" not in html and "<tr" not in html and "<table" not in html


@pytest.mark.parametrize("view", list(VIEWS))
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_load_is_at_most_100_rows_and_says_where_the_next_starts(_admin, view, client, tmp_path):
    songs = _flagged_library(tmp_path, 250)
    library = _song_list(songs)
    k = _admin_karaoke()

    first = _load(client, k, songs, view)
    second = _load(client, k, songs, view, first["after"])
    third = _load(client, k, songs, view, second["after"])

    assert RESULTS_PER_PAGE == 100
    assert [len(_rows(page["html"])) for page in (first, second, third)] == [100, 100, 50]
    assert [page["after"] for page in (first, second, third)] == [
        library.sort_key(songs[i]) for i in (99, 199, 249)
    ]
    assert [page["done"] for page in (first, second, third)] == [False, False, True]
    assert _rows(first["html"])[0][1]["file"] == songs[0]
    assert _rows(third["html"])[0][1]["file"] == songs[200]


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_to_rename_scans_past_matching_songs_and_stops_at_100_flagged(_admin, client, tmp_path):
    in_style = [f"Artist - Fine {i}---{i:011d}" for i in range(120)]
    flagged = [f"Artist - Song {i} (Official Music Video)---{i + 500:011d}" for i in range(130)]
    songs = _library(tmp_path, *in_style, *flagged)
    k = _admin_karaoke()

    first = _load(client, k, songs)
    second = _load(client, k, songs, after=first["after"])

    assert len(_rows(first["html"])) == 100
    # 120 in style skipped, then 100 flagged: the next load starts after the last flagged one
    assert first["after"] == SongList().sort_key(_rows(first["html"])[-1][1]["file"])
    assert first["done"] is False
    assert [len(_rows(second["html"])), second["done"]] == [30, True]


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_to_rename_with_nothing_flagged_is_empty_and_done(_admin, client, tmp_path):
    songs = _library(tmp_path, "Artist - Other---bcd234efg56")

    page = _songs_to_rename(client, _admin_karaoke(), songs)

    assert _rows(page["html"]) == [] and page["done"] is True
    assert page["after"] == SongList().sort_key(songs[0])


@pytest.mark.parametrize("view", list(VIEWS))
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_rename_between_loads_never_makes_the_next_load_skip_a_song(
    _admin, view, client, tmp_path
):
    """Renames re-sort the library: a song shown early renamed to sort late must not push an
    unseen song back past where the next load starts."""
    paths = _flagged_library(tmp_path, 150)
    library = _song_list(paths)
    k = _admin_karaoke()
    first = _load(client, k, library, view)
    shown = [attrs["file"] for _, attrs, _ in _rows(first["html"])]

    library.remove(shown[0])  # "Artist - Song 000 ..." becomes "Zed - Song 000 ..."
    library.add(str(tmp_path / "Zed - Song 000---00000000000.mp4"))
    second = _load(client, k, library, view, first["after"])

    unseen = {attrs["file"] for _, attrs, _ in _rows(second["html"])}
    assert set(paths[100:]) <= unseen


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_start_past_every_song_is_an_empty_last_load(_admin, client, tmp_path):
    songs = _library(tmp_path, "Artist - Other---bcd234efg56")

    page = _load(client, _admin_karaoke(), songs, "all", after="zzz")

    assert _rows(page["html"]) == [] and page["done"] is True and page["after"] == "zzz"


@pytest.mark.parametrize("show_all", [False, True])
@patch("pikaraoke.routes.admin.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_the_page_links_back_to_the_files_pill_and_no_longer_talks_about_going_online(
    _admin, _admin2, show_all, client
):
    url = "/batch-song-renamer" + ("?show_all_songs=true" if show_all else "")

    body = client.get(url).get_data(as_text=True)

    assert re.search(
        r'<a class="page-back no-spa" href="/__stub/processing.processing#tools-files">'
        r"&lsaquo; Library tools</a>\s*<h1>Rename songs</h1>",
        body,
    )
    assert "Batch Song Renamer" not in body
    assert "online" not in body and "internet connection" not in body
    assert "pagination" not in body and "Showing all songs" not in body
    assert "alert(" not in body and "fecth" not in body


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_the_page_pins_a_to_rename_all_songs_toggle_and_a_load_more_button_per_view(
    _admin, _admin2, client
):
    to_rename = client.get("/batch-song-renamer").get_data(as_text=True)
    everything = client.get("/batch-song-renamer?show_all_songs=true").get_data(as_text=True)

    for body, current in ((to_rename, "To rename"), (everything, "All songs")):
        pin = body[body.index('<div class="pin-top"') : body.index('<div id="rn-rows">')]
        assert 'class="sr-toggle"' in pin
        assert re.findall(r'<a href="[^"]*"( aria-current="true")?>([^<]*)</a>', pin) == [
            (' aria-current="true"' if current == "To rename" else "", "To rename"),
            (' aria-current="true"' if current == "All songs" else "", "All songs"),
        ]
    assert "Look for more to rename" in to_rename and "Load the next 100" not in to_rename
    assert "Load the next 100" in everything and "Look for more to rename" not in everything
    assert '"/batch-song-renamer/get-songs-to-rename"' in to_rename
    assert '"/batch-song-renamer/get-all-songs"' in everything


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_the_script_flips_a_rows_state_with_its_box_and_shows_errors_as_notices(
    _admin, _admin2, client
):
    body = client.get("/batch-song-renamer").get_data(as_text=True)

    assert "$row.toggleClass('is-none', value === '');" in body
    assert "value !== $row.attr('data-suggestion')" in body
    assert "$row.find('.rn-accept').prop('disabled', value === '');" in body
    assert "showNotification(answer.message, answer.categoryClass || 'is-danger')" in body
    assert "$('<span class=\"rn-final\">').text(answer.name)" in body  # the row shows the new name


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_the_library_hints_give_a_film_song_its_year(_admin, client, tmp_path):
    songs = _library(
        tmp_path,
        "Frozen (2013) - Let It Go---abc123def45",
        "Frozen - Do You Want to Build a Snowman---bcd234efg56",
    )

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    assert 'data-suggestion="Frozen (2013) - Do You Want to Build a Snowman"' in html


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_song_with_a_bundle_genius_pick_gets_its_artist(_admin, client, tmp_path):
    stem = "Song Title---abc123def45"
    songs = _library(
        tmp_path,
        stem,
        bundles={stem: {"lyrics": {"genius": {"artist": "Some Band", "title": "Song Title"}}}},
    )

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    assert 'data-suggestion="Some Band - Song Title"' in html


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_bundle_without_a_genius_pick_leaves_a_bare_title_alone(_admin, client, tmp_path):
    stem = "Song Title---abc123def45"
    songs = _library(tmp_path, stem, bundles={stem: {"lyrics": {"lines": ["la"]}}})

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    assert _rows(html) == []


@pytest.mark.parametrize(
    "content",
    [b"[1, 2]", b'{"lyrics": "x"}', b'{"lyrics": {"genius": "x"}}', b"{not json", b'{"a": "\xe9"}'],
    ids=["list", "lyrics-string", "genius-string", "bad-json", "not-utf8"],
)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_an_odd_bundle_leaves_the_page_working(_admin, client, tmp_path, content):
    stem = "Song Title---abc123def45"
    songs = _library(tmp_path, stem)
    (tmp_path / "alignment_debug" / f"{stem}.json").write_bytes(content)

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    assert _rows(html) == []


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_accepting_a_suggestion_renames_through_the_id_keeping_path(
    mock_get, _admin, client, tmp_path
):
    mock_get.return_value = k = _admin_karaoke()
    songs = _library(tmp_path, "Artist - Song (Official Music Video)---abc123def45")
    k.song_manager.songs = _song_list(songs)
    k.song_manager.rename.return_value = str(tmp_path / "Artist - Song---abc123def45.mp4")

    page = client.get("/batch-song-renamer/get-songs-to-rename").get_json()
    suggestion = page["html"].split('data-suggestion="')[1].split('"')[0]
    client.post(
        "/batch-song-renamer/rename-song", data={"old_name": songs[0], "new_name": suggestion}
    )

    k.song_manager.rename.assert_called_once_with(songs[0], "Artist - Song---abc123def45")


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_the_pinned_bar_holds_accept_all_that_turns_into_its_question_in_place(
    _admin, _admin2, client
):
    body = client.get("/batch-song-renamer").get_data(as_text=True)

    pin = body[body.index('<div class="pin-top"') : body.index('<div id="rn-rows">')]
    assert pin.index('class="sr-toggle"') < pin.index('id="rn-all-ask"')
    assert re.search(r'<button[^>]*id="rn-all-ask"[^>]* disabled>Nothing left to accept<', pin)
    confirm = pin[pin.index('id="rn-all-confirm"') :]
    assert 'class="rn-confirm is-hidden"' in pin
    assert re.search(r'id="rn-all-yes" class="button is-primary"></button>', confirm)
    assert re.search(r'id="rn-all-no" class="button is-outline">Cancel<', confirm)
    for text in (
        "Accept all {n} shown",
        "Rename {n} songs to the names in their boxes?",
        "Songs with an empty box are skipped.",
        "Rename {n}",
    ):
        assert text in body


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_accept_all_counts_only_rows_with_a_name_in_their_box_and_skips_the_blank_ones(
    _admin, _admin2, client
):
    script = client.get("/batch-song-renamer").get_data(as_text=True)

    # rows with a box, of which the ready ones have a non-blank value; the rest are skipped
    assert "return $('#rn-rows .rn-row').has('.rn-name');" in script
    assert "$.trim($(this).find('.rn-name').val()) !== ''" in script
    assert "var skipped = rowsWithBox().length - n;" in script
    assert "(skipped ? ' ' + T.confirmSkipped : '')" in script
    # recounted on every input, accept and load; disabled at zero or while the chain runs
    for caller in ("function refreshRow(", "function loadMore(", "function renameRow("):
        part = script[script.index(caller) :]
        assert "recount();" in part[: part.index("\n}\n")]
    assert "$('#rn-all-ask').prop('disabled', n === 0 || state.running || state.loading)" in script
    # a load in flight holds Accept all off until its rows are in, so none arrives mid-chain
    load = script[script.index("function loadMore(") :]
    load = load[: load.index("\n}\n")]
    assert load.index("state.loading = true;") < load.index("recount();")
    assert load.rindex("state.loading = false;") < load.rindex("recount();")
    assert ".text(n ? fill(T.acceptAll, { n: n }) : T.nothingToAccept)" in script


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_accept_all_renames_one_row_at_a_time_in_page_order_and_stops_at_the_first_failure(
    _admin, _admin2, client
):
    script = client.get("/batch-song-renamer").get_data(as_text=True)
    chain = script[script.index("$(document).on('click', '#rn-all-yes'") :]
    chain = chain[: chain.index("// Rename one song to the name")]

    # the rows are taken in page order, and the next post starts only when the last one answered
    assert "var rows = readyRows().toArray();" in chain
    assert "renameRow($(rows.shift())).then(function (ok) {" in chain
    assert "if (ok) next(); else setRunning(false);" in chain
    assert chain.count("renameRow(") == 1  # a single chain, nothing posts in parallel
    assert "$.each" not in chain and "forEach" not in chain and ".map(" not in chain
    # buttons, boxes and the load button stand still from the click to the end
    assert chain.index("setRunning(true)") < chain.index("renameRow(")
    assert "if (!rows.length) return setRunning(false);" in chain
    running = script[script.index("function setRunning(") : script.index("// One rename at a time")]
    assert "$('.rn-name').prop('readonly', on)" in running
    assert "$('#rn-more').prop('disabled', on)" in running
    assert "if (on) $('.rn-accept').prop('disabled', true);" in running
    # a failed post shows the server's message as a notice, and a success turns the row name-only
    renamed = script[script.index("function renameRow(") : script.index("$(document).on('input'")]
    assert "showNotification(answer.message, answer.categoryClass || 'is-danger')" in renamed
    assert "return false;" in renamed and "return true;" in renamed
    assert "library-pages.js" in script and "var fill = libraryPages.fill;" in script
