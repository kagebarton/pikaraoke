#!/usr/bin/env python3
"""Run black-bar detection over the library and report what a crop would do.

Each video goes through ``bar_detect.detect``; the result is written as a table sorted by how
much a crop of the detected box would enlarge the picture on the TV window.

``--sheets`` also draws a contact sheet for each song a crop would touch, so the crop can be
judged by eye: frames from three spots, as the TV shows them now and as they would show cropped.

Read only: nothing is written next to a song, only under ``--out``.

Run from the repo root::

    python scripts/bar_probe.py [--folder PATH] [--out PATH] [--ids ID ...]
                                [--window 1920x1080] [--report report.md] [--sheets]
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

# Allow running as ``python scripts/bar_probe.py`` from repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

from pikaraoke.lib import bar_detect  # noqa: E402
from pikaraoke.lib.bar_detect import BarDetectError, Detection  # noqa: E402
from pikaraoke.lib.get_platform import get_default_dl_dir, get_platform  # noqa: E402
from pikaraoke.lib.library_regen import list_videos  # noqa: E402
from pikaraoke.lib.metadata_parser import extract_youtube_id  # noqa: E402

# The gain range that counts as "near the line" of MIN_GAIN.
NEAR_LINE = (1.05, 1.15)
# Sheet spots, as a share of the song, and the tile every picture is fitted into.
SPOTS = (0.25, 0.50, 0.75)
TILE = (480, 270)
HEADER_PX = 28
# Always drawn: the 4:3 picture with side bars, which must not crop.
ALWAYS_SHEET_IDS = {"UmTB6E5mU5w"}


class Reading(NamedTuple):
    """One song's detection result, or why there is none."""

    path: Path
    song_id: str
    detection: Detection | None
    error: str | None


class Row(NamedTuple):
    """A reading with the crop's gain on the window and the crop worth applying, if any."""

    reading: Reading
    gain: float | None
    crop: str | None


def read_library(videos: list[Path]) -> list[Reading]:
    """Detect bars in every video; a video ffmpeg cannot read keeps its error message."""
    readings = []
    started = time.monotonic()
    for i, path in enumerate(videos, 1):
        song_id = extract_youtube_id(path.name) or ""
        try:
            reading = Reading(path, song_id, bar_detect.detect(path), None)
        except BarDetectError as exc:
            reading = Reading(path, song_id, None, str(exc))
        readings.append(reading)
        print(f"[{i}/{len(videos)}] {time.monotonic() - started:6.0f}s  {path.name}", flush=True)
    return readings


def _reading_json(r: Reading) -> dict:
    d = r.detection
    return {
        "name": r.path.name,
        "id": r.song_id,
        "frame": [d.frame_w, d.frame_h] if d else None,
        "box": list(d.box) if d else None,
        "error": r.error,
    }


def make_row(reading: Reading, window: tuple[int, int]) -> Row:
    d = reading.detection
    if d is None:
        return Row(reading, None, None)
    return Row(reading, bar_detect.gain(d, *window), bar_detect.video_crop(d, *window))


def _near_line(row: Row) -> bool:
    return row.gain is not None and NEAR_LINE[0] <= row.gain <= NEAR_LINE[1]


def _cell(text: str) -> str:
    return text.replace("|", "/")


def _table_row(row: Row) -> str:
    r, d = row.reading, row.reading.detection
    if d is None:
        return f"| {r.song_id} | {_cell(r.path.name)} | | | | | |"
    left, top, right, bottom = bar_detect.bars(d)
    b = d.box
    return (
        f"| {r.song_id} | {_cell(r.path.name)} | {d.frame_w}x{d.frame_h} | "
        f"{b.w}x{b.h}+{b.x}+{b.y} | {left}/{top}/{right}/{bottom} | {row.gain:.2f} | "
        f"{row.crop or 'no'} |"
    )


def _id_list(title: str, rows: list[Row], extra=None) -> list[str]:
    lines = [f"## {title} ({len(rows)})", ""]
    for row in rows:
        r = row.reading
        lines.append(f"- {r.song_id or '-'}  {_cell(r.path.name)}" + (extra(row) if extra else ""))
    return lines + [""]


def build_report(rows: list[Row], window: tuple[int, int]) -> str:
    """The markdown report: counts, one table by gain, then the short lists."""
    decided = [r for r in rows if r.gain is not None]
    errors = [r for r in rows if r.reading.error]
    undecided = [r for r in rows if r.gain is None and not r.reading.error]
    cropped = [r for r in decided if r.crop]
    near = [r for r in decided if _near_line(r)]
    lines = [
        f"# Black-bar probe, {window[0]}x{window[1]} window, MIN_GAIN {bar_detect.MIN_GAIN}",
        "",
        f"- songs: {len(rows)}",
        f"- would crop: {len(cropped)}",
        f"- near the line ({NEAR_LINE[0]} to {NEAR_LINE[1]}): {len(near)}",
        f"- cannot decide: {len(undecided)}",
        f"- errors: {len(errors)}",
        "",
        "| ID | name | frame | box | bars L/T/R/B | gain | crop |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    by_gain = sorted(decided, key=lambda r: r.gain, reverse=True)
    lines += [_table_row(r) for r in by_gain + undecided + errors]
    lines.append("")
    lines += _id_list("Would crop", cropped, lambda r: f"  gain {r.gain:.2f}")
    lines += _id_list("Near the line", near)
    lines += _id_list("Cannot decide", undecided)
    lines += _id_list("Errors", errors, lambda r: f"  {r.reading.error}")
    return "\n".join(lines)


def grab_frame(path: Path, at: float) -> Image.Image | None:
    """One decoded frame at ``at`` seconds, or None when ffmpeg gives nothing."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{at:.2f}"]
    cmd += ["-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    if result.returncode != 0 or not result.stdout:
        return None
    return Image.open(io.BytesIO(result.stdout)).convert("RGB")


def fit_in_tile(image: Image.Image) -> Image.Image:
    """The picture scaled to fit a black tile, as the TV window shows it."""
    scale = min(TILE[0] / image.width, TILE[1] / image.height)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    tile = Image.new("RGB", TILE, "black")
    tile.paste(
        image.resize(size, Image.LANCZOS), ((TILE[0] - size[0]) // 2, (TILE[1] - size[1]) // 2)
    )
    return tile


def _crop(image: Image.Image, d: Detection) -> Image.Image:
    b = d.box
    return image.crop((b.x, b.y, b.x + b.w, b.y + b.h))


def contact_sheet(row: Row) -> Image.Image | None:
    """Three spots by two columns: the picture as the TV shows it now, and cropped."""
    path, d = row.reading.path, row.reading.detection
    _, _, duration = bar_detect.probe_video(path)
    frames = [grab_frame(path, duration * spot) for spot in SPOTS]
    if any(f is None for f in frames):
        return None
    columns = [("TV now", None), ("Cropped", d)]
    sheet = Image.new("RGB", (TILE[0] * len(columns), HEADER_PX + TILE[1] * len(SPOTS)), "#202020")
    draw = ImageDraw.Draw(sheet)
    draw.text((6, 8), f"{row.reading.song_id}  gain {row.gain:.2f}", fill="white")
    for col, (title, detection) in enumerate(columns):
        draw.text((TILE[0] * col + 220, 8), title, fill="#ffcc00")
        for rank, frame in enumerate(frames):
            picture = frame if detection is None else _crop(frame, detection)
            sheet.paste(fit_in_tile(picture), (TILE[0] * col, HEADER_PX + TILE[1] * rank))
    return sheet


def write_sheets(rows: list[Row], out: Path) -> int:
    """A sheet for each song a crop would touch, each near the line, and the pillarbox song."""
    sheets_dir = out / "sheets"
    sheets_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for row in rows:
        r = row.reading
        wanted = row.crop or _near_line(row) or r.song_id in ALWAYS_SHEET_IDS
        if row.gain is None or not wanted:
            continue
        sheet = contact_sheet(row)
        if sheet is None:
            print(f"no frames for {r.path.name}", file=sys.stderr)
            continue
        sheet.save(sheets_dir / f"{r.song_id or r.path.stem}.jpg", quality=88)
        written += 1
    return written


def parse_window(text: str) -> tuple[int, int]:
    width, _, height = text.partition("x")
    return int(width), int(height)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--folder", type=Path, default=Path(get_default_dl_dir(get_platform())).expanduser()
    )
    parser.add_argument("--out", type=Path, default=Path.home() / "probes" / "auto_crop_bars")
    parser.add_argument("--ids", nargs="*", help="only these YouTube IDs")
    parser.add_argument("--window", default="1920x1080", help="the TV window, WxH")
    parser.add_argument("--report", help="report file name under --out (markdown)")
    parser.add_argument("--sheets", action="store_true", help="draw contact sheets")
    args = parser.parse_args()

    window = parse_window(args.window)
    videos = list_videos(args.folder)
    if args.ids:
        videos = [v for v in videos if extract_youtube_id(v.name) in set(args.ids)]
    args.out.mkdir(parents=True, exist_ok=True)

    readings = read_library(videos)
    stem = Path(args.report).stem if args.report else "readings"
    readings_path = args.out / ("readings.json" if not args.report else f"{stem}.readings.json")
    readings_path.write_text(json.dumps([_reading_json(r) for r in readings], indent=1))
    rows = [make_row(r, window) for r in readings]
    if args.report:
        (args.out / args.report).write_text(build_report(rows, window))
        print(f"report: {args.out / args.report}")
    if args.sheets:
        print(f"sheets: {write_sheets(rows, args.out)} written under {args.out / 'sheets'}")


if __name__ == "__main__":
    main()
