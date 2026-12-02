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


class TestKeyAndVocalTapsNameTheirSong:
    """A tap sent in a song's last moments must not change the next singer's song."""

    @pytest.fixture(autouse=True)
    def playing(self, karaoke):
        karaoke.playback_controller.now_playing = "Artist - Song"

    def test_a_key_change_for_the_playing_song_applies(self, client, karaoke):
        client.get("/transpose/2?song=Artist%20-%20Song")

        karaoke.transpose_current.assert_called_once_with(2)

    def test_a_key_change_for_a_song_that_has_ended_is_dropped(self, client, karaoke):
        client.get("/transpose/2?song=Last%20Song")

        karaoke.transpose_current.assert_not_called()

    def test_a_key_change_naming_no_song_is_dropped(self, client, karaoke):
        client.get("/transpose/2")

        karaoke.transpose_current.assert_not_called()

    def test_a_vocal_change_for_the_playing_song_applies(self, client, karaoke):
        client.get("/vocal_volume/0.5?song=Artist%20-%20Song")

        karaoke.set_vocal_volume.assert_called_once_with(0.5)
        client.application.broadcast.assert_called_once_with("vocal_volume", "0.5")

    def test_a_vocal_change_for_a_song_that_has_ended_is_dropped(self, client, karaoke):
        client.get("/vocal_volume/0.5?song=Last%20Song")

        karaoke.set_vocal_volume.assert_not_called()
        client.application.broadcast.assert_not_called()
