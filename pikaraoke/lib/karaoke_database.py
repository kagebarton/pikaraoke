"""SQLite database layer for persistent song library storage."""

import os
import sqlite3
import threading
from collections.abc import Iterable

from pikaraoke.lib.get_platform import get_data_directory


def detect_format(file_path: str) -> str:
    """The ``format`` column's value for a song file: its extension, lowercased."""
    return os.path.splitext(file_path)[1].lstrip(".").lower()


_SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS songs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT UNIQUE NOT NULL,
    youtube_id TEXT,
    format TEXT NOT NULL,
    artist TEXT,
    title TEXT,
    variant TEXT,
    year INTEGER,
    genre TEXT,
    metadata_status TEXT DEFAULT 'pending',
    enrichment_attempts INTEGER DEFAULT 0,
    last_enrichment_attempt TEXT,
    loudnorm_offset_db REAL,  -- unused; other branches sharing this database still read it
    pipeline_state TEXT NOT NULL DEFAULT 'skipped',
    view_count INTEGER,
    language TEXT,  -- 'zh' or 'yue' once picked for a Chinese song, else NULL
    video_crop TEXT,  -- bar_detect's Detection.to_db(); NULL never scanned, '' could not decide
    crop_detector_version INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_youtube_id ON songs(youtube_id);
CREATE INDEX IF NOT EXISTS idx_artist ON songs(artist);
CREATE INDEX IF NOT EXISTS idx_title ON songs(title);
CREATE INDEX IF NOT EXISTS idx_metadata_status ON songs(metadata_status);

CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


class KaraokeDatabase:
    """Persistent song library backed by SQLite.

    Pure data layer with no filesystem operations. All paths are stored as
    native OS strings (str(path), never as_posix()).
    """

    def __init__(self, db_path: str | None = None) -> None:
        if db_path is None:
            db_path = os.path.join(get_data_directory(), "pikaraoke.db")
        self._db_path = db_path
        # All operations (including reads) share a single connection, so the
        # lock is required for thread safety -- Python's sqlite3.Connection is
        # not thread-safe even with check_same_thread=False. WAL mode benefits
        # crash recovery and write performance; Python-level read concurrency
        # would require separate connections per reader.
        self._lock = threading.Lock()
        self._conn = self._connect()
        self._create_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _create_schema(self) -> None:
        self._conn.executescript(_SCHEMA)
        self._add_missing_columns()
        with self._conn:
            self._conn.execute("PRAGMA user_version = 2")

    def _add_missing_columns(self) -> None:
        """Add the loudnorm_offset_db, pipeline_state, view_count, language, video_crop and
        crop_detector_version columns where missing.

        Checked on every start, whatever user_version says: a database an
        earlier backing_loudness build moved to v3 lost loudnorm_offset_db, and
        other branches sharing it still read that column.

        Defaults: pipeline_state='skipped' so pre-upgrade rows back-migrate
        without triggering a reprocess backlog. The new-song insert path
        writes 'pending' explicitly via build_song_record.
        """
        cols = {row[1] for row in self._conn.execute("PRAGMA table_info(songs)")}
        with self._conn:
            if "loudnorm_offset_db" not in cols:
                self._conn.execute("ALTER TABLE songs ADD COLUMN loudnorm_offset_db REAL")
            if "pipeline_state" not in cols:
                self._conn.execute(
                    "ALTER TABLE songs ADD COLUMN pipeline_state TEXT " "NOT NULL DEFAULT 'skipped'"
                )
            if "view_count" not in cols:
                self._conn.execute("ALTER TABLE songs ADD COLUMN view_count INTEGER")
            if "language" not in cols:
                self._conn.execute("ALTER TABLE songs ADD COLUMN language TEXT")
            if "video_crop" not in cols:
                self._conn.execute("ALTER TABLE songs ADD COLUMN video_crop TEXT")
            if "crop_detector_version" not in cols:
                self._conn.execute("ALTER TABLE songs ADD COLUMN crop_detector_version INTEGER")

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    def get_all_song_paths(self) -> list[str]:
        """Return all song file paths (unsorted; SongList handles sort order)."""
        with self._lock:
            rows = self._conn.execute("SELECT file_path FROM songs").fetchall()
            return [row[0] for row in rows]

    def get_song_count(self) -> int:
        """Return the total number of songs in the library."""
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM songs").fetchone()[0]

    # ------------------------------------------------------------------
    # Batch write operations (used by LibraryScanner)
    # ------------------------------------------------------------------

    def insert_songs(self, songs: list[dict]) -> None:
        """Batch-insert song records. Silently ignores duplicate file_paths."""
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT OR IGNORE INTO songs (file_path, youtube_id, format, pipeline_state)
                VALUES (:file_path, :youtube_id, :format, :pipeline_state)
                """,
                songs,
            )

    def update_paths(self, moves: list[tuple[str, str]]) -> None:
        """Batch-update file paths for moved songs.

        Args:
            moves: List of (old_path, new_path) tuples.
        """
        with self._lock, self._conn:
            self._conn.executemany(
                "UPDATE songs SET file_path = ?, updated_at = CURRENT_TIMESTAMP WHERE file_path = ?",
                [(new, old) for old, new in moves],
            )

    def delete_by_paths(self, file_paths: list[str]) -> None:
        """Batch-delete songs by file path."""
        with self._lock, self._conn:
            self._conn.executemany(
                "DELETE FROM songs WHERE file_path = ?",
                [(p,) for p in file_paths],
            )

    def apply_scan_diff(
        self,
        moves: list[tuple[str, str]],
        inserts: list[dict],
        deletes: list[str],
    ) -> None:
        """Apply a complete scan diff atomically in a single transaction."""
        with self._lock, self._conn:
            if moves:
                self._conn.executemany(
                    "UPDATE songs SET file_path = ?, format = ?, updated_at = CURRENT_TIMESTAMP"
                    " WHERE file_path = ?",
                    [(new, detect_format(new), old) for old, new in moves],
                )
            if inserts:
                self._conn.executemany(
                    """
                    INSERT OR IGNORE INTO songs (file_path, youtube_id, format, pipeline_state)
                    VALUES (:file_path, :youtube_id, :format, :pipeline_state)
                    """,
                    inserts,
                )
            if deletes:
                self._conn.executemany(
                    "DELETE FROM songs WHERE file_path = ?",
                    [(p,) for p in deletes],
                )

    # ------------------------------------------------------------------
    # Single-record write operations (delegate to batch methods)
    # ------------------------------------------------------------------

    def delete_by_path(self, file_path: str) -> None:
        """Delete a single song by file path (UI-triggered delete)."""
        self.delete_by_paths([file_path])

    def update_path(self, old_path: str, new_path: str) -> None:
        """Update a single song's file path (UI-triggered rename)."""
        self.update_paths([(old_path, new_path)])

    # ------------------------------------------------------------------
    # Pipeline state methods
    # ------------------------------------------------------------------

    def set_pipeline_state(self, file_path: str, state: str) -> None:
        """Set 'pending' | 'ready' | 'failed' | 'skipped'."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE songs SET pipeline_state = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE file_path = ?",
                (state, file_path),
            )

    def get_pipeline_state(self, file_path: str) -> str | None:
        """Return the pipeline_state for a song, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT pipeline_state FROM songs WHERE file_path = ?",
                (file_path,),
            ).fetchone()
            return row[0] if row else None

    def get_paths_by_pipeline_state(self, states: Iterable[str]) -> list[str]:
        """Return the file_path of every song whose pipeline_state is one of ``states``."""
        states = tuple(states)
        if not states:
            return []
        placeholders = ",".join("?" * len(states))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT file_path FROM songs WHERE pipeline_state IN ({placeholders})",
                states,
            ).fetchall()
        return [row[0] for row in rows]

    # ------------------------------------------------------------------
    # Language (the Chinese language a user picked)
    # ------------------------------------------------------------------

    def set_language(self, file_path: str, language: str | None) -> None:
        """Store the song's picked language ('zh' or 'yue'), or clear it with None."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE songs SET language = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE file_path = ?",
                (language, file_path),
            )

    def get_language(self, file_path: str) -> str | None:
        """Return the song's picked language, or None when none is set."""
        with self._lock:
            row = self._conn.execute(
                "SELECT language FROM songs WHERE file_path = ?", (file_path,)
            ).fetchone()
        return row[0] if row else None

    # ------------------------------------------------------------------
    # Popularity (YouTube view count, read once)
    # ------------------------------------------------------------------

    def set_popularity(self, file_path: str, view_count: int) -> None:
        """Store the song's YouTube view count, as read when it was filled."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE songs SET view_count = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE file_path = ?",
                (view_count, file_path),
            )

    def get_songs_missing_popularity(self) -> list[tuple[str, str]]:
        """Return (file_path, youtube_id) of every song with a YouTube ID and no view count yet."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT file_path, youtube_id FROM songs "
                "WHERE youtube_id IS NOT NULL AND view_count IS NULL"
            ).fetchall()
        return [(path, video_id) for path, video_id in rows]

    def get_popularity(self) -> dict[str, int]:
        """Return the view count of every song that has one, by file_path."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT file_path, view_count FROM songs WHERE view_count IS NOT NULL"
            ).fetchall()
        return dict(rows)

    # ------------------------------------------------------------------
    # Black bars (bar_detect)
    # ------------------------------------------------------------------

    def set_video_crop(self, file_path: str, value: str, version: int) -> None:
        """Store a bar detection result: ``Detection.to_db()``, or '' for "could not decide"."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE songs SET video_crop = ?, crop_detector_version = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE file_path = ?",
                (value, version, file_path),
            )

    def clear_video_crop(self, file_path: str) -> None:
        """Forget the song's bar detection, so the next sweep scans it again."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE songs SET video_crop = NULL, crop_detector_version = NULL, "
                "updated_at = CURRENT_TIMESTAMP WHERE file_path = ?",
                (file_path,),
            )

    def get_video_crop(self, file_path: str) -> str | None:
        """Return the stored detection ('' included), or None for no row or never scanned."""
        with self._lock:
            row = self._conn.execute(
                "SELECT video_crop FROM songs WHERE file_path = ?", (file_path,)
            ).fetchone()
        return row[0] if row else None

    def get_songs_needing_crop_scan(self, version: int, formats: Iterable[str]) -> list[str]:
        """Return paths of videos with no detection, or one from a detector older than `version`."""
        formats = list(formats)
        placeholders = ",".join("?" * len(formats))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT file_path FROM songs WHERE format IN ({placeholders}) AND "
                "(video_crop IS NULL OR crop_detector_version IS NULL OR crop_detector_version < ?)",
                (*formats, version),
            ).fetchall()
        return [row[0] for row in rows]

    # ------------------------------------------------------------------
    # Metadata (app-level key-value store)
    # ------------------------------------------------------------------

    def get_metadata(self, key: str) -> str | None:
        """Return the value for a metadata key, or None if not set."""
        with self._lock:
            row = self._conn.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
            return row[0] if row else None

    def set_metadata(self, key: str, value: str) -> None:
        """Set a metadata key-value pair (upsert)."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)",
                (key, value),
            )

    # ------------------------------------------------------------------
    # Maintenance
    # ------------------------------------------------------------------

    def check_integrity(self) -> tuple[bool, str]:
        """Run PRAGMA integrity_check. Returns (ok, message)."""
        with self._lock:
            result = self._conn.execute("PRAGMA integrity_check").fetchone()[0]
            return result == "ok", result

    def close(self) -> None:
        """Close the database connection."""
        with self._lock:
            self._conn.close()
