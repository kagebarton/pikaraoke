"""File management routes for browsing and deleting songs."""

from __future__ import annotations

import logging
import string
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import unquote

import flask_babel
from flask import flash, make_response, redirect, render_template, request, url_for
from flask_smorest import Blueprint
from marshmallow import Schema, fields

from pikaraoke.lib.current_app import get_karaoke_instance, get_site_name, is_admin
from pikaraoke.lib.song_list import browse_key, browse_letter
from pikaraoke.lib.song_manager import split_title

_ = flask_babel.gettext


files_bp = Blueprint("files", __name__)


class SongReferrerQuery(Schema):
    song = fields.String(required=True, metadata={"description": "Path to the song file"})
    referrer = fields.String(metadata={"description": "URL to redirect back to"})


def library_song(k, song: object) -> str | None:
    """``song`` when it is a path in the library, else None: the routes' guard on client input.

    Flask hands a query byte that isn't UTF-8 over as a literal ``%E9``, so a name no library
    path spells that way is read again as the bytes it names (the links are built from bytes).
    """
    if not isinstance(song, str):
        return None
    if song in k.song_manager.songs:
        return song
    raw = unquote(song, errors="surrogateescape")
    return raw if raw in k.song_manager.songs else None


def song_change_refusal(
    k, song_path: str, deleting: bool = False, restoring: bool = False
) -> str | None:
    """Why a song can't be renamed (or, ``deleting``, deleted; ``restoring``, restored) right now,
    as a sentence without the path, or None.

    The song on the TV has left the queue, so playing is checked first. A song being
    processed or queued for processing has files a running job is about to write; the admin
    cancels first. A song waiting for a lyrics pick can be deleted (its pick goes with it,
    on ``song_deleted``) but not renamed while that pick is a download's: it would stay under
    the old name. A processed song listed for its language is renamed with its pick.
    """
    if k.playback_controller.now_playing_filename == song_path:
        if restoring:
            # MSG: Message shown after trying to restore an older version of the song that is playing.
            return _("This song is playing now, so a version can't be restored")
        # MSG: Message shown after trying to rename or delete the song that is playing.
        return _("This song is playing now, so it can't be renamed or deleted")
    if k.queue_manager.is_song_in_queue(song_path):
        if restoring:
            # MSG: Message shown after trying to restore an older version of a song in the queue.
            return _("This song is in the queue, so a version can't be restored")
        # MSG: Message shown after trying to rename or delete a song that is in the queue.
        return _("This song is in the queue, so it can't be renamed or deleted")
    if k.library_tools.is_busy(song_path):
        return busy_text(restoring)
    if not deleting and k.library_tools.pick_blocks_rename(song_path):
        # MSG: Message shown after trying to rename a song that is waiting for a lyrics pick.
        return _("This song is waiting for a lyrics pick, so it can't be renamed")
    return None


def busy_text(restoring: bool = False) -> str:
    """The refusal for a song a job has, for pages that learn of the job after they load."""
    if restoring:
        # MSG: Message shown after trying to restore an older version of a song that is processing.
        return _("This song is processing, so a version can't be restored")
    # MSG: Message shown after trying to rename or delete a song that is still processing.
    return _("This song is processing, so it can't be renamed or deleted")


@contextmanager
def song_held_for_change(
    k, song_path: str, deleting: bool = False, restoring: bool = False
) -> Iterator[str | None]:
    """Hold a song's files while a rename, delete or restore runs; yields why it can't, or None.

    The hold refuses a song a job has and keeps the loudness sweep and any job
    off the files until the change is done (``ProcessingManager.hold``).
    """
    if refusal := song_change_refusal(k, song_path, deleting, restoring):
        yield refusal + ": " + song_path
        return
    with k.processing_manager.hold(song_path) as held:
        if held:
            yield None
        elif k.library_tools.is_busy(song_path):
            yield busy_text(restoring) + ": " + song_path
        else:  # the loudness sweep, or another rename or delete, has it
            # MSG: Message shown when another task has a song's files. Followed by the song path
            in_use = _("This song's files are in use right now; try again in a moment")
            yield in_use + ": " + song_path


# The strip's entries in order: "#" takes digits and other scripts (see browse_letter).
BROWSE_LETTERS = ["#", *string.ascii_lowercase]
BROWSE_MODES = ("artist", "song")
BROWSE_COOKIE_AGE = 10 * 365 * 24 * 3600


def _letter_param(letter: str) -> str:
    """A strip entry as it goes in a URL: a bare "#" would start the fragment."""
    return "numeric" if letter == "#" else letter


def _song_states(k) -> dict[str, str]:
    """Browse's state for each library song that isn't ready, by path.

    "processing": a Queue tap holds the song's slot until it is ready. "fix": the queue
    refuses it (failed or never finished, and nothing working on it; a retry under way counts
    as processing). Any other song is ready.
    """
    states = {}
    for pipeline_state in ("failed", "pending"):
        for path in k.song_manager.get_paths_by_pipeline_state([pipeline_state]):
            outcome = k.queue_hold.add_outcome(path, pipeline_state)
            states[path] = "fix" if outcome == "refused" else "processing"
    return states


def _browse_rows(k, by: str, admin: bool) -> list[dict]:
    """One row per library song: the chosen field is the top line, the other the bottom.

    A name that can't be split is one line under its first letter in both modes. A guest
    never sees a song that needs a fix.
    """
    states = _song_states(k)
    rows = []
    for path in k.song_manager.songs:
        state = states.get(path, "ready")
        if state == "fix" and not admin:
            continue
        artist, song = split_title(k.song_manager.filename_from_path(path))
        if not artist:
            top, bottom = song, ""
        elif by == "artist":
            top, bottom = artist, song
        else:
            top, bottom = song, artist
        rows.append({"path": path, "top": top, "bottom": bottom, "state": state})
    return rows


def _chosen_letter(filed: set[str]) -> str | None:
    """The strip entry to show: the requested one if it has songs, else the first that does."""
    asked = (request.args.get("letter") or request.cookies.get("browse_letter") or "").lower()
    if asked == "numeric":
        asked = "#"
    if asked in filed:
        return asked
    return next((entry for entry in BROWSE_LETTERS if entry in filed), None)


@files_bp.route("/browse", methods=["GET"])
def browse():
    """Browse the library one letter at a time, by artist or by song.

    The mode and letter come from the URL, else from the cookies this page last set, so a
    phone reopens where it left off. Rows show their state as the page loads.
    """
    k = get_karaoke_instance()
    by = request.args.get("by") or request.cookies.get("browse_by")
    if by not in BROWSE_MODES:
        by = "artist"
    rows = _browse_rows(k, by, is_admin())
    filed = {browse_letter(row["top"]) for row in rows}
    letter = _chosen_letter(filed)
    listed = sorted(
        (row for row in rows if browse_letter(row["top"]) == letter),
        key=lambda row: (browse_key(row["top"]), browse_key(row["bottom"]), row["path"]),
    )
    letter_param = _letter_param(letter) if letter else None
    response = make_response(
        render_template(
            "files.html",
            site_title=get_site_name(),
            # MSG: Title of the files page.
            title=_("Browse"),
            by=by,
            letter=letter,
            letter_param=letter_param,
            strip=[
                {"label": entry.upper(), "param": _letter_param(entry), "has_rows": entry in filed}
                for entry in BROWSE_LETTERS
            ],
            songs=listed,
        )
    )
    response.set_cookie("browse_by", by, max_age=BROWSE_COOKIE_AGE, path="/")
    if letter_param:
        response.set_cookie("browse_letter", letter_param, max_age=BROWSE_COOKIE_AGE, path="/")
    return response


@files_bp.route("/files/delete", methods=["GET"])
@files_bp.arguments(SongReferrerQuery, location="query")
def delete_file(query):
    """Delete a song file."""
    k = get_karaoke_instance()
    requested = query["song"]
    referrer = _local_url(query.get("referrer"))
    if not is_admin():
        flash(_("You don't have permission to delete songs"), "is-danger")
        return redirect(referrer)
    song_path = library_song(k, requested)
    if song_path is None:
        flash(_("Song file not found: %s") % requested, "is-danger")
        return redirect(referrer)
    with song_held_for_change(k, song_path, deleting=True) as refusal:
        error = refusal or delete_song(k, song_path)
    if error:
        flash(error, "is-danger")
    else:
        # MSG: Message shown after deleting a song. Followed by the song path
        flash(
            _("Song deleted: %s") % k.song_manager.filename_from_path(song_path),
            "is-warning",
        )
    return redirect(referrer)


def _local_url(referrer: str | None) -> str:
    """``referrer`` when it is a path in this app, else Browse: never a redirect off the site."""
    if referrer and referrer.startswith("/") and not referrer.startswith(("//", "/\\")):
        return referrer
    return url_for("files.browse")


def delete_song(k, song_path: str) -> str | None:
    """Delete a song the caller holds (``song_held_for_change``); returns why it failed, or None."""
    try:
        k.song_manager.delete(song_path)
    except OSError as e:
        logging.error(f"Error deleting file: {e}")
        # MSG: Message shown when a song could not be deleted. Followed by the path and the reason
        return _("Error deleting file: '%s', %s") % (song_path, e)
    return None
