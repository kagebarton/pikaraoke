"""Filesystem scanner that synchronises the song directory with the database."""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass

from pikaraoke.lib.karaoke_database import KaraokeDatabase
from pikaraoke.lib.metadata_parser import extract_youtube_id
from pikaraoke.lib.song_list import SongList

_VALID_EXTENSIONS = SongList.VALID_EXTENSIONS


def build_song_record(file_path: str, *, pipeline_state: str = "skipped") -> dict:
    """Construct a song dict ready for KaraokeDatabase.insert_songs().

    Args:
        file_path: Full path to the song file.
        pipeline_state: 'skipped' for bulk scan, 'pending' for new downloads.
    """
    return {
        "file_path": file_path,
        "youtube_id": extract_youtube_id(file_path),
        "format": _detect_format(file_path),
        "pipeline_state": pipeline_state,
    }


def _detect_format(file_path: str) -> str:
    """Detect the song format from its extension."""
    return os.path.splitext(file_path)[1].lstrip(".").lower()


@dataclass
class ScanResult:
    added: int
    moved: int
    deleted: int
    circuit_tripped: bool


class LibraryScanner:
    """Scans the song directory and synchronises it with the KaraokeDatabase.

    Handles move detection (by basename, then by YouTube ID so a renamed song
    keeps its row) and a circuit breaker to protect against mass deletion
    when the song drive is unmounted.
    """

    CIRCUIT_BREAKER_THRESHOLD = 0.5
    _METADATA_KEY = "last_scan_directory"

    def __init__(self, db: KaraokeDatabase) -> None:
        self._db = db

    def scan(self, songs_dir: str) -> ScanResult:
        """Synchronise the database with the filesystem.

        Algorithm:
        1. Walk disk to collect current paths.
        2. Diff against DB paths to find new and gone files.
        3. Move detection: unambiguous basename matches, then unambiguous
           YouTube ID matches (a rename), are treated as moves rather than
           delete+insert.
        4. Circuit-breaker check: if >50% of truly missing songs (after
           accounting for moves), skip deletes — unless the scan directory
           changed, in which case the breaker is bypassed.
        5. Apply path updates (moves), inserts, and deletes to the DB.
        """
        last_dir = self._db.get_metadata(self._METADATA_KEY)

        disk_paths = self._walk_disk(songs_dir)
        logging.info(f"Scan: found {len(disk_paths)} song(s) on disk")
        db_paths = set(self._db.get_all_song_paths())

        # Detect directory change. If metadata exists, compare directly.
        # If not (first scan after upgrade), infer from whether any DB paths
        # fall under the current scan directory.
        if last_dir is not None:
            directory_changed = os.path.normcase(last_dir) != os.path.normcase(songs_dir)
        elif db_paths:
            prefix = os.path.normcase(songs_dir + os.sep)
            directory_changed = not any(os.path.normcase(p).startswith(prefix) for p in db_paths)
        else:
            directory_changed = False

        new_on_disk = disk_paths - db_paths
        gone_from_disk = db_paths - disk_paths

        moves = self._detect_moves(gone_from_disk, new_on_disk)
        moved_old = {old for old, _ in moves}
        moved_new = {new for _, new in moves}

        to_insert = new_on_disk - moved_new
        to_delete = gone_from_disk - moved_old

        # Circuit breaker evaluates truly missing songs (after move detection),
        # so relocated files don't falsely trigger it.
        # Bypass when the scan directory changed — the user intentionally moved.
        if directory_changed:
            circuit_tripped = False
            if to_delete:
                logging.info(
                    f"Scan directory changed ({last_dir} -> {songs_dir}), "
                    f"bypassing circuit breaker for {len(to_delete)} deletion(s)"
                )
        else:
            circuit_tripped = self._check_circuit_breaker(len(to_delete), len(db_paths))

        records = [build_song_record(p) for p in to_insert]
        deletes = list(to_delete) if to_delete and not circuit_tripped else []

        self._db.apply_scan_diff(moves, records, deletes)

        if moves:
            logging.info(f"Scan: moved {len(moves)} song(s)")
        if to_insert:
            logging.info(f"Scan: added {len(to_insert)} song(s)")
        deleted = len(deletes)
        if deleted:
            logging.info(f"Scan: deleted {deleted} song(s)")

        if last_dir != songs_dir:
            self._db.set_metadata(self._METADATA_KEY, songs_dir)

        return ScanResult(
            added=len(to_insert),
            moved=len(moves),
            deleted=deleted,
            circuit_tripped=circuit_tripped,
        )

    def _walk_disk(self, songs_dir: str) -> set[str]:
        """Walk the directory tree and collect paths of valid song files."""
        found: set[str] = set()
        for dirpath, _dirnames, filenames in os.walk(songs_dir):
            for filename in filenames:
                if os.path.splitext(filename)[1].lower() in _VALID_EXTENSIONS:
                    found.add(os.path.join(dirpath, filename))
        return found

    def _detect_moves(self, gone: set[str], new: set[str]) -> list[tuple[str, str]]:
        """Pair gone paths with new paths that are the same song (strict 1:1 only).

        Two passes: first by basename (a song moved between folders), then,
        for what is left, by YouTube ID (a song renamed, here or on the other
        machine sharing the library). A pair is only accepted when exactly one
        gone and exactly one new path share the key. Paths without an ID take
        no part in the second pass.
        """
        moves = self._pair_by_key(gone, new, os.path.basename)
        gone = gone - {old for old, _ in moves}
        new = new - {path for _, path in moves}
        return moves + self._pair_by_key(gone, new, extract_youtube_id)

    @staticmethod
    def _pair_by_key(
        gone: set[str], new: set[str], key: Callable[[str], str | None]
    ) -> list[tuple[str, str]]:
        """Pair gone and new paths that are alone on their side with the same key."""
        old_by_key: dict[str, list[str]] = {}
        for path in gone:
            if (k := key(path)) is not None:
                old_by_key.setdefault(k, []).append(path)
        new_by_key: dict[str, list[str]] = {}
        for path in new:
            if (k := key(path)) is not None:
                new_by_key.setdefault(k, []).append(path)

        return [
            (old_paths[0], new_by_key[k][0])
            for k, old_paths in old_by_key.items()
            if len(old_paths) == 1 and len(new_by_key.get(k, [])) == 1
        ]

    def _check_circuit_breaker(self, gone_count: int, db_count: int) -> bool:
        """Return True if the deletion ratio exceeds the safe threshold."""
        if db_count == 0 or gone_count == 0:
            return False
        return (gone_count / db_count) > self.CIRCUIT_BREAKER_THRESHOLD
