"""Unit tests for batch_song_renamer route-level logic."""

import json
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

from pikaraoke.lib.song_manager import SongManager
from pikaraoke.routes.batch_song_renamer import _names_match, batch_song_renamer_bp

SONG = "/songs/Artist - Song---abc123def45.mp4"


@pytest.fixture
def client():
    app = Flask(__name__)
    app.register_blueprint(batch_song_renamer_bp)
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
    k.song_manager.filename_from_path = SongManager.filename_from_path
    k.library_tools.is_busy.return_value = False
    k.library_tools.is_waiting_for_pick.return_value = False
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
    assert result == {"success": True, "new_file_name": "/songs/Musicals/Better---abc123def45.mp4"}


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_a_rename_keeps_the_songs_youtube_id(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.return_value = "/songs/Better---abc123def45.mp4"

    _rename(client, "Better")

    k.song_manager.rename.assert_called_once_with(SONG, "Better---abc123def45")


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


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_rename_to_a_blank_name_says_it_is_empty(mock_get, _admin, client):
    mock_get.return_value = k = _admin_karaoke()
    k.song_manager.rename.side_effect = ValueError("blank")

    result = _rename(client, "")

    assert result["success"] is False
    assert "can't be empty" in result["message"]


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


@pytest.mark.parametrize("reason", ["is_busy", "is_waiting_for_pick", "held"])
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


def _library(tmp_path, *stems, bundles=None):
    """Song files named ``stems`` under ``tmp_path``; ``bundles`` maps a stem to its bundle."""
    songs = [str(tmp_path / f"{stem}.mp4") for stem in stems]
    (tmp_path / "alignment_debug").mkdir()
    for stem, bundle in (bundles or {}).items():
        (tmp_path / "alignment_debug" / f"{stem}.json").write_text(json.dumps(bundle), "utf-8")
    return songs


def _songs_to_rename(client, k, songs):
    k.song_manager.songs = songs
    with patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance", return_value=k):
        return client.get("/batch-song-renamer/get-songs-to-rename?page=0&song_index=0").get_json()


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

    assert 'data-old-name="Artist - Song (Official Music Video)"' in html
    assert 'data-new-name="Artist - Song"' in html
    assert "Artist - Other" not in html


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_the_library_hints_give_a_film_song_its_year(_admin, client, tmp_path):
    songs = _library(
        tmp_path,
        "Frozen (2013) - Let It Go---abc123def45",
        "Frozen - Do You Want to Build a Snowman---bcd234efg56",
    )

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    assert 'data-new-name="Frozen (2013) - Do You Want to Build a Snowman"' in html


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_song_with_a_bundle_genius_pick_gets_its_artist(_admin, client, tmp_path):
    stem = "Song Title---abc123def45"
    songs = _library(
        tmp_path,
        stem,
        bundles={stem: {"lyrics": {"genius": {"artist": "Some Band", "title": "Song Title"}}}},
    )

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    assert 'data-new-name="Some Band - Song Title"' in html


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
def test_a_bundle_without_a_genius_pick_leaves_a_bare_title_alone(_admin, client, tmp_path):
    stem = "Song Title---abc123def45"
    songs = _library(tmp_path, stem, bundles={stem: {"lyrics": {"lines": ["la"]}}})

    html = _songs_to_rename(client, _admin_karaoke(), songs)["html"]

    assert "data-new-name" not in html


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

    assert "data-new-name" not in html


@patch("pikaraoke.routes.batch_song_renamer.is_admin", return_value=True)
@patch("pikaraoke.routes.batch_song_renamer.get_karaoke_instance")
def test_accepting_a_suggestion_renames_through_the_id_keeping_path(
    mock_get, _admin, client, tmp_path
):
    mock_get.return_value = k = _admin_karaoke()
    songs = _library(tmp_path, "Artist - Song (Official Music Video)---abc123def45")
    k.song_manager.songs = songs
    k.song_manager.rename.return_value = str(tmp_path / "Artist - Song---abc123def45.mp4")

    page = client.get("/batch-song-renamer/get-songs-to-rename?page=0&song_index=0").get_json()
    suggestion = page["html"].split('data-new-name="')[1].split('"')[0]
    client.post(
        "/batch-song-renamer/rename-song", data={"old_name": songs[0], "new_name": suggestion}
    )

    k.song_manager.rename.assert_called_once_with(songs[0], "Artist - Song---abc123def45")
