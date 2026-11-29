"""Tests for Socket.IO event handlers."""

import threading
from unittest.mock import MagicMock

from flask import Flask
from flask_socketio import SocketIO

from pikaraoke.routes.socket_events import setup_socket_events


def test_connect_sends_the_client_current_playback_state():
    """A phone reconnecting after a Wi-Fi drop missed the pushes in between."""
    app = Flask(__name__)
    k = MagicMock()
    k.get_now_playing.return_value = {"now_playing": "Song", "is_paused": True}
    app.config["KARAOKE_INSTANCE"] = k
    socketio = SocketIO(app)
    setup_socket_events(socketio)

    client = socketio.test_client(app)

    assert client.get_received() == [
        {
            "name": "now_playing",
            "args": [{"now_playing": "Song", "is_paused": True}],
            "namespace": "/",
        }
    ]


def test_a_force_end_from_the_remote_ends_the_song_under_the_playback_lock():
    """It can land during a skip's fade or the end-of-file callback, which hold the same lock."""
    app = Flask(__name__)
    k = MagicMock()
    k.get_now_playing.return_value = {}  # what connect sends
    held = []
    k.playback_controller._playback_lock = threading.Lock()
    k.playback_controller.end_song.side_effect = lambda reason: held.append(
        k.playback_controller._playback_lock.locked()
    )
    app.config["KARAOKE_INSTANCE"] = k
    socketio = SocketIO(app)
    setup_socket_events(socketio)

    socketio.test_client(app).emit("end_song", "error")

    k.playback_controller.end_song.assert_called_once_with("error")
    assert held == [True]
