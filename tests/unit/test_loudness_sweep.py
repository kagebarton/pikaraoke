"""Tests for LoudnessSweep: tags untagged stem pairs one song at a time."""

import shutil
import threading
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


def make_sweep(songs, *, processing=()) -> LoudnessSweep:
    return LoudnessSweep(lambda: songs, lambda song: song in processing)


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

        outcomes = make_sweep([busy, free], processing=[busy]).sweep()

        assert (tagged(busy), tagged(free)) == (False, True)
        assert outcomes == {"busy": 1, "tagged": 1}
        assert make_sweep([busy]).sweep() == {"tagged": 1}

    def test_a_song_is_reported_busy_only_while_it_is_measured(self, tmp_path, fake_measure):
        song = make_song(tmp_path, "A---aaaaaaaaaaa")
        sweep = make_sweep([song])
        seen = []
        fake_measure.side_effect = lambda *_: seen.append(sweep.is_measuring(song)) or MEASURED

        sweep.sweep()

        assert seen == [True]
        assert not sweep.is_measuring(song)

    def test_the_claim_is_made_before_the_job_check(self, tmp_path):
        """A job that starts after the claim sees it; one that started before is seen here."""
        song = make_song(tmp_path, "A---aaaaaaaaaaa")
        claimed = []
        sweep = LoudnessSweep(lambda: [song], lambda s: claimed.append(sweep.is_measuring(s)))

        sweep.sweep()

        assert claimed == [True]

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

        sweep = make_sweep([first, second])

        outcomes = sweep.sweep()

        assert (tagged(first), tagged(second)) == (False, True)
        assert outcomes == {"failed": 1, "tagged": 1}
        assert "A---aaaaaaaaaaa.mp4" in caplog.text
        assert not sweep.is_measuring(first)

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

    def test_a_second_sweep_does_not_start_while_one_runs(self, tmp_path, fake_measure):
        song = make_song(tmp_path, "A---aaaaaaaaaaa")
        sweep = make_sweep([song])
        measuring, release = threading.Event(), threading.Event()
        fake_measure.side_effect = lambda *_: (measuring.set(), release.wait(5), MEASURED)[2]

        assert sweep.start()
        assert measuring.wait(5)
        assert not sweep.start()
        release.set()
        self._wait_until_idle()

        assert fake_measure.call_count == 1
        assert sweep.start()  # idle again
        self._wait_until_idle()

    @staticmethod
    def _wait_until_idle() -> None:
        for thread in threading.enumerate():
            if thread.name == "loudness-sweep":
                thread.join(5)
