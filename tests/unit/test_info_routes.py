"""Render test for the /info (settings) page.

Guards the contract between the info route and info.html. C38 reworked the
route's render context (dropping the legacy bg-music/score-phrase/avsync vars
and adding the fork's audio-device/subtitle-delay/vocal-volume/genius controls),
but info.html lagged behind referencing the dropped vars, which 500'd /info with
an UndefinedError. A render test pins the template to the context the route
actually passes.
"""

import os
import re
from html.parser import HTMLParser
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import psutil
import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

import pikaraoke
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.routes.admin import admin_bp
from pikaraoke.routes.info import info_bp

# Endpoints base.html and info.html resolve via url_for; stub the ones not on
# info_bp so url_for succeeds without registering every real blueprint.
_STUB_ENDPOINTS = (
    "home.home",
    "queue.queue",
    "search.search",
    "files.browse",
    "processing.processing",
    "preferences.change_preferences",
    "preferences.clear_preferences",
)

_PREF_DEFAULTS = {
    "volume": 0.85,
    "vocal_volume": 0.4,
    "subtitle_delay": 0.0,
    "subtitle_scale": 1.0,
    "subtitle_pos_offset": 0,
    "audio_delay": 0.0,
    "audio_device": "auto",
    "blocked_processing_words": "",
    "overlay_scale": 1.0,
    "overlay_margin": 16,
    "loudness_target": -24.0,
    "auto_crop_bars": False,
}


@pytest.fixture
def app():
    pkg_dir = os.path.dirname(pikaraoke.__file__)
    test_app = Flask(
        __name__,
        template_folder=os.path.join(pkg_dir, "templates"),
        static_folder=os.path.join(pkg_dir, "static"),
    )
    test_app.config["ADMIN_PASSWORD"] = None  # admin_bp's context processor reads it
    test_app.register_blueprint(info_bp)
    test_app.register_blueprint(admin_bp)  # gives the page its `admin` flag
    for endpoint in _STUB_ENDPOINTS:
        test_app.add_url_rule(
            f"/__stub/{endpoint}", endpoint=endpoint, view_func=lambda *a, **k: ""
        )
    Babel(test_app)
    test_app.jinja_env.globals.update(
        filename_from_path=SongManager.filename_from_path, url_escape=quote
    )
    return test_app


@pytest.fixture
def client(app):
    return app.test_client()


def _mock_karaoke():
    k = MagicMock()
    k.url = "http://pikaraoke.local"
    k.platform = "linux"
    k.os_version = "Linux 6.0"
    k.ffmpeg_version = "6.0"
    k.youtubedl_version = "2024.01.01"
    k.is_transpose_enabled = True
    k.is_raspberry_pi = False
    k.hide_notifications = False
    k.hide_clock = False
    k.hide_url = False
    k.hide_now_playing_overlay = False
    k.song_countdown = 3
    k.normalize_audio = True
    k.high_quality = False
    k.limit_user_songs_by = 0
    k.random_min_views = 100_000_000
    k.random_hide = "show"
    k.enable_fair_queue = True
    k.temp_dir = "/tmp/pik"
    k.preferences.get_or_default.side_effect = lambda key, *a: _PREF_DEFAULTS[key]
    k.preferences.get.side_effect = lambda key, default=None: {
        "preferred_language": "en",
        "genius_token": "",
    }.get(key, default)
    k.mpv_controller.list_audio_devices.return_value = [
        {"name": "auto", "description": "Autoselect device"}
    ]
    return k


@pytest.fixture
def get_info(client):
    """Fetch /info as the admin or a guest; returns the page body."""

    def fetch(
        *,
        admin: bool = True,
        password: str | None = "secret",
        karaoke=None,
        platform: str = "linux",
    ):
        k = karaoke or _mock_karaoke()
        with (
            patch("pikaraoke.routes.info.get_platform", return_value=platform),
            patch("pikaraoke.routes.admin.is_admin", return_value=admin),
            patch("pikaraoke.routes.info.get_admin_password", return_value=password),
            patch("pikaraoke.routes.info.get_site_name", return_value="PiKaraoke"),
            patch("pikaraoke.routes.info.get_karaoke_instance", return_value=k),
        ):
            resp = client.get("/info")
        assert resp.status_code == 200
        return resp.get_data(as_text=True)

    return fetch


def test_info_renders(get_info):
    """/info renders against the route's actual context (regression: was 500)."""
    body = get_info()

    # The fork's settings controls the reworked context drives.
    assert "pref-audio-device" in body
    assert "subtitle_delay" in body
    assert "vocal_volume" in body
    assert "genius" in body.lower()
    assert "hide_clock" in body  # clock toggle (no longer a separate page)

    # Sync now and Force sync live in Processing's Library tools, Files pill.
    for gone in (
        "sync-library-btn",
        "force-sync-library-btn",
        "library-song-count",
        "sync_started",
    ):
        assert gone not in body
    assert "Song Library" not in body and "library_stats" not in body


class _SettingFields(HTMLParser):
    """Every `data-pref` control on the page: its attributes and the row's classes."""

    def __init__(self):
        super().__init__()
        self.fields: dict[str, dict] = {}
        self._row_classes = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div" and "ip-row" in attrs.get("class", "").split():
            self._row_classes = attrs["class"]
        if "data-pref" in attrs:
            self.fields[attrs["data-pref"]] = {**attrs, "row": self._row_classes.split()}


def setting_fields(html: str) -> dict[str, dict]:
    parser = _SettingFields()
    parser.feed(html)
    return parser.fields


def test_info_overlay_inputs_carry_the_ranges_the_tv_clamps_to(get_info):
    fields = setting_fields(get_info())

    scale, margin = fields["overlay_scale"], fields["overlay_margin"]
    assert (scale["min"], scale["max"]) == ("0.5", "2")
    assert (margin["min"], margin["max"]) == ("0", "40")
    assert margin["value"] == margin["data-start-value"] == "16"


def test_info_loudness_target_input_carries_the_range_the_player_holds_it_to(get_info):
    target = setting_fields(get_info())["loudness_target"]

    assert (target["min"], target["max"], target["step"]) == ("-30", "-20", "1")
    assert target["value"] == target["data-start-value"] == "-24.0"


# Group to the settings it holds, in the order the page shows them.
_GROUPS = {
    "audio": [
        "volume",
        "vocal_volume",
        "normalize_audio",
        "loudness_target",
        "audio_delay",
        "audio_device",
    ],
    "subtitles": ["subtitle_delay", "subtitle_scale", "subtitle_pos_offset"],
    "display": [
        "hide_notifications",
        "hide_clock",
        "auto_crop_bars",
        "hide_url",
        "hide_now_playing_overlay",
        "overlay_scale",
        "overlay_margin",
    ],
    "queue": ["song_countdown", "enable_fair_queue", "limit_user_songs_by"]
    + ["random_min_views", "random_hide"],
    "advanced": [
        "high_quality",
        "preferred_language",
        "temp_dir",
        "blocked_processing_words",
        "genius_token",
    ],
}


def test_info_every_preference_appears_once_in_its_group(get_info):
    settings = panel_html(get_info(), "settings")

    pills = re.findall(r'data-pill="(\w+)" aria-pressed', settings)
    assert pills == list(_GROUPS)
    cards = re.split(r'<div class="si-card ip-group[^"]*" data-pill="(\w+)"', settings)[1:]
    for group, card in zip(cards[::2], cards[1::2]):
        assert re.findall(r'data-pref="(\w+)"', card) == _GROUPS[group]
    assert cards[::2] == list(_GROUPS)
    assert len(re.findall(r'data-pref="', settings)) == 26
    assert 'class="si-card ip-group" data-pill="audio"' in settings  # Audio is open on load


@pytest.mark.parametrize("normalize", [True, False])
def test_info_target_loudness_is_disabled_while_normalize_is_off(get_info, normalize):
    k = _mock_karaoke()
    k.normalize_audio = normalize
    fields = setting_fields(get_info(karaoke=k))

    target = fields["loudness_target"]
    assert ("disabled" in target) is (not normalize)
    assert ("is-off" in target["row"]) is (not normalize)
    assert ("checked" in fields["normalize_audio"]) is normalize


@pytest.mark.parametrize("on", [True, False])
def test_info_crop_black_bars_row_shows_its_note_and_the_saved_choice(get_info, on):
    k = _mock_karaoke()
    k.preferences.get_or_default.side_effect = lambda key, *a: {
        **_PREF_DEFAULTS,
        "auto_crop_bars": on,
    }[key]
    body = get_info(karaoke=k)
    field = setting_fields(body)["auto_crop_bars"]

    assert ("checked" in field) is on
    assert "Crop black bars" in body
    assert "Zooms in on videos that have black bars" in body


@pytest.mark.parametrize("saved", [100_000_000, 300_000_000, 1_000_000_000])
def test_info_random_songs_dropdown_shows_the_saved_choice(get_info, saved):
    k = _mock_karaoke()
    k.random_min_views = saved
    body = get_info(karaoke=k)

    select = re.search(r'<select id="pref-random-min-views".*?</select>', body, re.S).group(0)
    assert re.findall(r'<option value="(\d+)"', select) == ["100000000", "300000000", "1000000000"]
    assert re.findall(r'<option value="(\d+)" selected', select) == [str(saved)]
    assert f'data-start-value="{saved}"' in select


@pytest.mark.parametrize("saved", ["show", "song", "song_and_singer"])
def test_info_hide_random_dropdown_shows_the_saved_choice(get_info, saved):
    k = _mock_karaoke()
    k.random_hide = saved
    body = get_info(karaoke=k)

    select = re.search(r'<select id="pref-random-hide".*?</select>', body, re.S).group(0)
    assert re.findall(r'<option value="(\w+)"', select) == ["show", "song", "song_and_singer"]
    assert re.findall(r'<option value="(\w+)" selected', select) == [saved]


def test_info_guest_sees_only_the_share_card_and_login(get_info):
    body = get_info(admin=False)

    assert "http://pikaraoke.local" in body
    assert re.search(r'<form[^>]*action="/auth"', body)
    assert 'name="admin_password"' in body
    assert 'data-pref="' not in body
    assert 'role="tablist"' not in body
    assert "/quit" not in body


def test_info_admin_has_no_login_form(get_info):
    body = get_info(admin=True)

    assert "http://pikaraoke.local" in body
    assert 'name="admin_password"' not in body


def test_info_has_no_qr_image(get_info):
    body = get_info()

    assert "<img" not in body
    assert "qrcode" not in body


def panel_html(body: str, name: str) -> str:
    """The markup of one Info tab panel, up to the next panel or the end of the page."""
    match = re.search(rf'id="tab-{name}".*?(?=class="ip-panel|\Z)', body, re.S)
    assert match, f"no panel tab-{name}"
    return match.group(0)


def test_info_admin_tabs_hold_their_sections(get_info):
    body = get_info(admin=True)

    tablist = re.search(r'role="tablist".*?</ul>', body, re.S).group(0)
    assert re.findall(r'data-tab="(\w+)"', tablist) == ["settings", "system", "power"]
    assert 'data-pref="volume"' in panel_html(body, "settings")
    assert "/update_ytdl" in panel_html(body, "system")
    assert "/quit" in panel_html(body, "power")
    assert "/quit" not in panel_html(body, "settings") + panel_html(body, "system")
    assert "/update_ytdl" not in panel_html(body, "settings") + panel_html(body, "power")
    assert 'data-pref="' not in panel_html(body, "system") + panel_html(body, "power")


@pytest.fixture
def get_stats(client):
    """Fetch /info/stats with psutil mocked; returns the response."""

    def fetch(*, admin: bool = True, cpu=12.5, cpu_error: Exception | None = None):
        k = _mock_karaoke()
        k.download_path = "/songs"
        disk = MagicMock(percent=61.2, free=412.34 * 1024**3)
        with (
            patch("pikaraoke.routes.info.is_admin", return_value=admin),
            patch("pikaraoke.routes.info.get_karaoke_instance", return_value=k),
            patch("pikaraoke.routes.info.psutil") as ps,
        ):
            ps.Error = psutil.Error
            ps.cpu_percent.side_effect = cpu_error
            ps.cpu_percent.return_value = cpu
            ps.virtual_memory.return_value = MagicMock(percent=48.0)
            ps.disk_usage.return_value = disk
            resp = client.get("/info/stats")
            return resp, ps

    return fetch


def test_info_stats_answers_numbers(get_stats):
    resp, ps = get_stats()

    assert resp.get_json() == {"cpu": 12.5, "memory": 48.0, "disk": 61.2, "disk_free_gb": 412.3}
    ps.disk_usage.assert_called_once_with("/songs")


def test_info_stats_cpu_unreadable_answers_null(get_stats):
    resp, _ = get_stats(cpu_error=psutil.AccessDenied())

    assert resp.status_code == 200
    data = resp.get_json()
    assert data["cpu"] is None
    assert data["memory"] == 48.0


def test_info_stats_refuses_a_guest(get_stats):
    resp, ps = get_stats(admin=False)

    assert resp.status_code == 403
    ps.disk_usage.assert_not_called()


@pytest.mark.parametrize("transpose", [True, False])
def test_info_system_notes_missing_rubberband(get_info, transpose):
    k = _mock_karaoke()
    k.is_transpose_enabled = transpose

    system = panel_html(get_info(karaoke=k), "system")

    assert ("has no rubberband" in system) is (not transpose)


@pytest.mark.parametrize("pi", [True, False])
def test_info_expand_card_only_on_a_pi(get_info, pi):
    k = _mock_karaoke()
    k.is_raspberry_pi = pi

    system = panel_html(get_info(karaoke=k), "system")

    assert ("/expand_fs" in system) is pi


class _AskButtons(HTMLParser):
    """A tab's `data-ask` buttons by visible text: their attributes."""

    def __init__(self):
        super().__init__()
        self.buttons: dict[str, dict] = {}
        self._pending: dict | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "button" and "data-ask" in attrs:
            self._pending = attrs

    def handle_data(self, data):
        if self._pending is not None and data.strip():
            self.buttons[data.strip()] = self._pending
            self._pending = None


def ask_buttons(body: str, panel: str = "power") -> dict[str, dict]:
    parser = _AskButtons()
    parser.feed(panel_html(body, panel))
    return parser.buttons


def assert_confirms_open_in_the_body(body: str, buttons: dict[str, dict]) -> None:
    for button in buttons.values():
        assert button["data-ask-text"] and button["data-ask-label"]
        assert f'id="{button["aria-controls"]}"' in body


@pytest.mark.parametrize(
    "platform, pi, expected",
    [
        ("linux", False, ["Quit", "Reboot", "Shut down", "Clear preferences"]),
        ("windows", False, ["Quit", "Clear preferences"]),
        ("windows", True, ["Quit", "Reboot", "Shut down", "Clear preferences"]),
    ],
)
def test_info_power_buttons_follow_the_platform(get_info, platform, pi, expected):
    k = _mock_karaoke()
    k.is_raspberry_pi = pi

    body = get_info(karaoke=k, platform=platform)

    assert list(ask_buttons(body)) == expected


def test_info_power_confirms_point_at_their_routes(get_info):
    body = get_info()
    buttons = ask_buttons(body)

    assert {name: b["data-ask-url"] for name, b in buttons.items()} == {
        "Quit": "/quit",
        "Reboot": "/reboot",
        "Shut down": "/shutdown",
        "Clear preferences": "/__stub/preferences.clear_preferences",
    }
    assert_confirms_open_in_the_body(body, buttons)


def test_info_system_confirms_point_at_their_routes(get_info):
    k = _mock_karaoke()
    k.is_raspberry_pi = True
    body = get_info(karaoke=k)
    buttons = ask_buttons(body, "system")

    assert {name: b["data-ask-url"] for name, b in buttons.items()} == {
        "Update": "/update_ytdl",
        "Expand": "/expand_fs",
    }
    assert_confirms_open_in_the_body(body, buttons)


def test_info_has_no_browser_confirm(get_info):
    assert "window.confirm" not in get_info()


@pytest.mark.parametrize("password, logout", [(None, False), ("secret", True)])
def test_info_log_out_only_with_a_password(get_info, password, logout):
    power = panel_html(get_info(password=password), "power")

    assert ("/logout" in power) is logout
