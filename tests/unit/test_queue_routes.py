import json
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

# Monkeypatch werkzeug.__version__ for Flask compatibility if missing
if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.lib.queue_hold import QueueHold
from pikaraoke.lib.queue_manager import QueueManager
from pikaraoke.routes.queue import queue_bp


@pytest.fixture
def app():
    """Create a Flask app for testing."""
    test_app = Flask(__name__)
    test_app.config["ADMIN_PASSWORD"] = None  # no password: every request is the admin's
    test_app.register_blueprint(queue_bp)
    return test_app


@pytest.fixture
def client(app):
    """Create a test client."""
    return app.test_client()


class TestQueueApiContract:
    """Tests that verify the queue API returns expected data structure.

    These tests prevent regressions where API changes break the frontend.
    The queue and home pages depend on these endpoints returning specific fields.
    """

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_get_queue_returns_required_fields(self, mock_get_instance, client):
        """GET /get_queue must return all fields the frontend expects."""
        mock_karaoke = MagicMock()
        mock_karaoke.queue_manager.queue = [
            {
                "user": "TestUser",
                "file": "/songs/Artist - Song---abc123.mp4",
                "title": "Artist - Song",
                "paused": False,
            }
        ]
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/get_queue")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert isinstance(data, list)
        assert len(data) == 1
        # Verify all required fields are present
        item = data[0]
        assert "user" in item
        assert "file" in item
        assert "title" in item
        assert "paused" in item

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_get_queue_adds_the_song_and_the_artist_to_each_item(self, mock_get_instance, client):
        """The page shows song and artist from the server; it never splits a title itself."""
        mock_karaoke = MagicMock()
        mock_karaoke.queue_manager.queue = [
            {"user": "A", "file": "/songs/a.mp4", "title": "Queen - Bohemian Rhapsody"},
            {"user": "B", "file": "/songs/b.mp4", "title": "Bohemian Rhapsody"},
        ]
        mock_get_instance.return_value = mock_karaoke

        data = json.loads(client.get("/get_queue").data)

        assert [(i["artist"], i["song"]) for i in data] == [
            ("Queen", "Bohemian Rhapsody"),
            ("", "Bohemian Rhapsody"),
        ]
        assert data[0]["title"] == "Queen - Bohemian Rhapsody"
        assert data[0]["user"] == "A"

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_get_queue_leaves_the_live_queue_as_it_was(self, mock_get_instance, client):
        mock_karaoke = MagicMock()
        item = {"user": "A", "file": "/songs/a.mp4", "title": "Queen - Bohemian Rhapsody"}
        mock_karaoke.queue_manager.queue = [item]
        mock_get_instance.return_value = mock_karaoke

        client.get("/get_queue")

        assert item == {"user": "A", "file": "/songs/a.mp4", "title": "Queen - Bohemian Rhapsody"}
        assert mock_karaoke.queue_manager.queue == [item]

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_get_queue_empty_returns_empty_array(self, mock_get_instance, client):
        """GET /get_queue must return empty array when queue is empty."""
        mock_karaoke = MagicMock()
        mock_karaoke.queue_manager.queue = []
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/get_queue")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data == []


def _make_queue_item(n: int) -> dict:
    """Create a queue item dict for testing."""
    return {
        "file": f"/songs/song{n}.mp4",
        "title": f"Song {n}",
        "user": f"User{n}",
        "paused": False,
    }


class TestQueueEditSocketUpdates:
    """Tests that queue edit actions call appropriate QueueManager methods.

    These tests prevent regressions where queue changes don't trigger updates.
    QueueManager methods emit events (queue_update, now_playing_update) which
    update the splash screen's "up next" display. See commit 7b3909a for context.
    """

    @pytest.fixture
    def app_with_secret(self):
        """Create a Flask app with secret key for session support."""
        app = Flask(__name__)
        app.secret_key = "test"
        app.register_blueprint(queue_bp)
        app.extensions["babel"] = MagicMock()
        return app

    @pytest.fixture
    def client_with_session(self, app_with_secret):
        """Create a test client with session support."""
        return app_with_secret.test_client()

    @pytest.fixture
    def queue_env(self, tmp_path):
        """Create a QueueManager with event tracking and mock karaoke instance.

        Returns (queue_manager, mock_karaoke, queue_updates, now_playing_updates).
        """
        events = EventSystem()
        preferences = PreferenceManager(config_file_path=str(tmp_path / "config.ini"))
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=lambda path, *args: path.split("/")[-1],
        )

        queue_updates = []
        now_playing_updates = []
        events.on("queue_update", lambda: queue_updates.append(True))
        events.on("now_playing_update", lambda: now_playing_updates.append(True))

        mock_karaoke = MagicMock()
        mock_karaoke.queue_manager = qm
        mock_karaoke.song_manager.filename_from_path.return_value = "song"

        return qm, mock_karaoke, queue_updates, now_playing_updates

    @pytest.mark.parametrize(
        "action,song_param",
        [
            ("delete", "&song=/songs/song1.mp4"),
            ("up", "&song=/songs/song2.mp4"),
            ("down", "&song=/songs/song1.mp4"),
            ("clear", ""),
        ],
    )
    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue._", side_effect=lambda x: x)
    def test_queue_edit_emits_events(
        self,
        mock_gettext,
        mock_broadcast,
        mock_get_instance,
        mock_is_admin,
        client_with_session,
        action,
        song_param,
        queue_env,
    ):
        """Queue edit actions emit queue_update and now_playing_update events."""
        qm, mock_karaoke, queue_updates, now_playing_updates = queue_env
        qm.queue = [_make_queue_item(1), _make_queue_item(2)]
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.get(f"/queue/edit?action={action}{song_param}")

        assert response.status_code == 302
        assert len(queue_updates) >= 1, "queue_update event should be emitted"
        assert len(now_playing_updates) >= 1, "now_playing_update event should be emitted"

    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue._", side_effect=lambda x: x)
    def test_queue_edit_finds_a_song_whose_name_holds_a_percent_sequence(
        self,
        mock_gettext,
        mock_broadcast,
        mock_get_instance,
        mock_is_admin,
        client_with_session,
        queue_env,
    ):
        """The page encodes the path once; the route must not decode it a second time."""
        qm, mock_karaoke, _, _ = queue_env
        song = "/songs/100%25 Hits---abcdefghijk.mp4"
        qm.queue = [{**_make_queue_item(1), "file": song}]
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.get(
            f"/queue/edit?action=delete&song={quote(song, safe='')}",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )

        assert json.loads(response.data)["success"] is True
        assert qm.queue == []

    @pytest.mark.parametrize(
        "action,song_param,expected_new_index",
        [
            ("top", "&song=/songs/song2.mp4", 0),
            ("bottom", "&song=/songs/song1.mp4", 2),
        ],
    )
    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    @patch("pikaraoke.routes.queue._", side_effect=lambda x: x)
    def test_queue_edit_top_bottom_emits_events(
        self,
        mock_gettext,
        mock_get_instance,
        mock_is_admin,
        client_with_session,
        action,
        song_param,
        expected_new_index,
        queue_env,
    ):
        """Top/Bottom actions use QueueManager.reorder() which emits events."""
        qm, mock_karaoke, queue_updates, now_playing_updates = queue_env
        qm.queue = [_make_queue_item(1), _make_queue_item(2), _make_queue_item(3)]
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.get(f"/queue/edit?action={action}{song_param}")

        assert response.status_code == 302
        assert qm.queue[expected_new_index]["file"] in song_param.split("=")[1]
        assert len(queue_updates) == 1, "queue_update event should be emitted once"
        assert len(now_playing_updates) == 1, "now_playing_update event should be emitted once"

    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_queue_reorder_drag_drop_emits_events(
        self, mock_get_instance, mock_is_admin, client_with_session, queue_env
    ):
        """Drag-and-drop reorder uses QueueManager.reorder() which emits events."""
        qm, mock_karaoke, queue_updates, now_playing_updates = queue_env
        qm.queue = [_make_queue_item(n) for n in range(1, 5)]
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.post(
            "/queue/reorder", data={"old_index": "1", "new_index": "3"}
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert qm.queue[3]["file"] == "/songs/song2.mp4"
        assert len(queue_updates) == 1, "queue_update event should be emitted once"
        assert len(now_playing_updates) == 1, "now_playing_update event should be emitted once"


class TestUserQueueEndpoints:
    """Tests for user self-service queue endpoints (delete/pause own songs)."""

    @pytest.fixture
    def app_with_secret(self):
        """Create a Flask app with secret key for session support."""
        app = Flask(__name__)
        app.secret_key = "test"
        app.register_blueprint(queue_bp)
        app.extensions["babel"] = MagicMock()
        return app

    @pytest.fixture
    def client_with_session(self, app_with_secret):
        """Create a test client with session support."""
        return app_with_secret.test_client()

    @pytest.fixture
    def queue_env(self, tmp_path):
        """Create a QueueManager with event tracking and mock karaoke instance."""
        events = EventSystem()
        preferences = PreferenceManager(config_file_path=str(tmp_path / "config.ini"))
        qm = QueueManager(
            preferences=preferences,
            events=events,
            get_now_playing_user=lambda: None,
            filename_from_path=lambda path, *args: path.split("/")[-1],
        )

        mock_karaoke = MagicMock()
        mock_karaoke.queue_manager = qm
        mock_karaoke.song_manager.filename_from_path.return_value = "song"

        return qm, mock_karaoke

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_user_delete_own_song_succeeds(self, mock_get_instance, client_with_session, queue_env):
        """User can delete their own queued song."""
        qm, mock_karaoke = queue_env
        qm.enqueue("/songs/song1---abc.mp4", "User1")
        qm.enqueue("/songs/song2---def.mp4", "User2")
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.post(
            "/queue/user/delete",
            data={"song": "/songs/song1---abc.mp4", "user": "User1"},
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert len(qm.queue) == 1

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_user_delete_other_users_song_fails(
        self, mock_get_instance, client_with_session, queue_env
    ):
        """User cannot delete another user's queued song."""
        qm, mock_karaoke = queue_env
        qm.enqueue("/songs/song1---abc.mp4", "User1")
        qm.enqueue("/songs/song2---def.mp4", "User2")
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.post(
            "/queue/user/delete",
            data={"song": "/songs/song1---abc.mp4", "user": "User2"},
        )

        assert response.status_code == 403
        data = json.loads(response.data)
        assert data["success"] is False

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_user_pause_own_song_succeeds(self, mock_get_instance, client_with_session, queue_env):
        """Pausing takes the singer and the state, no song: it sets all of that user's songs."""
        qm, mock_karaoke = queue_env
        qm.enqueue("/songs/song1---abc.mp4", "User1")
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.post(
            "/queue/user/pause",
            data={"user": "User1", "paused": "true"},
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert qm.queue[0]["paused"] is True

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_second_pause_tap_keeps_the_songs_paused(
        self, mock_get_instance, client_with_session, queue_env
    ):
        """Two taps on the same label ask for the same state, so the second undoes nothing."""
        qm, mock_karaoke = queue_env
        qm.enqueue("/songs/song1---abc.mp4", "User1")
        mock_get_instance.return_value = mock_karaoke

        for _ in range(2):
            client_with_session.post("/queue/user/pause", data={"user": "User1", "paused": "true"})

        assert qm.queue[0]["paused"] is True

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_user_pause_acts_only_on_own_songs(
        self, mock_get_instance, client_with_session, queue_env
    ):
        """Pause endpoint acts on the requesting user's songs only; cannot affect other users."""
        qm, mock_karaoke = queue_env
        qm.enqueue("/songs/song1---abc.mp4", "User1")
        mock_get_instance.return_value = mock_karaoke

        # User2 has no songs — returns success=False but does not touch User1's songs
        response = client_with_session.post(
            "/queue/user/pause",
            data={"user": "User2", "paused": "true"},
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is False
        assert qm.queue[0]["paused"] is False

    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_user_unpause_own_song_succeeds(
        self, mock_get_instance, client_with_session, queue_env
    ):
        """User can unpause their own queued song."""
        qm, mock_karaoke = queue_env
        qm.enqueue("/songs/song1---abc.mp4", "User1")
        qm.queue[0]["paused"] = True
        mock_get_instance.return_value = mock_karaoke

        response = client_with_session.post(
            "/queue/user/pause",
            data={"user": "User1", "paused": "false"},
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert qm.queue[0]["paused"] is False


class TestStartRandomRoute:
    """POST /queue/random/start releases the waiting random songs, for the admin only."""

    @pytest.fixture
    def env(self, tmp_path):
        qm = QueueManager(
            preferences=PreferenceManager(config_file_path=str(tmp_path / "config.ini")),
            events=EventSystem(),
            get_well_known_songs=lambda: ["/songs/a---aaa.mp4", "/songs/b---bbb.mp4"],
            get_guests=lambda: ["Alice"],
        )
        qm.queue_add_random(2)
        karaoke = MagicMock()
        karaoke.queue_manager = qm
        return qm, karaoke

    @patch("pikaraoke.routes.queue.is_admin", return_value=False)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_guest_cannot_start_the_songs(self, mock_get_instance, mock_is_admin, client, env):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke

        response = client.post("/queue/random/start")

        assert response.status_code == 403
        assert json.loads(response.data)["success"] is False
        assert all(item["paused"] for item in qm.queue)

    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_the_admin_gets_the_count_and_a_second_press_finds_none(
        self, mock_get_instance, mock_is_admin, client, env
    ):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke

        first = client.post("/queue/random/start")
        second = client.post("/queue/random/start")

        assert json.loads(first.data) == {"success": True, "count": 2}
        assert json.loads(second.data) == {"success": False, "count": 0}
        assert not any(item["paused"] for item in qm.queue)


class TestGetQueueMasks:
    """GET /get_queue sends guests the mask of a hidden random pick, never its title."""

    REAL = "Queen - Don't Stop Me Now"

    @pytest.fixture
    def env(self, tmp_path):
        preferences = PreferenceManager(config_file_path=str(tmp_path / "config.ini"))
        qm = QueueManager(preferences=preferences, events=EventSystem())
        qm.enqueue("/songs/own---own.mp4", "Alice", title="Bob Dylan - Hurricane")
        qm.enqueue(
            f"/songs/{self.REAL}---HgzGwKwLmgM.mp4", "Bob", title=self.REAL, random_pick=True
        )
        karaoke = MagicMock()
        karaoke.queue_manager = qm
        karaoke.preferences = preferences
        return preferences, karaoke

    def get(self, client, karaoke, hide, admin):
        karaoke.preferences.set("random_hide", hide)
        with (
            patch("pikaraoke.routes.queue.get_karaoke_instance", return_value=karaoke),
            patch("pikaraoke.routes.queue.is_admin", return_value=admin),
        ):
            response = client.get("/get_queue")
        return response.get_data(as_text=True), json.loads(response.data)

    def test_a_guest_in_hide_song_gets_the_mask_and_the_real_singer(self, client, env):
        _, karaoke = env

        text, rows = self.get(client, karaoke, "song", admin=False)

        pick = rows[1]
        assert pick["title"] == pick["song"] == "????? ????? ???? ?? ???"
        assert pick["artist"] == "" and pick["file"] == "" and pick["masked"] is True
        assert pick["user"] == "Bob"
        assert "Stop Me Now" not in text and "HgzGwKwLmgM" not in text

    def test_in_hide_song_and_singer_the_singer_is_masked_too(self, client, env):
        _, karaoke = env

        _, rows = self.get(client, karaoke, "song_and_singer", admin=False)

        assert rows[1]["user"] == "?????"

    def test_the_admin_gets_the_real_rows_with_the_mark(self, client, env):
        _, karaoke = env

        _, rows = self.get(client, karaoke, "song_and_singer", admin=True)

        assert (rows[1]["title"], rows[1]["user"], rows[1]["random_pick"]) == (
            self.REAL,
            "Bob",
            True,
        )
        assert "masked" not in rows[1]

    @pytest.mark.parametrize("hide", ["show", "song", "song_and_singer"])
    def test_a_song_somebody_chose_is_always_as_it_is(self, client, env, hide):
        _, karaoke = env

        _, rows = self.get(client, karaoke, hide, admin=False)

        assert (rows[0]["title"], rows[0]["artist"], rows[0]["song"]) == (
            "Bob Dylan - Hurricane",
            "Bob Dylan",
            "Hurricane",
        )
        assert rows[0]["file"] == "/songs/own---own.mp4"

    def test_in_show_every_row_is_real(self, client, env):
        _, karaoke = env

        _, rows = self.get(client, karaoke, "show", admin=False)

        assert rows[1]["title"] == self.REAL and rows[1]["file"] != ""


class TestAddRandomRoute:
    """GET /queue/addrandom answers the button's background call with its message."""

    AJAX = {"X-Requested-With": "XMLHttpRequest"}

    @pytest.fixture
    def app(self):
        """The route translates and flashes its messages."""
        test_app = Flask(__name__)
        test_app.secret_key = "test"
        Babel(test_app)
        test_app.register_blueprint(queue_bp)
        return test_app

    @pytest.fixture
    def env(self, tmp_path):
        qm = QueueManager(
            preferences=PreferenceManager(config_file_path=str(tmp_path / "config.ini")),
            events=EventSystem(),
            get_well_known_songs=lambda: ["/songs/a---aaa.mp4", "/songs/b---bbb.mp4"],
            get_guests=lambda: ["Alice"],
        )
        karaoke = MagicMock()
        karaoke.queue_manager = qm
        return qm, karaoke

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_an_ajax_press_gets_the_message(
        self, mock_get_instance, mock_is_admin, mock_broadcast, client, env
    ):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke

        response = client.get("/queue/addrandom/2", headers=self.AJAX)

        assert response.status_code == 200
        assert json.loads(response.data) == {"success": True, "message": "Added 2 random tracks"}

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_too_few_songs_says_so(
        self, mock_get_instance, mock_is_admin, mock_broadcast, client, env
    ):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke

        response = client.get("/queue/addrandom/3", headers=self.AJAX)

        assert json.loads(response.data) == {"success": False, "message": "Ran out of songs!"}
        assert len(qm.queue) == 2

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_plain_get_still_redirects(
        self, mock_get_instance, mock_is_admin, mock_broadcast, client, env
    ):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke

        response = client.get("/queue/addrandom/2")

        assert response.status_code == 302
        assert len(qm.queue) == 2

    @patch("pikaraoke.routes.queue.is_admin", return_value=False)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_guests_ajax_press_gets_403_and_adds_nothing(
        self, mock_get_instance, mock_is_admin, client, env
    ):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke

        response = client.get("/queue/addrandom/2", headers=self.AJAX)

        assert response.status_code == 403
        assert json.loads(response.data)["success"] is False
        assert qm.queue == []


class TestRerollRoute:
    """GET /queue/edit?action=reroll swaps a random pick, for the admin only."""

    AJAX = {"X-Requested-With": "XMLHttpRequest"}

    @pytest.fixture
    def app(self):
        """The route translates its messages."""
        test_app = Flask(__name__)
        Babel(test_app)
        test_app.register_blueprint(queue_bp)
        return test_app

    @pytest.fixture
    def env(self, tmp_path):
        qm = QueueManager(
            preferences=PreferenceManager(config_file_path=str(tmp_path / "config.ini")),
            events=EventSystem(),
            filename_from_path=lambda path, _title=True: path.split("/")[-1].split("---")[0],
            get_well_known_songs=lambda: [f"/songs/s{n}---{n:03d}.mp4" for n in range(2)],
            get_guests=lambda: ["Alice"],
        )
        karaoke = MagicMock()
        karaoke.queue_manager = qm
        karaoke.song_manager.filename_from_path = lambda path: path.split("/")[-1].split("---")[0]
        return qm, karaoke

    def reroll(self, client, qm):
        return client.get(
            f"/queue/edit?action=reroll&song={quote(qm.queue[0]['file'])}", headers=self.AJAX
        )

    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_the_admin_gets_success_and_the_old_title(
        self, mock_get_instance, mock_is_admin, client, env
    ):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke
        qm.queue_add_random(1)
        old = qm.queue[0]["file"]
        old_title = old.split("/")[-1].split("---")[0]

        response = self.reroll(client, qm)

        assert json.loads(response.data) == {"success": True, "message": f"Re-rolled: {old_title}"}
        assert qm.queue[0]["file"] != old

    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_with_nothing_left_it_says_so_and_keeps_the_song(
        self, mock_get_instance, mock_is_admin, client, env
    ):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke
        qm.queue_add_random(2)
        old = qm.queue[0]["file"]
        old_title = old.split("/")[-1].split("---")[0]

        response = self.reroll(client, qm)

        assert json.loads(response.data) == {
            "success": False,
            "message": f"No more songs to re-roll to, kept: {old_title}",
        }
        assert qm.queue[0]["file"] == old

    @patch("pikaraoke.routes.queue.is_admin", return_value=True)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_pick_that_left_the_queue_says_so(
        self, mock_get_instance, mock_is_admin, client, env
    ):
        """The song started between the admin opening its menu and tapping Re-roll."""
        qm, karaoke = env
        mock_get_instance.return_value = karaoke

        response = client.get(
            f"/queue/edit?action=reroll&song={quote('/songs/s0---000.mp4')}", headers=self.AJAX
        )

        assert json.loads(response.data) == {
            "success": False,
            "message": "No longer in the queue, not re-rolled: s0",
        }

    @patch("pikaraoke.routes.queue.is_admin", return_value=False)
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_guest_gets_403(self, mock_get_instance, mock_is_admin, client, env):
        qm, karaoke = env
        mock_get_instance.return_value = karaoke
        qm.queue_add_random(1)
        old = qm.queue[0]["file"]

        response = self.reroll(client, qm)

        assert response.status_code == 403
        assert qm.queue[0]["file"] == old


class TestEnqueuePipelineGate:
    """Server-side gate: a 'failed' song, or a 'pending' one nothing will finish, is rejected at
    /enqueue; a 'pending' song still processing or waiting for a pick takes a held slot."""

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_pending_song_rejected_with_409(self, mock_get_instance, mock_broadcast, client):
        mock_karaoke = MagicMock()
        mock_karaoke.song_manager.get_pipeline_state.return_value = "pending"
        mock_karaoke.queue_hold.add_outcome.return_value = "refused"
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        assert response.status_code == 409
        data = json.loads(response.data)
        assert data["success"] is False
        assert "pending" in data["error"]
        mock_karaoke.queue_manager.enqueue.assert_not_called()
        mock_broadcast.assert_not_called()

    @pytest.mark.parametrize("waiting", ["processing", "pick"])
    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_pending_song_still_in_the_pipeline_is_held(
        self, mock_get_instance, mock_broadcast, client, waiting
    ):
        mock_karaoke = MagicMock()
        mock_karaoke.song_manager.get_pipeline_state.return_value = "pending"
        mock_karaoke.queue_hold.add_outcome.return_value = waiting
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_karaoke.queue_manager.enqueue.return_value = [True, "Song added"]
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        assert response.status_code == 200
        assert json.loads(response.data)["success"] == [True, "Song added"]
        mock_karaoke.queue_hold.add_outcome.assert_called_once_with("/songs/test.mp4", "pending")
        mock_karaoke.queue_manager.enqueue.assert_called_once_with(
            "/songs/test.mp4", "Alice", waiting=waiting
        )
        mock_karaoke.queue_hold.settle.assert_called_once_with("/songs/test.mp4")

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_refused_hold_is_not_settled(self, mock_get_instance, mock_broadcast, client):
        mock_karaoke = MagicMock()
        mock_karaoke.song_manager.get_pipeline_state.return_value = "pending"
        mock_karaoke.queue_hold.add_outcome.return_value = "processing"
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_karaoke.queue_manager.enqueue.return_value = [False, "Song is already in the queue"]
        mock_get_instance.return_value = mock_karaoke

        client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        mock_karaoke.queue_hold.settle.assert_not_called()

    @pytest.mark.parametrize("shown", [True, False])
    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_refusal_says_whether_guests_see_the_song_queued(
        self, mock_get_instance, mock_broadcast, client, shown
    ):
        mock_karaoke = MagicMock()
        mock_karaoke.queue_hold.add_outcome.return_value = "ready"
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_karaoke.queue_manager.enqueue.return_value = [False, "No"]
        mock_karaoke.queue_manager.shows_as_queued.return_value = shown
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        assert json.loads(response.data)["already_queued"] is shown

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_a_song_that_finishes_between_the_check_and_the_hold_is_released(
        self, mock_get_instance, mock_broadcast, app, client, tmp_path
    ):
        """Processing finishes after the Add read "pending": its event found no held item."""
        Babel(app)  # the real QueueManager translates its messages
        events = EventSystem()
        queue_manager = QueueManager(
            preferences=PreferenceManager(config_file_path=str(tmp_path / "config.ini")),
            events=events,
        )
        library_tools = MagicMock()
        library_tools.is_waiting_for_pick.return_value = False
        library_tools.is_busy.return_value = True
        mock_karaoke = MagicMock()
        mock_karaoke.song_manager.get_pipeline_state.side_effect = ["pending", "ready"]
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_karaoke.queue_manager = queue_manager
        mock_karaoke.queue_hold = QueueHold(
            queue_manager, events, library_tools, mock_karaoke.song_manager, MagicMock()
        )
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        assert response.status_code == 200
        [item] = queue_manager.queue
        assert (item["file"], item["waiting"]) == ("/songs/test.mp4", None)

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_failed_song_rejected_with_409(self, mock_get_instance, mock_broadcast, client):
        mock_karaoke = MagicMock()
        mock_karaoke.song_manager.get_pipeline_state.return_value = "failed"
        mock_karaoke.queue_hold.add_outcome.return_value = "refused"
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        assert response.status_code == 409
        data = json.loads(response.data)
        assert data["success"] is False
        assert "failed" in data["error"]
        mock_karaoke.queue_manager.enqueue.assert_not_called()

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_ready_song_accepted(self, mock_get_instance, mock_broadcast, client):
        mock_karaoke = MagicMock()
        mock_karaoke.song_manager.get_pipeline_state.return_value = "ready"
        mock_karaoke.queue_hold.add_outcome.return_value = "ready"
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_karaoke.queue_manager.enqueue.return_value = [True, "Song added"]
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] == [True, "Song added"]
        mock_karaoke.queue_manager.enqueue.assert_called_once_with(
            "/songs/test.mp4", "Alice", waiting=None
        )

    @patch("pikaraoke.routes.queue.broadcast_event")
    @patch("pikaraoke.routes.queue.get_karaoke_instance")
    def test_skipped_song_accepted(self, mock_get_instance, mock_broadcast, client):
        mock_karaoke = MagicMock()
        mock_karaoke.song_manager.get_pipeline_state.return_value = "skipped"
        mock_karaoke.queue_hold.add_outcome.return_value = "ready"
        mock_karaoke.song_manager.filename_from_path.return_value = "Test Song"
        mock_karaoke.queue_manager.enqueue.return_value = [True, "Song added"]
        mock_get_instance.return_value = mock_karaoke

        response = client.get("/enqueue?song=/songs/test.mp4&user=Alice")

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] == [True, "Song added"]
        mock_karaoke.queue_manager.enqueue.assert_called_once()
