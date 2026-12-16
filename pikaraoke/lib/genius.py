"""Genius.com API client and selection-sidecar I/O.

``GeniusClient`` wraps ``lyricsgenius.Genius`` with a ``threading.Lock``
so the same instance can be shared safely across Flask request threads and
the pipeline orchestrator thread (the underlying ``requests.Session`` is
not thread-safe).

An empty ``api_token`` produces a client whose :meth:`search` always
returns ``[]`` and whose :meth:`fetch_lyrics` always raises
:class:`GeniusUnavailable`.  Callers never need to check for ``None`` —
see Design Decision 2.

The sidecar helpers (``write_choice``, ``read_choice``, ``delete_choice``)
are module-level functions because they are stateless; the call sites
(route handler, pipeline stage) are in different threads with no shared
object to inject into.
"""

from __future__ import annotations

import json
import logging
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

import lyricsgenius

from pikaraoke.lib.get_platform import get_temp_directory

logger = logging.getLogger(__name__)

# Hits Genius returns per query. A caller that must not lose any of them passes it as ``limit``.
HITS_PER_QUERY = 20
# Hits a list shows: a typed search's, and the title search's after ordering.
HITS_LISTED = 8

# ---------------------------------------------------------------------------
# Exception
# ---------------------------------------------------------------------------


class GeniusUnavailable(Exception):
    """Raised when Genius is configured but a request fails."""


# The failure for a run whose Genius pick Genius doesn't return and that has no caption to
# fall back to: listing the song for a pick again would ask for the same pick.
PICKED_LYRICS_UNAVAILABLE = (
    "Genius didn't return the lyrics picked for this song. Retry when Genius answers."
)


# ---------------------------------------------------------------------------
# Data class for search hits
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GeniusHit:
    id: int
    title: str
    artist: str
    primary_artist: str = ""  # the first-named act alone; the artist line when empty
    year: int | None = None
    views: int = 0  # page views; 0 when Genius gives none


@dataclass(frozen=True)
class GeniusSong:
    """A fetched song: lyrics plus the canonical title/artist."""

    text: str
    title: str
    artist: str


# ---------------------------------------------------------------------------
# GeniusClient
# ---------------------------------------------------------------------------


def _hit_from(result: dict, artist_name: str) -> GeniusHit:
    """One Genius search result as a hit; a page's year or views Genius does not give read as
    ``None`` and 0."""
    return GeniusHit(
        id=result["id"],
        title=result["title"],
        artist=artist_name,
        primary_artist=(result.get("primary_artist") or {}).get("name") or "",
        year=(result.get("release_date_components") or {}).get("year"),
        views=(result.get("stats") or {}).get("pageviews") or 0,
    )


class GeniusClient:
    """Thread-safe wrapper around ``lyricsgenius.Genius``.

    Always constructed — even with an empty token — so callers never need
    to check for ``None``.  An empty token produces a client whose
    ``search()`` returns ``[]`` and ``fetch_lyrics()`` raises
    ``GeniusUnavailable`` immediately (no network call).
    """

    def __init__(self, api_token: str = "", timeout: float = 15.0) -> None:
        self._token = api_token
        self._timeout = timeout
        self._lock = threading.Lock()

        # Suppress noisy lyricsgenius INFO logs (e.g. "Done.")
        logging.getLogger("lyricsgenius").setLevel(logging.WARNING)

        if api_token:
            self._genius = lyricsgenius.Genius(api_token, timeout=timeout)
            # Headers ([Verse], [Chorus: Brian], etc.) are stripped server-side
            # by the lyricsgenius lib so the aligner sees only sung text — no
            # bracketed metadata to confuse whisper alignment.
            self._genius.remove_section_headers = True
            self._genius.skip_non_songs = True
        else:
            self._genius = None  # type: ignore[assignment]

    # -- Search -------------------------------------------------------------

    def search(self, query: str, limit: int = HITS_LISTED) -> list[GeniusHit]:
        """Search Genius for songs.  Returns ``[]`` when there is no token or nothing matches.

        Raises :class:`GeniusUnavailable` when the request or its answer fails, so an
        outage isn't read as "found nothing".

        Filters: type == "song"; drops Genius's own accounts (translations in
        every language) unless the query names Genius, then only translation
        accounts. Genius Romanizations always passes, for mixed-language songs.
        Also drops "Deleted Artist" pages (some queries return nothing else) and
        pages flagged instrumental.
        """
        if not self._token or self._genius is None:
            return []

        with self._lock:
            try:
                data = self._genius.search(query, per_page=HITS_PER_QUERY, type_="song")
            except Exception as e:
                logger.warning("Genius search failed: %s", e)
                raise GeniusUnavailable(f"Genius search failed: {e}") from e

        if not data:
            return []

        query_has_genius = "genius" in query.lower()
        blocked_term = "translation" if query_has_genius else "genius"

        hits: list[GeniusHit] = []
        try:
            for h in (data.get("sections") or [{}])[0].get("hits", []):
                if h.get("type") != "song":
                    continue
                result = h.get("result", {})
                artist_name = result.get("artist_names") or result.get("primary_artist", {}).get(
                    "name", ""
                )
                artist_lower = artist_name.lower()
                if blocked_term in artist_lower and "romaniz" not in artist_lower:
                    continue
                if "deleted artist" in artist_lower or result.get("instrumental"):
                    continue
                hits.append(_hit_from(result, artist_name))
                if len(hits) >= limit:
                    break
        except (KeyError, AttributeError, TypeError) as e:
            # A malformed response shape (None section, null primary_artist, hit
            # missing id/title) is a failed search, not an unhandled exception.
            logger.warning("Genius search response parse failed: %s", e)
            raise GeniusUnavailable(f"Genius search answer unreadable: {e}") from e

        return hits

    # -- Fetch lyrics -------------------------------------------------------

    def fetch_song(self, genius_id: int) -> GeniusSong:
        """Scrape a specific song id: lyrics plus its canonical title/artist.

        Raises :class:`GeniusUnavailable` on any error or when the scraped
        page yields empty lyrics.  Lyrics have section headers removed (see
        ``remove_section_headers`` in ``__init__``); the canonical
        title/artist feed the LRCLIB structured search.
        """
        if not self._token or self._genius is None:
            raise GeniusUnavailable("Genius API token not configured")

        with self._lock:
            try:
                song = self._genius.search_song(song_id=genius_id)
            except Exception as e:
                raise GeniusUnavailable(f"Genius fetch failed for id {genius_id}: {e}") from e

        if not song or not song.lyrics:
            raise GeniusUnavailable(f"Genius returned empty lyrics for id {genius_id}")

        return GeniusSong(text=song.lyrics, title=song.title or "", artist=song.artist or "")

    def fetch_lyrics(self, genius_id: int) -> str:
        """Scrape lyrics for a specific song id (text only).

        Thin wrapper over :meth:`fetch_song` for callers that don't need the
        canonical key.
        """
        return self.fetch_song(genius_id).text


# ---------------------------------------------------------------------------
# Selection sidecar I/O
# ---------------------------------------------------------------------------

CHOICES_SUBDIR = "lyric_choices"


def choices_dir() -> Path:
    """Return ``<get_temp_directory()>/lyric_choices/``, creating it if missing."""
    d = Path(get_temp_directory()) / CHOICES_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_choice(yt_id: str, payload: dict) -> Path:
    """Atomic write (tmpfile + rename) of choice JSON.

    Overwrites any existing choice for the same *yt_id*.
    """
    target = choices_dir() / f"{yt_id}.json"
    payload.setdefault("yt_id", yt_id)

    # Atomic write: write to a temp file in the same directory, then rename.
    fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), prefix=f".{yt_id}-", suffix=".json")
    try:
        import os

        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        # replace is atomic when source and dest are on the same filesystem, and it
        # overwrites an existing choice on Windows too, where rename raises
        Path(tmp_path).replace(target)
    except Exception:
        # Clean up the temp file on failure
        try:
            Path(tmp_path).unlink()
        except OSError:
            pass
        raise

    return target


def read_choice(yt_id: str) -> dict | None:
    """Return the choice dict, or ``None`` if absent / unparseable."""
    target = choices_dir() / f"{yt_id}.json"
    if not target.is_file():
        return None
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to read choice file %s: %s", target, e)
        return None


def delete_choice(yt_id: str) -> None:
    """Idempotent removal of the choice file."""
    target = choices_dir() / f"{yt_id}.json"
    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass
