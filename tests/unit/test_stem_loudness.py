"""Tests for pikaraoke.lib.stem_loudness: gain math, ebur128 parsing, tag storage."""

import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from mutagen.mp4 import MP4, MP4FreeForm

from pikaraoke.lib import stem_loudness
from pikaraoke.lib.stem_loudness import (
    MeasureError,
    StemLoudness,
    gain_db,
    measure,
    measure_command,
    parse_summaries,
    read_tag,
    write_tag,
)

DATA = Path(__file__).parent / "data" / "stem_loudness"
# What ffmpeg printed for a real song (the summaries come in an order of its own choosing), and
# for digital silence: loudness floored at -70 and an infinite-low true peak.
SUMMARIES = (DATA / "ffmpeg_summaries.txt").read_text()
SILENT_SUMMARIES = (DATA / "ffmpeg_summaries_silent.txt").read_text()

MEASURED = StemLoudness(backing_lufs=-18.0, mix50_lufs=-15.6, mix_peak_dbtp=-1.4)


class TestGainDb:
    def test_backing_at_target_when_nothing_limits(self):
        values = StemLoudness(backing_lufs=-20.0, mix50_lufs=-23.0, mix_peak_dbtp=-12.0)
        assert gain_db(values, -24.0) == pytest.approx(-4.0)

    def test_ballad_cap_wins_for_a_sparse_backing(self):
        # +6 dB would put the 50% mix at -20, 2 dB past the cap (target + 2 = -22).
        values = StemLoudness(backing_lufs=-30.0, mix50_lufs=-26.0, mix_peak_dbtp=-20.0)
        assert gain_db(values, -24.0) == pytest.approx(-24.0 + 2.0 + 26.0)  # +4.0

    def test_peak_limit_wins_for_a_hot_master(self):
        # Backing wants +2 dB, the 50% mix allows +5, the peak leaves only 1.5 dB.
        values = StemLoudness(backing_lufs=-26.0, mix50_lufs=-31.0, mix_peak_dbtp=-2.5)
        assert gain_db(values, -24.0) == pytest.approx(1.5)

    def test_silent_backing_is_bounded_by_the_other_terms(self):
        values = StemLoudness(backing_lufs=-70.0, mix50_lufs=-36.8, mix_peak_dbtp=-29.7)
        assert gain_db(values, -24.0) == pytest.approx(14.8)  # the ballad cap, not +46


class TestParseSummaries:
    def test_reads_each_summary_by_its_name(self):
        assert parse_summaries(SUMMARIES) == MEASURED

    def test_ignores_stats_noise_around_the_summaries(self):
        noisy = "Input #0, mov,mp4\r\nsize=N/A time=00:00:13.18\r" + SUMMARIES + "video:0kB\n"
        assert parse_summaries(noisy) == MEASURED

    def test_silence_parses_as_the_floor_and_an_infinite_low_peak(self):
        silent = parse_summaries(SILENT_SUMMARIES)
        assert silent == StemLoudness(-70.0, -70.0, float("-inf"))

    @pytest.mark.parametrize("missing", ["backing", "mix50", "mix100"])
    def test_missing_summary_raises(self, missing):
        kept = "".join(
            block
            for block in SUMMARIES.replace("[ebur128@", "\0[ebur128@").split("\0")
            if f"@{missing} " not in block
        )
        with pytest.raises(MeasureError, match=missing):
            parse_summaries(kept)

    def test_missing_peak_raises(self):
        with pytest.raises(MeasureError, match="mix100"):
            parse_summaries(SUMMARIES.replace("Peak:       -1.4 dBFS", ""))

    def test_empty_stderr_raises(self):
        with pytest.raises(MeasureError):
            parse_summaries("")


class TestMeasure:
    def test_command_decodes_each_stem_once_and_reads_three_summaries(self):
        cmd = measure_command(Path("v.m4a"), Path("n.m4a"), threads="1")
        assert cmd.count("-i") == 2
        assert cmd[cmd.index("-threads") + 1] == "1"
        graph = cmd[cmd.index("-filter_complex") + 1]
        for name in ("backing", "mix50", "mix100"):
            assert f"ebur128@{name}=" in graph
        assert graph.count("peak=true") == 1
        assert "volume=0.5" in graph
        assert cmd.count("-map") == 3

    def test_measure_returns_the_parsed_summaries(self):
        done = MagicMock(returncode=0, stderr=SUMMARIES)
        with patch.object(stem_loudness.subprocess, "run", return_value=done) as run:
            assert measure(Path("v.m4a"), Path("n.m4a")) == MEASURED
        assert run.call_args.args[0][0] == "ffmpeg"

    def test_ffmpeg_failure_raises_not_a_guess(self):
        done = MagicMock(returncode=1, stderr="Invalid data found when processing input")
        with patch.object(stem_loudness.subprocess, "run", return_value=done):
            with pytest.raises(MeasureError, match="Invalid data"):
                measure(Path("v.m4a"), Path("n.m4a"))

    def test_a_stalled_ffmpeg_raises_after_the_time_limit(self):
        stalled = subprocess.TimeoutExpired("ffmpeg", stem_loudness.MEASURE_TIMEOUT_S)
        with patch.object(stem_loudness.subprocess, "run", side_effect=stalled) as run:
            with pytest.raises(MeasureError, match="took over"):
                measure(Path("v.m4a"), Path("n.m4a"))
        assert run.call_args.kwargs["timeout"] == stem_loudness.MEASURE_TIMEOUT_S

    @pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
    def test_real_ffmpeg_graph_measures_a_synthetic_pair(self, tmp_path):
        """The one place the filter graph itself runs: two sines at known levels."""

        def sine(path: Path, hz: int, db: int) -> None:
            subprocess.run(
                ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i"]
                + [f"sine=frequency={hz}:duration=2:sample_rate=44100", "-af"]
                + [f"volume={db}dB,pan=stereo|c0=c0|c1=c0", "-c:a", "aac", str(path)],
                check=True,
            )

        vocal, backing = tmp_path / "v.m4a", tmp_path / "n.m4a"
        sine(vocal, 440, -12)
        sine(backing, 220, -18)
        values = measure(vocal, backing)
        assert values.backing_lufs == pytest.approx(-37.0, abs=0.6)
        assert values.mix50_lufs == pytest.approx(-33.9, abs=0.6)
        assert values.mix_peak_dbtp == pytest.approx(-26.9, abs=0.6)


class TestTags:
    @pytest.fixture
    def stem(self, tmp_path) -> Path:
        copy = tmp_path / "Song---abcdefghijk---nonvocal.m4a"
        shutil.copy(DATA / "tiny.m4a", copy)
        return copy

    def test_untagged_stem_reads_as_unmeasured(self, stem):
        assert read_tag(stem) is None

    def test_round_trip(self, stem):
        write_tag(stem, MEASURED)
        assert read_tag(stem) == MEASURED

    def test_round_trip_keeps_an_infinite_low_peak(self, stem):
        silent = StemLoudness(-70.0, -70.0, float("-inf"))
        write_tag(stem, silent)
        assert read_tag(stem) == silent

    def test_tagging_leaves_the_audio_and_no_temp_file_behind(self, stem):
        length = MP4(stem).info.length
        write_tag(stem, MEASURED)
        assert MP4(stem).info.length == pytest.approx(length)
        assert [p.name for p in stem.parent.iterdir()] == [stem.name]

    def test_two_writers_never_share_a_temp_file(self, stem):
        copies = []
        real_copy = stem_loudness.shutil.copy2

        def copy2(src, dst):
            copies.append(Path(dst))
            return real_copy(src, dst)

        with patch.object(stem_loudness.shutil, "copy2", side_effect=copy2):
            write_tag(stem, MEASURED)
            write_tag(stem, MEASURED)

        assert len(set(copies)) == 2
        assert all(c.parent == stem.parent and c.name.endswith(".tagging") for c in copies)

    def test_a_stale_copy_is_removed_and_a_fresh_one_kept(self, stem):
        stale = stem.parent / f".{stem.name}.old.tagging"
        fresh = stem.parent / f".{stem.name}.new.tagging"
        stale.write_bytes(b"left by a kill")
        fresh.write_bytes(b"another writer's")
        real_stat = Path.stat

        def stat(path, *args, **kwargs):
            result = real_stat(path, *args, **kwargs)
            if path == stale:
                return os.stat_result(
                    result[:9] + (result.st_ctime - stem_loudness.STALE_COPY_S - 1,)
                )
            return result

        with patch.object(Path, "stat", stat):
            write_tag(stem, MEASURED)

        assert not stale.exists() and fresh.exists()
        assert read_tag(stem) == MEASURED

    def test_retagging_replaces_the_old_values(self, stem):
        write_tag(stem, MEASURED)
        newer = StemLoudness(-20.0, -17.0, -3.0)
        write_tag(stem, newer)
        assert read_tag(stem) == newer

    def test_a_missing_atom_reads_as_unmeasured(self, stem):
        write_tag(stem, MEASURED)
        mp4 = MP4(stem)
        del mp4.tags["----:com.pikaraoke:mix50_lufs"]
        mp4.save()
        assert read_tag(stem) is None

    def test_an_unparsable_value_reads_as_unmeasured_and_is_logged(self, stem, caplog):
        write_tag(stem, MEASURED)
        mp4 = MP4(stem)
        mp4.tags["----:com.pikaraoke:backing_lufs"] = [MP4FreeForm(b"loud")]
        mp4.save()
        assert read_tag(stem) is None
        assert "Unreadable loudness tag" in caplog.text

    def test_a_file_that_is_not_an_mp4_reads_as_unmeasured(self, tmp_path, caplog):
        junk = tmp_path / "junk---nonvocal.m4a"
        junk.write_bytes(b"not an mp4 at all")
        assert read_tag(junk) is None
        assert "Cannot read tags" in caplog.text

    def test_failed_tagging_leaves_the_original_intact(self, stem):
        original = stem.read_bytes()
        with patch.object(stem_loudness, "MP4", side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                write_tag(stem, MEASURED)
        assert stem.read_bytes() == original
        assert [p.name for p in stem.parent.iterdir()] == [stem.name]

    def test_failed_replace_leaves_the_original_intact(self, stem):
        original = stem.read_bytes()
        with patch.object(stem_loudness.os, "replace", side_effect=PermissionError("in use")):
            with pytest.raises(PermissionError):
                write_tag(stem, MEASURED)
        assert stem.read_bytes() == original
        assert [p.name for p in stem.parent.iterdir()] == [stem.name]
