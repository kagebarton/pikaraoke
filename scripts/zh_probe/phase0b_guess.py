"""Phase 0b fallback: save each song's worksheet reference version as its sheet, unconfirmed.

Ken ruled (2026-12-09) that Phase 2 runs without the friend's worksheet answers. The guess is
the version phase0b_worksheet.py measures its spots against: the cleaned candidate text that best
matches the whisper transcript. It is written to <PROBE_ROOT>/sheets/<video_id>.txt, where the
alignment runners read sheets, and listed in sheets/GUESSED.txt (video id, version, its files)
so a guessed sheet is never mistaken for a confirmed one. A song that already has a sheet is
left alone, so a confirmed sheet is never overwritten.

Run: PYTHONPATH=<opencc-python-reimplemented> python -P scripts/zh_probe/phase0b_guess.py
       --songs 3,4,5,6,7,8,10,12,13,14,15,16
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from corpus import CONFIRMED_DIR, PILOT, REST  # noqa: E402
from phase0b_worksheet import shortlist  # noqa: E402

MANIFEST = CONFIRMED_DIR / "GUESSED.txt"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--songs", required=True, help="song numbers, e.g. 3,4,10")
    args = parser.parse_args()
    wanted = args.songs.split(",")
    songs = [s for s in PILOT + REST if str(s.num) in wanted]

    added = []
    for song in songs:
        sheet = CONFIRMED_DIR / f"{song.video_id}.txt"
        if sheet.exists():
            print(f"#{song.num} {song.video_id}: has a sheet, left alone")
            continue
        _, versions, best = shortlist(song, [])
        sheet.write_text(best["text"] + "\n", encoding="utf-8")
        f1 = max(s["f1"] for s in best["scores"])
        added.append(
            f"{song.video_id}\t#{song.num}\tversion {best['label']} of {len(versions)}\t"
            f"f1 {f1:.3f}\t{', '.join(best['files'])}"
        )
        print(f"#{song.num} {song.video_id}: version {best['label']} (f1 {f1:.3f}) -> {sheet.name}")
    if added:
        with MANIFEST.open("a", encoding="utf-8") as out:
            out.write("".join(line + "\n" for line in added))


if __name__ == "__main__":
    main()
