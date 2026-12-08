"""Image serving route for the logo."""
import os

import flask_babel
from flask import send_file
from flask_smorest import Blueprint

from pikaraoke.lib.current_app import get_karaoke_instance

_ = flask_babel.gettext

images_bp = Blueprint("images", __name__)


@images_bp.route("/logo")
def logo():
    """Get the PiKaraoke logo image."""
    k = get_karaoke_instance()
    return send_file(os.path.abspath(k.logo_path), mimetype="image/png")
