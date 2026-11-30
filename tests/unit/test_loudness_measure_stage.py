"""Tests for StemLoudnessStage: tags a stem pair once, never fails a job over it."""

import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from pikaraoke.lib.stem_loudness import StemLoudness, read_tag, stem_paths
from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.context import Phase, PipelineCancelled, StageContext
from pikaraoke.pipeline.stages import loudness_measure
from pikaraoke.pipeline.stages.loudness_measure import StemLoudnessStage

DATA = Path(__file__).parent / "data" / "stem_loudness"
SUMMARIES = (DATA / "ffmpeg_summaries.txt").read_text()
MEASURED = StemLoudness(backing_lufs=-18.0, mix50_lufs=-15.6, mix_peak_dbtp=-1.4)


@pytest.fixture
def ctx(tmp_path) -> StageContext:
    """A song with both stems on disk (the backing is a real, untagged .m4a)."""
    song = tmp_path / "Song---abcdefghijk.mp4"
    vocal, nonvocal = stem_paths(song)
    for stem in (vocal, nonvocal):
        stem.parent.mkdir()
        shutil.copy(DATA / "tiny.m4a", stem)
    return StageContext(
        song_path=song, tmp_dir=tmp_path, config=PipelineConfig(), artifacts={}, cancel=None
    )


def run_stage(ctx, **mock_kwargs):
    stage = StemLoudnessStage(PipelineConfig())
    with patch.object(loudness_measure, "run_ffmpeg", **mock_kwargs) as run:
        stage.run(ctx)
    return run


class TestStemLoudnessStage:
    def test_measures_an_untagged_pair_and_stores_the_result(self, ctx):
        run = run_stage(ctx, return_value=SUMMARIES)

        run.assert_called_once()
        assert run.call_args.args[2] is Phase.LOUDNESS
        assert run.call_args.kwargs == {"capture_stderr": True}
        assert read_tag(stem_paths(ctx.song_path)[1]) == MEASURED

    def test_uses_the_pipelines_ffmpeg_thread_count(self, ctx):
        run = run_stage(ctx, return_value=SUMMARIES)

        cmd = run.call_args.args[0]
        assert cmd[cmd.index("-threads") + 1] == PipelineConfig().ffmpeg_threads

    def test_does_nothing_when_the_stem_is_already_tagged(self, ctx):
        run_stage(ctx, return_value=SUMMARIES)

        run = run_stage(ctx, return_value=SUMMARIES)

        run.assert_not_called()

    @pytest.mark.parametrize(
        "failure",
        [RuntimeError("ffmpeg exited 1"), OSError("disk full")],
        ids=["ffmpeg fails", "write fails"],
    )
    def test_a_failure_is_logged_and_the_job_goes_on(self, ctx, caplog, failure):
        run_stage(ctx, side_effect=failure)

        assert read_tag(stem_paths(ctx.song_path)[1]) is None
        assert "unmeasured" in caplog.text

    def test_a_stem_mutagen_cannot_read_is_left_for_the_sweep(self, ctx, caplog):
        nonvocal = stem_paths(ctx.song_path)[1]
        nonvocal.write_bytes(b"not an mp4")

        run_stage(ctx, return_value=SUMMARIES)

        assert nonvocal.read_bytes() == b"not an mp4"
        assert "unmeasured" in caplog.text

    def test_unreadable_summaries_leave_the_stem_untagged(self, ctx, caplog):
        run_stage(ctx, return_value="ffmpeg printed nothing useful")

        assert read_tag(stem_paths(ctx.song_path)[1]) is None
        assert "unmeasured" in caplog.text

    def test_a_cancel_is_not_swallowed(self, ctx):
        with pytest.raises(PipelineCancelled):
            run_stage(ctx, side_effect=PipelineCancelled(Phase.LOUDNESS))
