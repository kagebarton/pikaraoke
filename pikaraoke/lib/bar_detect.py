"""Find black bars baked into a video's picture, once per song, so playback can crop them.

The detected box is stored and the crop is decided at song start, because how much a crop
gains depends on the window the picture is shown in: the same letterbox is worth cropping on a
16:9 TV and not on a 4:3 one. Detection samples many short windows across the song and takes the
outermost content box; a single ``cropdetect`` reading on a dark music video is unreliable
(readings on one song ranged from 234x154 to 632x84).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import NamedTuple

# Bump when detection changes; the sweep re-scans rows from older versions.
DETECTOR_VERSION = 1

# Where and how long to sample: away from intros and outros, which are often black.
WINDOWS = 15
FIRST, LAST = 0.08, 0.92
WINDOW_S = 1

# round=2: the default 16 throws away precision. skip=0: the default skips the first 2 frames
# of each short window. reset=0: each reading carries the window's box so far.
CROPDETECT = "cropdetect=limit=24:round=2:skip=0:reset=0"

# A content box under half the frame on either axis means "cannot decide", so a song that is
# dark throughout is never cropped to a sliver.
MIN_BOX = 0.5

# Crop only when the picture shows at least this much larger.
MIN_GAIN = 0.10

_READING = re.compile(r"x1:(\d+) x2:(\d+) y1:(\d+) y2:(\d+)")
_DB_FORM = re.compile(r"(\d+)x(\d+):(\d+)x(\d+)\+(\d+)\+(\d+)")


class Box(NamedTuple):
    """A rectangle in the video's stored pixels."""

    x: int
    y: int
    w: int
    h: int


class Detection(NamedTuple):
    """The frame size and the picture's box inside it."""

    frame_w: int
    frame_h: int
    box: Box

    def to_db(self) -> str:
        """The stored form, e.g. ``656x480:632x274+8+102``."""
        b = self.box
        return f"{self.frame_w}x{self.frame_h}:{b.w}x{b.h}+{b.x}+{b.y}"

    @staticmethod
    def from_db(value: str | None) -> Detection | None:
        """Read the stored form back; None for no value, ``''`` or a malformed one."""
        match = _DB_FORM.fullmatch(value or "")
        if not match:
            return None
        frame_w, frame_h, w, h, x, y = (int(g) for g in match.groups())
        return Detection(frame_w, frame_h, Box(x, y, w, h))


class BarDetectError(Exception):
    """ffprobe or ffmpeg could not read the video."""


def probe_video(path: Path) -> tuple[int, int, float]:
    """Width, height and duration of the first video stream."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height:format=duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BarDetectError(f"ffprobe failed on {path.name}: {exc}") from exc
    if result.returncode != 0:
        raise BarDetectError(f"ffprobe exited {result.returncode} on {path.name}")
    try:
        info = json.loads(result.stdout)
        stream = info["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
        duration = float(info["format"]["duration"])
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise BarDetectError(f"ffprobe gave no usable size or duration for {path.name}") from exc
    if width <= 0 or height <= 0 or duration <= 0:
        raise BarDetectError(f"ffprobe gave no usable size or duration for {path.name}")
    return width, height, duration


def window_starts(duration: float) -> list[float]:
    """Start times of the sample windows, evenly from ``FIRST`` to ``LAST`` of the duration."""
    step = (LAST - FIRST) / (WINDOWS - 1)
    return [round(duration * (FIRST + i * step), 2) for i in range(WINDOWS)]


def cropdetect_output(path: Path, start: float) -> str:
    """ffmpeg's stderr from running ``cropdetect`` over one window of the video."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-threads",
        "1",  # keeps the sweep light while a song plays
        "-ss",
        str(start),  # before -i: a fast seek
        "-t",
        str(WINDOW_S),
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-vf",
        CROPDETECT,
        "-an",
        "-sn",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BarDetectError(f"ffmpeg failed on {path.name}: {exc}") from exc
    if result.returncode != 0:
        last = result.stderr.strip().splitlines()[-1:] or [""]
        raise BarDetectError(f"ffmpeg exited {result.returncode} on {path.name}: {last[0]}")
    return result.stderr


def parse_cropdetect(text: str) -> Box | None:
    """The union of every usable ``cropdetect`` reading in ``text``; None when there is none.

    Readings are found anywhere in the text, not line by line: ffmpeg can glue one onto the end
    of a ``frame=`` progress line. A reading whose edges cross is an all-black frame.
    """
    x1s, x2s, y1s, y2s = [], [], [], []
    for match in _READING.finditer(text):
        x1, x2, y1, y2 = (int(g) for g in match.groups())
        if x2 < x1 or y2 < y1:
            continue
        x1s.append(x1)
        x2s.append(x2)
        y1s.append(y1)
        y2s.append(y2)
    if not x1s:
        return None
    x1, x2, y1, y2 = min(x1s), max(x2s), min(y1s), max(y2s)
    return Box(x1, y1, x2 - x1 + 1, y2 - y1 + 1)


def even_inside(box: Box) -> Box:
    """Round the box inward to even edges, so a crop stays on whole 4:2:0 chroma samples."""
    left = box.x + box.x % 2
    top = box.y + box.y % 2
    right = (box.x + box.w) // 2 * 2
    bottom = (box.y + box.h) // 2 * 2
    return Box(left, top, right - left, bottom - top)


def detect(path: Path) -> Detection | None:
    """The picture's box inside the frame; None when the song cannot be decided.

    Raises:
        BarDetectError: the video could not be read at all (retry later, unlike None).
    """
    frame_w, frame_h, duration = probe_video(path)
    output = "\n".join(cropdetect_output(path, start) for start in window_starts(duration))
    box = parse_cropdetect(output)
    if box is None or box.w < MIN_BOX * frame_w or box.h < MIN_BOX * frame_h:
        return None
    return Detection(frame_w, frame_h, even_inside(box))


def bars(d: Detection) -> tuple[int, int, int, int]:
    """Left, top, right and bottom bar widths in pixels."""
    b = d.box
    return b.x, b.y, d.frame_w - b.x - b.w, d.frame_h - b.y - b.h


def symmetric_bars(d: Detection, min_ratio: float = 0.5) -> Detection:
    """Even out the bars on an axis when one side reads short.

    Burned-in subtitles in a bar make that side read narrower. When both bars on an axis are
    above 0 and the smaller is at least ``min_ratio`` of the larger, both take the larger.
    """
    left, top, right, bottom = bars(d)

    def even_out(near: int, far: int) -> tuple[int, int]:
        if near > 0 and far > 0 and min(near, far) >= min_ratio * max(near, far):
            return max(near, far), max(near, far)
        return near, far

    left, right = even_out(left, right)
    top, bottom = even_out(top, bottom)
    box = Box(left, top, d.frame_w - left - right, d.frame_h - top - bottom)
    return Detection(d.frame_w, d.frame_h, even_inside(box))


def gain(d: Detection, window_w: int, window_h: int) -> float:
    """How much larger the cropped picture shows than the uncropped one, in the window."""
    cropped = min(window_w / d.box.w, window_h / d.box.h)
    uncropped = min(window_w / d.frame_w, window_h / d.frame_h)
    return cropped / uncropped


def video_crop(
    d: Detection, window_w: int, window_h: int, min_gain: float = MIN_GAIN
) -> str | None:
    """mpv's ``video-crop`` value when the crop is worth it in this window, else None."""
    if gain(d, window_w, window_h) < 1 + min_gain:
        return None
    b = d.box
    return f"{b.w}x{b.h}+{b.x}+{b.y}"
