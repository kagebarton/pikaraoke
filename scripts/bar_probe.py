#!/usr/bin/env python3
"""Run black-bar detection over the library and report what a crop would do.

Each video goes through ``bar_detect.detect``; the result is written as a table sorted by how
much a crop would enlarge the picture on the TV window, under two readings of the bars:

- A: the box exactly as detected.
- B: ``symmetric_bars`` applied first, which evens out the bars on an axis when one side reads
  short (burned-in subtitles sitting in a bar make that side read narrower).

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

# The gain range that counts as "near the line" for any threshold Ken might pick.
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
    """A reading with its numbers under both options."""

    reading: Reading
    gain_a: float | None
    crop_a: str | None
    detection_b: Detection | None  # None unless B differs from A
    gain_b: float | None
    crop_b: str | None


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
    """The gain and crop under option A, and under B where B differs."""
    d = reading.detection
    if d is None:
        return Row(reading, None, None, None, None, None)
    sym = bar_detect.symmetric_bars(d)
    gain_a = bar_detect.gain(d, *window)
    if sym == d:
        return Row(reading, gain_a, bar_detect.video_crop(d, *window), None, None, None)
    return Row(
        reading,
        gain_a,
        bar_detect.video_crop(d, *window),
        sym,
        bar_detect.gain(sym, *window),
        bar_detect.video_crop(sym, *window),
    )


def _near_line(row: Row) -> bool:
    gains = [g for g in (row.gain_a, row.gain_b) if g is not None]
    return any(NEAR_LINE[0] <= g <= NEAR_LINE[1] for g in gains)


def _cell(text: str) -> str:
    return text.replace("|", "/")


def _table_row(row: Row) -> str:
    r, d = row.reading, row.reading.detection
    if d is None:
        return f"| {r.song_id} | {_cell(r.path.name)} | | | | | | | |"
    left, top, right, bottom = bar_detect.bars(d)
    b = d.box
    gain_b = f"{row.gain_b:.2f}" if row.gain_b is not None else ""
    crop_b = ""
    if row.detection_b is not None:
        crop_b = row.crop_b or "no"
    return (
        f"| {r.song_id} | {_cell(r.path.name)} | {d.frame_w}x{d.frame_h} | "
        f"{b.w}x{b.h}+{b.x}+{b.y} | {left}/{top}/{right}/{bottom} | {row.gain_a:.2f} | "
        f"{row.crop_a or 'no'} | {gain_b} | {crop_b} |"
    )


def _id_list(title: str, rows: list[Row], extra=None) -> list[str]:
    lines = [f"## {title} ({len(rows)})", ""]
    for row in rows:
        r = row.reading
        lines.append(f"- {r.song_id or '-'}  {_cell(r.path.name)}" + (extra(row) if extra else ""))
    return lines + [""]


def build_report(rows: list[Row], window: tuple[int, int]) -> str:
    """The markdown report: counts, one table by gain, then the short lists."""
    decided = [r for r in rows if r.gain_a is not None]
    errors = [r for r in rows if r.reading.error]
    undecided = [r for r in rows if r.gain_a is None and not r.reading.error]
    crop_a = [r for r in decided if r.crop_a]
    changed = [r for r in decided if r.detection_b is not None]
    crop_b = [r for r in decided if (r.crop_b if r.detection_b is not None else r.crop_a)]
    near = [r for r in decided if _near_line(r)]
    lines = [
        f"# Black-bar probe, {window[0]}x{window[1]} window, MIN_GAIN {bar_detect.MIN_GAIN}",
        "",
        f"- songs: {len(rows)}",
        f"- would crop under A: {len(crop_a)}",
        f"- would crop under B: {len(crop_b)}",
        f"- changed by B: {len(changed)}",
        f"- near the line ({NEAR_LINE[0]} to {NEAR_LINE[1]}): {len(near)}",
        f"- cannot decide: {len(undecided)}",
        f"- errors: {len(errors)}",
        "",
        "| ID | name | frame | box | bars L/T/R/B | gain A | crop A | gain B | crop B |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    by_gain = sorted(decided, key=lambda r: r.gain_a, reverse=True)
    lines += [_table_row(r) for r in by_gain + undecided + errors]
    lines.append("")
    lines += _id_list("Would crop under A", crop_a, lambda r: f"  gain {r.gain_a:.2f}")
    lines += _id_list("Changed by B", changed, lambda r: f"  {r.gain_a:.2f} -> {r.gain_b:.2f}")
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
    """Three spots by two or three columns: now, cropped A, and cropped B where B differs."""
    path, d = row.reading.path, row.reading.detection
    _, _, duration = bar_detect.probe_video(path)
    frames = [grab_frame(path, duration * spot) for spot in SPOTS]
    if any(f is None for f in frames):
        return None
    columns = [("TV now", None), ("Cropped A", d)]
    if row.detection_b is not None:
        columns.append(("Cropped B", row.detection_b))
    sheet = Image.new("RGB", (TILE[0] * len(columns), HEADER_PX + TILE[1] * len(SPOTS)), "#202020")
    draw = ImageDraw.Draw(sheet)
    gain_b = f" B {row.gain_b:.2f}" if row.gain_b is not None else ""
    draw.text((6, 8), f"{row.reading.song_id}  gain A {row.gain_a:.2f}{gain_b}", fill="white")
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
        wanted = row.crop_a or row.crop_b or _near_line(row) or r.song_id in ALWAYS_SHEET_IDS
        if row.gain_a is None or not wanted:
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
