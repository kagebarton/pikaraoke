"""The app service behind the web library tools.

Song Info and the song lists read bundles through :mod:`library_status`;
regenerate and repair queue a job in the processing manager. Song paths here
are the library's own strings (``song_manager.songs``), which is what the
processing queue, the playing check and the database key on.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import srt

from pikaraoke.lib import chinese_models, lrc_auto_pick, lrclib
from pikaraoke.lib.backing_vocals import ORIGINS
from pikaraoke.lib.chinese_text import LANGUAGES, is_chinese_text, title_triggers
from pikaraoke.lib.download_manager import DownloadManager
from pikaraoke.lib.events import EventSystem
from pikaraoke.lib.genius import (
    GeniusClient,
    GeniusSong,
    GeniusUnavailable,
    delete_choice,
    read_choice,
    write_choice,
)
from pikaraoke.lib.genius_lyrics import parse_lyric_lines
from pikaraoke.lib.library_links import (
    NOT_PROCESSED,
    classify_url,
    file_status,
    is_video_id,
    library_files,
    read_playlist,
)
from pikaraoke.lib.library_regen import (
    SHEETS,
    VIDEO_EXTS,
    CaptionCheck,
    Plan,
    RegenError,
    RegenJob,
    SongJob,
    backup_text_folders,
    check_caption,
    custom_plan,
    custom_sheet_file,
    default_query,
    edited_kind,
    fetch_or_prompt_plan,
    file_title,
    find_local_srt,
    gate_on_disk_caption,
    genius_start,
    is_custom_plan,
    is_edited,
    is_edited_kind,
    is_genius_reuse,
    media_duration,
    read_bundle,
    repair_source,
    reuse_plan,
    sheet_plan,
    watch_url,
)
from pikaraoke.lib.library_status import (
    SONG_LISTS,
    HistoryEntry,
    SongStatus,
    length_gap_s,
    library_statuses,
    overview_counts,
    song_history,
    song_status,
)
from pikaraoke.lib.line_timeline import TimelineLine, line_timeline
from pikaraoke.lib.loudness_sweep import LoudnessSweep
from pikaraoke.lib.lyric_origins import LRC_AUTO_ORIGIN
from pikaraoke.lib.metadata_parser import extract_video_id
from pikaraoke.lib.official_rank import (
    FIRST_PAGE,
    official_first,
    only_videos,
    read_first_page,
    song_query,
)
from pikaraoke.lib.processing_manager import ProcessingManager
from pikaraoke.lib.song_manager import SongManager, split_title
from pikaraoke.lib.song_match import SongIndex, similar_groups
from pikaraoke.lib.srt_slice_fit import (
    FITS,
    SliceFit,
    fit_slice,
    heard_streams,
    lrc_to_srt,
)
from pikaraoke.lib.word_edit import WordSheet, edited_srt, sheet_rows
from pikaraoke.lib.youtube_dl import (
    ASR_JSON3_SUFFIX,
    get_search_results,
    video_id_from_url,
)

logger = logging.getLogger(__name__)

BUSY_MESSAGE = "This song has a regen waiting or running."
UNREADABLE_SHEET_MESSAGE = (
    "This song's subtitles can't be read or hold no lyric lines, so its words can't be "
    "edited. Repair lyrics can replace them."
)

# The lyric sources :meth:`LibraryTools.repair` takes: the edited sheet kinds are no
# source, a word edit is not a repair, and nobody repairs to the automatic LRCLIB pick.
REPAIR_SOURCES = (
    "caption",
    "genius",
    *(kind for kind in SHEETS if repair_source(kind) == kind),
)

# Fetched Genius songs kept, so a repair's preview, its LRCLIB step and the
# final queue scrape the page once.
GENIUS_CACHE_SIZE = 20

# LRCLIB records the repair page's searches listed (a search lists up to about
# 20), so a repair queues the picked one without asking LRCLIB again.
LRCLIB_CACHE_SIZE = 100


def _replays_pick(job: SongJob | None) -> bool:
    """Whether the job replays a Genius pick or a custom sheet, so a language can be retimed."""
    return job is not None and (is_genius_reuse(job.plan) or is_custom_plan(job.plan))


def _remember(cache: dict, key: object, value: object, size: int) -> None:
    """Store ``value`` as the newest entry of ``cache``, dropping the oldest past ``size``."""
    cache.pop(key, None)
    cache[key] = value
    while len(cache) > size:
        del cache[next(iter(cache))]


# The bulk runs (D5), each with the label of the regen rows it queues.
RUN_LABELS = {"stale": "Update", "all": "Reprocess", "reset": "Reset"}

# The group a picked song moves to; the others a song can stand in are ``checking``,
# ``needs_pick``, ``caption`` and ``reuse`` (see :meth:`_Run.undecided_group`).
_PICK_GROUPS = {"genius": "genius", "keep": "genius", "skip": "skip"}

# A typed Genius title or artist is shown back on the pick page, and an LRCLIB search is
# sent on; this much is plenty for either.
_PICK_TEXT_MAX = 200

# The longest custom lyric sheet a repair takes; a song's lyrics are a few thousand characters.
CUSTOM_SHEET_MAX_CHARS = 100_000

# Movie subtitles are usually a whole film's SRT, 70-130 KB. The fit's cost grows
# with the paste's words, not its cues: 1M characters of long cues under the cue
# limit took minutes of request time, this much about ten seconds.
MOVIE_SUBTITLES_MAX_CHARS = 300_000

# A caption check that couldn't run (YouTube refusing, often after many calls in a
# row) is tried once more after this pause.
CAPTION_RETRY_PAUSE_S = 30

# Why a downloaded song waits for the admin to pick its lyrics, and where it came from (D6).
# ``chinese``: a Chinese song with no language or no Genius lyrics picked; ``no_caption``: a
# song the pipeline reached with no lyrics and no caption; ``library`` (a source): a song
# processed before the language pick existed.
NEEDS_PICK_REASONS = ("no_caption", "sparse_caption", "chinese")
NEEDS_PICK_SOURCES = ("playlist", "download", "library")

# What the playlist box says of a link it can't use (D13).
PLAYLIST_NOT_A_LINK = "Paste a YouTube playlist link."
PLAYLIST_ONE_VIDEO = "This is a link to one video. Use the search page to add single videos."
PLAYLIST_VIDEO_IN_LIST = (
    "This link opens one video in a playlist. "
    "Paste the playlist page link (youtube.com/playlist?list=…) to add the whole list."
)
PLAYLIST_UNREADABLE = "Couldn't read that playlist."

# Find official on a playlist video: the uploads offered, and what the box says when it can't.
OFFICIAL_LISTED = 3
FIND_NOT_A_TITLE = "Not a playlist video."
FIND_UNSEARCHABLE = "Couldn't search YouTube."

# Who a playlist's downloads are attributed to on the Processing page.
PLAYLIST_USER = "Playlist"


def lrclib_lyrics_start(video_title: str) -> dict[str, str]:
    """What the LRCLIB lyric search starts with, from a video's or file's title: ``query``, its
    artist and song, and ``title`` alone, which the search retries with when the pair finds
    nothing."""
    artist, name = split_title(video_title)
    return {"query": lrclib.query_text(name, artist), "title": lrclib.clean_key(name, "")[0]}


def pick_text(value: object) -> str:
    """Text an admin typed, trimmed and capped; anything else counts as empty."""
    return value.strip()[:_PICK_TEXT_MAX] if isinstance(value, str) else ""


def is_whole_number(value: object) -> bool:
    """A posted id is an int; JSON ``true`` reads as one in Python, so a bool is refused."""
    return isinstance(value, int) and not isinstance(value, bool)


def _pasted_text(text: object, kind: str, max_chars: int) -> str:
    """An admin's pasted ``kind`` (lyrics, subtitles) with ``\\n`` line ends; raises
    for anything that is not text or is longer than ``max_chars``."""
    if not isinstance(text, str):
        raise RegenError(f"The {kind} must be text.")
    if len(text) > max_chars:
        raise RegenError(f"The {kind} are too long (over {max_chars:,} characters).")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _clip_length(job: SongJob) -> float:
    """The song's clip length in seconds; raises for the admin when it can't be read."""
    length = media_duration(job)
    if not length:
        raise RegenError("Could not read this clip's length.")
    return length


def checked_custom_sheet(text: object) -> tuple[str, list[str]]:
    """An admin's typed sheet as saved (``\\n`` line ends) and its lyric lines as they display.

    The one rule for the repair, the pick page and the LRCLIB search that scores
    against the sheet. Raises :class:`RegenError`, with a message for the admin,
    for a sheet that is not text, is too long, or has no lyric lines (blank, or
    only ``[Chorus]``-style headers).
    """
    sheet = _pasted_text(text, "lyrics", CUSTOM_SHEET_MAX_CHARS)
    lines = [item["text"] for item in parse_lyric_lines(sheet)]
    if not lines:
        raise RegenError(
            "There are no lyric lines to use. Section headers such as [Chorus] don't count."
        )
    return sheet, lines


def custom_sheet_lines(text: object) -> list[str]:
    """The lyric lines of an admin's typed sheet; see :func:`checked_custom_sheet`."""
    return checked_custom_sheet(text)[1]


@dataclass(frozen=True)
class MovieSliceCheck:
    """How pasted movie subtitles checked against a song's clip.

    ``regenerate_helps``: the song has a bundle, so a Regenerate keeps the words it
    hears; a transcribed song's run keeps none (plans/open-issues.md). It decides
    which way a ``no_reference`` answer is worded, for the preview and the Repair
    alike.
    """

    fit: SliceFit
    regenerate_helps: bool


class MovieSliceRefused(RegenError):
    """Pasted movie subtitles that can't time the song; ``check`` says why.

    Carries the check, not a sentence, so the Repair refuses in the Check fit
    card's words (``routes.song_info``), worded once.
    """

    def __init__(self, check: MovieSliceCheck):
        super().__init__(f"Movie subtitles refused: {check.fit.status}")
        self.check = check


@dataclass(frozen=True)
class LrcTimingCheck:
    """How an LRCLIB match's own line times checked against a song's clip.

    ``clip_s``: the clip's length. ``gap_s``: how many seconds longer the match is
    than the clip (negative: shorter), None when the match has no length; the length
    rules nothing out, it is for the admin to read. ``record``: the match's provenance
    (:func:`lrclib.record_meta`), for naming it. ``refusal``: why the download's bar
    (:func:`lrc_auto_pick.refusal`) would not take this fit, None when it would; a fit
    with status ``fits`` may time the song whatever it says, the admin being the check,
    and the flagged lines (``fit.mistimed``, ``fit.unheard``) are for them to read first.
    ``regenerate_helps`` is as for :class:`MovieSliceCheck`.
    """

    fit: SliceFit
    clip_s: float
    gap_s: int | None
    record: dict
    refusal: str | None
    regenerate_helps: bool


def _lrc_check(job: SongJob, record: dict, length: float, fit: SliceFit) -> LrcTimingCheck:
    """The check for ``record``'s ``fit`` to the song's clip, the one way Check fit and the
    search list's rows make it."""
    return LrcTimingCheck(
        fit,
        length,
        length_gap_s(record.get("duration"), length),
        lrclib.record_meta(record),
        lrc_auto_pick.refusal(fit),
        regenerate_helps=job.bundle is not None,
    )


def _lrc_timing_key(synced: str) -> str:
    """:func:`lrc_auto_pick.timing_key` without ID tags, so a record and the ``.lrc`` written
    from it (:func:`lrclib.write_lrc`, header added) key alike."""
    return lrc_auto_pick.timing_key(lrclib.without_id_tags(synced))


def _lrc_identity(record: dict) -> tuple[object, str]:
    """A record's id and timing: a search result is the song's ``.lrc`` on disk (``current``)
    when both match, so a hand-edited file that keeps its id is not taken for the record."""
    return record.get("id"), _lrc_timing_key(record["syncedLyrics"])


class LrcTimingRefused(RegenError):
    """An LRCLIB match that can't time the song; ``check`` says why.

    Carries the check, not a sentence, as :class:`MovieSliceRefused` does.
    """

    def __init__(self, check: LrcTimingCheck):
        super().__init__(f"LRCLIB timing refused: {check.fit.status}")
        self.check = check


@dataclass
class _NeedsPick:
    """A downloaded song waiting for the admin to pick its lyrics (D6)."""

    song: str  # the path as the library spells it
    reason: str  # one of NEEDS_PICK_REASONS
    source: str  # one of NEEDS_PICK_SOURCES
    added_at: float  # time.time() when it was listed
    # A pick is being saved and queued. Only those few milliseconds: once the song
    # is queued the processing manager says so (``is_busy``). Not saved.
    picking: bool = False


@dataclass
class _Entry:
    """One song of an open run: what its files said when the run opened, and the admin's say.

    ``check`` is the caption check once measured: ``{found, passed, wpm, failed}``
    (``failed``: it couldn't run; a state file from before has no such key). ``pick`` is
    ``{kind: genius | keep | skip, genius_id?, title?, artist?}``.
    """

    status: SongStatus
    reusable: bool  # its bundle holds a lyric source a regen can replay
    check: dict | None = None
    pick: dict | None = None

    @property
    def genius_id(self) -> int | None:
        """The Genius song the bundle records, which a ``keep`` pick would replay."""
        genius_id = (self.status.genius or {}).get("id")
        return genius_id if is_whole_number(genius_id) else None

    @property
    def check_failed(self) -> bool:
        """Its caption check couldn't run and no pick decides it, so it can be checked again."""
        return self.pick is None and bool((self.check or {}).get("failed"))


@dataclass
class _Run:
    """The open bulk run: its mode and its songs in list order, keyed by the library's path."""

    mode: str
    entries: dict[str, _Entry]
    # Songs a stale run left out because the admin restored a version of them.
    restored: int = 0
    # Set when the run is discarded or queued: a caption check's retry pause ends at once.
    closed: threading.Event = field(default_factory=threading.Event)

    def needs_check(self, entry: _Entry) -> bool:
        """Whether the run measures this song's YouTube caption before choosing its source.

        Exactly the songs that would wait in ``checking`` with no check made, so
        the two rules can't drift apart and leave a song there for good.
        """
        return self.undecided_group(replace(entry, check=None)) == "checking"

    def undecided_group(self, entry: _Entry) -> str:
        """Where the song stands before any pick; ``needs_pick`` is the group a pick decides.

        A custom sheet is replayed in every mode, a reset included, so a song
        with one is never left for a pick.
        """
        if entry.status.sheet_kind is not None:
            return "reuse"
        if self.mode != "reset" and entry.reusable:
            return "reuse"
        if not entry.status.youtube_id:
            return "needs_pick"
        if entry.check is None:
            return "checking"
        return "caption" if entry.check.get("passed") else "needs_pick"

    def group(self, entry: _Entry) -> str:
        if entry.pick is not None:
            return _PICK_GROUPS[entry.pick["kind"]]
        return self.undecided_group(entry)

    def unchecked(self) -> str | None:
        """The first song still to check, or None."""
        return next(
            (path for path, e in self.entries.items() if e.check is None and self.needs_check(e)),
            None,
        )

    def to_json(self) -> dict:
        songs = {p: {"check": e.check, "pick": e.pick} for p, e in self.entries.items()}
        return {"mode": self.mode, "restored": self.restored, "songs": songs}


class LibraryTools:
    def __init__(
        self,
        processing_manager: ProcessingManager,
        song_manager: SongManager,
        download_path: str,
        genius_client: GeniusClient,
        state_path: Path,
        events: EventSystem,
        download_manager: DownloadManager,
    ) -> None:
        self._processing = processing_manager
        self._song_manager = song_manager
        self._folder = Path(download_path)
        self._genius = genius_client
        self._events = events
        self._download_manager = download_manager
        self._genius_songs: dict[int, GeniusSong] = {}
        self._genius_lock = threading.Lock()
        self._lrclib_records: dict[int, dict] = {}
        self._lrclib_lock = threading.Lock()
        # The open run, the needs-a-pick list and their file, under one lock (D4).
        self._state_path = state_path
        self._state_lock = threading.Lock()
        self._checker: threading.Thread | None = None
        # Video ids queued from a playlist, until their download lands, and the language the
        # admin picked for each Chinese one.
        self._playlist_ids: set[str] = set()
        self._playlist_languages: dict[str, str] = {}
        self._chinese_checked = threading.Event()
        self._loudness_sweep = LoudnessSweep(lambda: song_manager.songs, processing_manager.hold)
        state = self._read_state()
        self._run = self._load_run(state)
        self._needs_pick = self._load_needs_pick(state)
        self._start_checks()  # a run left mid-check picks up where it stopped
        events.on("processing_complete", self._on_processing_complete)
        events.on("pick_needed", self._on_pick_needed)
        events.on("song_deleted", self._on_song_deleted)
        events.on("processing_skipped", self._forget_needs_pick)
        events.on("download_cancelled", self._on_download_cancelled)

    @staticmethod
    def is_video(song_path: str) -> bool:
        """Lyrics tools work on video songs only (not .mp3 or CDG .zip)."""
        return Path(song_path).suffix.lower() in VIDEO_EXTS

    def status(self, song_path: str) -> SongStatus:
        return song_status(Path(song_path))

    def timeline(self, song_path: str) -> list[TimelineLine]:
        """The song's lines over time; apart from :meth:`status`, which library scans run."""
        path = Path(song_path)
        bundle = read_bundle(path.parent, path.stem)
        return line_timeline(bundle) if bundle else []

    def history(self, song_path: str) -> list[HistoryEntry]:
        return song_history(Path(song_path))

    def overview(self) -> dict[str, int]:
        return overview_counts(library_statuses(self._folder))

    def songs_in_list(self, name: str) -> list[tuple[str, SongStatus]]:
        """The songs of one of :data:`SONG_LISTS`, by display name.

        Each song comes with its path as the library spells it, so a link built
        from it passes the routes' library check. A video on disk the library
        has not picked up yet is left out.
        """
        rows = self._library_songs(SONG_LISTS[name])
        return sorted(rows, key=lambda row: self._song_manager.filename_from_path(row[0]).lower())

    def _library_songs(self, in_list: Callable[[SongStatus], bool]) -> list[tuple[str, SongStatus]]:
        """The library's songs whose status ``in_list`` accepts, each with its path as the
        library spells it; a video on disk the library has not picked up yet is left out."""
        spelling = {Path(path): path for path in self._song_manager.songs}
        return [
            (spelling[status.path], status)
            for status in library_statuses(self._folder)
            if in_list(status) and status.path in spelling
        ]

    def is_busy(self, song_path: str) -> bool:
        """Whether a download or a regen of this song is running or waiting."""
        return (
            self._processing.get_active_job() == song_path
            or song_path in self._processing.pending_jobs
        )

    def start_loudness_sweep(self) -> bool:
        """Start tagging songs whose stems lack loudness (see LoudnessSweep); False if running."""
        return self._loudness_sweep.start()

    def is_waiting_for_pick(self, song_path: str) -> bool:
        """Whether a song is listed for a lyrics pick that nobody has made yet.

        A song stays listed, as picked, while its job waits or runs; that is
        processing, not waiting for a pick.
        """
        with self._state_lock:
            entry = self._needs_pick.get(song_path)
            return entry is not None and not self._is_picked(entry)

    def pick_blocks_rename(self, song_path: str) -> bool:
        """Whether a song waits for a pick that a rename would strand: a download's.

        A processed song listed for its language (source ``library``) plays as before, so it
        can be renamed, and its entry moves with it (:meth:`song_renamed`).
        """
        with self._state_lock:
            entry = self._needs_pick.get(song_path)
            return entry is not None and entry.source != "library" and not self._is_picked(entry)

    def song_renamed(self, old_path: str, new_path: str) -> None:
        """Move a renamed song's needs-a-pick entry and its place in the open run to its new path."""
        with self._state_lock:
            entry = self._needs_pick.pop(old_path, None)
            if entry is not None:
                self._needs_pick[new_path] = replace(entry, song=new_path)
            run = self._run
            in_run = run is not None and old_path in run.entries
            if in_run:
                # Rebuilt in place so the song keeps its row in the run's list order.
                run.entries = {
                    (new_path if path == old_path else path): (
                        replace(e, status=song_status(Path(new_path))) if path == old_path else e
                    )
                    for path, e in run.entries.items()
                }
            if entry is not None or in_run:
                self._save()

    def song_restored(self, song_path: str) -> None:
        """Drop a restored song from the open run: the admin chose its version over a regen's."""
        self._leave_run(song_path)

    def attention_rows(self, tracked: set[str]) -> list[dict]:
        """Songs that need the admin and have no job row, for the Attention list.

        The database remembers what the tracker (memory only) forgets: a song
        left half-processed by an earlier session, or failed and then dismissed
        from the Jobs list. A song with a tracker row, or one waiting or
        running, is already shown there. Failed songs come first, then the
        unfinished ones (each group by display name), then the songs waiting
        for a lyrics pick, oldest first. A song waiting for a pick is not
        called unfinished: its row says what it waits for.
        """
        with self._state_lock:
            waiting = sorted(self._needs_pick.values(), key=lambda entry: entry.added_at)
        listed = {entry.song for entry in waiting}
        rows = []
        for db_state, state in (("failed", "failed"), ("pending", "unfinished")):
            paths = self._song_manager.get_paths_by_pipeline_state([db_state])
            titled = [
                (self._song_manager.filename_from_path(path), path)
                for path in paths
                if path in self._song_manager.songs
                and path not in tracked
                and path not in listed
                and not self.is_busy(path)
            ]
            rows += [
                {
                    "song_path": path,
                    "title": title,
                    "state": state,
                    "actions": ["retry", "song_info", "delete"],
                }
                for title, path in sorted(titled, key=lambda pair: pair[0].lower())
            ]
        rows += [
            {
                "song_path": entry.song,
                "title": self._song_manager.filename_from_path(entry.song),
                "state": "needs_pick",
                "reason": entry.reason,
                "source": entry.source,
                "actions": ["pick", "song_info", "delete"],
            }
            for entry in waiting
            if entry.song not in tracked and not self.is_busy(entry.song)
        ]
        return rows

    def can_regenerate(self, song_path: str) -> bool:
        """Whether :meth:`regenerate` has lyrics to work from (busy or not)."""
        return self.is_video(song_path) and self._regen_job(song_path) is not None

    def regenerate(self, song_path: str) -> None:
        """Queue a regen that reuses the song's recorded lyric pick.

        The song's files are backed up first. Raises :class:`RegenError`, with
        a message for the admin, when the song can't be queued.
        """
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        if self.is_busy(song_path):
            raise RegenError(BUSY_MESSAGE)
        job = self._regen_job(song_path)
        if job is None:
            raise RegenError("Pick lyrics with Repair lyrics first.")
        self._queue(job, reset=False, label="Regenerate")

    def can_retime_language(self, song_path: str) -> bool:
        """Whether a regen can replay the song's Genius pick or custom sheet in a new language.

        A caption, LRCLIB or movie-subtitle song has no such pick: changing its language
        lists it for the pick page instead of retiming it.
        """
        return _replays_pick(self._regen_job(song_path))

    def set_language(self, song_path: str, language: object) -> bool:
        """Set a song's Chinese language and retime it; True when a regen was queued.

        The regen replays the song's recorded Genius pick or custom text sheet. A song with
        neither (a caption, LRCLIB or movie-subtitle song, or an unprocessed one) can't be
        retimed from what it has: it is listed with reason ``chinese`` for the pick page
        instead, and False comes back. Raises :class:`RegenError`, with a message for the
        admin, when the language is not one, or the song is busy or already has it.
        """
        if language not in LANGUAGES:
            raise RegenError("Pick Mandarin or Cantonese.")
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        if self.is_busy(song_path):
            raise RegenError(BUSY_MESSAGE)
        previous = self._song_manager.get_language(song_path)
        if previous == language:
            raise RegenError("That is already this song's language.")
        job = self._regen_job(song_path)
        with self._language_stored(song_path, language):
            if not _replays_pick(job):
                self._list_for_pick(song_path, "chinese", "library")
                return False
            self._queue(job, reset=False, label="Regenerate")
        self._forget_needs_pick(song_path)  # the regen is its pick
        return True

    def genius_song(self, genius_id: int) -> GeniusSong:
        """A Genius song's lyrics and canonical title and artist, from the last few fetched.

        Raises :class:`~pikaraoke.lib.genius.GeniusUnavailable` when Genius
        can't return it.
        """
        with self._genius_lock:
            song = self._genius_songs.get(genius_id)
        if song is not None:
            return song
        song = self._genius.fetch_song(genius_id)
        with self._genius_lock:
            _remember(self._genius_songs, genius_id, song, GENIUS_CACHE_SIZE)
        return song

    def caption_check(self, song_path: str) -> CaptionCheck:
        """Whether the video's YouTube caption could serve as the lyrics.

        One yt-dlp call; nothing in the library is written.
        """
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        job = self._song_job(song_path)
        self._caption_plan(job)
        return check_caption(job)

    def custom_start(self, song_path: str) -> dict:
        """What the repair page's boxes and LRCLIB search start with.

        ``text``: the custom-lyrics box, the song's typed sheet if it has one, else the
        lines of its current lyrics, else nothing. ``movie``: the movie-subtitles box,
        the saved slice (already clip-timed) if the song has one, or its edited sheet,
        which is what the card calls current, else nothing. ``query``: the title and
        artist of the Genius song the bundle records, cleaned as the pipeline's LRCLIB search cleans
        them, else the song's file name. ``genius``: what the Genius search box starts with
        (``library_regen.genius_start``), whatever the bundle records.
        """
        job = self._song_job(song_path)
        lyrics = (job.bundle or {}).get("lyrics") or {}
        genius = lyrics.get("genius") or {}
        return {
            "text": self._sheet_on_disk(job.song_path, "custom")
            or "\n".join(lyrics.get("lines") or []),
            "movie": self._sheet_on_disk(job.song_path, "movie")
            or self._sheet_on_disk(job.song_path, "movie_edited"),
            "query": lrclib.query_text(
                genius.get("title") or default_query(job.song_path), genius.get("artist") or ""
            ),
            "genius": genius_start(job.song_path),
        }

    @staticmethod
    def _sheet_on_disk(song: Path, kind: str) -> str:
        """The song's custom sheet of the ``kind``, or "" when it has none or it can't be read."""
        sheet = custom_sheet_file(song, kind)
        try:
            return sheet.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""
        except (OSError, UnicodeDecodeError) as e:
            logger.warning("Could not read the custom sheet %s: %s", sheet.name, e)
            return ""

    @staticmethod
    def _asr_on_disk(song: Path) -> str | None:
        """The song's YouTube auto-caption (json3 text), or None when it has none or can't be read."""
        try:
            return (song.parent / "subtitles" / f"{song.stem}{ASR_JSON3_SUFFIX}").read_text(
                encoding="utf-8"
            )
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as e:
            logger.warning("Could not read the auto-caption of %s: %s", song.name, e)
            return None

    def check_movie_slice(self, song_path: str, text: object) -> MovieSliceCheck:
        """Fit pasted movie subtitles to the song's clip, against the words already heard in it.

        The one fit the repair runs, so what it saves is never a number the page
        sent. Reads the bundle's transcribe words, the on-disk YouTube
        auto-caption and the clip's length; queues no work. A refusal is an
        answer, not an error: the returned check's :class:`SliceFit` says it.
        Raises :class:`RegenError`, with a message for the admin, for a song that
        is not a video, text that is not text or is too long, or a clip whose
        length can't be read.
        """
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        return self._fit_movie_slice(self._song_job(song_path), text)

    def _fit_movie_slice(self, job: SongJob, text: object) -> MovieSliceCheck:
        """:meth:`check_movie_slice` for a song already checked and read."""
        sheet = _pasted_text(text, "subtitles", MOVIE_SUBTITLES_MAX_CHARS)
        fit = self._fit_to_clip(job, sheet, _clip_length(job))
        return MovieSliceCheck(fit, regenerate_helps=job.bundle is not None)

    def check_lrc_timing(self, song_path: str, lrclib_id: int | None) -> LrcTimingCheck:
        """Fit an LRCLIB match's own line times to the song's clip, against the words heard in it.

        The match is the record ``lrclib_id`` (one a search listed, else LRCLIB's
        copy), or with no id the ``.lrc`` on disk. The one fit the repair runs, so
        what it saves is never a number the page sent; queues no work. A refusal
        is an answer, not an error: the returned check says it. Raises
        :class:`RegenError`, with a message for the admin, for a song that is not
        a video, a match that can't be had (none on disk, a skip marker, LRCLIB
        not returning it, no synced lyrics) or a clip whose length can't be read.
        """
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        job = self._song_job(song_path)
        return self._fit_lrc_timing(job, self._lrc_record(job.song_path, lrclib_id))

    def _fit_lrc_timing(self, job: SongJob, record: dict) -> LrcTimingCheck:
        """:meth:`check_lrc_timing` for a song already checked and read, and its match."""
        length = _clip_length(job)
        fit = self._fit_to_clip(job, lrc_to_srt(record["syncedLyrics"]), length)
        return _lrc_check(job, record, length, fit)

    def _fit_to_clip(self, job: SongJob, srt_text: str, length: float) -> SliceFit:
        """``srt_text`` fitted to the song's clip against the words already heard in it."""
        streams = heard_streams(job.bundle, self._asr_on_disk(job.song_path))
        return fit_slice(srt_text, streams, length)

    def _lrc_record(self, song: Path, lrclib_id: int | None) -> dict:
        """The LRCLIB record an LRCLIB timing uses: ``lrclib_id``, else the song's ``.lrc`` on
        disk."""
        if lrclib_id is not None:
            return self._lrclib_record(lrclib_id)
        lrc = lrclib.read_song_lrc(song)
        if lrc.state == "missing":
            raise RegenError("This song has no LRCLIB match on disk. Search for one.")
        if lrc.state == "unreadable":
            logger.warning("Could not read the LRCLIB match %s", lrclib.lrc_path(song))
            raise RegenError("Could not read this song's LRCLIB match.")
        if lrc.state == "skipped":
            raise RegenError("This song's LRCLIB match was skipped. Search for one.")
        return {**lrc.meta, "syncedLyrics": lrc.text}

    def genius_sheet_lines(self, genius_id: int) -> list[str]:
        """A Genius song's lyric lines, as they display, for scoring an LRCLIB search.

        Raises :class:`~pikaraoke.lib.genius.GeniusUnavailable` when Genius can't
        return the song.
        """
        return [item["text"] for item in parse_lyric_lines(self.genius_song(genius_id).text)]

    def video_duration(self, song_path: str) -> float | None:
        """The song's length in seconds, from its bundle or else a probe; None when unreadable."""
        return media_duration(self._song_job(song_path))

    def lrclib_candidates(self, song_path: str, sheet: list[str], query: str) -> dict:
        """LRCLIB's synced matches for the admin's search, scored against ``sheet``.

        ``sheet`` is the song's lyric lines: a Genius song's (:meth:`genius_sheet_lines`)
        or the admin's own (:func:`custom_sheet_lines`). Each candidate says how many
        of them it maps to, how far its length is from the video's, whether it is the
        record the download would pick (``best``: first in :func:`lrc_auto_pick.evaluate`'s
        order and past its bar) and whether it is the match on disk (``current``, by
        :func:`_lrc_identity`). The listed records are remembered for :meth:`repair`.

        Raises :class:`~pikaraoke.lib.lrclib.LrclibUnavailable` when LRCLIB can't be reached.
        """
        job = self._song_job(song_path)
        video_s = media_duration(job)
        records = self._search_synced(query)
        best = self._download_pick(job, records, video_s)
        on_disk = self._lrc_on_disk(song_path)
        candidates = []
        for record in records:
            cue_texts, _ = lrclib.parse_lrc_lines(record["syncedLyrics"])
            candidates.append(
                {
                    **lrclib.record_meta(record),
                    "duration_diff_s": length_gap_s(record.get("duration"), video_s),
                    "mapped": len(lrclib.map_lines_to_cues(sheet, cue_texts)),
                    "sheet_lines": len(sheet),
                    "best": record is best,
                    "current": _lrc_identity(record) == on_disk,
                    "syncedLyrics": record["syncedLyrics"],
                }
            )
        return {"video_duration_s": video_s, "candidates": candidates}

    def _download_pick(
        self, job: SongJob, records: list[dict], length: float | None
    ) -> dict | None:
        """The record the download's check would pick from ``records``, None when none passes
        or the clip's length is unknown."""
        if not length:
            return None
        streams = heard_streams(job.bundle, self._asr_on_disk(job.song_path))
        entries = lrc_auto_pick.evaluate(records, streams, length)
        return entries[0].record if entries and entries[0].passes else None

    def lrc_timing_candidates(self, song_path: str, query: str) -> dict:
        """LRCLIB's synced matches for the admin's search, each fitted as Check fit fits it.

        The candidates come in the download's pick order (:func:`lrc_auto_pick.evaluate`): the
        records that pass the bar first, then the rest in LRCLIB's order, and ``best`` marks
        the first when it passes. Each carries its :class:`LrcTimingCheck` as ``check``, so a
        row says what Check fit would say. ``current`` marks a record that is the song's ``.lrc``
        on disk, same id and same timing, so Check fit on either gives the same verdict (the
        length line can differ by a second: the file keeps whole seconds). The listed records
        are remembered for :meth:`repair`.

        Raises :class:`RegenError`, with a message for the admin, for a song that is not a
        video or a clip whose length can't be read, and
        :class:`~pikaraoke.lib.lrclib.LrclibUnavailable` when LRCLIB can't be reached.
        """
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        job = self._song_job(song_path)
        length = _clip_length(job)
        streams = heard_streams(job.bundle, self._asr_on_disk(job.song_path))
        entries = lrc_auto_pick.evaluate(self._search_synced(query), streams, length)
        on_disk = self._lrc_on_disk(song_path)
        candidates = []
        for rank, entry in enumerate(entries):
            record = entry.record
            check = _lrc_check(job, record, length, entry.fit)
            candidates.append(
                {
                    **check.record,
                    "duration_diff_s": check.gap_s,
                    "best": rank == 0 and entry.passes,
                    "current": _lrc_identity(record) == on_disk,
                    "syncedLyrics": record["syncedLyrics"],
                    "check": check,
                }
            )
        return {"video_duration_s": length, "candidates": candidates}

    def _search_synced(self, query: str) -> list[dict]:
        """LRCLIB's records with synced lyrics for ``query``, remembered for :meth:`repair`."""
        records = [r for r in lrclib.search_query(query) if r.get("syncedLyrics")]
        with self._lrclib_lock:
            for record in records:
                # Only an integer id can come back in a repair request.
                if isinstance(record.get("id"), int):
                    _remember(self._lrclib_records, record["id"], record, LRCLIB_CACHE_SIZE)
        return records

    @staticmethod
    def _lrc_on_disk(song_path: str) -> tuple[object, str] | None:
        """The song's LRCLIB match on disk as :func:`_lrc_identity` gives it, None when it has
        none or the file names no record."""
        lrc = lrclib.read_song_lrc(Path(song_path))
        if lrc.state != "match" or lrc.meta.get("id") is None:
            return None
        return lrc.meta["id"], _lrc_timing_key(lrc.text)

    def repair(
        self,
        song_path: str,
        source: str,
        genius_id: int | None = None,
        lrclib_id: int | None = None,
        lrclib_skip: bool = False,
        text: object = None,
        lyrics_lrclib_id: object = None,
        edited: bool = False,
        language: object = None,
    ) -> None:
        """Queue a regen that replaces the song's lyric pick.

        ``source`` is ``caption`` (the video's YouTube caption), ``genius`` (the
        Genius song ``genius_id``), ``custom`` (the admin's own lyrics, ``text``;
        the run saves them as the song's sheet), ``movie`` (movie subtitles
        pasted as ``text``: fitted again here by :meth:`check_movie_slice`, and
        only a fit is queued, with the corrected slice as the song's sheet),
        ``lrclib`` (an LRCLIB match's own line times, the record ``lrclib_id`` or
        the ``.lrc`` on disk: fitted again here by :meth:`check_lrc_timing`, and
        only a fit is queued, with the fitted lines as the song's sheet; a record
        given by id becomes the song's ``.lrc``). For
        Genius and custom the LRCLIB match is the record
        ``lrclib_id``, or none at all with ``lrclib_skip`` (which wins over an
        id); with neither, the automatic rule applies. A ``custom`` sheet picked from an
        LRCLIB record's text says so with ``lyrics_lrclib_id`` (not the timing match
        above), and ``edited`` once the admin has changed that text; both are recorded in
        the bundle and kept by every replay of the sheet. A Chinese ``language`` is stored on
        the song with the repair, and put back if the repair can't be queued. The song's files
        are backed up first, and the run wipes its old outputs. Raises :class:`RegenError`,
        with a message for the admin, when the song can't be queued; nothing has changed on disk
        by then. The Processing row reads "Process" for a song with no karaoke yet (a pick on a
        fresh download).
        """
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        if self.is_busy(song_path):
            raise RegenError(BUSY_MESSAGE)
        if language is not None and language not in LANGUAGES:
            raise RegenError("Pick Mandarin or Cantonese.")
        job = self._song_job(song_path)
        if source == "caption":
            job.plan = self._caption_plan(job)
        elif source == "genius":
            job.plan = self._genius_plan(genius_id, lrclib_id, lrclib_skip)
        elif source == "custom":
            job.plan = self._custom_repair_plan(
                job.song_path, text, lrclib_id, lrclib_skip, lyrics_lrclib_id, edited
            )
        elif source == "movie":
            job.plan = self._movie_repair_plan(job, text)
        elif source == "lrclib":
            job.plan = self._lrc_repair_plan(job, lrclib_id)
        else:
            raise RegenError("Unknown lyric source.")
        job.replaces_custom = source not in SHEETS
        with self._language_stored(song_path, language):
            self._queue(
                job, reset=True, label="Repair" if self._is_processed(song_path) else "Process"
            )

    @contextmanager
    def _language_stored(self, song_path: str, language: str | None) -> Iterator[None]:
        """Store a picked Chinese ``language`` on the song, and start its model's download,
        for a block that queues the song; the song's previous language is put back if the
        block fails. None stores nothing."""
        if language is None:
            yield
            return
        previous = self._song_manager.get_language(song_path)
        self._song_manager.set_language(song_path, language)
        chinese_models.request_download(language)
        try:
            yield
        except (RegenError, OSError):
            self._song_manager.set_language(song_path, previous)
            raise

    def can_edit_words(self, song_path: str) -> bool:
        """Whether the song's next regenerate replays a cue sheet, so its words can be edited.

        Reads no sheet, so a page can ask on every view; :meth:`word_sheet` is the one
        that finds out whether the sheet can be read.
        """
        return self._cue_plan(self._regen_job(song_path)) is not None

    def word_sheet(self, song_path: str) -> WordSheet:
        """The cue sheet the song's next regenerate reads, as an edit sees it.

        Raises :class:`RegenError`, with a message for the admin, for a song that
        :meth:`can_edit_words` refuses and for a sheet that can't be read or holds no
        lyric lines once cleaned (logged). The lines carry the groups the song shows as
        backing vocals, when its sheet is one whose regen reads them.
        """
        job = self._regen_job(song_path)
        found = self._cue_plan(job)
        if found is None:
            raise RegenError(
                "This song isn't timed from a caption or subtitles, so its words can't be "
                "edited here."
            )
        plan, kind = found
        origin = plan.seed.get("lyrics_origin")
        try:
            lines, spans = sheet_rows(
                plan.lyrics_path.read_text(encoding="utf-8"), origin, job.bundle
            )
        except (OSError, ValueError, OverflowError, srt.SRTParseError) as e:
            logger.warning("Could not read the cue sheet %s: %s", plan.lyrics_path.name, e)
            raise RegenError(UNREADABLE_SHEET_MESSAGE) from e
        if not lines:
            logger.warning("The cue sheet %s holds no lyric lines", plan.lyrics_path.name)
            raise RegenError(UNREADABLE_SHEET_MESSAGE)
        return WordSheet(
            kind=kind,
            lines=lines,
            spans=spans,
            edited=is_edited(plan.lyrics_path),
            keeps_groups=origin in ORIGINS,
        )

    @staticmethod
    def _cue_plan(job: SongJob | None) -> tuple[Plan, str] | None:
        """The plan the job's song runs on its next regenerate and the kind an edit of it saves
        as, or None.

        None unless that run replays an SRT through the cue route: a YouTube caption,
        movie subtitles, an LRCLIB match, or the edited sheet of one of those (whose
        kind a second edit keeps); the plan's origin says which.
        """
        plan = job.plan if job else None
        if plan is None or plan.kind != "seed" or plan.lyrics_path is None:
            return None
        kind = edited_kind(plan.seed.get("lyrics_origin"))
        return (plan, kind) if kind else None

    def edit_words(self, song_path: str, original: object, lines: object) -> None:
        """Queue a regen that replaces the words of the song's cue sheet, keeping line times.

        ``original`` is the lines the admin's page opened with and ``lines`` its boxes
        (see :func:`~pikaraoke.lib.word_edit.edited_srt`, which refuses a stale or
        unusable save). The edit is saved as the song's edited sheet of the same
        source, which replaces that source's own sheet. The source is unchanged, so the
        run keeps the caption in ``subtitles/``. The song's files are backed up
        first. Raises :class:`RegenError`, with a message for the admin, when the edit
        can't be queued; nothing has changed on disk by then.
        """
        if not self.is_video(song_path):
            raise RegenError("Lyrics tools work on video songs only.")
        if self.is_busy(song_path):
            raise RegenError(BUSY_MESSAGE)
        sheet = self.word_sheet(song_path)
        text = edited_srt(sheet, original, lines)
        job = self._song_job(song_path)
        job.plan = sheet_plan(job.song_path, sheet.kind, text)
        self._queue(job, reset=False, label="Edit words", keeps_pin=True)

    def open_run(self, mode: str) -> None:
        """Open a bulk run (``stale``, ``all`` or ``reset``) over the library's video songs.

        A background thread then measures the YouTube caption of each song that
        needs it (:meth:`_check_captions`). Raises :class:`RegenError` when a
        run is already open or the mode has no songs.
        """
        if mode not in RUN_LABELS:
            raise RegenError("Unknown run.")
        with self._state_lock:
            if self._run is not None:
                raise RegenError("A run is already open.")
            rows = self.songs_in_list("behind" if mode == "stale" else "all")
            # A stale run leaves a pinned song out, but says so.
            restored = (
                sum(s.older_code for _path, s in self.songs_in_list("restored"))
                if mode == "stale"
                else 0
            )
            if not rows:
                if restored:
                    raise RegenError(
                        f"No songs are behind; {restored} restored "
                        f"{'song is' if restored == 1 else 'songs are'} left out."
                    )
                raise RegenError("There are no songs for this run.")
            self._run = _Run(
                mode, {path: self._entry(path, status) for path, status in rows}, restored
            )
            self._save()
            self._start_checks()

    def run_view(self) -> dict | None:
        """The open run for its pages, or None.

        ``songs`` are in list order, each with its ``group``: ``checking``
        (caption not measured yet), ``needs_pick``, ``genius`` (a pick or a
        keep), ``caption``, ``reuse`` or ``skip``. A song with
        ``needs_pick`` true is one a pick decides, whether or not it has one
        yet; ``to_pick`` counts those songs and ``picked`` the ones already
        picked. ``failed`` counts the songs with no pick whose caption check
        couldn't run (:meth:`recheck_captions`). ``now`` is the lyric source the
        song has today, in raw parts for the route to put in words.
        """
        with self._state_lock:
            run = self._run
            if run is None:
                return None
            songs = [self._song_view(run, path, e) for path, e in run.entries.items()]
            checkable = [e for e in run.entries.values() if run.needs_check(e)]
            deciding = [e for e in run.entries.values() if run.undecided_group(e) == "needs_pick"]
            return {
                "mode": run.mode,
                "checking": any(s["group"] == "checking" for s in songs),
                "to_check": len(checkable),
                "checked": sum(e.check is not None for e in checkable),
                "to_pick": len(deciding),
                "picked": sum(e.pick is not None for e in deciding),
                "failed": sum(e.check_failed for e in run.entries.values()),
                "restored": run.restored,
                "queueable": sum(s["group"] != "skip" for s in songs),
                "songs": songs,
            }

    def save_pick(self, song_path: str, pick: dict) -> None:
        """Record the admin's pick for a song that needs one, replacing an earlier pick.

        ``pick`` is ``{"kind": "genius", "genius_id", "title", "artist"}`` (a
        Genius hit), ``{"kind": "keep"}`` (the Genius song the bundle records)
        or ``{"kind": "skip"}`` (left out of this run). Raises :class:`RegenError` for anything
        else.
        """
        with self._state_lock:
            run = self._open_run()
            entry = run.entries.get(song_path)
            if entry is None:
                raise RegenError("That song isn't in this run.")
            group = run.undecided_group(entry)
            if group == "checking":
                raise RegenError("That song's caption is still being checked.")
            if group != "needs_pick":
                raise RegenError("That song doesn't need a pick.")
            entry.pick = self._valid_pick(entry, pick)
            self._save()

    def keep_all(self) -> int:
        """Keep the recorded Genius song for every song that needs a pick and has none yet.

        Returns how many songs were picked; a song whose bundle records no
        Genius song is left for the admin.
        """
        with self._state_lock:
            run = self._open_run()
            kept = 0
            for entry in run.entries.values():
                if (
                    run.undecided_group(entry) == "needs_pick"
                    and entry.pick is None
                    and entry.genius_id is not None
                ):
                    entry.pick = {"kind": "keep", "genius_id": entry.genius_id}
                    kept += 1
            if kept:
                self._save()
            return kept

    def recheck_captions(self) -> int:
        """Check again every song with no pick whose caption check couldn't run.

        Returns how many songs are checked again. Raises :class:`RegenError`
        while captions are being checked, or when no such song is left.
        """
        with self._state_lock:
            run = self._open_run()
            # A checker still alive is about to end; a second one would check songs twice.
            checker_alive = self._checker is not None and self._checker.is_alive()
            if run.unchecked() is not None or checker_alive:
                raise RegenError("Captions are still being checked.")
            failed = [e for e in run.entries.values() if e.check_failed]
            if not failed:
                raise RegenError("No caption check failed.")
            for entry in failed:
                entry.check = None
            self._save()
            self._start_checks()
            return len(failed)

    def discard_run(self) -> None:
        """Close the open run with its picks (a caption check in flight stops at its next song)."""
        with self._state_lock:
            if self._run is not None:
                self._run.closed.set()
                self._run = None
                self._save()

    def queue_run(self) -> dict:
        """Queue the open run: one backup of the library's lyric folders, then a job per song.

        Skipped songs are dropped and a song already waiting or running is set
        aside. Returns ``{"queued", "busy", "backup"}`` (the backup folder's
        name, None when nothing was copied) and closes the run. Raises
        :class:`RegenError`, with the run left open and nothing changed on
        disk, while captions are still being checked, a song still needs a pick,
        or a song can no longer be queued the way the preview said.
        """
        with self._state_lock:
            run = self._open_run()
            groups = {run.group(entry) for entry in run.entries.values()}
            if "checking" in groups:
                raise RegenError("Captions are still being checked.")
            if "needs_pick" in groups:
                raise RegenError("Pick lyrics for every song first.")
            jobs = [(path, self._run_job(run, path, e)) for path, e in run.entries.items()]
            waiting = [(p, j) for p, j in jobs if j is not None and not self.is_busy(p)]
            busy = sum(job is not None for _path, job in jobs) - len(waiting)
            if not waiting:
                raise RegenError("Nothing to queue: every song is skipped or already waiting.")
            try:
                backup = backup_text_folders(self._folder)
            except OSError as e:
                logger.error("Backup before queueing the run failed: %s", e)
                raise RegenError(f"Could not back up the lyric files: {e}") from e
            queued = 0
            for _path, job in waiting:
                regen = RegenJob(job, reset=run.mode == "reset", label=RUN_LABELS[run.mode])
                if self._processing.enqueue_regen(regen):
                    queued += 1
                else:
                    busy += 1
            run.closed.set()
            self._run = None
            self._save()
        return {"queued": queued, "busy": busy, "backup": backup.name if backup else None}

    def on_song_downloaded(self, song_path: str) -> None:
        """Queue a fresh download for processing, or list it as needing a lyrics pick (D6).

        Wired after the pipeline tracker, which hears the same event first and
        gives its row the song path. A video queued from a playlist is listed
        with that source. A language the download dialog picked is stored on the
        song's row before anything else is decided.
        """
        video_id = extract_video_id(song_path)
        with self._state_lock:
            source = "playlist" if video_id in self._playlist_ids else "download"
            self._playlist_ids.discard(video_id)
            playlist_language = self._playlist_languages.pop(video_id, None)
        self._store_picked_language(song_path, video_id, playlist_language)
        self._check_download(song_path, source)

    def _store_picked_language(
        self, song_path: str, video_id: str | None, playlist_language: str | None
    ) -> None:
        """Copy the language picked before the download to the song's row.

        The download dialog carries it in the choice file; a playlist add holds it in memory.
        """
        choice = read_choice(video_id) if video_id else None
        language = (choice.get("language") if choice else None) or playlist_language
        if language in LANGUAGES:
            self._song_manager.set_language(song_path, language)

    def _check_download(self, song_path: str, source: str) -> bool:
        """Queue a song for processing, or list it as needing a lyrics pick; True when queued.

        A song needs no pick when the search page's picker chose Genius lyrics,
        when the caption it has passes the length gate (a
        picker choice of the caption included), or when its title is blocked
        (the queue skips it). This is the download handler's boundary: a check
        that fails queues the song as the app did before the check existed.
        """
        video_id = extract_video_id(song_path)
        try:
            reason = self._pick_reason(song_path, video_id)
        except Exception:  # a failed check must not lose the queue add
            logger.exception("Lyrics check of %s failed; processing it", Path(song_path).name)
            reason = None
        if reason is None:
            self._processing.enqueue(song_path)
            return True
        self._list_for_pick(song_path, reason, source)
        self._events.emit("needs_pick", song_path)
        return False

    def _list_for_pick(self, song_path: str, reason: str, source: str) -> None:
        """Add a song to the needs-a-pick list (a song already listed is replaced)."""
        with self._state_lock:
            self._needs_pick[song_path] = _NeedsPick(song_path, reason, source, time.time())
            self._save()
        logger.info("%s needs a lyrics pick (%s)", Path(song_path).name, reason)

    def _on_pick_needed(self, song_path: str, reason: str) -> None:
        """A job stopped for a lyrics pick: list its song, keeping the source it was listed from.

        A song not listed yet came from a download, or from a regen when it is already processed.
        """
        with self._state_lock:
            listed = self._needs_pick.get(song_path)
        if listed is not None:
            source = listed.source
        elif self._is_processed(song_path):
            source = "library"
        else:
            source = "download"
        self._list_for_pick(song_path, reason, source)
        self._events.emit("needs_pick", song_path)

    def start_chinese_check(self) -> None:
        """List processed songs with Chinese lyrics and no language, once per app start.

        Each is listed with reason ``chinese`` and source ``library``; nothing is queued,
        and no ``needs_pick`` event goes out (the song plays as before until it is picked).
        """
        if self._chinese_checked.is_set():
            return
        self._chinese_checked.set()
        threading.Thread(target=self._list_chinese_songs, name="chinese-check", daemon=True).start()

    def _list_chinese_songs(self) -> None:
        listed = 0
        for song, _status in self._library_songs(lambda status: status.chinese_lyrics):
            if self._song_manager.get_language(song) is not None:
                continue
            with self._state_lock:
                if song in self._needs_pick:
                    continue
            self._list_for_pick(song, "chinese", "library")
            listed += 1
        logger.info("Chinese check: %d processed song(s) listed for a language pick", listed)

    def pick_lyrics(self, song_path: str, pick: object) -> None:
        """Record the admin's lyrics pick for a listed song and queue it.

        ``pick`` is ``{"kind": "genius", "genius_id": id}`` or ``{"kind":
        "custom", "text": lyrics}``, each with an optional ``"language"``; custom lyrics
        taken from an LRCLIB record add ``"lyrics_lrclib_id"`` and ``"edited"`` (see
        :meth:`repair`). A Genius
        pick is written as the choice file the search page's picker writes, so the
        pipeline's lyrics stage does the rest (LRCLIB included). A custom pick is
        queued as a custom repair, processed song or fresh download alike, so the
        run saves the sheet and puts the song's files back if it fails. The song
        stays listed, as picked, while it waits or runs, and is dropped when it
        finishes; if its job ends some other way it can be picked again.

        A Chinese song (see :meth:`_is_chinese_entry`), and any song given Chinese
        custom lyrics, needs a ``"language"`` (``zh`` or ``yue``). The language is
        stored on the song, and ignored with custom lyrics when neither they nor the song
        are Chinese (the page offers it for any Han character, kanji included); a song
        already processed, or with no video ID, is repaired with the Genius pick instead of
        queued as a download.
        Raises :class:`RegenError`, with a message for the admin, when nothing was queued.
        """
        kind = pick.get("kind") if isinstance(pick, dict) else None
        if kind == "genius":
            if not is_whole_number(pick.get("genius_id")):
                raise RegenError("Pick a Genius song first.")
            chinese_text = False
        elif kind == "custom":
            chinese_text = is_chinese_text("\n".join(custom_sheet_lines(pick.get("text"))))
        else:
            raise RegenError("Unknown pick.")
        language = pick.get("language")
        if language is not None and language not in LANGUAGES:
            raise RegenError("Pick Mandarin or Cantonese.")
        with self._state_lock:
            entry = self._needs_pick.get(song_path)
            if entry is None:
                raise RegenError("That song isn't waiting for a pick.")
            if self._is_picked(entry):
                raise RegenError("That song is already waiting or processing.")
            chinese_entry = self._is_chinese_entry(entry)
            if language is None:
                if chinese_entry:
                    raise RegenError("Pick Mandarin or Cantonese.")
                if chinese_text:
                    raise RegenError("These lyrics are Chinese: pick Mandarin or Cantonese.")
            elif kind == "custom" and not (chinese_entry or chinese_text):
                language = None
            entry.picking = True
        try:
            with self._language_stored(song_path, language):
                self._queue_pick(song_path, pick)
        except OSError as e:
            logger.error("Could not save the lyrics pick for %s: %s", Path(song_path).name, e)
            raise RegenError("Could not save that pick.") from e
        finally:
            with self._state_lock:
                entry.picking = False

    def _queue_pick(self, song_path: str, pick: dict) -> None:
        """Queue a validated pick: a custom one as a repair, a Genius one by song state."""
        video_id = extract_video_id(song_path)
        if pick["kind"] == "custom":
            self.repair(
                song_path,
                "custom",
                text=pick["text"],
                lyrics_lrclib_id=pick.get("lyrics_lrclib_id"),
                edited=pick.get("edited") is True,
            )
            # A failed Genius pick leaves its choice, which a later download would read. Dropped
            # only once queued, so a refused pick keeps it; the custom run never reads it.
            if video_id is not None:
                delete_choice(video_id)
        elif video_id is None or self._is_processed(song_path):
            # A choice file is keyed by the video ID: a song without one is repaired instead.
            self.repair(song_path, "genius", genius_id=pick["genius_id"])
        else:
            write_choice(video_id, {"genius_id": pick["genius_id"]})
            self._processing.enqueue(song_path)

    @staticmethod
    def _is_processed(song_path: str) -> bool:
        """Whether a song has karaoke made: by its files, since a scanned-in song's state
        reads ``skipped`` whatever it has."""
        return file_status(Path(song_path)) != NOT_PROCESSED

    def _is_chinese_entry(self, entry: _NeedsPick) -> bool:
        """Whether a listed song's pick is a Chinese one: it waits for a language, or its name
        says so.

        The name is the library's file name, which the YouTube title became.
        """
        return entry.reason == "chinese" or title_triggers(
            self._song_manager.filename_from_path(entry.song), None
        )

    def pick_reason(self, song_path: str) -> str | None:
        """Why a song waits for a lyrics pick, or None when it is not listed."""
        with self._state_lock:
            entry = self._needs_pick.get(song_path)
            return entry.reason if entry is not None else None

    def needs_pick_view(self) -> dict:
        """The needs-a-pick list for its page, shaped like :meth:`run_view` for the pick pass.

        Songs are oldest first. ``now`` holds the song's ``source`` and
        ``reason`` in raw parts for the route to put in words; a song already
        picked carries a ``pick``.
        """
        with self._state_lock:
            entries = sorted(self._needs_pick.values(), key=lambda entry: entry.added_at)
            songs = [
                {
                    "song": entry.song,
                    "title": self._song_manager.filename_from_path(entry.song),
                    "needs_pick": True,
                    "now": {"source": entry.source, "reason": entry.reason},
                    "chinese": self._is_chinese_entry(entry),
                    "language": self._song_manager.get_language(entry.song),
                    **genius_start(Path(entry.song)),
                    "lrclib": lrclib_lyrics_start(file_title(Path(entry.song))),
                    "poor": False,
                    "genius_id": None,  # no current pick to keep
                    "caption": None,
                    "pick": {"kind": "queued"} if self._is_picked(entry) else None,
                }
                for entry in entries
            ]
        picked = sum(song["pick"] is not None for song in songs)
        return {"to_pick": len(songs), "picked": picked, "songs": songs}

    def check_playlist(self, url: str) -> dict:
        """Read a YouTube playlist and compare it with the library (D13).

        Returns ``{"title", "videos", "groups"}``; each video has its ``id``,
        ``title``, ``channel`` and ``duration`` (seconds; either may be missing),
        ``chinese`` (it looks like a Chinese song, so adding it asks its language)
        and ``status``: ``new``, ``not_processed`` (downloaded earlier and never
        processed; it carries its ``song`` path as the library spells it),
        ``waiting`` (still downloading, or unprocessed but already queued for
        processing or listed for a pick) or ``in_library``. ``groups`` lists the
        new videos that look like each other or like a library song (see
        :meth:`_similar_groups`). Raises :class:`RegenError`, with a message for
        the admin, for a link that isn't a playlist and for one that can't be
        read.
        """
        url = url.strip() if isinstance(url, str) else ""
        link = classify_url(url)
        if link is None:
            raise RegenError(PLAYLIST_NOT_A_LINK)
        kind, target = link
        if kind == "video":
            in_list = "list" in parse_qs(urlparse(url).query)
            raise RegenError(PLAYLIST_VIDEO_IN_LIST if in_list else PLAYLIST_ONE_VIDEO)
        try:
            playlist = read_playlist(target)
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            logger.warning("Could not read playlist %s: %s", target, e)
            raise RegenError(PLAYLIST_UNREADABLE) from e
        files = library_files(self._folder)
        spelling = {Path(path): path for path in self._song_manager.songs}
        downloading = self._downloading_ids()
        videos = []
        seen = set()
        for video in playlist.videos:
            if video.id in seen:
                continue  # a playlist can hold a video twice
            seen.add(video.id)
            path = files.get(video.id)
            song = spelling.get(path) if path is not None else None
            if path is None:
                status = "waiting" if video.id in downloading else "new"
            elif song is not None and file_status(path) == NOT_PROCESSED:
                status = "waiting" if self._is_taken(song) else "not_processed"
            else:
                status = "in_library"
            videos.append(
                {
                    "id": video.id,
                    "title": video.title,
                    "channel": video.channel,
                    "duration": video.duration,
                    "status": status,
                    "song": song if status == "not_processed" else None,
                    "chinese": title_triggers(video.title, video.channel),
                }
            )
        return {
            "title": playlist.title,
            "videos": videos,
            "groups": self._similar_groups(videos),
        }

    def find_official(self, title: object) -> list[dict]:
        """The official uploads of a playlist video's song, for the admin to use in its place.

        One YouTube search, ranked as the search page ranks it: the first three uploads that get
        an Official badge, in that order. Only the first page is read, as the ranking's vote is
        measured on it. Each is ``id``, ``title``, ``channel``, ``duration`` ("M:SS" or ""),
        ``kind`` and ``in_library``; an empty list means the page holds none. Raises
        :class:`RegenError` for a title that is not text and for a search that fails.
        """
        title = pick_text(title)
        if not title:
            raise RegenError(FIND_NOT_A_TITLE)
        query = song_query(title)
        try:
            results = get_search_results(query, FIRST_PAGE)
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            logger.warning("Could not search YouTube for %r: %s", query, e)
            raise RegenError(FIND_UNSEARCHABLE) from e
        videos = only_videos(results)
        ranked = official_first(videos, query, read_first_page(videos, query))
        badged = [(result, kind) for result, kind in ranked if kind][:OFFICIAL_LISTED]
        files = library_files(self._folder)
        return [
            {
                "id": result.id,
                "title": result.title,
                "channel": result.channel,
                "duration": result.duration,
                "kind": kind,
                "in_library": result.id in files,
            }
            for result, kind in badged
        ]

    def _similar_groups(self, videos: list[dict]) -> list[dict]:
        """Groups of new videos that look like each other or like a song already in the library.

        Each group has the shared ``part`` that heads it, its new video ``videos``
        (ids, in playlist order) and the library ``songs`` it resembles (``song``
        path and ``title``). Only new videos are grouped; a video already in the
        library shows up as one of the ``songs`` instead. Title-only, so it
        flags and never decides.
        """
        new = [video for video in videos if video["status"] == "new"]
        library = SongIndex.from_songs(self._song_manager.songs)
        return [
            {
                "part": group.part,
                "videos": [new[i]["id"] for i in group.titles],
                "songs": [
                    {"song": path, "title": self._song_manager.filename_from_path(path)}
                    for path in group.songs
                ],
            }
            for group in similar_groups([video["title"] for video in new], library)
        ]

    def add_playlist(self, videos: object, unprocessed: object) -> dict:
        """Download the chosen playlist videos and process the chosen unprocessed songs (D13).

        ``videos`` is a list of ``{"id", "title", "language"?}`` (``language``, ``zh`` or
        ``yue``, for a Chinese song: kept until its download lands); ``unprocessed`` is a list of
        library song paths. A video already in the library or already waiting
        to download is left out, and so is a song that is busy, listed for a
        pick, or no longer unprocessed. Returns ``{"downloads", "processing",
        "listed"}``: the videos queued to download, the songs queued for
        processing, and the songs the caption check listed for a lyrics pick.
        Raises :class:`RegenError` for a request that isn't lists or names a language that
        isn't one.
        """
        if not isinstance(videos, list) or not isinstance(unprocessed, list):
            raise RegenError("Not a playlist selection.")
        if any(
            isinstance(video, dict) and video.get("language") not in (None, *LANGUAGES)
            for video in videos
        ):
            raise RegenError("Pick Mandarin or Cantonese.")  # before anything is queued
        in_library = library_files(self._folder)
        waiting = self._downloading_ids()
        downloads = 0
        for video in videos:
            video_id = video.get("id") if isinstance(video, dict) else None
            url = watch_url(video_id)
            if not is_video_id(video_id) or video_id in in_library or video_id in waiting:
                continue
            language = video.get("language")
            waiting.add(video_id)
            with self._state_lock:
                self._playlist_ids.add(video_id)
                if language is None:
                    self._playlist_languages.pop(video_id, None)
                else:
                    self._playlist_languages[video_id] = language
            if language is not None:
                chinese_models.request_download(language)
            self._download_manager.queue_download(
                url, user=PLAYLIST_USER, title=pick_text(video.get("title")) or None
            )
            downloads += 1
        processing = listed = 0
        for song_path in unprocessed:
            if not self._is_unprocessed(song_path):
                continue
            if self._check_download(song_path, "playlist"):
                processing += 1
            else:
                listed += 1
        return {"downloads": downloads, "processing": processing, "listed": listed}

    def _downloading_ids(self) -> set[str]:
        """The video IDs waiting to download or downloading now, whatever form their link took."""
        urls = [job["video_url"] for job in list(self._download_manager.pending_downloads)]
        urls.append(self._download_manager.active_url)
        return {video_id for url in urls if url and (video_id := video_id_from_url(url))}

    def _is_unprocessed(self, song_path: object) -> bool:
        """Whether a playlist's song is in the library, never processed, and free to take.

        The add uses this; the playlist page applies the same rule, with its one
        disk check, through :meth:`_is_taken`.
        """
        return (
            isinstance(song_path, str)
            and song_path in self._song_manager.songs
            and not self._is_taken(song_path)
            and file_status(Path(song_path)) == NOT_PROCESSED
        )

    def _is_taken(self, song_path: str) -> bool:
        """Whether a song is already listed for a pick, or queued or running for processing."""
        with self._state_lock:
            listed = song_path in self._needs_pick
        return listed or self.is_busy(song_path)

    def _pick_reason(self, song_path: str, video_id: str | None) -> str | None:
        """Why this download needs a lyrics pick before processing, or None when it doesn't.

        A song with a language set needs a Genius pick, even when its caption passes the gate.
        The gate deletes a caption too sparse to be lyrics. A check that fails
        raises; :meth:`_check_download` is where that is caught.
        """
        if (
            video_id is None
            or not self.is_video(song_path)
            or self._processing.is_blocked(song_path)
        ):
            return None
        choice = read_choice(video_id)
        if self._song_manager.get_language(song_path):
            # A Chinese song is timed from Genius lyrics only, whatever its caption says.
            return (
                None if choice and ("genius_id" in choice or "lrclib_id" in choice) else "chinese"
            )
        if choice is not None and "genius_id" in choice:
            return None
        job = SongJob(Path(song_path), bundle=None, stale_reason="downloaded")
        had_caption = find_local_srt(job.song_path) is not None
        if gate_on_disk_caption(job):
            return None
        return "sparse_caption" if had_caption else "no_caption"

    def _on_song_deleted(self, song_path: str) -> None:
        self._forget_needs_pick(song_path)
        self._leave_run(song_path)

    def _leave_run(self, song_path: str) -> None:
        """Drop a song from the open run: it was deleted or restored, or a repair queued its pick.

        Left in, the run would queue its old path, replay a pick the repair replaced, or
        regenerate a song the admin just pinned to a version.
        """
        with self._state_lock:
            if self._run is not None and self._run.entries.pop(song_path, None) is not None:
                self._save()

    def _forget_needs_pick(self, song_path: str) -> None:
        """Drop a song from the needs-a-pick list: deleted, finished processing, or skipped."""
        with self._state_lock:
            if self._needs_pick.pop(song_path, None) is not None:
                self._save()

    def _is_picked(self, entry: _NeedsPick) -> bool:
        """Whether the song's pick is being queued, or its job waits or runs.

        The queue is the one source for that, so a job cancelled while it waits,
        or failed, leaves the song to pick again. The caller holds the state lock.
        """
        return entry.picking or self.is_busy(entry.song)

    def _on_processing_complete(self, data: dict) -> None:
        self._forget_needs_pick(data["song_path"])

    def _on_download_cancelled(self, data: dict) -> None:
        """A download was cancelled: forget it came from a playlist, and its language.

        A failed download keeps them, for its retry.
        """
        link = classify_url(data["url"])
        if link is not None and link[0] == "video":
            self.forget_playlist(link[1])

    def forget_playlist(self, video_id: str | None) -> None:
        """Drop a video's playlist source and language: left behind, both would attach to a
        later download of it that is not the playlist's.
        """
        with self._state_lock:
            self._playlist_ids.discard(video_id)
            self._playlist_languages.pop(video_id, None)

    @staticmethod
    def _caption_plan(job: SongJob) -> Plan:
        """The plan that fetches the video's caption; only a song with a YouTube ID has one."""
        plan = fetch_or_prompt_plan(job.song_path)
        if plan.kind != "fetch":
            raise RegenError("This song has no YouTube ID.")
        return plan

    def _genius_plan(self, genius_id: int | None, lrclib_id: int | None, lrclib_skip: bool) -> Plan:
        if genius_id is None:
            raise RegenError("Pick a Genius song first.")
        try:
            self.genius_song(genius_id)
        except GeniusUnavailable as e:
            logger.warning("Genius pick %s refused: %s", genius_id, e)
            raise RegenError("Genius didn't return that song's lyrics. Try again.") from e
        plan = Plan(kind="sidecar", genius_id=genius_id, label="genius pick")
        self._apply_lrclib_pick(plan, lrclib_id, lrclib_skip)
        return plan

    def _custom_repair_plan(
        self,
        song: Path,
        text: object,
        lrclib_id: int | None,
        lrclib_skip: bool,
        lyrics_lrclib_id: object,
        edited: bool,
    ) -> Plan:
        sheet, _lines = checked_custom_sheet(text)  # refuses an unusable sheet before any fetch
        plan = sheet_plan(song, "custom", sheet)
        if lyrics_lrclib_id is not None:
            if not is_whole_number(lyrics_lrclib_id):
                raise RegenError("The LRCLIB record must be a number.")
            plan.seed["lrclib_lyrics"] = {"id": lyrics_lrclib_id, "edited": bool(edited)}
        self._apply_lrclib_pick(plan, lrclib_id, lrclib_skip)
        return plan

    def _movie_repair_plan(self, job: SongJob, text: object) -> Plan:
        """The plan that saves the pasted subtitles, clip-timed, as the song's sheet; a fit only."""
        check = self._fit_movie_slice(job, text)
        if check.fit.status != FITS:
            raise MovieSliceRefused(check)
        return sheet_plan(job.song_path, "movie", check.fit.srt)

    def _lrc_repair_plan(self, job: SongJob, lrclib_id: int | None) -> Plan:
        """The plan that saves the LRCLIB match's lines, fitted to the clip, as the song's sheet.

        Only a fit is saved, whatever the match's length or the download's bar says. The match
        is read once, so the lines that were fitted are the ones saved and, for a record given
        by id, the ``.lrc`` the run writes.
        """
        record = self._lrc_record(job.song_path, lrclib_id)
        check = self._fit_lrc_timing(job, record)
        if check.fit.status != FITS:
            raise LrcTimingRefused(check)
        plan = sheet_plan(job.song_path, "lrclib", check.fit.srt)
        if lrclib_id is not None:
            plan.lrclib_record = record
        return plan

    def _lrclib_record(self, lrclib_id: int) -> dict:
        """The record ``lrclib_id`` with its synced lyrics.

        The one a search listed; after a restart, LRCLIB's copy.
        """
        with self._lrclib_lock:
            record = self._lrclib_records.get(lrclib_id)
        if record is None:
            record = lrclib.get_record(lrclib_id)
        if record is None:
            raise RegenError("LRCLIB didn't return that match. Try again.")
        if not record.get("syncedLyrics"):
            raise RegenError("That LRCLIB match has no synced lyrics.")
        return record

    def _apply_lrclib_pick(self, plan: Plan, lrclib_id: int | None, lrclib_skip: bool) -> None:
        """Put the admin's LRCLIB choice on ``plan``: no match, or the record ``lrclib_id``."""
        if lrclib_skip:
            plan.lrclib_skip = True
        elif lrclib_id is not None:
            plan.lrclib_record = self._lrclib_record(lrclib_id)

    def _queue(self, job: SongJob, *, reset: bool, label: str, keeps_pin: bool = False) -> None:
        """Back up the song's files, then queue its regen job."""
        song = job.song_path
        try:
            backup_text_folders(song.parent, stems=[song.stem])
        except OSError as e:
            logger.error("Backup before queueing %s failed: %s", song.name, e)
            raise RegenError(f"Could not back up this song's lyric files: {e}") from e
        if not self._processing.enqueue_regen(
            RegenJob(job, reset=reset, label=label, keeps_pin=keeps_pin)
        ):
            raise RegenError(BUSY_MESSAGE)
        self._leave_run(str(song))

    @staticmethod
    def _song_job(song_path: str) -> SongJob:
        """The song's job with its bundle read and no plan yet."""
        song = Path(song_path)
        return SongJob(
            song_path=song, bundle=read_bundle(song.parent, song.stem), stale_reason="selected"
        )

    def _regen_job(self, song_path: str) -> SongJob | None:
        """The song's job with the plan a plain regenerate uses, or None without one.

        A song with a custom sheet replays it, even with no bundle left; one with
        a recorded pick reuses it; any other song has none.
        """
        job = self._song_job(song_path)
        job.plan = reuse_plan(job)
        return job if job.plan is not None else None

    def _open_run(self) -> _Run:
        """The open run, for a caller that holds the state lock."""
        if self._run is None:
            raise RegenError("No run is open.")
        return self._run

    def _entry(self, path: str, status: SongStatus) -> _Entry:
        return _Entry(status, reusable=reuse_plan(self._song_job(path)) is not None)

    def _song_view(self, run: _Run, path: str, entry: _Entry) -> dict:
        status = entry.status
        return {
            "song": path,
            "title": self._song_manager.filename_from_path(path),
            "group": run.group(entry),
            "needs_pick": run.undecided_group(entry) == "needs_pick",
            "now": self._now(status),
            **genius_start(status.path),
            "poor": status.poor,
            "guessed": status.guessed,
            "line_count": status.line_count,
            "has_youtube_id": status.youtube_id is not None,
            "genius_id": entry.genius_id,
            "caption": entry.check,
            "pick": entry.pick,
        }

    @staticmethod
    def _now(status: SongStatus) -> dict:
        """The lyric source a song has today: ``source``, and for Genius its title and artist.

        Custom (typed lines) and movie (subtitles) mean a sheet on disk, the record the
        run's groups go by, bundle or not. The edited sheet of a cue source names that
        source, with ``edited`` set, and every sheet gives its ``origin``, which tells the
        LRCLIB record a download picked from one picked by hand. With the automatic sheet
        gone, the song is named by the Genius song it was found with, which is what a
        ``keep`` pick replays.
        """
        if status.sheet_kind is not None:
            source = repair_source(status.sheet_kind)
            now = {
                "source": "captions" if source == "caption" else source,
                "origin": SHEETS[status.sheet_kind].origin,
            }
            if is_edited_kind(status.sheet_kind):
                now["edited"] = True
            return now
        if status.category == "no_lyrics":
            return {"source": "transcribed"}
        if status.category == "not_processed":
            return {"source": "unprocessed"}
        if status.origin in ("genius", LRC_AUTO_ORIGIN) and status.genius:
            return {
                "source": "genius",
                "title": status.genius.get("title"),
                "artist": status.genius.get("artist"),
            }
        return {"source": "captions" if status.origin == "srt" else "unknown"}

    @staticmethod
    def _valid_pick(entry: _Entry, pick: object) -> dict:
        """``pick`` as the run stores it; the client's text is trimmed and capped."""
        kind = pick.get("kind") if isinstance(pick, dict) else None
        if kind == "skip":
            return {"kind": kind}
        if kind == "keep":
            if entry.genius_id is None:
                raise RegenError("This song has no recorded Genius song to keep.")
            return {"kind": "keep", "genius_id": entry.genius_id}
        if kind == "genius":
            genius_id = pick.get("genius_id")
            if not is_whole_number(genius_id):
                raise RegenError("Pick a Genius song first.")
            return {
                "kind": "genius",
                "genius_id": genius_id,
                "title": pick_text(pick.get("title")),
                "artist": pick_text(pick.get("artist")),
            }
        raise RegenError("Unknown pick.")

    def _run_job(self, run: _Run, path: str, entry: _Entry) -> SongJob | None:
        """The song's job with the plan its group calls for (D5); None for a skipped song.

        The plan comes from the song's files as they are now, so a custom sheet
        saved since the run opened wins over the song's group. Raises
        :class:`RegenError` when a song the preview said could reuse its lyrics
        no longer can.
        """
        group = run.group(entry)
        if group == "skip":
            return None
        job = self._song_job(path)
        job.plan = custom_plan(job)
        if job.plan is not None:
            return job
        if group == "reuse":
            job.plan = reuse_plan(job)
            if job.plan is None:
                title = self._song_manager.filename_from_path(path)
                raise RegenError(
                    f"{title} no longer has lyrics to reuse. Discard the run and open it again."
                )
        elif group == "caption":
            job.plan = self._caption_plan(job)
        else:  # genius: a pick or a keep
            job.plan = Plan(kind="sidecar", genius_id=entry.pick["genius_id"], label="genius pick")
        return job

    def _start_checks(self) -> None:
        """Start the open run's caption checks, when it has any left."""
        run = self._run
        if run is not None and run.unchecked() is not None:
            self._checker = threading.Thread(
                target=self._check_captions, args=(run,), name="caption-checks", daemon=True
            )
            self._checker.start()

    def _check_captions(self, run: _Run) -> None:
        """Measure ``run``'s captions one song at a time (a yt-dlp call each), saving after each.

        A check that couldn't run is tried once more after
        :data:`CAPTION_RETRY_PAUSE_S`, and the second answer is stored, whatever
        it is. Ends when none are left, or once ``run`` is no longer the open
        run (it was discarded or queued): the song it was on is the last it
        measures, and a run closed during the pause gets nothing stored.
        """
        while True:
            with self._state_lock:
                path = run.unchecked() if self._run is run else None
            if path is None:
                return
            check = self._measure_caption(path)
            if check["failed"]:
                if run.closed.wait(CAPTION_RETRY_PAUSE_S):
                    return
                check = self._measure_caption(path)
            with self._state_lock:
                entry = run.entries.get(path)  # gone when the song was renamed or repaired
                if entry is not None:
                    entry.check = check
                    self._save()

    def _measure_caption(self, path: str) -> dict:
        """The song's caption check; one that crashes counts as a check that couldn't run."""
        try:
            return asdict(check_caption(self._song_job(path)))
        except Exception:
            logger.exception("Caption check of %s failed", Path(path).name)
            return asdict(CaptionCheck(found=False, wpm=None, passed=False, failed=True))

    def _read_state(self) -> dict:
        """The state file's content; empty when there is none or it can't be read."""
        try:
            state = json.loads(self._state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            logger.warning("Ignoring unreadable library tools state %s: %s", self._state_path, e)
            return {}
        return state if isinstance(state, dict) else {}

    def _in_library_folder(self, song_path: str) -> bool:
        """Whether a saved song path is in this library (the app may start on another one)."""
        folder = os.path.normcase(os.path.abspath(self._folder))
        return os.path.normcase(os.path.abspath(Path(song_path).parent)) == folder

    def _load_run(self, state: dict) -> _Run | None:
        """The run an earlier session left open, over this library's songs still on disk.

        A song of another library (the app started with another download path)
        is dropped: queueing it would back up this library and reset that one.
        """
        saved = state.get("run")
        if (
            not isinstance(saved, dict)
            or saved.get("mode") not in RUN_LABELS
            or not isinstance(saved.get("songs"), dict)
        ):
            return None
        entries = {}
        elsewhere = 0
        for path, kept in saved["songs"].items():
            if not self._in_library_folder(path):
                elsewhere += 1
                continue
            if not isinstance(kept, dict) or not Path(path).is_file():
                continue
            entry = self._entry(path, song_status(Path(path)))
            entry.check = kept["check"] if isinstance(kept.get("check"), dict) else None
            try:
                entry.pick = self._valid_pick(entry, kept.get("pick"))
            except RegenError:  # no pick, or one this song can no longer take
                entry.pick = None
            entries[path] = entry
        if elsewhere:
            logger.warning(
                "Dropped %d song(s) of the saved run that are not in the library %s",
                elsewhere,
                self._folder,
            )
        restored = saved.get("restored")
        restored = restored if isinstance(restored, int) and restored > 0 else 0
        return _Run(saved["mode"], entries, restored) if entries else None

    def _load_needs_pick(self, state: dict) -> dict[str, _NeedsPick]:
        """The songs an earlier session left waiting for a pick, still in this library on disk."""
        saved = state.get("needs_pick")
        entries = {}
        for item in saved if isinstance(saved, list) else []:
            if not isinstance(item, dict):
                continue
            song, added_at = item.get("song"), item.get("added_at")
            if (
                isinstance(song, str)
                and item.get("reason") in NEEDS_PICK_REASONS
                and item.get("source") in NEEDS_PICK_SOURCES
                and isinstance(added_at, (int, float))
                and self._in_library_folder(song)
                and Path(song).is_file()
            ):
                entries[song] = _NeedsPick(song, item["reason"], item["source"], float(added_at))
        return entries

    def _save(self) -> None:
        """Write the open run and the needs-a-pick list to the state file, atomically.

        The caller holds the state lock. A write that fails is logged, and
        the run goes on in memory.
        """
        state = {
            "run": self._run.to_json() if self._run is not None else None,
            "needs_pick": [
                {
                    "song": entry.song,
                    "reason": entry.reason,
                    "source": entry.source,
                    "added_at": entry.added_at,
                }
                for entry in self._needs_pick.values()
            ],
        }
        tmp = self._state_path.with_suffix(".tmp")
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(state), encoding="utf-8")
            os.replace(tmp, self._state_path)
        except OSError as e:
            logger.error("Could not save the library tools state to %s: %s", self._state_path, e)
