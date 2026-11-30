"""Stem loudness stage: tag a fresh or reused stem pair with its loudness.

Runs after the stems exist (just transcoded, or reused from disk) and does
nothing when the backing stem already carries its measurements. A failure is
logged, not raised: the library sweep tags the song later, and a song must not
fail processing over a loudness reading.
"""

import logging

from mutagen import MutagenError

from pikaraoke.lib.stem_loudness import (
    measure_command,
    parse_summaries,
    read_tag,
    stem_paths,
    write_tag,
)
from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.context import Phase, StageContext
from pikaraoke.pipeline.stages._ffmpeg_helpers import run_ffmpeg
from pikaraoke.pipeline.stages.base import BaseStage

logger = logging.getLogger(__name__)


class StemLoudnessStage(BaseStage):
    """Measure the stem pair and store the result in the backing stem's tags."""

    name = "stem_loudness"

    def __init__(self, config: PipelineConfig) -> None:
        self._config = config

    def run(self, ctx: StageContext) -> None:
        vocal, nonvocal = stem_paths(ctx.song_path)
        if read_tag(nonvocal) is not None:
            return
        cmd = measure_command(vocal, nonvocal, self._config.ffmpeg_threads)
        logger.info(f"[{self.name}] Measuring loudness of: {nonvocal.name}")
        try:
            stderr = run_ffmpeg(cmd, ctx, Phase.LOUDNESS, capture_stderr=True)
            write_tag(nonvocal, parse_summaries(stderr))
        # Not PipelineCancelled: a cancel must propagate.
        except (RuntimeError, OSError, MutagenError) as exc:
            logger.warning(f"[{self.name}] Left {nonvocal.name} unmeasured for the sweep: {exc}")
