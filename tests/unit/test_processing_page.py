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
from pikaraoke.pipeline.context import Phase
from pikaraoke.routes.admin import admin_bp
from pikaraoke.routes.library import library_bp
from pikaraoke.routes.processing import processing_bp
from pikaraoke.routes.song_info import song_info_bp

ROUTE_PREFIX = "pikaraoke.routes.processing"

# Endpoints base.html and the routes resolve that these blueprints don't provide.
_STUB_ENDPOINTS = (
    "home.home",
    "queue.queue",
    "search.search",
    "files.browse",
    "info.info",
    "batch_song_renamer.browse",
)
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
    app.config["SITE_NAME"] = "PiKaraoke"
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
    karaoke.is_syncing = False
    return app, karaoke


def get(env, path, *, admin):
    app, karaoke = env
    # The page takes `admin` from admin_bp's context processor, the routes from their own import.
    with patch(f"{ROUTE_PREFIX}.get_karaoke_instance", return_value=karaoke), patch(
        f"{ROUTE_PREFIX}.is_admin", return_value=admin
    ), patch("pikaraoke.routes.admin.is_admin", return_value=admin):
        return app.test_client().get(path)


LISTS = ("behind", "restored", "poor", "no_lyrics", "all") + (
    "caption",
    "movie",
    "lrc",
    "lrc_auto",
    "genius",
    "custom",
    "no_timed_source",
)


def list_row(body: str, name: str) -> str:
    """The markup of one Library tools list row, up to its (empty) song box."""
    start = body.index(f'<div class="sr-row pr-tool" data-list="{name}">')
    return body[start : body.index('<div class="pr-songs is-hidden"></div>', start)]


def section(body: str, heading: str) -> str:
    """The Library tools markup from one section header to the next."""
    start = body.index(f"<span>{heading}</span>")
    nxt = body.find('<div class="pr-sec', start)
    return body[start : nxt if nxt != -1 else len(body)]


class TestProcessingPage:
    def test_the_title_uses_the_site_name_every_other_page_uses(self, env):
        env[0].config["SITE_NAME"] = "Ken's Karaoke"
        body = get(env, "/processing", admin=True).get_data(as_text=True)
        assert "<title>Ken&#39;s Karaoke - Processing</title>" in body

    def test_an_admin_gets_the_jobs_and_library_tools_toggle_and_the_four_chips(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'data-tab="jobs"' in body and 'data-tab="tools"' in body
        for chip in ("all", "active", "attention", "finished"):
            assert f'data-filter="{chip}"' in body
        assert 'id="pr-now"' in body and 'id="pr-clear"' in body

    def test_the_toggle_and_the_chips_are_pinned_and_the_heading_is_not(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        pin = body[body.index('<div class="pin-top"') : body.index('<div id="pr-jobs">')]
        assert 'class="sr-toggle"' in pin and 'class="pr-chips"' in pin
        # the toggle's rule is phone-rows.css's, shared with Browse and the renamer
        assert "pr-toggle" not in body and ".sr-toggle {" not in body
        assert body.index("<h1>") < body.index('<div class="pin-top"')
        assert "<h1>" not in pin
        assert 'rel="stylesheet" href="/static/phone-rows.css"' in body

    def test_the_toggle_says_which_view_is_showing_and_is_no_longer_a_tab_strip(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert re.search(r'<button type="button" data-tab="jobs" aria-pressed="true">', body)
        assert re.search(r'<button type="button" data-tab="tools" aria-pressed="false">', body)
        assert "tabs" not in re.findall(r'class="([^"]*)"', body)
        assert "pr-jobs-tab" not in body and "Tap a row to open its details" not in body
        assert "$(this).attr('aria-pressed', String($(this).attr('data-tab') === name))" in body

    def test_the_chips_say_which_filter_is_showing(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'data-filter="all" aria-pressed="true"' in body
        # three chips, the toggle's tools, and the Files and Regenerate pills
        assert body.count('aria-pressed="false">') == 6
        assert "attr('aria-pressed', String(name === state.filter))" in body

    def test_the_library_tab_opens_the_song_lists_in_place(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        for name in LISTS:
            row = list_row(body, name)
            assert f'<span class="sr-num" data-count="{name}">' in row
            assert f'aria-labelledby="pr-t-{name}" aria-expanded="false"' in row
        assert body.count('class="sr-row pr-tool" data-list=') == len(LISTS)
        assert 'href="/library/songs' not in body
        assert "pr-link" not in body

    def test_a_list_row_has_its_count_in_a_slot_then_its_name_and_what_it_holds(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        expected = {
            "behind": ("Behind current version", "Made on older code"),
            "restored": ("Restored", "An older version put back"),
            "poor": ("Looks poor", "Many lines guessed"),
            "no_lyrics": ("No lyrics", "Words from what is heard"),
            "all": ("All songs", "The whole library"),
            "caption": ("YouTube captions", "Cue align"),
            "movie": ("Movie subtitles", "Cue align"),
            "lrc": ("LRCLIB", "Cue align"),
            "lrc_auto": ("LRCLIB (auto)", "Cue align"),
            "genius": ("Genius", "Joint"),
            "custom": ("Custom lyrics", "Joint"),
            "no_timed_source": ("No timed source", "Nothing to align to"),
        }
        assert set(expected) == set(LISTS)
        for name, (title, sub) in expected.items():
            row = list_row(body, name)
            assert f'id="pr-t-{name}">{title}</span>' in row
            assert f'<span class="sr-sub">{sub}</span>' in row
            assert row.index("sr-slot pr-count") < row.index("sr-main") < row.index("pr-chev")

    def test_a_count_slot_is_dashed_only_where_a_count_means_trouble_and_only_above_zero(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        tones = {"behind": "warn", "poor": "bad", "no_timed_source": "warn"}
        for name in LISTS:
            row = list_row(body, name)
            if name in tones:
                assert f'data-tone="{tones[name]}"' in row
            else:
                assert "data-tone" not in row
        assert "toggleClass('is-' + $slot.attr('data-tone'), n > 0)" in body
        assert "is-bad" not in body[body.index('id="pr-tools"') :].split("<script")[0]

    def test_the_library_tab_groups_the_lists_by_lyric_source_under_their_own_header(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        by_source = section(body, "By lyric source")
        for name in ("caption", "movie", "lrc", "lrc_auto", "genius", "custom", "no_timed_source"):
            assert f'data-list="{name}"' in by_source
        assert 'data-list="all"' not in by_source

    def test_the_cue_align_note_is_in_the_by_source_tip_and_not_in_librarys(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        note = "Cue align times each line from a timed source."
        assert note in section(body, "By lyric source").split("info-tip-text")[1]
        assert note not in section(body, "Library")
        assert "Tap a list to show its songs" in section(body, "Library")

    def test_the_automatic_lrclib_list_follows_the_hand_picked_one(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert body.index('data-list="lrc"') < body.index('data-list="lrc_auto"')
        assert 'id="pr-t-lrc_auto">LRCLIB (auto)</span>' in body

    def test_the_source_lists_name_their_source_as_the_job_rows_do(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'id="pr-t-caption">YouTube captions</span>' in body
        assert 'id="pr-t-custom">Custom lyrics</span>' in body
        assert "· cue align" not in body and "· joint" not in body

    def test_the_page_language_reaches_the_script_in_the_form_intl_accepts(self, env):
        """Babel says ``pt_BR``; ``Intl.PluralRules`` throws on it and wants ``pt-BR``."""
        with patch("flask_babel.get_locale", return_value="pt_BR"):
            body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'var LOCALE = "pt-BR";' in body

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
        assert "'pr-repair no-spa', T.labels.Repair" in body and "row.repair_url" in body

    def test_a_song_row_names_the_song_and_puts_the_artist_and_the_note_under_it(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "libraryPages.el('span', 'pr-song-name', row.song || row.name)" in body
        assert "sub.text(row.artist + ' · ')" in body
        assert "list === 'poor' ? 'pr-warn' : ''" in body

    def test_a_tap_on_a_list_row_opens_it_except_on_its_songs(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "'.pr-tool', function (e) {" in body
        assert "if ($(e.target).closest('.pr-songs').length) return;" in body

    def test_the_library_tab_offers_the_three_bulk_runs_with_their_counts(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        for mode, count in (("stale", "behind"), ("all", "all"), ("reset", "all")):
            button = body[body.index(f'data-mode="{mode}"') :].split("</button>")[0]
            assert f'data-count="{count}"' in button and "disabled" in button
        assert "Regen jobs wait behind new downloads." in body
        assert "Each song's lyric files are backed up first." in body

    def test_each_run_is_a_card_with_its_explanation_under_its_name(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        runs = section(body, "Regenerate")
        assert runs.count('<div class="pr-run">') == 3
        for name, sub in (
            ("Update stale songs", "Songs on an older version. Keeps their picks."),
            ("Reprocess all", "Every song on current code. Keeps picks."),
            ("Reset all", "Start over: re-check captions, pick Genius where needed."),
        ):
            assert f'<span class="sr-title">{name}</span><span class="sr-sub">{sub}</span>' in runs

    def test_update_stale_is_the_main_preview_and_reset_all_is_not_red(self, env):
        """Red is for delete (L10), so Reset all's Preview is a grey outline."""
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        def classes(mode: str) -> set[str]:
            tag = body[: body.index(f'data-mode="{mode}"')].rsplit("<button", 1)[1]
            return set(re.search(r'class="([^"]*)"', tag).group(1).split())

        assert "is-outline" not in classes("stale")
        assert {"is-outline", "pr-btn"} <= classes("all") and {"is-outline"} <= classes("reset")
        for mode in ("stale", "all", "reset"):
            assert not classes(mode) & {"is-danger", "is-primary"}

    def test_the_library_tools_pills_are_pinned_with_songs_pressed_and_no_counts(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        pin = body[body.index('<div class="pin-top"') : body.index('<div id="pr-jobs">')]
        group = pin[pin.index('<div class="pr-pills"') :]
        pills = re.findall(
            r'<button type="button" class="pr-pill" data-pill="(\w+)" aria-pressed="(\w+)">([^<]*)</button>',
            group,
        )
        assert pills == [
            ("songs", "true", "Songs"),
            ("files", "false", "Files"),
            ("regen", "false", "Regenerate"),
        ]
        assert ".pin-top.is-tools .pr-pills { display: flex; }" in body

    def test_each_library_tools_section_sits_in_its_pills_pane(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        def pane(name):
            start = re.search(rf'<div class="pr-pane[^"]*" data-pill="{name}">', body).start()
            nxt = body.find('<div class="pr-pane', start + 1)
            return body[start : nxt if nxt != -1 else len(body)]

        songs, files, regen = pane("songs"), pane("files"), pane("regen")
        for name in LISTS[:11]:
            assert f'data-list="{name}"' in songs
        assert "<span>By lyric source</span>" in songs and "pr-run-banner" not in songs
        assert "<span>Library files</span>" in files and "data-list" not in files
        for text in ("pr-run-banner", "pr-run-card", "pr-playlist-url"):
            assert text in regen
        assert "data-list" not in regen
        for html in (songs, files, regen):
            assert html.count("pr-sec is-first") == 1
        assert 'class="pr-pane" data-pill="songs"' in body
        assert 'class="pr-pane is-hidden" data-pill="files"' in body
        assert 'class="pr-pane is-hidden" data-pill="regen"' in body

    def test_the_files_pill_links_to_the_renamer_as_a_run_card_with_an_open_button(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        files = body[body.index('data-pill="files">') :]
        link = files[: files.index("</a>")]
        assert 'class="pr-run pr-go" href="/__stub/batch_song_renamer.browse"' in link
        assert "icon-edit" not in link
        assert "Rename songs" in link and "Suggests names in the library's style" in link
        assert 'class="button pr-btn" aria-hidden="true">Open</span>' in link

    def test_the_files_pill_has_the_sync_now_and_force_sync_cards_in_the_run_card_style(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        files = body[body.index('data-pill="files">') : body.index('data-pill="regen">')]
        assert files.index("Rename songs") < files.index("Sync now") < files.index("Force sync")
        assert "Picks up songs added, moved or renamed outside the app" in files
        assert "Also removes songs whose file is gone" in files
        assert len(re.findall(r'class="pr-run( is-stacked)?"', files)) == 2
        sync = re.search(r'<button[^>]*id="pr-sync"[^>]*>([^<]*)</button>', files)
        force = re.search(r'<button[^>]*id="pr-force"[^>]*>([^<]*)</button>', files)
        assert sync.group(1) == "Sync" and "is-delete" not in sync.group(0)
        assert force.group(1) == "Preview" and "is-delete" in force.group(0)

    def test_force_sync_confirms_inside_its_card_with_a_red_remove_and_a_keep(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        card = body[body.index('<div id="pr-force-confirm"') :]
        card = card[: card.index("</div>\n        </div>")]
        assert 'class="pr-confirm is-hidden"' in card
        assert re.search(r'id="pr-force-yes" class="button pr-btn is-danger"></button>', card)
        assert re.search(r'id="pr-force-no" class="button pr-btn is-outline">Keep them<', card)
        assert body.index('id="pr-force"') < body.index('id="pr-force-confirm"')

    def test_the_sync_script_keeps_what_the_info_page_did_and_never_uses_a_browser_confirm(
        self, env
    ):
        body = get(env, "/processing", admin=True).get_data(as_text=True)
        script = body[body.index("function lockSync(") : body.index("function checkPlaylist(")]

        for url in ("URLS.sync)", "URLS.syncPreview)", "URLS.forceSync,"):
            assert url in script
        urls = body[body.index("var URLS = {") :]
        assert "sync: " in urls and "syncPreview: " in urls and "forceSync: " in urls
        assert "/sync_library/preview" in urls and "/force_sync_library" in urls
        assert "window.confirm" not in script and " confirm(" not in script
        # the preview's answers, in Info's order, then the in-card question
        assert script.index("preview.missing === 0") < script.index("preview.on_disk === 0")
        # the library's own size: files on disk the library hasn't taken in yet don't count
        assert "total: libraryCount(preview)" in script
        assert "return preview.on_disk - preview.new + preview.missing;" in script
        # the POST only follows the "Remove" tap, and the answer to a running sync is a warning
        assert script.index("#pr-force-yes") < script.index("$.post(URLS.forceSync")
        assert "answer.status === 'already_syncing'" in script
        assert "T.forceAlreadySyncing, 'is-warning'" in script
        # buttons off from the click to sync_finished; the request failing turns them back on
        assert "$('#pr-sync, #pr-force').prop('disabled', locked)" in script
        assert "fetchJson(URLS.sync).fail(syncRequestFailed)" in script
        assert "$('#pr-sync').toggleClass('is-loading', !!loading)" in script

    @pytest.mark.parametrize("running", [True, False])
    def test_a_page_opened_during_a_sync_starts_with_the_buttons_locked(self, env, running):
        env[1].is_syncing = running
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert f"var SYNCING = {'true' if running else 'false'};" in body
        start = body[body.index("if (SYNCING) {") :]
        assert "lockSync(true, true);" in start[: start.index("showTab(firstTab)")]

    def test_a_finished_sync_shows_its_problem_or_success_and_refreshes_the_counts(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        handlers = body[body.index("window.socket.off('sync_started')") :]
        handlers = handlers[: handlers.index("showNotification(T.syncComplete")]
        assert "window.socket.off('sync_finished');" in handlers
        assert "lockSync(true, true);" in handlers and "lockSync(false);" in handlers
        assert "loadOverview();" in handlers
        assert "T.syncProblems[problem] || T.syncProblems.failed" in handlers
        for key in ("breaker", "empty_disk", "failed"):
            assert f"{key}: " in body[body.index("syncProblems: {") :]

    def test_a_status_line_under_sync_now_says_what_the_last_sync_did(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        files = body[body.index('data-pill="files">') : body.index('data-pill="regen">')]
        assert files.index('id="pr-sync"') < files.index('id="pr-sync-status"')
        assert files.index('id="pr-sync-status"') < files.index("Force sync")
        assert 'id="pr-sync-status" class="pr-sync-status is-hidden" role="status"' in files
        assert ".pr-sync-status { margin: 0; font-size: 13px;" in body
        for text in (
            "Syncing\\u2026",  # the page's strings go through tojson
            "Library sync: {added} added, {moved} moved, {removed} removed",
            "Library sync: nothing changed",
        ):
            assert text in body
        handlers = body[body.index("window.socket.off('sync_started')") :]
        started = handlers[: handlers.index("window.socket.on('sync_finished'")]
        assert "setSyncStatus(T.syncRunning)" in started
        assert "setSyncStatus(text, true)" in handlers  # a problem shows in the danger colour
        assert "removed: c.deleted" in handlers

    def test_the_behind_list_ends_in_a_button_that_opens_the_stale_run(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        opened = body[body.index("function openList(") : body.index("function renderRun(")]
        assert "if (name === 'behind') {" in opened
        assert opened.count("pr-run-open") == 1  # built for the one list only
        assert "fill(T.updateThese, { n: answer.rows.length })" in opened
        assert "'data-mode': 'stale'" in opened
        # after the song rows, and not counted by the overview, which only sizes the run cards
        assert opened.index("songRow(row, name)") < opened.index("pr-run-open")
        assert "$('#pr-run-card .pr-run-open').each(" in body
        assert "Update these {n}" in body
        assert ".pr-songs .pr-run-open { width: 100%;" in body
        # hidden while a run is open, both when the list loads and when a run opens or closes
        assert ".toggleClass('is-hidden', !!state.run)" in opened
        run = body[body.index("function renderRun(") : body.index("function loadRun(")]
        assert "$('.pr-songs .pr-run-open').toggleClass('is-hidden', !!run);" in run

    def test_the_tab_is_read_from_the_url_before_the_spa_drops_the_hash(self, env):
        """spa-navigation.js rewrites the URL without its hash when it starts, before the
        page's ready handler runs, so a link to /processing#tools must be read at once."""
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "var firstTab = window.location.hash.replace('#', '');" in body
        assert "showTab(firstTab)" in body
        assert "showTab(window.location.hash" not in body

    def test_the_hash_names_the_pill_and_a_pill_is_written_back_to_it(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "var PILLS = ['songs', 'files', 'regen'];" in body
        assert "var parts = hash.split('-');" in body
        assert (
            "if (name === 'tools' && PILLS.indexOf(parts[1]) !== -1) state.pill = parts[1];" in body
        )
        assert "setHash('tools-' + name);" in body
        assert "pill: 'songs'," in body

    def test_a_pill_closes_the_open_list_and_the_counts_load_once_per_tab_visit(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        pill = body[body.index("function showPill(") : body.index("function setHash(")]
        assert "closeLists();" in pill
        assert "loadOverview" not in pill and "loadRun" not in pill

    def test_the_library_tab_has_a_banner_for_an_open_run_with_an_in_place_discard(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'id="pr-run-banner"' in body and 'id="pr-run-continue"' in body
        assert 'href="/library/run"' in body
        assert 'id="pr-run-confirm"' in body and "Discard this run and its picks?" in body

    def test_the_banners_main_action_is_grey_and_its_discard_an_outline_asking_in_place(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        banner = body[body.index('id="pr-run-banner"') : body.index('id="pr-run-card"')]
        assert 'class="button pr-btn no-spa"' in banner and "is-primary" not in banner
        assert 'id="pr-run-discard" class="button pr-btn is-outline"' in banner
        assert 'id="pr-run-discard-yes" class="button pr-btn is-danger"' in banner
        assert 'id="pr-run-discard-no" class="button pr-btn is-outline"' in banner

    def test_the_library_tab_has_the_add_playlist_card_that_waits_for_a_link(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'id="pr-playlist-url"' in body and 'type="url"' in body
        button = body[body.index('id="pr-playlist-check"') :].split("</button>")[0]
        assert "disabled" in button and "Check playlist" in button
        assert "is-primary" not in button and "is-fullwidth" in button
        assert '"/library/playlist"' in body

    def test_a_row_waiting_for_a_pick_is_amber_and_has_a_way_to_the_pick_page(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert '"No usable caption: pick lyrics"' in body and '"Pick lyrics"' in body
        assert '"/library/picks"' in body
        assert "if (has('pick'))" in body
        assert "{ strip: 'amber', html: escapeHtml(pickText(row.pick_reason)) }" in body
        assert "{ strip: 'amber', html: escapeHtml(pickText(row.reason)) }" in body
        assert '"Chinese song: pick its language and lyrics"' in body

    def test_a_database_row_waiting_for_a_pick_reads_its_source_word_from_the_server(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "row.source_word" in body
        assert "T.sources" not in body and 'playlist: "Playlist"' not in body
        assert "row.state === 'needs_pick') return escapeHtml(row.subline)" not in body
        assert "caption too sparse" not in body

    def test_the_lines_a_row_can_end_in_are_in_the_script(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        for words in (
            "Downloading",
            "Download failed: retry or dismiss",
            "Processing failed: retry or delete",
            "Processing failed: retry",
            "No usable caption: pick lyrics",
            "Didn\\u0027t finish: reprocess or delete",
            "Cancelling",
            "Cancel this job? The download is dropped.",
        ):
            assert f'"{words}"' in body, words
        assert "Needs a pick" not in body and '"Unfinished"' not in body

    def test_a_row_is_keyed_as_the_shared_list_row_with_no_wrapper_around_it(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "fresh.className = entry.cls;" in body
        assert "cls: 'sr-row pr-row'" in body
        assert "var holder" not in body and "holder.innerHTML" not in body

    def test_no_row_offers_add_to_queue(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "enqueue" not in body and "Add to queue" not in body

    def test_all_lists_attention_first_then_active_then_finished(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "all: attention.concat(active, finished)" in body

    def test_a_tap_anywhere_on_a_row_opens_it_except_inside_its_opened_detail(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "'click.processing', '.pr-row, #pr-now'" in body
        assert "$(e.target).closest('.pr-detail').length" in body
        assert 'class="button sr-btn pr-chev"' in body
        assert "aria-expanded=\"' + open + '\">'" in body

    def test_a_row_names_its_song_alone_and_keeps_the_full_title_as_its_tooltip(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "escapeHtml(row.song || row.title)" in body
        assert "title=\"' + escapeHtml(row.title)" in body

    def test_the_script_has_a_phase_word_and_a_step_for_every_pipeline_phase(self, env):
        """A phase added to the pipeline without a word or a step fails here."""
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        words = re.search(r"  phases: \{(.*?)\n  \},", body, re.S).group(1)
        steps = re.search(r"var STEP_OF = \{(.*?)\};", body, re.S).group(1)
        for phase in Phase:
            assert re.search(rf'\b{phase.value}: "', words), phase
            assert re.search(rf"\b{phase.value}: [12]\b", steps), phase

    def test_the_running_jobs_three_steps_are_download_vocals_lyrics(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        steps = re.search(r"  steps: \[(.*?)\],\n", body, re.S).group(1)
        assert re.findall(r'"([^"]*)"', steps) == ["Download", "Vocals", "Lyrics"]

    def test_a_cancelling_job_says_cancelling_alone_with_no_elapsed_time(self, env):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert "(cancelling ? '' : ' · <span id=\"pr-now-elapsed\"></span>')" in body
        assert body.count('id="pr-now-elapsed"') == 1

    def test_second_third_and_the_rest_come_from_the_pages_language_with_english_as_fallback(
        self, env
    ):
        body = get(env, "/processing", admin=True).get_data(as_text=True)

        assert 'var LOCALE = "en";' in body
        assert "new Intl.PluralRules(LOCALE, { type: 'ordinal' })" in body
        assert "new Intl.PluralRules('en', { type: 'ordinal' })" in body
        for form in ("{n}st in line", "{n}nd in line", "{n}rd in line", "{n}th in line"):
            assert f'"{form}"' in body
        assert "T.inLine[ordinals.select(n)] || T.inLine.other" in body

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
