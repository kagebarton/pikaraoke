"""Route and render tests for Song Info, regenerate, repair, the library song lists and bulk runs.

A Flask app with the two blueprints and the real templates, over a ``tmp_path``
library with real bundles and a real ``LibraryTools``; only the processing
manager is a mock, so a queued job is whatever ``enqueue_regen`` was handed.
"""

import html as htmllib
import json
import os
import re
import subprocess
import threading
from pathlib import Path
from unittest.mock import MagicMock
from urllib.parse import parse_qs, quote, unquote_to_bytes, urlsplit

import pytest
import srt
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

import pikaraoke
from pikaraoke.lib import lrc_auto_pick, lrclib
from pikaraoke.lib.alignment_capture import SCHEMA_VERSION
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.genius import GeniusSong, GeniusUnavailable, read_choice
from pikaraoke.lib.library_links import Playlist, PlaylistVideo
from pikaraoke.lib.library_regen import CaptionCheck
from pikaraoke.lib.library_tools import LibraryTools, LrcTimingCheck, MovieSliceCheck
from pikaraoke.lib.lrc_auto_timing import ERROR, NO_PICK, NO_RECORDS, SEARCH_FAILED
from pikaraoke.lib.song_list import SongList
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.lib.srt_cues import cue_spans_from_srt, cues_to_srt
from pikaraoke.lib.srt_slice_fit import (
    DISAGREE,
    MAX_CUES,
    NO_REFERENCE,
    NOT_SRT,
    REFUSED,
    TOO_FEW,
    TOO_LONG,
    SliceFit,
)
from pikaraoke.lib.version_pin import Pin, read_pin, write_pin
from pikaraoke.lib.word_edit import EDIT_LINE_MAX_CHARS, STALE_MESSAGE
from pikaraoke.routes import song_info
from pikaraoke.routes.library import library_bp
from pikaraoke.routes.song_info import _card_text, _lrc_card, _slice_card, song_info_bp
from tests.unit.movie_slices import (
    CLIP_S,
    SLICE_LINES,
    clip_starts,
    heard_words,
    lrc_slice,
    movie_slice,
)

# Endpoints base.html resolves via url_for that neither blueprint provides.
_STUB_ENDPOINTS = (
    "home.home",
    "queue.queue",
    "search.search",
    "search.lyrics_search",
    "files.browse",
    "info.info",
    "processing.processing",
    "files.delete_file",
    "batch_song_renamer.rename_song",
)

GENIUS = {"id": 7, "title": "Defying Gravity", "artist": "Kristin Chenoweth"}
LRCLIB_MATCH = {
    "id": 5,
    "trackName": "Defying Gravity",
    "artistName": "Chenoweth & Menzel",
    "duration": 354.0,
}


def write_bundle(folder: Path, stem: str, root: Path | None = None, **fields) -> None:
    bundle = {"schema_version": SCHEMA_VERSION, "captured_at": "2026-10-19T18:03:52+00:00"}
    bundle.update(fields)
    path = (root or folder) / "alignment_debug" / f"{stem}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle), encoding="utf-8")


def poor_genius_bundle(**overrides) -> dict:
    """51 of 89 lines timed, LRCLIB's 5:54 match against a 4:17 video, fill refused."""
    fields = {
        "lyrics": {
            "origin": "genius",
            "genius": GENIUS,
            "lrclib": LRCLIB_MATCH,
            "ytasr": {"asr_file": "subtitles/x.en.asr.json3"},
            "lines": ["one"],
        },
        "pipeline_decisions": {"method_used": "joint"},
        "joint_stats": {
            "align_won": 22,
            "transcribe_won": 13,
            "ytasr_won": 16,
            "evidence_veto": {"n_vetoed": 0},
            "lrclib_fill": {"eligible": False, "reason": "arm_a_bail", "filled_lids": []},
        },
        "output_summary": {"line_count": 89, "lines_with_words": 51},
        "media_duration_s": 257.23,
    }
    fields.update(overrides)
    return fields


def custom_bundle(**overrides) -> dict:
    """The poor Genius song's numbers, with the admin's own lyrics as its source."""
    bundle = poor_genius_bundle(**overrides)
    bundle["lyrics"] = {
        "origin": "custom",
        "lrclib": LRCLIB_MATCH,
        "ytasr": {"asr_file": "subtitles/x.en.asr.json3"},
        "lines": ["one"],
    }
    return bundle


def write_sheet(folder: Path, stem: str, text: str = "one\n", suffix: str = ".custom.txt") -> Path:
    sheet = folder / "lyrics" / f"{stem}{suffix}"
    sheet.parent.mkdir(exist_ok=True)
    sheet.write_text(text, encoding="utf-8")
    return sheet


def caption_bundle() -> dict:
    return {
        "lyrics": {"origin": "srt"},
        "pipeline_decisions": {"method_used": "cue_align"},
        "output_summary": {"line_count": 39, "lines_with_words": 39},
        "media_duration_s": 200.0,
    }


def timeline_bundle(*lines: tuple, repaced=(), realigned=(), length: float = 100.0) -> dict:
    """A cue-align song of ``(text, start, end)`` lines.

    Line ``i`` is guessed when in ``repaced``, or partly guessed when its tuple has a fourth
    item: the words the aligner returned for it.
    """
    partial = [i for i, line in enumerate(lines) if len(line) > 3]
    return {
        **caption_bundle(),
        "lyrics": {
            "origin": "srt",
            "lines": [line[0] for line in lines],
            "align_lines": [line[0] for line in lines],
        },
        "joint_stats": {
            "repace": {
                "n_repaced": len(repaced),
                "repaced_line_ids": list(repaced),
                "realigned_line_ids": list(realigned),
                "guessed_word_line_ids": partial,
                "n_guessed_words": len(partial),
            }
        },
        "cue_inputs": {
            "sections": [
                {
                    "line_id": i,
                    "words": [
                        {"word": word, "start": n, "end": n + 0.5}
                        for n, word in enumerate(lines[i][3])
                    ],
                }
                for i in partial
            ]
        },
        "output_line_timings": [
            {"line_id": i, "start": line[1], "end": line[2], "n_words": len(line[0].split())}
            for i, line in enumerate(lines)
        ],
        "output_summary": {"line_count": len(lines), "lines_with_words": len(lines)},
        "media_duration_s": length,
    }


def movie_bundle(lines: tuple[str, ...] = ("one",)) -> dict:
    """A song timed on the cue route from movie subtitles."""
    bundle = caption_bundle()
    bundle["lyrics"] = {"origin": "movie_srt", "lines": list(lines)}
    return bundle


EDIT_LINES = [
    "Moon over the river",
    "Carry me home",
    "Down by the old mill",
    "Carry me home",
    "Sing it again",
]
EDIT_SPANS = [(1.0, 3.5), (4.0, 6.25), (7.0, 9.5), (62.0, 64.0), (131.0, 134.5)]
EDIT_SRT = cues_to_srt(EDIT_LINES, EDIT_SPANS)
# A cue time no timedelta holds: srt.parse raises OverflowError, not its own parse error.
OUT_OF_RANGE_SRT = "1\n99999999999999:00:00,000 --> 99999999999999:00:01,000\nwords\n"

# Each cue source's lyrics origin in the bundle, the suffix of its sheet in lyrics/ (a caption
# is no sheet: it lives in subtitles/) and of the sheet an edit of it saves as.
CUE_SOURCES = {
    "caption": ("srt", None, ".caption-edited.srt"),
    "movie": ("movie_srt", ".custom.srt", ".movie-edited.srt"),
    "lrclib": ("lrclib_srt", ".lrclib.srt", ".lrclib-edited.srt"),
}


class Env:
    """The app, its library folder and the knobs a test turns."""

    def __init__(self, tmp_path: Path):
        self.folder = tmp_path
        self.admin = True
        self.songs = SongList()
        self.processing = MagicMock()
        self.processing.get_active_job.return_value = None
        self.processing.pending_jobs = []
        self.processing.enqueue_regen.return_value = True
        self.genius = MagicMock()

        song_manager = MagicMock()
        song_manager.songs = self.songs
        song_manager.get_language.return_value = None
        song_manager.filename_from_path = SongManager.filename_from_path
        self.k = MagicMock()
        self.k.song_manager = song_manager
        # The Song file row asks whether a rename or delete is refused; an unset mock says yes.
        self.k.queue_manager.is_song_in_queue.return_value = False
        self.k.playback_controller.now_playing_filename = None
        self.processing.is_blocked.return_value = False
        self.downloads = MagicMock()
        self.downloads.pending_downloads = []
        self.downloads.active_url = None
        self.events = EventSystem()
        self.k.library_tools = LibraryTools(
            self.processing,
            song_manager,
            str(tmp_path),
            self.genius,
            tmp_path / "library_tools_state.json",
            self.events,
            self.downloads,
        )

        pkg_dir = os.path.dirname(pikaraoke.__file__)
        self.app = Flask(
            __name__,
            template_folder=os.path.join(pkg_dir, "templates"),
            static_folder=os.path.join(pkg_dir, "static"),
        )
        self.app.secret_key = "test"
        self.app.register_blueprint(song_info_bp)
        self.app.register_blueprint(library_bp)
        for endpoint in _STUB_ENDPOINTS:
            self.app.add_url_rule(
                f"/__stub/{endpoint}", endpoint=endpoint, view_func=lambda *a, **k: ""
            )
        Babel(self.app)
        self.app.jinja_env.globals.update(
            filename_from_path=SongManager.filename_from_path, url_escape=quote
        )
        self.client = self.app.test_client()

    def add_song(self, name: str, bundle: dict | None = None) -> str:
        """Put a video in the library (with a bundle when given); returns its path string."""
        video = self.folder / name
        video.write_bytes(b"")
        self.songs.add(str(video))
        if bundle is not None:
            write_bundle(self.folder, video.stem, **bundle)
        return str(video)

    def add_cue_song(
        self, source: str = "caption", srt_text: str = EDIT_SRT, *, edited: bool = False
    ) -> str:
        """A song whose last run was timed on the cue route from ``source``'s SRT, ``srt_text``.

        ``edited``: the SRT is the edited sheet of that source, as an Edit words save leaves it.
        """
        origin, suffix, edited_suffix = CUE_SOURCES[source]
        stem = "A---aaaaaaaaaaa"
        if edited or suffix is not None:
            read = write_sheet(self.folder, stem, srt_text, edited_suffix if edited else suffix)
        else:
            read = self.folder / "subtitles" / f"{stem}.en.srt"
            read.parent.mkdir(exist_ok=True)
            read.write_text(srt_text, encoding="utf-8")
        bundle = caption_bundle()
        bundle["lyrics"] = {
            "origin": origin,
            "source_path": str(read.relative_to(self.folder)),
            "lines": EDIT_LINES,
        }
        return self.add_song(f"{stem}.mp4", bundle)

    def page(self, song: str):
        return self.client.get("/song_info", query_string={"song": song})

    def regenerate(self, song):
        return self.client.post("/song_info/regenerate", json={"song": song})


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = Env(tmp_path)
    for module in ("song_info", "library"):
        prefix = f"pikaraoke.routes.{module}"
        monkeypatch.setattr(f"{prefix}.get_karaoke_instance", lambda: e.k)
        monkeypatch.setattr(f"{prefix}.get_site_name", lambda: "PiKaraoke")
        monkeypatch.setattr(f"{prefix}.is_admin", lambda: e.admin)
    return e


def text(response) -> str:
    return response.get_data(as_text=True)


class TestSongInfoTimeline:
    LINES = (
        ("zim zam", 2.6, 4.0),
        ("flub blip zop", 4.5, 6.0, ["flub", "blip"]),
        ("wop", 65.9, 67.0),
        ("nib nab", 70.0, 72.0),
    )

    def html(self, env, **kwargs) -> str:
        bundle = timeline_bundle(*self.LINES, **kwargs)
        return text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

    def test_the_doubtful_lines_are_listed_with_their_guessed_words(self, env):
        html = self.html(env, repaced=[3], realigned=[2])

        assert '<span class="si-big">2</span> of 4 lines have every word timed' in html
        assert "Guessed 2</button>" in html and "Re-aligned 1</button>" in html
        # Rounded down, so going there never lands after the line starts.
        assert re.findall(r'class="tl-time">([^<]+)<', html) == ["0:04", "1:05", "1:10"]
        assert re.findall(r'class="tl-amber">([^<]+)<', html) == ["zop", "nib", "nab"]
        # One of three words, a re-aligned line, and a line guessed whole.
        assert re.findall(r"1px\)\); width: (\d+)px", html) == ["5", "16", "16"]

    def test_the_bar_joins_close_lines_and_labels_each_minute(self, env):
        html = self.html(env, repaced=[3])

        assert html.count('class="tl-block"') == 3  # the first two are 0.5 s apart
        assert 'class="tl-block" style="top: 2.600%; height: 3.400%"' in html
        assert re.findall(r'class="tl-tick"[^>]*>([^<]+)<', html) == ["0:00", "1:00", "1:40"]

    def test_a_minute_label_that_would_sit_on_the_end_is_left_out(self, env):
        html = self.html(env, length=250.0)

        labels = re.findall(r'class="tl-tick"[^>]*>([^<]+)<', html)
        assert labels == ["0:00", "1:00", "2:00", "3:00", "4:10"]

    def test_the_tab_opens_on_the_guessed_lines(self, env):
        html = self.html(env, repaced=[3], realigned=[2])

        assert 'class="tl hide-realigned"' in html
        assert 'data-kind="realigned" aria-pressed="false"' in html

    def test_with_nothing_guessed_it_opens_on_the_realigned_lines(self, env):
        bundle = timeline_bundle(("zim zam", 2.6, 4.0), ("wop", 9.0, 10.0), realigned=[1])
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert 'class="tl hide-guessed"' in html
        assert 'data-kind="realigned" aria-pressed="true"' in html
        assert 'data-kind="guessed"' not in html
        assert "Pick Re-aligned to list those lines." in html

    def test_a_song_with_no_doubtful_line_has_the_bar_alone(self, env):
        bundle = timeline_bundle(("zim zam", 2.6, 4.0))
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert 'class="tl-bar"' in html
        assert 'class="tl-chips"' not in html and 'class="tl-list"' not in html
        assert 'class="tl-tap"' not in html


class TestSongInfoAccess:
    def test_a_guest_is_sent_back_to_the_browser(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.admin = False

        response = env.page(song)

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/__stub/files.browse")

    def test_a_path_outside_the_library_goes_to_browse_and_says_so(self, env):
        """Back from a renamed or deleted song's page lands here too."""
        env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        outside = env.folder / "elsewhere.mp4"
        outside.write_bytes(b"")

        for response in (env.page(str(outside)), env.client.get("/song_info")):
            assert response.status_code == 302
            assert response.headers["Location"].endswith("/__stub/files.browse")
        with env.client.session_transaction() as session:
            flashes = session["_flashes"]
        assert flashes == [
            ("is-danger", f"Song file not found: {outside}"),
            ("is-danger", "Song file not found: "),
        ]


class TestSongInfoPage:
    def test_a_poor_genius_song_shows_its_tiles(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert "Genius" in html and "up to date" in html
        assert "57%" in html and "38 guessed" in html
        assert "Not used" in html and "97 s longer" in html
        # Timed and LRCLIB are flagged; Lyrics is not.
        assert html.count("si-tile is-warn") == 2
        assert "mqdefault.jpg" in html and "aaaaaaaaaaa" in html
        assert "4:17" in html

    def test_picks_tab_lists_the_genius_and_lrclib_choices(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert "Genius lyrics" in html
        assert "Defying Gravity" in html and "Kristin Chenoweth" in html
        assert "https://genius.com/songs/7" in html
        assert "Defying Gravity · Chenoweth &amp; Menzel · 5:54" in html
        assert "YouTube auto-captions used" in html

    def test_a_bundle_without_line_timings_has_the_headline_and_no_bar(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert '<span class="si-big">51</span> of 89 lines have every word timed' in html
        assert 'class="tl-bar"' not in html and "window.songTimeline(" not in html

    def test_alignment_tab_explains_the_lrclib_fit_and_the_route(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert "The match is 5:54; this video is 4:17 (97 s longer)." in html
        assert "Not used: its line times didn&#39;t line up with this video." in html
        assert "the lyric aligner, a transcription and YouTube&#39;s auto-captions." in html

    def test_a_used_match_says_how_many_lines_it_filled(self, env):
        bundle = poor_genius_bundle()
        bundle["joint_stats"]["lrclib_fill"] = {"eligible": True, "filled_lids": [3, 9]}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "fills 2 lines" in html
        assert "Used: it filled 2 lines." in html
        assert html.count("si-tile is-warn") == 1  # only Timed: LRCLIB worked

    def test_a_skipped_match_is_the_admins_choice_on_disk(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        lrclib.write_skip_marker(lrclib.lrc_path(Path(song)))
        html = text(env.page(song))

        assert "skipped by you" in html
        assert "Skipped: you chose no match." in html
        assert "The match is" not in html

    def test_an_unreadable_lrc_is_named_not_shown_as_no_match(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        lrc = lrclib.lrc_path(Path(song))
        lrc.parent.mkdir(exist_ok=True)
        lrc.write_bytes("[00:01.00]caf\xe9\n".encode("latin-1"))
        html = text(env.page(song))

        assert "the .lrc file can&#39;t be read" in html
        assert "Unreadable .lrc" in html
        assert "no match found" not in html

    def test_no_match_found(self, env):
        bundle = poor_genius_bundle()
        bundle["lyrics"] = {"origin": "genius", "genius": GENIUS, "lines": ["one"]}
        bundle["joint_stats"]["lrclib_fill"] = {}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "no match found" in html
        assert "No LRCLIB match was found." in html

    def test_a_short_length_gap_names_the_reason_instead(self, env):
        bundle = poor_genius_bundle(media_duration_s=352.0)
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        tiles = html.split('class="tabs is-fullwidth si-tabs"')[0].split("</style>")[-1]
        assert "lines didn&#39;t line up" in tiles
        assert "s longer" not in tiles
        assert "(2 s longer)" in html  # the Alignment tab still gives the exact gap

    def test_a_caption_song(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert "YouTube captions" in html
        assert "Genius or custom lyrics only" in html
        assert "si-tile is-warn" not in html
        assert "https://genius.com" not in html  # no Genius row
        assert "of 39 lines have every word timed" in html and "Guessed" not in html
        assert "timed against the caption" in html
        assert "LRCLIB fit" not in html

    def test_a_cue_songs_paced_lines_are_the_guessed_ones(self, env):
        bundle = caption_bundle()
        bundle["joint_stats"] = {"repace": {"n_realigned": 5, "n_repaced": 4}}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert '<span class="si-big">35</span> of 39 lines have every word timed' in html
        assert "90%" in html and "4 guessed" in html
        assert "si-tile is-warn" not in html  # 4 of 39 is under the poor share

    def test_a_cue_songs_paced_added_lines_stay_out_of_the_timed_tile(self, env):
        bundle = caption_bundle()
        bundle["joint_stats"] = {
            "repace": {"n_repaced": 2, "repaced_line_ids": [37, 38]},
            "backing": {"old_line_ids": list(range(37)) + [None, None]},
        }
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "0 guessed" in html
        assert "si-tile is-warn" not in html

    def test_a_cue_song_of_older_bundle_names_the_words_missing_from_the_screen(self, env):
        bundle = caption_bundle()
        bundle["lyrics"]["align_lines"] = ["one two three four", "five six", "seven"]
        bundle["output_line_timings"] = [
            {"line_id": i, "start": 10.0 * i, "end": 10.0 * i + 3, "n_words": n}
            for i, n in enumerate((2, 2, 1))
        ]
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "Missing from the screen: 2 words in 1 line. Regenerate to show them." in html
        assert "0 guessed · 2 words" in html
        assert html.count("si-tile is-warn") == 1  # Timed

    def test_a_cue_song_with_guessed_words_counts_them_without_a_warning(self, env):
        bundle = caption_bundle()
        bundle["joint_stats"] = {"repace": {"n_guessed_words": 1, "guessed_word_line_ids": [4]}}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "0 guessed · 1 word" in html
        assert "si-tile is-warn" not in html
        assert "Missing from the screen" not in html

    def test_a_chinese_song_names_its_route_and_warns_of_long_sweeps(self, env):
        bundle = custom_bundle()
        bundle["pipeline_decisions"] = {"method_used": "ctc"}
        bundle["output_summary"] = {"line_count": 10, "lines_with_words": 10}
        bundle["ctc"] = {"long_sweeps": [{"line": 2, "unit": 0, "gap": 7.0}]}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "Lyrics timed character by character against the vocals." in html
        assert "1 character is held for over 5 seconds inside its line." in html
        assert "Check the lyrics for a missing line." in html

    def test_a_chinese_song_with_no_long_sweep_says_nothing_of_them(self, env):
        bundle = custom_bundle()
        bundle["pipeline_decisions"] = {"method_used": "ctc"}
        bundle["output_summary"] = {"line_count": 10, "lines_with_words": 10}
        bundle["ctc"] = {"long_sweeps": []}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "held for over 5 seconds" not in html

    def test_a_chinese_song_calls_its_swept_lines_unsure(self, env):
        bundle = custom_bundle()
        bundle["pipeline_decisions"] = {"method_used": "ctc"}
        bundle["output_summary"] = {"line_count": 26, "lines_with_words": 26}
        bundle["ctc"] = {"long_sweeps": [{"line": n, "unit": 0, "gap": 7.0} for n in (17, 18, 19)]}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "88%" in html
        assert "3 unsure" in html
        assert "3 guessed" not in html

    def test_a_joint_song_keeps_the_word_guessed(self, env):
        bundle = poor_genius_bundle()
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "38 guessed" in html
        assert "unsure" not in html

    def test_a_chinese_song_flags_lines_it_could_not_show(self, env):
        bundle = custom_bundle()
        bundle["pipeline_decisions"] = {"method_used": "ctc"}
        bundle["output_summary"] = {"line_count": 10, "lines_with_words": 8}
        bundle["ctc"] = {"long_sweeps": [], "unshown_lines": [3, 7]}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert (
            "2 lines are not shown: they have no Chinese character or English word to time." in html
        )

    def test_a_chinese_genius_song_does_not_count_lrclib_against_itself(self, env):
        bundle = poor_genius_bundle(
            pipeline_decisions={"method_used": "ctc"},
            output_summary={"line_count": 10, "lines_with_words": 10},
        )
        bundle["lyrics"] = {"origin": "genius", "genius": GENIUS, "lines": ["one"]}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "No LRCLIB match was found." not in html
        assert "not used for Chinese songs" in html

    def test_a_custom_song_is_named_on_the_tile_the_source_row_and_the_route(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", custom_bundle())))

        tiles = html.split('class="tabs is-fullwidth si-tabs"')[0].split("</style>")[-1]
        assert "Custom lyrics" in tiles
        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert '<span class="si-val">Custom lyrics</span>' in picks
        assert (
            "Custom lyrics, timed by combining the lyric aligner, a transcription and "
            "YouTube&#39;s auto-captions." in html
        )
        assert "Genius lyrics" not in html

    @pytest.mark.parametrize(
        ("recorded", "label"),
        [
            ({"id": 812, "edited": False}, "Custom lyrics · LRCLIB #812"),
            ({"id": 812, "edited": True}, "Custom lyrics · LRCLIB #812 (edited)"),
        ],
    )
    def test_custom_lyrics_from_an_lrclib_record_name_it_on_the_source_row(
        self, env, recorded, label
    ):
        bundle = custom_bundle()
        bundle["lyrics"]["lrclib_lyrics"] = recorded
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert f'<span class="si-val">{label}</span>' in picks

    def test_a_history_version_names_the_lrclib_record_its_custom_lyrics_came_from(self, env):
        bundle = custom_bundle()
        bundle["lyrics"]["lrclib_lyrics"] = {"id": 812, "edited": True}
        history = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle))).split(
            'id="tab-history"'
        )[1]

        assert "Custom lyrics · LRCLIB #812 (edited)" in history

    def test_a_custom_song_without_auto_captions_says_so_in_its_route(self, env):
        bundle = custom_bundle()
        del bundle["lyrics"]["ytasr"]
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "Custom lyrics, timed by combining the lyric aligner and a transcription." in html
        assert "not used" in html

    def test_a_movie_song_is_named_on_the_tile_and_the_source_row_and_has_its_own_route(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", movie_bundle())))

        tiles = html.split('class="tabs is-fullwidth si-tabs"')[0].split("</style>")[-1]
        assert "Movie subtitles" in tiles
        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert '<span class="si-val">Movie subtitles</span>' in picks
        assert (
            "Lyrics from the movie&#39;s subtitles, timed against the subtitles&#39; own "
            "line times." in html
        )
        assert "from the YouTube caption" not in html
        assert "Genius or custom lyrics only" in html  # the cue route never uses LRCLIB
        assert "https://genius.com" not in html

    def test_a_movie_sheet_on_disk_names_the_source_over_the_bundles_genius_pick(self, env):
        """Repair wrote a movie sheet and the run has not rewritten the bundle yet."""
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=".custom.srt")

        html = text(env.page(song))

        tiles = html.split('class="tabs is-fullwidth si-tabs"')[0].split("</style>")[-1]
        assert "Movie subtitles" in tiles
        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert '<span class="si-val">Movie subtitles</span>' in picks
        assert "https://genius.com" not in picks  # no Genius row for lyrics Genius no longer picks

    def test_an_edited_movie_sheet_on_disk_reads_edited_on_the_tile(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=".movie-edited.srt")

        tiles = text(env.page(song)).split('class="tabs is-fullwidth si-tabs"')[0]

        assert "Movie subtitles (edited)" in tiles

    def lrclib_timed(self, env, origin: str = "lrclib_srt", **lyrics) -> str:
        """A song timed on the cue route by an LRCLIB match, whose header the .lrc on disk keeps."""
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": origin, "lines": ["one"], **lyrics}
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        path = lrclib.lrc_path(Path(song))
        path.parent.mkdir(exist_ok=True)
        lrclib.write_lrc(path, LrcTimingEnv.RECORD)
        return song

    def test_an_lrclib_timed_song_is_named_on_the_tile_and_the_source_row_and_has_its_own_route(
        self, env
    ):
        html = text(env.page(self.lrclib_timed(env)))

        tiles = html.split('class="tabs is-fullwidth si-tabs"')[0].split("</style>")[-1]
        assert "Timing" in tiles and "times this song" in tiles
        assert "Genius or custom lyrics only" not in html
        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert '<span class="si-val">LRCLIB</span>' in picks
        assert (
            "Invented Song · Invented Artist · 3:20" in picks
        )  # the match, from the .lrc's header
        assert "Captions" not in picks  # the cue route reads no third source
        assert "Lyrics from an LRCLIB match, timed against its own line times." in html
        assert "https://genius.com" not in html

    def test_a_song_the_download_timed_from_lrclib_says_so_in_its_route_and_keeps_no_genius_row(
        self, env
    ):
        song = self.lrclib_timed(env, "lrclib_auto_srt", genius=GENIUS)

        html = text(env.page(song))

        assert (
            "Lyrics from an LRCLIB match picked at download, timed against its own line times."
            in html
        )
        tiles = html.split('class="tabs is-fullwidth si-tabs"')[0].split("</style>")[-1]
        assert "LRCLIB (auto)" in tiles  # the Lyrics tile tells it from a hand pick
        assert "Timing" in tiles and "times this song" in tiles
        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert '<span class="si-val">LRCLIB (auto)</span>' in picks
        assert "Invented Song · Invented Artist · 3:20" in picks  # the pick, from the .lrc's header
        assert "Genius lyrics" not in html and "https://genius.com" not in html
        assert "Checked at download" not in html

    def test_a_hand_picked_song_does_not_claim_a_pick_at_download(self, env):
        html = text(env.page(self.lrclib_timed(env)))

        assert "picked at download" not in html

    def test_an_automatic_version_is_named_before_its_genius_identity(self, env):
        song = self.lrclib_timed(env, "lrclib_auto_srt", genius=GENIUS)
        write_bundle(
            env.folder,
            "A---aaaaaaaaaaa",
            root=env.folder / "regen_backups" / "20261019T175506Z",
            captured_at="2026-09-21T10:00:00+00:00",
            **poor_genius_bundle(),
        )

        history = text(env.page(song)).split('id="tab-history"')[1]

        assert 'class="si-chg">LRCLIB timing (auto)' in history  # Genius -> automatic: a new pick
        assert "Genius · Kristin Chenoweth" in history  # the backup under it keeps its name

    def test_an_edited_automatic_version_reads_auto_edited_in_one_bracket(self, env):
        song = self.lrclib_timed(env, "lrclib_auto_srt", genius=GENIUS)
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=".lrclib-auto-edited.srt")
        write_bundle(
            env.folder,
            "A---aaaaaaaaaaa",
            lyrics={
                "origin": "lrclib_auto_srt",
                "genius": GENIUS,
                "lines": ["one"],
                "source_path": "lyrics/A---aaaaaaaaaaa.lrclib-auto-edited.srt",
            },
            pipeline_decisions={"method_used": "cue_align"},
        )

        html = text(env.page(song))
        tiles, history = html.split('id="tab-history"')[0], html.split('id="tab-history"')[1]

        assert "LRCLIB (auto, edited)" in tiles  # the Lyrics tile, as History names it
        assert "LRCLIB timing (auto, edited)" in history
        assert "(auto) (edited)" not in html

    @pytest.mark.parametrize(
        ("outcome", "line"),
        [
            (NO_PICK, "Checked at download: no LRCLIB record passed the timing check."),
            (NO_RECORDS, "Checked at download: no LRCLIB record passed the timing check."),
            (
                SEARCH_FAILED,
                "LRCLIB could not be checked at download. "
                "Repair lyrics can time this song from LRCLIB by hand.",
            ),
            (
                ERROR,
                "LRCLIB could not be checked at download. "
                "Repair lyrics can time this song from LRCLIB by hand.",
            ),
        ],
    )
    def test_a_joint_song_the_download_could_not_time_from_lrclib_says_why(
        self, env, outcome, line
    ):
        bundle = poor_genius_bundle()
        bundle["pipeline_decisions"]["lrclib_auto"] = {"outcome": outcome, "records": 3}

        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert line in picks
        assert picks.count("at download") == 1

    def test_a_match_the_joint_fill_used_is_named_before_the_check_found_none(self, env):
        bundle = poor_genius_bundle()
        bundle["pipeline_decisions"]["lrclib_auto"] = {"outcome": NO_PICK, "records": 3}
        bundle["joint_stats"]["lrclib_fill"] = {"eligible": True, "filled_lids": [3, 9]}

        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        picks = html.split('id="tab-picks"')[1].split('id="tab-alignment"')[0]
        assert (
            "The joint fill used this match. "
            "Checked at download: no LRCLIB record passed the timing check." in picks
        )

    def test_a_joint_song_with_no_check_on_record_says_nothing_of_one(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert "at download" not in html

    def test_an_lrclib_version_is_named_as_such_with_no_lrclib_label(self, env):
        stem = "A---aaaaaaaaaaa"
        song = self.lrclib_timed(env)
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            schema_version=10,
            captured_at="2026-09-21T10:00:00+00:00",
            **poor_genius_bundle(),
        )
        history = text(env.page(song)).split('id="tab-history"')[1]

        assert "LRCLIB timing" in history
        assert (
            'class="si-chg">LRCLIB timing' in history
        )  # Genius -> LRCLIB timing is a change of pick
        assert "YouTube captions" not in history

    def test_a_custom_song_has_the_lrclib_tile_row_and_fit_but_no_genius_row(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", custom_bundle())))

        assert "Genius or custom lyrics only" not in html
        assert "Not used" in html and "97 s longer" in html  # the LRCLIB tile
        assert html.count("si-tile is-warn") == 2
        assert "Defying Gravity · Chenoweth &amp; Menzel · 5:54" in html  # the LRCLIB pick row
        assert "YouTube auto-captions used" in html
        assert "The match is 5:54; this video is 4:17 (97 s longer)." in html
        assert "Not used: its line times didn&#39;t line up with this video." in html
        assert '<span class="si-key">Genius</span>' not in html
        assert "https://genius.com" not in html

    def test_a_custom_song_with_a_skipped_match_shows_it_skipped(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", custom_bundle())
        lrclib.write_skip_marker(lrclib.lrc_path(Path(song)))
        html = text(env.page(song))

        assert "skipped by you" in html
        assert "Skipped: you chose no match." in html

    def test_a_song_behind_says_which_version(self, env):
        bundle = {**caption_bundle(), "schema_version": SCHEMA_VERSION - 1}
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert f"behind (v{SCHEMA_VERSION - 1})" in html

    def test_a_transcribed_song_has_no_alignment_tab_and_no_regenerate(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4")
        (env.folder / "karaoke").mkdir()
        (env.folder / "karaoke" / "A---aaaaaaaaaaa.ass").write_text("", encoding="utf-8")
        html = text(env.page(song))

        assert "No lyrics" in html
        assert 'data-tab="alignment"' not in html
        assert 'id="regenerate"' not in html

    def test_an_unprocessed_song_has_nothing_to_regenerate_from(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4")))

        assert "Not processed" in html
        assert 'id="regenerate"' not in html

    def test_a_song_that_is_not_a_video(self, env):
        song = env.folder / "Track---aaaaaaaaaaa.mp3"
        song.write_bytes(b"")
        env.songs.add(str(song))
        html = text(env.page(str(song)))

        assert "Lyrics tools work on video songs only." in html
        assert "si-tile" not in html.split("</style>")[-1]
        assert 'id="regenerate"' not in html

    def test_a_busy_song_has_its_button_disabled_and_a_way_to_the_queue(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.processing.pending_jobs = [song]
        html = text(env.page(song))

        assert 'id="regenerate" class="button si-btn" disabled' in html
        assert "This song has a regen waiting or running." in html
        assert "/__stub/processing.processing" in html

    def test_an_idle_song_can_regenerate(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert 'id="regenerate" class="button si-btn">' in html
        assert "regen waiting or running" not in html


class TestSongInfoFileRow:
    """Rename and Delete sit on every song's page, each behind a dialog."""

    @staticmethod
    def button(html: str, button_id: str) -> str:
        return re.search(rf'<button[^>]*id="{button_id}"[^>]*>', html).group(0)

    @pytest.mark.parametrize("name", ["A---aaaaaaaaaaa.mp4", "Plain Song.mp4"])
    def test_every_song_gets_both_buttons_enabled(self, env, name):
        html = text(env.page(env.add_song(name, poor_genius_bundle())))

        assert "Song file" in html
        assert "disabled" not in self.button(html, "rename-open")
        assert "disabled" not in self.button(html, "delete-open")
        assert "so it can&#39;t be renamed" not in html

    def test_a_non_video_song_gets_the_row_without_the_lyric_buttons(self, env):
        song = env.add_song("Plain Song.mp3")

        html = text(env.page(song))

        assert "Lyrics tools work on video songs only." in html
        assert 'id="rename-open"' in html and 'id="repair"' not in html

    @pytest.mark.parametrize(
        "reason, line",
        [
            ("playing", "This song is playing now"),
            ("queued", "This song is in the queue"),
            ("processing", "This song is processing, so"),
        ],
    )
    def test_a_refused_song_has_both_buttons_disabled_and_says_why(self, env, reason, line):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        if reason == "playing":
            env.k.playback_controller.now_playing_filename = song
        elif reason == "queued":
            env.k.queue_manager.is_song_in_queue.return_value = True
        else:
            env.processing.pending_jobs = [song]

        html = text(env.page(song))

        assert "disabled" in self.button(html, "rename-open")
        assert "disabled" in self.button(html, "delete-open")
        assert line in html

    def test_a_download_waiting_for_a_pick_can_be_deleted_but_not_renamed(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.k.library_tools._list_for_pick(song, "no_caption", "download")

        html = text(env.page(song))

        assert "disabled" in self.button(html, "rename-open")
        assert "disabled" not in self.button(html, "delete-open")
        assert "This song is waiting for a lyrics pick, so it can&#39;t be renamed<" in html

    def test_a_processed_song_listed_for_its_language_can_be_renamed(self, env):
        """It plays as before, and its listing moves with it on a rename."""
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.k.library_tools._list_for_pick(song, "chinese", "library")

        html = text(env.page(song))

        assert "disabled" not in self.button(html, "rename-open")
        assert "waiting for a lyrics pick" not in html

    def test_a_queued_regeneration_refuses_rename_and_delete_on_the_page(self, env):
        """The server refuses them from then on; the page says so without a reload."""
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))
        done = html.split("function queued(answer)")[1].split("function post(")[0]

        assert "$('#rename-open, #delete-open').prop('disabled', true);" in done
        assert "$('#file-refusal').text(" in done and "This song is processing, so" in done

    @pytest.mark.parametrize("reason", ["playing", "queued"])
    def test_a_queued_regeneration_keeps_a_playing_or_queued_reason(self, env, reason):
        """The server checks those before processing, so the line keeps saying them."""
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        if reason == "playing":
            env.k.playback_controller.now_playing_filename = song
        else:
            env.k.queue_manager.is_song_in_queue.return_value = True
        html = text(env.page(song))
        done = html.split("function queued(answer)")[1].split("function post(")[0]

        assert "$('#rename-open, #delete-open').prop('disabled', true);" in done
        assert "$('#file-refusal')" not in done

    def test_the_rename_box_holds_the_name_without_the_id(self, env):
        song = env.add_song("Mulan - I'll Make a Man---aaaaaaaaaaa.mp4", caption_bundle())

        html = text(env.page(song))

        box = re.search(r'<textarea id="new-name"[^>]*rows="3">(.*?)</textarea>', html).group(1)
        assert htmllib.unescape(box) == "Mulan - I'll Make a Man"
        assert "The video ID and the file type stay on the end." in html

    def test_a_bilibili_song_keeps_its_id_too(self, env):
        song = env.add_song("Song---BV1Jj411c7zG_p2.mp4", caption_bundle())

        html = text(env.page(song))

        assert "The video ID and the file type stay on the end." in html

    def test_a_song_without_an_id_says_only_the_file_type_stays(self, env):
        html = text(env.page(env.add_song("Plain Song.mp4", poor_genius_bundle())))

        assert "The file type stays on the end." in html
        assert "The video ID" not in html

    def test_the_delete_link_carries_the_song_and_a_browse_referrer(self, env):
        song = env.add_song("Rock & Roll #1 100% Café---aaaaaaaaaaa.mp4", caption_bundle())

        html = text(env.page(song))

        href = htmllib.unescape(
            re.search(r'<a class="button is-danger si-btn" href="([^"]+)"', html).group(1)
        )
        parts = urlsplit(href)
        query = parse_qs(parts.query)
        assert parts.path == "/__stub/files.delete_file"
        assert query["song"] == [song]
        assert query["referrer"] == ["/__stub/files.browse"]

    def test_the_script_posts_the_rename_and_follows_the_info_url(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())

        html = text(env.page(song))

        assert '"/__stub/batch_song_renamer.rename_song"' in html
        assert "window.location.replace(data.info_url)" in html and "data.message" in html
        assert "Could not rename the song." in html


class TestSongInfoHistory:
    def song_with_backups(self, env) -> str:
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", poor_genius_bundle())
        no_lrclib = poor_genius_bundle()
        no_lrclib["lyrics"] = {"origin": "genius", "genius": GENIUS, "lines": ["one"]}
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            schema_version=10,
            captured_at="2026-09-21T10:00:00+00:00",
            **poor_genius_bundle(),
        )
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20260921T170629Z",
            schema_version=8,
            captured_at="2026-07-16T10:00:00+00:00",
            **no_lrclib,
        )
        return song

    def test_versions_are_listed_newest_first_each_under_its_folder(self, env):
        html = text(env.page(self.song_with_backups(env)))
        history = html.split('id="tab-history"')[1]

        assert history.index("19 Oct 2026") < history.index("21 Sep 2026")
        assert history.index("21 Sep 2026") < history.index("16 Jul 2026")
        assert "20261019T175506Z" in history
        assert "20260921T170629Z" in history
        assert f">v{SCHEMA_VERSION}<" in history and ">v10<" in history and ">v8<" in history
        assert "57% · 38 guessed" in history
        tabs = html.split('id="tab-history"')[0]
        assert "A version saved in several backups is listed once" in tabs  # the History tab's (i)

    def test_a_version_notes_what_it_added(self, env):
        history = text(env.page(self.song_with_backups(env))).split('id="tab-history"')[1]

        # v10 gained LRCLIB over v8; the current version and v10 hold the same picks.
        assert "LRCLIB 5:54 added" in history
        assert history.count("si-chg") == 1
        assert "no LRCLIB" in history

    def test_a_custom_version_is_named_as_such_and_keeps_its_lrclib_label(self, env):
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", custom_bundle())
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            schema_version=10,
            captured_at="2026-09-21T10:00:00+00:00",
            **poor_genius_bundle(),
        )
        history = text(env.page(song)).split('id="tab-history"')[1]

        assert "Custom lyrics" in history
        assert "Genius · Kristin Chenoweth" in history
        assert history.count("LRCLIB 5:54") == 2
        assert "YouTube captions" not in history
        # Genius -> custom is a change of pick, and the LRCLIB match is the same.
        assert history.count("si-chg") == 1

    @pytest.mark.parametrize(
        ("bundle", "named"),
        [(custom_bundle, "Custom lyrics"), (movie_bundle, "Movie subtitles")],
    )
    def test_a_version_keeping_a_genius_identity_is_named_by_its_origin(self, env, bundle, named):
        fields = bundle()
        fields["lyrics"]["genius"] = GENIUS
        song = env.add_song("A---aaaaaaaaaaa.mp4", fields)

        history = text(env.page(song)).split('id="tab-history"')[1]

        assert named in history
        assert "Genius" not in history

    def test_a_caption_version_before_a_custom_one_is_a_change_too(self, env):
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", custom_bundle())
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            schema_version=10,
            captured_at="2026-09-21T10:00:00+00:00",
            **caption_bundle(),
        )
        history = text(env.page(song)).split('id="tab-history"')[1]

        assert history.index("Custom lyrics") < history.index("YouTube captions")
        assert 'class="si-chg">Custom lyrics' in history

    def test_a_movie_version_is_named_as_such_with_no_lrclib_label(self, env):
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", movie_bundle())
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            schema_version=10,
            captured_at="2026-09-21T10:00:00+00:00",
            **poor_genius_bundle(),
        )
        history = text(env.page(song)).split('id="tab-history"')[1]

        assert "Movie subtitles" in history
        assert "Genius · Kristin Chenoweth" in history
        assert "YouTube captions" not in history
        assert history.count("LRCLIB 5:54") == 1  # the Genius version's only
        # Genius -> movie subtitles is a change of pick.
        assert 'class="si-chg">Movie subtitles' in history

    @pytest.mark.parametrize(("older_lines", "changed"), [(("one",), False), (("won",), True)])
    def test_an_edited_movie_slice_is_a_change_of_pick(self, env, older_lines, changed):
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", movie_bundle())
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            captured_at="2026-09-21T10:00:00+00:00",
            **movie_bundle(older_lines),
        )
        history = text(env.page(song)).split('id="tab-history"')[1]

        assert ('class="si-chg">Movie subtitles' in history) is changed

    def test_a_caption_version_before_a_movie_one_is_a_change_too(self, env):
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", movie_bundle())
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            captured_at="2026-09-21T10:00:00+00:00",
            **caption_bundle(),
        )
        history = text(env.page(song)).split('id="tab-history"')[1]

        assert history.index("Movie subtitles") < history.index("YouTube captions")
        assert 'class="si-chg">Movie subtitles' in history

    @pytest.mark.parametrize(("older_lines", "changed"), [(["one"], False), (["won"], True)])
    def test_an_edited_custom_sheet_is_a_change_of_pick(self, env, older_lines, changed):
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", custom_bundle())
        older = custom_bundle()
        older["lyrics"]["lines"] = older_lines
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / "20261019T175506Z",
            captured_at="2026-09-21T10:00:00+00:00",
            **older,
        )
        history = text(env.page(song)).split('id="tab-history"')[1]

        assert ('class="si-chg">Custom lyrics' in history) is changed

    def test_a_match_without_a_length_is_still_a_match(self, env):
        bundle = poor_genius_bundle()
        bundle["lyrics"]["lrclib"] = {"id": 5, "trackName": "Defying Gravity"}
        history = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))
        history = history.split('id="tab-history"')[1]

        assert "LRCLIB<" in history
        assert "no LRCLIB" not in history

    def test_no_backups_shows_the_empty_state(self, env):
        history = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))
        history = history.split('id="tab-history"')[1]

        assert "19 Oct 2026" in history
        assert "No earlier versions yet." in history


CHINESE_LINES = ["故事的小黃花", "從出生那年就飄著", "童年的盪鞦韆"]


def chinese_genius_bundle() -> dict:
    bundle = poor_genius_bundle()
    bundle["lyrics"] = {**bundle["lyrics"], "lines": CHINESE_LINES}
    return bundle


class TestLanguageSetting:
    def row(self, html: str) -> str:
        """The Picks row's text: label, note and value, or '' when the page has no such row."""
        match = re.search(r'<span class="si-key">Language(.*?)</div>', html, re.S)
        return re.sub(r"<[^>]+>", " ", match.group(1)) if match else ""

    @pytest.mark.parametrize(
        ("language", "shown"), [("zh", "Mandarin"), ("yue", "Cantonese"), (None, "Not set")]
    )
    def test_the_picks_row_shows_the_language_for_a_chinese_song(self, env, language, shown):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())
        env.k.song_manager.get_language.return_value = language

        row = " ".join(self.row(env.page(song).get_data(as_text=True)).split())

        assert row.endswith(shown)
        assert "To change it, tap Regenerate." in row

    def test_the_row_has_no_buttons(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())

        html = text(env.page(song))

        assert "si-lang-btn" not in html

    def test_a_song_with_english_lyrics_and_no_language_has_no_row(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert self.row(html) == ""

    def test_a_language_with_english_lyrics_still_shows_it(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.k.song_manager.get_language.return_value = "zh"

        assert "Mandarin" in self.row(env.page(song).get_data(as_text=True))

    def test_the_panel_picks_the_songs_language_and_opens_closed(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())
        env.k.song_manager.get_language.return_value = "yue"

        html = text(env.page(song))

        assert 'id="regen-panel" class="si-regen is-hidden"' in html
        assert 'aria-expanded="false" aria-controls="regen-panel"' in html
        assert 'data-language="yue" aria-pressed="true"' in html
        assert 'data-language="zh" aria-pressed="false"' in html
        assert 'id="regen-go" class="button si-btn">' in html  # enabled: a language is picked

    def test_a_chinese_song_with_no_language_starts_with_go_off(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())

        html = text(env.page(song))

        panel = html.split('id="regen-lang"')[1]
        assert 'aria-pressed="true"' not in panel
        assert 'id="regen-go" class="button si-btn" disabled>' in html

    def test_the_go_labels_are_whole_messages(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())

        html = text(env.page(song))

        assert "Retime in Mandarin" in html and "Retime in Cantonese" in html

    def test_an_english_song_regenerates_in_one_tap(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert 'id="regen-panel"' not in html and 'aria-controls="regen-panel"' not in html
        assert "$('#regenerate').on('click', regenerate);" in html

    def test_a_chinese_song_that_replays_a_caption_has_no_panel(self, env):
        """It can't be retimed from a pick, so the language can't be changed in place."""
        bundle = caption_bundle()
        bundle["lyrics"] = {**bundle["lyrics"], "lines": CHINESE_LINES}
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        env.k.song_manager.get_language.return_value = "zh"

        html = text(env.page(song))

        assert "Mandarin" in self.row(html) and 'id="regen-panel"' not in html

    def test_a_busy_chinese_song_cannot_open_the_panel(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())
        env.k.song_manager.get_language.return_value = "zh"
        env.processing.pending_jobs = [song]

        html = text(env.page(song))

        assert re.search(r'id="regenerate"[^>]* disabled>', html)

    def test_the_alignment_of_a_chinese_song_counts_characters(self, env):
        bundle = custom_bundle()
        bundle["pipeline_decisions"] = {"method_used": "ctc"}
        bundle["output_summary"] = {"line_count": 10, "lines_with_words": 10}
        bundle["ctc"] = {"long_sweeps": []}

        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert "of 10 lines have every character timed" in html
        assert "every word timed" not in html

    def post(self, env, song, language):
        return env.client.post("/song_info/language", json={"song": song, "language": language})

    def test_a_guest_cannot(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())
        env.admin = False

        assert self.post(env, song, "zh").status_code == 403
        env.k.song_manager.set_language.assert_not_called()

    def test_a_genius_song_is_retimed_with_the_new_language(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())

        response = self.post(env, song, "yue")

        assert response.get_json() == {"success": True, "queued": True}
        env.k.song_manager.set_language.assert_called_once_with(song, "yue")
        [job] = [c.args[0] for c in env.processing.enqueue_regen.call_args_list]
        assert (job.label, job.reset) == ("Regenerate", False)

    def test_a_song_with_no_pick_to_retime_from_is_listed_instead(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4")

        response = self.post(env, song, "zh")

        assert response.get_json() == {"success": True, "queued": False}
        env.processing.enqueue_regen.assert_not_called()
        assert env.k.library_tools.pick_reason(song) == "chinese"

    @pytest.mark.parametrize("language", [None, "ja", 5, ["zh"]])
    def test_an_unknown_language_is_refused(self, env, language):
        song = env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())

        response = self.post(env, song, language)

        assert response.status_code == 400
        env.k.song_manager.set_language.assert_not_called()

    def test_a_path_outside_the_library_is_refused(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", chinese_genius_bundle())

        assert self.post(env, str(env.folder / "elsewhere.mp4"), "zh").status_code == 400


class TestRestoreRoute:
    BACKUP = "20261019T175506Z"

    def song_with_backup(self, env) -> str:
        stem = "A---aaaaaaaaaaa"
        song = env.add_song(f"{stem}.mp4", poor_genius_bundle())
        write_bundle(
            env.folder,
            stem,
            root=env.folder / "regen_backups" / self.BACKUP,
            captured_at="2026-09-21T10:00:00+00:00",
            **poor_genius_bundle(),
        )
        return song

    def restore(self, env, song, backup=BACKUP):
        return env.client.post("/song_info/restore", json={"song": song, "backup": backup})

    def test_a_backup_row_offers_restore_and_the_current_one_does_not(self, env):
        history = text(env.page(self.song_with_backup(env))).split('id="tab-history"')[1]

        assert history.count('class="button si-btn restore"') == 1
        assert f'data-folder="{self.BACKUP}"' in history

    def test_song_info_tags_a_restored_song_with_its_version_date(self, env):
        song = self.song_with_backup(env)

        before = text(env.page(song))
        self.restore(env, song)
        after = text(env.page(song))

        assert "was put back by hand" not in before
        assert "The version of 21 Sep 2026 was put back by hand" in after

    def test_restoring_pins_the_song_to_that_version(self, env):
        song = self.song_with_backup(env)

        response = self.restore(env, song)

        assert response.get_json() == {"success": True}
        pin = read_pin(env.folder, "A---aaaaaaaaaaa")
        assert (pin.captured_at, pin.backup) == ("2026-09-21T10:00:00+00:00", self.BACKUP)

    def test_a_restored_song_leaves_the_open_run_and_a_refused_one_does_not(self, env):
        song = self.song_with_backup(env)
        env.k.library_tools.song_restored = MagicMock()

        env.processing.get_active_job.return_value = song
        self.restore(env, song)
        env.k.library_tools.song_restored.assert_not_called()

        env.processing.get_active_job.return_value = None
        self.restore(env, song)
        env.k.library_tools.song_restored.assert_called_once_with(song)

    def test_a_song_on_the_tv_is_refused_in_restore_terms(self, env):
        song = self.song_with_backup(env)
        env.k.playback_controller.now_playing_filename = song

        message = self.restore(env, song).get_json()["error"]

        assert "restored" in message
        assert "renamed" not in message

    def test_a_guest_cannot(self, env):
        song = self.song_with_backup(env)
        env.admin = False

        assert self.restore(env, song).status_code == 403
        assert read_pin(env.folder, "A---aaaaaaaaaaa") is None

    @pytest.mark.parametrize("body", [{}, {"backup": "x"}, {"song": "nope", "backup": "x"}, [1]])
    def test_a_missing_song_or_backup_is_rejected(self, env, body):
        self.song_with_backup(env)

        response = env.client.post("/song_info/restore", json=body)

        assert response.status_code == 400
        assert response.get_json()["success"] is False

    def test_a_backup_that_is_not_there_is_refused_with_a_message(self, env):
        song = self.song_with_backup(env)

        response = self.restore(env, song, backup="../elsewhere")

        assert response.status_code == 400
        assert response.get_json()["success"] is False
        assert read_pin(env.folder, "A---aaaaaaaaaaa") is None

    def test_a_song_a_job_has_is_refused_and_nothing_changes(self, env):
        song = self.song_with_backup(env)
        env.processing.get_active_job.return_value = song

        response = self.restore(env, song)

        assert response.status_code == 409
        assert read_pin(env.folder, "A---aaaaaaaaaaa") is None
        assert [p.name for p in (env.folder / "regen_backups").iterdir()] == [self.BACKUP]


class TestRegenerateRoute:
    def test_a_guest_cannot(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.admin = False

        response = env.regenerate(song)

        assert response.status_code == 403
        assert response.get_json()["success"] is False
        env.processing.enqueue_regen.assert_not_called()

    @pytest.mark.parametrize("body", [{"song": None}, {"song": ["a"]}, {}, [1]])
    def test_a_missing_or_malformed_song_is_rejected(self, env, body):
        env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

        response = env.client.post("/song_info/regenerate", json=body)

        assert response.status_code == 400
        assert response.get_json()["success"] is False

    def test_a_path_outside_the_library_is_rejected_and_nothing_is_backed_up(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        outside = env.folder / "elsewhere.mp4"  # regenerable, but not in the library
        outside.write_bytes(b"")
        write_bundle(env.folder, outside.stem, **poor_genius_bundle())

        assert env.regenerate(str(outside)).status_code == 400
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    def test_queues_one_job_and_backs_up_only_that_song(self, env):
        mine = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.add_song("B---bbbbbbbbbbb.mp4", poor_genius_bundle())

        response = env.regenerate(mine)

        assert response.get_json() == {"success": True}
        env.processing.enqueue_regen.assert_called_once()
        regen = env.processing.enqueue_regen.call_args.args[0]
        assert str(regen.song.song_path) == mine
        assert regen.label == "Regenerate" and regen.reset is False
        [backup] = env.folder.glob("regen_backups/*")
        assert [p.name for p in (backup / "alignment_debug").iterdir()] == ["A---aaaaaaaaaaa.json"]

    def test_a_busy_song_is_refused(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.processing.get_active_job.return_value = song

        response = env.regenerate(song)

        assert response.status_code == 400
        assert "waiting or running" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()

    def test_a_song_with_no_pick_says_to_repair_it_first(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4")

        response = env.regenerate(song)

        assert response.status_code == 400
        assert "Repair lyrics" in response.get_json()["error"]


class TestEditWordsButton:
    @pytest.mark.parametrize("source", CUE_SOURCES)
    def test_a_cue_song_links_to_the_edit_page_between_repair_and_regenerate(self, env, source):
        html = text(env.page(env.add_cue_song(source)))

        assert (
            'id="edit-words" class="button si-btn" data-href="/song_info/edit_words?song=' in html
        )
        assert (
            html.index('id="repair"')
            < html.index('id="edit-words"')
            < html.index('id="regenerate"')
        )
        assert "disabled>Edit words" not in html

    def test_a_busy_song_has_it_disabled(self, env):
        song = env.add_cue_song()
        env.processing.pending_jobs = [song]

        assert "disabled>Edit words" in text(env.page(song))

    def test_a_song_not_timed_from_a_cue_sheet_has_none(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert 'id="edit-words"' not in html
        assert 'id="repair"' in html

    def test_a_song_with_no_bundle_has_none(self, env):
        assert 'id="edit-words"' not in text(env.page(env.add_song("A---aaaaaaaaaaa.mp4")))

    def test_a_sheet_that_cannot_be_read_still_has_it_and_the_page_still_opens(self, env):
        response = env.page(env.add_cue_song(srt_text=OUT_OF_RANGE_SRT))

        assert response.status_code == 200
        assert 'id="edit-words"' in text(response)

    def test_a_song_that_is_not_a_video_has_none(self, env):
        song = env.folder / "Track---aaaaaaaaaaa.mp3"
        song.write_bytes(b"")
        env.songs.add(str(song))

        assert 'id="edit-words"' not in text(env.page(str(song)))


class TestEditWordsPage:
    def page(self, env, song):
        return env.client.get("/song_info/edit_words", query_string={"song": song})

    @staticmethod
    def opened_with(html: str) -> list[str]:
        return json.loads(re.search(r"var ORIG = (\[.*?\]);", html).group(1))

    def test_a_guest_is_sent_back_to_the_browser(self, env):
        song = env.add_cue_song()
        env.admin = False

        response = self.page(env, song)

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/__stub/files.browse")

    def test_a_path_outside_the_library_is_rejected(self, env):
        env.add_cue_song()
        outside = env.folder / "elsewhere.mp4"
        outside.write_bytes(b"")

        assert self.page(env, str(outside)).status_code == 400
        assert env.client.get("/song_info/edit_words").status_code == 400

    def test_a_song_that_is_not_a_video_goes_back_to_song_info(self, env):
        song = env.folder / "Track---aaaaaaaaaaa.mp3"
        song.write_bytes(b"")
        env.songs.add(str(song))

        response = self.page(env, str(song))

        assert response.status_code == 302
        assert response.headers["Location"].startswith("/song_info?song=")

    def test_a_song_with_no_cue_sheet_goes_back_to_song_info_without_a_word(self, env):
        response = self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle()))

        assert response.status_code == 302
        assert response.headers["Location"].startswith("/song_info?song=")
        with env.client.session_transaction() as session:
            assert not session.get("_flashes")

    def test_a_sheet_that_cannot_be_read_goes_back_to_song_info_with_the_reason(self, env):
        response = self.page(env, env.add_cue_song(srt_text=OUT_OF_RANGE_SRT))

        assert response.status_code == 302
        assert response.headers["Location"].startswith("/song_info?song=")
        with env.client.session_transaction() as session:
            [(category, message)] = session["_flashes"]
        assert category == "is-danger"
        assert "can't be read or hold no lyric lines" in message

    def test_the_page_lists_each_line_with_its_number_and_start_time(self, env):
        html = text(self.page(env, env.add_cue_song()))

        assert html.count('class="ew-row"') == len(EDIT_LINES)
        for number, (line, (start, _end)) in enumerate(zip(EDIT_LINES, EDIT_SPANS), start=1):
            assert f">{line}</textarea>" in html
            assert (
                f"<span>{number}</span><b>{round(start) // 60}:{round(start) % 60:02d}</b>" in html
            )
        assert f'maxlength="{EDIT_LINE_MAX_CHARS}"' in html

    def test_the_lines_are_the_cleaned_ones_the_cue_route_times(self, env):
        sheet = cues_to_srt(
            ["(soft music)", "ROY: Carry me (oh) home", "Down by the old mill"], EDIT_SPANS[:3]
        )

        html = text(self.page(env, env.add_cue_song(srt_text=sheet)))

        assert self.opened_with(html) == ["Carry me home", "Down by the old mill"]
        assert html.count('class="ew-row"') == 2
        assert "ROY" not in html and "soft music" not in html

    @pytest.mark.parametrize(
        "source, name",
        [("caption", "YouTube captions"), ("movie", "Movie subtitles"), ("lrclib", "LRCLIB")],
    )
    def test_the_page_names_the_source_and_counts_the_lines(self, env, source, name):
        html = text(self.page(env, env.add_cue_song(source)))

        assert f"Source: {name} · 5 lines" in html
        assert self.opened_with(html) == EDIT_LINES

    def test_the_page_names_the_sheet_it_shows_not_the_one_the_bundle_recorded(self, env):
        """The next run reads the sheet on disk, whatever the last run's bundle says."""
        song = env.add_cue_song("caption")
        lrclib_lines = ["Other words one", "Other words two"]
        write_sheet(
            env.folder,
            Path(song).stem,
            cues_to_srt(lrclib_lines, EDIT_SPANS[:2]),
            CUE_SOURCES["lrclib"][1],
        )

        html = text(self.page(env, song))

        assert "Source: LRCLIB · 2 lines" in html
        assert self.opened_with(html) == lrclib_lines

    def test_an_edited_sheet_is_named_as_one_whatever_the_bundle_recorded(self, env):
        song = env.add_cue_song("caption")
        write_sheet(env.folder, Path(song).stem, EDIT_SRT, CUE_SOURCES["lrclib"][2])

        assert "Source: LRCLIB (edited) · 5 lines" in text(self.page(env, song))

    def test_an_edited_automatic_sheet_reads_auto_edited_in_one_bracket(self, env):
        song = env.add_cue_song("caption")
        write_sheet(env.folder, Path(song).stem, EDIT_SRT, ".lrclib-auto-edited.srt")

        assert "Source: LRCLIB (auto, edited) · 5 lines" in text(self.page(env, song))

    def test_a_line_is_escaped_in_its_box(self, env):
        sheet = cues_to_srt(['Rock & roll "forever"', "Carry me home"], EDIT_SPANS[:2])

        html = text(self.page(env, env.add_cue_song(srt_text=sheet)))

        assert ">Rock &amp; roll &#34;forever&#34;</textarea>" in html

    @pytest.mark.parametrize(
        "source, kept", [("caption", True), ("lrclib", True), ("movie", False)]
    )
    def test_the_tip_says_whether_parentheses_are_kept(self, env, source, kept):
        html = text(self.page(env, env.add_cue_song(source)))

        assert ("is kept for backing vocals" in html) is kept
        assert ("Put a space on each side of (parentheses)" in html) is kept
        assert ("Parentheses, brackets and singer names are not kept" in html) is not kept

    def test_save_starts_off_and_the_boxes_open(self, env):
        html = text(self.page(env, env.add_cue_song()))

        boxes = re.findall(r"<textarea[^>]*>", html)
        assert len(boxes) == len(EDIT_LINES)
        assert not any("disabled" in box for box in boxes)
        assert 'id="ew-save" class="button is-primary" disabled' in html
        assert "regen waiting or running" not in html

    def test_a_busy_song_has_its_boxes_locked_and_says_why(self, env):
        song = env.add_cue_song()
        env.processing.pending_jobs = [song]

        html = text(self.page(env, song))

        assert html.count('placeholder="Line dropped" disabled>') == len(EDIT_LINES)
        assert "This song has a regen waiting or running." in html
        assert 'href="/__stub/processing.processing"' in html


class TestEditWordsRoute:
    @pytest.fixture
    def song(self, env):
        return env.add_cue_song()

    def save(self, env, song, lines=None, original=EDIT_LINES, **body):
        payload = {"song": song, "original": original, "lines": lines or fixed(), **body}
        return env.client.post("/song_info/edit_words", json=payload)

    def queued(self, env):
        env.processing.enqueue_regen.assert_called_once()
        return env.processing.enqueue_regen.call_args.args[0]

    def test_a_guest_cannot(self, env, song):
        env.admin = False

        assert self.save(env, song).status_code == 403
        env.processing.enqueue_regen.assert_not_called()

    @pytest.mark.parametrize("body", [{"song": None}, {"song": ["a"]}, {}, [1]])
    def test_a_missing_or_malformed_song_is_rejected(self, env, song, body):
        assert env.client.post("/song_info/edit_words", json=body).status_code == 400
        env.processing.enqueue_regen.assert_not_called()

    def test_a_path_outside_the_library_is_rejected_and_nothing_is_backed_up(self, env, song):
        outside = env.folder / "elsewhere.mp4"
        outside.write_bytes(b"")
        write_bundle(env.folder, outside.stem, **caption_bundle())

        assert self.save(env, str(outside)).status_code == 400
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    def test_a_save_queues_an_edit_that_passes_the_pages_lines_through(self, env, song):
        response = self.save(env, song)

        assert response.get_json() == {"success": True}
        regen = self.queued(env)
        assert (regen.label, regen.reset, str(regen.song.song_path)) == ("Edit words", False, song)
        assert cue_spans_from_srt(regen.song.plan.custom_text) == (fixed(), EDIT_SPANS)

    def test_a_cleared_line_is_dropped_with_its_time(self, env, song):
        lines = fixed()
        lines[2] = ""

        assert self.save(env, song, lines).get_json() == {"success": True}

        texts, spans = cue_spans_from_srt(self.queued(env).song.plan.custom_text)
        assert texts == [line for i, line in enumerate(fixed()) if i != 2]
        assert spans == [span for i, span in enumerate(EDIT_SPANS) if i != 2]

    def test_a_save_the_cleaning_would_change_answers_with_the_cleaned_lines(self, env, song):
        lines = fixed()
        lines[1] = "MARA: Carry us home"
        lines[3] = "1 2 3"

        response = self.save(env, song, lines)

        body = response.get_json()
        assert response.status_code == 400
        assert body["success"] is False
        assert body["error"] == (
            "The lyric cleaning would change some lines. Check them and save again."
        )
        assert body["cleaned"] == {"1": "Carry us home", "3": ""}
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    @pytest.mark.parametrize(
        "change, message",
        [
            ({"original": EDIT_LINES[:-1]}, STALE_MESSAGE),
            ({"original": None}, STALE_MESSAGE),
            ({"lines": EDIT_LINES[:-1]}, STALE_MESSAGE),
            ({"lines": "Moon on the river"}, STALE_MESSAGE),
            ({"lines": list(EDIT_LINES)}, "No line was changed."),
            ({"lines": [""] * len(EDIT_LINES)}, "Every line is cleared."),
            ({"lines": ["a" * (EDIT_LINE_MAX_CHARS + 1), *EDIT_LINES[1:]]}, "Line 1 is too long."),
        ],
        ids=[
            "stale_original",
            "no_original",
            "short_lines",
            "text_lines",
            "nothing_changed",
            "all_cleared",
            "too_long",
        ],
    )
    def test_a_refused_save_carries_its_message_and_queues_nothing(
        self, env, song, change, message
    ):
        payload = {"song": song, "original": EDIT_LINES, "lines": fixed(), **change}

        response = env.client.post("/song_info/edit_words", json=payload)

        body = response.get_json()
        assert response.status_code == 400
        assert body["success"] is False
        assert message in body["error"]
        assert "cleaned" not in body
        env.processing.enqueue_regen.assert_not_called()

    def test_a_save_with_no_lines_is_stale(self, env, song):
        response = env.client.post("/song_info/edit_words", json={"song": song})

        assert response.status_code == 400
        assert response.get_json()["error"] == STALE_MESSAGE

    def test_a_busy_song_is_refused(self, env, song):
        env.processing.get_active_job.return_value = song

        response = self.save(env, song)

        assert response.status_code == 400
        assert response.get_json()["error"] == "This song has a regen waiting or running."
        env.processing.enqueue_regen.assert_not_called()

    def test_a_song_with_no_cue_sheet_is_refused(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

        response = self.save(env, song)

        assert response.status_code == 400
        assert "isn't timed from a caption" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()

    def test_a_sheet_that_cannot_be_read_is_refused_with_the_reason(self, env):
        song = env.add_cue_song(srt_text=OUT_OF_RANGE_SRT)

        response = self.save(env, song)

        assert response.status_code == 400
        assert "can't be read or hold no lyric lines" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))


def fixed() -> list[str]:
    """The cue song's lines with one word fixed in the second."""
    lines = list(EDIT_LINES)
    lines[1] = "Carry us home"
    return lines


class TestEditedLabels:
    """An edit shows only where a label is written: the source's name, route text, History."""

    NAMES = [
        ("caption", "YouTube captions"),
        ("movie", "Movie subtitles"),
        ("lrclib", "LRCLIB"),
    ]

    @pytest.mark.parametrize("source, name", NAMES)
    def test_the_lyrics_tile_and_source_row_read_edited(self, env, source, name):
        html = text(env.page(env.add_cue_song(source, edited=True)))

        assert f'<span class="si-value">{name} (edited)</span>' in html
        assert f'<span class="si-val">{name} (edited)</span>' in html

    @pytest.mark.parametrize("source, name", NAMES)
    def test_a_plain_cue_song_reads_as_it_did(self, env, source, name):
        html = text(env.page(env.add_cue_song(source)))

        assert f'<span class="si-val">{name}</span>' in html
        assert "(edited)" not in html and "edited here" not in html

    @pytest.mark.parametrize("source", CUE_SOURCES)
    def test_the_alignment_tab_says_the_words_were_edited(self, env, source):
        html = text(env.page(env.add_cue_song(source, edited=True)))

        assert "own line times. The words were edited here." in html

    @staticmethod
    def history(html: str) -> str:
        return html.split('id="tab-history"')[1]

    def backup(self, env, bundle: dict) -> None:
        write_bundle(
            env.folder,
            "A---aaaaaaaaaaa",
            root=env.folder / "regen_backups" / "20261019T175506Z",
            captured_at="2026-09-21T10:00:00+00:00",
            **bundle,
        )

    def old_version(self, source: str, *, edited: bool, lines=EDIT_LINES) -> dict:
        """A backed-up version of the cue song, as the bundle of its run left it."""
        origin, suffix, edited_suffix = CUE_SOURCES[source]
        path = f"lyrics/A---aaaaaaaaaaa{edited_suffix if edited else suffix or '.en.srt'}"
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": origin, "source_path": path, "lines": list(lines)}
        return bundle

    @pytest.mark.parametrize("source, name", NAMES[:2] + [("lrclib", "LRCLIB timing")])
    def test_the_history_row_of_an_edited_version_reads_edited(self, env, source, name):
        song = env.add_cue_song(source, edited=True)
        self.backup(env, self.old_version(source, edited=False))

        history = self.history(text(env.page(song)))

        assert f"{name} (edited)" in history
        assert history.count("(edited)") == 1  # not the backup under it

    def test_an_edit_is_a_change_of_pick_though_the_lines_are_the_same(self, env):
        song = env.add_cue_song("lrclib", edited=True)
        self.backup(env, self.old_version("lrclib", edited=False))

        history = self.history(text(env.page(song)))

        assert 'class="si-chg">LRCLIB timing (edited)' in history
        assert history.count("si-chg") == 1

    @pytest.mark.parametrize(
        ("older_lines", "changed"), [(EDIT_LINES, False), (["won", *EDIT_LINES[1:]], True)]
    )
    @pytest.mark.parametrize("source", CUE_SOURCES)
    def test_a_second_edit_is_a_change_only_when_the_words_differ(
        self, env, source, older_lines, changed
    ):
        song = env.add_cue_song(source, edited=True)
        self.backup(env, self.old_version(source, edited=True, lines=older_lines))

        history = self.history(text(env.page(song)))

        assert (history.count("si-chg") == 1) is changed

    @pytest.mark.parametrize(
        ("older_lines", "changed"), [(EDIT_LINES, False), (["won", *EDIT_LINES[1:]], True)]
    )
    def test_two_caption_versions_compare_by_their_lines(self, env, older_lines, changed):
        song = env.add_cue_song("caption")
        self.backup(env, self.old_version("caption", edited=False, lines=older_lines))

        history = self.history(text(env.page(song)))

        assert ('class="si-chg">YouTube captions' in history) is changed
        assert "(edited)" not in history

    @pytest.mark.parametrize(
        "source, name",
        [("caption", "YouTube caption"), ("movie", "Movie subtitles"), ("lrclib", "LRCLIB timing")],
    )
    def test_the_repair_page_tags_the_edited_source_current_edited(self, env, source, name):
        html = text(
            env.client.get(
                "/song_info/repair", query_string={"song": env.add_cue_song(source, edited=True)}
            )
        )

        assert "current (edited)" in card(html, source)
        assert html.count("current (edited)") == 1
        assert 'var CURRENT_SOURCE = "%s"' % source in html

    def test_the_repair_page_starts_the_genius_box_from_the_file_name(self, env):
        song = env.add_song("Pop Song (Official Video)---aaaaaaaaaaa.mp4")

        html = text(env.client.get("/song_info/repair", query_string={"song": song}))

        start = re.search(r"var GENIUS_START = (\{.*?\});", html).group(1)
        assert json.loads(start) == {
            "file_title": "Pop Song (Official Video)",
            "query": "Pop Song",
        }

    @pytest.mark.parametrize("source", ["movie", "lrclib"])
    def test_the_repair_page_tags_a_plain_sheet_current(self, env, source):
        html = text(
            env.client.get("/song_info/repair", query_string={"song": env.add_cue_song(source)})
        )

        assert "rp-tag" in card(html, source)
        assert "(edited)" not in html.split("<script>")[0]
        assert "current (edited)" not in card(html, source)

    @pytest.mark.parametrize(
        ("suffix", "tag"),
        [
            (".lrclib-auto.srt", "current (auto)"),
            (".lrclib-auto-edited.srt", "current (auto, edited)"),
        ],
    )
    def test_the_repair_page_tags_the_downloads_lrclib_pick_current_auto(self, env, suffix, tag):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_auto_srt", "genius": GENIUS, "lines": ["one"]}
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=suffix)

        html = text(env.client.get("/song_info/repair", query_string={"song": song}))

        assert f'<span class="rp-tag">{tag}</span>' in card(html, "lrclib")

    @pytest.mark.parametrize(
        "source, now",
        [
            ("caption", "Now: YouTube captions (edited)"),
            ("movie", "Now: movie subtitles (edited)"),
            ("lrclib", "Now: LRCLIB timing (edited)"),
        ],
    )
    def test_the_bulk_runs_now_reads_edited_and_the_song_is_kept(self, env, source, now):
        env.add_cue_song(source, edited=True)
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)

        [song] = env.client.get("/library/run/status").get_json()["songs"]

        assert song["now"] == now
        assert song["group"] == "reuse"

    @pytest.mark.parametrize(
        "source, name", [("caption", "caption"), ("movie", "movie"), ("lrclib", "lrc")]
    )
    def test_an_edited_song_stays_on_its_sources_list_and_count(self, env, source, name):
        env.add_cue_song(source, edited=True)

        assert len(song_list(env, name)) == 1
        assert env.client.get("/library/overview").get_json()[name] == 1


class TestOverviewRoute:
    def test_counts(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())
        env.add_song("B---bbbbbbbbbbb.mp4", poor_genius_bundle())
        env.add_song("C---ccccccccccc.mp4")

        counts = env.client.get("/library/overview").get_json()

        assert counts == {
            "behind": 0,
            "restored": 0,
            "poor": 1,
            "no_lyrics": 0,
            "caption": 1,
            "movie": 0,
            "lrc": 0,
            "lrc_auto": 0,
            "genius": 1,
            "custom": 0,
            "no_timed_source": 1,  # the Genius song is joint-timed with no LRC beside it
            "all": 3,
        }

    def test_a_guest_gets_403_json(self, env):
        env.admin = False

        response = env.client.get("/library/overview")

        assert response.status_code == 403
        assert response.get_json()["success"] is False


def song_list(env, name: str) -> list[dict]:
    response = env.client.get("/library/songs", query_string={"list": name})
    assert response.status_code == 200
    assert response.get_json()["success"] is True
    return response.get_json()["rows"]


def song_arg(url: str) -> bytes:
    """The song a link's query names, as the file name's raw bytes."""
    query = dict(pair.split("=", 1) for pair in urlsplit(url).query.split("&"))
    return unquote_to_bytes(query["song"])


class TestSongListsRoute:
    def test_each_row_has_its_name_subline_and_song_info_link(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.add_song("B---bbbbbbbbbbb.mp4", caption_bundle())

        poor = song_list(env, "poor")
        assert poor == [
            {
                "name": "A",  # the display name drops the id
                "artist": "",
                "song": "A",
                "subline": "38 of 89 lines guessed",
                "info_url": "/song_info?song=" + quote(song),
                "repair_url": "/song_info/repair?song=" + quote(song, safe="/") + "&source=caption",
            }
        ]

        everything = song_list(env, "all")
        assert [row["name"] for row in everything] == ["A", "B"]
        assert everything[1]["subline"] == "Up to date"

    def test_each_row_splits_its_name_into_artist_and_song_as_queue_does(self, env):
        env.add_song("Queen - Bohemian Rhapsody---aaaaaaaaaaa.mp4", caption_bundle())
        env.add_song("Just A Title---bbbbbbbbbbb.mp4", caption_bundle())

        rows = {row["name"]: row for row in song_list(env, "all")}

        queen, plain = rows["Queen - Bohemian Rhapsody"], rows["Just A Title"]
        assert (queen["artist"], queen["song"]) == ("Queen", "Bohemian Rhapsody")
        assert (plain["artist"], plain["song"]) == ("", "Just A Title")

    def test_sublines_for_the_other_lists(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", {**caption_bundle(), "schema_version": 9})
        song = env.add_song("B---bbbbbbbbbbb.mp4")
        (env.folder / "karaoke").mkdir()
        (env.folder / "karaoke" / "B---bbbbbbbbbbb.ass").write_text("", encoding="utf-8")
        env.add_song("C---ccccccccccc.mp4")

        assert [row["subline"] for row in song_list(env, "behind")] == ["Version 9"]
        assert [row["subline"] for row in song_list(env, "no_lyrics")] == ["Transcribed"]
        assert [row["subline"] for row in song_list(env, "all")] == [
            "Behind (v9)",
            "No lyrics",
            "Not processed",
        ]
        assert Path(song).exists()

    def test_a_restored_song_is_on_its_own_list_with_the_date_of_its_version(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", {**caption_bundle(), "schema_version": 9})
        write_pin(env.folder, "A---aaaaaaaaaaa", Pin("2026-11-12T08:00:00Z", "20261201T000000Z"))

        assert [row["subline"] for row in song_list(env, "restored")] == [
            "Restored version of 12 Nov 2026"
        ]
        assert song_list(env, "behind") == []
        assert [row["subline"] for row in song_list(env, "all")] == ["Restored"]

    def test_an_empty_list_has_no_rows(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())

        assert song_list(env, "behind") == []

    def test_an_unknown_or_missing_list_is_rejected(self, env):
        for response in (
            env.client.get("/library/songs?list=bogus"),
            env.client.get("/library/songs"),
        ):
            assert response.status_code == 400
            assert response.get_json()["success"] is False

    def test_a_guest_gets_403_json(self, env):
        env.admin = False

        response = env.client.get("/library/songs?list=all")

        assert response.status_code == 403
        assert response.get_json()["success"] is False

    def test_the_song_info_link_survives_a_name_with_url_characters(self, env):
        env.add_song("Rock & Roll #1 100% Café---aaaaaaaaaaa.mp4", caption_bundle())

        (row,) = song_list(env, "all")
        page = env.client.get(row["info_url"])

        assert page.status_code == 200
        assert "Rock &amp; Roll #1 100% Café" in text(page)

    def test_the_by_source_lists_pick_their_songs(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())
        env.add_song("B---bbbbbbbbbbb.mp4", movie_bundle())
        env.add_song("C---ccccccccccc.mp4", poor_genius_bundle())
        env.add_song("D---ddddddddddd.mp4", custom_bundle())

        assert [r["name"] for r in song_list(env, "caption")] == ["A"]
        assert [r["name"] for r in song_list(env, "movie")] == ["B"]
        assert [r["name"] for r in song_list(env, "genius")] == ["C"]
        assert [r["name"] for r in song_list(env, "custom")] == ["D"]
        assert [r["name"] for r in song_list(env, "no_timed_source")] == ["C", "D"]

    def test_the_cue_lists_say_cue_align(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())
        env.add_song("B---bbbbbbbbbbb.mp4", movie_bundle())

        assert [r["subline"] for r in song_list(env, "caption")] == ["Cue align"]
        assert [r["subline"] for r in song_list(env, "movie")] == ["Cue align"]

    def test_the_automatic_lrclib_list_holds_only_what_the_download_picked(self, env):
        hand, auto = caption_bundle(), caption_bundle()
        hand["lyrics"] = {"origin": "lrclib_srt", "lines": ["one"]}
        auto["lyrics"] = {"origin": "lrclib_auto_srt", "lines": ["one"]}
        env.add_song("A---aaaaaaaaaaa.mp4", hand)
        env.add_song("B---bbbbbbbbbbb.mp4", auto)

        assert [r["name"] for r in song_list(env, "lrc")] == ["A"]
        assert [r["name"] for r in song_list(env, "lrc_auto")] == ["B"]
        assert [r["subline"] for r in song_list(env, "lrc_auto")] == ["Cue align"]
        assert env.client.get("/library/overview").get_json()["lrc_auto"] == 1

    @staticmethod
    def joint_bundle(*, ytasr: bool = False, fill: dict | None = None, match=None) -> dict:
        """A Genius song on the joint route with the given LRCLIB record and fill."""
        bundle = poor_genius_bundle()
        bundle["lyrics"] = {"origin": "genius", "genius": GENIUS, "lines": ["one"]}
        if ytasr:
            bundle["lyrics"]["ytasr"] = {"asr_file": "subtitles/x.en.asr.json3"}
        if match:
            bundle["lyrics"]["lrclib"] = match
        bundle["joint_stats"]["lrclib_fill"] = fill or {}
        return bundle

    def test_a_joint_song_says_what_lrclib_did(self, env):
        used = {"eligible": True, "filled_lids": [1, 2, 3]}
        env.add_song("A---aaaaaaaaaaa.mp4", self.joint_bundle(fill=used, match=LRCLIB_MATCH))
        env.add_song(
            "B---bbbbbbbbbbb.mp4",
            self.joint_bundle(fill={"eligible": True, "filled_lids": [1]}, match=LRCLIB_MATCH),
        )
        env.add_song("C---ccccccccccc.mp4", self.joint_bundle(match=LRCLIB_MATCH))
        skipped = env.add_song("D---ddddddddddd.mp4", self.joint_bundle())
        lrclib.write_skip_marker(lrclib.lrc_path(Path(skipped)))
        unreadable = env.add_song("E---eeeeeeeeeee.mp4", self.joint_bundle(match=LRCLIB_MATCH))
        lrclib.lrc_path(Path(unreadable)).write_bytes(b"[00:01.00]caf\xe9\n")

        assert [r["subline"] for r in song_list(env, "genius")] == [
            "LRCLIB filled 3 lines",
            "LRCLIB filled 1 line",
            "LRCLIB not used",
            "LRCLIB skipped",
            "LRC can't be read",
        ]

    def test_a_joint_song_with_captions_says_so_first(self, env):
        env.add_song(
            "A---aaaaaaaaaaa.mp4",
            self.joint_bundle(
                ytasr=True, fill={"eligible": True, "filled_lids": [1, 2]}, match=LRCLIB_MATCH
            ),
        )

        assert [r["subline"] for r in song_list(env, "genius")] == [
            "with captions · LRCLIB filled 2 lines"
        ]

    def test_a_joint_song_without_a_recorded_match_goes_by_the_disk(self, env):
        """A bundle from before schema 9 records no match, yet an LRC may sit beside the song."""
        bare = env.add_song("A---aaaaaaaaaaa.mp4", self.joint_bundle())
        env.add_song("B---bbbbbbbbbbb.mp4", self.joint_bundle())
        lrc = lrclib.lrc_path(Path(bare))
        lrc.parent.mkdir(exist_ok=True)
        lrc.write_text("[00:01.00]one\n", encoding="utf-8")

        assert [r["subline"] for r in song_list(env, "genius")] == [
            "LRC on disk",
            "no LRCLIB match",
        ]
        assert [r["name"] for r in song_list(env, "no_timed_source")] == ["B"]

    def test_a_joint_song_links_to_repair_with_its_caption_picked(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

        (row,) = song_list(env, "genius")
        link = urlsplit(row["repair_url"])

        assert link.path == "/song_info/repair"
        assert parse_qs(link.query) == {"song": [song], "source": ["caption"]}

    def test_a_song_with_an_lrc_on_disk_links_to_repair_with_lrclib_timing_picked(self, env):
        song = LrcTimingEnv.song(env)

        (row,) = song_list(env, "genius")

        assert parse_qs(urlsplit(row["repair_url"]).query) == {"song": [song], "source": ["lrclib"]}

    def test_a_skip_marker_is_no_lrc_so_the_link_keeps_the_caption(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        lrclib.write_skip_marker(
            lrclib.lrc_path(Path(song)).parent.mkdir(exist_ok=True) or lrclib.lrc_path(Path(song))
        )

        (row,) = song_list(env, "genius")

        assert parse_qs(urlsplit(row["repair_url"]).query)["source"] == ["caption"]

    def test_the_lrc_list_holds_the_songs_the_last_run_timed_from_an_lrclib_match(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_srt", "lines": ["one"]}
        env.add_song("B---bbbbbbbbbbb.mp4", bundle)

        rows = song_list(env, "lrc")

        assert [r["name"] for r in rows] == ["B"]
        assert [r["subline"] for r in rows] == ["Cue align"]

    def test_a_cue_song_links_to_the_plain_repair_page(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())

        (row,) = song_list(env, "caption")
        link = urlsplit(row["repair_url"])

        assert parse_qs(link.query) == {"song": [song]}

    def test_a_cue_song_with_a_leftover_lrc_still_links_to_the_plain_repair_page(self, env):
        """An earlier Genius run left the LRC; the song is on the cue route already."""
        song = env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())
        lrc = lrclib.lrc_path(Path(song))
        lrc.parent.mkdir(exist_ok=True)
        lrc.write_text("[00:01.00]one\n", encoding="utf-8")

        (row,) = song_list(env, "caption")

        assert parse_qs(urlsplit(row["repair_url"]).query) == {"song": [song]}

    def test_an_lrclib_timed_song_links_to_the_plain_repair_page(self, env):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_srt", "lines": ["one"]}
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        lrc = lrclib.lrc_path(Path(song))
        lrc.parent.mkdir(exist_ok=True)
        lrc.write_text("[00:01.00]one\n", encoding="utf-8")

        (row,) = song_list(env, "lrc")

        assert parse_qs(urlsplit(row["repair_url"]).query) == {"song": [song]}

    def test_a_song_not_processed_links_to_the_plain_repair_page(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4")

        (row,) = song_list(env, "all")

        assert "source" not in parse_qs(urlsplit(row["repair_url"]).query)

    def test_a_file_name_that_is_not_utf8_still_gets_its_links(self, env):
        song = env.add_song("Caf\udce9---aaaaaaaaaaa.mp4", poor_genius_bundle())

        (row,) = song_list(env, "genius")

        assert song_arg(row["info_url"]) == song_arg(row["repair_url"]) == os.fsencode(song)
        assert parse_qs(urlsplit(row["repair_url"]).query)["source"] == ["caption"]


LYRICS = "Line one here\nLine two here\nLine three here\nLine four here"
GENIUS_SONG = GeniusSong(text=LYRICS, title="Defying Gravity", artist="Idina Menzel")


def synced(*lines: str) -> str:
    return "".join(f"[00:{10 + 4 * i:02d}.00] {line}\n" for i, line in enumerate(lines))


def lrclib_record(record_id: int, *lines: str, duration: float = 250.0) -> dict:
    return {
        "id": record_id,
        "trackName": "Defying Gravity",
        "artistName": "Idina Menzel",
        "albumName": "Wicked",
        "duration": duration,
        "syncedLyrics": synced(*lines),
    }


def card(html: str, source: str) -> str:
    """The markup of one lyric-source card on the repair page."""
    start = html.index(f'data-source="{source}"')
    return html[start : html.index("</label>", start)]


SHARED_JS = "/static/library-pages.js"


def shared_script() -> str:
    """The helpers the library pages load before their own script (``fill``, ``el``, ``errorOf``)."""
    path = Path(pikaraoke.__file__).parent / "static" / "library-pages.js"
    return path.read_text(encoding="utf-8")


def assert_loads_shared_helpers(html: str, code: str) -> None:
    """The page loads the shared helpers before its own script and doesn't define them again."""
    tag = f'<script src="{SHARED_JS}"></script>'
    assert tag in html and html.index(tag) < html.index(code)
    for name in ("fill", "el", "errorOf"):
        assert f"function {name}(" not in code
        assert f"var {name} = libraryPages.{name};" in code


def script(html: str) -> str:
    """The repair page's own script block."""
    start = html.rindex("<script>", 0, html.index("var SONG"))
    return html[start : html.index("</script>", start)]


class TestRepairButton:
    def test_a_video_song_links_to_the_repair_page(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert 'id="repair"' in html
        assert 'data-href="/song_info/repair?song=' in html
        assert 'id="repair" class="button is-primary si-btn" data-href' in html
        assert "disabled>Repair lyrics" not in html

    def test_a_song_with_no_pick_can_still_be_repaired(self, env):
        html = text(env.page(env.add_song("A---aaaaaaaaaaa.mp4")))

        assert 'id="repair"' in html
        assert 'id="regenerate"' not in html

    def test_a_busy_song_has_it_disabled(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.processing.pending_jobs = [song]

        assert "disabled>Repair lyrics" in text(env.page(song))

    def test_a_song_that_is_not_a_video_has_no_button(self, env):
        song = env.folder / "Track---aaaaaaaaaaa.mp3"
        song.write_bytes(b"")
        env.songs.add(str(song))

        assert 'id="repair"' not in text(env.page(str(song)))


class TestRepairPage:
    def page(self, env, song):
        return env.client.get("/song_info/repair", query_string={"song": song})

    def test_a_guest_is_sent_back_to_the_browser(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        env.admin = False

        response = self.page(env, song)

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/__stub/files.browse")

    def test_a_path_outside_the_library_is_rejected(self, env):
        env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())
        outside = env.folder / "elsewhere.mp4"
        outside.write_bytes(b"")

        assert self.page(env, str(outside)).status_code == 400
        assert env.client.get("/song_info/repair").status_code == 400

    def test_a_song_that_is_not_a_video_goes_back_to_song_info(self, env):
        song = env.folder / "Track---aaaaaaaaaaa.mp3"
        song.write_bytes(b"")
        env.songs.add(str(song))

        response = self.page(env, str(song))

        assert response.status_code == 302
        assert response.headers["Location"].startswith("/song_info?song=")

    def test_an_english_song_keeps_its_sources_and_has_no_language_row(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        for source in ("caption", "genius", "custom", "movie", "lrclib"):
            assert f'data-source="{source}"' in html
        assert 'data-source="lrclib_lyrics"' not in html
        assert 'id="lang-row"' not in html and "var CHINESE = false" in html

    @pytest.mark.parametrize(
        ("name", "language"), [("獻世---aaaaaaaaaaa.mp4", None), ("A---aaaaaaaaaaa.mp4", "yue")]
    )
    def test_a_chinese_song_lists_only_its_own_sources_and_a_language(self, env, name, language):
        env.k.song_manager.get_language.return_value = language
        html = text(self.page(env, env.add_song(name, poor_genius_bundle())))

        assert "var CHINESE = true" in html
        assert "Step 1 of 2" not in html  # nothing follows: no LRCLIB timing step
        assert "phone-rows.css" in html  # the language toggle's look
        assert 'data-source="genius"' in html and 'data-source="custom"' in html
        assert 'data-source="lrclib_lyrics"' in html
        for hidden in ("caption", "movie", "lrclib"):
            assert f'data-source="{hidden}"' not in html
        assert 'id="movie-section"' not in html and 'id="lrclib-section"' not in html
        row = html.split('id="lang-row"')[1].split("</div>")[0]
        assert row.count('aria-pressed="true"') == (1 if language else 0)

    def test_the_lrclib_lyrics_card_is_current_for_custom_lyrics_taken_from_a_record(self, env):
        bundle = custom_bundle()
        bundle["lyrics"]["lrclib_lyrics"] = {"id": 812, "edited": True}
        env.k.song_manager.get_language.return_value = "zh"
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        write_sheet(env.folder, "A---aaaaaaaaaaa", text="力歇\n世界\n")

        html = text(self.page(env, song))

        assert 'var CURRENT_SOURCE = "lrclib_lyrics"' in html
        assert "rp-tag" in card(html, "lrclib_lyrics") and "rp-tag" not in card(html, "custom")
        assert 'var RECORDED = {"edited": true, "id": 812}' in html
        assert "力歇\n世界" in html.split('id="lyrics-text"')[1].split("</textarea>")[0]

    def test_a_chinese_page_has_no_second_step_and_sends_its_language(self, env):
        env.k.song_manager.get_language.return_value = "zh"
        code = script(text(self.page(env, env.add_song("獻世---aaaaaaaaaaa.mp4", caption_bundle()))))

        assert "if (CHINESE) body.language = state.language;" in code
        assert "(CHINESE && state.language === null)" in code
        assert "send(lyricsBody());" in code
        assert "body.edited = text !== state.lyricsRow.text;" in code

    def test_a_genius_song_is_current_on_the_genius_card(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert 'var CURRENT_SOURCE = "genius"' in html
        assert "var CURRENT_GENIUS_ID = 7" in html
        assert "rp-tag" in card(html, "genius")
        assert "rp-tag" not in card(html, "caption")

    def test_a_custom_lyrics_song_is_current_as_custom(self, env):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "custom", "lines": ["one"]}
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        write_sheet(env.folder, "A---aaaaaaaaaaa")

        html = text(self.page(env, song))

        assert 'var CURRENT_SOURCE = "custom"' in html

    def test_a_movie_subtitles_song_is_current_as_movie(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", movie_bundle())
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=".custom.srt")

        html = text(self.page(env, song))

        assert 'var CURRENT_SOURCE = "movie"' in html

    def test_the_sheet_on_disk_decides_movie_not_the_bundle(self, env):
        """A movie sheet queued over a Genius song is current at once, before the run rewrites its bundle."""
        gone = env.add_song("A---aaaaaaaaaaa.mp4", movie_bundle())
        left = env.add_song("B---bbbbbbbbbbb.mp4", poor_genius_bundle())
        write_sheet(env.folder, "B---bbbbbbbbbbb", suffix=".custom.srt")

        assert "var CURRENT_SOURCE = null" in text(self.page(env, gone))
        assert 'var CURRENT_SOURCE = "movie"' in text(self.page(env, left))

    def test_the_sheet_on_disk_decides_custom_not_the_bundle(self, env):
        """The next regenerate goes by the sheet: gone, nothing is current; left behind, custom is."""
        gone = env.add_song("A---aaaaaaaaaaa.mp4", custom_bundle())
        left = env.add_song("B---bbbbbbbbbbb.mp4", poor_genius_bundle())
        write_sheet(env.folder, "B---bbbbbbbbbbb")

        assert "var CURRENT_SOURCE = null" in text(self.page(env, gone))
        assert 'var CURRENT_SOURCE = "custom"' in text(self.page(env, left))

    @pytest.mark.parametrize("source", ["caption", "genius", "custom", "movie", "lrclib"])
    def test_a_known_source_in_the_link_opens_the_page_with_it_chosen(self, env, source):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

        html = text(
            env.client.get("/song_info/repair", query_string={"song": song, "source": source})
        )

        assert f'var PRESELECT = "{source}"' in html
        assert 'var CURRENT_SOURCE = "genius"' in html  # what is current is still told apart

    @pytest.mark.parametrize("source", ["bogus", "", "lrc", "CAPTION", "transcribe"])
    def test_an_unknown_source_in_the_link_is_ignored(self, env, source):
        song = env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

        html = text(
            env.client.get("/song_info/repair", query_string={"song": song, "source": source})
        )

        assert "var PRESELECT = null" in html

    def test_no_source_in_the_link_preselects_nothing(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))

        assert "var PRESELECT = null" in html

    def test_a_caption_song_is_current_on_the_caption_card(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert 'var CURRENT_SOURCE = "caption"' in html
        assert "rp-tag" in card(html, "caption")
        assert "rp-tag" not in card(html, "genius")

    def test_a_transcribed_song_has_no_current_source_and_the_page_offers_no_transcription(
        self, env
    ):
        song = env.add_song("A---aaaaaaaaaaa.mp4")
        (env.folder / "karaoke").mkdir()
        (env.folder / "karaoke" / "A---aaaaaaaaaaa.ass").write_text("", encoding="utf-8")

        html = text(self.page(env, song))

        assert "var CURRENT_SOURCE = null" in html
        assert 'data-source="transcribe"' not in html
        assert "No lyrics (transcribe)" not in html

    def test_an_unprocessed_song_has_no_current_source(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4")))

        assert "var CURRENT_SOURCE = null" in html
        assert all("rp-tag" not in card(html, s) for s in ("caption", "genius"))

    def test_the_page_knows_whether_the_song_has_a_youtube_id(self, env):
        with_id = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))
        without = text(self.page(env, env.add_song("No Id Song.mp4", caption_bundle())))

        assert "var HAS_YOUTUBE_ID = true" in with_id
        assert "var HAS_YOUTUBE_ID = false" in without

    def test_a_caption_check_that_found_nothing_does_not_rule_out_a_failed_check(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert "No usable English caption found. If YouTube is busy, reload the page" in html
        assert "This video has no English caption." not in html

    def test_a_new_genius_pick_drops_the_lrclib_search_still_loading(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        start = code.index("function geniusOption")
        handler = code[start : code.index("return label;", start)]
        drop = code[code.index("function dropLrclibMatches") :]
        drop = drop[: drop.index("\n    }\n")]

        assert "dropLrclibMatches();" in handler
        assert "state.lrclibSeq++;" in drop and "state.candidates = [];" in drop

    def test_switching_source_drops_the_matches_scored_against_the_other_sources_lyrics(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        start = code.index("function chooseSource")
        handler = code[start : code.index("refreshStep1();", start)]

        assert "if (state.source !== source) dropLrclibMatches();" in handler
        assert handler.index("dropLrclibMatches();") < handler.index("state.source = source;")

    def test_editing_the_custom_lyrics_drops_the_matches_scored_against_the_old_ones(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        start = code.index("$('#custom-text').on('input'")
        handler = code[start : code.index("});", start)]

        assert "dropLrclibMatches();" in handler and "refreshStep1();" in handler

    def test_the_custom_card_follows_the_genius_card_and_says_what_it_takes(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert html.index('data-source="genius"') < html.index('data-source="custom"')
        assert "Type or paste the lyrics, or open a .txt file." in card(html, "custom")
        assert "rp-tag" not in card(html, "custom")

    def test_a_custom_lyrics_song_is_current_on_the_custom_card(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", custom_bundle())
        write_sheet(env.folder, "A---aaaaaaaaaaa")

        html = text(self.page(env, song))

        assert "rp-tag" in card(html, "custom")
        assert all("rp-tag" not in card(html, s) for s in ("caption", "genius"))

    def box(self, html: str) -> str:
        """The text the custom-lyrics box starts with, as the page's markup holds it."""
        start = html.index('<textarea id="custom-text"')
        start = html.index(">", start) + 1
        return html[start : html.index("</textarea>", start)]

    def test_the_box_starts_with_the_sheet_on_disk_escaped_as_text(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", custom_bundle())
        sheet = env.folder / "lyrics" / "A---aaaaaaaaaaa.custom.txt"
        sheet.parent.mkdir()
        sheet.write_text("Tom & Jerry <3 </textarea><b>x</b>\nsecond\n", encoding="utf-8")

        html = text(self.page(env, song))

        assert self.box(html) == (
            "Tom &amp; Jerry &lt;3 &lt;/textarea&gt;&lt;b&gt;x&lt;/b&gt;\nsecond\n"
        )

    def test_without_a_sheet_the_box_starts_with_the_lines_of_the_current_lyrics(self, env):
        bundle = poor_genius_bundle()
        bundle["lyrics"]["lines"] = ["Line one", "Line two & three"]

        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", bundle)))

        assert self.box(html) == "Line one\nLine two &amp; three"

    def test_with_nothing_yet_the_box_starts_empty(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4")))

        assert self.box(html) == ""

    def test_the_lrclib_search_of_a_custom_song_starts_from_what_the_page_knows(self, env):
        genius = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())))
        plain = text(self.page(env, env.add_song("Some Song (Official Video)---bbbbbbbbbbb.mp4")))

        assert 'var CUSTOM_QUERY = "Defying Gravity Kristin Chenoweth";' in genius
        assert 'var CUSTOM_QUERY = "Some Song";' in plain

    def test_a_custom_pick_is_searched_with_a_post_and_sent_with_its_text(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        search = code[code.index("function lrclibRequest") : code.index("function searchLrclib")]
        send = code[
            code.index("$('#send').on('click'") : code.index("/* ---", code.index("$('#send')"))
        ]

        assert "method: 'POST'" in search and "text: customText()" in search
        assert "$.getJSON(URLS.lrclibSearch, {" in search  # Genius keeps its GET
        assert "{ source: 'custom', text: customText() }" in send

    def test_an_opened_file_is_read_in_the_browser_as_utf8_and_not_uploaded(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        start = code.index("$('#custom-file').on('change'")
        handler = code[start : code.index("\n    });", start)]
        html = text(self.page(env, env.add_song("B---bbbbbbbbbbb.mp4", caption_bundle())))

        assert "readAsText(file, 'UTF-8')" in handler
        assert "$('#custom-text').val(reader.result)" in handler
        assert "$.ajax" not in handler and "FormData" not in code
        assert 'accept=".txt,text/plain"' in html

    def movie_box(self, html: str) -> str:
        """The text the movie-subtitles box starts with, as the page's markup holds it."""
        start = html.index('<textarea id="movie-text"')
        start = html.index(">", start) + 1
        return html[start : html.index("</textarea>", start)]

    def test_the_movie_card_follows_the_custom_card_and_says_what_it_does(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert html.index('data-source="custom"') < html.index('data-source="movie"')
        assert "Time the song from the movie's own subtitles." in card(html, "movie")
        assert "rp-tag" not in card(html, "movie")

    def test_the_lrclib_card_follows_the_movie_card_and_says_what_it_does(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert html.index('data-source="movie"') < html.index('data-source="lrclib"')
        assert "Time the song from an LRCLIB match's own line times." in card(html, "lrclib")
        assert "rp-tag" not in card(html, "lrclib")

    def test_an_lrclib_timed_song_is_current_on_the_lrclib_card_alone(self, env):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_srt", "lines": ["one"]}
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=".lrclib.srt")

        html = text(self.page(env, song))

        assert 'var CURRENT_SOURCE = "lrclib"' in html
        assert "rp-tag" in card(html, "lrclib")
        assert all("rp-tag" not in card(html, s) for s in ("caption", "genius", "custom", "movie"))

    def test_a_song_the_download_timed_from_lrclib_opens_on_lrclib_with_its_genius_song_offered(
        self, env
    ):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_auto_srt", "genius": GENIUS, "lines": ["one"]}
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=".lrclib-auto.srt")

        html = text(self.page(env, song))

        assert 'var CURRENT_SOURCE = "lrclib"' in html
        assert "rp-tag" in card(html, "lrclib")
        assert all("rp-tag" not in card(html, s) for s in ("caption", "genius", "custom", "movie"))
        assert "var CURRENT_GENIUS_ID = 7" in html  # Repair to Genius offers it with no search

    def test_the_page_hands_the_match_on_disk_to_the_list_as_a_row(self, env):
        song = LrcTimingEnv.song(env)

        html = text(self.page(env, song))

        row = json.loads(html.split("var LRC_MATCH = ")[1].split(";")[0])
        assert row == {
            "id": 11,
            "trackName": "Invented Song",
            "artistName": "Invented Artist",
            "albumName": "Invented Album",
            "fit": "3:20 · within a few s",
            # for the preview: the timed lines as the record's own, the ID-tag header left out
            "syncedLyrics": LrcTimingEnv.RECORD["syncedLyrics"],
        }
        assert row["syncedLyrics"].count("\n") >= SLICE_LINES  # the .lrc's lines, not a stub

    @pytest.mark.parametrize("state", ["none", "skipped"])
    def test_a_song_with_no_usable_lrc_hands_the_list_no_row(self, env, state):
        song = LrcTimingEnv.song(env, record=False)
        if state == "skipped":
            lrclib.lrc_path(Path(song)).parent.mkdir(exist_ok=True)
            lrclib.write_skip_marker(lrclib.lrc_path(Path(song)))

        assert "var LRC_MATCH = null;" in text(self.page(env, song))

    def test_the_lrclib_section_is_hidden_until_chosen_and_has_its_note_search_and_answer_area(
        self, env
    ):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))
        assert '<div id="lrclib-section" class="is-hidden">' in html
        section = html[html.index('id="lrclib-section"') : html.index('id="movie-section"')]

        assert "The match's own line times become the song's timing." in section
        assert 'id="lt-check"' in section and "disabled>Check fit<" in section
        assert 'id="lt-search-toggle"' in section and 'id="lt-q"' in section
        assert 'role="status" aria-live="polite"' in section
        for tone in ("is-good", "is-bad", "is-info"):
            assert f"rp-icon {tone}" in section
        assert "Finding where this match sits in the clip" in section
        for note in ("Heard far from where this match puts them", "Couldn't check these lines"):
            assert note in section
        # The page's note, and the two stretch notes; the card's own are cloned from the template.
        assert section.count("info-tip-btn") == 3
        assert 'id="movie-runs"' not in html  # the movie card has no stretches

    def test_check_fit_posts_the_song_and_the_picked_id_to_the_lrc_route(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))
        code = script(html)
        check = code[code.index("function checkLrc") : code.index("$('#lt-check').on('click'")]

        assert "lrcFit: " in code and "/song_info/lrc_fit" in html
        assert "method: 'POST'" in check and "url: URLS.lrcFit" in check
        assert "JSON.stringify({ song: SONG, lrclib_id: lrcId() })" in check
        # What a pick sends: a search result's id, nothing for the .lrc on disk (the server reads it).
        assert "return state.lrcPick === 'disk' ? null : state.lrcPick;" in code

    def test_a_late_answer_for_another_pick_is_dropped_and_check_fit_waits_for_it(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        check = code[code.index("function checkLrc") : code.index("$('#lt-check').on('click'")]
        pick = code[code.index("function pickLrc") : code.index("function startLrcSearch")]

        assert "var seq = ++state.lrcSeq;" in check
        assert check.count("if (seq === state.lrcSeq)") == 2  # done and fail
        assert check.count("state.lrcChecking = false;") == 2
        # A new pick drops the answer and leaves a check on the server running.
        assert "state.lrcSeq++;" in pick and "state.lrcCard = null;" in pick
        assert "state.lrcChecking" not in pick
        assert ".prop('disabled', state.lrcPick === null || state.lrcChecking)" in code

    def test_regenerate_is_on_for_any_answer_that_fits(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        step1 = code[code.index("function refreshStep1") : code.index("// The LRCLIB matches")]

        assert (
            "(state.source === 'lrclib' && state.lrcCard !== null && state.lrcCard.status === 'fits');"
            in step1
        )

    def test_regenerate_sends_the_picked_id_alone(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))
        code = script(html)
        click = code.index("$('#go').on('click'")
        go = code[click : code.index("/* ---", click)]

        assert "send({ source: 'lrclib', lrclib_id: lrcId() });" in go
        assert "allow_gap" not in code

    def test_the_page_has_no_override_box(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        for gone in ("lt-override", "rp-override", "lrcOverride", "Use this match anyway"):
            assert gone not in html

    def test_a_link_from_a_list_checks_the_match_on_disk_at_once(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))

        assert "if (PRESELECT === 'lrclib' && LRC_MATCH) checkLrc();" in code
        # A song that is merely current on LRCLIB timing is not checked until asked.
        assert code.count("checkLrc();") == 1

    def test_a_search_fits_each_match_to_the_clip_and_picks_the_best_fit(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        search = code[code.index("function searchLrc") : code.index("$('#lt-search-go')")]

        assert "$.getJSON(URLS.lrcSearch, { song: SONG, q: query })" in search
        assert (
            "c.best" in search and "if (best && state.lrcPick === null) pickLrc(best.id);" in search
        )
        # The match on disk, and a check already run on it, survive a search.
        assert "if (state.lrcPick !== 'disk') pickLrc(LRC_MATCH ? 'disk' : null);" in search
        assert "if (seq !== state.lrcSearchSeq) return;" in search

    def test_a_match_with_no_row_on_disk_opens_with_the_search_open(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))

        assert "lrcSearchOpen: !LRC_MATCH," in code
        assert "lrcPick: LRC_MATCH ? 'disk' : null," in code

    def test_the_two_match_lists_share_one_row_builder(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))

        assert code.count("function matchOption(") == 1
        assert "return matchOption(candidate, 'lrclib'," in code
        assert "matchOption(row, 'lt-match'," in code

    def test_each_list_hands_its_rows_their_own_score(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))

        assert (
            "function matchOption(candidate, name, selected, currentLabel, score, onPick)" in code
        )
        assert "if (score) fit.append(score);" in code
        # Step 2 keeps its text count; LRCLIB timing shows Check fit's verdict, coloured by tone.
        assert "fill(T.matches, { n: candidate.mapped, m: candidate.sheet_lines })" in code
        assert "state.lrcSearchOpen && row.verdict ? verdictScore(row.verdict) : null" in code
        assert "{ good: 'rp-good', bad: 'rp-bad', info: 'rp-muted' }[verdict.tone]" in code
        # The match on disk takes its verdict and best tag from its search row, nothing of the text count,
        # and only from a row the server calls the same record with the same timing, whose id is the
        # disk row's as the page loaded it (the disk may have changed since).
        assert "$.extend(rows[0], { verdict: candidate.verdict, best: candidate.best });" in code
        lrc_rows = code[code.index("function lrcRows") : code.index("function renderLrcMatches")]
        assert (
            "if (candidate.current && rows.length && candidate.id === LRC_MATCH.id) {" in lrc_rows
        )
        assert "mapped" not in lrc_rows and "sheet_lines" not in lrc_rows

    def test_the_preview_toggle_sits_under_the_match_list_and_starts_off(self, env):
        html = text(self.page(env, LrcTimingEnv.song(env)))
        section = html[html.index('id="lrclib-section"') : html.index('id="movie-section"')]

        assert (
            '<button type="button" id="lt-preview-toggle" class="rp-link" disabled>'
            "Preview selected timing</button>" in section
        )
        assert '<div id="lt-preview" class="rp-preview is-hidden"></div>' in section
        order = [section.index(f'id="{name}"') for name in ("lt-matches", "lt-preview-toggle")]
        order += [section.index('id="lt-preview"'), section.index('id="lt-search-toggle"')]
        assert order == sorted(order)
        # Each link on its own line, or the two read as one.
        assert "#lt-preview-toggle, #lt-search-toggle { display: flex; }" in html

    def test_one_function_serves_step_2s_preview_and_the_timing_lists(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))

        assert code.count("function showTimingPreview(") == 1
        assert code.count("function toggleTimingPreview(") == 1
        for call in (
            "showTimingPreview('lrclib', pickedCandidate())",
            "showTimingPreview('lt', pickedLrcRow())",
            "toggleTimingPreview('lrclib', pickedCandidate())",
            "toggleTimingPreview('lt', pickedLrcRow())",
        ):
            assert call in code
        # Open, it shows the pick's own lines and goes when there is no pick.
        shared = code[
            code.index("function showTimingPreview(") : code.index("function refreshStep2")
        ]
        assert "box.text(picked.syncedLyrics); else closePreview(which);" in shared

    def test_the_timing_preview_follows_the_pick_on_every_render_and_is_off_with_no_pick(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        render = code[code.index("function renderLrcMatches") : code.index("function lrcIdleText")]

        assert "showTimingPreview('lt', pickedLrcRow());" in render
        assert "$('#lt-preview-toggle').prop('disabled', !pickedLrcRow());" in render
        assert "return row.key === state.lrcPick;" in code

    def test_the_genius_preview_keeps_its_fetch(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        click = code.index("$('#genius-preview-toggle').on('click'")
        genius = code[click : code.index("$('#go').on('click'")]

        assert "$.getJSON(URLS.geniusLyrics, { id: pick.id })" in genius
        assert "TimingPreview" not in genius

    def test_a_movie_subtitles_song_is_current_on_the_movie_card_alone(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", movie_bundle())
        write_sheet(env.folder, "A---aaaaaaaaaaa", suffix=".custom.srt")

        html = text(self.page(env, song))

        assert "rp-tag" in card(html, "movie")
        assert all("rp-tag" not in card(html, s) for s in ("caption", "genius", "custom"))

    def test_the_movie_box_starts_with_the_saved_slice_escaped_as_text(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", movie_bundle())
        write_sheet(
            env.folder, "A---aaaaaaaaaaa", "Tom & Jerry </textarea><b>x</b>\n", ".custom.srt"
        )

        html = text(self.page(env, song))

        assert self.movie_box(html) == "Tom &amp; Jerry &lt;/textarea&gt;&lt;b&gt;x&lt;/b&gt;\n"

    def test_the_movie_box_starts_empty_without_a_saved_slice_and_the_other_box_ignores_one(
        self, env
    ):
        bundle = movie_bundle(("Line one", "Line two"))
        song = env.add_song("A---aaaaaaaaaaa.mp4", bundle)
        assert self.movie_box(text(self.page(env, song))) == ""

        write_sheet(
            env.folder, "A---aaaaaaaaaaa", "1\n00:00:01,000 --> 00:00:02,000\nx\n", ".custom.srt"
        )
        html = text(self.page(env, song))

        assert self.box(html) == "Line one\nLine two"  # the custom box is not filled from the SRT

    def test_the_movie_section_has_its_note_buttons_and_an_answer_area(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))
        assert '<div id="movie-section" class="is-hidden">' in html  # until the source is chosen
        section = html[
            html.index('id="movie-section"') : html.index('<div class="go-row rp-buttons">')
        ]

        assert "Paste the stretch of the movie's SRT subtitles that this clip covers." in section
        # The others are cloned from the info_tip template when an answer carries a tip.
        assert section.count("info-tip-btn") == 1
        assert 'id="movie-check"' in section and "disabled>Check fit<" in section
        assert 'role="status" aria-live="polite"' in section
        assert 'accept=".srt,application/x-subrip,text/plain"' in section
        for tone in ("is-good", "is-bad", "is-info"):
            assert f"rp-icon {tone}" in section
        assert "Finding where these subtitles sit in the clip" in section
        assert "Go to Song info" in section

    def test_choosing_the_source_shows_its_section_and_a_saved_slice_preselects_it(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        choose = code[code.index("function chooseSource") : code.index("function refreshStep1")]

        assert "$('#movie-section').toggleClass('is-hidden', source !== 'movie');" in choose
        assert "$('#lrclib-section').toggleClass('is-hidden', source !== 'lrclib');" in choose
        assert "if (START_SOURCE && START_SOURCE !== 'caption') chooseSource(START_SOURCE);" in code

    def test_a_links_source_wins_over_the_current_one_and_the_caption_waits_for_its_check(
        self, env
    ):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        check = code[
            code.index("function startCaptionCheck") : code.index("function hasLrclibStep")
        ]

        assert "var START_SOURCE = PRESELECT || CURRENT_SOURCE;" in code
        assert "if (START_SOURCE === 'caption' && !state.source) chooseSource('caption');" in check
        # A caption that fails its check leaves nothing chosen, whatever was preselected.
        assert check.count("chooseSource(") == 1

    def test_the_answer_list_overrides_the_bulma_content_list_rules(self, env):
        """The page sits in a Bulma .content, whose ul rules add bullets and 1em margins."""
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert ".rp-card ul.rp-card-lines { list-style: none; margin: 0; padding: 0;" in html

    def test_check_fit_posts_the_song_and_the_boxs_text_to_the_preview_route(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))
        code = script(html)
        click = code[code.index("$('#movie-check').on('click'") : code.index("$('#movie-open')")]

        assert "subtitleFit: " in code and "/song_info/subtitle_fit" in html
        assert "method: 'POST'" in click and "url: URLS.subtitleFit" in click
        assert "var text = movieText();" in click
        assert "JSON.stringify({ song: SONG, text: text })" in click

    def test_a_late_answer_for_old_text_is_dropped(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        click = code[code.index("$('#movie-check').on('click'") : code.index("$('#movie-open')")]

        assert "var seq = ++state.movieSeq;" in click
        assert click.count("if (seq === state.movieSeq)") == 2  # done and fail
        # Either way the check is over, so Check fit comes back on.
        assert click.count("state.movieChecking = false;") == 2

    def test_any_edit_clears_the_answer_and_turns_regenerate_off(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        start = code.index("$('#movie-text').on('input'")
        handler = code[start : code.index("});", start)]

        assert "state.movieSeq++;" in handler and "state.movieCard = null;" in handler
        # A check still on the server keeps Check fit off, so checks never stack.
        assert "state.movieChecking = false;" not in handler
        assert "renderMovie();" in handler and "refreshStep1();" in handler

    def test_regenerate_is_on_only_for_text_that_passed_and_sends_the_text(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        step1 = code[code.index("function refreshStep1") : code.index("// The LRCLIB matches")]
        click = code.index("$('#go').on('click'")
        go = code[click : code.index("/* ---", click)]

        assert "state.source === 'movie' && state.movieCard !== null" in step1
        assert "state.movieCard.status === 'fits'" in step1
        assert "send({ source: 'movie', text: movieText() })" in go
        assert (
            "return !CHINESE && (state.source === 'genius' || state.source === 'custom');" in code
        )

    def test_an_opened_subtitle_file_is_decoded_as_utf16_utf8_or_windows_1252_not_uploaded(
        self, env
    ):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        start = code.index("$('#movie-file').on('change'")
        handler = code[start : code.index("\n    });", start)]

        assert "readAsArrayBuffer(file)" in handler
        assert "bytes[0] === 0xFF && bytes[1] === 0xFE ? 'utf-16le'" in handler
        assert "bytes[0] === 0xFE && bytes[1] === 0xFF ? 'utf-16be'" in handler
        assert "new TextDecoder(utf16)" in handler
        assert "new TextDecoder('utf-8', { fatal: true })" in handler
        assert "new TextDecoder('windows-1252')" in handler
        assert handler.index("utf-8") < handler.index("windows-1252")
        assert "$('#movie-text').val(text).trigger('input')" in handler
        assert "$.ajax" not in handler and "FormData" not in code

    def test_the_saved_slice_is_named_in_the_box_hint_only_while_the_box_still_holds_it(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        idle = code[code.index("function movieIdleText") : code.index("function infoTip")]

        assert "var movieSaved = CURRENT_SOURCE === 'movie' ? movieText() : null;" in code
        assert idle.index("T.movieEmpty") < idle.index("T.movieEdited") < idle.index("T.movieSaved")
        assert "movieText() === movieSaved" in idle

    def test_the_box_says_it_changed_only_against_the_text_an_answer_was_shown_for(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        idle = code[code.index("function movieIdleText") : code.index("function infoTip")]
        click = code[code.index("$('#movie-check').on('click'") : code.index("$('#movie-open')")]
        shown = click[click.index("if (seq === state.movieSeq) {") :]

        assert "state.movieAnswered !== null && movieText() !== state.movieAnswered" in idle
        assert shown.index("state.movieAnswered = text;") < shown.index("state.movieCard = card;")
        assert "state.movieEdited" not in code

    def test_an_answer_is_shown_as_text_with_its_tips_behind_an_i_button(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        shown = code[code.index("function showCard") : code.index("function renderMovie")]

        assert "$('#' + prefix + '-head').text(card.head)" in shown
        assert "el('li', line.warn ? 'is-warn' : null, line.text)" in shown
        assert "el('span', null, line.text)" in shown  # a stretch's lines too
        assert "infoTip(card.tip)" in shown and "infoTip(line.tip)" in shown
        assert ".html(" not in shown

    def test_an_answers_tips_are_the_info_tip_macros_markup_with_the_note_as_text(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))
        code = script(html)
        tip = code[code.index("function infoTip") : code.index("function showCard")]

        assert (
            '<template id="movie-tip"><span class="info-tip"><button type="button" '
            'class="info-tip-btn"' in html
        )
        assert '<span class="info-tip-text" role="tooltip"></span></span></template>' in html
        assert "document.getElementById('movie-tip').content" in tip
        assert "tip.find('.info-tip-text').text(note);" in tip

    def test_text_from_genius_and_lrclib_goes_in_as_text_never_as_markup(self, env):
        code = script(text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle()))))
        code += shared_script()

        assert ".html(" not in code
        assert ".innerHTML" not in code

    def test_the_page_takes_its_helpers_from_the_shared_file(self, env):
        html = text(self.page(env, env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())))

        assert_loads_shared_helpers(html, script(html))


class TestSubtitleFitRoute:
    """The Check fit preview: movie subtitles against the words already heard in the clip."""

    @pytest.fixture
    def song(self, env):
        bundle = {**caption_bundle(), "transcribe_words": heard_words(), "media_duration_s": CLIP_S}
        return env.add_song("A---aaaaaaaaaaa.mp4", bundle)

    def check(self, env, song, **body):
        payload = {"song": song, "text": movie_slice()}
        payload.update(body)
        return env.client.post("/song_info/subtitle_fit", json=payload)

    def assert_nothing_written(self, env):
        env.processing.enqueue_regen.assert_not_called()
        assert not (env.folder / "lyrics").exists()
        assert not list(env.folder.glob("regen_backups/*"))

    def test_a_guest_gets_403_json(self, env, song):
        env.admin = False

        response = self.check(env, song)

        assert response.status_code == 403
        assert response.get_json()["success"] is False

    @pytest.mark.parametrize("song_value", [None, ["a"], "/not/in/the/library.mp4"])
    def test_a_song_outside_the_library_is_rejected(self, env, song, song_value):
        assert self.check(env, song_value).status_code == 400

    def test_a_song_that_is_not_a_video_is_rejected(self, env):
        track = env.folder / "Track---aaaaaaaaaaa.mp3"
        track.write_bytes(b"")
        env.songs.add(str(track))

        response = self.check(env, str(track))

        assert response.status_code == 400
        assert "video songs only" in response.get_json()["error"]

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            (None, "subtitles must be text"),
            (["1"], "subtitles must be text"),
            ("la " * 400_000, "subtitles are too long"),
        ],
    )
    def test_text_that_cannot_be_checked_is_an_error_not_an_answer(self, env, song, text, message):
        response = self.check(env, song, text=text)

        assert response.status_code == 400
        assert message in response.get_json()["error"]

    def test_a_clip_whose_length_cannot_be_read_is_an_error(self, env, monkeypatch):
        monkeypatch.setattr("pikaraoke.lib.library_regen.probe_duration", lambda path: None)
        song = env.add_song("B---bbbbbbbbbbb.mp4", {"transcribe_words": heard_words()})

        response = self.check(env, song)

        assert response.status_code == 400
        assert "clip's length" in response.get_json()["error"]

    def test_subtitles_that_fit_say_how_many_matched_and_how_far_they_move(self, env, song):
        body = self.check(env, song).get_json()

        assert body["status"] == "fits"
        assert body["tone"] == "good"
        assert body["head"] == "Fits. These subtitles can time this song."
        assert [line["text"] for line in body["lines"]] == [
            f"matches {SLICE_LINES} of {SLICE_LINES} lines",
            "Subtitle times move 1:00:00 earlier.",
        ]
        assert body["tip"] is None and body["song_info_link"] is False

    def test_subtitles_that_sit_before_the_clip_move_later(self, env, song):
        body = self.check(env, song, text=movie_slice(offset=lambda k: -5.0)).get_json()

        assert body["status"] == "fits"
        assert body["lines"][1]["text"] == "Subtitle times move 0:00:05 later."

    def test_a_check_saves_and_queues_nothing(self, env, song):
        self.check(env, song)
        self.check(env, song, text="just some words, not subtitles")

        self.assert_nothing_written(env)

    def test_text_that_is_not_srt_is_refused_with_how_srt_looks(self, env, song):
        body = self.check(env, song, text="just some words, not subtitles").get_json()

        assert (body["status"], body["tone"], body["head"]) == (
            "not_srt",
            "bad",
            "Not an SRT file.",
        )
        assert body["tip"] == (
            "SRT subtitles are numbered cues with times, like 00:01:02,500 --> 00:01:05,000."
        )
        assert body["lines"] == []

    def test_subtitles_with_no_lines_to_check_are_refused(self, env, song):
        body = self.check(env, song, text="1\n00:00:01,000 --> 00:00:02,000\n[MUSIC]\n").get_json()

        assert (body["status"], body["head"]) == ("refused", "Doesn't fit.")
        assert [line["text"] for line in body["lines"]] == [
            "These subtitles have no lines to check."
        ]

    def test_subtitles_the_clip_does_not_sing_say_how_few_were_found(self, env, song):
        body = self.check(env, song, text=movie_slice(lines=range(40, 52))).get_json()

        assert (body["status"], body["tone"], body["head"]) == ("refused", "bad", "Doesn't fit.")
        assert [line["text"] for line in body["lines"]] == [
            f"Only 0 of {SLICE_LINES} lines were found in the clip."
        ]
        assert body["tip"] == (
            "Check that these subtitles are from this movie and cover the part this clip shows."
        )

    def test_subtitles_that_disagree_on_one_timing_say_so(self, env, song):
        scenes = movie_slice(offset=lambda k: 900.0 if k < SLICE_LINES // 2 else 2400.0)

        body = self.check(env, song, text=scenes).get_json()

        assert (body["status"], body["head"]) == ("refused", "Doesn't fit.")
        [line] = body["lines"]
        assert line["text"].endswith("lines, but they don't agree on one timing.")
        assert "cut from several scenes" in body["tip"]

    def test_a_whole_film_is_refused_past_the_cue_limit(self, env, song):
        film = "".join(f"{n}\n00:00:01,000 --> 00:00:02,000\nla\n\n" for n in range(1, 3002))

        body = self.check(env, song, text=film).get_json()

        assert (body["status"], body["tone"]) == ("too_long", "bad")
        assert body["head"] == "These subtitles have more than 3,000 lines."
        assert body["tip"] == "Paste only the part of the movie with the song."

    def test_a_song_with_a_bundle_but_no_heard_words_is_sent_to_regenerate(self, env):
        song = env.add_song("B---bbbbbbbbbbb.mp4", caption_bundle())

        body = self.check(env, song).get_json()

        assert (body["status"], body["tone"], body["head"]) == (
            "no_reference",
            "info",
            "Can't check yet.",
        )
        assert [line["text"] for line in body["lines"]] == [
            "This song has no heard words yet, so there is nothing to compare the subtitles with.",
            "Regenerate the song from Song info first, then come back and check.",
        ]
        assert body["song_info_link"] is True

    def test_a_song_with_no_bundle_is_not_sent_to_regenerate(self, env, monkeypatch):
        """A transcribed song's run keeps no heard words, so a Regenerate would not help."""
        monkeypatch.setattr("pikaraoke.lib.library_regen.probe_duration", lambda path: CLIP_S)
        song = env.add_song("B---bbbbbbbbbbb.mp4")

        body = self.check(env, song).get_json()

        assert (body["status"], body["tone"], body["head"]) == (
            "no_reference",
            "info",
            "Can't check.",
        )
        assert "doesn't keep them yet" in body["lines"][0]["text"]
        assert body["song_info_link"] is False


class TestSliceCard:
    """The wording of a Check fit answer, from a fit made by hand."""

    def fit_card(self, **fields) -> dict:
        fit = SliceFit(status="fits", matched=41, total=44, move_s=-2525.0, **fields)
        return _slice_card(MovieSliceCheck(fit, regenerate_helps=True))

    def texts(self, card: dict) -> list[str]:
        return [line["text"] for line in card["lines"]]

    def test_a_plain_fit(self):
        card = self.fit_card()

        assert card["head"] == "Fits. These subtitles can time this song."
        assert self.texts(card) == [
            "matches 41 of 44 lines",
            "Subtitle times move 0:42:05 earlier.",
        ]

    def test_a_speed_change_and_dropped_lines_are_noted_with_what_a_speed_means(self):
        card = self.fit_card(speed=25 / 23.976, dropped=4)

        assert self.texts(card)[2:] == [
            "Speed adjusted by 4.3%.",
            "4 lines fall outside the clip and are dropped.",
        ]
        speed_tip = card["lines"][2]["tip"]
        assert "different frame rate" in speed_tip and "sped up or slowed down" in speed_tip
        assert card["lines"][3]["tip"] is None

    def test_a_slower_clip_is_a_speed_change_too(self):
        assert self.texts(self.fit_card(speed=23.976 / 25))[2] == "Speed adjusted by 4.1%."

    def test_one_dropped_line_reads_in_the_singular(self):
        assert self.texts(self.fit_card(dropped=1))[2] == (
            "1 line falls outside the clip and is dropped."
        )

    def test_a_speed_that_rounds_to_none_is_not_noted(self):
        assert len(self.fit_card(speed=1.0004)["lines"]) == 2

    def test_subtitles_already_timed_to_the_clip_say_nothing_moves(self):
        fit = SliceFit(status="fits", matched=8, total=8, move_s=0.2, speed=1.0002)

        card = _slice_card(MovieSliceCheck(fit, regenerate_helps=True))

        assert card["head"] == "Fits. The timing already matches the clip."
        assert self.texts(card) == ["matches 8 of 8 lines"]

    def test_a_shift_of_a_second_is_not_unchanged(self):
        fit = SliceFit(status="fits", matched=8, total=8, move_s=0.6)

        card = _slice_card(MovieSliceCheck(fit, regenerate_helps=True))

        assert self.texts(card)[1] == "Subtitle times move 0:00:01 later."

    def test_a_speed_change_alone_is_not_unchanged(self):
        fit = SliceFit(status="fits", matched=8, total=8, move_s=0.0, speed=25 / 23.976)

        card = _slice_card(MovieSliceCheck(fit, regenerate_helps=True))

        assert card["head"] == "Fits. These subtitles can time this song."
        assert self.texts(card)[1] == "Speed adjusted by 4.3%."

    def test_the_move_shown_is_the_lines_not_the_time_maps_shift(self):
        """Under a speed change the map's shift is where movie time 0 lands, far from the song."""
        fit = SliceFit(
            status="fits", matched=8, total=8, shift_s=-3694.0, move_s=-3540.0, speed=1.0427
        )

        card = _slice_card(MovieSliceCheck(fit, regenerate_helps=True))

        assert self.texts(card)[1] == "Subtitle times move 0:59:00 earlier."


class TestMovieRepairRoute:
    """The Repair fits the subtitles again on the server; the page's preview is not trusted."""

    @pytest.fixture
    def song(self, env):
        bundle = {**caption_bundle(), "transcribe_words": heard_words(), "media_duration_s": CLIP_S}
        return env.add_song("A---aaaaaaaaaaa.mp4", bundle)

    def repair(self, env, song, **body):
        return env.client.post("/song_info/repair", json={"song": song, "source": "movie", **body})

    def test_the_corrected_slice_is_queued_not_the_posted_text(self, env, song):
        pasted = movie_slice()

        response = self.repair(env, song, text=pasted)

        assert response.get_json() == {"success": True}
        env.processing.enqueue_regen.assert_called_once()
        plan = env.processing.enqueue_regen.call_args.args[0].song.plan
        assert (plan.kind, plan.seed) == ("seed", {"lyrics_origin": "movie_srt"})
        assert clip_starts(pasted)[0] > 3600
        assert clip_starts(plan.custom_text)[0] == pytest.approx(10.0, abs=0.1)

    @pytest.mark.parametrize(
        ("text", "refusal"),
        [
            (
                "just some words, not subtitles",
                "Not an SRT file. SRT subtitles are numbered cues with times, "
                "like 00:01:02,500 --> 00:01:05,000.",
            ),
            (
                movie_slice(offset=lambda k: 900.0 if k < SLICE_LINES // 2 else 2400.0),
                f"Doesn't fit. Found {SLICE_LINES} of {SLICE_LINES} lines, but they don't agree "
                "on one timing. The clip may be cut from several scenes, or these subtitles "
                "are for a different release.",
            ),
        ],
        ids=["not_srt", "disagree"],
    )
    def test_subtitles_that_do_not_fit_are_refused_in_the_previews_words_and_nothing_is_backed_up(
        self, env, song, text, refusal
    ):
        preview = env.client.post("/song_info/subtitle_fit", json={"song": song, "text": text})

        response = self.repair(env, song, text=text)

        assert response.status_code == 400
        assert response.get_json()["error"] == _card_text(preview.get_json()) == refusal
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    def test_a_guest_cannot(self, env, song):
        env.admin = False

        assert self.repair(env, song, text=movie_slice()).status_code == 403
        env.processing.enqueue_regen.assert_not_called()


class TestLrcCard:
    """The wording of an LRCLIB match's Check fit answer, from a check made by hand."""

    LINES = (
        "Lanterns in the stairwell hum",
        "Counting steps I never took",
        "Rain is writing in the dust",
        "Underneath the broken clock",
        "Hold the door for what comes next",
        "Carry all the quiet home",
    )

    @classmethod
    def fitted(cls) -> tuple[tuple[str, float], ...]:
        """The fit's lines in the clip: the lines, 5 s apart from 0:10."""
        return tuple((line, 10.0 + 5 * n) for n, line in enumerate(cls.LINES))

    def made(self, status="fits", *, gap=0, helps=True, refusal="auto", **fit) -> LrcTimingCheck:
        """A check by hand; its ``refusal`` is the bar's own on the fit unless given."""
        fields = {"matched": 5, "total": 6, "lines": self.fitted()}
        fields.update(fit)
        fitted = SliceFit(status=status, **fields)
        return LrcTimingCheck(
            fitted,
            clip_s=211.0,
            gap_s=gap,
            record={"id": 11, "duration": None if gap is None else 211 + gap},
            refusal=lrc_auto_pick.refusal(fitted) if refusal == "auto" else refusal,
            regenerate_helps=helps,
        )

    def check(self, status="fits", **kwargs) -> dict:
        return _lrc_card(self.made(status, **kwargs))

    def texts(self, card: dict) -> list[str]:
        return [line["text"] for line in card["lines"]]

    def test_a_clean_fit_says_nothing_was_heard_far_from_its_time(self):
        card = self.check()

        assert (card["tone"], card["head"]) == ("good", "Fits. This match can time this song.")
        assert self.texts(card) == [
            "matches 5 of 6 lines",
            "The match is 3:31; this video is 3:31.",
            "No line was heard far from its time.",
        ]
        assert (card["runs"], card["unheard"], card["tip"]) == ([], [], None)

    def test_the_length_line_names_the_gap_unless_there_is_none(self):
        assert (
            self.texts(self.check(gap=13))[1]
            == "The match is 3:44; this video is 3:31 (13 s longer)."
        )
        assert (
            self.texts(self.check(gap=-4))[1]
            == "The match is 3:27; this video is 3:31 (4 s shorter)."
        )

    def test_the_move_speed_and_dropped_lines_follow_the_length_in_the_matchs_words(self):
        card = self.check(move_s=2.0, speed=23.976 / 25, dropped=2)  # the speed is also a warning

        assert self.texts(card)[2:5] == [
            "Line times move 0:00:02 later.",
            "Speed adjusted by 4.1%.",
            "2 lines fall outside the clip and are dropped.",
        ]
        assert "The match runs at a different speed than the clip." in card["lines"][3]["tip"]
        assert "No line was heard far from its time." in self.texts(card)

    def test_a_run_of_mistimed_lines_is_a_warning_with_its_lines_to_read(self):
        card = self.check(mistimed=(2, 3, 4))

        assert (card["status"], card["tone"], card["head"]) == (
            "fits",
            "bad",
            "Fits, but read the warning first.",
        )
        assert card["runs"] == [
            {
                "title": "0:20–0:30 · 3 lines",
                "lines": [
                    {"time": "0:20", "text": self.LINES[2]},
                    {"time": "0:25", "text": self.LINES[3]},
                    {"time": "0:30", "text": self.LINES[4]},
                ],
            }
        ]
        assert "No line was heard far from its time." not in self.texts(card)

    def test_a_run_goes_on_through_an_unheard_line_and_the_stretch_is_not_also_listed_as_unheard(
        self,
    ):
        card = self.check(mistimed=(2, 4), unheard=(3,))

        [run] = card["runs"]
        assert [line["text"] for line in run["lines"]] == list(self.LINES[2:5])
        assert card["unheard"] == []  # one unheard line is under the stretch's length

    def test_one_mistimed_line_is_no_run_but_the_card_does_not_claim_all_was_heard_well(self):
        card = self.check(mistimed=(3,))

        assert (card["head"], card["runs"]) == ("Fits. This match can time this song.", [])
        assert "No line was heard far from its time." not in self.texts(card)

    def test_a_stretch_nothing_was_heard_for_is_a_quiet_note_not_a_warning(self):
        card = self.check(unheard=(1, 2, 3))

        assert (card["tone"], card["head"]) == ("good", "Fits. This match can time this song.")
        assert card["runs"] == []
        assert card["unheard"] == [
            {
                "title": "0:15–0:25 · 3 lines",
                "lines": [
                    {"time": "0:15", "text": self.LINES[1]},
                    {"time": "0:20", "text": self.LINES[2]},
                    {"time": "0:25", "text": self.LINES[3]},
                ],
            }
        ]
        assert "No line was heard far from its time." not in self.texts(card)

    def test_a_run_and_an_unheard_stretch_can_be_shown_together(self):
        card = self.check(mistimed=(4, 5), unheard=(1, 2, 3))

        assert card["head"] == "Fits, but read the warning first."
        assert [r["title"] for r in card["runs"]] == ["0:30–0:35 · 2 lines"]
        assert [r["title"] for r in card["unheard"]] == ["0:15–0:25 · 3 lines"]

    @pytest.mark.parametrize("gap", [38, -38, None])
    def test_a_length_far_off_or_missing_is_a_plain_line_and_rules_nothing_out(self, gap):
        card = self.check(gap=gap)

        assert (card["tone"], card["head"]) == ("good", "Fits. This match can time this song.")
        assert not any(line["warn"] for line in card["lines"])
        assert all(line["tip"] is None for line in card["lines"])
        assert "viable" not in card and "overridable" not in card and "override_tip" not in card
        if gap is None:
            assert self.texts(card) == [
                "matches 5 of 6 lines",
                "No line was heard far from its time.",
            ]
        else:
            assert self.texts(card)[1].startswith("The match is ")

    @pytest.mark.parametrize(
        ("fit", "refusal", "warning"),
        [
            ({"speed": 23.976 / 25}, "speed", "Speed adjusted by 4.1%."),
            ({"speed": 1.0004}, "speed", "Speed adjusted by 0.0%."),
            ({"mistimed": (1, 4)}, "mistimed", "2 lines are heard far from their time."),
            (
                {"unclaimed_run": 13},
                "unclaimed",
                "The clip has 13 words in a row that no line of this match has. "
                "The video may have a section this match lacks.",
            ),
            (
                {"offsets": (2.0, 2.0, 2.0, 0.0, None, 0.0)},
                "shifted",
                "3 lines in a row are heard a few seconds off their time. "
                "The video may be a different cut here.",
            ),
        ],
    )
    def test_a_fit_the_download_would_refuse_still_fits_and_says_why(self, fit, refusal, warning):
        check = self.made(**fit)
        card = _lrc_card(check)

        assert check.refusal == refusal
        assert (card["status"], card["tone"], card["head"]) == (
            "fits",
            "bad",
            "Fits, but read the warning first.",
        )
        assert [line["text"] for line in card["lines"] if line["warn"]] == [warning]
        assert card["lines"][0]["warn"] is False  # the count is not a warning
        assert card["lines"][1]["warn"] is False  # nor is the length

    def test_the_mistimed_warning_counts_the_lines(self):
        card = self.check(mistimed=(0, 2, 3))

        assert self.texts(card)[-1] == "3 lines are heard far from their time."

    def test_a_refusal_the_bar_has_no_line_for_is_not_a_warning(self):
        """A fit that is not ``fits`` is the card's own refusal, not a warning on a fit."""
        card = self.check(REFUSED, reason=TOO_FEW, matched=3, total=53)

        assert (card["tone"], card["head"]) == ("bad", "Doesn't fit.")
        assert not any(line["warn"] for line in card["lines"])

    def test_too_few_lines_say_how_few_and_what_to_check(self):
        card = self.check(REFUSED, reason=TOO_FEW, matched=3, total=53, gap=5)

        assert (card["tone"], card["head"]) == ("bad", "Doesn't fit.")
        assert self.texts(card) == [
            "Only 3 of 53 lines were found in the clip.",
            "The match is 3:36; this video is 3:31 (5 s longer).",
        ]
        assert "same song as the video" in card["tip"]
        assert (card["runs"], card["unheard"]) == ([], [])

    def test_lines_that_disagree_say_so_and_blame_another_edit(self):
        card = self.check(REFUSED, reason=DISAGREE, matched=28, total=57, gap=97)

        assert self.texts(card) == [
            "Found 28 of 57 lines, but they don't agree on one timing.",
            "The match is 5:08; this video is 3:31 (97 s longer).",
        ]
        assert "different edit of the song" in card["tip"]

    def test_a_match_with_no_lines_to_check_is_refused_as_such(self):
        card = self.check(REFUSED, reason=TOO_FEW, matched=0, total=0)

        assert self.texts(card)[0] == "This match has no lines to check."

    def test_a_match_with_no_timed_lines_is_not_called_an_srt_file(self):
        card = self.check(NOT_SRT, matched=0, total=0)

        assert (card["head"], self.texts(card)) == (
            "Doesn't fit.",
            ["This match has no timed lines."],
        )

    def test_a_match_past_the_cue_limit_is_refused(self):
        card = self.check(TOO_LONG, matched=0, total=3001)

        assert card["head"] == "This match has more than 3,000 lines."

    @pytest.mark.parametrize(
        ("helps", "head", "link", "mention"),
        [
            (True, "Can't check yet.", True, "Regenerate the song from Song info first"),
            (False, "Can't check.", False, "doesn't keep them yet"),
        ],
    )
    def test_no_heard_words_say_whether_a_regenerate_would_help(self, helps, head, link, mention):
        card = self.check(NO_REFERENCE, matched=0, total=0, helps=helps)

        assert (card["tone"], card["head"], card["song_info_link"]) == ("info", head, link)
        assert mention in " ".join(self.texts(card))

    def test_the_repairs_refusal_is_the_cards_head_lines_and_tip(self):
        card = self.check(REFUSED, reason=TOO_FEW, matched=3, total=53, gap=5)

        assert _card_text(card) == (
            "Doesn't fit. Only 3 of 53 lines were found in the clip. "
            "The match is 3:36; this video is 3:31 (5 s longer). " + card["tip"]
        )


class LrcTimingEnv:
    """A song with heard words and an LRC on disk, for the LRCLIB timing routes."""

    RECORD = {
        "id": 11,
        "trackName": "Invented Song",
        "artistName": "Invented Artist",
        "albumName": "Invented Album",
        "duration": CLIP_S,
        "syncedLyrics": lrc_slice(),
    }

    @staticmethod
    def bundle(words=None) -> dict:
        bundle = poor_genius_bundle(
            transcribe_words=heard_words() if words is None else words, media_duration_s=CLIP_S
        )
        bundle["lyrics"] = {"origin": "genius", "genius": GENIUS, "lines": ["one", "two"]}
        return bundle

    @classmethod
    def song(cls, env, name="A---aaaaaaaaaaa.mp4", *, words=None, record=None) -> str:
        song = env.add_song(name, cls.bundle(words))
        if record is not False:
            path = lrclib.lrc_path(Path(song))
            path.parent.mkdir(exist_ok=True)
            lrclib.write_lrc(path, {**cls.RECORD, **(record or {})})
        return song


class TestLrcFitRoute:
    """The LRCLIB timing preview: the match's own line times against the words heard in the clip."""

    def check(self, env, song, **body):
        return env.client.post("/song_info/lrc_fit", json={"song": song, **body})

    def assert_nothing_written(self, env):
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))
        assert not list((env.folder / "lyrics").glob("*.srt"))

    def test_a_guest_gets_403_json(self, env):
        song = LrcTimingEnv.song(env)
        env.admin = False

        response = self.check(env, song)

        assert response.status_code == 403
        assert response.get_json()["success"] is False

    @pytest.mark.parametrize("song_value", [None, ["a"], "/not/in/the/library.mp4"])
    def test_a_song_outside_the_library_is_rejected(self, env, song_value):
        LrcTimingEnv.song(env)

        assert self.check(env, song_value).status_code == 400

    @pytest.mark.parametrize("lrclib_id", ["11", True, 1.5, [11]])
    def test_an_id_that_is_not_a_whole_number_is_rejected(self, env, lrclib_id):
        song = LrcTimingEnv.song(env)

        response = self.check(env, song, lrclib_id=lrclib_id)

        assert response.status_code == 400
        assert response.get_json()["error"] == "lrclib_id must be a number"

    def test_a_song_that_is_not_a_video_is_rejected(self, env):
        track = env.folder / "Track---aaaaaaaaaaa.mp3"
        track.write_bytes(b"")
        env.songs.add(str(track))

        response = self.check(env, str(track))

        assert response.status_code == 400
        assert "video songs only" in response.get_json()["error"]

    def test_with_no_lrc_on_disk_and_no_id_the_admin_is_told_to_search(self, env):
        song = LrcTimingEnv.song(env, record=False)

        response = self.check(env, song)

        assert response.status_code == 400
        assert "Search for one" in response.get_json()["error"]

    def test_the_lrc_on_disk_is_checked_when_no_id_is_posted(self, env):
        song = LrcTimingEnv.song(env)

        body = self.check(env, song).get_json()

        assert (body["status"], body["tone"]) == ("fits", "good")
        assert body["head"] == "Fits. This match can time this song."
        assert [line["text"] for line in body["lines"]] == [
            f"matches {SLICE_LINES} of {SLICE_LINES} lines",
            "The match is 3:20; this video is 3:20.",
            "No line was heard far from its time.",
        ]
        assert (body["runs"], body["unheard"], body["song_info_link"]) == ([], [], False)

    def test_a_posted_id_names_the_match_checked(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)
        other = {**LrcTimingEnv.RECORD, "id": 12, "duration": CLIP_S + 8}
        monkeypatch.setattr(lrclib, "get_record", lambda record_id: other)

        body = self.check(env, song, lrclib_id=12).get_json()

        assert body["lines"][1]["text"] == "The match is 3:28; this video is 3:20 (8 s longer)."

    def test_a_check_saves_and_queues_nothing(self, env):
        song = LrcTimingEnv.song(env)

        self.check(env, song)
        self.check(
            env, LrcTimingEnv.song(env, "B---bbbbbbbbbbb.mp4", record={"duration": CLIP_S + 99})
        )

        self.assert_nothing_written(env)

    def test_a_length_far_off_is_a_plain_line_and_the_card_still_fits(self, env):
        song = LrcTimingEnv.song(env, record={"duration": CLIP_S + 38})

        body = self.check(env, song).get_json()

        assert (body["status"], body["tone"], body["head"]) == (
            "fits",
            "good",
            "Fits. This match can time this song.",
        )
        assert body["lines"][1] == {
            "text": "The match is 3:58; this video is 3:20 (38 s longer).",
            "tip": None,
            "warn": False,
        }
        assert not {"viable", "overridable", "override_tip"} & body.keys()

    def test_lines_the_clip_does_not_sing_are_refused_with_the_length(self, env):
        song = LrcTimingEnv.song(env, record={"syncedLyrics": lrc_slice(lines=range(40, 52))})

        body = self.check(env, song).get_json()

        assert (body["status"], body["head"]) == ("refused", "Doesn't fit.")
        assert [line["text"] for line in body["lines"]] == [
            f"Only 0 of {SLICE_LINES} lines were found in the clip.",
            "The match is 3:20; this video is 3:20.",
        ]

    def test_a_stretch_nothing_was_heard_for_comes_back_as_the_quiet_note(self, env):
        words = [w for w in heard_words() if not 3 <= round((w["start"] - 10) / 5) <= 7]
        song = LrcTimingEnv.song(env, words=words)

        body = self.check(env, song).get_json()

        assert body["head"] == "Fits. This match can time this song."
        assert body["runs"] == []
        [stretch] = body["unheard"]
        assert stretch["title"] == "0:25–0:45 · 5 lines"
        assert [line["time"] for line in stretch["lines"]] == [
            "0:25",
            "0:30",
            "0:35",
            "0:40",
            "0:45",
        ]

    def test_a_run_heard_far_from_its_time_beside_an_unheard_stretch_comes_back_with_both(
        self, env
    ):
        words = [w for w in heard_words() if not 3 <= round((w["start"] - 10) / 5) <= 5]
        record = {"syncedLyrics": lrc_slice(offset=lambda k: 15.0 if k >= 10 else 0.0)}
        song = LrcTimingEnv.song(env, words=words, record=record)

        body = self.check(env, song).get_json()

        assert (body["head"], body["tone"]) == ("Fits, but read the warning first.", "bad")
        assert [line["text"] for line in body["lines"] if line["warn"]] == [
            "2 lines are heard far from their time."
        ]
        assert [r["title"] for r in body["runs"]] == ["1:15–1:20 · 2 lines"]
        assert [r["title"] for r in body["unheard"]] == ["0:25–0:35 · 3 lines"]

    def test_a_song_with_a_bundle_but_no_heard_words_is_sent_to_regenerate(self, env):
        song = LrcTimingEnv.song(env, words=[])

        body = self.check(env, song).get_json()

        assert (body["status"], body["tone"], body["head"]) == (
            "no_reference",
            "info",
            "Can't check yet.",
        )
        assert body["song_info_link"] is True


class TestLrcSearchRoute:
    """The LRCLIB timing search: each match fitted to the clip as Check fit fits it, in the
    download's order."""

    LATE = lrc_slice(offset=lambda k: 20.0 if k >= 8 else 0.0)  # fits, with lines far from time
    OFF = lrc_slice(lines=range(40, 52))  # words the clip never sings: refused

    def search(self, env, song, query="invented song"):
        return env.client.get("/song_info/lrc_search", query_string={"song": song, "q": query})

    @staticmethod
    def listing(monkeypatch, *records):
        monkeypatch.setattr(lrclib, "search_query", lambda query: list(records))

    @staticmethod
    def record(record_id: int, text: str | None = None, **fields) -> dict:
        return {
            **LrcTimingEnv.RECORD,
            "id": record_id,
            "syncedLyrics": text or lrc_slice(),
            **fields,
        }

    def test_a_guest_gets_403_json(self, env):
        song = LrcTimingEnv.song(env)
        env.admin = False

        assert self.search(env, song).status_code == 403

    def test_a_path_outside_the_library_is_rejected(self, env):
        assert self.search(env, "/not/in/the/library.mp4").status_code == 400

    def test_the_query_is_trimmed_and_a_row_is_worded_for_the_page(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)
        searched = []

        def search_query(query):
            searched.append(query)
            return [LrcTimingEnv.RECORD]

        monkeypatch.setattr(lrclib, "search_query", search_query)

        found = self.search(env, song, "  invented song  ").get_json()

        assert searched == ["invented song"]
        assert found["video_length"] == "video is 3:20"
        [candidate] = found["candidates"]
        assert candidate["id"] == 11 and candidate["current"] is True  # the match on disk
        assert candidate["best"] is True
        assert candidate["fit"] == "3:20 · within a few s"
        assert "fit_near" not in candidate  # the length colours nothing here
        assert candidate["verdict"] == {"tone": "good", "text": "fits · matches 12 of 12 lines"}
        assert {"check", "mapped", "sheet_lines"}.isdisjoint(candidate)

    def test_a_far_length_is_shown_and_colours_nothing(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)
        self.listing(monkeypatch, self.record(5, duration=CLIP_S + 38))

        [candidate] = self.search(env, song).get_json()["candidates"]

        assert candidate["fit"] == "3:58 · 38 s longer"
        assert "fit_near" not in candidate
        assert candidate["verdict"]["tone"] == "good"

    def test_rows_are_in_the_bars_order_with_each_verdict_worded_for_its_fit(
        self, env, monkeypatch
    ):
        song = LrcTimingEnv.song(env)
        self.listing(
            monkeypatch, self.record(1, self.LATE), self.record(2, self.OFF), self.record(3)
        )

        rows = self.search(env, song).get_json()["candidates"]

        assert [(r["id"], r["best"], r["verdict"]) for r in rows] == [
            (3, True, {"tone": "good", "text": "fits · matches 12 of 12 lines"}),
            (1, False, {"tone": "bad", "text": "fits, check first · matches 12 of 12 lines"}),
            (2, False, {"tone": "bad", "text": "doesn't fit · matches 0 of 12 lines"}),
        ]

    def test_a_match_past_the_cue_limit_gives_no_count_its_card_lacks(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)
        too_long = "".join(f"[{k // 60:02d}:{k % 60:02d}.00] la\n" for k in range(MAX_CUES + 1))
        self.listing(monkeypatch, self.record(1, too_long))

        [row] = self.search(env, song).get_json()["candidates"]

        assert row["verdict"] == {"tone": "bad", "text": "doesn't fit"}

    def test_with_no_passing_record_none_is_best(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)
        self.listing(monkeypatch, self.record(1, self.LATE), self.record(2, self.OFF))

        rows = self.search(env, song).get_json()["candidates"]

        assert [(r["id"], r["best"]) for r in rows] == [(1, False), (2, False)]

    def test_a_rows_verdict_is_the_tone_check_fit_gives_the_same_match(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)
        self.listing(
            monkeypatch, self.record(1, self.LATE), self.record(2, self.OFF), self.record(3)
        )
        monkeypatch.setattr(lrclib, "get_record", MagicMock(side_effect=AssertionError("fetched")))

        rows = self.search(env, song).get_json()["candidates"]

        for row in rows:
            card = env.client.post(
                "/song_info/lrc_fit", json={"song": song, "lrclib_id": row["id"]}
            ).get_json()
            assert row["verdict"]["tone"] == card["tone"], row["id"]

    def test_a_song_with_no_heard_words_cannot_check_any_row_and_picks_none(self, env, monkeypatch):
        song = LrcTimingEnv.song(env, words=[])
        self.listing(monkeypatch, self.record(1), self.record(2))

        rows = self.search(env, song).get_json()["candidates"]

        assert [(r["best"], r["verdict"]) for r in rows] == [
            (False, {"tone": "info", "text": "can't check"})
        ] * 2

    def test_a_song_with_no_bundle_cannot_be_checked_either(self, env, monkeypatch):
        song = env.add_song("B---bbbbbbbbbbb.mp4")
        monkeypatch.setattr("pikaraoke.lib.library_regen.probe_duration", lambda path: CLIP_S)
        self.listing(monkeypatch, self.record(1))

        [row] = self.search(env, song).get_json()["candidates"]

        assert (row["best"], row["verdict"]["text"]) == (False, "can't check")

    def test_lrclib_out_of_reach_is_an_error_not_an_empty_list(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)

        def search_query(query):
            raise lrclib.LrclibUnavailable("timed out")

        monkeypatch.setattr(lrclib, "search_query", search_query)

        resp = self.search(env, song)

        assert resp.status_code == 502
        assert "LRCLIB can't be reached" in resp.get_json()["error"]

    def test_a_clip_whose_length_cannot_be_read_is_a_400_with_the_reason(self, env, monkeypatch):
        song = env.add_song("B---bbbbbbbbbbb.mp4")
        monkeypatch.setattr("pikaraoke.lib.library_regen.probe_duration", lambda path: None)

        resp = self.search(env, song)

        assert resp.status_code == 400
        assert "clip's length" in resp.get_json()["error"]

    def test_a_song_that_is_not_a_video_is_a_400(self, env):
        track = env.folder / "Track---aaaaaaaaaaa.mp3"
        track.write_bytes(b"")
        env.songs.add(str(track))

        resp = self.search(env, str(track))

        assert resp.status_code == 400
        assert "video songs only" in resp.get_json()["error"]


class TestLrcRepairRoute:
    """The Repair fits the match again on the server; the page's preview is not trusted."""

    def repair(self, env, song, **body):
        return env.client.post("/song_info/repair", json={"song": song, "source": "lrclib", **body})

    def test_the_fitted_lines_are_queued_and_the_lrc_on_disk_stays(self, env):
        song = LrcTimingEnv.song(env)

        response = self.repair(env, song)

        assert response.get_json() == {"success": True}
        regen = env.processing.enqueue_regen.call_args.args[0]
        plan = regen.song.plan
        assert (plan.kind, plan.seed, plan.label) == (
            "seed",
            {"lyrics_origin": "lrclib_srt"},
            "LRCLIB timing",
        )
        assert plan.lrclib_record is None and regen.song.replaces_custom is False
        assert clip_starts(plan.custom_text)[0] == pytest.approx(10.0, abs=0.1)

    def test_a_posted_id_is_queued_to_become_the_songs_lrc(self, env, monkeypatch):
        song = LrcTimingEnv.song(env)
        other = {**LrcTimingEnv.RECORD, "id": 12, "trackName": "Other"}
        monkeypatch.setattr(lrclib, "get_record", lambda record_id: other)

        self.repair(env, song, lrclib_id=12)

        assert env.processing.enqueue_regen.call_args.args[0].song.plan.lrclib_record is other

    @pytest.mark.parametrize(
        ("record", "refusal"),
        [
            (
                {"syncedLyrics": lrc_slice(lines=range(40, 52))},
                "Doesn't fit. Only 0 of 12 lines were found in the clip. "
                "The match is 3:20; this video is 3:20. "
                "Check that this match is the same song as the video. A cover, a live take or "
                "another language won't match the words heard.",
            ),
        ],
        ids=["too_few"],
    )
    def test_a_match_that_cannot_time_the_song_is_refused_in_the_previews_words(
        self, env, record, refusal
    ):
        song = LrcTimingEnv.song(env, record=record)
        preview = env.client.post("/song_info/lrc_fit", json={"song": song})

        response = self.repair(env, song)

        assert response.status_code == 400
        assert response.get_json()["error"] == _card_text(preview.get_json()) == refusal
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    @pytest.mark.parametrize("lrclib_id", ["11", True])
    def test_an_id_that_is_not_a_whole_number_is_rejected(self, env, lrclib_id):
        song = LrcTimingEnv.song(env)

        assert self.repair(env, song, lrclib_id=lrclib_id).status_code == 400
        env.processing.enqueue_regen.assert_not_called()

    @pytest.mark.parametrize("gap", [38, -35, None])
    def test_a_fit_is_queued_whatever_the_matchs_length(self, env, gap):
        song = LrcTimingEnv.song(env, record={"duration": None if gap is None else CLIP_S + gap})

        response = self.repair(env, song)

        assert response.get_json() == {"success": True}
        plan = env.processing.enqueue_regen.call_args.args[0].song.plan
        assert plan.seed == {"lyrics_origin": "lrclib_srt"}

    def test_a_refused_fit_is_refused_whatever_the_length(self, env):
        song = LrcTimingEnv.song(
            env, record={"duration": CLIP_S + 38, "syncedLyrics": lrc_slice(lines=range(40, 52))}
        )

        response = self.repair(env, song)

        assert response.status_code == 400
        assert response.get_json()["error"].startswith("Doesn't fit.")
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    def test_with_no_lrc_and_no_id_nothing_is_queued(self, env):
        song = LrcTimingEnv.song(env, record=False)

        response = self.repair(env, song)

        assert response.status_code == 400 and "Search for one" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()

    def test_a_guest_cannot(self, env):
        song = LrcTimingEnv.song(env)
        env.admin = False

        assert self.repair(env, song).status_code == 403
        env.processing.enqueue_regen.assert_not_called()


class TestCaptionCheckRoute:
    def check(self, env, song):
        return env.client.get("/song_info/caption_check", query_string={"song": song})

    def test_a_guest_gets_403_json(self, env):
        song = env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())
        env.admin = False

        response = self.check(env, song)

        assert response.status_code == 403
        assert response.get_json()["success"] is False

    def test_a_path_outside_the_library_is_rejected(self, env):
        outside = env.folder / "elsewhere---aaaaaaaaaaa.mp4"
        outside.write_bytes(b"")

        assert self.check(env, str(outside)).status_code == 400

    def test_reports_what_the_caption_check_found(self, env, monkeypatch):
        song = env.add_song("A---aaaaaaaaaaa.mp4", caption_bundle())
        checked = MagicMock(return_value=CaptionCheck(found=True, wpm=12.5, passed=False))
        monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", checked)

        response = self.check(env, song)

        assert response.get_json() == {"found": True, "passed": False, "wpm": 12.5}
        checked.assert_called_once()

    def test_a_song_with_no_youtube_id_is_a_400_with_the_reason(self, env, monkeypatch):
        song = env.add_song("No Id Song.mp4", caption_bundle())
        monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", MagicMock())

        response = self.check(env, song)

        assert response.status_code == 400
        assert "no YouTube ID" in response.get_json()["error"]


class TestGeniusLyricsRoute:
    def lyrics(self, env, genius_id):
        return env.client.get("/song_info/genius_lyrics", query_string={"id": genius_id})

    def test_a_guest_gets_403_json(self, env):
        env.admin = False

        response = self.lyrics(env, 7)

        assert response.status_code == 403
        env.genius.fetch_song.assert_not_called()

    @pytest.mark.parametrize("genius_id", ["", "abc", "7.5"])
    def test_an_id_that_is_not_a_number_is_rejected(self, env, genius_id):
        assert self.lyrics(env, genius_id).status_code == 400
        assert env.client.get("/song_info/genius_lyrics").status_code == 400
        env.genius.fetch_song.assert_not_called()

    def test_returns_the_title_artist_and_text(self, env):
        env.genius.fetch_song.return_value = GENIUS_SONG

        response = self.lyrics(env, 7)

        assert response.get_json() == {
            "title": "Defying Gravity",
            "artist": "Idina Menzel",
            "text": LYRICS,
        }

    def test_a_second_request_for_the_same_song_does_not_scrape_again(self, env):
        env.genius.fetch_song.return_value = GENIUS_SONG

        self.lyrics(env, 7)
        self.lyrics(env, 7)

        env.genius.fetch_song.assert_called_once_with(7)

    def test_a_song_genius_cannot_return_is_a_502_with_a_message(self, env):
        env.genius.fetch_song.side_effect = GeniusUnavailable("token not configured")

        response = self.lyrics(env, 7)

        assert response.status_code == 502
        body = response.get_json()
        assert body["success"] is False
        assert "Genius didn't return" in body["error"]
        assert "token" not in body["error"]


class TestLrclibSearchRoute:
    @pytest.fixture
    def song(self, env, monkeypatch):
        env.genius.fetch_song.return_value = GENIUS_SONG
        self.searches = []
        self.records = []

        def fake_search(query):
            self.searches.append(query)
            return self.records

        monkeypatch.setattr(lrclib, "search_query", fake_search)
        return env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

    def search(self, env, song, **params):
        query = {"song": song, "genius_id": 7, "q": "defying gravity menzel"}
        query.update(params)
        return env.client.get("/song_info/lrclib_search", query_string=query)

    def test_a_guest_gets_403_json(self, env, song):
        env.admin = False

        assert self.search(env, song).status_code == 403
        assert self.searches == []

    def test_a_path_outside_the_library_is_rejected(self, env, song):
        outside = env.folder / "elsewhere.mp4"
        outside.write_bytes(b"")

        assert self.search(env, str(outside)).status_code == 400
        assert self.searches == []

    @pytest.mark.parametrize("genius_id", ["", "abc"])
    def test_a_genius_id_that_is_not_a_number_is_rejected(self, env, song, genius_id):
        assert self.search(env, song, genius_id=genius_id).status_code == 400
        assert self.searches == []

    def test_searches_for_the_typed_terms_and_marks_best_and_current(self, env, song):
        # Heard words, so the download's check has something to fit the records against.
        song = env.add_song(
            "B---bbbbbbbbbbb.mp4",
            poor_genius_bundle(transcribe_words=heard_words(), media_duration_s=CLIP_S),
        )
        self.records = [
            lrclib_record(5, "Line one here", "Line two here", duration=354.0),
            {
                **lrclib_record(
                    6, "Line one here", "Line two here", "Line three here", "Line four here"
                ),
                "syncedLyrics": lrc_slice(),  # fits the heard words
            },
        ]
        lrclib.write_lrc(lrclib.lrc_path(Path(song)), self.records[0])

        body = self.search(env, song, q=" defying gravity ").get_json()

        assert self.searches == ["defying gravity"]
        assert body["video_duration_s"] == CLIP_S
        current, best = body["candidates"]
        assert (current["id"], current["best"], current["current"]) == (5, False, True)
        assert (best["id"], best["best"], best["current"]) == (6, True, False)
        assert (current["mapped"], best["sheet_lines"]) == (2, 4)
        assert current["duration_diff_s"] == 354 - CLIP_S
        assert best["syncedLyrics"] == self.records[1]["syncedLyrics"]

    def test_a_long_search_is_capped_before_it_is_sent(self, env, song):
        self.search(env, song, q=" " + "x" * 500)

        assert self.searches == ["x" * 200]

    def test_each_match_says_how_its_length_fits_the_video(self, env, song):
        no_length = lrclib_record(9, "Line one here")
        no_length["duration"] = None
        self.records = [
            lrclib_record(6, "Line one here", duration=259.0),
            lrclib_record(7, "Line one here", duration=354.0),
            lrclib_record(8, "Line one here", duration=227.0),
            no_length,
        ]

        body = self.search(env, song).get_json()

        assert body["video_length"] == "video is 4:17"
        assert [(c["fit"], c["fit_near"]) for c in body["candidates"]] == [
            ("4:19 · within a few s", True),
            ("5:54 · 97 s longer", False),
            ("3:47 · 30 s shorter", False),
            ("", None),
        ]

    def test_without_the_video_length_a_match_shows_only_its_own(self, env, song, monkeypatch):
        unmeasured = env.add_song("B---bbbbbbbbbbb.mp4", poor_genius_bundle(media_duration_s=None))
        monkeypatch.setattr("pikaraoke.lib.library_regen.probe_duration", lambda path: None)
        self.records = [lrclib_record(6, "Line one here", duration=354.0)]

        body = self.search(env, unmeasured).get_json()

        assert body["video_length"] is None
        [candidate] = body["candidates"]
        assert (candidate["fit"], candidate["fit_near"]) == ("5:54", None)

    def test_the_fit_text_follows_song_infos_length_rule(self, env, song, monkeypatch):
        monkeypatch.setattr("pikaraoke.routes.song_info._LENGTH_GAP_NOTED_S", 100)
        self.records = [lrclib_record(7, "Line one here", duration=354.0)]

        [candidate] = self.search(env, song).get_json()["candidates"]

        assert (candidate["fit"], candidate["fit_near"]) == ("5:54 · within a few s", True)

    def test_no_matches_is_an_empty_list(self, env, song):
        assert self.search(env, song).get_json()["candidates"] == []

    def test_genius_lyrics_that_cannot_be_fetched_are_a_502(self, env, song):
        env.genius.fetch_song.side_effect = GeniusUnavailable("down")

        response = self.search(env, song)

        assert response.status_code == 502
        assert response.get_json()["success"] is False


class TestLrclibSearchCustomRoute:
    """The same search, scored against the lyrics the admin typed (posted, not in the URL)."""

    SHEET = "[Verse]\r\nLine one here\r\nLine two here\r\n"

    @pytest.fixture
    def song(self, env, monkeypatch):
        env.genius.fetch_song.side_effect = AssertionError("Genius was asked")
        self.searches = []
        self.records = []

        def fake_search(query):
            self.searches.append(query)
            return self.records

        monkeypatch.setattr(lrclib, "search_query", fake_search)
        return env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

    def search(self, env, song, **body):
        payload = {"song": song, "q": "defying gravity menzel", "text": self.SHEET}
        payload.update(body)
        return env.client.post("/song_info/lrclib_search", json=payload)

    def test_a_guest_gets_403_json(self, env, song):
        env.admin = False

        assert self.search(env, song).status_code == 403
        assert self.searches == []

    @pytest.mark.parametrize("song_value", [None, ["a"], "/not/in/the/library.mp4"])
    def test_a_song_outside_the_library_is_rejected(self, env, song, song_value):
        assert self.search(env, song_value).status_code == 400
        assert self.searches == []

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("", "no lyric lines"),
            ("  \n ", "no lyric lines"),
            ("[Chorus]", "no lyric lines"),
            (None, "must be text"),
            (7, "must be text"),
            ("la " * 100_001, "too long"),
        ],
    )
    def test_a_sheet_that_cannot_be_used_is_refused_without_searching(
        self, env, song, text, message
    ):
        response = self.search(env, song, text=text)

        assert response.status_code == 400
        assert message in response.get_json()["error"]
        assert self.searches == []

    def test_a_long_search_is_capped_before_it_is_sent(self, env, song):
        self.search(env, song, q=" " + "x" * 500)

        assert self.searches == ["x" * 200]

    def test_the_candidates_are_scored_against_the_posted_sheet(self, env, song):
        self.records = [
            lrclib_record(5, "Line one here", "Words from nowhere", duration=354.0),
            lrclib_record(6, "Line one here", "Line two here", "Line three here", "Line four here"),
        ]
        lrclib.write_lrc(lrclib.lrc_path(Path(song)), self.records[0])

        body = self.search(env, song, q=" defying gravity ").get_json()

        assert self.searches == ["defying gravity"]
        current, best = body["candidates"]
        # the sheet is two lines (the [Verse] header doesn't count), not the Genius song's four
        assert (current["mapped"], current["sheet_lines"]) == (1, 2)
        assert (best["mapped"], best["sheet_lines"]) == (2, 2)
        assert (current["id"], current["current"], best["id"]) == (5, True, 6)

    def test_the_matches_are_worded_as_the_genius_search_words_them(self, env, song):
        self.records = [lrclib_record(7, "Line one here", duration=354.0)]

        body = self.search(env, song).get_json()

        assert body["video_length"] == "video is 4:17"
        [candidate] = body["candidates"]
        assert (candidate["fit"], candidate["fit_near"]) == ("5:54 · 97 s longer", False)

    @pytest.mark.parametrize("query", [None, ["x"], 5])
    def test_a_search_that_is_not_text_searches_as_empty(self, env, song, query):
        self.search(env, song, q=query)

        assert self.searches == [""]


class TestRepairRoute:
    @pytest.fixture
    def song(self, env):
        env.genius.fetch_song.return_value = GENIUS_SONG
        return env.add_song("A---aaaaaaaaaaa.mp4", poor_genius_bundle())

    def repair(self, env, song, **body):
        return env.client.post("/song_info/repair", json={"song": song, **body})

    def queued(self, env):
        env.processing.enqueue_regen.assert_called_once()
        return env.processing.enqueue_regen.call_args.args[0]

    def test_the_lyrics_record_edited_flag_and_language_ride_on_a_custom_repair(self, env, song):
        response = self.repair(
            env,
            song,
            source="custom",
            text="Line one\n",
            lyrics_lrclib_id=812,
            edited=True,
            language="yue",
        )

        assert response.status_code == 200
        plan = self.queued(env).song.plan
        assert plan.seed["lrclib_lyrics"] == {"id": 812, "edited": True}
        env.k.song_manager.set_language.assert_called_once_with(song, "yue")

    def test_an_lrclib_lyrics_id_that_is_not_a_number_is_rejected(self, env, song):
        response = self.repair(
            env, song, source="custom", text="Line one\n", lyrics_lrclib_id="812"
        )

        assert response.status_code == 400
        assert "lyrics_lrclib_id must be a number" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()

    def test_an_unknown_language_is_rejected(self, env, song):
        response = self.repair(env, song, source="caption", language="fr")

        assert response.status_code == 400
        env.processing.enqueue_regen.assert_not_called()

    def test_a_guest_cannot(self, env, song):
        env.admin = False

        response = self.repair(env, song, source="caption")

        assert response.status_code == 403
        env.processing.enqueue_regen.assert_not_called()

    @pytest.mark.parametrize("body", [{"song": None}, {"song": ["a"]}, {}, [1]])
    def test_a_missing_or_malformed_song_is_rejected(self, env, song, body):
        assert env.client.post("/song_info/repair", json=body).status_code == 400
        env.processing.enqueue_regen.assert_not_called()

    def test_a_path_outside_the_library_is_rejected_and_nothing_is_backed_up(self, env, song):
        outside = env.folder / "elsewhere.mp4"
        outside.write_bytes(b"")
        write_bundle(env.folder, outside.stem, **poor_genius_bundle())

        assert self.repair(env, str(outside), source="caption").status_code == 400
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    def test_each_source_queues_its_plan_as_a_repair_that_wipes_first(self, env, song):
        assert self.repair(env, song, source="caption").get_json() == {"success": True}

        regen = self.queued(env)
        assert regen.song.plan.kind == "fetch"
        assert (regen.label, regen.reset) == ("Repair", True)
        assert str(regen.song.song_path) == song

    def test_transcription_is_no_longer_a_source(self, env, song):
        response = self.repair(env, song, source="transcribe")

        assert response.status_code == 400
        assert "Unknown lyric source" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()

    def test_a_genius_pick_queues_a_sidecar_plan_and_backs_up_only_that_song(self, env, song):
        env.add_song("B---bbbbbbbbbbb.mp4", poor_genius_bundle())

        response = self.repair(env, song, source="genius", genius_id=8)

        assert response.get_json() == {"success": True}
        plan = self.queued(env).song.plan
        assert (plan.kind, plan.genius_id) == ("sidecar", 8)
        [backup] = env.folder.glob("regen_backups/*")
        assert [p.name for p in (backup / "alignment_debug").iterdir()] == ["A---aaaaaaaaaaa.json"]

    def test_an_lrclib_id_queues_that_record(self, env, song, monkeypatch):
        monkeypatch.setattr(lrclib, "get_record", lambda record_id: lrclib_record(record_id, "x"))

        self.repair(env, song, source="genius", genius_id=8, lrclib_id=42)

        assert self.queued(env).song.plan.lrclib_record["id"] == 42

    def test_skipping_lrclib_queues_the_skip(self, env, song):
        self.repair(env, song, source="genius", genius_id=8, lrclib_skip=True)

        plan = self.queued(env).song.plan
        assert plan.lrclib_skip is True and plan.lrclib_record is None

    def test_a_match_lrclib_does_not_return_queues_nothing(self, env, song, monkeypatch):
        monkeypatch.setattr(lrclib, "get_record", lambda record_id: None)

        response = self.repair(env, song, source="genius", genius_id=8, lrclib_id=42)

        assert response.status_code == 400
        assert "LRCLIB didn't return that match" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    @pytest.mark.parametrize(
        "body",
        [
            {"source": "genius", "genius_id": "8"},
            {"source": "genius", "genius_id": True},
            {"source": "genius", "genius_id": 8, "lrclib_id": 5.5},
            {"source": "genius", "genius_id": 8, "lrclib_id": "5"},
            {"source": "genius", "genius_id": 8, "lrclib_skip": "yes"},
        ],
    )
    def test_ids_and_flags_of_the_wrong_type_are_rejected(self, env, song, body):
        response = self.repair(env, song, **body)

        assert response.status_code == 400
        env.processing.enqueue_regen.assert_not_called()

    def test_a_custom_sheet_queues_the_sheet_plan_and_asks_genius_for_nothing(self, env, song):
        env.genius.fetch_song.side_effect = AssertionError("Genius was asked")

        response = self.repair(env, song, source="custom", text="Line one\r\nLine two\r")

        assert response.get_json() == {"success": True}
        regen = self.queued(env)
        assert (regen.label, regen.reset) == ("Repair", True)
        assert (regen.song.plan.kind, regen.song.plan.seed) == ("seed", {"lyrics_origin": "custom"})
        assert regen.song.plan.custom_text == "Line one\nLine two\n"
        [backup] = env.folder.glob("regen_backups/*")
        assert [p.name for p in (backup / "alignment_debug").iterdir()] == ["A---aaaaaaaaaaa.json"]

    def test_an_lrclib_choice_rides_on_a_custom_sheet(self, env, song, monkeypatch):
        monkeypatch.setattr(lrclib, "get_record", lambda record_id: lrclib_record(record_id, "x"))

        self.repair(env, song, source="custom", text="Line one", lrclib_id=42)

        assert self.queued(env).song.plan.lrclib_record["id"] == 42

    def test_skipping_lrclib_rides_on_a_custom_sheet(self, env, song):
        self.repair(env, song, source="custom", text="Line one", lrclib_skip=True)

        assert self.queued(env).song.plan.lrclib_skip is True

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            ({"text": ""}, "no lyric lines"),
            ({"text": "  \n\n"}, "no lyric lines"),
            ({"text": "[Verse 1]"}, "no lyric lines"),
            ({}, "must be text"),
            ({"text": None}, "must be text"),
            ({"text": 12}, "must be text"),
            ({"text": ["Line one"]}, "must be text"),
            ({"text": "la " * 100_001}, "too long"),
        ],
    )
    def test_a_sheet_that_cannot_be_used_queues_nothing_and_backs_up_nothing(
        self, env, song, body, message
    ):
        response = self.repair(env, song, source="custom", **body)

        assert response.status_code == 400
        assert message in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()
        assert not list(env.folder.glob("regen_backups/*"))

    @pytest.mark.parametrize("body", [{}, {"source": "lyrics-from-the-moon"}, {"source": None}])
    def test_an_unknown_source_is_rejected(self, env, song, body):
        response = self.repair(env, song, **body)

        assert response.status_code == 400
        assert "Unknown lyric source" in response.get_json()["error"]

    def test_a_genius_pick_without_an_id_is_rejected(self, env, song):
        response = self.repair(env, song, source="genius")

        assert response.status_code == 400
        assert "Pick a Genius song" in response.get_json()["error"]

    def test_a_busy_song_is_refused(self, env, song):
        env.processing.get_active_job.return_value = song

        response = self.repair(env, song, source="caption")

        assert response.status_code == 400
        assert "waiting or running" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()


# --- bulk runs -------------------------------------------------------------

PASS = CaptionCheck(found=True, wpm=40.0, passed=True)
NO_CAPTION = CaptionCheck(found=False, wpm=None, passed=False)


def run_library(env) -> dict[str, str]:
    """Three songs a run sorts three ways; returns their library paths by name.

    behind    an older genius bundle with its lines: a source to replay
    unlined   an older bundle with a Genius id and no lines: nothing to replay, can keep
    no_id     no bundle and no YouTube id: needs a pick
    """
    behind = env.add_song(
        "Behind---bbbbbbbbbbb.mp4",
        {
            "schema_version": SCHEMA_VERSION - 1,
            "lyrics": {"origin": "genius", "genius": GENIUS, "lines": ["one"]},
        },
    )
    unlined = env.add_song(
        "Unlined---ccccccccccc.mp4",
        {"schema_version": SCHEMA_VERSION - 1, "lyrics": {"origin": "genius", "genius": GENIUS}},
    )
    no_id = env.add_song("No Id Song.mp4")
    return {"behind": behind, "unlined": unlined, "no_id": no_id}


def finish_checks(env) -> None:
    checker = env.k.library_tools._checker
    if checker is not None:
        checker.join(10)
        assert not checker.is_alive()


@pytest.fixture
def run(env, monkeypatch):
    """The library of run_library with a reprocess open and its checks done (no captions)."""
    monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", lambda job: NO_CAPTION)
    paths = run_library(env)
    assert env.client.post("/library/run", json={"mode": "all"}).status_code == 200
    finish_checks(env)
    return paths


def hold_captions(monkeypatch) -> threading.Event:
    """Patch the caption check to wait for the returned event, then find no caption."""
    release = threading.Event()

    def check(job):
        release.wait(10)
        return NO_CAPTION

    monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", check)
    return release


def post_run(env, action, **body):
    return env.client.post(f"/library/run/{action}", json=body)


def page_script(html: str) -> str:
    """The run page's own script block."""
    start = html.rindex("<script>", 0, html.index("var URLS"))
    return html[start : html.index("</script>", start)]


class TestRunAccess:
    @pytest.mark.parametrize(
        "method, path",
        [
            ("post", "/library/run"),
            ("get", "/library/run/status"),
            ("post", "/library/run/pick"),
            ("post", "/library/run/keep_all"),
            ("post", "/library/run/recheck"),
            ("post", "/library/run/queue"),
            ("post", "/library/run/discard"),
        ],
    )
    def test_a_guest_cannot_use_the_json_routes(self, env, run, method, path):
        env.admin = False

        response = getattr(env.client, method)(path, json={"mode": "all"})

        assert response.status_code == 403
        assert response.get_json()["success"] is False
        env.processing.enqueue_regen.assert_not_called()
        assert env.k.library_tools.run_view() is not None

    @pytest.mark.parametrize("path", ["/library/run", "/library/run/picks"])
    def test_a_guest_is_sent_back_to_the_browser_from_the_pages(self, env, run, path):
        env.admin = False

        response = env.client.get(path)

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/__stub/files.browse")


class TestOpenRunRoute:
    @pytest.fixture(autouse=True)
    def captions(self, monkeypatch):
        monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", lambda job: NO_CAPTION)

    def test_opens_a_run_that_the_status_then_describes(self, env):
        paths = run_library(env)

        response = env.client.post("/library/run", json={"mode": "all"})
        finish_checks(env)

        assert response.get_json() == {"success": True}
        status = env.client.get("/library/run/status").get_json()
        assert status["open"] is True and status["mode"] == "all"
        assert {s["title"] for s in status["songs"]} == {
            SongManager.filename_from_path(path) for path in paths.values()
        }

    def test_the_status_puts_each_songs_source_in_words(self, env):
        run_library(env)
        env.client.post("/library/run", json={"mode": "all"})
        finish_checks(env)

        songs = env.client.get("/library/run/status").get_json()["songs"]

        assert {s["now"] for s in songs} == {
            "Now: Genius, Defying Gravity · Kristin Chenoweth",
            "Not processed yet",
        }

    def test_the_status_says_a_custom_song_has_custom_lyrics(self, env):
        env.add_song("Mine---aaaaaaaaaaa.mp4", custom_bundle())
        sheet = env.folder / "lyrics" / "Mine---aaaaaaaaaaa.custom.txt"
        sheet.parent.mkdir()
        sheet.write_text("one\n", encoding="utf-8")
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)

        [song] = env.client.get("/library/run/status").get_json()["songs"]

        assert song["now"] == "Now: custom lyrics"
        assert song["group"] == "reuse"

    def test_the_status_says_a_movie_song_has_movie_subtitles(self, env):
        env.add_song("Mine---aaaaaaaaaaa.mp4", movie_bundle())
        write_sheet(env.folder, "Mine---aaaaaaaaaaa", suffix=".custom.srt")
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)

        [song] = env.client.get("/library/run/status").get_json()["songs"]

        assert song["now"] == "Now: movie subtitles"
        assert song["group"] == "reuse"

    def test_the_status_says_an_lrclib_timed_song_is_timed_by_lrclib(self, env):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_srt", "lines": ["one"]}
        env.add_song("Mine---aaaaaaaaaaa.mp4", bundle)
        write_sheet(env.folder, "Mine---aaaaaaaaaaa", suffix=".lrclib.srt")
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)

        [song] = env.client.get("/library/run/status").get_json()["songs"]

        assert song["now"] == "Now: LRCLIB timing"
        assert song["group"] == "reuse"

    @pytest.mark.parametrize(
        ("suffix", "now"),
        [
            (".lrclib-auto.srt", "Now: LRCLIB timing (auto)"),
            (".lrclib-auto-edited.srt", "Now: LRCLIB timing (auto, edited)"),
        ],
    )
    def test_the_status_says_an_lrclib_song_the_download_picked_is_automatic(
        self, env, suffix, now
    ):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_auto_srt", "genius": GENIUS, "lines": ["one"]}
        env.add_song("Mine---aaaaaaaaaaa.mp4", bundle)
        write_sheet(env.folder, "Mine---aaaaaaaaaaa", suffix=suffix)
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)

        [song] = env.client.get("/library/run/status").get_json()["songs"]

        assert song["now"] == now
        assert song["group"] == "reuse"  # the sheet on disk wins a reset

    def test_an_automatic_song_whose_sheet_is_gone_names_the_genius_song_keep_all_keeps(self, env):
        bundle = caption_bundle()
        bundle["lyrics"] = {"origin": "lrclib_auto_srt", "genius": GENIUS, "lines": ["one"]}
        env.add_song("Mine---aaaaaaaaaaa.mp4", bundle)  # no .lrclib-auto.srt beside it
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)

        [song] = env.client.get("/library/run/status").get_json()["songs"]

        assert song["now"] == "Now: Genius, Defying Gravity · Kristin Chenoweth"
        assert song["group"] == "needs_pick" and song["genius_id"] == 7  # what Keep all keeps

    def test_the_reset_run_says_custom_lyrics_keep_theirs(self, env):
        env.add_song("Mine---aaaaaaaaaaa.mp4", custom_bundle())  # not custom by itself: no sheet
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)

        html = text(env.client.get("/library/run"))

        assert "except songs with custom lyrics or movie subtitles, which keep them" in html

    def test_the_status_without_a_run(self, env):
        assert env.client.get("/library/run/status").get_json() == {"open": False}

    @pytest.mark.parametrize("body", [None, [], {}, {"mode": None}, {"mode": 3}, {"mode": ["all"]}])
    def test_a_missing_or_malformed_mode_is_rejected(self, env, body):
        run_library(env)

        response = env.client.post("/library/run", json=body)

        assert response.status_code == 400
        assert env.k.library_tools.run_view() is None

    def test_an_unknown_mode_is_rejected(self, env):
        run_library(env)

        response = env.client.post("/library/run", json={"mode": "everything"})

        assert response.status_code == 400
        assert "Unknown run" in response.get_json()["error"]

    def test_a_second_run_is_refused(self, env):
        run_library(env)
        env.client.post("/library/run", json={"mode": "all"})
        finish_checks(env)

        response = env.client.post("/library/run", json={"mode": "reset"})

        assert response.status_code == 400
        assert "already open" in response.get_json()["error"]

    def test_a_run_with_no_songs_is_refused(self, env):
        response = env.client.post("/library/run", json={"mode": "stale"})

        assert response.status_code == 400
        assert "no songs" in response.get_json()["error"]


class TestRunPages:
    def test_the_preview_embeds_the_run_under_its_title(self, env, run):
        html = text(env.client.get("/library/run"))

        assert "<h1>Reprocess all songs " in html
        assert html.index('class="page-back') < html.index("<h1>")  # the back link sits above
        assert "Every song is redone on the current code" in html
        assert '"group": "needs_pick"' in html
        assert SongManager.filename_from_path(run["no_id"]) in html

    @pytest.mark.parametrize(
        "mode, title",
        [("stale", "Update stale songs"), ("reset", "Reset all songs")],
    )
    def test_each_mode_has_its_title(self, env, monkeypatch, mode, title):
        monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", lambda job: NO_CAPTION)
        run_library(env)
        env.client.post("/library/run", json={"mode": mode})
        finish_checks(env)

        assert f"<h1>{title} " in text(env.client.get("/library/run"))

    @pytest.mark.parametrize("path", ["/library/run", "/library/run/picks"])
    def test_without_a_run_both_go_to_the_tools_tab(self, env, path):
        response = env.client.get(path)

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/__stub/processing.processing#tools")

    def test_the_pick_page_is_the_previews_while_captions_are_checked(self, env, monkeypatch):
        release = hold_captions(monkeypatch)
        run_library(env)
        env.client.post("/library/run", json={"mode": "reset"})

        response = env.client.get("/library/run/picks")
        release.set()
        finish_checks(env)

        assert response.status_code == 302
        assert response.headers["Location"] == "/library/run"

    def test_the_pick_page_shows_the_songs_that_need_a_pick(self, env, run):
        response = env.client.get("/library/run/picks")
        html = text(response)

        assert response.status_code == 200
        assert "<h1>Reprocess all songs: picks</h1>" in html
        assert SongManager.filename_from_path(run["no_id"]) in html
        assert '"needs_pick": true' in html

    @pytest.mark.parametrize("page", ["library_run", "pick_pass"])
    def test_text_from_songs_and_genius_goes_in_as_text_never_as_markup(self, env, run, page):
        route = "/library/run" if page == "library_run" else "/library/run/picks"
        code = page_script(text(env.client.get(route))) + shared_script()

        assert ".html(" not in code
        assert ".innerHTML" not in code

    @pytest.mark.parametrize("route", ["/library/run", "/library/run/picks"])
    def test_the_run_pages_take_their_helpers_from_the_shared_file(self, env, run, route):
        html = text(env.client.get(route))

        assert_loads_shared_helpers(html, page_script(html))

    def test_the_preview_polls_only_while_captions_are_being_checked(self, env, run):
        code = page_script(text(env.client.get("/library/run")))

        assert "if (!state.run.checking) return;" in code

    def test_the_pick_page_drops_a_genius_search_that_a_newer_one_replaced(self, env, run):
        code = page_script(text(env.client.get("/library/run/picks")))

        assert code.count("seq !== state.seq") == 2  # the answer and the failure

    def test_the_preview_goes_on_to_queue_once_no_pick_is_left(self, env, run):
        code = page_script(text(env.client.get("/library/run")))

        assert "return run.to_pick - run.picked > 0;" in code
        assert code.count("picksLeft(") == 4  # its definition, the button, its note, the tap
        assert "$('#lr-after-picks').toggleClass('is-hidden', !picksLeft(run));" in code
        assert "to_pick > 0" not in code

    def test_the_pick_page_takes_no_other_pick_while_one_saves(self, env, run):
        code = page_script(text(env.client.get("/library/run/picks")))

        # Keep and Skip song; Use pick also waits for a selected hit (and a
        # Chinese song's language).
        assert code.count(".prop('disabled', state.sending)") == 2
        assert "picker.selected === null || state.sending ||" in code
        # A save's answer closes only the picker it was made in.
        assert "if (state.open === song.song) state.open = null;" in code

    def test_the_pick_page_tags_the_admins_own_genius_pick(self, env, run):
        code = page_script(text(env.client.get("/library/run/picks")))

        assert "song.pick.kind === 'genius' && hit.id === song.pick.genius_id" in code
        assert '"your pick"' in code


class TestRunPickRoutes:
    def test_a_pick_is_saved_and_the_run_comes_back(self, env, run):
        response = post_run(env, "pick", song=run["no_id"], pick={"kind": "skip"})

        answer = response.get_json()
        assert answer["success"] is True
        picked = {s["song"]: s["pick"] for s in answer["run"]["songs"]}
        assert picked[run["no_id"]] == {"kind": "skip"}
        assert (answer["run"]["to_pick"], answer["run"]["picked"]) == (2, 1)

    def test_a_genius_hit_is_saved_with_its_title_and_artist(self, env, run):
        pick = {"kind": "genius", "genius_id": 9, "title": "Song", "artist": "Artist"}

        response = post_run(env, "pick", song=run["no_id"], pick=pick)

        assert response.status_code == 200
        songs = {s["song"]: s for s in response.get_json()["run"]["songs"]}
        assert songs[run["no_id"]]["pick"] == pick
        assert songs[run["no_id"]]["group"] == "genius"

    @pytest.mark.parametrize("body", [{}, {"song": None}, {"song": ["a"]}, {"song": 3}])
    def test_a_missing_or_malformed_song_is_rejected(self, env, run, body):
        assert env.client.post("/library/run/pick", json=body).status_code == 400

    @pytest.mark.parametrize("pick", [None, "skip", {"kind": "nap"}, {"kind": "genius"}])
    def test_a_malformed_pick_is_rejected(self, env, run, pick):
        response = post_run(env, "pick", song=run["no_id"], pick=pick)

        assert response.status_code == 400
        songs = {s["song"]: s for s in env.client.get("/library/run/status").get_json()["songs"]}
        assert songs[run["no_id"]]["pick"] is None

    def test_a_song_outside_the_run_is_rejected(self, env, run):
        response = post_run(env, "pick", song="/elsewhere/a.mp4", pick={"kind": "skip"})

        assert response.status_code == 400
        assert "isn't in this run" in response.get_json()["error"]

    def test_a_song_that_needs_no_pick_is_rejected(self, env, run):
        response = post_run(env, "pick", song=run["behind"], pick={"kind": "skip"})

        assert response.status_code == 400
        assert "doesn't need a pick" in response.get_json()["error"]

    def test_keep_all_keeps_what_can_be_kept_and_says_how_many(self, env, run):
        response = post_run(env, "keep_all")

        answer = response.get_json()
        assert (answer["success"], answer["kept"]) == (True, 1)
        songs = {s["song"]: s for s in answer["run"]["songs"]}
        assert songs[run["unlined"]]["pick"]["kind"] == "keep"
        assert songs[run["no_id"]]["pick"] is None

    def test_keep_all_without_a_run_is_refused(self, env):
        response = post_run(env, "keep_all")

        assert response.status_code == 400
        assert "No run is open" in response.get_json()["error"]

    def test_discard_closes_the_run(self, env, run):
        assert post_run(env, "discard").get_json() == {"success": True}

        assert env.client.get("/library/run/status").get_json() == {"open": False}


FAILED = CaptionCheck(found=False, wpm=None, passed=False, failed=True)


class TestRunRecheck:
    @pytest.fixture
    def failed_run(self, env, monkeypatch):
        """A reset whose two caption checks (behind, unlined) couldn't run."""
        monkeypatch.setattr("pikaraoke.lib.library_tools.CAPTION_RETRY_PAUSE_S", 0)
        monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", lambda job: FAILED)
        paths = run_library(env)
        env.client.post("/library/run", json={"mode": "reset"})
        finish_checks(env)
        return paths

    def test_check_again_checks_the_failed_songs_and_answers_with_the_run(
        self, env, failed_run, monkeypatch
    ):
        assert env.client.get("/library/run/status").get_json()["failed"] == 2
        monkeypatch.setattr("pikaraoke.lib.library_tools.check_caption", lambda job: PASS)

        answer = post_run(env, "recheck").get_json()
        finish_checks(env)

        assert answer["success"] is True and answer["run"]["open"] is True
        status = env.client.get("/library/run/status").get_json()
        assert status["failed"] == 0
        assert {s["song"]: s["group"] for s in status["songs"]}[failed_run["unlined"]] == "caption"

    def test_a_refusal_is_a_400(self, env, run):
        response = post_run(env, "recheck")

        assert response.status_code == 400
        assert "No caption check failed" in response.get_json()["error"]

    def test_the_preview_offers_check_again_for_failed_checks(self, env, failed_run):
        html = text(env.client.get("/library/run"))
        code = page_script(html)

        assert 'id="lr-failed"' in html and 'id="lr-recheck"' in html
        assert "caption checks failed: YouTube didn\\u0027t answer." in code
        assert "run.checking || !run.failed" in code
        assert "song.caption && song.caption.failed" in code

    def test_the_pick_page_marks_a_song_whose_check_failed(self, env, failed_run):
        code = page_script(text(env.client.get("/library/run/picks")))

        assert "Caption check failed: YouTube didn\\u0027t answer." in code
        assert "song.caption && song.caption.failed" in code


class TestRunQueueRoute:
    @staticmethod
    def pick_everything(env, run):
        post_run(env, "pick", song=run["unlined"], pick={"kind": "keep"})
        post_run(env, "pick", song=run["no_id"], pick={"kind": "genius", "genius_id": 4})

    def flashes(self, env) -> list:
        with env.client.session_transaction() as session:
            return session.get("_flashes", [])

    def test_queues_every_song_and_leaves_a_note_for_the_processing_page(self, env, run):
        self.pick_everything(env, run)

        response = post_run(env, "queue")

        answer = response.get_json()
        assert (answer["success"], answer["queued"], answer["busy"]) == (True, 3, 0)
        assert env.processing.enqueue_regen.call_count == 3
        [(category, message)] = self.flashes(env)
        assert category == "is-success"
        assert message == f"Queued 3 songs. Backup: {answer['backup']}."
        assert env.client.get("/library/run/status").get_json() == {"open": False}

    def test_the_note_says_how_many_were_left_out_as_busy(self, env, run):
        self.pick_everything(env, run)
        env.processing.pending_jobs = [run["behind"]]

        post_run(env, "queue")

        [(_category, message)] = self.flashes(env)
        assert message.startswith(
            "Queued 2 songs. 1 song was left out: it is already waiting or running."
        )

    def test_it_refuses_while_a_song_still_needs_a_pick(self, env, run):
        response = post_run(env, "queue")

        assert response.status_code == 400
        assert "Pick lyrics for every song" in response.get_json()["error"]
        env.processing.enqueue_regen.assert_not_called()
        assert not self.flashes(env)
        assert env.client.get("/library/run/status").get_json()["open"] is True


# ---------------------------------------------------------------------------
# Songs downloaded without a usable caption: the pick page and its route
# ---------------------------------------------------------------------------


@pytest.fixture
def listed_song(env, tmp_path, monkeypatch):
    """A fresh download with no caption, waiting for a pick (its choice file goes to tmp_path).

    A song handed to ``enqueue`` waits in ``pending_jobs``, as in the processing manager.
    """
    monkeypatch.setattr("pikaraoke.lib.genius.get_temp_directory", lambda *a: str(tmp_path / "tmp"))
    env.processing.enqueue.side_effect = lambda path: env.processing.pending_jobs.append(path)
    song = env.add_song("Fresh Song---aaaaaaaaaaa.mp4")
    env.k.library_tools.on_song_downloaded(song)
    return song


def post_pick(env, **body):
    return env.client.post("/library/needs_pick/pick", json=body)


class TestPicksPage:
    def test_a_guest_is_sent_back_to_the_browser(self, env, listed_song):
        env.admin = False

        response = env.client.get("/library/picks")

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/__stub/files.browse")

    def test_the_page_lists_the_song_with_where_it_came_from_and_why_it_waits(
        self, env, listed_song
    ):
        response = env.client.get("/library/picks")
        html = text(response)

        assert response.status_code == 200
        assert "<h1>Pick lyrics</h1>" in html
        assert "Fresh Song" in html
        assert "Download \\u00b7 no caption" in html  # tojson escapes the dot
        assert '"needs_pick": true' in html
        assert 'href="/__stub/processing.processing#jobs"' in html

    def test_it_is_the_pick_pass_without_the_run_controls(self, env, listed_song):
        html = text(env.client.get("/library/picks"))

        assert "var LIST = true;" in html
        assert 'id="pp-keep-all"' not in html and 'id="pp-queue"' not in html
        assert 'data-filter="poor"' not in html
        assert 'data-filter="topick"' in html and 'data-filter="picked"' in html
        assert "/library/needs_pick/pick" in html

    def test_lrclib_lyrics_are_a_mode_of_a_listed_chinese_song_searched_only_once_chosen(
        self, env, listed_song
    ):
        html = text(env.client.get("/library/picks"))
        code = page_script(html)

        assert "/song_info/lrclib_lyrics" in html
        assert "if (song.chinese === true) modes.push(['lrclib', T.lrclib]);" in code
        # The search runs from the mode button, not from opening the song.
        assert (
            "picker.lrclibRows === null && picker.lrclibMessage === null) searchLrclib(song)"
            in code
        )
        opening = code.split("function toggle(song, search)")[1].split("function searchGenius")[0]
        assert "searchLrclib" not in opening
        assert "lyrics_lrclib_id: picker.lrclibSelected.id" in code
        assert "edited: picker.lrclibText !== picker.lrclibSelected.text" in code

    def test_a_runs_pick_pass_keeps_its_controls(self, env, run):
        html = text(env.client.get("/library/run/picks"))

        assert "var LIST = false;" in html
        assert 'id="pp-keep-all"' in html and 'id="pp-queue"' in html
        assert 'data-filter="poor"' in html

    def test_with_nothing_listed_the_page_says_so(self, env):
        response = env.client.get("/library/picks")

        assert response.status_code == 200
        assert '"songs": []' in text(response)

    def test_a_picked_song_cannot_be_opened_or_changed(self, env, listed_song):
        code = page_script(text(env.client.get("/library/picks")))

        assert "if (!(LIST && song.pick)) toggle(song);" in code
        assert "if (!LIST) {" in code  # Change and Skip song are for a run only
        assert "if (LIST) return T.pickedProcessing;" in code
        assert "Picked \\u00b7 processing" in code

    def test_text_from_songs_goes_in_as_text_never_as_markup(self, env, listed_song):
        html = text(env.client.get("/library/picks"))
        code = page_script(html) + shared_script()

        assert ".html(" not in code and ".innerHTML" not in code
        assert_loads_shared_helpers(html, page_script(html))


class TestNeedsPickRoute:
    def test_a_guest_cannot_pick(self, env, listed_song):
        env.admin = False

        response = post_pick(env, song=listed_song, pick={"kind": "skip"})

        assert response.status_code == 403
        assert response.get_json()["success"] is False
        env.processing.enqueue.assert_not_called()

    def test_a_pick_queues_the_song_and_the_list_comes_back_with_it_picked(self, env, listed_song):
        response = post_pick(env, song=listed_song, pick={"kind": "genius", "genius_id": 42})

        answer = response.get_json()
        assert response.status_code == 200 and answer["success"] is True
        assert (answer["run"]["to_pick"], answer["run"]["picked"]) == (1, 1)
        assert answer["run"]["songs"][0]["now"] == "Download · no caption"
        env.processing.enqueue.assert_called_once_with(listed_song)
        assert read_choice("aaaaaaaaaaa") == {"genius_id": 42, "yt_id": "aaaaaaaaaaa"}

    def test_a_chinese_song_is_picked_with_its_language(self, env, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "pikaraoke.lib.genius.get_temp_directory", lambda *a: str(tmp_path / "tmp")
        )
        env.processing.enqueue.side_effect = lambda path: env.processing.pending_jobs.append(path)
        song = env.add_song("周杰倫 - 晴天---aaaaaaaaaaa.mp4")
        env.k.library_tools.on_song_downloaded(song)
        env.k.library_tools._list_for_pick(song, "no_caption", "download")

        refused = post_pick(env, song=song, pick={"kind": "genius", "genius_id": 42})
        accepted = post_pick(
            env, song=song, pick={"kind": "genius", "genius_id": 42, "language": "yue"}
        )

        assert refused.status_code == 400
        assert "Mandarin or Cantonese" in refused.get_json()["error"]
        assert accepted.status_code == 200
        env.k.song_manager.set_language.assert_called_once_with(song, "yue")
        env.processing.enqueue.assert_called_once_with(song)

    def test_a_custom_pick_queues_a_regen(self, env, listed_song):
        response = post_pick(env, song=listed_song, pick={"kind": "custom", "text": "Line one\n"})

        assert response.status_code == 200
        env.processing.enqueue_regen.assert_called_once()
        assert read_choice("aaaaaaaaaaa") is None

    def test_transcribe_is_no_longer_a_pick(self, env, listed_song):
        response = post_pick(env, song=listed_song, pick={"kind": "transcribe"})

        assert response.status_code == 400
        assert "Unknown pick" in response.get_json()["error"]

    @pytest.mark.parametrize("song", [None, 5, ["x"]])
    def test_a_request_without_a_song_is_refused(self, env, listed_song, song):
        response = post_pick(env, song=song, pick={"kind": "genius", "genius_id": 9})

        assert response.status_code == 400
        env.processing.enqueue.assert_not_called()

    def test_a_body_that_is_not_json_is_refused(self, env, listed_song):
        response = env.client.post("/library/needs_pick/pick", data="nope")

        assert response.status_code == 400

    def test_a_song_that_is_not_listed_is_refused_with_the_reason(self, env, listed_song):
        other = env.add_song("Other---bbbbbbbbbbb.mp4")

        response = post_pick(env, song=other, pick={"kind": "genius", "genius_id": 9})

        assert response.status_code == 400
        assert "isn't waiting for a pick" in response.get_json()["error"]
        env.processing.enqueue.assert_not_called()

    def test_a_pick_that_is_not_a_choice_is_refused_and_the_song_stays_to_pick(
        self, env, listed_song
    ):
        response = post_pick(env, song=listed_song, pick={"kind": "skip"})

        assert response.status_code == 400
        env.processing.enqueue.assert_not_called()
        assert env.k.library_tools.needs_pick_view()["picked"] == 0


# ---------------------------------------------------------------------------
# Playlists
# ---------------------------------------------------------------------------

PLAYLIST_LINK = "https://www.youtube.com/playlist?list=PLabc"


class TestPlaylistPage:
    def test_a_guest_is_sent_back_to_the_browser(self, env):
        env.admin = False

        response = env.client.get("/library/playlist")

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/__stub/files.browse")

    def test_the_page_opens_with_the_link_the_tools_tab_passed(self, env):
        response = env.client.get("/library/playlist", query_string={"url": f" {PLAYLIST_LINK} "})
        html = text(response)

        assert response.status_code == 200
        assert "<h1>Add playlist</h1>" in html
        assert f'value="{PLAYLIST_LINK}"' in html
        assert "/library/playlist/check" in html and "/library/playlist/add" in html

    def test_a_link_goes_into_the_page_as_text_never_as_markup(self, env):
        html = text(env.client.get("/library/playlist", query_string={"url": '"><b>x</b>'}))

        assert "<b>x</b>" not in html
        assert "&#34;&gt;&lt;b&gt;x&lt;/b&gt;" in html

    def test_the_page_shows_the_three_steps_and_takes_its_helpers_from_the_shared_file(self, env):
        html = text(env.client.get("/library/playlist"))
        code = html[html.rindex("<script>", 0, html.index("var URLS")) :]
        code = code[: code.index("</script>")]

        assert "Videos download one at a time" in html
        assert 'under "Attention" on the Processing page' in html
        assert ".html(" not in code and ".innerHTML" not in code
        assert_loads_shared_helpers(html, code)

    def test_a_waiting_video_has_a_section_with_no_box_and_is_not_counted_to_process(self, env):
        html = text(env.client.get("/library/playlist"))

        assert "Already waiting \\u00b7 {n}" in html
        assert "Downloading, queued for processing, or waiting for a lyrics pick." in html
        assert (
            "$.map(waiting, function (video) { return listedRow(video, 'grey'); })" in html
        )  # a grey strip, no box, no tag
        assert "'pl-tip-waiting'" in html  # its note is the heading's (i)
        assert "var m = withStatus('not_processed').length;" in html
        assert "$.map(withStatus('not_processed'), function (video) { return video.song; })" in html

    def test_possible_duplicates_get_a_section_above_new_with_a_note_and_no_pill(self, env):
        html = text(env.client.get("/library/playlist"))

        assert (
            "Possible duplicates \\u00b7 {n}" in html and "New, will download \\u00b7 {n}" in html
        )
        assert html.index("if (state.playlist.groups.length) {") < html.index("if (fresh.length) {")
        assert "fill(T.secSimilar" in html and "fill(T.secNew" in html
        assert "'pl-tip-similar'" in html  # its note is the heading's (i)
        assert '<template id="pl-tip-similar">' in html
        assert "Tick the ones you want." in html and "Untick any" not in html

    def test_possible_duplicates_start_left_out_and_the_rest_start_ticked(self, env):
        html = text(env.client.get("/library/playlist"))

        # The check seeds `left` with the grouped videos and nothing else.
        checked = html[html.index("function check()") :]
        checked = checked.split(".done(function (answer) {")[1].split("}).fail(")[0]
        assert "$.each(groupedIds(), function (id) { state.left[id] = true; });" in checked
        assert checked.count("state.left") == 1
        # Grouped videos leave "New" but keep its status, so the button counts the ticked ones.
        assert "var fresh = ungroupedNew();" in html
        assert "return $.grep(withStatus('new'), function (video) { return !state.left" in html

    def test_every_new_video_shows_the_channel_the_length_and_a_link_that_opens_youtube(self, env):
        html = text(env.client.get("/library/playlist"))

        assert "function videoDetails(video)" in html
        assert "$.grep([video.channel, clock(video.duration)], Boolean)" in html
        assert "'https://www.youtube.com/watch?v=' + video.id" in html
        assert "target: '_blank', rel: 'noopener noreferrer'" in html
        # newRow has no flag: grouped or not, the details are always drawn.
        assert "function newRow(video, strip)" in html and "withDetails" not in html
        assert "el('span', 'sr-title', shown.title), videoDetails(shown)" in html

    def test_the_page_takes_the_v2_look_and_goes_back_to_the_regenerate_pill(self, env):
        html = text(env.client.get("/library/playlist"))
        back = re.findall(r'href="([^"]*#tools-regen)"', html)

        assert "phone-rows.css" in html
        assert len(back) == 2 and "Library tools</a>" in html  # the back link and Cancel
        assert "Processing</a>" not in html
        for gone in ("is-primary", "tag is-rounded", "pl-pills", "pl-card", "pl-row", "pl-more"):
            assert gone not in html
        for pill in ("pillNew", "pillSimilar", "pillUnprocessed", "pillLibrary"):
            assert pill not in html

    def test_each_status_has_its_strip_colour(self, env):
        html = text(env.client.get("/library/playlist"))

        assert "newRow(video, 'grey')" in html  # new
        assert "newRow(videoWithId(id), 'amber')" in html  # possible duplicate
        assert "listedRow(video, 'amber')" in html  # in library, not processed
        assert "listedRow(video, 'grey')" in html  # already waiting
        assert "listedRow(video, 'green')" in html  # already in library
        assert "el('span', 'sr-strip is-green')" in html  # a group's library copy

    def test_the_summary_line_leaves_the_title_off_when_the_playlist_has_none(self, env):
        html = text(env.client.get("/library/playlist"))

        assert "var title = playlist.title ? playlist.title + ' · ' : '';" in html
        assert "$('#pl-summary').text(title + videoCount(playlist.videos.length))" in html

    def test_find_posts_only_the_title_and_drops_an_answer_after_a_new_check(self, env):
        html = text(env.client.get("/library/playlist"))
        code = html[html.index("function searchOfficial(video)") :]
        code = code[: code.index("    // Open closes;")]

        assert "/library/playlist/find" in html and "find: URLS.find" not in html
        assert "data: JSON.stringify({ title: video.title })" in code
        assert code.count("if (seq !== state.seq) return;") == 3  # done, fail, always
        assert "found.uploads.length ? 'open' : 'none'" in code.replace(
            "answer.uploads", "found.uploads"
        )
        assert "errorOf(xhr, T.findFailed)" in code

    def test_use_ticks_the_row_and_swaps_undo_restores_it_and_skip_leaves_it_out(self, env):
        html = text(env.client.get("/library/playlist"))

        use = html[html.index("function useUpload(") : html.index("function undoSwap(")]
        assert "state.swap[video.id] = upload;" in use
        # Use remembers a left-out row before ticking it, so Undo can leave it out again.
        assert use.index("state.usedLeft[video.id] = true;") < use.index(
            "delete state.left[video.id];"
        )
        assert "setPhase(video, 'idle')" in use
        undo = html[html.index("function undoSwap(") : html.index("function skipVideo(")]
        assert "delete state.swap[video.id];" in undo and "setPhase(video, 'open')" in undo
        assert "if (state.usedLeft[video.id]) state.left[video.id] = true;" in undo
        assert "delete state.usedLeft[video.id];" in undo
        assert "state.usedLeft = {};" in html[html.index("function check()") :]
        skip = html[html.index("function skipVideo(") : html.index("function keepMine(")]
        assert "state.left[video.id] = true;" in skip and "setPhase(video, 'idle')" in skip
        # Download sends the swapped upload's id and title, the video's own otherwise.
        assert "return state.swap[video.id] || video;" in html
        assert "var chosen = chosenOf(video);" in html
        assert "var sent = { id: chosen.id, title: chosen.title };" in html

    def test_an_upload_is_marked_this_video_then_in_library_then_in_this_playlist(self, env):
        html = text(env.client.get("/library/playlist"))
        mark = html[html.index("function uploadMark(") : html.index("function folderMark(")]

        assert mark.index("'this'") < mark.index("'library'") < mark.index("'playlist'")
        assert "playlistBrings(upload.id)" in mark
        # In this playlist only when the add brings it in: an unticked video of the playlist
        # doesn't count, and a row already swapped to the upload does.
        brings = html[html.index("function playlistBrings(") : html.index("function uploadMark(")]
        assert "other.status === 'waiting'" in brings
        assert (
            "$.grep(takenNew(), function (video) { return chosenOf(video).id === id; })" in brings
        )
        # Use when unmarked; Skip when the library or the playlist has it and the row is ticked.
        buttons = html[html.index("function uploadButton(") : html.index("function uploadRow(")]
        assert "if (!mark) {" in buttons and "T.use" in buttons
        assert "mark !== 'this' && !state.left[video.id]" in buttons and "T.skipLabel" in buttons
        for string in (
            "Find official uploads",
            "Official uploads",
            "Keep mine",
            "Skip the playlist\\u0027s video",
            "This video",
            "In this playlist",
            "Swapped for an official upload.",
            "No official upload found.",
            "Couldn\\u0027t search YouTube.",
        ):
            assert string in html

    def test_a_swapped_row_has_no_find_button_and_a_nothing_found_row_keeps_it(self, env):
        html = text(env.client.get("/library/playlist"))
        row = html[html.index("function newRow(") : html.index("function listedRow(")]

        assert "if (!state.swap[video.id]) line.append(findButton(video));" in row
        # Only a closed list that holds uploads reopens; none and failed search again.
        tap = html[html.index("function tapFind(") : html.index("function findButton(")]
        assert "found.phase === 'idle' && found.uploads.length" in tap
        assert "else return searchOfficial(video);" in tap
        note = html[html.index("function noteLine(") : html.index("function uploadMark(")]
        assert "'none'" in note and "'failed'" in note and "found.error" in note

    def test_the_button_follows_the_boxes_and_is_disabled_at_zero(self, env):
        html = text(env.client.get("/library/playlist"))

        assert "var k = takenNew().length;" in html
        # Add also waits for the language of every ticked Chinese row.
        assert "prop('disabled', (k + m) === 0 || state.sending || missing > 0)" in html
        assert (
            "return $.grep(takenNew(), function (video) { return video.chinese && !state.language[video.id]; });"
            in html
        )
        assert "Download %(k)s and process %(m)s" not in html  # the slots reach the page as {k}
        assert "Download {k} and process {m}" in html


class TestPlaylistCheckRoute:
    @staticmethod
    def read_as(monkeypatch, playlist):
        monkeypatch.setattr("pikaraoke.lib.library_tools.read_playlist", lambda url: playlist)

    def test_a_guest_cannot_check(self, env, monkeypatch):
        env.admin = False
        self.read_as(monkeypatch, Playlist("x", []))

        response = env.client.post("/library/playlist/check", json={"url": PLAYLIST_LINK})

        assert response.status_code == 403

    def test_it_answers_with_each_videos_status(self, env, monkeypatch):
        env.add_song("Have---bbbbbbbbbbb.mp4", poor_genius_bundle())
        self.read_as(
            monkeypatch,
            Playlist(
                "Hits", [PlaylistVideo("aaaaaaaaaaa", "New"), PlaylistVideo("bbbbbbbbbbb", "Have")]
            ),
        )

        response = env.client.post("/library/playlist/check", json={"url": PLAYLIST_LINK})

        playlist = response.get_json()["playlist"]
        assert playlist["title"] == "Hits"
        assert [(v["id"], v["status"]) for v in playlist["videos"]] == [
            ("aaaaaaaaaaa", "new"),
            ("bbbbbbbbbbb", "in_library"),
        ]

    @pytest.mark.parametrize(
        "body, message",
        [
            ({"url": "https://youtu.be/dQw4w9WgXcQ"}, "Use the search page to add single videos."),
            ({"url": "https://youtu.be/dQw4w9WgXcQ?list=PLabc"}, "Paste the playlist page link"),
            ({"url": "not a link"}, "Paste a YouTube playlist link."),
            ({}, "Paste a YouTube playlist link."),
            ({"url": 5}, "Paste a YouTube playlist link."),
        ],
    )
    def test_a_link_that_is_not_a_playlist_gets_its_message(self, env, body, message):
        response = env.client.post("/library/playlist/check", json=body)

        assert response.status_code == 400
        assert message in response.get_json()["error"]

    def test_a_body_that_is_not_json_gets_the_same_message(self, env):
        response = env.client.post("/library/playlist/check", data="nope")

        assert response.status_code == 400
        assert "Paste a YouTube playlist link." in response.get_json()["error"]

    def test_a_playlist_that_cannot_be_read_says_so(self, env, monkeypatch):
        def fail(url):
            raise ValueError("not json")

        monkeypatch.setattr("pikaraoke.lib.library_tools.read_playlist", fail)

        response = env.client.post("/library/playlist/check", json={"url": PLAYLIST_LINK})

        assert response.status_code == 400
        assert response.get_json()["error"] == "Couldn't read that playlist."


class TestPlaylistFindRoute:
    @staticmethod
    def search_as(monkeypatch, rows=()):
        asked = []

        def search(query, count):
            asked.append(query)
            if isinstance(rows, Exception):
                raise rows
            return list(rows)

        monkeypatch.setattr("pikaraoke.lib.library_tools.get_search_results", search)
        return asked

    def test_a_guest_cannot_find_and_nothing_is_searched(self, env, monkeypatch):
        env.admin = False
        asked = self.search_as(monkeypatch)

        response = env.client.post("/library/playlist/find", json={"title": "A - B"})

        assert response.status_code == 403
        assert asked == []

    def test_it_answers_with_the_uploads(self, env, monkeypatch):
        asked = self.search_as(monkeypatch)

        response = env.client.post("/library/playlist/find", json={"title": "A - B (Lyrics)"})

        assert response.status_code == 200
        assert response.get_json() == {"success": True, "uploads": []}
        assert asked == ["A B"]

    def test_a_failed_search_is_a_400_with_its_message(self, env, monkeypatch):
        self.search_as(monkeypatch, subprocess.CalledProcessError(1, "yt-dlp"))

        response = env.client.post("/library/playlist/find", json={"title": "A - B"})

        assert response.status_code == 400
        assert response.get_json()["error"] == "Couldn't search YouTube."

    def test_a_body_that_is_not_json_gets_the_no_title_message(self, env, monkeypatch):
        asked = self.search_as(monkeypatch)

        response = env.client.post("/library/playlist/find", data="nope")

        assert response.status_code == 400
        assert response.get_json()["error"] == "Not a playlist video."
        assert asked == []


class TestPlaylistAddRoute:
    def flashes(self, env) -> list:
        with env.client.session_transaction() as session:
            return session.get("_flashes", [])

    def add(self, env, **body):
        return env.client.post("/library/playlist/add", json=body)

    def test_a_guest_cannot_add(self, env):
        env.admin = False

        response = self.add(env, videos=[{"id": "aaaaaaaaaaa", "title": "x"}], unprocessed=[])

        assert response.status_code == 403
        env.downloads.queue_download.assert_not_called()

    def test_the_chosen_videos_are_queued_and_a_note_is_left_for_the_processing_page(self, env):
        response = self.add(
            env,
            videos=[{"id": "aaaaaaaaaaa", "title": "One"}, {"id": "bbbbbbbbbbb", "title": "Two"}],
            unprocessed=[],
        )

        assert response.get_json() == {
            "success": True,
            "downloads": 2,
            "processing": 0,
            "listed": 0,
        }
        assert env.downloads.queue_download.call_count == 2
        [(category, message)] = self.flashes(env)
        assert (category, message) == ("is-success", "Added 2 videos to the download queue.")

    def test_the_note_counts_the_songs_sent_to_processing_too(self, env, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "pikaraoke.lib.genius.get_temp_directory", lambda *a: str(tmp_path / "tmp")
        )
        monkeypatch.setattr("pikaraoke.lib.library_regen.probe_duration", lambda path: 60.0)
        song = env.add_song("Old---ddddddddddd.mp4")  # downloaded earlier, never processed
        subtitles = env.folder / "subtitles"
        subtitles.mkdir()
        (subtitles / "Old---ddddddddddd.srt").write_text(
            "1\n00:00:01,000 --> 00:00:04,000\n" + " ".join(["la"] * 60) + "\n", encoding="utf-8"
        )

        response = self.add(env, videos=[{"id": "ccccccccccc", "title": "One"}], unprocessed=[song])

        assert response.get_json() == {
            "success": True,
            "downloads": 1,
            "processing": 1,
            "listed": 0,
        }
        env.processing.enqueue.assert_called_once_with(song)
        [(_category, message)] = self.flashes(env)
        assert message == "Added 1 video to the download queue. 1 song sent to processing."

    @pytest.mark.parametrize(
        "counts, message",
        [
            ((0, 0, 1), "1 song needs a lyrics pick."),
            ((0, 0, 3), "3 songs need a lyrics pick."),
            ((2, 0, 1), "Added 2 videos to the download queue. 1 song needs a lyrics pick."),
            ((0, 1, 2), "1 song sent to processing. 2 songs need a lyrics pick."),
            (
                (1, 2, 3),
                "Added 1 video to the download queue. 2 songs sent to processing. "
                "3 songs need a lyrics pick.",
            ),
        ],
    )
    def test_the_note_says_what_each_kind_of_song_did(self, env, monkeypatch, counts, message):
        downloads, processing, listed = counts
        answer = {"downloads": downloads, "processing": processing, "listed": listed}
        monkeypatch.setattr(env.k.library_tools, "add_playlist", lambda videos, unprocessed: answer)

        response = self.add(env, videos=[], unprocessed=[])

        assert response.get_json() == {"success": True, **answer}
        assert self.flashes(env) == [("is-success", message)]

    def test_a_song_whose_check_fails_does_not_fail_the_request(self, env, monkeypatch):
        def fail(job):
            raise RuntimeError("boom")

        monkeypatch.setattr("pikaraoke.lib.library_tools.gate_on_disk_caption", fail)
        song = env.add_song("Old---ddddddddddd.mp4")

        response = self.add(env, videos=[{"id": "ccccccccccc", "title": "One"}], unprocessed=[song])

        assert response.status_code == 200
        assert response.get_json() == {
            "success": True,
            "downloads": 1,
            "processing": 1,
            "listed": 0,
        }
        env.processing.enqueue.assert_called_once_with(song)

    def test_a_selection_with_nothing_to_take_says_so(self, env):
        response = self.add(env, videos=[{"id": "short", "title": "x"}], unprocessed=[])

        assert response.get_json()["downloads"] == 0
        [(category, message)] = self.flashes(env)
        assert category == "is-warning" and message.startswith("Nothing to add")

    @pytest.mark.parametrize("body", [{}, {"videos": []}, {"videos": "a", "unprocessed": []}])
    def test_a_request_that_is_not_two_lists_is_refused(self, env, body):
        response = self.add(env, **body)

        assert response.status_code == 400
        assert not self.flashes(env)

    def test_a_body_that_is_not_json_is_refused(self, env):
        response = env.client.post("/library/playlist/add", data="nope")

        assert response.status_code == 400


ROW = {
    "id": 3,
    "text": "力歇",
    "count": 1,
    "script": "traditional",
    "artist": "",
    "title": "獻世",
    "duration": None,
}


class TestLrclibLyricsRoute:
    @pytest.fixture
    def searched(self, monkeypatch):
        calls = []

        def fake_rows(query, title, video_s):
            calls.append((query, title, video_s))
            return [ROW.copy()]

        monkeypatch.setattr(song_info, "search_lyric_rows", fake_rows)
        return calls

    def get(self, env, **params):
        return env.client.get("/song_info/lrclib_lyrics", query_string=params)

    def test_a_guest_is_answered(self, env, searched):
        env.admin = False

        assert self.get(env, q="a b").get_json()["rows"][0]["id"] == 3

    def test_an_empty_search_is_rejected(self, env, searched):
        assert self.get(env, q="  ").status_code == 400
        assert searched == []

    def test_passes_the_query_title_and_video_length_through(self, env, searched):
        response = self.get(env, q=" 陳小春 獻世 ", title="獻世", duration="257.5")

        assert response.get_json()["rows"][0]["id"] == 3
        assert searched == [("陳小春 獻世", "獻世", 257.5)]

    def test_a_library_songs_length_orders_the_rows_when_no_length_is_sent(
        self, env, searched, monkeypatch
    ):
        song = env.add_song("A---aaaaaaaaaaa.mp4")
        monkeypatch.setattr(env.k.library_tools, "video_duration", lambda path: 241.0)

        self.get(env, q="a b", song=song)

        assert searched == [("a b", "", 241.0)]

    def test_each_row_is_labelled_artist_title_length_script_and_count(self, env, monkeypatch):
        row = {
            "id": 3,
            "text": "力歇",
            "count": 4,
            "script": "traditional",
            "artist": "陳小春",
            "title": "獻世",
            "duration": 257.4,
        }
        monkeypatch.setattr(song_info, "search_lyric_rows", lambda *args: [row])

        [served] = self.get(env, q="a b").get_json()["rows"]

        assert served["label"] == "陳小春 – 獻世 · 4:17 · Traditional · ×4"

    def test_a_row_with_no_length_or_artist_leaves_them_out_of_its_label(self, env, monkeypatch):
        row = {
            "id": 3,
            "text": "x",
            "count": 1,
            "script": "simplified",
            "artist": "",
            "title": "獻世",
            "duration": None,
        }
        monkeypatch.setattr(song_info, "search_lyric_rows", lambda *args: [row])

        [served] = self.get(env, q="a b").get_json()["rows"]

        assert served["label"] == "獻世 · Simplified · ×1"

    def test_a_video_title_alone_gives_the_search_and_its_title_retry(self, env, searched):
        self.get(env, video_title="陳小春 - 獻世 (Karaoke)", duration="266")

        assert searched == [("獻世 陳小春", "獻世", 266.0)]

    @staticmethod
    def _by_text(monkeypatch, answers):
        """LRCLIB stand-in: a row titled for the searched text if it is in ``answers``, else none."""
        asked = []

        def fake_rows(query, title, video_s):
            asked.append((query, title))
            return [{**ROW, "title": query}] if query in answers else []

        monkeypatch.setattr(song_info, "search_lyric_rows", fake_rows)
        return asked

    def test_a_title_no_parser_reads_is_searched_by_its_han_runs(self, env, monkeypatch):
        asked = self._by_text(monkeypatch, {"無間道"})

        rows = self.get(env, video_title="無間道  (粵)－劉德華 / 梁朝偉").get_json()["rows"]

        assert [row["id"] for row in rows] == [3]
        assert asked[-1] == ("無間道", "")
        assert ("劉德華", "") not in asked  # stopped at the first run with rows

    def test_a_run_that_is_the_artist_gives_no_rows_and_the_next_run_is_tried(
        self, env, monkeypatch
    ):
        asked = []

        def fake_rows(query, title, video_s):
            asked.append(query)
            if query not in ("劉德華", "無間道"):
                return []
            return [{**ROW, "title": "另一首歌" if query == "劉德華" else query}]

        monkeypatch.setattr(song_info, "search_lyric_rows", fake_rows)

        rows = self.get(env, video_title="劉德華－無間道  (粵)  / 梁朝偉").get_json()["rows"]

        assert [row["title"] for row in rows] == ["無間道"]
        assert asked[-2:] == ["劉德華", "無間道"]

    def test_the_runs_add_at_most_three_calls(self, env, monkeypatch):
        asked = self._by_text(monkeypatch, set())

        rows = self.get(env, video_title="甲甲 乙乙 丙丙 丁丁 戊戊").get_json()["rows"]

        assert rows == []
        assert [query for query, title in asked if title == ""] == ["甲甲", "乙乙", "丙丙"]

    def test_a_run_that_is_what_was_already_asked_is_not_asked_again(self, env, monkeypatch):
        asked = self._by_text(monkeypatch, set())

        self.get(env, video_title="無間道")

        assert asked == [("無間道", "無間道")]

    def test_a_typed_search_does_not_try_the_runs(self, env, monkeypatch):
        asked = self._by_text(monkeypatch, set())

        self.get(env, q="無間道 劉德華", video_title="無間道 劉德華 梁朝偉")

        assert asked == [("無間道 劉德華", "")]

    def test_a_search_with_neither_text_nor_video_title_is_rejected(self, env, searched):
        assert self.get(env, duration="266").status_code == 400
        assert searched == []

    @pytest.mark.parametrize("duration", ["soon", "nan", "inf", "-inf", "0", "-5"])
    def test_a_missing_or_bad_length_is_no_length(self, env, searched, duration):
        self.get(env, q="a b", duration=duration)

        assert searched == [("a b", "", None)]

    def test_a_row_with_no_script_leaves_it_out_of_its_label(self, env, monkeypatch):
        row = {**ROW, "script": None, "artist": "A", "title": "T"}
        monkeypatch.setattr(song_info, "search_lyric_rows", lambda *args: [row])

        [served] = self.get(env, q="a b").get_json()["rows"]

        assert served["label"] == "A – T · ×1"

    def test_an_outage_answers_the_cant_be_reached_message(self, env, monkeypatch):
        def down(*args):
            raise lrclib.LrclibUnavailable("down")

        monkeypatch.setattr(song_info, "search_lyric_rows", down)

        response = self.get(env, q="a b")

        assert response.status_code == 502
        assert "LRCLIB can't be reached" in response.get_json()["error"]
