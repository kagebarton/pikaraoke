"""Read-only song status: what a song's alignment bundle says about its lyrics and timing.

The web UI's Song Info page and library lists are built on this. Nothing here
writes, so it is safe to call on a library the app is playing from.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pikaraoke.lib import chinese_timing, lrclib
from pikaraoke.lib.alignment_capture import SCHEMA_VERSION
from pikaraoke.lib.chinese_text import is_chinese_text
from pikaraoke.lib.joint_match import _tokenise_lines
from pikaraoke.lib.library_regen import (
    BACKUP_ROOT,
    custom_sheet_path,
    is_edited,
    list_videos,
    read_bundle,
    sheet_kind,
)
from pikaraoke.lib.lyric_origins import (
    CUSTOM_ORIGIN,
    LRC_AUTO_ORIGIN,
    LRC_ORIGIN,
    LRC_ORIGINS,
    MOVIE_ORIGIN,
)
from pikaraoke.lib.metadata_parser import extract_youtube_id
from pikaraoke.lib.version_pin import Pin, read_pin

logger = logging.getLogger(__name__)

# Ken, 2026-10-20: a song with 15% or more of its lines guessed "looks poor".
POOR_GUESSED_SHARE = 0.15


@dataclass(frozen=True)
class SongStatus:
    path: Path
    youtube_id: str | None
    # "current" | "behind" | "restored" | "no_lyrics" | "not_processed"; a pinned song is
    # "restored" whatever its version.
    category: str
    schema_version: int | None
    # bundle lyrics.origin: "srt" | "genius" | "custom" | "movie_srt" | "lrclib_srt" | "lrclib_auto_srt"
    origin: str | None
    edited: bool  # the run timed an admin's word edit of its cue sheet (bundle lyrics.source_path)
    sheet_kind: str | None  # custom lyric sheet on disk, the pick whatever the bundle says: a key of SHEETS
    genius: dict | None  # lyrics.genius: {id, title, artist}
    lrclib: dict | None  # lyrics.lrclib (an LRCLIB-timed song: its .lrc header): trackName, artistName, albumName, duration, id
    lrclib_state: str  # "used" | "rejected" | "none" | "skipped" | "unreadable" | "n/a"
    lrclib_reason: str | None  # joint_stats.lrclib_fill.reason, when rejected
    lrclib_filled: int  # lines the LRCLIB fill placed
    lrc_match: dict | None  # the LRC on disk, as lrclib.record_meta; None: missing, skipped or unreadable
    lrclib_auto: dict | None  # pipeline_decisions.lrclib_auto: the download's check; None: it did not run
    ytasr_used: bool  # lyrics.ytasr present
    method: str | None  # pipeline_decisions.method_used: "joint" | "cue_align" | "ctc"
    line_count: int | None  # output_summary.line_count
    lines_timed: int | None  # output_summary.lines_with_words
    timed_by: dict | None  # joint only: lines kept from aligner / transcription / captions
    media_duration_s: float | None
    captured_at: str | None
    # Cue-align songs only (None otherwise): how each timed line got its times.
    cue_lines: dict | None = None  # {"aligned", "realigned", "paced", "added"}
    # Words a cue-align line shows with guessed timing (bundles from the guessed-words
    # fix on) or is missing from the screen (older bundles), and the lines they sit in.
    words_guessed: int | None = None
    words_guessed_lines: int | None = None
    words_missing: int | None = None
    words_missing_lines: int | None = None
    chinese_lyrics: bool = False  # the bundle's lyric lines are Chinese text (lyrics.lines)
    long_sweeps: int = 0  # characters swept for over 5 s inside a line (ctc.long_sweeps)
    unshown_lines: int = 0  # lyric lines with nothing the CTC model can time (ctc.unshown_lines)
    # Chinese lines with a long sweep or that the model is unsure of: shown, but may not match
    # the song.
    unsure_lines: int = 0
    lyrics_lrclib: dict | None = (
        None  # lyrics.lrclib_lyrics: the record a custom sheet's text came from: {id, edited}
    )
    restored: str | None = None  # captured_at of the version the admin put back (its pin)

    @property
    def guessed(self) -> int | None:
        """Lines with no measured word timing: placed between their neighbours, or for a
        cue-align song also spaced evenly across their caption. A Chinese line counts too when
        it holds a long sweep, its units' mean score is low, or the model timed none of its
        units (ruling 34): the text probably does not fit the singing."""
        return _guessed(self.line_count, self.lines_timed, self.cue_lines, self.unsure_lines)

    @property
    def older_code(self) -> bool:
        """Made on code older than the current version, whether or not the admin pinned it."""
        return self.schema_version is not None and self.schema_version < SCHEMA_VERSION

    @property
    def poor(self) -> bool:
        guessed = self.guessed
        if guessed is None or not self.line_count:
            return False
        return guessed / self.line_count >= POOR_GUESSED_SHARE


def song_status(song: Path) -> SongStatus:
    bundle = read_bundle(song.parent, song.stem)
    kind = sheet_kind(custom_sheet_path(song))
    # Read from disk: bundles from before schema 9 never recorded the match.
    lrc = lrclib.read_song_lrc(song)
    lrc_match = lrclib.record_meta(lrc.meta) if lrc.state == "match" else None
    if bundle is None:
        karaoke = song.parent / "karaoke" / f"{song.stem}.ass"
        category = "no_lyrics" if karaoke.is_file() else "not_processed"
        return SongStatus(
            path=song,
            youtube_id=extract_youtube_id(str(song)),
            category=category,
            schema_version=None,
            origin=None,
            edited=False,
            sheet_kind=kind,
            genius=None,
            lrclib=None,
            lrclib_state="n/a",
            lrclib_reason=None,
            lrclib_filled=0,
            lrc_match=lrc_match,
            lrclib_auto=None,
            ytasr_used=False,
            method=None,
            line_count=None,
            lines_timed=None,
            timed_by=None,
            media_duration_s=None,
            captured_at=None,
        )

    version = bundle.get("schema_version", 0)
    pin = read_pin(song.parent, song.stem)
    lyrics = bundle.get("lyrics") or {}
    joint = bundle.get("joint_stats") or {}
    decisions = bundle.get("pipeline_decisions") or {}
    method = decisions.get("method_used")
    origin = lyrics.get("origin")
    fill = joint.get("lrclib_fill") or {}
    ctc = bundle.get("ctc") or {}
    # The Chinese route never consults LRCLIB.
    state = "n/a" if method == "ctc" else _lrclib_state(lrc, origin, lyrics, fill)
    return SongStatus(
        path=song,
        youtube_id=extract_youtube_id(str(song)),
        category=_category(version, pin),
        schema_version=version,
        origin=origin,
        edited=is_edited(lyrics.get("source_path")),
        sheet_kind=kind,
        genius=lyrics.get("genius") or None,
        lyrics_lrclib=lyrics.get("lrclib_lyrics") or None,
        lrclib=_lrclib_match(lyrics)
        or (_lrc_match_on_disk(lrc) if origin in LRC_ORIGINS else None),
        lrclib_state=state,
        lrclib_reason=fill.get("reason") if state == "rejected" else None,
        lrclib_filled=len(fill.get("filled_lids") or []),
        lrc_match=lrc_match,
        lrclib_auto=decisions.get("lrclib_auto") or None,
        ytasr_used=bool(lyrics.get("ytasr")),
        timed_by=_timed_by(joint) if method == "joint" else None,
        media_duration_s=bundle.get("media_duration_s"),
        captured_at=bundle.get("captured_at"),
        chinese_lyrics=is_chinese_text("\n".join(lyrics.get("lines") or ())),
        long_sweeps=len(ctc.get("long_sweeps") or ()),
        unshown_lines=len(ctc.get("unshown_lines") or ()),
        restored=pin.captured_at if pin else None,
        **alignment_fields(bundle),
    )


def _category(version: int, pin: Pin | None) -> str:
    if pin:
        return "restored"
    return "behind" if version < SCHEMA_VERSION else "current"


def alignment_fields(bundle: dict) -> dict:
    """The :class:`SongStatus` fields the Timed numbers come from, read from the bundle alone.

    Song Info's status and each History version take them from here, so a version's numbers are
    the ones its page would show were it current.
    """
    summary = bundle.get("output_summary") or {}
    method = (bundle.get("pipeline_decisions") or {}).get("method_used")
    fields = {
        "method": method,
        "line_count": summary.get("line_count"),
        "lines_timed": summary.get("lines_with_words"),
        "unsure_lines": len(
            _unsure_lines(bundle.get("ctc") or {}, (bundle.get("lyrics") or {}).get("lines"))
        ),
    }
    if method == "cue_align":
        fields.update(_cue_fields(bundle))
    return fields


def _guessed(
    line_count: int | None, lines_timed: int | None, cue_lines: dict | None, unsure_lines: int
) -> int | None:
    if line_count is None or lines_timed is None:
        return None
    paced = cue_lines["paced"] if cue_lines else 0
    return line_count - lines_timed + paced + unsure_lines


def _unsure_lines(ctc: dict, lyric_lines: list[str] | None) -> set[int]:
    """The Chinese lines probably not shown where they are sung: those holding a long sweep, and
    those the model is unsure of (ruling 34).

    The cutoff is applied here, from the bundle's scores, so changing it needs no reprocessing.
    A bundle with no scores (its units written as [start, end], before scores were kept), or whose
    unit count differs from its lyric lines', counts sweeps only.
    """
    unsure = {sweep["line"] for sweep in ctc.get("long_sweeps") or ()}
    units = ctc.get("units")
    if not units or not lyric_lines or any(unit and len(unit) < 3 for unit in units):
        return unsure
    sheet = chinese_timing.parse_lines(lyric_lines)
    scores = [None if unit is None else unit[2] for unit in units]
    try:
        return unsure | set(chinese_timing.low_confidence_lines(sheet, scores))
    except ValueError:
        # Debug: it repeats on every library scan until the song is reprocessed.
        logger.debug(
            "ctc.units has %d entries but the lyric lines hold %d units; scores ignored",
            len(units),
            len(sheet.texts()),
        )
        return unsure


# Printed by the CLI tools beside each song with a picked language that they skip: they have
# no Chinese timing model, and the lyrics a run would time are not known before it.
CHINESE_SKIP = "a Chinese song is timed in the app (its song page, Language), not here"


def _cue_fields(bundle: dict) -> dict:
    """The cue-align fields of :class:`SongStatus`: how each line was timed, and the words
    shown without measured timing.

    A bundle written after the guessed-words fix records the guessed words; an older one
    can only show the words its lines lost, which the lyric tokens and the lines' word
    counts give.
    """
    joint = bundle.get("joint_stats") or {}
    repace = joint.get("repace") or {}
    lines_timed = (bundle.get("output_summary") or {}).get("lines_with_words")
    fields: dict = {}
    if lines_timed is not None:
        # A backing line added to the song is counted on its own: a pace or a re-align of it is
        # no sign the caption's lines fit badly, so it stays out of the guessed-lines share.
        old_ids = (joint.get("backing") or {}).get("old_line_ids") or ()
        added = {i for i, old in enumerate(old_ids) if old is None}
        realigned = repace.get("n_realigned", 0) - len(
            added & set(repace.get("realigned_line_ids", ()))
        )
        paced = repace.get("n_repaced", 0) - len(added & set(repace.get("repaced_line_ids", ())))
        fields["cue_lines"] = {
            "aligned": max(lines_timed - realigned - paced - len(added), 0),
            "realigned": realigned,
            "paced": paced,
            "added": len(added),
        }
    if "n_guessed_words" in repace:
        fields["words_guessed"] = repace["n_guessed_words"]
        fields["words_guessed_lines"] = len(repace.get("guessed_word_line_ids") or ())
    else:
        fields["words_missing"], fields["words_missing_lines"] = _missing_words(bundle)
    return fields


def _missing_words(bundle: dict) -> tuple[int, int]:
    """(words, lines) a cue-align song's lines lack against their lyric line's tokens.

    Tokenised as cue align did, so the counts agree with what was aligned. A line with no
    words at all is a guessed line, counted there, not here.
    """
    tokens = _tokenise_lines((bundle.get("lyrics") or {}).get("align_lines") or [])
    lacking = [
        len(tokens[timing["line_id"]]) - timing["n_words"]
        for timing in bundle.get("output_line_timings") or ()
        if timing.get("n_words") and timing["line_id"] < len(tokens)
    ]
    lacking = [n for n in lacking if n > 0]
    return sum(lacking), len(lacking)


def _timed_by(joint: dict) -> dict:
    """Lines each source placed, less the aligner lines the evidence veto then dropped.

    Only aligner lines can be vetoed (they are the ones that can lack any
    corroboration), and a vetoed line ends up guessed, so counting it as the
    aligner's would put the sources above the timed lines.
    """
    vetoed = (joint.get("evidence_veto") or {}).get("n_vetoed", 0)
    return {
        "aligner": max(joint.get("align_won", 0) - vetoed, 0),
        "transcription": joint.get("transcribe_won", 0),
        "captions": joint.get("ytasr_won", 0),
    }


def _lrclib_match(lyrics: dict) -> dict | None:
    """The LRCLIB record the bundle's run used, or None.

    The pipeline also records a skip marker as an LRCLIB reference (``lrc_file``
    alone, no ``id``). That is a match the admin rejected, not one.
    """
    ref = lyrics.get("lrclib")
    return ref if ref and ref.get("id") is not None else None


def _lrc_match_on_disk(lrc: lrclib.SongLrc) -> dict | None:
    """The LRCLIB record behind the song's ``.lrc``, from its header; None when it has none.

    A song timed by an LRCLIB match runs the cue route, whose bundle records no match: the
    file is the only record of which one timed it.
    """
    return lrc.meta if lrc.state == "match" and lrc.meta.get("id") is not None else None


def _lrclib_state(lrc: lrclib.SongLrc, origin: str | None, lyrics: dict, fill: dict) -> str:
    """How LRCLIB figures in a song timed from a lyric sheet (Genius or custom): the
    disk says what the admin chose now, the bundle says what the last run did with it."""
    if origin not in ("genius", CUSTOM_ORIGIN):
        return "n/a"
    if lrc.state == "skipped":
        return "skipped"
    if lrc.state == "unreadable":  # kept as placed, so no search replaces it
        return "unreadable"
    if fill.get("eligible"):
        return "used"
    if _lrclib_match(lyrics):
        return "rejected"
    return "none"


def length_gap_s(match_s: object, video_s: float | None) -> int | None:
    """How many seconds longer an LRCLIB match is than the video (negative: shorter).

    None when either length is missing; LRCLIB records come off the network, so
    a match length that isn't a number counts as missing.
    """
    if not isinstance(match_s, (int, float)) or video_s is None:
        return None
    return round(match_s - video_s)


def library_statuses(folder: Path) -> list[SongStatus]:
    """Status of every video in ``folder``, in :func:`list_videos` order."""
    return [song_status(video) for video in list_videos(folder)]


# The song lists the web UI offers, by name; the overview counts are the same rules.
# The by-source lists go by what the last run used, so a song can be on several lists.
SONG_LISTS: dict[str, Callable[[SongStatus], bool]] = {
    "behind": lambda s: s.category == "behind",
    "restored": lambda s: s.category == "restored",
    "poor": lambda s: s.poor,
    "no_lyrics": lambda s: s.category == "no_lyrics",
    "caption": lambda s: s.origin == "srt",
    "movie": lambda s: s.origin == MOVIE_ORIGIN,
    "lrc": lambda s: s.origin == LRC_ORIGIN,
    "lrc_auto": lambda s: s.origin == LRC_AUTO_ORIGIN,
    "genius": lambda s: s.origin == "genius",
    "custom": lambda s: s.origin == CUSTOM_ORIGIN,
    "no_timed_source": lambda s: s.method == "joint" and s.lrc_match is None,
    "all": lambda s: True,
}


def overview_counts(statuses: list[SongStatus]) -> dict[str, int]:
    return {name: sum(map(in_list, statuses)) for name, in_list in SONG_LISTS.items()}


@dataclass(frozen=True)
class HistoryEntry:
    captured_at: str
    schema_version: int | None
    origin: str | None  # the version's lyrics.origin
    edited: bool  # the version timed an admin's word edit of its cue sheet
    genius: dict | None
    lines: tuple[str, ...]  # lyrics.lines: what tells two custom versions apart
    lrclib: dict | None
    method: str | None
    line_count: int | None
    guessed: int | None  # as SongStatus.guessed, for this version's bundle
    words: int  # words shown with guessed timing, or missing from the screen (cue-align)
    backup: str | None  # backup folder name; None for the current bundle
    lyrics_lrclib: dict | None = None  # lyrics.lrclib_lyrics, as on SongStatus


def song_history(song: Path) -> list[HistoryEntry]:
    """Every distinct version of the song's bundle, newest first.

    The current bundle, then each ``regen_backups/`` folder newest first. A
    version saved in several backups is listed once, under the newest folder
    that holds it.
    """
    folder = song.parent
    sources: list[tuple[str | None, Path]] = [(None, folder)]
    backups = sorted(
        (d for d in (folder / BACKUP_ROOT).glob("*") if d.is_dir()),
        key=lambda d: d.name,
        reverse=True,
    )
    sources += [(d.name, d) for d in backups]

    entries: list[HistoryEntry] = []
    seen: set[str] = set()
    for backup, root in sources:
        bundle = read_bundle(root, song.stem)
        captured_at = bundle.get("captured_at") if bundle else None
        if captured_at is None or captured_at in seen:
            continue
        seen.add(captured_at)
        lyrics = bundle.get("lyrics") or {}
        fields = alignment_fields(bundle)
        entries.append(
            HistoryEntry(
                captured_at=captured_at,
                schema_version=bundle.get("schema_version"),
                origin=lyrics.get("origin"),
                edited=is_edited(lyrics.get("source_path")),
                genius=lyrics.get("genius") or None,
                lyrics_lrclib=lyrics.get("lrclib_lyrics") or None,
                lines=tuple(lyrics.get("lines") or ()),
                lrclib=_lrclib_match(lyrics),
                method=fields["method"],
                line_count=fields["line_count"],
                guessed=_guessed(
                    fields["line_count"],
                    fields["lines_timed"],
                    fields.get("cue_lines"),
                    fields["unsure_lines"],
                ),
                words=(fields.get("words_missing") or 0) + (fields.get("words_guessed") or 0),
                backup=backup,
            )
        )
    return sorted(entries, key=lambda e: e.captured_at, reverse=True)


def guessed_before_and_after(song: Path) -> tuple[int, int] | None:
    """``(before, after)`` guessed lines when a run left the song with more than the version it
    replaced, else None.

    The replaced version is the one in the newest backup folder holding a bundle: every regen
    backs up before it writes, so that folder was made for this run. The next entry by date is
    not the one: after a restore, the version a run replaces is older than the ones it skipped.
    """
    entries = song_history(song)
    if not entries or entries[0].backup is not None:
        return None
    backed_up = [e for e in entries[1:] if e.backup is not None]
    if not backed_up:
        return None
    before = max(backed_up, key=lambda e: e.backup).guessed
    after = entries[0].guessed
    if before is None or after is None or after <= before:
        return None
    return before, after
