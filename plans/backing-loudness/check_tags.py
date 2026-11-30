"""GATE L script check: read every stem tag in a library and print what each song would play at.

Usage: PYTHONPATH=. python plans/backing-loudness/check_tags.py <library folder> [--target -24]

Prints one TSV row per song with both stems (raw tags, the gain, and the loudness the remix
reaches at 50% vocal and the true peak at 100% vocal), then a count of songs without a tag.
No verdicts: the judge reads the table. Read-only.
"""

import argparse
import sys
from pathlib import Path

from pikaraoke.lib.stem_loudness import BALLAD_HEADROOM_DB, PEAK_CEILING_DBTP, gain_db, read_tag

SONG_EXTS = {".mp4", ".mkv", ".webm", ".avi", ".mov"}


def held_by(target: float, backing: float, mix50: float, peak: float, gain: float) -> str:
    """Which term set the gain: "" for the backing-at-target term, else "cap" or "limit"."""
    if gain >= target - backing - 1e-9:
        return ""
    return "cap" if abs(gain - (target + BALLAD_HEADROOM_DB - mix50)) < 1e-9 else "limit"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("library", type=Path)
    parser.add_argument("--target", type=float, default=-24.0)
    args = parser.parse_args()

    print("song\tbacking_lufs\tmix50_lufs\tpeak_dbtp\tgain_db\tbacking_played\tmix50_played\t"
          "peak100_played\theld_by")
    untagged, no_stems = [], 0
    for song in sorted(p for p in args.library.iterdir() if p.suffix.lower() in SONG_EXTS):
        nonvocal = song.parent / "nonvocal" / f"{song.stem}---nonvocal.m4a"
        vocal = song.parent / "vocal" / f"{song.stem}---vocal.m4a"
        if not (vocal.is_file() and nonvocal.is_file()):
            no_stems += 1
            continue
        values = read_tag(nonvocal)
        if values is None:
            untagged.append(song.stem)
            continue
        gain = gain_db(values, args.target)
        held = held_by(args.target, values.backing_lufs, values.mix50_lufs, values.mix_peak_dbtp, gain)
        print(
            f"{song.stem}\t{values.backing_lufs:.1f}\t{values.mix50_lufs:.1f}\t"
            f"{values.mix_peak_dbtp:.1f}\t{gain:+.2f}\t{values.backing_lufs + gain:.1f}\t"
            f"{values.mix50_lufs + gain:.1f}\t{values.mix_peak_dbtp + gain:.1f}\t{held}"
        )
    print(f"# target {args.target}; ceiling {PEAK_CEILING_DBTP}; without stems: {no_stems}; "
          f"stems but no tag: {len(untagged)}", file=sys.stderr)
    for stem in untagged:
        print(f"# untagged: {stem}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
