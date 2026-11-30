"""Backing-stem loudness: measured once, kept in the stem's tags, turned into a gain at play time.

Songs play as a stem remix (guide vocal on top of the backing). The gain puts the
*backing* at the target loudness, so every song's accompaniment sounds equally loud
whatever the master level was. Two limits stop that from going wrong: a sparse
ballad backing must not push the whole mix far over the target, and the loudest
case (vocal at 100%) must not clip.

The three measurements describe the stem *pair*, so they live on the backing file
(stems are always regenerated together; a fresh pair has no tags). Measurements are
stored, not the gain, so changing the target never re-measures.
"""

import glob
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from mutagen import MutagenError
from mutagen.mp4 import MP4, MP4FreeForm

logger = logging.getLogger(__name__)

# The ballad cap: the whole mix at MIX_REFERENCE_VOCAL may sit at most this far over the target.
BALLAD_HEADROOM_DB = 2.0
# The plain limit: the remix at full vocal must stay under this true peak.
PEAK_CEILING_DBTP = -1.0
# The target's range in LUFS. Above -20 the peak limit leaves too many songs short.
LOUDNESS_TARGET_RANGE = (-30.0, -20.0)
# Vocal level baked into the stored mix50_lufs. Changing it means re-measuring every stem.
MIX_REFERENCE_VOCAL = 0.5
# A single-thread decode of a long song takes seconds; past this the drive has stalled.
MEASURE_TIMEOUT_S = 300
# A tag write's copy older than this was left by a write that never finished (a kill, a power cut).
STALE_COPY_S = 3600

_TAG_PREFIX = "----:com.pikaraoke:"
_BACKING_TAG = f"{_TAG_PREFIX}backing_lufs"
_MIX_TAG = f"{_TAG_PREFIX}mix50_lufs"
_PEAK_TAG = f"{_TAG_PREFIX}mix_peak_dbtp"

# Named ebur128 instances give each summary a stable prefix to parse by.
_BACKING_NAME, _MIX_NAME, _PEAK_NAME = "backing", "mix50", "mix100"
_SUMMARY = re.compile(r"\[ebur128@(\w+) @ [^\]]*\] Summary:")
_INTEGRATED = re.compile(r"\bI:\s+(-?(?:inf|[\d.]+)) LUFS")
_TRUE_PEAK = re.compile(r"\bPeak:\s+(-?(?:inf|[\d.]+)) dBFS")


class MeasureError(RuntimeError):
    """ffmpeg finished but a summary the gain needs is missing or unreadable."""


@dataclass(frozen=True)
class StemLoudness:
    """What the gain needs to know about one stem pair."""

    backing_lufs: float  # integrated loudness of the backing stem
    mix50_lufs: float  # vocal x MIX_REFERENCE_VOCAL + backing
    mix_peak_dbtp: float  # true peak of vocal x1.0 + backing


def stem_paths(song: Path) -> tuple[Path, Path]:
    """The (vocal, nonvocal) stem files of ``song``, whether or not they exist."""
    return (
        song.parent / "vocal" / f"{song.stem}---vocal.m4a",
        song.parent / "nonvocal" / f"{song.stem}---nonvocal.m4a",
    )


def gain_db(values: StemLoudness, target: float) -> float:
    """Gain for the remix: backing at ``target``, held back by the ballad cap and the peak limit.

    A silent backing (ebur128 floors it at -70) is fine: the other two terms bound it.
    """
    return min(
        target - values.backing_lufs,
        target + BALLAD_HEADROOM_DB - values.mix50_lufs,
        PEAK_CEILING_DBTP - values.mix_peak_dbtp,
    )


def measure_command(vocal: Path, nonvocal: Path, threads: str = "1") -> list[str]:
    """One ffmpeg decode of both stems, three ebur128 readings, no output files."""
    graph = (
        "[0:a]asplit=2[vm][vp];"
        "[1:a]asplit=3[nb][nm][np];"
        f"[nb]ebur128@{_BACKING_NAME}=framelog=quiet[backing];"
        f"[vm]volume={MIX_REFERENCE_VOCAL}[vref];"
        f"[vref][nm]amix=inputs=2:normalize=0,ebur128@{_MIX_NAME}=framelog=quiet[mix50];"
        f"[vp][np]amix=inputs=2:normalize=0,ebur128@{_PEAK_NAME}=peak=true:framelog=quiet[mix100]"
    )
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-nostats",
        "-hide_banner",
        "-threads",
        threads,
        "-i",
        str(vocal),
        "-i",
        str(nonvocal),
        "-filter_complex",
        graph,
    ]
    for label in ("backing", "mix50", "mix100"):
        cmd += ["-map", f"[{label}]", "-f", "null", "-"]
    return cmd


def parse_summaries(stderr: str) -> StemLoudness:
    """Read the three ebur128 summaries out of ffmpeg's stderr.

    Raises:
        MeasureError: a summary or a number is missing; never a guess.
    """
    starts = list(_SUMMARY.finditer(stderr))
    blocks = {
        m.group(1): stderr[m.end() : (starts[i + 1].start() if i + 1 < len(starts) else None)]
        for i, m in enumerate(starts)
    }

    def number(name: str, pattern: re.Pattern[str]) -> float:
        found = pattern.search(blocks.get(name, ""))
        if found is None:
            raise MeasureError(f"no number in the {name} summary")
        return float(found.group(1))

    return StemLoudness(
        backing_lufs=number(_BACKING_NAME, _INTEGRATED),
        mix50_lufs=number(_MIX_NAME, _INTEGRATED),
        mix_peak_dbtp=number(_PEAK_NAME, _TRUE_PEAK),
    )


def measure(vocal: Path, nonvocal: Path) -> StemLoudness:
    """Measure a stem pair (single thread, so a library sweep leaves the CPU to playback).

    Raises:
        MeasureError: ffmpeg failed, timed out, or its output has no summary.
    """
    try:
        done = subprocess.run(
            measure_command(vocal, nonvocal),
            capture_output=True,
            text=True,
            check=False,
            timeout=MEASURE_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as exc:
        raise MeasureError(f"ffmpeg took over {MEASURE_TIMEOUT_S} s") from exc
    if done.returncode != 0:
        raise MeasureError(f"ffmpeg exited {done.returncode}: {done.stderr[-300:]}")
    return parse_summaries(done.stderr)


def read_tag(nonvocal: Path) -> StemLoudness | None:
    """The stored measurements, or None when any is missing or unreadable (unmeasured)."""
    try:
        tags = MP4(nonvocal).tags
    except (MutagenError, OSError) as exc:
        logger.warning(f"Cannot read tags of {nonvocal.name}: {exc}")
        return None
    if tags is None:
        return None
    try:
        numbers = [
            float(bytes(tags[key][0]).decode()) for key in (_BACKING_TAG, _MIX_TAG, _PEAK_TAG)
        ]
    except KeyError:
        return None
    except (ValueError, IndexError) as exc:
        logger.warning(f"Unreadable loudness tag on {nonvocal.name}: {exc}")
        return None
    return StemLoudness(*numbers)


def write_tag(nonvocal: Path, values: StemLoudness) -> None:
    """Store the measurements on the stem without ever leaving it half-written.

    The tags go on a copy that then replaces the original, so a crash keeps the
    old stem. The copy sits beside the stem, not in ``get_temp_directory()``,
    because ``os.replace`` cannot cross filesystems (a library on another drive).
    Its name is unique, so two writers (the app and a script) never share it,
    and a stale one an earlier write left behind is removed first.

    Raises:
        OSError, MutagenError: the copy could not be made, tagged or moved into place.
    """
    _remove_stale_copies(nonvocal)
    fd, name = tempfile.mkstemp(prefix=f".{nonvocal.name}.", suffix=".tagging", dir=nonvocal.parent)
    os.close(fd)
    copy = Path(name)
    try:
        shutil.copy2(nonvocal, copy)
        mp4 = MP4(copy)
        if mp4.tags is None:
            mp4.add_tags()
        for key, number in (
            (_BACKING_TAG, values.backing_lufs),
            (_MIX_TAG, values.mix50_lufs),
            (_PEAK_TAG, values.mix_peak_dbtp),
        ):
            mp4.tags[key] = [MP4FreeForm(str(number).encode(), dataformat=MP4FreeForm.FORMAT_TEXT)]
        mp4.save()
        os.replace(copy, nonvocal)
    finally:
        copy.unlink(missing_ok=True)  # gone already after a successful replace


def _remove_stale_copies(nonvocal: Path) -> None:
    """Delete copies of ``nonvocal`` that interrupted tag writes left beside it.

    Age goes by ctime: ``copy2`` gives the copy the stem's old mtime, but its
    creation (Windows) or last metadata change (Linux) is the write's own.
    """
    pattern = glob.escape(f".{nonvocal.name}.") + "*.tagging"
    for copy in nonvocal.parent.glob(pattern):
        try:
            if time.time() - copy.stat().st_ctime > STALE_COPY_S:
                copy.unlink()
                logger.info(f"Removed a stale tagging copy: {copy.name}")
        except OSError as exc:  # gone already, or another writer's
            logger.warning(f"Cannot remove {copy.name}: {exc}")
