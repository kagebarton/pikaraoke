"""Phase 2 (corpus): H and Hal at full precision on the twelve non-pilot songs, then the language
guess on the same twelve.

Alignment: H on the Mandarin songs (#3-8), Hal on the Cantonese ones (#10, #12-16), fp32 as GATE
Z1b picked, each aligning the song's sheet in <PROBE_ROOT>/sheets/ (guessed since ruling 10, see
sheets/GUESSED.txt). Saves <PROBE_ROOT>/phase2/<video_id>/<arm>.{json,ass}, as Phase 1 did.

Language guess: phase1b_lang's per-window whisper detection, stock and aggregate guesses and
colloquial-Cantonese count on the same songs. Saves phase2/lang/<video_id>.json, lang_songs.txt
and lang_windows.txt. The pilot songs and the English controls are not re-run; their records are
in phase1b/.

Raw output only; phase2_review.py builds Ken's review sheet from it. Run with the app closed, as
Phase 1 and 1b-ii ran (one GPU job at a time).

Run (PowerShell, from the repo root; PYTHONUTF8 keeps Chinese text out of cp1252 trouble):
  $env:PYTHONUTF8 = "1"
  uv run --with transformers --with huggingface_hub --with opencc-python-reimplemented `
    python scripts/zh_probe/phase2_run.py [--songs 3,4,10] [--steps align,lang]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parent))

from corpus import PROBE_ROOT, REST  # noqa: E402
from phase1_run import device_name, run_arms  # noqa: E402
from phase1b_lang import run_lang  # noqa: E402

OUT_DIR = PROBE_ROOT / "phase2"
ARMS = ("H", "Hal")  # Mandarin, Cantonese (ruling 7 and the GATE Z1 read)
STEPS = ("align", "lang")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--songs", default=",".join(str(s.num) for s in REST))
    parser.add_argument("--steps", default=",".join(STEPS))
    args = parser.parse_args()
    songs = [s for s in REST if str(s.num) in args.songs.split(",")]
    steps = args.steps.split(",")
    if not songs or not set(steps) <= set(STEPS):
        sys.exit(f"--songs must name some of {[s.num for s in REST]}; --steps some of {STEPS}")
    device = device_name()
    print(f"device {device}, torch {torch.__version__}", flush=True)

    failures = []
    if "align" in steps:
        failures = run_arms(songs, list(ARMS), OUT_DIR, device)
    if "lang" in steps:
        run_lang([(s.video_id, s.lang, f"#{s.num} {s.title}") for s in songs], OUT_DIR, device)
    if failures:
        sys.exit(f"failed: {', '.join(failures)}")


if __name__ == "__main__":
    main()
