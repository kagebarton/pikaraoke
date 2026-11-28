"""Refine-precision ablation over the real cue and joint routes.

Drives LyricAlignStage's own _run_cue_align / _run_joint with an in-process
worker stand-in that mirrors whisper_worker._do_align_refine: align, refine at
the arm's ``precision``, post-process once, extract words. Arms: one per
``--precisions`` value (named ``p0.1`` etc.; the first is the control and pays
the align cost) and ``off`` (the raw align result, post-processed the same way),
run in that order. Each raw align result is cached by (slice audio md5, text),
so the arms differ only by refine; a slice only one arm needs is aligned fresh.
Transcribe words come from each song's bundle (the cue route's gate stub).
Writes nothing to the library: slices, decoded stems and results go under the
scratch dir.

Post-steps mirror LyricAlignStage.run: evidence veto (joint) then edge snap.
LRCLIB fill is skipped (it splices fill lines after the snap). Songs whose
bundle records an adopted de-reverb stem use the cached dry stem.

GPU: loads large-v3-turbo in-process, so stop the app first. Run from the
repo root (results already present are skipped, so a rerun resumes)::

    python scripts/probe_refine_ablation.py [--precisions 0.1,0.2,0.4] [--ass-dir DIR] \\
        <out_dir> "<song stem>" ...

Then summarise with ``scripts/probe_refine_precision_report.py <out_dir>``.
``--ass-dir`` also writes each arm's rendered ``<stem>.<arm>.ass`` for
``scripts/refine_ab_listen.py``; those carry lyric text, so keep DIR out of the
repo and the library. Record: ``plans/refine-ablation.md``.
"""

import argparse
import copy
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import stable_whisper  # noqa: E402

from pikaraoke.lib.backing_vocals import show_parens  # noqa: E402
from pikaraoke.lib.cue_align import SOURCE_REALIGN  # noqa: E402
from pikaraoke.lib.evidence_veto import veto_uncorroborated_lines  # noqa: E402
from pikaraoke.lib.get_platform import get_temp_directory  # noqa: E402
from pikaraoke.lib.joint_match import SOURCE_TRANSCRIBE  # noqa: E402
from pikaraoke.lib.onset_snap import decode_env_db, snap_line_edges  # noqa: E402
from pikaraoke.pipeline.config import PipelineConfig  # noqa: E402
from pikaraoke.pipeline.context import StageContext  # noqa: E402
from pikaraoke.pipeline.stages.lyric_align import LyricAlignStage, _Gate  # noqa: E402
from pikaraoke.pipeline.workers.whisper_worker import (  # noqa: E402
    _apply_post_process,
    _extract_words,
    _quiet_progress,
    _splat,
)

LIB = Path.home() / "pikaraoke-songs"
OFF = "off"


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ProbeWorker:
    """Stand-in for ``WhisperWorker.align_refine``, one arm at a time via ``precision``
    (None: refine off)."""

    def __init__(self, model, wcfg):
        self.model = model
        self.wcfg = wcfg
        self.precision: float | None = None
        self.cache: dict = {}
        self.calls: list[dict] = []

    def align_refine(self, vocal_path, lyrics_text, cancel_event=None, quiet=False):
        key = (md5(Path(vocal_path)), lyrics_text)
        rec: dict = {}
        with _quiet_progress(quiet):
            raw = self.cache.get(key)
            if raw is None:
                t = time.perf_counter()
                raw = self.model.align(str(vocal_path), lyrics_text, **_splat(self.wcfg.align))
                if raw is None:
                    raise RuntimeError("align returned None")
                rec["align_s"] = time.perf_counter() - t
                self.cache[key] = raw
            res = copy.deepcopy(raw)
            if self.precision is not None:
                t = time.perf_counter()
                res = self.model.refine(
                    str(vocal_path),
                    res,
                    **{**_splat(self.wcfg.refine), "precision": self.precision},
                )
                rec["refine_s"] = time.perf_counter() - t
        _apply_post_process(res, self.wcfg.align_post_process)
        self.calls.append(rec)
        return _extract_words(res, self.wcfg.align_post_process.min_word_probability)


def decode_wav(m4a: Path, wav: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(m4a),
            "-ac",
            "2",
            "-ar",
            "44100",
            "-sample_fmt",
            "s16",
            str(wav),
        ],
        check=True,
    )


def timings(lines):
    return [
        {
            "start": o.get("start"),
            "end": o.get("end"),
            "words": [(w["start"], w["end"]) for w in o.get("words") or []],
        }
        for o in lines
    ]


def run_route(stage, ctx, gate: _Gate, bundle: dict, cur: str):
    """One arm's route up to the edge snap: ``(line_objects, pre-snap timings, display
    lines, align lines)``, with the calls ``LyricAlignStage.run`` makes."""
    lyrics = bundle["lyrics"]
    if bundle["pipeline_decisions"]["method_used"] == "cue_align":
        src = lyrics["source_path"].replace("\\", "/").replace(bundle["song_stem"], cur)
        sheet = LIB / src
        lines, align_lines, spans = stage._load_lyrics(sheet)
        parens = stage._sheet_parens(sheet, lyrics["origin"])
        lo, _, _, env, _, (lines, align_lines) = stage._run_cue_align(
            ctx, gate, lines, align_lines, spans, parens
        )
    else:
        lines, align_lines = lyrics["lines"], lyrics["align_lines"]
        lo, _, _, _ = stage._run_joint(ctx, gate, "\n".join(align_lines), lines, align_lines)
        env = decode_env_db(gate.stem, "probe")
        if env is not None:
            lo, _ = veto_uncorroborated_lines(lo, env)
    pre_snap = timings(lo)
    lo, _ = snap_line_edges(
        lo,
        gate.stem,
        env=env,
        doubted_sources=frozenset({SOURCE_REALIGN}),
        heard_words=gate.words,
        heard_timed_sources=frozenset({SOURCE_TRANSCRIBE}),
    )
    return lo, pre_snap, lines, align_lines


def run_song(stage, worker, cur: str, arms: list[tuple[str, float | None]], tmp: Path, ass_dir):
    bundle = json.loads((LIB / "alignment_debug" / f"{cur}.json").read_text())
    js = bundle.get("joint_stats") or {}
    method = bundle["pipeline_decisions"]["method_used"]
    stem_m4a = LIB / "vocal" / f"{cur}---vocal.m4a"
    if js.get("dereverb", {}).get("adopted"):
        stem_m4a = LIB / "dereverb" / f"{cur}---dereverb.m4a"
    wav = tmp / "vocal.wav"
    decode_wav(stem_m4a, wav)
    gate = _Gate(wav, bundle.get("transcribe_words") or [], None)
    artifacts = {}
    asr = LIB / "subtitles" / f"{cur}.en.asr.json3"
    if method == "joint" and js.get("n_ytasr_words") and asr.exists():
        artifacts["ytasr"] = {"asr_file": f"subtitles/{cur}.en.asr.json3"}
    ctx = StageContext(
        song_path=LIB / f"{cur}.mp4", tmp_dir=tmp, config=stage._config, artifacts=artifacts
    )
    out = {
        "song": cur,
        "method": method,
        "group": bundle["lyrics"]["origin"],
        "duration": bundle["media_duration_s"],
        "bundle_timings": bundle["output_line_timings"],
        "arms": {},
    }
    for name, precision in arms:
        worker.precision = precision
        n0 = len(worker.calls)
        t = time.perf_counter()
        lo, pre_snap, lines, align_lines = run_route(stage, ctx, gate, bundle, cur)
        if ass_dir is not None:
            ass = stage._generate_ass(show_parens(lo, lines, align_lines))
            (ass_dir / f"{cur}.{name}.ass").write_text(ass, encoding="utf-8")
        calls = worker.calls[n0:]
        out["arms"][name] = arm = {
            "wall_s": time.perf_counter() - t,
            "align_s": sum(c.get("align_s", 0) for c in calls),
            "refine_s": sum(c.get("refine_s", 0) for c in calls),
            "n_calls": len(calls),
            "n_new_align": sum(1 for c in calls if "align_s" in c),
            "n_refine": sum(1 for c in calls if "refine_s" in c),
            "pre_snap": pre_snap,
            "final": timings(lo),
        }
        print(
            f"  {name}: calls={arm['n_calls']} refines={arm['n_refine']} "
            f"align={arm['align_s']:.1f}s refine={arm['refine_s']:.1f}s wall={arm['wall_s']:.1f}s",
            flush=True,
        )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("songs", nargs="+", metavar="song_stem")
    parser.add_argument(
        "--precisions",
        default="0.1,0.2,0.4",
        help="refine precisions to run, comma-separated; the first is the control",
    )
    parser.add_argument("--ass-dir", type=Path, default=None)
    args = parser.parse_args()
    out_dir, ass_dir = args.out_dir, args.ass_dir
    arms = [(f"p{p:g}", p) for p in (float(x) for x in args.precisions.split(","))]
    arms.append((OFF, None))
    out_dir.mkdir(parents=True, exist_ok=True)
    if ass_dir is not None:
        ass_dir.mkdir(parents=True, exist_ok=True)
    cfg = PipelineConfig()
    t = time.perf_counter()
    model = stable_whisper.load_model(cfg.whisper.load_model.model_path, device="cuda")
    print(f"model loaded {time.perf_counter() - t:.1f}s", flush=True)
    worker = ProbeWorker(model, cfg.whisper)
    stage = LyricAlignStage(worker, cfg, stem_worker=None)
    for cur in args.songs:
        res_path = out_dir / f"{hashlib.md5(cur.encode()).hexdigest()[:10]}.json"
        if res_path.exists():
            continue
        print(f"== {cur}", flush=True)
        tmp = Path(get_temp_directory()) / "refine_ablation"
        tmp.mkdir(parents=True, exist_ok=True)
        worker.cache.clear()
        try:
            res = run_song(stage, worker, cur, arms, tmp, ass_dir)
        except Exception as exc:  # probe: record and continue
            print(f"  FAILED: {exc!r}", flush=True)
            continue
        res_path.write_text(json.dumps(res))


if __name__ == "__main__":
    main()
