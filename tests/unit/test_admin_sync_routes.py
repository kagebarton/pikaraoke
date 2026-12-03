"""Force Sync routes: admin-only, preview counts and the forced start."""

from unittest.mock import MagicMock, patch

import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

from pikaraoke.lib.library_scanner import ScanPreview
from pikaraoke.routes.admin import admin_bp


@pytest.fixture
def client():
    app = Flask(__name__)
    app.register_blueprint(admin_bp)
    Babel(app)
    return app.test_client()


@pytest.fixture
def karaoke():
    k = MagicMock()
    k.preview_library_sync.return_value = ScanPreview(on_disk=240, new=0, moved=3, missing=12)
    k.sync_library.return_value = True
    with patch("pikaraoke.routes.admin.get_karaoke_instance", return_value=k):
        yield k


@pytest.mark.parametrize(
    "method, url", [("get", "/sync_library/preview"), ("post", "/force_sync_library")]
)
def test_a_guest_cannot_use_the_force_sync_routes(client, karaoke, method, url):
    with patch("pikaraoke.routes.admin.is_admin", return_value=False):
        resp = getattr(client, method)(url)

    assert resp.status_code == 403
    karaoke.sync_library.assert_not_called()
    karaoke.preview_library_sync.assert_not_called()


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
def test_the_preview_returns_the_counts(_admin, client, karaoke):
    resp = client.get("/sync_library/preview")

    assert resp.get_json() == {"on_disk": 240, "new": 0, "moved": 3, "missing": 12}


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
def test_force_sync_starts_a_forced_sync(_admin, client, karaoke):
    resp = client.post("/force_sync_library")

    assert resp.get_json() == {"status": "started"}
    karaoke.sync_library.assert_called_once_with(force=True)


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
def test_force_sync_while_syncing_says_so(_admin, client, karaoke):
    karaoke.sync_library.return_value = False

    resp = client.post("/force_sync_library")

    assert resp.get_json() == {"status": "already_syncing"}


@patch("pikaraoke.routes.admin.is_admin", return_value=True)
def test_force_sync_is_not_a_get(_admin, client, karaoke):
    assert client.get("/force_sync_library").status_code == 405
