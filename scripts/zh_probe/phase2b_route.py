"""Phase 2b (routing): does a Chinese song's sheet fit the singing better under its own language's model?

For each of the sixteen songs, H (Mandarin) and Hal (Cantonese), both fp32, emit over the whole
vocal stem with the arms' own windowed emission. Per model:

- fit (gated): greedy CTC decode of the emission, Han characters only, against the sheet's Han
  characters, both Simplified as in phase0b_score; fit = F1 of the longest-common-subsequence
  recall and precision.
- confidence (recorded, not gated): the sheet forced-aligned against the same emission; the mean
  over aligned Han characters of the character's mean frame probability, and the count of Han
  characters with no token in the model's vocabulary.

The routed model is the one with the higher fit. Saves <PROBE_ROOT>/phase2b/<video_id>.json per
song and route.txt (one row per song, built from the JSONs so a rerun of some songs still gives
the full table). Raw numbers only; GATE ZR is read from route.txt.

Run (PowerShell, from the repo root; PYTHONUTF8 keeps Chinese text out of cp1252 trouble):
  $env:PYTHONUTF8 = "1"
  uv run --with transformers --with huggingface_hub --with opencc-python-reimplemented `
    python scripts/zh_probe/phase2b_route.py [--songs 3,4,10]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).parent))

from arms import (  # noqa: E402
    HfArm,
    chunked_emission,
    ctc_unit_spans,
    free_memory,
    make_arm,
)
from corpus import HAN_RE, PILOT, PROBE_ROOT, REST, Song  # noqa: E402
from phase0b_score import lcs_pairs, simplified  # noqa: E402
from phase1_run import device_name, load_stem, measure  # noqa: E402
from sheet import Sheet, load_sheet  # noqa: E402

OUT_DIR = PROBE_ROOT / "phase2b"
MODELS = ("H", "Hal")
OWN_MODEL = {"zh": "H", "yue": "Hal"}
SONGS = sorted(PILOT + REST, key=lambda s: s.num)


def greedy_han(emission: torch.Tensor, arm: HfArm) -> str:
    """The most likely token per frame, repeats collapsed, blanks dropped, Han characters kept."""
    token_of = {i: t for t, i in arm.vocab.items()}
    best = emission.argmax(dim=-1).tolist()
    kept = [i for k, i in enumerate(best) if i != arm.blank and (k == 0 or i != best[k - 1])]
    return "".join(HAN_RE.findall("".join(token_of[i] for i in kept)))


def fit_scores(heard: str, sheet_han: str) -> dict:
    common = len(lcs_pairs(simplified(heard), simplified(sheet_han)))
    recall = common / len(sheet_han) if sheet_han else 0.0
    precision = common / len(heard) if heard else 0.0
    f1 = 2 * recall * precision / (recall + precision) if common else 0.0
    return {
        "lcs": common,
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "fit": round(f1, 4),
    }


def alignment_confidence(emission: torch.Tensor, arm: HfArm, sheet: Sheet, lang: str) -> dict:
    spans = ctc_unit_spans(emission, arm.unit_tokens(sheet, lang), arm.blank)
    han = [(u, s) for u, s in zip(sheet.units, spans) if u.kind == "han"]
    scores = [s[2] for _, s in han if s is not None]
    return {
        "confidence": round(sum(scores) / len(scores), 4) if scores else None,
        "aligned_chars": len(scores),
        "no_token_chars": sum(1 for _, s in han if s is None),
    }


def route_song(song: Song, arms: dict[str, HfArm], device: str) -> dict:
    sheet = load_sheet(song.video_id)
    audio = load_stem(song.video_id)
    sheet_han = "".join(u.text for u in sheet.units if u.kind == "han")
    n_latin = sum(len(u.text) for u in sheet.units if u.kind == "latin")
    record = {
        "num": song.num,
        "video_id": song.video_id,
        "title": song.title,
        "label": song.lang,
        "sheet": {
            "han_chars": len(sheet_han),
            "latin_letters": n_latin,
            "han_share": round(len(sheet_han) / (len(sheet_han) + n_latin), 4),
        },
        "models": {},
    }
    for name, arm in arms.items():
        emission, stats = measure(lambda: chunked_emission(arm.emit, audio, arm.frame_s))
        heard = greedy_han(emission, arm)
        record["models"][name] = {
            "model": arm.model_id,
            "device": device,
            "emission_wall_s": stats["wall_s"],
            "frames": len(emission),
            "heard": heard,
            "heard_chars": len(heard),
            "sheet_chars": len(sheet_han),
            **fit_scores(heard, sheet_han),
            **alignment_confidence(emission, arm, sheet, song.lang),
        }
    return record


def route_row(record: dict) -> str:
    h, hal = record["models"]["H"], record["models"]["Hal"]
    routed = "H" if h["fit"] > hal["fit"] else "Hal"
    conf_pick = "H" if (h["confidence"] or 0) > (hal["confidence"] or 0) else "Hal"
    cells = [
        f"#{record['num']}", record["video_id"], record["label"], OWN_MODEL[record["label"]],
        f"{record['sheet']['han_chars']}", f"{record['sheet']['han_share']:.3f}",
        f"{h['fit']:.3f}", f"{h['recall']:.3f}", f"{h['precision']:.3f}", f"{h['heard_chars']}",
        f"{hal['fit']:.3f}", f"{hal['recall']:.3f}", f"{hal['precision']:.3f}",
        f"{hal['heard_chars']}",
        f"{h['fit'] - hal['fit']:+.3f}", routed,
        f"{h['confidence']:.3f}", f"{hal['confidence']:.3f}", conf_pick,
        f"{h['no_token_chars']}", f"{hal['no_token_chars']}",
        f"{h['emission_wall_s']:.0f}", f"{hal['emission_wall_s']:.0f}", h["device"],
    ]  # fmt: skip
    return "\t".join(cells)


ROUTE_HEADER = "\t".join(
    [
        "song", "video_id", "label", "own_model", "sheet_han", "han_share",
        "H_fit", "H_recall", "H_precision", "H_heard",
        "Hal_fit", "Hal_recall", "Hal_precision", "Hal_heard",
        "gap_H_minus_Hal", "routed",
        "H_conf", "Hal_conf", "conf_pick", "H_no_token", "Hal_no_token",
        "H_wall_s", "Hal_wall_s", "device",
    ]
)  # fmt: skip


def write_route_table(out_dir: Path) -> None:
    records = sorted(
        (json.loads(p.read_text(encoding="utf-8")) for p in out_dir.glob("*.json")),
        key=lambda r: r["num"],
    )
    rows = [ROUTE_HEADER] + [route_row(r) for r in records]
    (out_dir / "route.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--songs", default=",".join(str(s.num) for s in SONGS))
    args = parser.parse_args()
    songs = [s for s in SONGS if str(s.num) in args.songs.split(",")]
    if not songs:
        sys.exit(f"--songs must name some of {[s.num for s in SONGS]}")
    device = device_name()
    print(f"device {device}, torch {torch.__version__}", flush=True)

    arms = {name: make_arm(name) for name in MODELS}
    for name, arm in arms.items():
        _, load_stats = measure(arm.load)
        print(f"{name} loaded {arm.model_id}: {load_stats}", flush=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for song in songs:
        record = route_song(song, arms, device)
        (OUT_DIR / f"{song.video_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"#{song.num}: {route_row(record)}", flush=True)
        free_memory()
    write_route_table(OUT_DIR)


if __name__ == "__main__":
    main()
