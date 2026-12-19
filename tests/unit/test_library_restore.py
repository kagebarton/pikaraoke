"""Restoring an older version of a song from its regen_backups folder."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from pikaraoke.lib import library_restore
from pikaraoke.lib.alignment_capture import write_bundle
from pikaraoke.lib.library_restore import RestoreError, restore_version
from pikaraoke.lib.library_status import song_history
from pikaraoke.lib.version_pin import Pin, read_pin

STEM = "Song---dQw4w9WgXcQ"


def put(root: Path, sub: str, name: str, text: str) -> Path:
    path = root / sub / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def put_bundle(root: Path, stem: str, captured_at: str) -> None:
    put(root, "alignment_debug", f"{stem}.json", json.dumps({"captured_at": captured_at}))


def tree(folder: Path) -> dict[str, str]:
    """Every file in the four text folders, by relative path."""
    return {
        str(p.relative_to(folder)): p.read_text(encoding="utf-8")
        for sub in ("subtitles", "karaoke", "lyrics", "alignment_debug")
        for p in sorted((folder / sub).glob("*"))
        if (folder / sub).is_dir()
    }


@pytest.fixture
def library(tmp_path):
    """A song with a current version, a backed-up older one, and neighbours that must not move."""
    (tmp_path / f"{STEM}.mp4").write_bytes(b"")
    (tmp_path / f"{STEM}.live.mp4").write_bytes(b"")  # a song whose name starts with the stem's
    (tmp_path / "Other---aaaaaaaaaaa.mp4").write_bytes(b"")

    old = tmp_path / "regen_backups" / "20261101T000000Z"
    put_bundle(old, STEM, "2026-11-01T00:00:00Z")
    put(old, "subtitles", f"{STEM}.srt", "old srt")
    put(old, "karaoke", f"{STEM}.ass", "old ass")
    put(old, "lyrics", f"{STEM}.lrc", "old lrc")

    put_bundle(tmp_path, STEM, "2026-12-01T00:00:00Z")
    put(tmp_path, "karaoke", f"{STEM}.ass", "new ass")
    put(tmp_path, "lyrics", f"{STEM}.lrclib-auto.srt", "auto srt")  # the old version had none
    put(tmp_path, "karaoke", f"{STEM}.live.ass", "live ass")
    put(tmp_path, "karaoke", "Other---aaaaaaaaaaa.ass", "other ass")
    return tmp_path


def test_the_songs_files_become_exactly_the_backups(library):
    restore_version(library, STEM, "20261101T000000Z")

    files = tree(library)
    assert files[f"karaoke/{STEM}.ass"] == "old ass"
    assert files[f"subtitles/{STEM}.srt"] == "old srt"  # missing now, returned
    assert files[f"lyrics/{STEM}.lrc"] == "old lrc"
    assert f"lyrics/{STEM}.lrclib-auto.srt" not in files  # the old version lacked it
    assert json.loads(files[f"alignment_debug/{STEM}.json"])["captured_at"] == (
        "2026-11-01T00:00:00Z"
    )


def test_other_songs_files_are_untouched_including_a_sibling_sharing_the_prefix(library):
    restore_version(library, STEM, "20261101T000000Z")

    files = tree(library)
    assert files[f"karaoke/{STEM}.live.ass"] == "live ass"
    assert files["karaoke/Other---aaaaaaaaaaa.ass"] == "other ass"


def test_the_current_version_is_backed_up_first_and_restoring_back_is_a_restore(library):
    restore_version(library, STEM, "20261101T000000Z")

    versions = song_history(library / f"{STEM}.mp4")
    [current] = [e for e in versions if e.captured_at.startswith("2026-12")]
    assert current.backup is not None  # the version that was current now lives in a backup
    # Backup folders are named to the second; a second restore in the same second would share it.
    saved = library / "regen_backups" / current.backup
    saved.rename(saved.with_name("20261201T000000Z"))

    restore_version(library, STEM, "20261201T000000Z")

    files = tree(library)
    assert files[f"karaoke/{STEM}.ass"] == "new ass"
    assert files[f"lyrics/{STEM}.lrclib-auto.srt"] == "auto srt"


def test_the_song_is_pinned_to_the_version_restored(library):
    restore_version(library, STEM, "20261101T000000Z")

    assert read_pin(library, STEM) == Pin("2026-11-01T00:00:00Z", "20261101T000000Z")


def test_a_pin_in_the_backup_does_not_outlive_the_new_one(library):
    put(library / "regen_backups" / "20261101T000000Z", "alignment_debug", f"{STEM}.restored", "x")

    restore_version(library, STEM, "20261101T000000Z")

    assert read_pin(library, STEM).backup == "20261101T000000Z"


def test_a_new_bundle_ends_the_pin(library):
    restore_version(library, STEM, "20261101T000000Z")

    write_bundle(library / f"{STEM}.mp4", {"captured_at": "2026-12-20T00:00:00Z"})

    assert read_pin(library, STEM) is None


def test_a_failed_copy_puts_the_current_files_back_and_leaves_no_pin(library):
    before = tree(library)
    real_copy = library_restore.shutil.copy2
    calls = []

    def fail_on_the_second(src, dest):
        calls.append(src)
        if len(calls) == 2:
            raise OSError("disk full")
        return real_copy(src, dest)

    with patch.object(library_restore.shutil, "copy2", side_effect=fail_on_the_second):
        with pytest.raises(RestoreError, match="disk full"):
            restore_version(library, STEM, "20261101T000000Z")

    assert tree(library) == before
    assert read_pin(library, STEM) is None


@pytest.mark.parametrize(
    "backup", ["../regen_backups", "nope", "", ".", "..", "20261101T000000Z/.."]
)
def test_a_backup_that_is_not_a_folder_of_regen_backups_is_refused(library, backup):
    before = tree(library)

    with pytest.raises(RestoreError):
        restore_version(library, STEM, backup)

    assert tree(library) == before


def test_a_backup_with_no_version_of_this_song_is_refused(library):
    put_bundle(library / "regen_backups" / "20261102T000000Z", "Other---aaaaaaaaaaa", "2026-11-02")
    before = tree(library)

    with pytest.raises(RestoreError, match="no alignment version"):
        restore_version(library, STEM, "20261102T000000Z")

    assert tree(library) == before


def test_a_stem_with_regex_and_glob_characters_restores_only_its_own_files(tmp_path):
    stem = "A [B] (c) *? - Song---dQw4w9WgXcQ"
    (tmp_path / f"{stem}.mp4").write_bytes(b"")
    put_bundle(tmp_path / "regen_backups" / "20261101T000000Z", stem, "2026-11-01T00:00:00Z")
    put(tmp_path / "regen_backups" / "20261101T000000Z", "karaoke", f"{stem}.ass", "old")
    put_bundle(tmp_path, stem, "2026-12-01T00:00:00Z")
    put(tmp_path, "karaoke", f"{stem}.ass", "new")
    put(tmp_path, "karaoke", "A.ass", "someone else's")

    restore_version(tmp_path, stem, "20261101T000000Z")

    assert (tmp_path / "karaoke" / f"{stem}.ass").read_text(encoding="utf-8") == "old"
    assert (tmp_path / "karaoke" / "A.ass").read_text(encoding="utf-8") == "someone else's"
