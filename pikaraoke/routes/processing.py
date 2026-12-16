"""Processing pipeline monitoring routes."""

from __future__ import annotations

import logging

import flask_babel
from flask import jsonify, render_template, url_for
from flask_smorest import Blueprint

from pikaraoke.lib.current_app import get_karaoke_instance, get_site_name, is_admin
from pikaraoke.lib.library_status import POOR_GUESSED_SHARE
from pikaraoke.lib.song_manager import split_title
from pikaraoke.lib.source_names import origin_names, qualified_name
from pikaraoke.routes.files import delete_song, song_held_for_change
from pikaraoke.routes.library import pick_source_word
from pikaraoke.routes.song_info import posted_song

_ = flask_babel.gettext

processing_bp = Blueprint("processing", __name__)


def _page_rows(rows: list[dict]) -> list[dict]:
    """Each row with its title split into ``artist`` and ``song``, as Queue's rows are, and
    its song's Song Info and Delete links.

    The server builds the links from the path's bytes, so a file name that isn't UTF-8
    still makes one; the page's encodeURIComponent throws on it.
    """
    for row in rows:
        row["artist"], row["song"] = split_title(row["title"])
        if row.get("song_path"):
            raw = row["song_path"].encode("utf-8", "surrogateescape")
            row["info_url"] = url_for("song_info.song_info", song=raw)
            row["delete_url"] = url_for("files.delete_file", song=raw, referrer="/processing")
    return rows


@processing_bp.route("/processing")
def processing():
    """Processing pipeline monitoring page."""
    names = origin_names()
    return render_template(
        "processing.html",
        site_title=get_site_name(),
        title="Processing",
        syncing=get_karaoke_instance().is_syncing,
        poor_share=round(POOR_GUESSED_SHARE * 100),
        # The script words "2nd in line" by this language's ordinal rules.
        locale=str(flask_babel.get_locale() or "en").replace("_", "-"),
        lyric_sources={
            origin: qualified_name(name, origin=origin) for origin, name in names.items()
        },
        lyric_sources_edited={
            origin: qualified_name(name, origin=origin, edited=True)
            for origin, name in names.items()
        },
    )


@processing_bp.route("/processing/status")
def processing_status():
    """Get the status of all pipeline items (admin only; guests get none)."""
    if not is_admin():
        return jsonify([])
    k = get_karaoke_instance()
    rows = _page_rows(k.pipeline_tracker.get_status())
    for row in rows:
        if row.get("processing_status") == "needs_pick":
            row["pick_reason"] = k.library_tools.pick_reason(row["song_path"])
    return jsonify(rows)


@processing_bp.route("/processing/attention")
def processing_attention():
    """Songs that need the admin and have no job row (admin only; guests get none)."""
    if not is_admin():
        return jsonify([])
    k = get_karaoke_instance()
    rows = _page_rows(k.library_tools.attention_rows(k.pipeline_tracker.tracked_paths()))
    for row in rows:
        if row["state"] == "needs_pick":
            row["source_word"] = pick_source_word(row["source"])
    return jsonify(rows)


@processing_bp.route("/processing/song/retry", methods=["POST"])
def retry_song():
    """Process a library song that has no job row, such as one left unfinished (admin only)."""
    if not is_admin():
        return jsonify({"success": False, "error": _("Admin only")}), 403
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return jsonify({"success": False, "error": _("Not a song in the library")}), 400
    if k.library_tools.is_busy(song):
        return (
            jsonify({"success": False, "error": _("This song is already waiting or running.")}),
            400,
        )
    if not k.processing_manager.enqueue(song):
        # MSG: Error when a rename, delete or loudness measurement has the song's files.
        error = _("This song's files are in use right now. Try again in a moment.")
        return jsonify({"success": False, "error": error}), 400
    return jsonify({"success": True})


@processing_bp.route("/processing/<item_id>/cancel", methods=["POST"])
def cancel_item(item_id):
    """Cancel an in-progress download or processing job (admin only)."""
    if not is_admin():
        logging.warning("Admin cancel rejected: not admin (item_id=%s)", item_id)
        return jsonify({"success": False, "error": _("Admin only")}), 403
    logging.info("Admin cancel request: item_id=%s", item_id)
    k = get_karaoke_instance()
    success = k.pipeline_tracker.cancel(item_id)
    return jsonify({"success": success})


@processing_bp.route("/processing/<item_id>/remove", methods=["POST"])
def remove_item(item_id):
    """Remove a download's row and delete its song (admin only).

    A row nothing is processing has its song deleted like any library delete,
    so the song on the TV or in the queue stays; the delete drops its rows. A
    running row is cancelled instead; its job has the song.
    """
    if not is_admin():
        return jsonify({"success": False, "error": _("Admin only")}), 403
    k = get_karaoke_instance()
    song = k.pipeline_tracker.song_removed_at_once(item_id)
    if song is None:
        return jsonify({"success": k.pipeline_tracker.remove(item_id)})
    with song_held_for_change(k, song, deleting=True) as refusal:
        error = refusal or delete_song(k, song)
    if error:
        return jsonify({"success": False, "error": error})
    return jsonify({"success": True})


@processing_bp.route("/processing/<item_id>/retry", methods=["POST"])
def retry_item(item_id):
    """Run a failed item again (admin only)."""
    if not is_admin():
        return jsonify({"success": False, "error": _("Admin only")}), 403
    k = get_karaoke_instance()
    success = k.pipeline_tracker.retry(item_id)
    return jsonify({"success": success})


@processing_bp.route("/processing/<item_id>/dismiss", methods=["POST"])
def dismiss_item(item_id):
    """Drop a finished row from the list; never touches files (admin only)."""
    if not is_admin():
        return jsonify({"success": False, "error": _("Admin only")}), 403
    k = get_karaoke_instance()
    success = k.pipeline_tracker.dismiss(item_id)
    return jsonify({"success": success})


@processing_bp.route("/processing/clear_finished", methods=["POST"])
def clear_finished():
    """Drop every completed row; never touches files (admin only)."""
    if not is_admin():
        return jsonify({"success": False, "error": _("Admin only")}), 403
    k = get_karaoke_instance()
    return jsonify({"success": True, "count": k.pipeline_tracker.clear_finished()})
