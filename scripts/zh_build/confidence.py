"""Phase 7.3 (GATE C): the CTC confidence of every unit, on the Genius text and the probe's sheet.

For each of the sixteen probe songs, the stage's steps before the writer (``fill_untimed``,
``line_objects``, ``snap_line_onsets`` on one envelope decode, ``long_sweeps``) are run twice
with one worker per language: on the library bundle's Genius lines (what Ken heard in Phase 5)
and on ``zh_probe/sheets/<id>.txt`` (lyrics known to match). Each unit's score and each line's
mean, minimum and 10th percentile are saved, so a cutoff can be read off both sides. The end
snap is left out: it changes neither scores nor sweeps. Raw rows, no verdicts.

    python scripts/zh_build/confidence.py --library D:\\shared\\pikaraoke-songs --out DIR \\
        [--song-id 8NJVNkzhJM4 ...]
"""

import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pikaraoke.lib import chinese_models, chinese_timing  # noqa: E402
from pikaraoke.lib.onset_snap import decode_env_db, snap_line_onsets  # noqa: E402
from pikaraoke.pipeline.workers.ctc_align_worker import CtcAlignWorker  # noqa: E402

# The Phase 5 per-song table: number, video id, language, Genius page.
SONGS = [
    (1, "DYptgVvkVLQ", "zh", 6347511), (2, "RPWDeLqsN0g", "zh", 425304),
    (3, "OR-0wptI_u0", "zh", 2445894), (4, "ocDo3ySyHSI", "zh", 101238),
    (5, "IgvDMB5fR-8", "zh", 684979), (6, "m4nu_F_9dWU", "zh", 12381819),
    (7, "JM9rx_hN1Ko", "zh", 6923121), (8, "RIq7Tz9nYD8", "zh", 6989722),
    (9, "8NJVNkzhJM4", "yue", 5401147), (10, "7qeShSmmsNg", "yue", 6990681),
    (11, "qu_FSptjRic", "yue", 4642002), (12, "UmTB6E5mU5w", "yue", 9542464),
    (13, "CvKvXNiXQZc", "yue", 13611803), (14, "tDw_ULjZWA8", "yue", 11781900),
    (15, "U_EgeFUTbW4", "yue", 3267037), (16, "cPKfUWDmNbo", "yue", 13961721),
]  # fmt: skip

TEXT_KINDS = ("genius", "probe")
TSV_HEAD = (
    "song\tid\tlanguage\ttext\tline\tunits\ttimed\tmean\tmin\tp10\tsweep\tstart\tend\tline_text"
)


def genius_lines(library: Path, no: int, song_id: str, genius_id: int) -> list[str]:
    """The library bundle's lyric lines, after checking they are the Genius pick Ken heard."""
    matches = sorted((library / "alignment_debug").glob(f"*---{song_id}.json"))
    if len(matches) != 1:
        sys.exit(f"#{no} {song_id}: expected one bundle, found {len(matches)}")
    lyrics = json.loads(matches[0].read_text("utf-8"))["lyrics"]
    found = (lyrics.get("genius") or {}).get("id")
    if lyrics.get("origin") != "genius" or found != genius_id:
        sys.exit(
            f"#{no} {song_id}: lyrics are origin {lyrics.get('origin')!r}, Genius {found}, "
            f"not Genius {genius_id}"
        )
    return lyrics["lines"]


def probe_lines(library: Path, song_id: str) -> list[str]:
    text = (library / "zh_probe" / "sheets" / f"{song_id}.txt").read_text("utf-8")
    return [line for line in text.splitlines() if line.strip()]


def _stats(scores: list[float]) -> tuple[float, float, float] | None:
    """(mean, min, 10th percentile) of the scores, None for no score."""
    if not scores:
        return None
    return float(np.mean(scores)), min(scores), float(np.percentile(scores, 10))


def measure(worker: CtcAlignWorker, stem: Path, env, lines: list[str]) -> dict:
    """One alignment of ``lines`` with the stage's steps before the writer."""
    sheet = chinese_timing.parse_lines(lines)
    units = sheet.texts()
    spans = worker.align(stem, units)
    timings = chinese_timing.fill_untimed([None if s is None else s[:2] for s in spans])
    objs, _ = snap_line_onsets(chinese_timing.line_objects(sheet, timings), stem, env)
    sweep_lines = {sweep.line for sweep in chinese_timing.long_sweeps(objs)}

    unit_rows, line_rows, first = [], [], 0
    for n, line_units in enumerate(sheet.units):
        scores = []
        for i, unit in enumerate(line_units):
            span = spans[first + i]
            unit_rows.append(
                {
                    "line": n,
                    "text": unit.text,
                    "start": None if span is None else round(span[0], 3),
                    "end": None if span is None else round(span[1], 3),
                    "score": None if span is None else round(span[2], 4),
                }
            )
            if span is not None:
                scores.append(span[2])
        first += len(line_units)
        stats = _stats(scores)
        line_rows.append(
            {
                "line": n,
                "text": sheet.lines[n],
                "units": len(line_units),
                "timed": len(scores),
                "mean": None if stats is None else round(stats[0], 4),
                "min": None if stats is None else round(stats[1], 4),
                "p10": None if stats is None else round(stats[2], 4),
                "start": objs[n]["start"],
                "end": objs[n]["end"],
                "sweep": n in sweep_lines,
            }
        )
    return {
        "units": unit_rows,
        "lines": line_rows,
        "untimed": sum(s is None for s in spans),
        "scores": [s[2] for s in spans if s is not None],
        "sweep_lines": len(sweep_lines),
    }


def _tsv_row(song: tuple, kind: str, row: dict) -> str:
    no, song_id, language, _ = song
    num = lambda v: "" if v is None else f"{v:.4f}"  # noqa: E731
    start, end = row["start"], row["end"]
    return "\t".join(
        [
            str(no), song_id, language, kind, str(row["line"]), str(row["units"]),
            str(row["timed"]), num(row["mean"]), num(row["min"]), num(row["p10"]),
            "1" if row["sweep"] else "0", "" if start is None else f"{start:.2f}",
            "" if end is None else f"{end:.2f}", row["text"].replace("\t", " "),
        ]
    )  # fmt: skip


def _run_row(song: tuple, kind: str, run: dict) -> str:
    no, song_id, language, _ = song
    stats = _stats(run["scores"])
    mean, p10 = (stats[0], stats[2]) if stats else (float("nan"),) * 2
    median = statistics.median(run["scores"]) if run["scores"] else float("nan")
    return (
        f"#{no:<2} {song_id}  {language:<3} {kind:<6} units {len(run['units']):>4}  "
        f"untimed {run['untimed']:>3}  lines {len(run['lines']):>3}  "
        f"sweep lines {run['sweep_lines']:>2}  unit score mean {mean:.4f}  "
        f"median {median:.4f}  p10 {p10:.4f}"
    )


def _git(*args: str) -> str:
    root = Path(__file__).resolve().parents[2]
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def _environment(worker_dtype: str) -> list[str]:
    import torch
    import transformers

    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none (CPU)"
    return [
        f"GPU: {gpu}",
        f"torch: {torch.__version__}",
        f"transformers: {transformers.__version__}",
        f"dtype: {worker_dtype}",
        f"branch: {_git('rev-parse', '--abbrev-ref', 'HEAD')}",
        f"HEAD: {_git('rev-parse', 'HEAD')}",
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--song-id", action="append", help="a song to run; repeat for several")
    args = parser.parse_args()

    chosen = [s for s in SONGS if not args.song_id or s[1] in args.song_id]
    unknown = set(args.song_id or ()) - {s[1] for s in SONGS}
    if unknown:
        sys.exit(f"not one of the sixteen: {sorted(unknown)}")
    texts = {
        song[1]: {
            "genius": genius_lines(args.library, song[0], song[1], song[3]),
            "probe": probe_lines(args.library, song[1]),
        }
        for song in chosen
    }
    args.out.mkdir(parents=True, exist_ok=True)
    tsv, runs_text = [TSV_HEAD], []
    import torch

    dtype = "float16" if torch.cuda.is_available() else "float32"

    for language in ("zh", "yue"):
        songs = [s for s in chosen if s[2] == language]
        if not songs:
            continue
        model = chinese_models.MODELS[language]
        worker = CtcAlignWorker(language, chinese_models.model_folder(language), model.frame_s)
        started = time.time()
        worker.start()
        print(f"{language}: model loaded in {time.time() - started:.1f} s", flush=True)
        try:
            for song in songs:
                no, song_id, _, _ = song
                stem = next(args.library.glob(f"vocal/*{song_id}---vocal.m4a"))
                env = decode_env_db(stem, "confidence")
                if env is None:
                    sys.exit(f"#{no} {song_id}: the envelope did not decode")
                for kind in TEXT_KINDS:
                    run = measure(worker, stem, env, texts[song_id][kind])
                    folder = args.out / song_id
                    folder.mkdir(exist_ok=True)
                    (folder / f"{kind}.json").write_text(
                        json.dumps(
                            {"units": run["units"], "lines": run["lines"]},
                            ensure_ascii=False,
                            indent=1,
                        ),
                        encoding="utf-8",
                    )
                    tsv.extend(_tsv_row(song, kind, row) for row in run["lines"])
                    runs_text.append(_run_row(song, kind, run))
                    print(runs_text[-1], flush=True)
        finally:
            worker.stop()

    (args.out / "lines.tsv").write_text("\n".join(tsv) + "\n", encoding="utf-8")
    (args.out / "runs.txt").write_text(
        "\n".join(runs_text + ["", *_environment(dtype)]) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
