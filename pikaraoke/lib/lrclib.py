"""LRCLIB synced-lyrics fetch + selection.

LRCLIB (https://lrclib.net) hosts community synced lyrics. This module fetches
the best-matching synced variant for a song and parses it into per-line cue
spans. Two consumers, both held-out or fill-only -- LRCLIB is still never a
matcher/DP candidate source:

- The offline tuning harness (``scripts/replay_ytasr_third_source.py``) uses
  it as a *held-out reference* to score matcher placements against an
  independent timing source.
- The production pipeline uses it as a gated *fill* source for lines the
  joint matcher leaves unplaced (``pikaraoke.lib.lrclib_fill``, per the E1 =
  GO verdict of ``plans/lrclib-fill-absence-study.md``): ``ensure_lrc``
  resolves a persisted ``lyrics/<stem>.lrc`` for a Genius-origin song, fetched
  and selected the same way the harness's held-out reference is.

Selection is reference-free: rank candidates by how well their text maps to our
lyric sheet (``map_lines_to_cues``), with the video duration as a tiebreak, so a
right-text/wrong-sync variant can be told apart at scoring time.
"""

from __future__ import annotations

import difflib
import logging
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import requests

from pikaraoke.lib.chinese_text import has_han
from pikaraoke.lib.token_align import fold_to_ascii

logger = logging.getLogger(__name__)


# Straight/curly apostrophes, backtick, acute accent.
_APOSTROPHES = re.compile("['‘’`´]")
_HTML_TAG = re.compile(r"<[^>]+>")
_NON_ALNUM = re.compile(r"[^a-z0-9 ]+")
_LRC_STAMP = re.compile(r"\[(\d+):(\d{2}(?:\.\d+)?)\]")


def normalize_line(text: str) -> str:
    """Casefolded, alphanumeric-only form used to pair lyric lines with
    reference cues. Tolerant of cleanup drift (HTML tags older cleanup
    kept, quote styles, musical-note glyphs, punctuation). Apostrophes
    are deleted (not space-replaced) so "don't" == "dont".
    Homoglyphs/diacritics are ASCII-folded so a Cyrillic-watermarked line
    still pairs with its reference cue.
    """
    # Apostrophes must be deleted before folding: NFKD decomposes the
    # acute accent (U+00B4) into space + combining mark, which would turn
    # "don´t" into "don t" instead of "dont".
    text = _APOSTROPHES.sub("", _HTML_TAG.sub(" ", text.lower()))
    return " ".join(_NON_ALNUM.sub(" ", fold_to_ascii(text)).split())


def parse_lrc_lines(lrc_text: str) -> tuple[list[str], list[float]]:
    """Texts and start seconds from LRC synced lyrics (LRCLIB exports).

    Used as a *timing reference only* — LRCLIB text variants are too
    inconsistent to feed the matcher (no quality control), but a synced
    variant's line *deltas* are usually sound. The absolute clock often
    differs from the video (different master/edit), so only the deltas
    are used.

    Tolerates multiple leading ``[mm:ss.xx]`` stamps per line; skips
    metadata tags, unstamped lines, and stamps with empty text. Output
    is sorted by time.
    """
    sung = [(start, text) for start, text in lrc_stamps(lrc_text) if text]
    return [text for _, text in sung], [start for start, _ in sung]


def lrc_stamps(lrc_text: str) -> list[tuple[float, str]]:
    """Every ``(start seconds, text)`` stamp of LRC synced lyrics, sorted by time.

    Keeps the stamps with no text, LRCLIB's mark for where a line ends before a
    break; :func:`parse_lrc_lines` drops them.
    """
    stamps: list[tuple[float, str]] = []
    for raw in lrc_text.splitlines():
        starts = []
        pos = 0
        for m in _LRC_STAMP.finditer(raw):
            if m.start() != pos:
                break
            starts.append(60 * int(m.group(1)) + float(m.group(2)))
            pos = m.end()
        text = raw[pos:].strip()
        stamps.extend((start, text) for start in starts)
    return sorted(stamps, key=lambda stamp: stamp[0])


# LRCLIB synced lines carry only a start stamp; the timing prior needs a
# span. End each line at the next line's start and hold the final line
# this long — long enough to re-space a sung line's words, which is all
# the fill path does with the end (no later cue bounds it). The LRC sheet
# (srt_slice_fit.lrc_to_srt) ends its last cue here too, but ends a line
# at a break stamp, which the fill's spans don't.
LRC_LAST_LINE_HOLD_S = 4.0


def cue_spans_from_lrc(lrc_text: str) -> tuple[list[str], list[tuple[float, float]]]:
    """Cleaned cue texts and ``(start, end)`` spans from LRC synced lyrics.

    Parallel to :func:`pikaraoke.lib.srt_cues.cue_spans_from_srt` but for
    LRC: LRCLIB exports stamp only starts, so each line ends at the next
    start, and the last line holds ``LRC_LAST_LINE_HOLD_S`` seconds.
    """
    texts, starts = parse_lrc_lines(lrc_text)
    spans = [
        (starts[i], starts[i + 1] if i + 1 < len(starts) else starts[i] + LRC_LAST_LINE_HOLD_S)
        for i in range(len(starts))
    ]
    return texts, spans


# Minimum per-line text similarity for a line/cue pair to count as a
# match in the mapping alignment. Below this, lines reworded by cleanup
# drift fall out of the mapping instead of pairing wrongly. Corpus-swept
# 2026-06-11: 0.65 admits cross-split mis-pairs ("a whole new world" ~
# "whole new world with you"); 0.85 drops them while keeping
# g-dropping/prefix drift ("waitin'"/"waiting") paired.
_MAP_MIN_RATIO = 0.85
# Cost of skipping a line/cue in the alignment. Small but nonzero so
# contiguous diagonals beat scattered skips when total match score ties.
_MAP_GAP_COST = 0.05


def map_lines_to_cues(bundle_lines: list[str], cue_texts: list[str]) -> dict[int, int]:
    """Map matcher line_id -> reference cue index by fuzzy sequence alignment.

    Order-preserving global alignment (Needleman-Wunsch) on normalized
    text with per-pair similarity scoring. Exact-equality block matching
    (difflib) mis-paired repeated sections: when a chorus appears twice
    on both sides but the first instances differ slightly (line-split or
    "waitin'"/"waiting" drift), the longest *exact* block pairs sheet
    instance 2 with reference instance 1, shifting every cue by a whole
    chorus. Fuzzy per-line similarity keeps near-equal lines on the
    diagonal, so each instance aligns to its own cues.
    """
    a = [normalize_line(t) for t in bundle_lines]
    b = [normalize_line(t) for t in cue_texts]
    n, m = len(a), len(b)
    sim = [[0.0] * m for _ in range(n)]
    for i in range(n):
        if not a[i]:
            continue
        sm = difflib.SequenceMatcher(autojunk=False)
        sm.set_seq2(a[i])
        for j in range(m):
            if not b[j]:
                continue
            sm.set_seq1(b[j])
            if sm.real_quick_ratio() < _MAP_MIN_RATIO or sm.quick_ratio() < _MAP_MIN_RATIO:
                continue
            r = sm.ratio()
            if r >= _MAP_MIN_RATIO:
                sim[i][j] = r

    # H[i][j]: best score aligning a[:i] with b[:j].
    h = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best = h[i - 1][j - 1] + sim[i - 1][j - 1] if sim[i - 1][j - 1] else None
            skip = max(h[i - 1][j], h[i][j - 1]) - _MAP_GAP_COST
            h[i][j] = skip if best is None or skip > best else best

    mapping: dict[int, int] = {}
    i, j = n, m
    while i > 0 and j > 0:
        if sim[i - 1][j - 1] and h[i][j] == h[i - 1][j - 1] + sim[i - 1][j - 1]:
            mapping[i - 1] = j - 1
            i -= 1
            j -= 1
        elif h[i - 1][j] >= h[i][j - 1]:
            i -= 1
        else:
            j -= 1
    return mapping


SEARCH_URL = "https://lrclib.net/api/search"
GET_URL = "https://lrclib.net/api/get/{id}"
USER_AGENT = "pikaraoke (https://github.com/vicwomg/pikaraoke)"
_REQUEST_TIMEOUT_S = 30.0
# Politeness delay after a live query, per LRCLIB's API guidelines.
_POLITE_SLEEP_S = 0.3

# Trailing feature credits ("(Ft. Yebba)", "feat. X") and trailing
# parenthetical/bracket qualifiers ("(Live At Abbey Road)") that make LRCLIB's
# structured track/artist search miss the canonical recording (step-1
# SEARCH-MISS). Feature credits first (they often
# sit inside the parens). Only *trailing* groups are stripped — a leading
# parenthetical is usually part of the title ("(I Can't Get No) Satisfaction").
_FEAT_RE = re.compile(r"\s*[(\[]?\s*(?:feat\.?|ft\.?|featuring)\b.*$", re.IGNORECASE)
_TRAILING_PAREN_RE = re.compile(r"\s*[(\[][^)\]]*[)\]]\s*$")

# Header ID tags written into / read back from the persisted .lrc. Maps the
# tag name to the LRCLIB record field it carries.
_TAG_TO_FIELD = {"ti": "trackName", "ar": "artistName", "al": "albumName", "lrclib_id": "id"}
_ID_TAG_RE = re.compile(r"^\[(\w+):(.*)\]$")

# The one header tag of a skip marker: a header-only .lrc recording that the
# admin chose no LRCLIB match (see :func:`write_skip_marker`).
SKIP_TAG = "lrclib_skipped"

_RECORD_FIELDS = ("id", "trackName", "artistName", "albumName", "duration")


def clean_key(track_name: str, artist_name: str) -> tuple[str, str]:
    """Tidy a Genius title/artist into an LRCLIB structured-search key.

    Drops feature credits and trailing parenthetical/bracket qualifiers so a
    ``track_name`` + ``artist_name`` search reaches the canonical recording.
    Falls back to the original (stripped) value if cleaning empties a field.
    """
    track = _strip_trailing_parens(_FEAT_RE.sub("", track_name))
    artist = _strip_trailing_parens(_FEAT_RE.sub("", artist_name))
    return track or track_name.strip(), artist or artist_name.strip()


def query_text(title: str, artist: str) -> str:
    """The free-text search for a song: its cleaned title and artist, which Repair's LRCLIB
    box starts with and the download's check sends, so both list the same records."""
    return " ".join(term for term in clean_key(title, artist) if term)


def _strip_trailing_parens(text: str) -> str:
    """Remove all trailing parenthetical/bracket groups (e.g. multiple
    ``(Remastered) (Live)`` qualifiers); leave a leading group intact."""
    prev = None
    while prev != text:
        prev = text
        text = _TRAILING_PAREN_RE.sub("", text).strip()
    return text


class LrclibUnavailable(Exception):
    """Raised when an admin's search can't reach LRCLIB, so an outage isn't shown as no matches."""


def search(track_name: str, artist_name: str, *, timeout: float = _REQUEST_TIMEOUT_S) -> list[dict]:
    """``GET /api/search`` by title and artist field. Returns ``[]`` on any failure.

    The pipeline's unattended pick searches this way: a match must carry the
    title in its title and the artist in its artist, never only in its album.
    Inputs are cleaned with :func:`clean_key` (idempotent), so callers may pass
    raw or pre-cleaned keys.
    """
    track, artist = clean_key(track_name, artist_name)
    try:
        return _search({"track_name": track, "artist_name": artist}, timeout)
    except LrclibUnavailable as e:
        logger.warning("%s", e)
        return []


def search_query(query: str, *, timeout: float = _REQUEST_TIMEOUT_S) -> list[dict]:
    """``GET /api/search?q=``: the words anywhere in title, artist or album, as
    LRCLIB's own site searches. Raises :class:`LrclibUnavailable` on any failure."""
    return _search({"q": query}, timeout)


def _search(params: dict[str, str], timeout: float) -> list[dict]:
    try:
        resp = requests.get(
            SEARCH_URL,
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
        resp.raise_for_status()
        records = resp.json()
    except (requests.RequestException, ValueError) as e:
        raise LrclibUnavailable(f"LRCLIB search failed for {params!r}: {e}") from e
    time.sleep(_POLITE_SLEEP_S)
    return records if isinstance(records, list) else []


def get_record(record_id: int, *, timeout: float = _REQUEST_TIMEOUT_S) -> dict | None:
    """``GET /api/get/{id}``: one record with its synced lyrics, or None on any failure."""
    try:
        resp = requests.get(
            GET_URL.format(id=record_id),
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
        resp.raise_for_status()
        record = resp.json()
    except (requests.RequestException, ValueError) as e:
        logger.warning("LRCLIB get failed for id %s: %s", record_id, e)
        return None
    time.sleep(_POLITE_SLEEP_S)
    return record if isinstance(record, dict) else None


def record_lyric_text(record: dict) -> str:
    """A record's lyrics as plain lines: ``plainLyrics``, else ``syncedLyrics`` without its
    stamps. Empty for an instrumental or a record with no text."""
    if record.get("instrumental"):
        return ""
    plain = record.get("plainLyrics")
    if isinstance(plain, str) and plain.strip():
        return "\n".join(line.strip() for line in plain.strip().splitlines())
    synced = record.get("syncedLyrics")
    if isinstance(synced, str):
        return "\n".join(parse_lrc_lines(synced)[0])
    return ""


def _text_key(text: str) -> str:
    """What two records' texts must share to be one row: their letters and Han characters
    only, so punctuation, spacing and case don't split a row. Unlike :func:`normalize_line`,
    which ASCII-folds and so deletes every Han character, Traditional and Simplified stay
    apart (they are separate rows, each with its script tag)."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


@lru_cache(maxsize=1)
def _t2s():
    """OpenCC's Traditional-to-Simplified converter, built once (loading its tables is slow)."""
    from opencc import OpenCC  # Imported here: only the Chinese lyric search needs it.

    return OpenCC("t2s")


def _script(text: str) -> str | None:
    """The text's script, "simplified" or "traditional"; None without Han characters, where
    there is no script to tell (a Latin-only record)."""
    if not has_han(text):
        return None
    return "simplified" if _t2s().convert(text) == text else "traditional"


def _record_duration(record: dict) -> float | None:
    try:
        duration = float(record.get("duration") or 0.0)
    except (TypeError, ValueError):
        return None
    return duration if duration > 0 else None


def lyric_rows(records: list[dict], video_s: float | None) -> list[dict]:
    """Distinct lyric texts among LRCLIB ``records``, one row each, to pick lyrics from.

    Records whose text matches by :func:`_text_key` merge into one row carrying ``text``
    (the closest-length record's), ``ids`` of every record, ``count``, ``script``
    ("traditional", "simplified", or None for text with no Han characters), and the closest
    record's ``id``, ``title``, ``artist``, ``duration`` and ``duration_diff_s`` (None without
    both lengths). Rows run by how near their closest record's length is to ``video_s``, then by ``count``; a row
    with no length comparison comes last. Instrumental and empty records are dropped.
    """
    groups: dict[str, list[tuple[dict, str, float | None]]] = {}
    for record in records:
        text = record_lyric_text(record)
        key = _text_key(text)
        if not key or not isinstance(record.get("id"), int):
            continue
        duration = _record_duration(record)
        gap = abs(duration - video_s) if duration is not None and video_s else None
        groups.setdefault(key, []).append((record, text, gap))

    rows = []
    for members in groups.values():
        record, text, gap = min(members, key=lambda m: float("inf") if m[2] is None else m[2])
        duration = _record_duration(record)
        rows.append(
            {
                "id": record["id"],
                "ids": [m[0]["id"] for m in members],
                "count": len(members),
                "text": text,
                "script": _script(text),
                "title": record.get("trackName") or "",
                "artist": record.get("artistName") or "",
                "duration": duration,
                "duration_diff_s": round(duration - video_s) if gap is not None else None,
            }
        )
    rows.sort(
        key=lambda r: (
            r["duration_diff_s"] is None,
            abs(r["duration_diff_s"] or 0),
            -r["count"],
        )
    )
    return rows


def search_lyric_rows(query: str, title: str, video_s: float | None) -> list[dict]:
    """:func:`lyric_rows` of LRCLIB's search for ``query``, retried with ``title`` alone when
    that finds no usable text. Raises :class:`LrclibUnavailable` when LRCLIB can't be reached."""
    rows = lyric_rows(search_query(query), video_s)
    if not rows and title and title != query:
        rows = lyric_rows(search_query(title), video_s)
    return rows


def select_candidate(records: list[dict], sheet: list[str], media_dur: float | None) -> dict | None:
    """Reference-free pick: the synced candidate whose text best maps to our
    lyric ``sheet``, ties broken toward the media's duration.

    No timing ground truth is consulted — this is the choice production makes;
    the prior's anchor-MAD gate makes the timing cut afterward.
    """
    best: dict | None = None
    best_key: tuple[float, float] | None = None
    for r in records:
        synced = r.get("syncedLyrics")
        if not synced:
            continue
        cand_texts, _ = parse_lrc_lines(synced)
        if not cand_texts:
            continue
        map_rate = len(map_lines_to_cues(sheet, cand_texts)) / len(sheet) if sheet else 0.0
        try:
            dur = float(r.get("duration") or 0.0)
        except (TypeError, ValueError):
            dur = 0.0
        dur_key = -abs(dur - media_dur) if media_dur is not None else 0.0
        key = (map_rate, dur_key)
        if best_key is None or key > best_key:
            best, best_key = r, key
    return best


def cue_spans_for_lines(
    synced_text: str, lines: list[str]
) -> dict[int, tuple[float, float]] | None:
    """Map a variant's LRC cue spans onto our lyric ``lines`` by text.

    Returns ``{line_id: (start, end)}`` for the lines that mapped, or ``None``
    when nothing maps (the prior then no-ops).
    """
    cue_texts, spans = cue_spans_from_lrc(synced_text)
    mapping = map_lines_to_cues(lines, cue_texts)
    return {lid: spans[ci] for lid, ci in mapping.items()} or None


def record_meta(record: dict) -> dict:
    """The provenance subset of an LRCLIB record (no syncedLyrics body)."""
    return {field: record.get(field) for field in _RECORD_FIELDS}


def write_lrc(path: Path, record: dict) -> None:
    """Persist ``record``'s synced lyrics to ``path`` with a provenance header.

    The header uses standard LRC ID tags plus ``[lrclib_id:...]``;
    :func:`parse_lrc_lines` ignores any line without a leading ``[mm:ss]``
    stamp, so the header never leaks into the cue parse.
    """
    header = []
    for tag, field in (("ti", "trackName"), ("ar", "artistName"), ("al", "albumName")):
        value = record.get(field)
        if value:
            header.append(_format_tag(tag, value))
    length = _length_tag(record.get("duration"))
    if length:
        header.append(f"[length:{length}]")
    if record.get("id") is not None:
        header.append(f"[lrclib_id:{record['id']}]")

    body = record.get("syncedLyrics") or ""
    write_text_atomic(path, "".join(f"{line}\n" for line in header) + body)


def write_skip_marker(path: Path) -> None:
    """Record that the admin chose no LRCLIB match (a header-only .lrc).

    ``ensure_lrc`` reuses any file on disk, so the marker stops the automatic
    fetch; it has no stamped lines, so the fill finds no cues.
    """
    write_text_atomic(path, f"[{SKIP_TAG}:1]\n")


def _has_skip_tag(text: str) -> bool:
    return any(line.strip().startswith(f"[{SKIP_TAG}:") for line in text.splitlines())


def snapshot_file(path: Path) -> bytes | None:
    """The bytes of ``path``, or None when there is no such file.

    Bytes, not text: a hand-placed file in another encoding must not fail the
    run, and it comes back exactly as it was, line ends included. Any other
    OSError raises: a regen takes this before it changes anything, so a file it
    can't read fails the job while there is nothing to undo yet.
    """
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def restore_file(path: Path, snapshot: bytes | None) -> None:
    """Put ``path`` back as :func:`snapshot_file` found it (None: no file)."""
    if snapshot is None:
        path.unlink(missing_ok=True)
    else:
        _write_atomic(path, snapshot)


def write_text_atomic(path: Path, text: str) -> None:
    _write_atomic(path, text.encode("utf-8"))


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Sibling tmp + rename: an interrupted write must never leave a truncated
    # file for a reader to trust (an .lrc ensure_lrc's is_file() check would
    # keep as a cache forever, or a half-written custom sheet).
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def read_lrc(path: Path) -> tuple[str, dict]:
    """Return ``(synced_text, record_meta)`` from a persisted ``.lrc``.

    ``synced_text`` is the full file (its header tags are harmless to the cue
    parser); ``record_meta`` reconstructs provenance from the ID-tag header.
    """
    # utf-8-sig: a hand-placed file saved with a byte-order mark keeps its first tag.
    text = path.read_text(encoding="utf-8-sig")
    meta: dict = {}
    for line in text.splitlines():
        m = _ID_TAG_RE.match(line.strip())
        if not m:
            continue
        tag, value = m.group(1), m.group(2)
        field = _TAG_TO_FIELD.get(tag)
        if field:
            meta[field] = value
        elif tag == "length":
            meta["duration"] = _length_to_seconds(value)
    if "id" in meta:
        try:
            meta["id"] = int(meta["id"])
        except ValueError:
            pass
    return text, meta


def without_id_tags(text: str) -> str:
    """A persisted ``.lrc``'s text without its ID-tag header, as the record's own synced
    lyrics read: what a person reads, and what compares with the record."""
    return "".join(
        line
        for line in text.splitlines(keepends=True)
        if _LRC_STAMP.match(line.strip()) or not _ID_TAG_RE.match(line.strip())
    )


def _format_tag(tag: str, value: object) -> str:
    """An LRC ID tag with the value sanitised so it can't break the brackets."""
    # Every line break the reader splits on, not just "\n", or the tag reads back as two lines.
    safe = " ".join(str(value).splitlines()).replace("]", ")")
    return f"[{tag}:{safe}]"


def _length_tag(duration: object) -> str | None:
    """``mm:ss`` length tag from a duration in seconds, or None if absent."""
    try:
        total = int(round(float(duration)))
    except (TypeError, ValueError):
        return None
    if total <= 0:
        return None
    return f"{total // 60:02d}:{total % 60:02d}"


def _length_to_seconds(length: str) -> float | None:
    """Inverse of :func:`_length_tag`: ``mm:ss`` → seconds (whole-second
    precision; sub-second detail is lost in the round-trip)."""
    try:
        minutes, seconds = length.split(":")
        return float(int(minutes) * 60 + int(seconds))
    except (ValueError, AttributeError):
        return None


def lrc_path(song: Path) -> Path:
    """Where ``song``'s LRCLIB choice lives.

    The file is the choice (see :func:`ensure_lrc`), so everything that writes
    or reads it must get the path from here.
    """
    return song.parent / "lyrics" / f"{song.stem}.lrc"


class SongLrc(NamedTuple):
    """A song's ``.lrc`` as read once. ``state`` is "match", "skipped", "missing" or
    "unreadable"; ``text`` and ``meta`` (as :func:`read_lrc` gives them) only for a match."""

    state: str
    text: str = ""
    meta: dict | None = None


def read_song_lrc(song: Path) -> SongLrc:
    """``song``'s LRCLIB choice on disk, so every reader agrees on what counts as a match.

    A file that can't be read, such as a hand-placed one not in UTF-8, is no match:
    nothing can time from it. Only a debug line here, since the status reads every
    song's file on each page load; the status shows it and the align stage warns.
    """
    path = lrc_path(song)
    try:
        text, meta = read_lrc(path)
    except FileNotFoundError:
        return SongLrc("missing")
    except (OSError, UnicodeDecodeError) as e:
        logger.debug("Could not read the LRCLIB match %s: %s", path, e)
        return SongLrc("unreadable")
    if _has_skip_tag(text):
        return SongLrc("skipped")
    return SongLrc("match", text, meta)


def ensure_lrc(
    song_path: Path, title: str, artist: str, sheet_lines: list[str], media_dur: float | None
) -> Path | None:
    """``lyrics/<stem>.lrc`` for ``song_path``: reuse on disk, else fetch +
    select + persist.

    Returns the path when a variant is available, ``None`` otherwise.
    Persists only successful selections -- a failed or empty search leaves
    no file, so the next call retries instead of baking in a transient
    failure. A skip marker counts as a file on disk, so it is returned as is
    and nothing is searched; so does a file that can't be read, which someone
    put there.
    """
    path = lrc_path(song_path)
    if path.is_file():
        return path
    records = search(title, artist)
    chosen = select_candidate(records, sheet_lines, media_dur)
    if chosen is None:
        logger.info("LRCLIB: no synced match for %r by %r", title, artist)
        return None
    write_lrc(path, chosen)
    return path
