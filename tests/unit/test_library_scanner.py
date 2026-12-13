"""Unit tests for LibraryScanner."""

from unittest.mock import patch

import pytest

from pikaraoke.lib.karaoke_database import KaraokeDatabase
from pikaraoke.lib.library_scanner import LibraryScanner, ScanHalt, build_song_record


@pytest.fixture
def db(tmp_path):
    d = KaraokeDatabase(str(tmp_path / "test.db"))
    yield d
    d.close()


@pytest.fixture
def scanner(db):
    return LibraryScanner(db)


def _make_song(directory, name="Song---dQw4w9WgXcQ.mp4"):
    path = directory / name
    path.write_text("fake")
    return path


def _seed_songs(directory, count=10):
    """Create numbered song files and return their paths."""
    songs = []
    for i in range(count):
        s = directory / f"Song{i}---{'a' * 10}{i}.mp4"
        s.write_text("fake")
        songs.append(s)
    return songs


class TestScanEmptyDirectory:
    def test_empty_dir_returns_zero_counts(self, scanner, tmp_path):
        result = scanner.scan(str(tmp_path))
        assert result.added == 0
        assert result.moved == 0
        assert result.deleted == 0
        assert result.halt is None


class TestScanAddsFiles:
    def test_new_files_are_added(self, scanner, db, tmp_path):
        _make_song(tmp_path, "SongA---aaaaaaaaaaa.mp4")
        _make_song(tmp_path, "SongB---bbbbbbbbbbb.mp3")
        result = scanner.scan(str(tmp_path))
        assert result.added == 2
        assert db.get_song_count() == 2

    def test_existing_files_not_re_added(self, scanner, db, tmp_path):
        _make_song(tmp_path)
        scanner.scan(str(tmp_path))
        result = scanner.scan(str(tmp_path))
        assert result.added == 0
        assert db.get_song_count() == 1

    def test_ignores_non_song_files(self, scanner, db, tmp_path):
        (tmp_path / "readme.txt").write_text("not a song")
        result = scanner.scan(str(tmp_path))
        assert result.added == 0

    def test_scans_subdirectories(self, scanner, db, tmp_path):
        subdir = tmp_path / "artist"
        subdir.mkdir()
        _make_song(subdir, "Song---aaaaaaaaaaa.mp4")
        result = scanner.scan(str(tmp_path))
        assert result.added == 1


class TestScanDeletesFiles:
    def test_deleted_file_is_removed_from_db(self, scanner, db, tmp_path):
        # Use 3 songs so deleting 1 (33%) stays below the 50% circuit-breaker threshold
        songs = [_make_song(tmp_path, f"Song{i}---{'a' * 10}{i}.mp4") for i in range(3)]
        scanner.scan(str(tmp_path))
        songs[0].unlink()
        result = scanner.scan(str(tmp_path))
        assert result.deleted == 1
        assert db.get_song_count() == 2


class TestMoveDetection:
    def test_unambiguous_move_updates_path(self, scanner, db, tmp_path):
        old_dir = tmp_path / "old"
        new_dir = tmp_path / "new"
        old_dir.mkdir()
        new_dir.mkdir()
        song = old_dir / "Song---dQw4w9WgXcQ.mp4"
        song.write_text("fake")
        scanner.scan(str(tmp_path))

        # Move the file
        song.rename(new_dir / "Song---dQw4w9WgXcQ.mp4")
        result = scanner.scan(str(tmp_path))

        assert result.moved == 1
        assert result.added == 0
        assert result.deleted == 0
        paths = db.get_all_song_paths()
        assert len(paths) == 1
        assert "new" in paths[0]

    def test_ambiguous_move_treated_as_delete_and_insert(self, scanner, db, tmp_path):
        dir_a = tmp_path / "a"
        dir_b = tmp_path / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        # Seed 3 songs so that deleting 1 (33%) stays below the 50% threshold
        for i in range(2):
            (tmp_path / f"Stable{i}---{'s' * 10}{i}.mp4").write_text("fake")
        (dir_a / "Song---dQw4w9WgXcQ.mp4").write_text("fake")
        scanner.scan(str(tmp_path))

        # Remove from a, add in both b and root (2 candidates -> ambiguous)
        (dir_a / "Song---dQw4w9WgXcQ.mp4").unlink()
        (dir_b / "Song---dQw4w9WgXcQ.mp4").write_text("fake")
        (tmp_path / "Song---dQw4w9WgXcQ.mp4").write_text("fake")

        result = scanner.scan(str(tmp_path))
        # Multiple candidates -> delete + insert, no move
        assert result.moved == 0
        assert result.added == 2
        assert result.deleted == 1

    def test_duplicate_old_basename_no_move(self, scanner, db, tmp_path):
        """Two old paths with the same basename and one new path: no move match."""
        dir_a = tmp_path / "a"
        dir_b = tmp_path / "b"
        dir_c = tmp_path / "c"
        dir_a.mkdir()
        dir_b.mkdir()
        dir_c.mkdir()
        # Seed 3 stable songs to stay below circuit breaker
        for i in range(3):
            (tmp_path / f"Stable{i}---{'s' * 10}{i}.mp4").write_text("fake")
        (dir_a / "Song---dQw4w9WgXcQ.mp4").write_text("fake")
        (dir_b / "Song---dQw4w9WgXcQ.mp4").write_text("fake")
        scanner.scan(str(tmp_path))
        assert db.get_song_count() == 5

        # Remove both, add one new with same basename
        (dir_a / "Song---dQw4w9WgXcQ.mp4").unlink()
        (dir_b / "Song---dQw4w9WgXcQ.mp4").unlink()
        (dir_c / "Song---dQw4w9WgXcQ.mp4").write_text("fake")

        result = scanner.scan(str(tmp_path))
        # Ambiguous old side -> no move, treated as 2 deletes + 1 insert
        assert result.moved == 0
        assert result.deleted == 2
        assert result.added == 1


class TestRenameDetection:
    """A renamed song that keeps its YouTube ID is a move, not a delete + insert."""

    def test_renames_keeping_ids_are_moves_and_keep_their_state(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path, 4)
        scanner.scan(str(tmp_path))
        for s in songs[:3]:
            db.set_pipeline_state(str(s), "failed")

        renamed = []
        for s in songs[:3]:
            target = tmp_path / s.name.replace("Song", "Artist - Song")
            s.rename(target)
            renamed.append(target)

        result = scanner.scan(str(tmp_path))

        assert (result.moved, result.deleted, result.added) == (3, 0, 0)
        assert result.halt is None
        assert all(db.get_pipeline_state(str(t)) == "failed" for t in renamed)

    def test_renames_dropping_ids_still_trip_the_breaker(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path, 4)
        scanner.scan(str(tmp_path))
        for i, s in enumerate(songs[:3]):
            s.rename(tmp_path / f"Plain name {i}.mp4")

        result = scanner.scan(str(tmp_path))

        assert result.moved == 0
        assert result.halt is ScanHalt.BREAKER
        assert result.deleted == 0

    def test_two_new_files_sharing_one_id_pair_with_nothing(self, scanner, db, tmp_path):
        for i in range(3):
            (tmp_path / f"Stable{i}---{'s' * 10}{i}.mp4").write_text("fake")
        old = _make_song(tmp_path, "Old---dQw4w9WgXcQ.mp4")
        scanner.scan(str(tmp_path))

        old.unlink()
        _make_song(tmp_path, "New A---dQw4w9WgXcQ.mp4")
        _make_song(tmp_path, "New B [dQw4w9WgXcQ].mp4")
        result = scanner.scan(str(tmp_path))

        assert (result.moved, result.added, result.deleted) == (0, 2, 1)

    def test_a_rename_plus_a_folder_move_pairs(self, scanner, db, tmp_path):
        for i in range(3):
            (tmp_path / f"Stable{i}---{'s' * 10}{i}.mp4").write_text("fake")
        old = _make_song(tmp_path, "Old---dQw4w9WgXcQ.mp4")
        scanner.scan(str(tmp_path))

        (tmp_path / "Musicals").mkdir()
        old.rename(tmp_path / "Musicals" / "Better [dQw4w9WgXcQ].mp4")
        result = scanner.scan(str(tmp_path))

        assert (result.moved, result.added, result.deleted) == (1, 0, 0)
        assert str(tmp_path / "Musicals" / "Better [dQw4w9WgXcQ].mp4") in db.get_all_song_paths()

    def test_a_rename_to_another_type_updates_the_format(self, scanner, db, tmp_path):
        for i in range(3):
            (tmp_path / f"Stable{i}---{'s' * 10}{i}.mp4").write_text("fake")
        old = _make_song(tmp_path, "Foo---dQw4w9WgXcQ.zip")
        scanner.scan(str(tmp_path))

        old.rename(tmp_path / "Foo---dQw4w9WgXcQ.mp4")
        result = scanner.scan(str(tmp_path))

        new = str(tmp_path / "Foo---dQw4w9WgXcQ.mp4")
        row = db._conn.execute("SELECT format FROM songs WHERE file_path = ?", (new,)).fetchone()
        assert (result.moved, row[0]) == (1, "mp4")

    def test_a_renamed_bilibili_song_keeps_its_row(self, scanner, db, tmp_path):
        for i in range(3):
            (tmp_path / f"Stable{i}---{'s' * 10}{i}.mp4").write_text("fake")
        old = _make_song(tmp_path, "Lemon---BV1Jj411c7zG.mp4")
        part_two = _make_song(tmp_path, "Lemon 2---BV1Jj411c7zG_p2.mp4")
        scanner.scan(str(tmp_path))
        db.set_pipeline_state(str(old), "failed")

        old.rename(tmp_path / "Yonezu - Lemon---BV1Jj411c7zG.mp4")
        result = scanner.scan(str(tmp_path))

        new = str(tmp_path / "Yonezu - Lemon---BV1Jj411c7zG.mp4")
        assert (result.moved, result.added, result.deleted) == (1, 0, 0)
        assert db.get_pipeline_state(new) == "failed"
        assert str(part_two) in db.get_all_song_paths()

    def test_a_file_without_an_id_never_pairs_by_id(self, scanner, db, tmp_path):
        for i in range(3):
            (tmp_path / f"Stable{i}---{'s' * 10}{i}.mp4").write_text("fake")
        old = _make_song(tmp_path, "Old name.mp4")
        scanner.scan(str(tmp_path))

        old.unlink()
        _make_song(tmp_path, "New name.mp4")
        result = scanner.scan(str(tmp_path))

        assert (result.moved, result.added, result.deleted) == (0, 1, 1)


class TestCircuitBreaker:
    def test_trips_when_over_half_missing(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))

        # Delete 6 out of 10 (60% > 50% threshold)
        for s in songs[:6]:
            s.unlink()

        result = scanner.scan(str(tmp_path))
        assert result.halt is ScanHalt.BREAKER
        assert result.deleted == 0
        assert db.get_song_count() == 10  # nothing deleted

    def test_does_not_trip_below_threshold(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))

        # Delete 4 out of 10 (40% < 50% threshold)
        for s in songs[:4]:
            s.unlink()

        result = scanner.scan(str(tmp_path))
        assert result.halt is None
        assert result.deleted == 4
        assert db.get_song_count() == 6

    def test_adds_still_proceed_when_tripped(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))

        # Delete 6 (trips circuit), and add 2 new
        for s in songs[:6]:
            s.unlink()
        (tmp_path / "NewA---zzzzzzzzzzz.mp4").write_text("fake")
        (tmp_path / "NewB---yyyyyyyyyyy.mp4").write_text("fake")

        result = scanner.scan(str(tmp_path))
        assert result.halt is ScanHalt.BREAKER
        assert result.added == 2
        assert result.deleted == 0

    def test_moved_songs_do_not_trip_breaker(self, scanner, db, tmp_path):
        """All songs relocated to a subdirectory should not trip the breaker."""
        songs = _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))

        # Move all songs to a subdirectory (100% of paths change)
        subdir = tmp_path / "moved"
        subdir.mkdir()
        for s in songs:
            s.rename(subdir / s.name)

        result = scanner.scan(str(tmp_path))
        assert result.halt is None
        assert result.moved == 10
        assert result.deleted == 0

    def test_no_trip_when_db_empty(self, scanner, db, tmp_path):
        result = scanner.scan(str(tmp_path))
        assert result.halt is None


class TestForceSync:
    def test_force_deletes_past_the_breaker(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))
        for s in songs[:6]:
            s.unlink()

        result = scanner.scan(str(tmp_path), force=True)

        assert result.halt is None
        assert result.deleted == 6
        assert db.get_song_count() == 4

    def test_force_with_nothing_on_disk_deletes_nothing(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))
        for s in songs:
            s.unlink()

        result = scanner.scan(str(tmp_path), force=True)

        assert result.halt is ScanHalt.EMPTY_DISK
        assert result.deleted == 0
        assert db.get_song_count() == 10

    def test_force_on_an_empty_library_is_not_a_refusal(self, scanner, tmp_path):
        result = scanner.scan(str(tmp_path), force=True)

        assert result.halt is None

    def test_preview_counts_match_what_scan_then_does(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path, 8)
        scanner.scan(str(tmp_path))
        for s in songs[:5]:
            s.unlink()
        songs[5].rename(tmp_path / f"Renamed---{songs[5].stem[-11:]}.mp4")
        (tmp_path / "NewA---zzzzzzzzzzz.mp4").write_text("fake")

        preview = scanner.preview(str(tmp_path))
        result = scanner.scan(str(tmp_path), force=True)

        assert (preview.on_disk, preview.new, preview.moved, preview.missing) == (4, 1, 1, 5)
        assert (result.added, result.moved, result.deleted) == (
            preview.new,
            preview.moved,
            preview.missing,
        )

    def test_preview_writes_nothing(self, scanner, db, tmp_path):
        songs = _seed_songs(tmp_path, 4)
        scanner.scan(str(tmp_path))
        songs[0].unlink()
        (tmp_path / "NewA---zzzzzzzzzzz.mp4").write_text("fake")

        scanner.preview(str(tmp_path))

        assert db.get_song_count() == 4


class TestNothingOnDisk:
    def test_a_directory_change_to_an_empty_folder_deletes_nothing(self, scanner, db, tmp_path):
        old_dir = tmp_path / "old"
        new_dir = tmp_path / "new"
        old_dir.mkdir()
        new_dir.mkdir()
        _seed_songs(old_dir)
        scanner.scan(str(old_dir))

        result = scanner.scan(str(new_dir))

        assert (result.halt, result.deleted) == (ScanHalt.EMPTY_DISK, 0)
        assert db.get_song_count() == 10

    def test_a_halted_scan_keeps_the_directory_change_for_the_next_sync(
        self, scanner, db, tmp_path
    ):
        old_dir = tmp_path / "old"
        new_dir = tmp_path / "new"
        old_dir.mkdir()
        new_dir.mkdir()
        _seed_songs(old_dir)
        scanner.scan(str(old_dir))
        scanner.scan(str(new_dir))
        _make_song(new_dir, "New---bbbbbbbbbbb.mp4")

        result = scanner.scan(str(new_dir))

        assert (result.halt, result.deleted, result.added) == (None, 10, 1)

    def test_a_missing_song_directory_says_nothing_is_on_disk(self, scanner, db, tmp_path):
        _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))

        result = scanner.scan(str(tmp_path / "unplugged"))

        assert (result.halt, result.deleted) == (ScanHalt.EMPTY_DISK, 0)


class TestScanDuringAppChanges:
    def test_a_song_downloaded_during_the_walk_keeps_its_row(self, scanner, db, tmp_path):
        _seed_songs(tmp_path, 4)
        scanner.scan(str(tmp_path))
        late = tmp_path / "Late---lllllllllll.mp4"
        real_walk_disk = scanner._walk_disk

        def walk_then_download(songs_dir):
            found = real_walk_disk(songs_dir)
            late.write_text("fake")
            db.insert_songs([build_song_record(str(late), pipeline_state="pending")])
            return found

        with patch.object(scanner, "_walk_disk", walk_then_download):
            result = scanner.scan(str(tmp_path))

        assert result.deleted == 0
        assert str(late) in db.get_all_song_paths()


class TestDirectoryChange:
    def test_bypasses_circuit_breaker_on_directory_change(self, scanner, db, tmp_path):
        """When scan directory changes, all old songs should be deleted."""
        old_dir = tmp_path / "old"
        new_dir = tmp_path / "new"
        old_dir.mkdir()
        new_dir.mkdir()

        _seed_songs(old_dir)
        scanner.scan(str(old_dir))
        assert db.get_song_count() == 10

        # Use distinct basenames so move detection doesn't match old songs
        for i in range(2):
            (new_dir / f"NewSong{i}---{'b' * 10}{i}.mp4").write_text("fake")
        result = scanner.scan(str(new_dir))

        assert result.halt is None
        assert result.deleted == 10
        assert result.added == 2
        assert db.get_song_count() == 2

    def test_circuit_breaker_still_active_when_same_directory(self, scanner, db, tmp_path):
        """When scanning the same directory, circuit breaker should still work."""
        songs = _seed_songs(tmp_path)
        scanner.scan(str(tmp_path))

        # Delete 6 out of 10 (60% > 50% threshold)
        for s in songs[:6]:
            s.unlink()

        result = scanner.scan(str(tmp_path))
        assert result.halt is ScanHalt.BREAKER
        assert result.deleted == 0
        assert db.get_song_count() == 10

    def test_move_detection_across_directory_change(self, scanner, db, tmp_path):
        """Songs with matching basenames should be detected as moves."""
        old_dir = tmp_path / "old"
        new_dir = tmp_path / "new"
        old_dir.mkdir()
        new_dir.mkdir()

        _seed_songs(old_dir, count=3)
        scanner.scan(str(old_dir))

        # Move one song to new dir, leave others behind
        (old_dir / "Song0---aaaaaaaaaa0.mp4").rename(new_dir / "Song0---aaaaaaaaaa0.mp4")

        result = scanner.scan(str(new_dir))
        assert result.moved == 1

    def test_persists_scan_directory(self, scanner, db, tmp_path):
        """Scan directory should be stored in DB metadata after scan."""
        scanner.scan(str(tmp_path))
        assert db.get_metadata(LibraryScanner._METADATA_KEY) == str(tmp_path)

    def test_bypasses_breaker_when_no_metadata_and_paths_outside_scan_dir(
        self, scanner, db, tmp_path
    ):
        """First scan after upgrade: no metadata stored yet, but DB has songs
        from a different directory. Should bypass the circuit breaker."""
        old_dir = tmp_path / "old"
        new_dir = tmp_path / "new"
        old_dir.mkdir()
        new_dir.mkdir()

        # Seed songs directly into DB (simulating pre-upgrade state with no metadata)
        records = [
            {
                "file_path": str(old_dir / f"Song{i}---{'a' * 10}{i}.mp4"),
                "youtube_id": None,
                "format": "mp4",
                "pipeline_state": "skipped",
            }
            for i in range(10)
        ]
        db.insert_songs(records)
        assert db.get_song_count() == 10

        # Scan new directory — no metadata exists, all DB paths are outside new_dir
        for i in range(2):
            (new_dir / f"NewSong{i}---{'b' * 10}{i}.mp4").write_text("fake")

        result = scanner.scan(str(new_dir))

        assert result.halt is None
        assert result.deleted == 10
        assert result.added == 2
        assert db.get_song_count() == 2


class TestBuildSongRecord:
    def test_mp4_format(self, tmp_path):
        song = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song.touch()
        record = build_song_record(str(song))
        assert record["format"] == "mp4"
        assert record["youtube_id"] == "dQw4w9WgXcQ"

    def test_zip_format(self, tmp_path):
        zf = tmp_path / "Song---abc1234567x.zip"
        zf.touch()
        record = build_song_record(str(zf))
        assert record["format"] == "zip"

    def test_standalone_mp3(self, tmp_path):
        mp3 = tmp_path / "Song.mp3"
        mp3.touch()
        record = build_song_record(str(mp3))
        assert record["format"] == "mp3"

    def test_default_pipeline_state_is_skipped(self, tmp_path):
        song = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song.touch()
        record = build_song_record(str(song))
        assert record["pipeline_state"] == "skipped"

    def test_pipeline_state_override_pending(self, tmp_path):
        song = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song.touch()
        record = build_song_record(str(song), pipeline_state="pending")
        assert record["pipeline_state"] == "pending"
