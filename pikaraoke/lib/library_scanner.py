"""Filesystem scanner that synchronises the song directory with the database."""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from pikaraoke.lib.karaoke_database import KaraokeDatabase, detect_format
from pikaraoke.lib.metadata_parser import extract_video_id, extract_youtube_id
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
        "format": detect_format(file_path),
        "pipeline_state": pipeline_state,
    }


class ScanHalt(Enum):
    """Why a scan kept the songs it found missing instead of deleting them."""

    BREAKER = "more than half the library is missing"
    EMPTY_DISK = "no songs were found in the song folder"


@dataclass
class ScanResult:
    added: int
    moved: int
    deleted: int
    halt: ScanHalt | None = None


@dataclass
class ScanPreview:
    """What a scan would do, for the Force Sync confirmation."""

    on_disk: int
    new: int
    moved: int
    missing: int


@dataclass
class _ScanPlan:
    """The diff between the song directory and the database; nothing written yet."""

    last_dir: str | None
    directory_changed: bool
    on_disk: int
    db_count: int
    moves: list[tuple[str, str]]
    to_insert: set[str]
    to_delete: set[str]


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

    def scan(self, songs_dir: str, *, force: bool = False) -> ScanResult:
        """Synchronise the database with the filesystem.

        Algorithm:
        1. Diff the disk against the DB (``_plan``): new and gone files, with
           unambiguous basename matches, then unambiguous YouTube ID matches
           (a rename), treated as moves rather than delete+insert.
        2. Decide whether the gone songs may be deleted (``_halt``).
        3. Apply path updates (moves), inserts, and deletes to the DB.

        ``force`` makes this a Force Sync: the admin confirmed the preview's
        counts, so the gone songs are removed past the circuit breaker.
        """
        plan = self._plan(songs_dir)
        logging.info(f"Scan: found {plan.on_disk} song(s) on disk")

        halt = self._halt(plan, songs_dir, force) if plan.to_delete else None
        records = [build_song_record(p) for p in plan.to_insert]
        deletes = [] if halt else list(plan.to_delete)

        self._db.apply_scan_diff(plan.moves, records, deletes)

        if plan.moves:
            logging.info(f"Scan: moved {len(plan.moves)} song(s)")
        if plan.to_insert:
            logging.info(f"Scan: added {len(plan.to_insert)} song(s)")
        deleted = len(deletes)
        if deleted:
            logging.info(f"Scan: deleted {deleted} song(s)")

        # A halted scan leaves the old library in place, so the next sync must
        # still see the directory change.
        if plan.last_dir != songs_dir and halt is None:
            self._db.set_metadata(self._METADATA_KEY, songs_dir)

        return ScanResult(
            added=len(plan.to_insert),
            moved=len(plan.moves),
            deleted=deleted,
            halt=halt,
        )

    def _halt(self, plan: _ScanPlan, songs_dir: str, force: bool) -> ScanHalt | None:
        """Return why the gone songs must be kept, or None to delete them.

        No song on disk means a wrong directory, never a rename, so even a
        Force Sync keeps them. A Force Sync skips the breaker, and so does a
        changed scan directory, a move the user made on purpose.
        """
        if plan.on_disk == 0:
            return ScanHalt.EMPTY_DISK
        if force:
            return None
        if plan.directory_changed:
            logging.info(
                f"Scan directory changed ({plan.last_dir} -> {songs_dir}), "
                f"bypassing circuit breaker for {len(plan.to_delete)} deletion(s)"
            )
            return None
        if self._check_circuit_breaker(len(plan.to_delete), plan.db_count):
            return ScanHalt.BREAKER
        return None

    def preview(self, songs_dir: str) -> ScanPreview:
        """Count what a scan would do, from the same diff ``scan`` applies."""
        plan = self._plan(songs_dir)
        return ScanPreview(
            on_disk=plan.on_disk,
            new=len(plan.to_insert),
            moved=len(plan.moves),
            missing=len(plan.to_delete),
        )

    def _plan(self, songs_dir: str) -> _ScanPlan:
        """Read the DB, then walk the disk; write nothing.

        The DB is read first so a song the app downloads during the walk shows
        up as a new path, never as a gone one. A rename during the walk can
        still look like a gone path plus a new one, since the files move
        before the DB row does.
        """
        last_dir = self._db.get_metadata(self._METADATA_KEY)
        db_paths = set(self._db.get_all_song_paths())
        disk_paths = self._walk_disk(songs_dir)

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
        return _ScanPlan(
            last_dir=last_dir,
            directory_changed=directory_changed,
            on_disk=len(disk_paths),
            db_count=len(db_paths),
            moves=moves,
            to_insert=new_on_disk - {new for _, new in moves},
            to_delete=gone_from_disk - {old for old, _ in moves},
        )

    def _walk_disk(self, songs_dir: str) -> set[str]:
        """Collect the song files under ``songs_dir``, logging any folder that could not be read."""
        found: set[str] = set()

        def on_error(err: OSError) -> None:
            logging.error(f"Scan: cannot read {err.filename}: {err.strerror}")

        for dirpath, _dirnames, filenames in os.walk(songs_dir, onerror=on_error):
            for filename in filenames:
                if os.path.splitext(filename)[1].lower() in _VALID_EXTENSIONS:
                    found.add(os.path.join(dirpath, filename))
        return found

    def _detect_moves(self, gone: set[str], new: set[str]) -> list[tuple[str, str]]:
        """Pair gone paths with new paths that are the same song (strict 1:1 only).

        Two passes: first by basename (a song moved between folders), then,
        for what is left, by video ID, YouTube or Bilibili (a song renamed, here or on the other
        machine sharing the library). A pair is only accepted when exactly one
        gone and exactly one new path share the key. Paths without an ID take
        no part in the second pass.
        """
        moves = self._pair_by_key(gone, new, os.path.basename)
        gone = gone - {old for old, _ in moves}
        new = new - {path for _, path in moves}
        return moves + self._pair_by_key(gone, new, extract_video_id)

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
