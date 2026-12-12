"""Phase 6.1: listening files for the Chinese end snap, on the songs as Phase 5 timed them.

Per song, rebuilds what ``LyricAlignStage._run_chinese`` wrote from its alignment-debug bundle
(the sheet, the CTC units, the onset snap), checks the rebuild against the bundle and the saved
``.ass`` (A: onset moves, B: byte-identical ``.ass``), runs ``snap_line_ends`` on the same
envelope and writes ``original.ass`` / ``snapped.ass`` with the snap's extensions. Nothing is
written for any song until every song's A and B pass. Then ``LISTEN.txt``: four whole songs
(Part A) and about twenty spots (Part B), mpv commands (Windows paths) or VLC commands (this machine). Raw numbers, no
verdicts.

    python scripts/zh_build/end_snap_listen.py --library /home/ken/pikaraoke-songs \\
        --phase5 zh_build/phase5/after --out zh_build/phase6
"""

import argparse
import json
import statistics
import sys
from pathlib import Path, PurePath, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pikaraoke.lib import chinese_timing  # noqa: E402
from pikaraoke.lib.onset_snap import (  # noqa: E402
    decode_env_db,
    snap_line_ends,
    snap_line_onsets,
)
from pikaraoke.pipeline.config import PipelineConfig  # noqa: E402
from pikaraoke.pipeline.stages.lyric_align import generate_ass  # noqa: E402

# The sixteen, numbered as the Phase 5 listening sheet. #2 is left out: its Genius text is
# known misplaced, so its endings say nothing about the snap.
SONGS = {
    1: "DYptgVvkVLQ", 3: "OR-0wptI_u0", 4: "ocDo3ySyHSI", 5: "IgvDMB5fR-8",
    6: "m4nu_F_9dWU", 7: "JM9rx_hN1Ko", 8: "RIq7Tz9nYD8", 9: "8NJVNkzhJM4",
    10: "7qeShSmmsNg", 11: "qu_FSptjRic", 12: "UmTB6E5mU5w", 13: "CvKvXNiXQZc",
    14: "tDw_ULjZWA8", 15: "U_EgeFUTbW4", 16: "cPKfUWDmNbo",
}  # fmt: skip
FORCED_WHOLE = 4  # its 4.78 s extension is the longest
WHOLE_PER_LANGUAGE = 2
SPOTS_LARGEST = 8
SPOTS_TO_BOUND = 8
SPOTS_MEDIAN = 4
SPOTS_PER_SONG = 3
BEFORE_S = 4.0
AFTER_S = 3.0


def _find(folder: Path, pattern: str) -> Path:
    matches = sorted(folder.glob(pattern))
    if len(matches) != 1:
        sys.exit(f"expected one {pattern} in {folder}, found {len(matches)}")
    return matches[0]


def _events(ass: str) -> tuple[str, list[str]]:
    """The ``.ass`` text before ``[Events]``'s dialogue lines, and those lines."""
    head, _, tail = ass.partition("[Events]\n")
    head += "[Events]\n"
    lines = tail.split("\n")
    return head + lines[0] + "\n", [line for line in lines[1:] if line]


def rebuild(library: Path, phase5: Path, song_no: int, song_id: str) -> dict:
    """One song as the stage built it, plus the saved files it must equal."""
    bundle_path = _find(phase5 / "alignment_debug", f"*---{song_id}.json")
    bundle = json.loads(bundle_path.read_text("utf-8"))
    sheet = chinese_timing.parse_lines(bundle["lyrics"]["lines"])
    spans = [None if u is None else tuple(u[:2]) for u in bundle["ctc"]["units"]]
    objs = chinese_timing.line_objects(sheet, chinese_timing.fill_untimed(spans))
    stem = _find(library / "vocal", f"*{song_id}---vocal.m4a")
    env = decode_env_db(stem, "end snap listen")
    if env is None:
        sys.exit(f"#{song_no} {song_id}: the envelope did not decode")
    onset_objs, onset = snap_line_onsets(objs, stem, env)
    saved = _find(phase5 / "karaoke", f"*{song_id}.ass")
    return {
        "no": song_no,
        "id": song_id,
        "language": bundle["ctc"]["language"],
        "stem": stem,
        "video": _find(library, f"*---{song_id}.mp4"),
        "env": env,
        "objs": onset_objs,
        "onset": onset,
        "bundle_onsets": bundle["ctc"]["onset_snap"]["snaps"],
        "saved_ass": (text := saved.read_bytes().decode("utf-8")),
        "eol": "\r\n" if "\r\n" in text else "\n",
    }


def _window_diff(rebuilt: str, saved: str) -> tuple[int, int]:
    """Events whose dialogue differs, and those that differ in more than the window's start and
    end by one centisecond.

    The bundle rounds unit times to 3 places and the writer truncates the event window to
    centiseconds, so float noise in the stage's own values moves a window by 0.01 s now and then;
    every ``\\k`` tag is rounded, so the sweeps are unaffected.
    """
    ev_r, ev_s = _events(rebuilt)[1], _events(saved)[1]
    if len(ev_r) != len(ev_s):
        return len(ev_r), len(ev_r)
    differing = [(a, b) for a, b in zip(ev_r, ev_s) if a != b]
    beyond = 0
    for a, b in differing:
        fa, fb = a.split(",", 3), b.split(",", 3)
        if (
            fa[0] != fb[0]
            or fa[3] != fb[3]
            or not (_cs(fa[1]) - _cs(fb[1]) in (-1, 0, 1) and _cs(fa[2]) - _cs(fb[2]) in (-1, 0, 1))
        ):
            beyond += 1
    return len(differing), beyond


def _cs(stamp: str) -> int:
    h, m, rest = stamp.split(":")
    s, c = rest.split(".")
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 100 + int(c)


def check_a_b(song: dict, original: str) -> dict:
    """A: the rebuilt onset moves equal the bundle's. B: the rebuilt ``.ass`` equals the saved
    one (``original`` has LF endings; the Windows run saved CRLF). ``B_strict`` is byte equality;
    ``B`` also passes when only event windows differ, by one centisecond (see
    :func:`_window_diff`)."""
    snaps = song["onset"].get("snaps", [])
    strict = original.replace("\n", song["eol"]) == song["saved_ass"]
    differing, beyond = _window_diff(original, song["saved_ass"].replace(song["eol"], "\n"))
    return {
        "A": snaps == song["bundle_onsets"],
        "B_strict": strict,
        "B": strict or beyond == 0,
        "B_window_diffs": differing,
        "onset_moves": len(snaps),
        "bundle_onset_moves": len(song["bundle_onsets"]),
    }


def check_c(original: str, snapped: str, extends: list[dict], objs: list[dict]) -> dict:
    """Everything outside the events is identical; list the events that differ beyond the
    extended lines."""
    head_o, ev_o = _events(original)
    head_s, ev_s = _events(snapped)
    shown = [o["line_id"] for o in objs if o["words"]]
    extended = {e["line_id"] for e in extends}
    differing = [shown[i] for i, (a, b) in enumerate(zip(ev_o, ev_s)) if a != b]
    others = [n for n in differing if n not in extended]
    return {
        "head_identical": head_o == head_s,
        "event_count_identical": len(ev_o) == len(ev_s),
        "differing_events": len(differing),
        "extended_lines": len(extended),
        "other_differing_lines": others,
        "passes": head_o == head_s and len(ev_o) == len(ev_s) and not others,
    }


def extend_rows(song: dict, snapped: list[dict]) -> list[dict]:
    """Each extension with the line's text and the word's old and new end."""
    rows = []
    by_id = {o["line_id"]: o for o in song["objs"]}
    new_by_id = {o["line_id"]: o for o in snapped}
    for e in song["end_stats"]["extends"]:
        word = by_id[e["line_id"]]["words"][e["word_idx"]]
        new_end = new_by_id[e["line_id"]]["words"][e["word_idx"]]["end"]
        rows.append(
            {
                "line_id": e["line_id"],
                "text": by_id[e["line_id"]]["text"],
                "last_char": word["word"],
                "start": round(word["start"], 3),
                "old_end": round(word["end"], 3),
                "new_end": round(new_end, 3),
                "extend_s": e["extend_s"],
                "to_bound": e["to_bound"],
            }
        )
    return rows


def pick_whole(songs: list[dict]) -> list[dict]:
    """Per language the songs with the most extended lines; #4 forced into Mandarin."""
    chosen = []
    for language in ("zh", "yue"):
        pool = sorted(
            (s for s in songs if s["language"] == language),
            key=lambda s: (s["no"] != FORCED_WHOLE, -len(s["extends"])),
        )
        chosen.extend(pool[:WHOLE_PER_LANGUAGE])
    return chosen


def pick_spots(songs: list[dict], whole: set[int]) -> list[dict]:
    """Twenty rows from the songs not played whole, at most three per song."""
    pool = [
        {**row, "no": s["no"], "id": s["id"]}
        for s in songs
        if s["no"] not in whole
        for row in s["extends"]
    ]
    per_song: dict[int, int] = {}
    picked: list[dict] = []

    def take(rows: list[dict], count: int, kind: str) -> None:
        taken = 0
        for row in rows:
            if taken == count:
                return
            if per_song.get(row["no"], 0) >= SPOTS_PER_SONG or any(row is p for p in picked):
                continue
            per_song[row["no"]] = per_song.get(row["no"], 0) + 1
            picked.append({**row, "kind": kind})
            taken += 1

    free = [r for r in pool if not r["to_bound"]]
    take(sorted(free, key=lambda r: -r["extend_s"]), SPOTS_LARGEST, "largest, not to the bound")
    take(
        sorted((r for r in pool if r["to_bound"]), key=lambda r: -r["extend_s"]),
        SPOTS_TO_BOUND,
        "largest, to the bound",
    )
    median = statistics.median(r["extend_s"] for r in pool)
    take(sorted(pool, key=lambda r: abs(r["extend_s"] - median)), SPOTS_MEDIAN, "at the median")
    return picked


def _stamp(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:05.2f} ({seconds:.2f} s)"


def _play(
    root: PurePath, library: Path, song: dict, ass: Path, span: tuple[float, float] | None
) -> str:
    """The command that plays the song with ``ass``: mpv for a Windows root, VLC for a Linux one
    (``span`` is the start and end in seconds)."""
    video, sub = root / song["video"].name, root / ass.relative_to(library)
    if isinstance(root, PureWindowsPath):
        times = f" --start={span[0]:.2f} --end={span[1]:.2f}" if span else ""
        return f'mpv "{video}" --sub-file="{sub}"{times}'
    times = f" --start-time={span[0]:.2f} --stop-time={span[1]:.2f}" if span else ""
    return f'vlc --play-and-exit --sub-file="{sub}"{times} "{video}"'


def write_listen(out: Path, library: Path, win_root: PurePath, songs: list[dict]) -> None:
    by_no = {s["no"]: s for s in songs}
    whole = pick_whole(songs)
    spots = pick_spots(songs, {s["no"] for s in whole})
    lines = [
        "End snap on Chinese lines: listening procedure (Phase 6, GATE H)",
        "",
        "Plain mpv or VLC draws the .ass file's own style, not the app's Lato override; the",
        "timing is what is judged. Watch the last character of each line: does the fill end when the",
        "voice lets go? 'original' is the Phase 5 timing you heard; 'snapped' has the end snap.",
        "",
        "Part A. Four whole songs, played with the snap on. Answer each: better / same / worse",
        "than Phase 5, with times for anything you hear.",
        "",
    ]
    for n, s in enumerate(whole, 1):
        lines += [
            f"A{n}. #{s['no']} ({s['id']}, {'Mandarin' if s['language'] == 'zh' else 'Cantonese'}"
            f"), {len(s['extends'])} extended line ends",
            "   snapped: " + _play(win_root, library, s, s["dir"] / "snapped.ass", None),
            "   answer:  better / same / worse",
            "   note:",
            "",
        ]
    lines += [
        f"Part B. {len(spots)} spots from the eleven songs not played whole. Run original, then",
        "snapped. Answer each: snapped better / original better / same / both wrong.",
        "",
    ]
    for n, row in enumerate(spots, 1):
        s = by_no[row["no"]]
        span = (max(row["start"] - BEFORE_S, 0), row["new_end"] + AFTER_S)
        lines += [
            f"B{n}. #{row['no']} line {row['line_id']}: {row['text']}",
            f"   last character {row['last_char']}, starts {_stamp(row['start'])}, "
            f"old end {_stamp(row['old_end'])}, new end {_stamp(row['new_end'])}, "
            f"extends {row['extend_s']:.2f} s, to the bound: {row['to_bound']} ({row['kind']})",
            "   original: " + _play(win_root, library, s, s["dir"] / "original.ass", span),
            "   snapped:  " + _play(win_root, library, s, s["dir"] / "snapped.ass", span),
            "   answer:   snapped better / original better / same / both wrong",
            "   note:",
            "",
        ]
    (out / "LISTEN.txt").write_text("\n".join(lines), encoding="utf-8")
    print(
        "Part A:",
        [(s["no"], len(s["extends"])) for s in whole],
        "Part B per song:",
        sorted({(r["no"], sum(1 for q in spots if q["no"] == r["no"])) for r in spots}),
    )


def _summary_row(s: dict) -> str:
    st, ext = s["end_stats"], [e["extend_s"] for e in s["extends"]]
    extension = f"{min(ext):.2f} / {statistics.median(ext):.2f} / {max(ext):.2f}" if ext else "none"
    c = s["checks"]
    return (
        f"#{s['no']:<2} {s['id']}  lines {st['n_lines']:>3}  fired {st['n_fired']:>3}  "
        f"extended {st['n_extended']:>3}  to bound {sum(e['to_bound'] for e in s['extends']):>3}  "
        f"low ref {st['n_low_ref']:>2}  extension min/median/max {extension}  "
        f"A {'pass' if c['A'] else 'FAIL'} ({c['onset_moves']} vs {c['bundle_onset_moves']})  "
        f"B {'pass' if c['B'] else 'FAIL'} (strict {'pass' if c['B_strict'] else 'no'}, "
        f"{c['B_window_diffs']} windows +-1 cs)  C {'pass' if c['C']['passes'] else 'FAIL'}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--phase5", type=Path, required=True, help="the Phase 5 after/ folder")
    parser.add_argument("--out", type=Path, required=True, help="inside the library")
    parser.add_argument(
        "--windows-root",
        help=r"play with mpv at this Windows path of the library (D:\shared\...); "
        "omitted, the commands are VLC on this machine's paths",
    )
    args = parser.parse_args()
    library, out = args.library.resolve(), args.out.resolve()
    phase5 = args.phase5 if args.phase5.is_absolute() else library / args.phase5
    win_root = PureWindowsPath(args.windows_root) if args.windows_root else library
    cfg = PipelineConfig()

    songs = []
    for no, song_id in SONGS.items():
        song = rebuild(library, phase5, no, song_id)
        original = generate_ass(song["objs"], cfg)
        song["checks"] = check_a_b(song, original)
        if not (song["checks"]["A"] and song["checks"]["B"]):
            sys.exit(f"#{no} {song_id}: check failed {song['checks']}; no listening file is valid")
        snapped_objs, song["end_stats"] = snap_line_ends(song["objs"], song["stem"], song["env"])
        snapped = generate_ass(snapped_objs, cfg)
        song["extends"] = extend_rows(song, snapped_objs)
        song["checks"]["C"] = check_c(original, snapped, song["extends"], snapped_objs)
        song["dir"] = out / song_id
        song["dir"].mkdir(parents=True, exist_ok=True)
        (song["dir"] / "original.ass").write_bytes(
            original.replace("\n", song["eol"]).encode("utf-8")
        )
        (song["dir"] / "snapped.ass").write_bytes(
            snapped.replace("\n", song["eol"]).encode("utf-8")
        )
        (song["dir"] / "extends.json").write_text(
            json.dumps(
                {"stats": {k: v for k, v in song["end_stats"].items() if k != "extends"},
                 "extends": song["extends"]},
                ensure_ascii=False,
                indent=1,
            ),
            encoding="utf-8",
        )  # fmt: skip
        song.pop("env")
        songs.append(song)

    summary = [_summary_row(s) for s in songs]
    for s in songs:
        if s["checks"]["C"]["other_differing_lines"]:
            summary.append(
                f"#{s['no']} events that differ and were not extended: "
                f"{s['checks']['C']['other_differing_lines']}"
            )
    (out / "summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary))
    write_listen(out, library, win_root, songs)


if __name__ == "__main__":
    main()
