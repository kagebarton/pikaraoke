"""Song Info: a song's lyric picks, alignment and history, plus regenerate and repair (admin only)."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import flask_babel
from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_smorest import Blueprint

from pikaraoke.lib import lrc_auto_pick, lrc_auto_timing
from pikaraoke.lib.chinese_text import han_runs, title_triggers
from pikaraoke.lib.current_app import get_karaoke_instance, get_site_name, is_admin
from pikaraoke.lib.genius import GeniusUnavailable
from pikaraoke.lib.genius_query import title_in_video
from pikaraoke.lib.library_regen import (
    SHEETS,
    RegenError,
    file_title,
    is_edited_kind,
    repair_source,
)
from pikaraoke.lib.library_restore import RestoreError, restore_version
from pikaraoke.lib.library_status import HistoryEntry, SongStatus, length_gap_s
from pikaraoke.lib.library_tools import (
    REPAIR_SOURCES,
    LrcTimingCheck,
    LrcTimingRefused,
    MovieSliceCheck,
    MovieSliceRefused,
    custom_sheet_lines,
    is_whole_number,
    lrclib_lyrics_start,
    pick_text,
)
from pikaraoke.lib.lrclib import (
    LrclibUnavailable,
    read_song_lrc,
    record_meta,
    search_lyric_rows,
    without_id_tags,
)
from pikaraoke.lib.lyric_origins import (
    CUSTOM_ORIGIN,
    LRC_AUTO_ORIGIN,
    LRC_ORIGIN,
    LRC_ORIGINS,
    MOVIE_ORIGIN,
)
from pikaraoke.lib.metadata_parser import extract_video_id
from pikaraoke.lib.source_names import custom_lyrics_name, origin_names, qualified_name
from pikaraoke.lib.srt_slice_fit import (
    DISAGREE,
    FITS,
    MAX_CUES,
    MIN_FLAGGED_RUN,
    MIN_UNHEARD_RUN,
    NO_REFERENCE,
    NOT_SRT,
    REFUSED,
    TOO_LONG,
    SliceFit,
    flagged_runs,
    unheard_runs,
)
from pikaraoke.lib.word_edit import EDIT_LINE_MAX_CHARS, WordsCleaned, WordSheet
from pikaraoke.routes.files import (
    busy_text,
    library_song,
    song_change_refusal,
    song_held_for_change,
)

logger = logging.getLogger(__name__)

_ = flask_babel.gettext
ngettext = flask_babel.ngettext

song_info_bp = Blueprint("song_info", __name__)

# Segment colours of the Alignment tab's bar (board SongInfoBAlign).
_ALIGNER_COLOR = "#2f7fc1"
_TRANSCRIPTION_COLOR = "#6cb8ec"
_CAPTIONS_COLOR = "#c4e4fa"
_LRCLIB_COLOR = "#1abc9c"
_GUESSED_COLOR = "#f1b70e"

# An LRCLIB match this much longer or shorter than the video is worth naming.
_LENGTH_GAP_NOTED_S = 5
_CHUNK_SEARCHES = 3  # LRCLIB calls a video title's Han runs may add to the first two


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    sub: str
    warn: bool = False


@dataclass(frozen=True)
class Segment:
    label: str
    count: int
    percent: float
    color: str


@dataclass(frozen=True)
class Alignment:
    timed: int
    line_count: int
    guessed: int
    segments: list[Segment]
    fit: str | None  # "The match is m:ss; this video is m:ss (N s longer)."
    fit_status: str | None
    fit_warn: bool
    route: str | None
    cue: bool  # a cue-align song: its guessed lines are spaced from their captions
    chinese: bool  # a Chinese-timed song: its guessed lines are ones the model was unsure of
    words_note: str | None  # words shown without measured timing, or missing from the screen
    words_warn: bool


@dataclass(frozen=True)
class Version:
    date: str
    current: bool
    genius: str
    genius_changed: bool
    lrclib: str | None
    lrclib_changed: bool
    timed: str
    timed_change: str | None
    schema: str
    folder: str | None


def posted_song(k) -> str | None:
    """The library song the request's JSON body names as ``song``, else None."""
    body = request.get_json(silent=True)
    return library_song(k, body.get("song") if isinstance(body, dict) else None)


def _error(message: str, status: int):
    return jsonify({"success": False, "error": message}), status


def _int_arg(name: str) -> int | None:
    """The query argument ``name`` as an integer, else None."""
    try:
        return int(request.args[name])
    except (KeyError, ValueError):
        return None


def _mmss(seconds: float) -> str:
    whole = round(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def _length_gap_s(status: SongStatus) -> int | None:
    """How many seconds longer the bundle's LRCLIB match is than the video (negative: shorter)."""
    return length_gap_s((status.lrclib or {}).get("duration"), status.media_duration_s)


def _gap_text(gap_s: int) -> str:
    if gap_s >= 0:
        return _("%(n)d s longer") % {"n": gap_s}
    return _("%(n)d s shorter") % {"n": -gap_s}


def _length_line(match_s: float, video_s: float, gap_s: int) -> str:
    """The length comparison, "The match is m:ss; this video is m:ss (N s longer)."; no gap at 0."""
    args = {"match": _mmss(match_s), "video": _mmss(video_s), "gap": _gap_text(gap_s)}
    if gap_s == 0:
        return _("The match is %(match)s; this video is %(video)s.") % args
    return _("The match is %(match)s; this video is %(video)s (%(gap)s).") % args


def _candidate_fit(candidate: dict) -> tuple[str, bool | None]:
    """An LRCLIB candidate's length line on the repair page, and whether it is near the video's.

    Near is None when the gap is unknown.
    """
    parts = []
    if isinstance(candidate.get("duration"), (int, float)):
        parts.append(_mmss(candidate["duration"]))
    gap = candidate["duration_diff_s"]
    near = None if gap is None else abs(gap) < _LENGTH_GAP_NOTED_S
    if near is not None:
        parts.append(_("within a few s") if near else _gap_text(gap))
    return " · ".join(parts), near


def _rejected_texts(reason: str | None) -> tuple[str, str]:
    """(short text for the tile, line for the Alignment tab) for a match the fill didn't use."""
    if reason in ("arm_a_bail", "slope_bail", "slope_dev"):
        return (
            _("lines didn't line up"),
            _(
                "Not used: its line times didn't line up with this video. "
                "Usually a different recording."
            ),
        )
    if reason == "no_mapping":
        return _("lyrics didn't match"), _("Not used: its lines didn't match these lyrics.")
    if reason == "negative_start":
        return _("starts too early"), _("Not used: its timing starts before this video does.")
    return _("not checked"), _("Not checked on the last run.")


def _source(status: SongStatus) -> tuple[str | None, bool]:
    """The lyric source's origin and whether its words were edited, as the next Regenerate
    will use them: a sheet on disk wins over the bundle, which is the last run's record."""
    if status.sheet_kind is not None:
        return SHEETS[status.sheet_kind].origin, is_edited_kind(status.sheet_kind)
    return status.origin, status.edited


def _source_name(status: SongStatus) -> str:
    origin, edited = _source(status)
    name = _origin_name(status, origin)
    if origin == CUSTOM_ORIGIN:
        name = custom_lyrics_name(status.lyrics_lrclib)
        edited = edited or bool((status.lyrics_lrclib or {}).get("edited"))
    return qualified_name(name, origin=origin, edited=edited)


def _sheet_source_name(sheet: WordSheet) -> str:
    """The source of the cue sheet an Edit words page shows, which a bundle may not agree with."""
    origin = SHEETS[sheet.kind].origin
    return qualified_name(origin_names().get(origin, "—"), origin=origin, edited=sheet.edited)


def _origin_name(status: SongStatus, origin: str | None) -> str:
    name = origin_names().get(origin)
    if name:
        return name
    if status.category == "no_lyrics":
        return _("No lyrics")
    if status.category == "not_processed":
        return _("Not processed")
    return "—"


def _lyrics_tile(status: SongStatus) -> Tile:
    if status.schema_version is None:
        sub = ""
    elif status.older_code:
        sub = _("behind (v%(v)d)") % {"v": status.schema_version}
    else:
        sub = _("up to date")
    return Tile(_("Lyrics"), _source_name(status), sub)


def _timed_text(
    method: str | None, line_count: int | None, guessed: int | None, words: int
) -> tuple[str, str]:
    """The Timed percentage and its note, for the tile and for a History version alike."""
    if not line_count or guessed is None:
        return "—", ""
    sub = (_("%(n)d unsure") if method == "ctc" else _("%(n)d guessed")) % {"n": guessed}
    if words:
        sub += " · " + ngettext("%(num)d word", "%(num)d words", words)
    return f"{round(100 * (line_count - guessed) / line_count)}%", sub


def _timed_tile(status: SongStatus) -> Tile:
    words = (status.words_missing or 0) + (status.words_guessed or 0)
    value, sub = _timed_text(status.method, status.line_count, status.guessed, words)
    return Tile(_("Timed"), value, sub, warn=status.poor or bool(status.words_missing))


def _timed_change(entry: HistoryEntry, older: HistoryEntry | None) -> str | None:
    """How a version's guessed lines and words differ from the next older one's; None when
    there is no older version, or nothing differs."""
    if older is None or entry.guessed is None or older.guessed is None:
        return None
    noun = _("unsure") if entry.method == "ctc" else _("guessed")
    parts = []
    if entry.guessed != older.guessed:
        parts.append(f"{entry.guessed - older.guessed:+d} {noun}")
    if entry.words != older.words:
        delta = entry.words - older.words
        sign = "+" if delta > 0 else "−"
        parts.append(sign + ngettext("%(num)d word", "%(num)d words", abs(delta)))
    return ", ".join(parts) or None


def _lrclib_tile(status: SongStatus) -> Tile:
    label = "LRCLIB"
    if status.method == "ctc":  # an LRC sheet's line times are ignored too
        return Tile(label, "—", _("not used for Chinese songs"))
    if status.origin in LRC_ORIGINS:
        return Tile(label, _("Timing"), _("times this song"))
    if status.lrclib_state == "n/a":
        return Tile(label, "—", _("Genius or custom lyrics only"))
    state = status.lrclib_state
    if state == "used":
        n = status.lrclib_filled
        return Tile(label, _("Used"), ngettext("fills %(num)d line", "fills %(num)d lines", n))
    if state == "skipped":
        return Tile(label, _("Skipped"), _("skipped by you"))
    if state == "unreadable":
        return Tile(label, _("Unreadable"), _("the .lrc file can't be read"), warn=True)
    if state == "rejected":
        gap = _length_gap_s(status)
        if gap is not None and abs(gap) >= _LENGTH_GAP_NOTED_S:
            sub = _gap_text(gap)
        else:
            sub = _rejected_texts(status.lrclib_reason)[0]
        return Tile(label, _("Not used"), sub, warn=status.poor)
    return Tile(label, _("None"), _("no match found"), warn=status.poor)


def _tiles(status: SongStatus) -> list[Tile]:
    return [_lyrics_tile(status), _timed_tile(status), _lrclib_tile(status)]


def _lrclib_pick(status: SongStatus) -> str:
    if status.lrclib_state == "skipped":
        return _("Skipped")
    if status.lrclib_state == "unreadable":
        return _("Unreadable .lrc")
    match = status.lrclib
    if match is None:
        return _("None")
    parts = [match.get("trackName"), match.get("artistName")]
    text = " · ".join(p for p in parts if p)
    if match.get("duration") is not None:
        text += f" · {_mmss(match['duration'])}"
    return text


def _download_check_note(status: SongStatus) -> str | None:
    """The line under a song's LRCLIB pick when the download checked LRCLIB and timed the song
    another way: that no record passed, or that the check could not run. A match the joint fill
    used is named first, so the note reads as the check's finding, not a verdict on that match."""
    outcome = (status.lrclib_auto or {}).get("outcome")
    if outcome in (lrc_auto_timing.NO_PICK, lrc_auto_timing.NO_RECORDS):
        note = _("Checked at download: no LRCLIB record passed the timing check.")
    elif outcome in (lrc_auto_timing.SEARCH_FAILED, lrc_auto_timing.ERROR):
        note = _(
            "LRCLIB could not be checked at download. "
            "Repair lyrics can time this song from LRCLIB by hand."
        )
    else:
        return None
    if status.lrclib_state == "used":
        return _("The joint fill used this match.") + " " + note
    return note


def _alignment(status: SongStatus) -> Alignment | None:
    """The Alignment tab: who timed each line, and how the LRCLIB match fared."""
    if not status.line_count or status.lines_timed is None:
        return None
    total = status.line_count

    def segment(label: str, count: int, color: str) -> Segment:
        return Segment(label, count, 100 * count / total, color)

    if status.method == "joint" and status.timed_by:
        by = status.timed_by
        counted = [
            (_("Lyric aligner"), by["aligner"], _ALIGNER_COLOR),
            (_("Transcription"), by["transcription"], _TRANSCRIPTION_COLOR),
            (_("YouTube captions"), by["captions"], _CAPTIONS_COLOR),
            (_("LRCLIB fill"), status.lrclib_filled, _LRCLIB_COLOR),
        ]
    elif status.cue_lines:
        cue = status.cue_lines
        counted = [
            (_("Aligned"), cue["aligned"], _ALIGNER_COLOR),
            (_("Re-aligned"), cue["realigned"], _TRANSCRIPTION_COLOR),
            (_("Added lines"), cue["added"], _CAPTIONS_COLOR),
        ]
    else:
        counted = [(_("Timed"), total - status.guessed, _ALIGNER_COLOR)]
    if status.cue_lines:
        guessed_label = _("Spaced from caption")
    else:
        guessed_label = _("Unsure") if status.method == "ctc" else _("Guessed")
    counted.append((guessed_label, status.guessed, _GUESSED_COLOR))
    segments = [segment(*row) for row in counted if row[1] > 0]

    fit = fit_status = None
    fit_warn = False
    if status.lrclib_state != "n/a":
        fit, fit_status, fit_warn = _lrclib_fit(status)

    words_note, words_warn = _words_note(status)
    return Alignment(
        timed=total - status.guessed,
        line_count=total,
        guessed=status.guessed,
        segments=segments,
        fit=fit,
        fit_status=fit_status,
        fit_warn=fit_warn,
        route=_route_text(status),
        cue=status.cue_lines is not None,
        chinese=status.method == "ctc",
        words_note=words_note,
        words_warn=words_warn,
    )


def _words_note(status: SongStatus) -> tuple[str | None, bool]:
    """(the line under the bar about words shown without measured timing, whether to flag it)."""
    if status.words_missing:
        count = _word_count(status.words_missing, status.words_missing_lines)
        return (
            _("Missing from the screen: %(count)s. Regenerate to show them.") % {"count": count},
            True,
        )
    if status.words_guessed:
        count = _word_count(status.words_guessed, status.words_guessed_lines)
        return _("Guessed timing: %(count)s.") % {"count": count}, False
    if status.unshown_lines:
        return (
            ngettext(
                "%(num)d line is not shown: it has no Chinese character or English word to time.",
                "%(num)d lines are not shown: they have no Chinese character or English word "
                "to time.",
                status.unshown_lines,
            ),
            True,
        )
    if status.long_sweeps:
        return (
            ngettext(
                "%(num)d character is held for over 5 seconds inside its line. "
                "Check the lyrics for a missing line.",
                "%(num)d characters are held for over 5 seconds inside their lines. "
                "Check the lyrics for a missing line.",
                status.long_sweeps,
            ),
            True,
        )
    return None, False


def _word_count(words: int, lines: int) -> str:
    """The count as prose: 4 words in 2 lines."""
    return _("%(words)s in %(lines)s") % {
        "words": ngettext("%(num)d word", "%(num)d words", words),
        "lines": ngettext("%(num)d line", "%(num)d lines", lines),
    }


def _lrclib_fit(status: SongStatus) -> tuple[str | None, str, bool]:
    """(the length comparison, the one status line, whether to flag it)."""
    fit = None
    gap = _length_gap_s(status) if status.lrclib_state in ("used", "rejected") else None
    if gap is not None:
        fit = _length_line(status.lrclib["duration"], status.media_duration_s, gap)

    state = status.lrclib_state
    if state == "used":
        n = status.lrclib_filled
        line = ngettext("Used: it filled %(num)d line.", "Used: it filled %(num)d lines.", n)
        return fit, line, False
    if state == "skipped":
        return fit, _("Skipped: you chose no match."), False
    if state == "rejected":
        return fit, _rejected_texts(status.lrclib_reason)[1], True
    return fit, _("No LRCLIB match was found."), True


def _cue_route_text(status: SongStatus) -> str:
    if status.origin == MOVIE_ORIGIN:
        return _("Lyrics from the movie's subtitles, timed against the subtitles' own line times.")
    if status.origin == LRC_ORIGIN:
        return _("Lyrics from an LRCLIB match, timed against its own line times.")
    if status.origin == LRC_AUTO_ORIGIN:
        return _(
            "Lyrics from an LRCLIB match picked at download, timed against its own line times."
        )
    return _("Lyrics from the YouTube caption, timed against the caption's own line times.")


def _route_text(status: SongStatus) -> str | None:
    if status.method == "cue_align":
        text = _cue_route_text(status)
        return f"{text} " + _("The words were edited here.") if status.edited else text
    if status.method == "joint":
        if status.origin == CUSTOM_ORIGIN:
            if status.ytasr_used:
                return _(
                    "Custom lyrics, timed by combining the lyric aligner, a transcription "
                    "and YouTube's auto-captions."
                )
            return _("Custom lyrics, timed by combining the lyric aligner and a transcription.")
        if status.ytasr_used:
            return _(
                "Genius lyrics, timed by combining the lyric aligner, a transcription "
                "and YouTube's auto-captions."
            )
        return _("Genius lyrics, timed by combining the lyric aligner and a transcription.")
    if status.method == "ctc":
        return _("Lyrics timed character by character against the vocals.")
    return None


def version_date(captured_at: str) -> str:
    try:
        when = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError:
        return captured_at
    return f"{when.day} {when:%b %Y}"


def _lrclib_label(match: dict | None) -> str:
    if match is None:
        return _("no LRCLIB")
    if match.get("duration") is None:
        return "LRCLIB"
    return _("LRCLIB %(length)s") % {"length": _mmss(match["duration"])}


def _pick(entry: HistoryEntry) -> tuple:
    """What a version's lyric pick is: its source, and the Genius song or the sheet's words."""
    if entry.origin in {sheet.origin for sheet in SHEETS.values()}:
        return (entry.origin, entry.edited, entry.lines, entry.lyrics_lrclib)
    return (entry.origin, (entry.genius or {}).get("id"))


def _versions(history: list[HistoryEntry]) -> list[Version]:
    """The History tab's rows; each notes what its picks changed from the next older version."""
    versions = []
    for i, entry in enumerate(history):
        older = history[i + 1] if i + 1 < len(history) else None
        lrclib_id = (entry.lrclib or {}).get("id")
        # The origin names a version before its Genius identity: an automatic pick's bundle
        # keeps that identity, and so can any other origin's.
        if entry.origin in LRC_ORIGINS:
            genius_text, lrclib_text = _("LRCLIB timing"), None
        elif entry.origin == CUSTOM_ORIGIN:
            genius_text = custom_lyrics_name(entry.lyrics_lrclib)
            lrclib_text = _lrclib_label(entry.lrclib)
        elif entry.origin == MOVIE_ORIGIN:
            genius_text, lrclib_text = _("Movie subtitles"), None
        elif entry.genius:
            genius_text = _("Genius · %(artist)s") % {"artist": entry.genius.get("artist", "")}
            lrclib_text = _lrclib_label(entry.lrclib)
        else:
            genius_text, lrclib_text = _("YouTube captions"), None
        edited = entry.edited or (
            entry.origin == CUSTOM_ORIGIN and bool((entry.lyrics_lrclib or {}).get("edited"))
        )
        genius_text = qualified_name(genius_text, origin=entry.origin, edited=edited)
        older_lrclib = (older.lrclib or {}).get("id") if older else lrclib_id
        lrclib_changed = lrclib_text is not None and lrclib_id != older_lrclib
        if lrclib_changed and lrclib_id is not None:
            lrclib_text += " " + (_("added") if older_lrclib is None else _("changed"))
        versions.append(
            Version(
                date=version_date(entry.captured_at),
                current=entry.backup is None,
                genius=genius_text,
                genius_changed=older is not None and _pick(entry) != _pick(older),
                lrclib=lrclib_text,
                lrclib_changed=lrclib_changed,
                timed=" · ".join(
                    filter(
                        None,
                        _timed_text(entry.method, entry.line_count, entry.guessed, entry.words),
                    )
                ),
                timed_change=_timed_change(entry, older),
                schema=f"v{entry.schema_version}" if entry.schema_version is not None else "—",
                folder=entry.backup,
            )
        )
    return versions


@song_info_bp.route("/song_info")
def song_info():
    """Song Info page: the picks, the alignment and the history behind a song's lyrics."""
    k = get_karaoke_instance()
    if not is_admin():
        flash(_("You don't have permission to view song info"), "is-danger")
        return redirect(url_for("files.browse"))
    requested = request.args.get("song", "")
    song = library_song(k, requested)
    if song is None:
        # Back to a deleted song's page, or a link to no library song: Browse says so.
        flash(_("Song file not found: %s") % requested, "is-danger")
        return redirect(url_for("files.browse"))

    tools = k.library_tools
    status = tools.status(song)
    video = tools.is_video(song)
    language = k.song_manager.get_language(song)
    can_regenerate = video and tools.can_regenerate(song)
    history = _versions(tools.history(song)) if video else []
    genius_row = _source(status)[0] == "genius"
    # Built from the path's bytes, as Processing's links are; library_song reads them back.
    raw = song.encode("utf-8", "surrogateescape")
    return render_template(
        "song_info.html",
        site_title=get_site_name(),
        title=_("Song Info"),
        song=song,
        name=k.song_manager.filename_from_path(song),
        status=status,
        name_keeps_id=extract_video_id(song) is not None,
        duration=_mmss(status.media_duration_s) if status.media_duration_s else None,
        video=video,
        tiles=_tiles(status),
        restored_date=version_date(status.restored) if status.restored else None,
        source=_("Genius lyrics") if genius_row else _source_name(status),
        genius_row=genius_row,
        lrclib_pick=_lrclib_pick(status),
        lrclib_check=_download_check_note(status),
        lrclib_row=status.lrclib_state != "n/a" or status.origin in LRC_ORIGINS,
        alignment=_alignment(status),
        history=history,
        has_backups=any(not v.current for v in history),
        can_regenerate=can_regenerate,
        regen_language=bool(
            can_regenerate
            and (language or status.chinese_lyrics)
            and tools.can_retime_language(song)
        ),
        can_edit_words=video and tools.can_edit_words(song),
        busy=video and tools.is_busy(song),
        language=language,
        rename_refusal=song_change_refusal(k, song),
        delete_refusal=song_change_refusal(k, song, deleting=True),
        busy_refusal=busy_text(),
        raw_name=k.song_manager.filename_from_path(song, tidy=False),
        rename_url=url_for("batch_song_renamer.rename_song"),
        delete_url=url_for("files.delete_file", song=raw, referrer=url_for("files.browse")),
    )


@song_info_bp.route("/song_info/regenerate", methods=["POST"])
def regenerate():
    """Queue a regeneration that reuses the song's recorded lyric pick."""
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return _error(_("Not a song in the library"), 400)
    try:
        k.library_tools.regenerate(song)
    except RegenError as e:
        return _error(str(e), 400)
    return jsonify({"success": True})


@song_info_bp.route("/song_info/restore", methods=["POST"])
def restore():
    """Put a History version back (``backup``: its regen_backups folder) and pin the song."""
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    body = request.get_json(silent=True)
    backup = body.get("backup") if isinstance(body, dict) else None
    if song is None or not isinstance(backup, str):
        return _error(_("Not a song in the library"), 400)
    with song_held_for_change(k, song, restoring=True) as refusal:
        if refusal:
            return _error(refusal, 409)
        try:
            restore_version(Path(song).parent, Path(song).stem, backup)
        except RestoreError as e:
            return _error(str(e), 400)
        k.library_tools.song_restored(song)
    return jsonify({"success": True})


@song_info_bp.route("/song_info/language", methods=["POST"])
def language():
    """Set a Chinese song's language and retime it, or list it for a lyrics pick."""
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return _error(_("Not a song in the library"), 400)
    body = request.get_json(silent=True)
    try:
        queued = k.library_tools.set_language(song, body.get("language"))
    except RegenError as e:
        return _error(str(e), 400)
    return jsonify({"success": True, "queued": queued})


def _current_source(status: SongStatus) -> str | None:
    """Which repair source the song's next regenerate uses, for the page's "current" tag."""
    if status.sheet_kind == "custom" and status.lyrics_lrclib:
        return "lrclib_lyrics"  # the Chinese view's own card for custom lyrics from LRCLIB
    if status.sheet_kind is not None:
        return repair_source(status.sheet_kind)
    if status.origin == "srt":
        return "caption"
    return "genius" if status.origin == "genius" else None


def _current_label(status: SongStatus) -> str:
    """The "current" tag's words, qualified as the sheet the next regenerate reads."""
    kind = status.sheet_kind
    origin = SHEETS[kind].origin if kind is not None else None
    return qualified_name(_("current"), origin=origin, edited=is_edited_kind(kind))


def _lrc_match(status: SongStatus, song: str) -> dict | None:
    """The song's LRCLIB match on disk as one row of the page's match list, or None.

    One read of the file gives the row and its preview, so the two agree; the preview is the
    timed lines, as the same record's search row shows them. The length colours nothing.
    """
    lrc = read_song_lrc(Path(song))
    if lrc.state != "match":
        return None
    meta = record_meta(lrc.meta)
    gap = length_gap_s(meta.get("duration"), status.media_duration_s)
    return {
        **{key: meta.get(key) for key in ("id", "trackName", "artistName", "albumName")},
        "fit": _candidate_fit({**meta, "duration_diff_s": gap})[0],
        "syncedLyrics": without_id_tags(lrc.text),
    }


@song_info_bp.route("/song_info/repair")
def repair_page():
    """Repair lyrics: pick the lyric source (and the LRCLIB match) for a song.

    ``?source=`` opens the page with that source already chosen (the song lists link so).
    """
    k = get_karaoke_instance()
    if not is_admin():
        flash(_("You don't have permission to repair lyrics"), "is-danger")
        return redirect(url_for("files.browse"))
    song = library_song(k, request.args.get("song"))
    if song is None:
        abort(400)
    tools = k.library_tools
    if not tools.is_video(song):
        return redirect(url_for("song_info.song_info", song=song))

    status = tools.status(song)
    start = tools.custom_start(song)
    source = request.args.get("source")
    language = k.song_manager.get_language(song)
    return render_template(
        "song_repair.html",
        site_title=get_site_name(),
        title=_("Repair lyrics"),
        song=song,
        name=k.song_manager.filename_from_path(song),
        has_youtube_id=status.youtube_id is not None,
        current_source=_current_source(status),
        current_label=_current_label(status),
        preselect=source if source in REPAIR_SOURCES else None,
        current_genius_id=(status.genius or {}).get("id"),
        custom_prefill=start["text"],
        custom_query=start["query"],
        genius_start=start["genius"],
        movie_prefill=start["movie"],
        lrc_match=_lrc_match(status, song),
        # A Chinese song's page offers its own sources (ruling 12): the song has a language
        # or a Chinese title, as the pick page decides.
        chinese=language is not None or title_triggers(file_title(Path(song)), None),
        language=language,
        lyrics_lrclib=status.lyrics_lrclib,
        lrclib_start=lrclib_lyrics_start(file_title(Path(song))),
    )


@song_info_bp.route("/song_info/edit_words")
def edit_words_page():
    """Edit words: fix the lines of a cue-timed song's lyrics one by one, each keeping its time."""
    k = get_karaoke_instance()
    if not is_admin():
        flash(_("You don't have permission to edit words"), "is-danger")
        return redirect(url_for("files.browse"))
    song = library_song(k, request.args.get("song"))
    if song is None:
        abort(400)
    tools = k.library_tools
    if not (tools.is_video(song) and tools.can_edit_words(song)):
        return redirect(url_for("song_info.song_info", song=song))
    try:
        sheet = tools.word_sheet(song)
    except RegenError as e:
        flash(str(e), "is-danger")
        return redirect(url_for("song_info.song_info", song=song))

    return render_template(
        "song_edit_words.html",
        site_title=get_site_name(),
        title=_("Edit words"),
        song=song,
        name=k.song_manager.filename_from_path(song),
        source=_sheet_source_name(sheet),
        lines=sheet.lines,
        keeps_groups=sheet.keeps_groups,
        starts=[_mmss(start) for start, _end in sheet.spans],
        max_chars=EDIT_LINE_MAX_CHARS,
        busy=tools.is_busy(song),
    )


@song_info_bp.route("/song_info/caption_check")
def caption_check():
    """Whether the video's YouTube caption passes the lyrics check (one yt-dlp call)."""
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = library_song(k, request.args.get("song"))
    if song is None:
        return _error(_("Not a song in the library"), 400)
    try:
        check = k.library_tools.caption_check(song)
    except RegenError as e:
        return _error(str(e), 400)
    return jsonify({"found": check.found, "passed": check.passed, "wpm": check.wpm})


@song_info_bp.route("/song_info/genius_lyrics")
def genius_lyrics():
    """A Genius song's lyrics, for the repair page's preview."""
    if not is_admin():
        return _error(_("Admin only"), 403)
    genius_id = _int_arg("id")
    if genius_id is None:
        return _error(_("Not a Genius song"), 400)
    try:
        song = get_karaoke_instance().library_tools.genius_song(genius_id)
    except GeniusUnavailable as e:
        logger.warning("Genius lyrics preview for %s failed: %s", genius_id, e)
        return _error(_("Genius didn't return that song's lyrics. Try again."), 502)
    return jsonify({"title": song.title, "artist": song.artist, "text": song.text})


def _lrclib_results(song: str, sheet: list[str], query: str):
    """LRCLIB's matches for the typed search, scored against ``sheet`` and worded for the page."""
    try:
        found = get_karaoke_instance().library_tools.lrclib_candidates(song, sheet, query)
    except LrclibUnavailable as e:
        logger.warning("LRCLIB search for %s: %s", song, e)
        return _error(_("LRCLIB can't be reached right now. Try again."), 502)
    for candidate in found["candidates"]:
        candidate["fit"], candidate["fit_near"] = _candidate_fit(candidate)
    video_s = found["video_duration_s"]
    found["video_length"] = (
        _("video is %(length)s") % {"length": _mmss(video_s)} if video_s is not None else None
    )
    return jsonify(found)


@song_info_bp.route("/song_info/lrclib_search")
def lrclib_search():
    """LRCLIB matches for the typed search, scored against the Genius pick."""
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = library_song(k, request.args.get("song"))
    if song is None:
        return _error(_("Not a song in the library"), 400)
    genius_id = _int_arg("genius_id")
    if genius_id is None:
        return _error(_("Not a Genius song"), 400)
    query = pick_text(request.args.get("q"))
    try:
        sheet = k.library_tools.genius_sheet_lines(genius_id)
    except GeniusUnavailable as e:
        logger.warning("LRCLIB search for %s: Genius lyrics unavailable: %s", song, e)
        return _error(_("Genius didn't return that song's lyrics. Try again."), 502)
    return _lrclib_results(song, sheet, query)


@song_info_bp.route("/song_info/lrclib_search", methods=["POST"])
def lrclib_search_custom():
    """LRCLIB matches scored against the admin's own lyrics, which are too long for a query string."""
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return _error(_("Not a song in the library"), 400)
    body = request.get_json(silent=True)
    try:
        sheet = custom_sheet_lines(body.get("text"))
    except RegenError as e:
        return _error(str(e), 400)
    return _lrclib_results(song, sheet, pick_text(body.get("q")))


def _lyric_row_label(row: dict) -> str:
    """A lyric row in one line: "artist – title · length · script · ×count"."""
    parts = [" – ".join(part for part in (row["artist"], row["title"]) if part)]
    if row["duration"] is not None:
        parts.append(_mmss(row["duration"]))
    if row["script"] is not None:
        parts.append(_("Traditional") if row["script"] == "traditional" else _("Simplified"))
    parts.append(f"×{row['count']}")
    return " · ".join(part for part in parts if part)


def _title_rows(start: dict[str, str], video_title: str, video_s: float | None) -> list[dict]:
    """The lyric rows for a video's title: its artist-and-song search and title-alone retry,
    then, when both find nothing, each run of Han characters in the title in turn (a title
    neither parser reads, such as ``無間道  (粵)－劉德華 / 梁朝偉``), skipping what was asked,
    at most ``_CHUNK_SEARCHES`` more calls, stopping at the first that has rows. A run's rows
    count only when their song title is named by the video's title: a run that is the artist's
    name returns his other songs, and the loop goes on."""
    rows = search_lyric_rows(start["query"], start["title"], video_s)
    asked = {start["query"], start["title"]}
    chunks = [c for c in dict.fromkeys(han_runs(video_title)) if c not in asked]
    for chunk in chunks[:_CHUNK_SEARCHES]:
        if rows:
            break
        rows = [
            r
            for r in search_lyric_rows(chunk, "", video_s)
            if title_in_video(r.get("title", ""), video_title)
        ]
    return rows


@song_info_bp.route("/song_info/lrclib_lyrics")
def lrclib_lyrics():
    """LRCLIB's lyric texts for a Chinese song, one row per distinct text.

    ``q`` is the search and ``title`` the title alone, for the retry when ``q`` finds nothing;
    the download dialog sends only the video's ``video_title``, which gives both and, when
    they find nothing, tries the title's runs of Han characters. The video's length orders the
    rows: ``duration`` in seconds (the download dialog, whose video is not in the library), else
    the length of the library ``song``. Each row carries its ``label`` in words.

    Open to guests: it reads only LRCLIB and a song's length, and the download dialog is theirs.
    """
    k = get_karaoke_instance()
    query, title = pick_text(request.args.get("q")), pick_text(request.args.get("title"))
    video_title = "" if query else pick_text(request.args.get("video_title"))
    start = lrclib_lyrics_start(video_title) if video_title else None
    if start:
        query, title = start["query"], start["title"]
    if not query:
        return _error(_("Type a search"), 400)
    try:
        video_s = float(request.args.get("duration", ""))
    except ValueError:
        video_s = None
    if video_s is not None and not (math.isfinite(video_s) and video_s > 0):
        video_s = None
    if video_s is None and (song := library_song(k, request.args.get("song"))) is not None:
        video_s = k.library_tools.video_duration(song)
    try:
        rows = (
            _title_rows(start, video_title, video_s)
            if start
            else search_lyric_rows(query, title, video_s)
        )
    except LrclibUnavailable as e:
        logger.warning("LRCLIB lyric search for %r: %s", query, e)
        return _error(_("LRCLIB can't be reached right now. Try again."), 502)
    for row in rows:
        row["label"] = _lyric_row_label(row)
    return jsonify({"rows": rows})


def _hms(seconds: float) -> str:
    whole = round(abs(seconds))
    return f"{whole // 3600}:{whole % 3600 // 60:02d}:{whole % 60:02d}"


# A card's detail line: ``(text, tip)``, or ``(text, tip, True)`` for the line to read first.
CardLine = tuple[str, str | None] | tuple[str, str | None, bool]


def _card(
    fit: SliceFit,
    tone: str,
    head: str,
    lines: Sequence[CardLine] = (),
    tip: str | None = None,
    song_info_link: bool = False,
) -> dict:
    """One Check fit card: the headline (with its tip behind an (i)), then the detail lines.

    ``tone``: ``good`` (fits), ``bad`` (doesn't fit) or ``info`` (can't be checked yet). Read
    in the order head, lines, tip, it is the sentence the Repair refuses with (:func:`_card_text`).
    """
    return {
        "status": fit.status,
        "tone": tone,
        "head": head,
        "tip": tip,
        "lines": [_card_line(*line) for line in lines],
        "song_info_link": song_info_link,
    }


def _card_line(text: str, tip: str | None, warn: bool = False) -> dict:
    return {"text": text, "tip": tip, "warn": warn}


def _timing_changes(fit: SliceFit) -> tuple[bool, bool]:
    """Whether a fit moves the times by a whole second or more, and whether it changes their speed."""
    return round(fit.move_s) != 0, round(abs(fit.speed - 1) * 100, 1) != 0


def _fit_lines(
    fit: SliceFit, earlier: str, later: str, speed_tip: str, speed_warn: bool = False
) -> list[CardLine]:
    """The lines under a fit's headline: how many matched, how the times move, the speed, the
    lines dropped. ``earlier`` and ``later`` are the move sentence, ``speed_tip`` the speed's note.
    ``speed_warn`` makes the speed line the warning, kept even when the change rounds to nothing.
    """
    lines: list[CardLine] = [
        (_("matches %(n)s of %(m)s lines") % {"n": fit.matched, "m": fit.total}, None)
    ]
    moves, speeds = _timing_changes(fit)
    if moves:
        move = later if fit.move_s > 0 else earlier
        lines.append((move % {"time": _hms(fit.move_s)}, None))
    if speeds or speed_warn:
        speed_change = abs(fit.speed - 1) * 100
        speed = _("Speed adjusted by %(pct)s%%.") % {"pct": f"{speed_change:.1f}"}
        lines.append((speed, speed_tip, speed_warn))
    if fit.dropped:
        lines.append(
            (
                ngettext(
                    "%(num)d line falls outside the clip and is dropped.",
                    "%(num)d lines fall outside the clip and are dropped.",
                    fit.dropped,
                ),
                None,
            )
        )
    return lines


def _fit_card(fit: SliceFit) -> dict:
    """The card for subtitles that fit: how many lines matched and what the fit moves."""
    lines = _fit_lines(
        fit,
        earlier=_("Subtitle times move %(time)s earlier."),
        later=_("Subtitle times move %(time)s later."),
        speed_tip=_(
            "The subtitles run at a different speed than the clip. That happens when "
            "they were made for a different frame rate, or when the clip was sped up "
            "or slowed down."
        ),
    )
    head = _("Fits. The timing already matches the clip.")
    if any(_timing_changes(fit)):
        head = _("Fits. These subtitles can time this song.")
    return _card(fit, "good", head, lines)


def _slice_card(check: MovieSliceCheck) -> dict:
    """The Check fit card for how pasted movie subtitles checked, worded for the repair page."""
    fit = check.fit
    if fit.status == FITS:
        return _fit_card(fit)
    if fit.status == NOT_SRT:
        return _card(
            fit,
            "bad",
            _("Not an SRT file."),
            tip=_(
                "SRT subtitles are numbered cues with times, like 00:01:02,500 --> 00:01:05,000."
            ),
        )
    if fit.status == TOO_LONG:
        return _card(
            fit,
            "bad",
            _("These subtitles have more than %(n)s lines.") % {"n": f"{MAX_CUES:,}"},
            tip=_("Paste only the part of the movie with the song."),
        )
    return _refusal_card(
        check,
        no_words_ever=_(
            "This song has no heard words to compare the subtitles with, and a "
            "song whose lyrics were transcribed doesn't keep them yet."
        ),
        no_words_yet=_(
            "This song has no heard words yet, so there is nothing to compare the subtitles with."
        ),
        no_lines=_("These subtitles have no lines to check."),
        disagree_tip=_(
            "The clip may be cut from several scenes, or these subtitles are for a "
            "different release."
        ),
        too_few_tip=_(
            "Check that these subtitles are from this movie and cover the part this clip shows."
        ),
    )


def _refusal_card(
    check: MovieSliceCheck | LrcTimingCheck,
    no_words_ever: str,
    no_words_yet: str,
    no_lines: str,
    disagree_tip: str,
    too_few_tip: str,
    extra: Sequence[CardLine] = (),
) -> dict:
    """The card for a check with no heard words to go on, or whose lines don't fit.

    The movie and LRCLIB cards share it and differ only in the sentences passed in, which
    name what was checked. ``extra`` lines follow a doesn't-fit card's count.
    """
    fit = check.fit
    head = _refusal_head(check)
    if fit.status == NO_REFERENCE and not check.regenerate_helps:
        return _card(fit, *head, [(no_words_ever, None)])
    if fit.status == NO_REFERENCE:
        return _card(
            fit,
            *head,
            [
                (no_words_yet, None),
                (_("Regenerate the song from Song info first, then come back and check."), None),
            ],
            song_info_link=True,
        )
    counts = {"n": fit.matched, "m": fit.total}
    tip = None
    if not fit.total:
        lines = [(no_lines, None)]
    elif fit.reason == DISAGREE:
        lines = [
            (_("Found %(n)d of %(m)d lines, but they don't agree on one timing.") % counts, None)
        ]
        tip = disagree_tip
    else:
        lines = [(_("Only %(n)d of %(m)d lines were found in the clip.") % counts, None)]
        tip = too_few_tip
    return _card(fit, *head, [*lines, *extra], tip=tip)


def _refusal_head(check: MovieSliceCheck | LrcTimingCheck) -> tuple[str, str]:
    """The tone and head of :func:`_refusal_card`."""
    if check.fit.status != NO_REFERENCE:
        return "bad", _("Doesn't fit.")
    return "info", _("Can't check yet.") if check.regenerate_helps else _("Can't check.")


def _card_text(card: dict) -> str:
    """A card as one sentence, for the Repair's refusal: head, lines, then the tip."""
    parts = [card["head"], *(line["text"] for line in card["lines"])]
    return " ".join(parts + ([card["tip"]] if card["tip"] else []))


def _line_runs(runs: list[tuple[int, int]], lines: Sequence[tuple[str, float]]) -> list[dict]:
    """Stretches of a match's lines: a title ("m:ss–m:ss · n lines") and each line with its clip time."""
    return [
        {
            "title": ngettext(
                "%(first)s–%(last)s · %(num)d line",
                "%(first)s–%(last)s · %(num)d lines",
                last - first + 1,
                first=_mmss(lines[first][1]),
                last=_mmss(lines[last][1]),
            ),
            "lines": [
                {"time": _mmss(start), "text": text} for text, start in lines[first : last + 1]
            ],
        }
        for first, last in runs
    ]


def _bar_warning(check: LrcTimingCheck) -> str | None:
    """The line saying what the download's bar refused a fit for, None when it passes or the
    refusal is the speed, whose own line is the warning."""
    fit = check.fit
    if check.refusal == lrc_auto_pick.MISTIMED:
        return ngettext(
            "%(num)d line is heard far from its time.",
            "%(num)d lines are heard far from their time.",
            len(fit.mistimed),
        )
    if check.refusal == lrc_auto_pick.UNCLAIMED:
        return _(
            "The clip has %(num)d words in a row that no line of this match has. "
            "The video may have a section this match lacks."
        ) % {"num": fit.unclaimed_run}
    if check.refusal == lrc_auto_pick.SHIFTED:
        return _(
            "%(num)d lines in a row are heard a few seconds off their time. "
            "The video may be a different cut here."
        ) % {"num": fit.shift_run}
    return None


def _lrc_verdict(check: LrcTimingCheck) -> tuple[str, str]:
    """The tone and head of a match's card, the one answer the card and the search list's rows give.

    A fit that fits may always time the song; the download's bar (``check.refusal``) only says
    what to read first. A fit with flagged lines always fails the bar, on its mistimed lines.
    """
    if check.fit.status == FITS:
        if check.refusal is not None:
            return "bad", _("Fits, but read the warning first.")
        return "good", _("Fits. This match can time this song.")
    if check.fit.status == TOO_LONG:
        return "bad", _("This match has more than %(n)s lines.") % {"n": f"{MAX_CUES:,}"}
    return _refusal_head(check)


def _lrc_row_verdict(check: LrcTimingCheck) -> dict:
    """What a search row says of its match: the card's tone and a short label with the count."""
    tone, _head = _lrc_verdict(check)
    if tone == "good":
        label = _("fits")
    elif tone == "info":
        label = _("can't check")
    elif check.fit.status == FITS:
        label = _("fits, check first")
    else:
        label = _("doesn't fit")
    parts = [label]
    if check.fit.status in (FITS, REFUSED) and check.fit.total:  # the statuses whose card counts
        parts.append(
            _("matches %(n)s of %(m)s lines") % {"n": check.fit.matched, "m": check.fit.total}
        )
    return {"tone": tone, "text": " · ".join(parts)}


def _lrc_fit_card(check: LrcTimingCheck, length: str | None) -> dict:
    """The card for a match whose lines fit: the numbers, then the lines to read before confirming.

    ``runs`` are stretches heard far from where the match puts them, the warning; ``unheard``
    are stretches nothing was heard for, so they could not be checked, a quieter note. The
    length is for reading only: it rules nothing out.
    """
    fit = check.fit
    runs = _line_runs(flagged_runs(fit.mistimed, fit.unheard, MIN_FLAGGED_RUN), fit.lines)
    unheard = _line_runs(unheard_runs(fit.unheard, MIN_UNHEARD_RUN), fit.lines)
    speed_tip = _(
        "The match runs at a different speed than the clip. That happens when it was "
        "made for a different frame rate, or when the video is sped up or slowed down."
    )
    lines = _fit_lines(
        fit,
        earlier=_("Line times move %(time)s earlier."),
        later=_("Line times move %(time)s later."),
        speed_tip=speed_tip,
        speed_warn=check.refusal == lrc_auto_pick.SPEED,
    )
    if length is not None:
        lines.insert(1, (length, None))
    warning = _bar_warning(check)
    if warning is not None:
        lines.append((warning, None, True))
    elif not (runs or unheard or fit.mistimed):
        lines.append((_("No line was heard far from its time."), None))
    card = _card(fit, *_lrc_verdict(check), lines)
    card.update(runs=runs, unheard=unheard)
    return card


def _lrc_refusal_card(check: LrcTimingCheck, length: str | None) -> dict:
    """The card for a match that can't be checked or whose lines don't fit."""
    fit = check.fit
    if fit.status == NOT_SRT:
        return _card(fit, *_lrc_verdict(check), [(_("This match has no timed lines."), None)])
    if fit.status == TOO_LONG:
        return _card(fit, *_lrc_verdict(check))
    return _refusal_card(
        check,
        no_words_ever=_(
            "This song has no heard words to compare the match with, and a "
            "song whose lyrics were transcribed doesn't keep them yet."
        ),
        no_words_yet=_(
            "This song has no heard words yet, so there is nothing to compare the match with."
        ),
        no_lines=_("This match has no lines to check."),
        disagree_tip=_(
            "The video may be a different edit of the song, with a section this match lacks "
            "or repeats."
        ),
        too_few_tip=_(
            "Check that this match is the same song as the video. A cover, a live take or "
            "another language won't match the words heard."
        ),
        extra=[(length, None)] if length is not None else [],
    )


def _lrc_card(check: LrcTimingCheck) -> dict:
    """The Check fit card for how an LRCLIB match's own line times checked against the clip.

    The movie card's shape, plus the ``runs`` and ``unheard`` stretches of the match's lines.
    """
    fit = check.fit
    length = (
        None
        if check.gap_s is None
        else _length_line(check.record["duration"], check.clip_s, check.gap_s)
    )
    if fit.status == FITS:
        card = _lrc_fit_card(check, length)
    else:
        card = _lrc_refusal_card(check, length)
        card.update(runs=[], unheard=[])
    return card


@song_info_bp.route("/song_info/subtitle_fit", methods=["POST"])
def subtitle_fit():
    """Check pasted movie subtitles against the clip's heard words; nothing is saved or queued.

    A preview: the Repair fits the subtitles again on the server and saves that, never
    anything this answer says.
    """
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return _error(_("Not a song in the library"), 400)
    try:
        check = k.library_tools.check_movie_slice(song, request.get_json(silent=True).get("text"))
    except RegenError as e:
        return _error(str(e), 400)
    return jsonify(_slice_card(check))


def _non_number(body: dict, *keys: str) -> str | None:
    """The first of ``keys`` the body holds as something other than a whole number, else None."""
    for key in keys:
        value = body.get(key)
        if value is not None and not is_whole_number(value):
            return key
    return None


@song_info_bp.route("/song_info/lrc_fit", methods=["POST"])
def lrc_fit():
    """Check an LRCLIB match's own line times against the clip; nothing is saved or queued.

    ``lrclib_id`` names the match, or with none the song's ``.lrc`` on disk. A preview: the
    Repair fits again on the server and saves that, never anything this answer says.
    """
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return _error(_("Not a song in the library"), 400)
    body = request.get_json(silent=True)
    if (bad := _non_number(body, "lrclib_id")) is not None:
        return _error(_("%(key)s must be a number") % {"key": bad}, 400)
    try:
        check = k.library_tools.check_lrc_timing(song, body.get("lrclib_id"))
    except RegenError as e:
        return _error(str(e), 400)
    return jsonify(_lrc_card(check))


@song_info_bp.route("/song_info/lrc_search")
def lrc_search():
    """LRCLIB matches for the typed search, each fitted to the clip as Check fit fits it.

    The rows come in the download's pick order, each with its ``verdict``: Check fit's tone
    and count. The length is shown but colours nothing, being no rule here.
    """
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = library_song(k, request.args.get("song"))
    if song is None:
        return _error(_("Not a song in the library"), 400)
    try:
        found = k.library_tools.lrc_timing_candidates(song, request.args.get("q", "").strip())
    except LrclibUnavailable as e:
        logger.warning("LRCLIB search for %s: %s", song, e)
        return _error(_("LRCLIB can't be reached right now. Try again."), 502)
    except RegenError as e:
        return _error(str(e), 400)
    for candidate in found["candidates"]:
        candidate["verdict"] = _lrc_row_verdict(candidate.pop("check"))
        candidate["fit"] = _candidate_fit(candidate)[0]
    found["video_length"] = _("video is %(length)s") % {"length": _mmss(found["video_duration_s"])}
    return jsonify(found)


@song_info_bp.route("/song_info/repair", methods=["POST"])
def repair():
    """Queue a regeneration with a new lyric source, and for Genius or custom the LRCLIB match.

    A Chinese song's page also sends its ``language``, and custom lyrics taken from an LRCLIB
    record send ``lyrics_lrclib_id`` and whether they were ``edited`` since.
    """
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return _error(_("Not a song in the library"), 400)
    body = request.get_json(silent=True)
    if (bad := _non_number(body, "genius_id", "lrclib_id", "lyrics_lrclib_id")) is not None:
        return _error(_("%(key)s must be a number") % {"key": bad}, 400)
    skip = body.get("lrclib_skip", False)
    if not isinstance(skip, bool):
        return _error(_("lrclib_skip must be true or false"), 400)
    try:
        k.library_tools.repair(
            song,
            body.get("source"),
            genius_id=body.get("genius_id"),
            lrclib_id=body.get("lrclib_id"),
            lrclib_skip=skip,
            text=body.get("text"),
            lyrics_lrclib_id=body.get("lyrics_lrclib_id"),
            edited=body.get("edited") is True,
            language=body.get("language"),
        )
    except MovieSliceRefused as e:
        return _error(_card_text(_slice_card(e.check)), 400)
    except LrcTimingRefused as e:
        return _error(_card_text(_lrc_card(e.check)), 400)
    except RegenError as e:
        return _error(str(e), 400)
    return jsonify({"success": True})


@song_info_bp.route("/song_info/edit_words", methods=["POST"])
def edit_words():
    """Queue a regeneration that rewords the song's lines, keeping their times.

    ``original`` is the lines the page opened with and ``lines`` its boxes. A save the
    cleaning would change is refused with each such line's cleaned text, for the page to
    show before the admin saves again.
    """
    if not is_admin():
        return _error(_("Admin only"), 403)
    k = get_karaoke_instance()
    song = posted_song(k)
    if song is None:
        return _error(_("Not a song in the library"), 400)
    body = request.get_json(silent=True)
    try:
        k.library_tools.edit_words(song, body.get("original"), body.get("lines"))
    except WordsCleaned as e:
        return jsonify({"success": False, "error": str(e), "cleaned": e.cleaned}), 400
    except RegenError as e:
        return _error(str(e), 400)
    return jsonify({"success": True})
