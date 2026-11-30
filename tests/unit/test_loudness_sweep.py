"""Tests for LoudnessSweep: tags untagged stem pairs one song at a time."""

import shutil
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from pikaraoke.lib import loudness_sweep
from pikaraoke.lib.loudness_sweep import LoudnessSweep
from pikaraoke.lib.stem_loudness import MeasureError, StemLoudness, read_tag, stem_paths

TINY = Path(__file__).parent / "data" / "stem_loudness" / "tiny.m4a"
MEASURED = StemLoudness(backing_lufs=-18.0, mix50_lufs=-15.6, mix_peak_dbtp=-1.4)


def make_song(folder: Path, name: str, *, stems: bool = True) -> str:
    song = folder / f"{name}.mp4"
    song.touch()
    if stems:
        for stem in stem_paths(song):
            stem.parent.mkdir(exist_ok=True)
            shutil.copy(TINY, stem)
    return str(song)


def tagged(song: str) -> bool:
    return read_tag(stem_paths(Path(song))[1]) is not None


class FakeHold:
    """Stands in for ProcessingManager.hold: refuses the songs a job has."""

    def __init__(self, busy=()) -> None:
        self.busy = set(busy)
        self.holding: str | None = None

    @contextmanager
    def __call__(self, song: str):
        if song in self.busy:
            yield False
            return
        self.holding = song
        try:
            yield True
        finally:
            self.holding = None


def make_sweep(songs, *, busy=(), hold: FakeHold | None = None) -> LoudnessSweep:
    return LoudnessSweep(lambda: songs, hold or FakeHold(busy))


@pytest.fixture(autouse=True)
def fake_measure():
    with patch.object(loudness_sweep, "measure", return_value=MEASURED) as measure:
        yield measure


class TestSweep:
    def test_tags_every_untagged_song_with_both_stems(self, tmp_path):
        a, b = make_song(tmp_path, "A---aaaaaaaaaaa"), make_song(tmp_path, "B---bbbbbbbbbbb")

        outcomes = make_sweep([a, b]).sweep()

        assert tagged(a) and tagged(b)
        assert outcomes == {"tagged": 2}

    def test_leaves_alone_songs_without_both_stems_and_songs_already_tagged(
        self, tmp_path, fake_measure
    ):
        bare = make_song(tmp_path, "A---aaaaaaaaaaa", stems=False)
        done = make_song(tmp_path, "B---bbbbbbbbbbb")
        loudness_sweep.write_tag(stem_paths(Path(done))[1], MEASURED)

        outcomes = make_sweep([bare, done, str(tmp_path / "gone.mp4")]).sweep()

        fake_measure.assert_not_called()
        assert not outcomes

    def test_skips_a_song_a_job_has_and_picks_it_up_next_time(self, tmp_path):
        busy = make_song(tmp_path, "A---aaaaaaaaaaa")
        free = make_song(tmp_path, "B---bbbbbbbbbbb")

        outcomes = make_sweep([busy, free], busy=[busy]).sweep()

        assert (tagged(busy), tagged(free)) == (False, True)
        assert outcomes == {"busy": 1, "tagged": 1}
        assert make_sweep([busy]).sweep() == {"tagged": 1}

    def test_the_song_is_held_while_it_is_measured_and_tagged(self, tmp_path, fake_measure):
        song = make_song(tmp_path, "A---aaaaaaaaaaa")
        hold = FakeHold()
        seen = []
        fake_measure.side_effect = lambda *_: seen.append(hold.holding) or MEASURED
        real_write = loudness_sweep.write_tag

        def write_tag(*args):
            seen.append(hold.holding)
            real_write(*args)

        with patch.object(loudness_sweep, "write_tag", side_effect=write_tag):
            make_sweep([song], hold=hold).sweep()

        assert seen == [song, song]
        assert hold.holding is None

    @pytest.mark.parametrize(
        "failure", [MeasureError("no summary"), PermissionError("in use")], ids=["ffmpeg", "mpv"]
    )
    def test_a_failed_song_is_logged_and_the_sweep_goes_on(
        self, tmp_path, fake_measure, caplog, failure
    ):
        first, second = make_song(tmp_path, "A---aaaaaaaaaaa"), make_song(
            tmp_path, "B---bbbbbbbbbbb"
        )
        fake_measure.side_effect = [failure, MEASURED]
        hold = FakeHold()

        outcomes = make_sweep([first, second], hold=hold).sweep()

        assert (tagged(first), tagged(second)) == (False, True)
        assert outcomes == {"failed": 1, "tagged": 1}
        assert "A---aaaaaaaaaaa.mp4" in caplog.text
        assert hold.holding is None

    def test_a_stem_mutagen_cannot_read_fails_that_song_only(self, tmp_path, caplog):
        broken = make_song(tmp_path, "A---aaaaaaaaaaa")
        stem_paths(Path(broken))[1].write_bytes(b"not an mp4")
        fine = make_song(tmp_path, "B---bbbbbbbbbbb")

        outcomes = make_sweep([broken, fine]).sweep()

        assert outcomes == {"failed": 1, "tagged": 1}
        assert tagged(fine)
        assert stem_paths(Path(broken))[1].read_bytes() == b"not an mp4"
        assert not list(tmp_path.glob("nonvocal/*.tagging"))

    def test_a_replace_refused_by_windows_leaves_the_stem_as_it_was(self, tmp_path):
        song = make_song(tmp_path, "A---aaaaaaaaaaa")
        before = stem_paths(Path(song))[1].read_bytes()

        with patch("pikaraoke.lib.stem_loudness.os.replace", side_effect=PermissionError):
            outcomes = make_sweep([song]).sweep()

        assert outcomes == {"failed": 1}
        assert stem_paths(Path(song))[1].read_bytes() == before


class TestStart:
    def test_runs_in_the_background_and_logs_a_count(self, tmp_path, caplog):
        song = make_song(tmp_path, "A---aaaaaaaaaaa")
        sweep = make_sweep([song])

        with caplog.at_level("INFO"):
            assert sweep.start()
            self._wait_until_idle()

        assert tagged(song)
        assert "1 tagged, 0 failed, 0 busy" in caplog.text

    def test_a_start_during_a_sweep_sweeps_once_more_after_it(self, tmp_path, fake_measure):
        first = make_song(tmp_path, "A---aaaaaaaaaaa")
        songs = [first]
        sweep = make_sweep(songs)
        measuring, release = threading.Event(), threading.Event()
        fake_measure.side_effect = lambda *_: (measuring.set(), release.wait(5), MEASURED)[2]

        assert sweep.start()
        assert measuring.wait(5)
        added = make_song(tmp_path, "B---bbbbbbbbbbb")  # a scan found it mid-sweep
        songs.append(added)
        assert not sweep.start()
        release.set()
        self._wait_until_idle()

        assert tagged(first) and tagged(added)
        assert fake_measure.call_count == 2
        assert sweep.start()  # idle again
        self._wait_until_idle()

    def test_a_sweep_that_raises_still_sweeps_again_when_asked(
        self, tmp_path, fake_measure, caplog
    ):
        first = make_song(tmp_path, "A---aaaaaaaaaaa")
        songs = [first]
        sweep = make_sweep(songs)
        measuring, release = threading.Event(), threading.Event()

        def crash_then_measure(*_):
            if fake_measure.call_count == 1:
                measuring.set()
                release.wait(5)
                raise RuntimeError("not a failure _tag expects")
            return MEASURED

        fake_measure.side_effect = crash_then_measure

        assert sweep.start()
        assert measuring.wait(5)
        added = make_song(tmp_path, "B---bbbbbbbbbbb")
        songs.append(added)
        assert not sweep.start()
        release.set()
        self._wait_until_idle()

        assert tagged(first) and tagged(added)  # the re-run picked the first song up too
        assert "Loudness sweep stopped early" in caplog.text

    @staticmethod
    def _wait_until_idle() -> None:
        for thread in threading.enumerate():
            if thread.name == "loudness-sweep":
                thread.join(5)
