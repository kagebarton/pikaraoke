import bisect
import logging
import os
import re
import time
import unicodedata
from pathlib import Path

import flask_babel
from flask import jsonify, redirect, render_template, request, url_for
from flask_smorest import Blueprint
from marshmallow import Schema, fields

from pikaraoke.lib.current_app import get_karaoke_instance, get_site_name, is_admin
from pikaraoke.lib.library_regen import read_bundle
from pikaraoke.lib.metadata_parser import video_id_suffix
from pikaraoke.lib.song_list import SongList
from pikaraoke.lib.song_manager import sanitize_filename
from pikaraoke.lib.song_naming import GeniusPick, LibraryHints, suggest_name
from pikaraoke.routes.files import song_held_for_change

_ = flask_babel.gettext

batch_song_renamer_bp = Blueprint("batch_song_renamer", __name__)


class SongsQuery(Schema):
    after = fields.String(
        load_default=None,
        metadata={
            "description": "Sort key of the last song already scanned; the load starts after it"
        },
    )


class RenameSongForm(Schema):
    new_name = fields.String(required=True, metadata={"description": "New name for the song file"})
    old_name = fields.String(
        required=True, metadata={"description": "Full path of the song file to rename"}
    )


RESULTS_PER_PAGE = 100


def _normalize_name_for_comparison(name: str) -> str:
    """Normalize for comparison: unify dashes, whitespace, case, and diacritics."""
    if not name:
        return ""
    name = re.sub(r"[-\u2013\u2014\u2212]", "-", name)
    name = re.sub(r"\s+", " ", name.strip())
    return unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode("ascii").lower()


def _names_match(name: str, correct_name: str | None) -> bool:
    """Check if a song name and its corrected version are effectively identical."""
    normalized_name = _normalize_name_for_comparison(name)
    normalized_correct = _normalize_name_for_comparison(correct_name or "")
    return normalized_name == normalized_correct


def _genius_pick(song: str) -> GeniusPick | None:
    """The Genius song the song's alignment bundle recorded, if it recorded one."""
    path = Path(song)
    lyrics = (read_bundle(path.parent, path.stem) or {}).get("lyrics")
    genius = lyrics.get("genius") if isinstance(lyrics, dict) else None
    if not isinstance(genius, dict):
        return None
    artist, title = genius.get("artist"), genius.get("title")
    if isinstance(artist, str) and isinstance(title, str) and artist and title:
        return GeniusPick(artist, title)
    return None


def _library_hints(song_manager) -> LibraryHints:
    """What the library's own names say about films and artists, read once per request."""
    return LibraryHints.from_names(
        song_manager.filename_from_path(song, tidy=False) for song in song_manager.songs
    )


def _row(song_manager, hints: LibraryHints, song: str) -> dict:
    """One page row: the name on disk (ID removed, untidied) and the name it would get.

    Both sides are untidied, so a file whose name carries "(Official Music Video)" is flagged,
    and the suggestion is what the rename would write.
    """
    name = song_manager.filename_from_path(song, tidy=False)
    suggestion = suggest_name(name, hints, lambda: _genius_pick(song))
    correct_name = sanitize_filename(suggestion) if suggestion else None
    return {
        "file": song,
        "name": name,
        "correct_name": correct_name,
        "is_equal": _names_match(name, correct_name),
    }


def _error_response(message: str) -> dict:
    return {"success": False, "message": message, "categoryClass": "is-danger"}


@batch_song_renamer_bp.route("/batch-song-renamer", methods=["GET"])
def browse():
    """Batch song renamer page."""
    if not is_admin():
        return redirect(url_for("files.browse"))

    return render_template(
        "batch-song-renamer.html",
        show_all_songs=request.args.get("show_all_songs") == "true",
        site_title=get_site_name(),
        # MSG: Title of the batch song renamer page.
        title=_("Rename songs"),
    )


def _songs_after(songs: SongList, after: str | None) -> list[str]:
    """The library's songs that sort past ``after``, in library order.

    Loads carry on from a sort key, not a position: a rename re-sorts the library, so a
    position would skip the songs a rename pushed back past it.
    """
    snapshot = list(songs)
    if after is None:
        return snapshot
    return snapshot[bisect.bisect_right(snapshot, after, key=songs.sort_key) :]


def _rows_reply(rows: list[dict], after: str | None, done: bool):
    """The JSON a load answers with: the rows' markup, the sort key the next load starts after,
    and whether anything is left."""
    return jsonify(
        {
            "html": render_template("rename_rows.html", songs=rows),
            "after": after,
            "done": done,
        }
    )


@batch_song_renamer_bp.route("/batch-song-renamer/get-all-songs", methods=["GET"])
@batch_song_renamer_bp.arguments(SongsQuery, location="query")
def get_all_songs(query):
    """The next songs, in library order, each with its suggested rename."""
    if not is_admin():
        return redirect(url_for("files.browse"))

    k = get_karaoke_instance()
    songs = k.song_manager.songs
    hints = _library_hints(k.song_manager)
    remaining = _songs_after(songs, query["after"])
    chunk = remaining[:RESULTS_PER_PAGE]
    rows = [_row(k.song_manager, hints, song) for song in chunk]
    after = songs.sort_key(chunk[-1]) if chunk else query["after"]
    return _rows_reply(rows, after, len(chunk) == len(remaining))


@batch_song_renamer_bp.route("/batch-song-renamer/get-songs-to-rename", methods=["GET"])
@batch_song_renamer_bp.arguments(SongsQuery, location="query")
def get_songs_to_rename(query):
    """The next songs whose name differs from their suggestion, scanning on past ``after``."""
    if not is_admin():
        return redirect(url_for("files.browse"))

    k = get_karaoke_instance()
    songs = k.song_manager.songs
    hints = _library_hints(k.song_manager)
    remaining = _songs_after(songs, query["after"])
    rows: list[dict] = []
    scanned = 0
    while len(rows) < RESULTS_PER_PAGE and scanned < len(remaining):
        row = _row(k.song_manager, hints, remaining[scanned])
        scanned += 1
        if not row["is_equal"]:
            rows.append(row)
    after = songs.sort_key(remaining[scanned - 1]) if scanned else query["after"]
    return _rows_reply(rows, after, scanned == len(remaining))


@batch_song_renamer_bp.route("/batch-song-renamer/rename-song", methods=["POST"])
@batch_song_renamer_bp.arguments(RenameSongForm, location="form")
def rename_song(form):
    """Rename a song file."""
    k = get_karaoke_instance()

    if not is_admin():
        return jsonify(_error_response(_("You don't have permission to edit songs")))

    if "new_name" not in form or "old_name" not in form:
        # MSG: Message shown after trying to edit a song without specifying the filename.
        return jsonify(_error_response(_("Error: No filename parameters were specified!")))

    new_name = form["new_name"].strip()
    old_name = form["old_name"]

    with song_held_for_change(k, old_name) as busy:
        if busy:
            return jsonify(_error_response(busy))
        return _rename(k, old_name, new_name)


def _rename(k, old_name: str, new_name: str):
    """Rename one song, both steps for a change of case only; the JSON reply.

    The song's video ID stays on the name: the page suggests names without it. A blank
    name gets no ID, so the manager refuses it rather than naming the file after its ID.
    """
    suffix = video_id_suffix(old_name)
    if suffix and new_name and not new_name.endswith(suffix):
        new_name += suffix
    file_extension = os.path.splitext(old_name)[1]
    old_filename = k.song_manager.filename_from_path(old_name, remove_youtube_id=False)
    if new_name == old_filename:
        # Keeping the name is accepting it; the manager would refuse it as already taken.
        return _renamed(k, old_name)
    is_case_only_rename = old_filename.lower() == new_name.lower() and old_filename != new_name

    try:
        if is_case_only_rename:
            # Two-step rename for case-insensitive filesystems (e.g. Windows)
            temp_name = f"{new_name}_temp_{int(time.time() * 1000)}"
            temp_path = k.song_manager.rename(old_name, temp_name)
            try:
                new_path = k.song_manager.rename(temp_path, new_name)
            except OSError:
                # Put the song back rather than leave it under the temp name.
                k.song_manager.rename(temp_path, old_filename)
                raise
        else:
            new_path = k.song_manager.rename(old_name, new_name)
    except ValueError:
        # MSG: Message shown after trying to rename a song to a blank name.
        return jsonify(_error_response(_("The new name can't be empty")))
    except FileExistsError:
        # MSG: Message shown after trying to rename a file to a name that already exists.
        return jsonify(
            _error_response(
                _("Error renaming file: '%s' to '%s', Filename already exists")
                % (old_name, new_name + file_extension)
            )
        )
    except OSError as e:
        logging.error(f"Error renaming file: {e}")
        return jsonify(
            _error_response(_("Error renaming file: '%s' to '%s', %s") % (old_name, new_name, e))
        )

    k.library_tools.song_renamed(old_name, new_path)
    k.pipeline_tracker.song_renamed(old_name, new_path)
    return _renamed(k, new_path)


def _renamed(k, path: str):
    """The JSON a rename that left the song at ``path`` answers with."""
    return jsonify(
        {
            "success": True,
            "new_file_name": path,
            "name": k.song_manager.filename_from_path(path, tidy=False),
            "info_url": url_for(
                "song_info.song_info", song=path.encode("utf-8", "surrogateescape")
            ),
        }
    )
