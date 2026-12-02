"""Song queue management routes."""

from __future__ import annotations

import json
import logging

import flask_babel
from flask import flash, redirect, render_template, request, url_for
from flask_smorest import Blueprint
from marshmallow import Schema, fields

from pikaraoke.lib.current_app import (
    broadcast_event,
    get_karaoke_instance,
    get_site_name,
    is_admin,
)
from pikaraoke.lib.random_picks import mask_item
from pikaraoke.lib.song_manager import split_title

_ = flask_babel.gettext

queue_bp = Blueprint("queue", __name__)


class ReorderForm(Schema):
    old_index = fields.Integer(
        required=True, metadata={"description": "Current index of the item to move"}
    )
    new_index = fields.Integer(
        required=True, metadata={"description": "Target index to move the item to"}
    )


class EnqueueQuery(Schema):
    song = fields.String(required=True, metadata={"description": "Path to the song file"})
    user = fields.String(
        load_default="", metadata={"description": "Name of the user adding the song"}
    )


class EnqueueForm(Schema):
    song_to_add = fields.String(required=True, metadata={"description": "Path to the song file"})
    song_added_by = fields.String(
        load_default="", metadata={"description": "Name of the user adding the song"}
    )


class QueueEditQuery(Schema):
    action = fields.String(required=True, metadata={"description": "Queue edit action to perform"})
    song = fields.String(
        metadata={"description": "Path to the song file (required unless action is 'clear')"}
    )


@queue_bp.route("/queue")
def queue():
    """Queue management page."""
    k = get_karaoke_instance()
    site_name = get_site_name()
    return render_template(
        "queue.html",
        queue=k.queue_manager.queue,
        site_title=site_name,
        title="Queue",
    )


@queue_bp.route("/get_queue")
def get_queue():
    """Get the current song queue, each item with its title split into ``artist`` and ``song``.

    A guest gets the hidden random picks masked; the admin gets the real rows.
    """
    k = get_karaoke_instance()
    hide = k.preferences.get_or_default("random_hide")
    admin = is_admin()
    items = []
    # Worker threads change the queue and its items; copy them under its lock
    with k.queue_manager.lock:
        for item in k.queue_manager.queue:
            shown = item if admin else mask_item(item, hide)
            artist, song = split_title(shown["title"])
            items.append({**shown, "artist": artist, "song": song})
    return json.dumps(items)


@queue_bp.route("/queue/addrandom/<int:amount>", methods=["GET"])
def add_random(amount):
    """Add random songs to the queue.

    The button calls this in the background, so it answers with its message as JSON: a flash
    would be consumed by the redirected page the browser drops.
    """
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if not is_admin():
        message = _("You don't have permission to add random songs")
        if is_ajax:
            return json.dumps({"success": False, "message": message}), 403
        flash(message, "is-danger")
        return redirect(url_for("queue.queue"))
    k = get_karaoke_instance()
    rc = k.queue_manager.queue_add_random(amount)
    if rc:
        # MSG: Message shown after adding random tracks
        message = _("Added %s random tracks") % amount
    else:
        # MSG: Message shown after running out songs to add during random track addition
        message = _("Ran out of songs!")
    broadcast_event("queue_update")
    if is_ajax:
        return json.dumps({"success": rc, "message": message})
    flash(message, "is-success" if rc else "is-warning")
    return redirect(url_for("queue.queue"))


@queue_bp.route("/queue/random/start", methods=["POST"])
def start_random():
    """Release the random songs still waiting paused (admin only)."""
    if not is_admin():
        return json.dumps({"success": False, "error": "Unauthorized"}), 403
    count = get_karaoke_instance().queue_manager.start_random()
    return json.dumps({"success": count > 0, "count": count})


@queue_bp.route("/queue/reorder", methods=["POST"])
@queue_bp.arguments(ReorderForm, location="form")
def reorder(form):
    """Handle drag-and-drop reordering of the queue."""
    if not is_admin():
        return json.dumps({"success": False, "error": "Unauthorized"}), 403

    k = get_karaoke_instance()
    try:
        success = k.queue_manager.reorder(form["old_index"], form["new_index"])
        return json.dumps({"success": success})
    except (ValueError, IndexError):
        pass

    return json.dumps({"success": False})


@queue_bp.route("/queue/edit", methods=["GET"])
@queue_bp.arguments(QueueEditQuery, location="query")
def queue_edit(query):
    """Edit queue items (admin only)."""
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if not is_admin():
        if is_ajax:
            return json.dumps({"success": False, "error": "Unauthorized"}), 403
        # MSG: Message shown when non-admin tries to edit queue
        flash(_("Unauthorized"), "is-danger")
        return redirect(url_for("queue.queue"))

    k = get_karaoke_instance()
    action = query["action"]
    success = False
    message = ""

    if action == "clear":
        k.queue_manager.queue_clear()
        message = _("Cleared the queue!")
        if not is_ajax:
            # MSG: Message shown after clearing the queue
            flash(message, "is-warning")
        broadcast_event("skip", "clear queue")
        success = True
    else:
        # Flask has already decoded the query string; decoding again breaks a literal "%XX"
        song = query.get("song", "")
        song_title = k.song_manager.filename_from_path(song)

        # MSG labels for each action
        success_labels = {
            "top": _("Moved to top of queue"),
            "bottom": _("Moved to bottom of queue"),
            "up": _("Moved up in queue"),
            "down": _("Moved down in queue"),
            "delete": _("Deleted from queue"),
            "pause": _("Toggled pause on queue item"),
            # MSG: Message shown after the admin swapped a random pick for another song
            "reroll": _("Re-rolled"),
        }
        error_labels = {
            "top": _("Error moving to top of queue"),
            "bottom": _("Error moving to bottom of queue"),
            "up": _("Error moving up in queue"),
            "down": _("Error moving down in queue"),
            "delete": _("Error deleting from queue"),
            "pause": _("Error toggling pause"),
            # MSG: Message shown when no song is left to swap a random pick for
            "reroll": _("No more songs to re-roll to, kept"),
        }

        if action == "top":
            success = k.queue_manager.move_to_top(song)
        elif action == "bottom":
            success = k.queue_manager.move_to_bottom(song)
        elif action == "pause":
            success = k.queue_manager.toggle_pause_song(song)
        elif action == "reroll":
            try:
                success = k.queue_manager.reroll(song) is not None
            except LookupError as e:
                logging.warning(e)
                # MSG: Shown when the random pick to re-roll started playing or left the queue
                error_labels["reroll"] = _("No longer in the queue, not re-rolled")
        else:
            success = k.queue_manager.queue_edit(song, action)

        if action in success_labels:
            message = (
                (success_labels[action] if success else error_labels[action]) + ": " + song_title
            )

        if message and not is_ajax:
            flash(message, "is-success" if success else "is-danger")

    # Note: No need to manually emit events here - all QueueManager methods
    # (queue_clear, queue_edit, reorder) already emit queue_update and now_playing_update events

    if is_ajax:
        return json.dumps({"success": success, "message": message})
    return redirect(url_for("queue.queue"))


def _do_enqueue(song: str, user: str) -> str:
    k = get_karaoke_instance()
    # Gate: a 'failed' or 'pending' song takes a held slot while processing (a retry of a failed
    # one included) or a lyrics pick is going to finish it, and is refused when nothing will.
    state = k.song_manager.get_pipeline_state(song)
    outcome = k.queue_hold.add_outcome(song, state)
    if outcome == "refused":
        return (
            json.dumps(
                {
                    "song": k.song_manager.filename_from_path(song),
                    "success": False,
                    "error": f"Cannot enqueue: song is {state}",
                }
            ),
            409,
        )
    waiting = None if outcome == "ready" else outcome
    rc = k.queue_manager.enqueue(song, user, waiting=waiting)
    if waiting and rc[0]:
        k.queue_hold.settle(song)
    broadcast_event("queue_update")
    song_title = k.song_manager.filename_from_path(song)
    answer = {"song": song_title, "success": rc}
    if not rc[0]:
        # The search page says "Already queued" only when the guest can see it there
        answer["already_queued"] = k.queue_manager.shows_as_queued(song)
    return json.dumps(answer)


@queue_bp.route("/enqueue", methods=["GET"])
@queue_bp.arguments(EnqueueQuery, location="query")
def enqueue(query):
    """Add a song to the queue (used by the file browser)."""
    return _do_enqueue(query["song"], query["user"])


@queue_bp.route("/enqueue", methods=["POST"])
@queue_bp.arguments(EnqueueForm, location="form")
def enqueue_form(form):
    """Add a song to the queue (used by the search page)."""
    return _do_enqueue(form["song_to_add"], form["song_added_by"])


class UserForm(Schema):
    user = fields.String(required=True)


class UserPauseForm(UserForm):
    paused = fields.Boolean(required=True)


class UserQueueActionForm(UserForm):
    song = fields.String(required=True)


def _verify_ownership(queue, song_path, user):
    """Return True if `user` owns the queue item matching `song_path`."""
    for item in queue:
        if item["file"] == song_path:
            return item["user"] == user
    return False


@queue_bp.route("/queue/user/delete", methods=["POST"])
@queue_bp.arguments(UserQueueActionForm, location="form")
def user_delete(form):
    """Let a user delete their own queued song."""
    k = get_karaoke_instance()
    song = form["song"]
    user = form["user"]
    if not _verify_ownership(k.queue_manager.queue, song, user):
        return json.dumps({"success": False, "error": "Not owner"}), 403
    success = k.queue_manager.queue_edit(song, "delete")
    return json.dumps({"success": success})


@queue_bp.route("/queue/user/pause", methods=["POST"])
@queue_bp.arguments(UserPauseForm, location="form")
def user_pause(form):
    """Pause or unpause all of a user's queued songs (step-away mode)."""
    k = get_karaoke_instance()
    success = k.queue_manager.set_paused_user(form["user"], form["paused"])
    return json.dumps({"success": success})
