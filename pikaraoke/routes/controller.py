"""Playback control routes for skip, pause, volume, and transpose."""

import flask_babel
from flask import redirect, request, url_for
from flask_smorest import Blueprint

from pikaraoke.lib.current_app import broadcast_event, get_karaoke_instance
from pikaraoke.lib.playback_controller import SUB_MODES

_ = flask_babel.gettext


controller_bp = Blueprint("controller", __name__)


@controller_bp.route("/skip")
def skip():
    """Skip the currently playing song."""
    k = get_karaoke_instance()
    broadcast_event("skip", "user command")
    k.playback_controller.skip()
    return redirect(url_for("home.home"))


@controller_bp.route("/pause/<int:paused>")
def pause(paused):
    """Pause (1) or resume (0) playback. A state, not a toggle, so a retried tap is harmless."""
    k = get_karaoke_instance()
    broadcast_event("pause" if paused else "play")
    k.playback_controller.set_paused(bool(paused))
    return redirect(url_for("home.home"))


def _names_playing_song(k) -> bool:
    """Whether the request's ``song`` is the one playing.

    A Key or vocal tap sent in a song's last moments can arrive after the next song starts, and
    would change that singer's song instead.
    """
    return request.args.get("song") == k.playback_controller.now_playing


@controller_bp.route("/transpose/<semitones>", methods=["GET"])
def transpose(semitones):
    """Transpose (pitch shift) the song named by ``song``, if it is still playing."""
    k = get_karaoke_instance()
    if _names_playing_song(k):
        k.transpose_current(int(semitones))
    return redirect(url_for("home.home"))


@controller_bp.route("/restart")
def restart():
    """Restart the current song from the beginning."""
    k = get_karaoke_instance()
    broadcast_event("restart")
    k.restart()
    return redirect(url_for("home.home"))


@controller_bp.route("/volume/<volume>")
def volume(volume):
    """Set the playback volume."""
    k = get_karaoke_instance()
    broadcast_event("volume", volume)
    k.volume_change(float(volume))
    return redirect(url_for("home.home"))


@controller_bp.route("/subtitle_delay/<seconds>")
def subtitle_delay(seconds):
    """Set subtitle delay for current song (temporary override)."""
    k = get_karaoke_instance()
    k.set_subtitle_delay(float(seconds))
    broadcast_event("subtitle_delay", seconds)
    return redirect(url_for("home.home"))


@controller_bp.route("/vocal_volume/<volume>")
def vocal_volume(volume):
    """Set vocal volume for the dual-stem song named by ``song``, if it is still playing."""
    k = get_karaoke_instance()
    if _names_playing_song(k):
        k.set_vocal_volume(float(volume))
        broadcast_event("vocal_volume", volume)
    return redirect(url_for("home.home"))


@controller_bp.route("/sub_mode/<mode>")
def sub_mode(mode):
    """Set subtitle mode for current song."""
    if mode not in SUB_MODES:
        return ("invalid mode", 400)
    k = get_karaoke_instance()
    k.set_sub_mode(mode)
    broadcast_event("sub_mode", mode)
    return redirect(url_for("home.home"))


@controller_bp.route("/seek/<position>")
def seek(position):
    """Seek to absolute position in seconds."""
    k = get_karaoke_instance()
    k.playback_controller.seek(float(position))
    return ("", 204)
