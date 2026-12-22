"""Put an older alignment version of a song back, exactly as it was backed up.

The song's files in ``subtitles/``, ``karaoke/``, ``lyrics/`` and ``alignment_debug/`` become
what the chosen ``regen_backups/`` folder holds, and the song is pinned (see
:mod:`~pikaraoke.lib.version_pin`) so a default bulk run leaves it alone. The caller holds the
song (``song_held_for_change``): no job may be writing its files.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from pikaraoke.lib.library_regen import (
    BACKUP_ROOT,
    backup_text_folders,
    read_bundle,
    song_text_files,
)
from pikaraoke.lib.version_pin import Pin, write_pin

logger = logging.getLogger(__name__)


class RestoreError(Exception):
    """A restore did not happen; the message is for the admin."""


def restore_version(folder: Path, stem: str, backup: str) -> None:
    """Make the song's files exactly those of ``regen_backups/<backup>``, then pin the song.

    The current files are backed up first, so a restore is undone by restoring that backup.
    If a file can't be removed or copied, the song's files are put back from that backup and
    :class:`RestoreError` is raised.
    """
    source = folder / BACKUP_ROOT / backup
    # The name comes from the browser: only a direct child of regen_backups/ is a backup.
    if backup in ("", ".", "..") or Path(backup).name != backup or not source.is_dir():
        raise RestoreError("That version's backup is gone.")
    bundle = read_bundle(source, stem)
    if bundle is None or not bundle.get("captured_at"):
        raise RestoreError("That backup holds no alignment version of this song.")

    try:
        current = backup_text_folders(folder, stems=[stem])
    except OSError as e:
        logger.error("Backup before restoring %s failed: %s", stem, e)
        raise RestoreError(f"Could not back up the current version: {e}") from e
    try:
        _replace_files(folder, stem, source)
        write_pin(folder, stem, Pin(captured_at=bundle["captured_at"], backup=backup))
    except OSError as e:
        logger.exception("Restoring %s from %s failed", stem, backup)
        _put_back(folder, stem, current)
        raise RestoreError(f"Could not restore the version: {e}") from e


def _replace_files(folder: Path, stem: str, source: Path | None) -> None:
    """Delete the song's files from the four folders, then copy in those ``source`` holds."""
    for path in song_text_files(folder, stem):
        path.unlink()
    if source is None:
        return
    for path in song_text_files(folder, stem, base=source):
        dest = folder / path.parent.name / path.name
        dest.parent.mkdir(exist_ok=True)
        shutil.copy2(path, dest)


def _put_back(folder: Path, stem: str, current: Path | None) -> None:
    """Return the song's files to the backup taken before the restore (logged if that fails)."""
    try:
        _replace_files(folder, stem, current)
    except OSError:
        logger.exception(
            "Putting %s back from %s failed; its files are in that backup", stem, current
        )
