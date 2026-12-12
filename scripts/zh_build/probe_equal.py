"""Phase 3 check: the build's CTC worker against the probe's saved timing, unit by unit.

Runs ``CtcAlignWorker`` (CPU fp32 when ``CUDA_VISIBLE_DEVICES`` is empty, else the card at fp16)
on a probe song's vocal stem with the probe's confirmed sheet, and compares each unit's start
with the probe's ``<arm>.json`` after the same untimed fill. Raw rows, no verdicts: every unit
that differs by more than one frame is listed.

    CUDA_VISIBLE_DEVICES= python scripts/zh_build/probe_equal.py \\
        --library /home/ken/pikaraoke-songs --song-id DYptgVvkVLQ --arm H --out DIR
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pikaraoke.lib import chinese_models, chinese_timing  # noqa: E402
from pikaraoke.pipeline.workers.ctc_align_worker import CtcAlignWorker  # noqa: E402

ARMS = {"H": "zh", "Hal": "yue"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--song-id", required=True)
    parser.add_argument("--arm", choices=ARMS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    language = ARMS[args.arm]
    probe_dir = args.library / "zh_probe"
    probe = json.loads(
        (probe_dir / "phase1" / args.song_id / f"{args.arm}.json").read_text("utf-8")
    )
    sheet_text = (probe_dir / "sheets" / f"{args.song_id}.txt").read_text("utf-8")
    sheet = chinese_timing.parse_lines([line for line in sheet_text.splitlines() if line.strip()])
    stem = next(args.library.glob(f"vocal/*{args.song_id}---vocal.m4a"))
    texts = sheet.texts()
    if texts != [u["text"] for u in probe["units"]]:
        sys.exit("the sheet's units are not the probe's units")

    model = chinese_models.MODELS[language]
    worker = CtcAlignWorker(language, chinese_models.model_folder(language), model.frame_s)
    started = time.time()
    worker.start()
    loaded = time.time() - started
    try:
        started = time.time()
        spans = worker.align(stem, texts)
        aligned = time.time() - started
    finally:
        worker.stop()

    timings = chinese_timing.fill_untimed([None if s is None else s[:2] for s in spans])
    rows = []
    for i, (unit, ours, theirs) in enumerate(zip(texts, timings, probe["units"])):
        diff = ours[0] - theirs["start"]
        if abs(diff) > model.frame_s * 0.5 + 0.0006:
            rows.append(
                {"unit": i, "text": unit, "line": theirs["line"], "build_start": round(ours[0], 3),
                 "probe_start": theirs["start"], "diff_s": round(diff, 3), "note": theirs.get("note")}
            )  # fmt: skip
    summary = {
        "song_id": args.song_id,
        "arm": args.arm,
        "units": len(texts),
        "untimed_by_the_model": sum(s is None for s in spans),
        "probe_notes": sum(1 for u in probe["units"] if u.get("note")),
        "differing_units": len(rows),
        "load_s": round(loaded, 1),
        "align_s": round(aligned, 1),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"probe_equal_{args.song_id}_{args.arm}.json").write_text(
        json.dumps({"summary": summary, "differing": rows}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(json.dumps(summary))
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()
