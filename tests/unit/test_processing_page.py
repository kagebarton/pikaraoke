"""Render tests for the Processing page: what an admin is handed, and the one line a guest gets.

A Flask app with the real templates and the processing, library and song-info
blueprints. The page's rows are drawn by its script from ``/processing/status``,
so these tests look at the page's markup and at the JSON the script reads.
"""

import json
import os
import re
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

import pikaraoke
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.pipeline_tracker import PipelineTracker
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.routes.admin import admin_bp
from pikaraoke.routes.library import library_bp
from pikaraoke.routes.processing import processing_bp
from pikaraoke.routes.song_info import song_info_bp

ROUTE_PREFIX = "pikaraoke.routes.processing"

# Endpoints base.html and the page's script resolve that these blueprints don't provide.
_STUB_ENDPOINTS = ("home.home", "queue.queue", "search.search", "files.browse", "info.info")
_STUB_RULES = {"files.delete_file": "/files/delete"}

SONG = "/songs/Library Song---abcdefghijk.mp4"


@pytest.fixture
def env():
    pkg_dir = os.path.dirname(pikaraoke.__file__)
    app = Flask(
        __name__,
        template_folder=os.path.join(pkg_dir, "templates"),
        static_folder=os.path.join(pkg_dir, "static"),
    )
    app.secret_key = "test"
    for blueprint in (admin_bp, processing_bp, library_bp, song_info_bp):
        app.register_blueprint(blueprint)
    for endpoint in _STUB_ENDPOINTS:
        app.add_url_rule(f"/__stub/{endpoint}", endpoint=endpoint, view_func=lambda *a, **k: "")
    for endpoint, rule in _STUB_RULES.items():
        app.add_url_rule(rule, endpoint=endpoint, view_func=lambda *a, **k: "")
    Babel(app)
    app.jinja_env.globals.update(
        filename_from_path=SongManager.filename_from_path, url_escape=quote
    )

    processing = MagicMock()
    processing.get_active_job.return_value = None
    processing.get_active_phase.return_value = None
    processing.get_active_elapsed_s.return_value = None
    processing.pending_jobs = []
    download = MagicMock()
    download.active_url = None
    tracker = PipelineTracker(
        download_manager=download,
        processing_manager=processing,
        song_manager=MagicMock(),
        events=EventSystem(),
    )
    karaoke = MagicMock()
    karaoke.pipeline_tracker = tracker
    karaoke.preferences.get.return_value = "PiKaraoke"
    return app, karaoke


def get(env, path, *, admin):
    app, karaoke = env
    # The page takes `admin` from admin_bp's context processor, the routes from their own import.
    with patch(f"{ROUTE_PREFIX}.get_karaoke_instance", return_value=karaoke), patch(
        f"{ROUTE_PREFIX}.is_admin", return_value=admin
    ), patch("pikaraoke.routes.admin.is_admin", return_value=admin):
        return app.test_client().get(path)


class TestProcessingPage:
    def test_an_admin_gets_the_jobs_and_library_tools_tabs(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'data-tab="jobs"' in body and 'data-tab="tools"' in body
        for chip in ("all", "active", "attention", "finished"):
            assert f'data-filter="{chip}"' in body
        assert 'id="pr-now"' in body and 'id="pr-clear"' in body

    def test_the_jobs_tab_note_shows_only_when_there_are_rows_to_tap(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert '<li id="pr-jobs-tab" class="is-active" data-tab="jobs">' in body
        assert "Tap a row to open its details and actions." in body
        assert "$('#pr-jobs-tab').toggleClass('has-tip', !!(listed.length || showNow));" in body

    def test_the_library_tab_opens_the_song_lists_in_place(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        lists = ("behind", "poor", "no_lyrics", "all") + (
            "caption",
            "movie",
            "lrc",
            "lrc_auto",
            "genius",
            "custom",
            "no_timed_source",
        )
        for name in lists:
            assert f'<button type="button" class="pr-link" data-list="{name}"' in body
            assert f'data-count="{name}"' in body
        assert body.count('class="pr-link" data-list=') == len(lists)
        assert 'href="/library/songs' not in body

    def test_the_library_tab_groups_the_lists_by_lyric_source_under_their_own_header(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        by_source = body[body.index("By lyric source") :]
        for name in ("caption", "movie", "lrc", "lrc_auto", "genius", "custom", "no_timed_source"):
            assert f'data-list="{name}"' in by_source
        assert 'data-list="all"' not in by_source
        assert "Cue align times each line from a timed source." in body

    def test_the_automatic_lrclib_list_follows_the_hand_picked_one(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert body.index('data-list="lrc"') < body.index('data-list="lrc_auto"')
        assert "LRCLIB (auto) · cue align" in body

    def test_the_source_lists_name_their_source_as_the_job_rows_do(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        for heading in ("YouTube captions · cue align", "Custom lyrics · joint"):
            assert heading in body

    def test_a_job_row_names_its_lyric_source_by_origin_as_song_info_does(self, env):
        """The row's method is ``<origin>+<route>``; the script looks its origin up here."""
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        sources = json.loads(re.search(r"lyricSources: (\{.*?\}),\n", body).group(1))
        assert sources == {
            "genius": "Genius",
            "custom": "Custom lyrics",
            "movie_srt": "Movie subtitles",
            "lrclib_srt": "LRCLIB",
            "lrclib_auto_srt": "LRCLIB (auto)",
            "srt": "YouTube captions",
        }

    def test_a_job_row_that_timed_an_edit_names_its_source_as_song_info_does(self, env):
        """The row says ``edited``; the script then reads the origin from the edited map."""
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        sources = json.loads(re.search(r"lyricSourcesEdited: (\{.*?\}),\n", body).group(1))
        assert sources == {
            "genius": "Genius (edited)",
            "custom": "Custom lyrics (edited)",
            "movie_srt": "Movie subtitles (edited)",
            "lrclib_srt": "LRCLIB (edited)",
            "lrclib_auto_srt": "LRCLIB (auto, edited)",
            "srt": "YouTube captions (edited)",
        }
        assert "lyricLabel(row.lyric_method, row.edited)" in body
        assert "row.lyric_method, row.edited," in body

    def test_a_song_row_in_a_list_links_to_song_info_and_to_repair(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "'pr-song-main no-spa'" in body and "row.info_url" in body
        assert "'pr-song-repair no-spa', T.repair" in body and "row.repair_url" in body

    def test_the_library_tab_offers_the_three_bulk_runs_with_their_counts(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        for mode, count in (("stale", "behind"), ("all", "all"), ("reset", "all")):
            button = body[body.index(f'data-mode="{mode}"') :].split("</button>")[0]
            assert f'data-count="{count}"' in button and "disabled" in button
        assert "Regen jobs wait behind new downloads." in body
        assert "Each song's lyric files are backed up first." in body

    def test_the_tab_is_read_from_the_url_before_the_spa_drops_the_hash(self, env):
        """spa-navigation.js rewrites the URL without its hash when it starts, before the
        page's ready handler runs, so a link to /processing#tools must be read at once."""
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "var firstTab = window.location.hash.replace('#', '');" in body
        assert "showTab(firstTab)" in body
        assert "showTab(window.location.hash" not in body

    def test_the_library_tab_has_a_banner_for_an_open_run_with_an_in_place_discard(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'id="pr-run-banner"' in body and 'id="pr-run-continue"' in body
        assert 'href="/library/run"' in body
        assert 'id="pr-run-confirm"' in body and "Discard this run and its picks?" in body

    def test_the_library_tab_has_the_add_playlist_card_that_waits_for_a_link(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'id="pr-playlist-url"' in body and 'type="url"' in body
        button = body[body.index('id="pr-playlist-check"') :].split("</button>")[0]
        assert "disabled" in button and "Check playlist" in button
        assert '"/library/playlist"' in body

    def test_a_row_waiting_for_a_pick_has_a_tag_and_a_way_to_the_pick_page(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert '"Needs a pick"' in body and '"Pick lyrics"' in body
        assert '"/library/picks"' in body
        assert "if (has('pick'))" in body
        assert "needspick: 'is-warning is-light'" in body

    def test_a_waiting_for_a_pick_row_shows_the_servers_words_not_its_own(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "if (row.state === 'needs_pick') return escapeHtml(row.subline);" in body
        # The source and reason words live in routes/library.py only.
        for gone in ("sources:", "reasons:", "T.sources", "T.reasons", "caption too sparse"):
            assert gone not in body

    def test_the_page_takes_fill_from_the_shared_file(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        tag = '<script src="/static/library-pages.js"></script>'
        assert tag in body and body.index(tag) < body.index("var T = {")
        assert "function fill(" not in body
        assert "var fill = libraryPages.fill;" in body

    def test_the_banner_says_ready_to_queue_once_every_pick_is_made(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "(run.to_pick - run.picked > 0 ? T.runPicks : T.runReady)" in body

    def test_a_guest_who_has_the_address_still_opens_the_page_without_the_nav_icon(self, env):
        guest = get(env, "/processing", admin=False)
        admin = get(env, "/processing", admin=True)

        assert guest.status_code == 200
        assert 'id="processing"' not in guest.get_data(as_text=True)
        assert 'id="processing"' in admin.get_data(as_text=True)

    def test_a_guest_who_has_the_address_gets_one_line_and_nothing_else(self, env):
        response = get(env, "/processing", admin=False)
        body = response.get_data(as_text=True)

        assert response.status_code == 200
        assert (
            "This page is for the host. Your songs show on Queue while they are prepared." in body
        )
        assert "data-tab=" not in body and "data-filter=" not in body
        assert 'id="pr-rows"' not in body and 'id="pr-tools"' not in body
        assert "library-pages.js" not in body and "var T = {" not in body
        assert "/processing/" not in body and "/library/" not in body

    def test_the_page_script_has_no_window_confirm_and_no_tiling_code(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "window.confirm" not in body
        assert "tiling" not in body
        assert "reverse()" not in body

    def test_the_script_rebinds_its_handlers_and_socket_listener_for_the_spa(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "$(document).off('.processing')" in body
        assert "window.socket.off('pipeline_updated')" in body

    def test_a_confirm_closes_when_the_server_stops_offering_its_action(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "pruneState(allRows());" in body
        assert "if (state.confirming[key] && !offers(row, state.confirming[key]))" in body
        assert "if (offers(row, 'delete'))" in body

    def test_the_poor_list_label_shows_one_percent_sign(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "Looks poor: 15% or more" in body

    def test_the_poor_list_label_follows_the_rule(self, env):
        with patch(f"{ROUTE_PREFIX}.POOR_GUESSED_SHARE", 0.2):
            body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "Looks poor: 20% or more" in body


class TestStatusJson:
    @staticmethod
    def queue_regen(karaoke, path=SONG):
        karaoke.pipeline_tracker._events.emit(
            "regen_queued", {"song_path": path, "label": "Regenerate", "job": MagicMock()}
        )
        karaoke.pipeline_tracker._processing_manager.pending_jobs = [path]

    def test_an_admin_reads_the_regen_row_with_its_group_and_position(self, env):
        _, karaoke = env
        self.queue_regen(karaoke)

        [row] = json.loads(get(env, "/processing/status", admin=True).get_data(as_text=True))

        assert (row["kind"], row["label"], row["group"], row["position"]) == (
            "regen",
            "Regenerate",
            "active",
            1,
        )

    def test_a_guest_reads_no_rows_not_even_their_own_download(self, env):
        _, karaoke = env
        self.queue_regen(karaoke)
        karaoke.pipeline_tracker._events.emit(
            "download_queued",
            {
                "title": "Mine",
                "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "user": "Sue",
            },
        )

        rows = json.loads(get(env, "/processing/status", admin=False).get_data(as_text=True))

        assert rows == []
        assert (
            len(json.loads(get(env, "/processing/status", admin=True).get_data(as_text=True))) == 2
        )
