"""Listening files for the onset snap's eight moves on the H/Hal outputs (CPU only, read-only).

For #1, #12 and #13 this writes an original and a snapped .ass into
<LIBRARY>/zh_probe/snap_check/listen/<video id>/, both through track.write_ass, so the only
difference between them is the snap. It then diffs the two files and writes LISTEN.txt: one row
per move with the mpv commands Ken runs on Windows.

The snap is the shipped `snap_line_onsets` from a `dev` checkout (the chinese_karaoke branch
carries an older onset_snap.py), run with no transcriber words and no doubted sources, as in
snap_check/snap_probe.py. The end snap is not run.

Run on the VM (conda env pik), from the repo root:
  ZH_PROBE_LIBRARY=<library> python scripts/zh_probe/snap_listen.py <dev checkout>
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from corpus import LIBRARY, PROBE_ROOT  # noqa: E402
from sheet import load_sheet  # noqa: E402
from track import PRE_ROLL_S, Timing, write_ass  # noqa: E402

LISTEN_DIR = PROBE_ROOT / "snap_check" / "listen"
LEAD_IN_S = 4.0  # each command starts this long before the earlier start
WIN_LIBRARY = "d:\\shared\\pikaraoke-songs"

# song number, video id, phase directory, arm
SONGS = (
    ("#1", "DYptgVvkVLQ", "phase1", "H"),
    ("#12", "UmTB6E5mU5w", "phase2", "Hal"),
    ("#13", "CvKvXNiXQZc", "phase2", "Hal"),
)
# the eight lines the snap moved, from snap_check/snap_probe.txt
EXPECTED = {
    "#1": {13},
    "#12": {0, 1, 22, 28, 33, 49},
    "#13": {0},
}
ROW_ORDER = (
    ("#12", 0),
    ("#13", 0),
    ("#1", 13),
    ("#12", 1),
    ("#12", 22),
    ("#12", 28),
    ("#12", 33),
    ("#12", 49),
)


def clock(t: float) -> str:
    cs = round(t * 100)
    return f"{cs // 6000}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def win_video(video_id: str) -> str:
    """The video path from the phase commands.txt line for this id, as written there."""
    for phase in ("phase1", "phase2"):
        for line in (PROBE_ROOT / phase / "commands.txt").read_text(encoding="utf-8").splitlines():
            m = re.search(r'mpv "([^"]+)"', line)
            if m and f"---{video_id}." in m.group(1):
                return m.group(1)
    raise SystemExit(f"no video path for {video_id} in phase1/phase2 commands.txt")


def snapped_timings(units: list[dict], vocal: Path, snap_line_onsets, rms_envelope_db):
    """Per-unit Timings after the onset snap, plus the (line, old start, new start) moves."""
    lines: dict[int, list[dict]] = {}
    for u in units:
        lines.setdefault(u["line"], []).append(
            {"word": u["text"], "start": u["start"], "end": u["end"]}
        )
    objs = [{"line_id": k, "words": w} for k, w in sorted(lines.items())]
    out, stats = snap_line_onsets(objs, vocal, env=rms_envelope_db(vocal))
    new = {o["line_id"]: o["words"] for o in out}
    timings, moves = [], []
    seen: dict[int, int] = {}
    for u in units:
        k = seen.get(u["line"], 0)
        seen[u["line"]] = k + 1
        w = new[u["line"]][k]
        timings.append(Timing(w["start"], w["end"], u.get("note")))
        if k == 0 and w["start"] != u["start"]:
            moves.append((u["line"], u["start"], w["start"]))
    assert len(moves) == stats["n_snapped"], (len(moves), stats["n_snapped"])
    return timings, moves


def write_ass_crlf(path: Path, sheet, timings: list[Timing]) -> None:
    """write_ass, with the CRLF endings the Windows runs saved, so files compare byte for byte."""
    write_ass(path, sheet, timings)
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))


def dialogue_lines(path: Path) -> list[str]:
    return [x for x in path.read_text(encoding="utf-8").splitlines() if x.startswith("Dialogue:")]


def main(dev_root: Path) -> None:
    sys.path.insert(0, str(dev_root))
    from pikaraoke.lib.onset_snap import rms_envelope_db, snap_line_onsets

    rows: dict[tuple[str, int], dict] = {}
    diff_report = []
    for num, vid, phase, arm in SONGS:
        src = PROBE_ROOT / phase / vid
        units = json.loads((src / f"{arm}.json").read_text(encoding="utf-8"))["units"]
        sheet = load_sheet(vid)
        vocal = next(p for p in (LIBRARY / "vocal").iterdir() if vid in p.name)
        timings, moves = snapped_timings(units, vocal, snap_line_onsets, rms_envelope_db)
        got = {n for n, _, _ in moves}
        assert got == EXPECTED[num], (num, sorted(got))

        out = LISTEN_DIR / vid
        out.mkdir(parents=True, exist_ok=True)
        original = out / "original.ass"
        snapped = out / "snapped.ass"
        shutil.copyfile(src / f"{arm}.ass", original)
        write_ass_crlf(snapped, sheet, timings)

        # the saved .ass must be what write_ass makes from the saved JSON, or the diff is not
        # only the snap
        rebuilt = out / "rebuilt.tmp"
        write_ass_crlf(rebuilt, sheet, [Timing(u["start"], u["end"], u.get("note")) for u in units])
        assert rebuilt.read_bytes() == original.read_bytes(), f"{num}: saved .ass != rebuilt"
        rebuilt.unlink()

        a, b = dialogue_lines(original), dialogue_lines(snapped)
        assert len(a) == len(b) == len(sheet.lines)
        differ = {n for n, (x, y) in enumerate(zip(a, b)) if x != y}
        header_same = (
            original.read_text(encoding="utf-8").split("[Events]")[0]
            == snapped.read_text(encoding="utf-8").split("[Events]")[0]
        )
        diff_report.append((num, vid, sorted(differ), sorted(got), header_same))

        video = win_video(vid)
        for n, old, new in moves:
            rows[(num, n)] = {
                "vid": vid,
                "text": sheet.lines[n],
                "old": old,
                "new": new,
                "video": video,
            }

    write_listen(rows, diff_report)
    for num, vid, differ, expected, header_same in diff_report:
        print(num, vid, "differing lines:", differ, "moves:", expected, "header same:", header_same)


def command(video: str, ass: str, start: float) -> str:
    return f'mpv "{video}" --sub-file="{ass}" --start={max(0.0, start):.2f}'


def write_listen(rows: dict, diff_report: list) -> None:
    out = [
        "Onset snap, eight moves: listening procedure",
        "",
        "Each row is one line whose start the snap moved. Run the two commands in a Windows",
        "prompt, original first, then snapped. Each starts 4 s before the earlier of the two",
        "starts (rows 1 and 2 are the exception, see below). Watch the first character's sweep:",
        "does the fill begin when the voice begins that line?",
        "",
        "Answer each row with one of: snapped better / original better / same / both wrong,",
        "plus a note if you have one.",
        "",
        "Rows 1 and 2: the original start is 0.00 s, the glitch itself, so 4 s before it would be",
        "the start of the video. Those commands start 4 s before the snapped start instead; the",
        "original shows the line on screen with its first character already sweeping.",
        "Row 8 (#12 line 49) is the odd one: the stem is a steady -30 dB before the new start,",
        "not quiet, so listen for what is sung or played in that stretch.",
        "Row 7: the line before it (#12 line 32) also differs, only in staying on screen 0.41 s",
        "longer, because the writer ends a line when the next one starts. Its sweeps are unchanged;",
        "do not judge it.",
        "",
    ]
    for i, key in enumerate(ROW_ORDER, 1):
        r = rows[key]
        num, n = key
        base = f"{WIN_LIBRARY}\\zh_probe\\snap_check\\listen\\{r['vid']}"
        lead = min(r["old"], r["new"]) if r["old"] > 0 else r["new"]
        start = lead - LEAD_IN_S
        out += [
            f"{i}. {num} line {n}: {r['text']}",
            f"   old start {clock(r['old'])} ({r['old']:.2f} s), new start {clock(r['new'])} "
            f"({r['new']:.2f} s), shift {r['new'] - r['old']:+.2f} s",
            f"   original: {command(r['video'], base + chr(92) + 'original.ass', start)}",
            f"   snapped:  {command(r['video'], base + chr(92) + 'snapped.ass', start)}",
            "   answer:   snapped better / original better / same / both wrong",
            "   note:",
            "",
        ]
    out.append(f"The line appears {PRE_ROLL_S:g} s before its first character in both files.")
    (LISTEN_DIR / "LISTEN.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
