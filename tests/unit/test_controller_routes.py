from unittest.mock import MagicMock, patch

import pytest
import werkzeug
from flask import Flask

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

from pikaraoke.routes.controller import controller_bp


@pytest.fixture
def karaoke():
    return MagicMock()


@pytest.fixture
def client(karaoke):
    app = Flask(__name__)
    app.register_blueprint(controller_bp)
    app.add_url_rule("/", endpoint="home.home", view_func=lambda: "")
    with patch("pikaraoke.routes.controller.get_karaoke_instance", return_value=karaoke), patch(
        "pikaraoke.routes.controller.broadcast_event"
    ) as broadcast:
        app.broadcast = broadcast
        yield app.test_client()


class TestPause:
    """/pause/<n> sets the state, so a tap the page retried cannot undo itself."""

    def test_one_pauses(self, client, karaoke):
        client.get("/pause/1")

        karaoke.playback_controller.set_paused.assert_called_once_with(True)
        client.application.broadcast.assert_called_once_with("pause")

    def test_zero_resumes(self, client, karaoke):
        client.get("/pause/0")

        karaoke.playback_controller.set_paused.assert_called_once_with(False)
        client.application.broadcast.assert_called_once_with("play")
