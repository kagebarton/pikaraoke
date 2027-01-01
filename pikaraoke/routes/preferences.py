"""User preferences management routes."""

import flask_babel
from flask import flash, jsonify, redirect, url_for
from flask_smorest import Blueprint
from marshmallow import Schema, fields

from pikaraoke.lib.current_app import broadcast_event, get_karaoke_instance, is_admin
from pikaraoke.lib.preference_manager import PreferenceManager

_ = flask_babel.gettext

preferences_bp = Blueprint("preferences", __name__)


class ChangePreferenceQuery(Schema):
    pref = fields.String(
        required=True, metadata={"description": "Name of the preference to change"}
    )
    val = fields.String(required=True, metadata={"description": "New value for the preference"})


_OVERLAY_PREFS = {
    "hide_url",
    "show_wifi_qr",
    "hide_now_playing_overlay",
    "hide_clock",
    "overlay_scale",
    "overlay_margin",
    "random_hide",
}


@preferences_bp.route("/change_preferences", methods=["GET"])
@preferences_bp.arguments(ChangePreferenceQuery, location="query")
def change_preferences(query):
    """Change a user preference setting."""
    k = get_karaoke_instance()
    if is_admin():
        preference = query["pref"]
        val = query["val"]
        success, message = k.preferences.set(preference, val)
        if success:
            broadcast_event("preferences_update", {"key": preference, "value": val})
            if preference in _OVERLAY_PREFS:
                k.playback_controller.refresh_overlays()
            if preference == "random_hide":
                # Open phones hold the old masks, or the real titles
                broadcast_event("queue_update")
                k.update_now_playing_socket()
            if preference == "audio_delay":
                k.mpv_controller.set_audio_delay(float(val))
            if preference in ("loudness_target", "normalize_audio"):
                k.playback_controller.refresh_normalization()
            if preference in ("subtitle_scale", "subtitle_pos_offset"):
                k.playback_controller.set_subtitle_style(
                    float(k.preferences.get_or_default("subtitle_scale")),
                    float(k.preferences.get_or_default("subtitle_pos_offset")),
                )
        return jsonify([success, message])
    else:
        # MSG: Message shown after trying to change preferences without admin permissions.
        flash(_("You don't have permission to change preferences"), "is-danger")
    return redirect(url_for("info.info"))


@preferences_bp.route("/clear_preferences", methods=["GET"])
def clear_preferences():
    """Reset all preferences to defaults."""
    k = get_karaoke_instance()
    if is_admin():
        success, message = k.preferences.reset_all()
        if success:
            k.playback_controller.refresh_normalization()
            k.update_now_playing_socket()
            broadcast_event("preferences_reset", PreferenceManager.DEFAULTS)
        flash(message, "is-success" if success else "is-danger")
    else:
        # MSG: Message shown after trying to clear preferences without admin permissions.
        flash(_("You don't have permission to clear preferences"), "is-danger")
    return redirect(url_for("info.info"))
