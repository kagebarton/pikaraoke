"""Tests for preference routes — broadcast on change and reset."""

from unittest.mock import MagicMock, patch

import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.routes.preferences import preferences_bp

ROUTE_PREFIX = "pikaraoke.routes.preferences"


@pytest.fixture
def app():
    test_app = Flask(__name__)
    test_app.secret_key = "test"
    test_app.register_blueprint(preferences_bp)
    return test_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def route_mocks():
    """Patch all external dependencies used by preference routes."""
    with (
        patch(f"{ROUTE_PREFIX}.get_karaoke_instance") as mock_get_instance,
        patch(f"{ROUTE_PREFIX}.is_admin", return_value=True),
        patch(f"{ROUTE_PREFIX}.broadcast_event") as mock_broadcast,
    ):
        mock_k = MagicMock()
        mock_get_instance.return_value = mock_k
        yield {
            "karaoke": mock_k,
            "broadcast": mock_broadcast,
        }


class TestCropBlackBars:
    def test_the_setting_is_stored_and_reads_back_as_on(self, app, client, route_mocks, tmp_path):
        Babel(app)  # PreferenceManager.set words its answer through gettext
        prefs = PreferenceManager(str(tmp_path / "config.ini"))
        route_mocks["karaoke"].preferences = prefs
        assert prefs.get_or_default("auto_crop_bars") is False

        resp = client.get("/change_preferences?pref=auto_crop_bars&val=True")

        assert resp.status_code == 200
        assert prefs.get_or_default("auto_crop_bars") is True
        assert PreferenceManager(str(tmp_path / "config.ini")).get_or_default("auto_crop_bars")


class TestChangePreferencesBroadcast:
    """Tests that change_preferences broadcasts Socket.IO events."""

    def test_broadcasts_preferences_update_on_success(self, client, route_mocks):
        route_mocks["karaoke"].preferences.set.return_value = (True, "Success")

        client.get("/change_preferences?pref=volume&val=0.5")

        route_mocks["broadcast"].assert_any_call(
            "preferences_update", {"key": "volume", "value": "0.5"}
        )

    def test_does_not_broadcast_on_failure(self, client, route_mocks):
        route_mocks["karaoke"].preferences.set.return_value = (False, "Error")

        client.get("/change_preferences?pref=volume&val=0.5")

        route_mocks["broadcast"].assert_not_called()


class TestChangePreferencesRefreshesTheTv:
    """The TV redraws at once for a setting it draws from, and is left alone for any other."""

    @pytest.mark.parametrize(
        "pref",
        [
            "hide_url",
            "show_wifi_qr",
            "hide_now_playing_overlay",
            "hide_clock",
            "overlay_scale",
            "overlay_margin",
        ],
    )
    def test_overlay_settings_refresh_the_overlay(self, client, route_mocks, pref):
        route_mocks["karaoke"].preferences.set.return_value = (True, "Success")

        client.get(f"/change_preferences?pref={pref}&val=20")

        route_mocks["karaoke"].playback_controller.refresh_overlays.assert_called_once_with()

    def test_other_settings_do_not(self, client, route_mocks):
        route_mocks["karaoke"].preferences.set.return_value = (True, "Success")

        client.get("/change_preferences?pref=volume&val=0.5")

        route_mocks["karaoke"].playback_controller.refresh_overlays.assert_not_called()

    def test_a_failed_save_does_not(self, client, route_mocks):
        route_mocks["karaoke"].preferences.set.return_value = (False, "Error")

        client.get("/change_preferences?pref=overlay_margin&val=20")

        route_mocks["karaoke"].playback_controller.refresh_overlays.assert_not_called()


class TestChangePreferencesRefreshesNormalization:
    """The song playing now takes the new gain at once, for the target and for the switch."""

    @pytest.mark.parametrize(
        ("pref", "val"), [("loudness_target", "-20"), ("normalize_audio", "True")]
    )
    def test_the_playing_song_gets_the_new_gain(self, client, route_mocks, pref, val):
        route_mocks["karaoke"].preferences.set.return_value = (True, "Success")

        client.get(f"/change_preferences?pref={pref}&val={val}")

        route_mocks["karaoke"].playback_controller.refresh_normalization.assert_called_once_with()

    def test_other_settings_do_not(self, client, route_mocks):
        route_mocks["karaoke"].preferences.set.return_value = (True, "Success")

        client.get("/change_preferences?pref=volume&val=0.5")

        route_mocks["karaoke"].playback_controller.refresh_normalization.assert_not_called()

    def test_a_failed_save_does_not(self, client, route_mocks):
        route_mocks["karaoke"].preferences.set.return_value = (False, "Error")

        client.get("/change_preferences?pref=loudness_target&val=-20")

        route_mocks["karaoke"].playback_controller.refresh_normalization.assert_not_called()

    def test_a_reset_puts_the_default_gain_back(self, client, route_mocks):
        route_mocks["karaoke"].preferences.reset_all.return_value = (True, "Success")

        client.get("/clear_preferences", follow_redirects=False)

        route_mocks["karaoke"].playback_controller.refresh_normalization.assert_called_once_with()


class TestChangingTheHideSetting:
    """Phones hold the old masks (or the real titles), so they fetch again; the TV redraws."""

    def test_it_redraws_the_tv_tells_the_queue_page_and_sends_now_playing(
        self, client, route_mocks
    ):
        k = route_mocks["karaoke"]
        k.preferences.set.return_value = (True, "Success")

        client.get("/change_preferences?pref=random_hide&val=song")

        k.playback_controller.refresh_overlays.assert_called_once()
        route_mocks["broadcast"].assert_any_call("queue_update")
        k.update_now_playing_socket.assert_called_once()

    def test_another_setting_leaves_them_alone(self, client, route_mocks):
        k = route_mocks["karaoke"]
        k.preferences.set.return_value = (True, "Success")

        client.get("/change_preferences?pref=volume&val=0.5")

        k.update_now_playing_socket.assert_not_called()
        assert ("queue_update",) not in [c.args for c in route_mocks["broadcast"].call_args_list]


class TestClearPreferencesBroadcast:
    """Tests that clear_preferences broadcasts Socket.IO events."""

    def test_broadcasts_reset_on_success(self, client, route_mocks):
        route_mocks["karaoke"].preferences.reset_all.return_value = (True, "Success")

        client.get("/clear_preferences", follow_redirects=False)

        route_mocks["broadcast"].assert_called_once_with(
            "preferences_reset", PreferenceManager.DEFAULTS
        )

    def test_does_not_broadcast_on_reset_failure(self, client, route_mocks):
        route_mocks["karaoke"].preferences.reset_all.return_value = (False, "Error")

        client.get("/clear_preferences", follow_redirects=False)

        route_mocks["broadcast"].assert_not_called()
