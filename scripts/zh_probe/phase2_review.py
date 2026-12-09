"""Phase 2: Ken's review sheet and the raw tables, from what phase2_run.py saved.

CPU only and re-runnable. Writes into <PROBE_ROOT>/phase2/:
  review.csv           one row per song and arm: its sheet (guessed or confirmed), the times of
                       its worksheet spots, blank columns for Ken's overall call and a note
  spots.txt            each worksheet spot with every version's wording there, the sheet's marked
  commands.txt         the mpv command for every song and arm
  runs.txt             wall time, peak VRAM and unit counts per song and arm, no tallies
  lang_songs_all.txt   the language-guess row of all twenty songs for GATE ZL: the pilot four and
                       four English controls from phase1b/lang/, the twelve from phase2/lang/

The sheets are guessed (ruling 10), so the review shows where the candidate lyric versions
disagreed: a bad line that sits on a spot may be the sheet's fault, not the arm's.

Run (PowerShell, from the repo root):
  $env:PYTHONUTF8 = "1"
  uv run --with opencc-python-reimplemented python scripts/zh_probe/phase2_review.py
"""

from __future__ import annotations

import csv
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from corpus import CONFIRMED_DIR, PROBE_ROOT, REST, Song  # noqa: E402
from phase0b_score import transcript_chars  # noqa: E402
from phase0b_worksheet import build_spots, shortlist  # noqa: E402
from phase1_review import CALLS, load_records, write_commands, write_runs  # noqa: E402
from phase1b_lang import SONG_COLUMNS, SONGS, song_row, tsv  # noqa: E402
from phase2_run import OUT_DIR  # noqa: E402

PHASE1B_DIR = PROBE_ROOT / "phase1b"
MARK_RE = re.compile(r'<mark class="(?:diff|gap)">(.*?)</mark>')


def guessed() -> dict[str, str]:
    """Video id -> "version A of 5" for each sheet listed in sheets/GUESSED.txt."""
    manifest = CONFIRMED_DIR / "GUESSED.txt"
    rows = [line.split("\t") for line in manifest.read_text(encoding="utf-8").splitlines()]
    return {row[0]: row[2] for row in rows if row}


def song_spots(song: Song) -> tuple[str, list[dict]]:
    """The reference version's label and the worksheet spots, as phase0b_worksheet built them."""
    record, versions, best = shortlist(song, [])
    heard, segment_of = transcript_chars(record["segments"])
    spots = build_spots(versions, best["label"], heard, record["segments"], segment_of)
    return best["label"], spots


def plain(snippet_html: str) -> str:
    """A spot's wording as text, the difference in [brackets] ([] where this version has none)."""
    return html.unescape(MARK_RE.sub(lambda m: f"[{m.group(1)}]", snippet_html))


def write_review(spots: dict[str, tuple[str, list[dict]]], sheet_of: dict[str, str]) -> None:
    path = OUT_DIR / "review.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(["song", "title", "lang", "arm", "sheet", "worksheet spots", "call", "note"])
        for song in REST:
            for arm in load_records(OUT_DIR, song.video_id):
                spans = " ".join(s["span"] for s in spots[song.video_id][1]) or "none"
                out.writerow(
                    [f"#{song.num}", song.title, song.lang, arm, sheet_of[song.video_id], spans]
                    + ["", ""]
                )
        out.writerow([])
        out.writerow(["", f"call: {CALLS}"])


def write_spots(spots: dict[str, tuple[str, list[dict]]], sheet_of: dict[str, str]) -> None:
    lines = []
    for song in REST:
        ref, song_list = spots[song.video_id]
        lines.append(
            f"# #{song.num} {song.title} [{song.video_id}] sheet {sheet_of[song.video_id]}; "
            f"spots measured against version {ref}: {len(song_list)}"
        )
        for spot in song_list:
            lines.append(f"  {spot['span']}")
            for v in spot["variants"]:
                tag = " (sheet)" if ref in v["labels"] else ""
                lines.append(f"    {','.join(v['labels'])}{tag}: {plain(v['html'])}")
        lines.append("")
    (OUT_DIR / "spots.txt").write_text("\n".join(lines), encoding="utf-8")


def write_lang_all() -> None:
    sources = [(PHASE1B_DIR, video_id) for video_id, _, _ in SONGS]
    sources += [(OUT_DIR, s.video_id) for s in REST]
    rows = []
    for folder, video_id in sources:
        path = folder / "lang" / f"{video_id}.json"
        if not path.exists():
            print(f"no language record {path}")
            continue
        rows.append([folder.name, *song_row(json.loads(path.read_text(encoding="utf-8")))])
    (OUT_DIR / "lang_songs_all.txt").write_text(
        tsv(["phase", *SONG_COLUMNS], rows), encoding="utf-8"
    )


def main() -> None:
    names = guessed()
    sheet_of = {
        s.video_id: f"guessed, {names[s.video_id]}" if s.video_id in names else "confirmed"
        for s in REST
    }
    spots = {s.video_id: song_spots(s) for s in REST}
    write_review(spots, sheet_of)
    write_spots(spots, sheet_of)
    write_commands(REST, OUT_DIR)
    write_runs(REST, OUT_DIR)
    write_lang_all()
    print(f"wrote review.csv, spots.txt, commands.txt, runs.txt, lang_songs_all.txt in {OUT_DIR}")


if __name__ == "__main__":
    main()
