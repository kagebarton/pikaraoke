#!/usr/bin/env python3
"""Summarise a refine-precision ablation (``probe_refine_ablation.py``), no GPU.

Each coarse arm X (``p0.2``, ``p0.4``) is set against the control ``p0.1`` (the
current production setting), per song, per lyric-source group and pooled:

1. Refine cost: refine seconds and the cut, the cut of align + refine (align is
   the control's, shared by every arm), and refine calls.
2. Movement: |X - p0.1| of final line starts, and of interior word starts (word 0
   excluded, it is the edge-snapped line start; lines where both arms timed the
   same word count). ``> X`` counts lines or words that moved by more than the
   arm's own precision step ("beyond step").
3. Correction kept: refine's move is ``p0.1 - off``. Over interior words it moved
   by more than 0.25 s (lines where all three arms timed the same word count),
   the ratio ``(X - off) / (p0.1 - off)``: 1 means X made the same correction. The
   median ratio, the share in 0.75..1.25, and the share still at ``off``
   (|ratio| < 0.05, refine's move not made at all). The same over line starts
   (word 0) is printed as ``starts`` for reference.
4. Fidelity: the control's final line starts against the song's bundle.

A closing block lists the step-5 rule's inputs per arm. Prints numbers only,
never lyric text. Run from the repo root::

    python scripts/probe_refine_precision_report.py [results_dir]
"""

import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from probe_refine_ablation_report import _med, _paired_words, _q  # noqa: E402

DEFAULT_DIR = Path(__file__).resolve().parent / "refine_ablation_results" / "precision"
CONTROL, OFF = "p0.1", "off"
MOVED = 0.25  # a word counts as corrected by refine when p0.1 and off differ by more than this
GROUPS = ["srt", "lrclib_srt", "lrclib_auto_srt", "movie_srt", "joint"]


def group_of(d: dict) -> str:
    return d["group"] if d["method"] == "cue_align" else "joint"


def collect(d: dict, x: str) -> dict:
    """Raw numbers for one song and one coarse arm: sums and per-item lists, so any set
    of songs merges by adding and concatenating."""
    arms = d["arms"]
    ctl, off, arm = (arms[a]["final"] for a in (CONTROL, OFF, x))
    assert len(ctl) == len(off) == len(arm), f"{d['song']}: arms have different line counts"
    ratios, start_ratios = [], []
    for lid, i, c, o in _paired_words(ctl, off):
        gap = c[0] - o[0]
        if abs(gap) > MOVED and len(arm[lid]["words"]) == len(ctl[lid]["words"]):
            (ratios if i > 0 else start_ratios).append((arm[lid]["words"][i][0] - o[0]) / gap)
    return {
        "refine0": arms[CONTROL]["refine_s"],
        "align0": arms[CONTROL]["align_s"],
        "refine_x": arms[x]["refine_s"],
        "calls0": arms[CONTROL]["n_refine"],
        "calls_x": arms[x]["n_refine"],
        "line_d": [
            abs(a["start"] - c["start"])
            for a, c in zip(arm, ctl)
            if a["start"] is not None and c["start"] is not None
        ],
        "word_d": [abs(p[0] - q[0]) for _, i, p, q in _paired_words(arm, ctl) if i > 0],
        "ratios": ratios,
        "start_ratios": start_ratios,
    }


def merge(parts: list[dict]) -> dict:
    return {
        k: [v for p in parts for v in p[k]]
        if isinstance(parts[0][k], list)
        else sum(p[k] for p in parts)
        for k in parts[0]
    }


def share(xs: list[float], keep) -> float:
    return 100 * sum(1 for v in xs if keep(v)) / len(xs) if xs else float("nan")


def cost_row(c: dict) -> str:
    cut = 100 * (1 - c["refine_x"] / c["refine0"])
    cut_all = 100 * (c["refine0"] - c["refine_x"]) / (c["align0"] + c["refine0"])
    return (
        f"refine {c['refine0']:7.1f}s -> {c['refine_x']:7.1f}s cut {cut:4.1f}% | "
        f"align+refine cut {cut_all:4.1f}% | refine calls {c['calls0']:3} -> {c['calls_x']:3}"
    )


def move_row(c: dict, step: float) -> str:
    ld, wd = c["line_d"], c["word_d"]
    return (
        f"line |d| med {_med(ld):.3f} p90 {_q(ld, .9):.3f} >{step}: {sum(v > step for v in ld):3} "
        f"| word |d| med {_med(wd):.3f} p90 {_q(wd, .9):.3f} "
        f">{step}: {share(wd, lambda v: v > step):4.1f}% (n {len(wd)})"
    )


def corr_row(c: dict) -> str:
    def part(rs: list[float]) -> str:
        return (
            f"n {len(rs):4} med {_med(rs):5.2f} in 0.75-1.25: "
            f"{share(rs, lambda r: 0.75 <= r <= 1.25):3.0f}% at off (|r|<0.05): "
            f"{share(rs, lambda r: abs(r) < 0.05):3.0f}%"
        )

    return f"words {part(c['ratios'])} | starts {part(c['start_ratios'])}"


def fidelity_row(d: dict) -> str:
    diffs = [
        abs(a["start"] - b["start"])
        for a, b in zip(d["arms"][CONTROL]["final"], d["bundle_timings"])
        if a["start"] is not None and b["start"] is not None
    ]
    return f"max {max(diffs, default=0):5.2f}s, lines > 0.15 s: {sum(v > 0.15 for v in diffs)}"


def table(title: str, songs: list[dict], arms: list[str], row) -> None:
    print(f"\n== {title}")
    for x in arms:
        step = float(x[1:])
        print(f"-- {x}")
        by_song = [(d, collect(d, x)) for d in songs]
        for d, c in by_song:
            print(f"{group_of(d)[:15]:15} {d['song'][:32]:32} {row(c, step)}")
        for g in GROUPS:
            members = [c for d, c in by_song if group_of(d) == g]
            if members:
                print(f"GROUP {g:{15 + 33 - 6}} {row(merge(members), step)}")
        print(f"{'POOLED':{15 + 33}} {row(merge([c for _, c in by_song]), step)}")


def rule_inputs(songs: list[dict], arms: list[str]) -> None:
    print("\n== Step-5 rule inputs (words = interior words)")
    for x in arms:
        step = float(x[1:])
        by_song = [(d, collect(d, x)) for d in songs]
        pooled = merge([c for _, c in by_song])
        groups = {
            g: _med(merge([c for d, c in by_song if group_of(d) == g])["ratios"])
            for g in GROUPS
            if any(group_of(d) == g for d, _ in by_song)
        }
        low = min(groups, key=groups.get)
        print(
            f"{x}: refine cut {100 * (1 - pooled['refine_x'] / pooled['refine0']):.1f}% | "
            f"pooled correction kept (median) {_med(pooled['ratios']):.2f} | "
            f"words beyond {step}: {share(pooled['word_d'], lambda v: v > step):.1f}% | "
            f"lowest group correction kept {groups[low]:.2f} ({low})"
        )
        print("   group correction kept: " + ", ".join(f"{g} {v:.2f}" for g, v in groups.items()))


def main() -> None:
    results = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
    songs = [json.loads(Path(f).read_text()) for f in sorted(glob.glob(str(results / "*.json")))]
    songs.sort(key=lambda d: (GROUPS.index(group_of(d)), d["song"]))
    arms = [a for a in songs[0]["arms"] if a not in (CONTROL, OFF)]
    print(f"{len(songs)} songs; control {CONTROL}, coarse arms {', '.join(arms)}")

    print("\n== Fidelity: control final line starts vs bundle")
    for d in songs:
        print(f"{group_of(d)[:15]:15} {d['song'][:32]:32} {fidelity_row(d)}")
    table("1. Refine cost", songs, arms, lambda c, _step: cost_row(c))
    table("2. Movement vs p0.1 (final, post edge snap)", songs, arms, move_row)
    table("3. Correction kept", songs, arms, lambda c, _step: corr_row(c))
    rule_inputs(songs, arms)


if __name__ == "__main__":
    main()
