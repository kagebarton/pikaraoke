"""CTC inside cue align, a six-song first look (plans/ctc-cue-align.md, Phase 1).

Three arms per song differ only in the aligner: ``W`` is whisper as the stage runs it, ``P``
is CTC swapped in, ``C`` is ``P`` with low-scored lines sent to the rescue. Stem, sheet,
transcript, envelope, ``align_song``, edge snaps and ``.ass`` writer are shared.

    python scripts/ctc_cue/first_look.py whisper --library LIB --out OUT   # GPU
    python scripts/ctc_cue/first_look.py ctc     --library LIB --out OUT   # GPU
    python scripts/ctc_cue/first_look.py sheet   --library LIB --out OUT   # CPU

Close the app before a GPU step. The library is only read. ``sheet`` writes the blind
listening sheet (``OUT/first-look/LISTEN.md``, with ``KEY.txt`` beside it) and the raw tables
for the plan's log (``OUT/report.md``).
"""

import argparse
import difflib
import json
import logging
import random
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pikaraoke.lib.backing_vocals import show_parens  # noqa: E402
from pikaraoke.lib.cue_align import (  # noqa: E402
    DRIFT_GAP_S,
    PAUSE_SLACK_S,
    SOURCE_REALIGN,
    _line_score,
    _match_lines,
    align_song,
)
from pikaraoke.lib.get_platform import get_temp_directory  # noqa: E402
from pikaraoke.lib.heard_lines import confirms  # noqa: E402
from pikaraoke.lib.joint_match import SOURCE_TRANSCRIBE, _tokenise_lines  # noqa: E402
from pikaraoke.lib.library_regen import is_edited  # noqa: E402
from pikaraoke.lib.onset_snap import decode_env_db, snap_line_edges  # noqa: E402
from pikaraoke.lib.token_align import INSTANT_WORD_DUR_S, _normalize_token  # noqa: E402
from pikaraoke.pipeline.config import PipelineConfig  # noqa: E402
from pikaraoke.pipeline.context import StageContext  # noqa: E402
from pikaraoke.pipeline.stages.load_vocal import LoadVocalFromM4aStage  # noqa: E402
from pikaraoke.pipeline.stages.lyric_align import (  # noqa: E402
    LyricAlignStage,
    _wav_duration,
    generate_ass,
)
from pikaraoke.pipeline.workers.ctc_align_worker import (  # noqa: E402
    chunked_emission,
    decode_16k_mono,
    unit_spans,
)
from pikaraoke.pipeline.workers.stem_worker import StemWorker  # noqa: E402
from pikaraoke.pipeline.workers.whisper_worker import WhisperWorker  # noqa: E402

logger = logging.getLogger("first_look")

FRAME_S = 0.02
BLANK = 0
LETTERS = frozenset("abcdefghijklmnopqrstuvwxyz'")
# CTC marks a letter in one or a few frames, so "I" and "a" can come back under cue align's
# failure mark; a word is shown at least this long unless the next one starts sooner.
MIN_CTC_WORD_S = 0.1

ARMS = ("W", "P", "C")
CUTOFF_PERCENTILE = 10
SPOTS_PER_SONG = 6
# Arms closer than this on every word are one file on the sheet.
SAME_S = 0.05
# A line the arms time closer than this is not worth a spot.
DIFFER_S = 0.3
LEAD_S = 3.0
TAIL_S = 2.0


@dataclass(frozen=True)
class Spec:
    """One song of the first look: its bundle's file-name ending, and the sheet's cue starts
    that bound each fault Ken named, as ``(from_s, to_s)``."""

    ident: str
    named: tuple[tuple[float, float], ...] = ()


SONGS = {
    "mirrors": Spec("uuZE_IRwLNI"),
    "a-whole-new-world": Spec("rg_zwK_sSEY", ((106, 115), (123, 124), (176, 181))),
    "will-i": Spec("Rent (2005) - Will I"),
    "baby-one-more-time": Spec("C-u5WLJ9Yk4", ((28, 31), (38, 41), (141, 144))),
    "into-the-unknown": Spec("mzhv_dg_UBA", ((25, 31), (96, 104), (170, 185))),
    "king-of-anything": Spec("eR7-AUmiNcA", ((0, 7), (139, 146))),
}

# Line starts read at the logged faults (plans/open-issues/alignment-parked.md, "Late
# repeats"): song, the bundle's line id, then shown, cue and stem seconds.
FAULT_ROWS = (
    ("king-of-anything", 2, 6.80, 4.35, "4.40"),
    ("king-of-anything", 3, 8.17, 6.20, "6.42"),
    ("king-of-anything", 46, 144.02, 143.44, "143.55"),
    ("into-the-unknown", 1, 30.06, 25.25, "25.37"),
    ("into-the-unknown", 24, 107.55, 103.12, "masked"),
    ("into-the-unknown", 25, 108.23, 107.76, "107.76"),
    ("into-the-unknown", 49, 183.67, 184.70, "184.81"),
)
# The second "baby" of Baby One More Time: line id, shown and heard seconds.
REPEAT_ROWS = ((2, 30.14, 29.66), (4, 40.41, 39.98), (28, 143.73, 143.32))


@dataclass
class Song:
    """What every arm of one song is given."""

    key: str
    stem_name: str
    video: Path
    bundle: dict
    display: list[str]
    align: list[str]
    cue_spans: list[tuple[float, float]]
    parens: list
    keep_all_parens: bool


def load_song(library: Path, key: str, stage: LyricAlignStage) -> Song:
    """The song's sheet, cue spans and parens, loaded as ``LyricAlignStage`` loads them.

    The sheet and its origin are the bundle's; the file is found under the song's current
    name, since the library was renamed after the bundle was written.
    """
    found = sorted((library / "alignment_debug").glob(f"*{SONGS[key].ident}.json"))
    if len(found) != 1:
        sys.exit(f"{key}: expected one bundle, found {len(found)}")
    stem_name = found[0].stem
    bundle = json.loads(found[0].read_text("utf-8"))
    recorded = PureWindowsPath(bundle["lyrics"]["source_path"])
    suffix = next(
        s for s in (".lrclib-auto.srt", ".custom.srt", ".srt") if recorded.name.endswith(s)
    )
    sheet = library.joinpath(*recorded.parts[:-1]) / f"{stem_name}{suffix}"
    display, align, cue_spans = stage._load_lyrics(sheet)
    unknown = [text for text in display if text not in bundle["lyrics"]["lines"]]
    logger.info(
        "%s: sheet %s, %d lines, %d not in the bundle", key, sheet.name, len(display), len(unknown)
    )
    return Song(
        key=key,
        stem_name=stem_name,
        video=library / f"{stem_name}.mp4",
        bundle=bundle,
        display=display,
        align=align,
        cue_spans=cue_spans,
        parens=stage._sheet_parens(sheet, bundle["lyrics"]["origin"]),
        keep_all_parens=is_edited(sheet),
    )


def run_arm(
    song: Song,
    stem: Path,
    heard: list[dict],
    slice_align: Callable[[float, float, str, str], list[dict] | None],
    min_score: float | None = None,
) -> dict:
    """One arm: ``align_song``, the edge snaps and the parens, as the stage runs them."""
    env = decode_env_db(stem, "cue-align rescue windows")
    seconds: list[float] = []

    def timed(t0: float, t1: float, text: str, label: str) -> list[dict] | None:
        started = time.perf_counter()
        words = slice_align(t0, t1, text, label)
        seconds.append(time.perf_counter() - started)
        return words

    objs, stats, inputs, (display, align) = align_song(
        song.cue_spans,
        song.display,
        song.align,
        _wav_duration(stem),
        timed,
        env=env,
        heard_words=heard,
        parens=song.parens,
        keep_all_parens=song.keep_all_parens,
        min_score=min_score,
    )
    snapped, edge_stats = snap_line_edges(
        objs,
        stem,
        env=env,
        doubted_sources=frozenset({SOURCE_REALIGN}),
        heard_words=heard,
        heard_timed_sources=frozenset({SOURCE_TRANSCRIBE}),
    )
    return {
        "lines": show_parens(snapped, display, align),
        "unsnapped": objs,
        "stats": stats,
        "edge_snap": edge_stats,
        "sections": inputs["sections"],
        "realigned_tries": [r["line_id"] for r in inputs["realigns"]],
        "spans": inputs["spans"],
        "display": display,
        "align": align,
        "align_seconds": round(sum(seconds), 2),
        "align_calls": len(seconds),
    }


# --- the CTC aligner -------------------------------------------------------------------


def model_form(word: str) -> str:
    """``word`` as the model reads it: lower case, accents folded, curly apostrophes
    straightened, everything outside a-z and ``'`` dropped."""
    straight = word.lower().replace("\u2019", "'").replace("\u2018", "'")
    return "".join(c for c in unicodedata.normalize("NFKD", straight) if c in LETTERS)


def ctc_slice_align(
    emission, dictionary: dict[str, int], t0: float, t1: float, text: str
) -> list[dict] | None:
    """Words of ``text`` timed in ``[t0, t1]`` of the song's ``emission``, on the song's clock.

    A word the model cannot read (digits) is missing from the answer, as when whisper drops
    one. None when the window has too few frames for the letters.
    """
    sent = []
    for word in text.split():
        ids = [dictionary[c] for c in model_form(word)]
        if ids:
            sent.append((word, ids))
        else:
            logger.info("not sent to CTC: %r", word)
    if not sent:
        return []
    lo, hi = round(t0 / FRAME_S), min(len(emission), round(t1 / FRAME_S))
    letters = [i for _word, ids in sent for i in ids]
    # A repeated letter needs a blank frame between its two.
    if hi - lo < len(letters) + sum(a == b for a, b in zip(letters, letters[1:])):
        return None
    spans = unit_spans(emission[lo:hi], [ids for _word, ids in sent], BLANK, FRAME_S)
    at = lo * FRAME_S
    words = [
        {"word": word, "start": at + start, "end": at + end, "score": score}
        for (word, _ids), (start, end, score) in zip(sent, spans)
    ]
    for word, after in zip(words, words[1:] + [None]):
        longer = word["start"] + MIN_CTC_WORD_S
        if after is not None:
            longer = min(longer, after["start"])
        word["end"] = max(word["end"], longer)
    return words


def load_ctc() -> tuple[object, dict[str, int], Callable]:
    """MMS_FA on the card: the model, its dictionary, and ``emit`` for one audio window."""
    import torch
    import torchaudio

    bundle = torchaudio.pipelines.MMS_FA
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = bundle.get_model(with_star=False).to(device).eval()

    def emit(chunk: np.ndarray):
        with torch.inference_mode():
            emission, _ = model(torch.from_numpy(chunk.copy())[None].to(device))
        return emission[0].float().cpu()

    return model, bundle.get_dict(star=None), emit


# --- the GPU steps ---------------------------------------------------------------------


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Whisper's word times are numpy scalars, and so is what cue align compares them into.
    text = json.dumps(data, ensure_ascii=False, indent=1, default=lambda o: o.item())
    path.write_text(text, encoding="utf-8")


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _timed(fn: Callable) -> float:
    started = time.perf_counter()
    fn()
    return round(time.perf_counter() - started, 2)


class _StemOnDemand:
    """The stem worker, started only if the de-reverb gate asks for it."""

    def __init__(self, worker: StemWorker) -> None:
        self.worker = worker

    def separate(self, **kwargs):
        if not self.worker.is_alive():
            self.worker.start()
        return self.worker.separate(**kwargs)


def _gate_and_w(stage: LyricAlignStage, song: Song, work: Path, tmp: Path) -> None:
    """Gate one song's stem, save it with its transcript, and run arm W on it."""
    ctx = StageContext(song_path=song.video, tmp_dir=tmp, config=stage._config)
    LoadVocalFromM4aStage().run(ctx)
    # From here the stage may cache a de-reverbed stem beside the song: not in the library.
    work.mkdir(parents=True, exist_ok=True)
    ctx.song_path = work / song.video.name
    started = time.perf_counter()
    gate = stage._dereverb_gate(ctx, ctx.artifacts["vocal_wav"])
    gate_seconds = round(time.perf_counter() - started, 2)
    stem = work / "stem.wav"
    shutil.copyfile(gate.stem, stem)
    _write_json(
        work / "transcript.json",
        {"words": gate.words, "dereverb": gate.dereverb, "gate_seconds": gate_seconds},
    )
    slices = iter(range(10_000))

    def whisper_align(t0: float, t1: float, text: str, label: str) -> list[dict] | None:
        return stage._slice_align(
            ctx, stem, t0, t1, text, f"cue_slice{next(slices):04d}.wav", label
        )

    _write_json(work / "arm_W.json", run_arm(song, stem, gate.words, whisper_align))


def step_whisper(library: Path, out: Path) -> None:
    config = PipelineConfig()
    whisper = WhisperWorker(config.whisper)
    stem_worker = StemWorker(
        model_dir=config.separator_model_dir, model_name=config.separator_model_name
    )
    stage = LyricAlignStage(whisper, config, stem_worker=_StemOnDemand(stem_worker))
    load_s = _timed(whisper.start)
    try:
        for key in SONGS:
            song = load_song(library, key, stage)
            with tempfile.TemporaryDirectory(dir=get_temp_directory()) as tmp:
                _gate_and_w(stage, song, out / "work" / key, Path(tmp))
            logger.info("%s: W done", key)
    finally:
        unload_s = _timed(whisper.stop)
        if stem_worker.is_alive():
            stem_worker.stop()
    _write_json(out / "work" / "whisper_model.json", {"load_s": load_s, "unload_s": unload_s})


def confirmed_scores(arm: dict, heard: list[dict]) -> list[float]:
    """The scores of the arm's lines the transcriber confirms, asked as the rescue asks."""
    offset = arm["stats"]["repace"]["offset_s"]
    line_toks = _tokenise_lines(arm["align"])
    backing = arm["stats"].get("backing", {})
    old_ids = backing.get("old_line_ids", [])
    edited = {
        g["line_id"]
        for g in backing.get("groups", [])
        if g["verdict"] == "edited" and old_ids[g["line_id"]] is None
    }
    audio_spans = [(c0 + offset, c1 + offset) for c0, c1 in arm["spans"]]
    _slacks, found, run_heard = _match_lines(
        line_toks, arm["align"], arm["spans"], audio_spans, heard, edited
    )
    scores = []
    for obj in arm["unsnapped"]:
        lid = obj["line_id"]
        score = _line_score(obj["words"])
        if score is not None and confirms(obj, len(line_toks[lid]), found[lid], run_heard[lid]):
            scores.append(score)
    return scores


def step_ctc(library: Path, out: Path) -> None:
    stage = LyricAlignStage(None, PipelineConfig())
    songs = [load_song(library, key, stage) for key in SONGS]
    loaded: list = []
    load_s = _timed(lambda: loaded.extend(load_ctc()))
    model, dictionary, emit = loaded
    emissions, emission_s = {}, {}
    for song in songs:
        stem = out / "work" / song.key / "stem.wav"
        started = time.perf_counter()
        emissions[song.key] = chunked_emission(emit, decode_16k_mono(str(stem)), FRAME_S)
        emission_s[song.key] = round(time.perf_counter() - started, 2)
        logger.info("%s: %d frames of emission", song.key, len(emissions[song.key]))
    del loaded[:], model, emit
    unload_s = _timed(_empty_cuda_cache)

    def arm(song: Song, min_score: float | None) -> dict:
        work = out / "work" / song.key
        heard = _read_json(work / "transcript.json")["words"]
        emission = emissions[song.key]
        return run_arm(
            song,
            work / "stem.wav",
            heard,
            lambda t0, t1, text, label: ctc_slice_align(emission, dictionary, t0, t1, text),
            min_score,
        )

    scores: list[float] = []
    for song in songs:
        plain = arm(song, None)
        _write_json(out / "work" / song.key / "arm_P.json", plain)
        heard = _read_json(out / "work" / song.key / "transcript.json")["words"]
        scores += confirmed_scores(plain, heard)
    cutoff = float(np.percentile(scores, CUTOFF_PERCENTILE))
    logger.info("cutoff %.4f from %d confirmed lines", cutoff, len(scores))
    for song in songs:
        _write_json(out / "work" / song.key / "arm_C.json", arm(song, cutoff))
    _write_json(
        out / "work" / "ctc_model.json",
        {
            "load_s": load_s,
            "unload_s": unload_s,
            "emission_s": emission_s,
            "min_score": cutoff,
            "n_confirmed_lines": len(scores),
        },
    )


def _empty_cuda_cache() -> None:
    import gc

    import torch

    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


# --- the sheet and the tables ----------------------------------------------------------


def by_sheet_line(arm: dict) -> dict[int, dict]:
    """The arm's shown lines by the sheet's line id; lines added for a backing vocal have
    none and are left out."""
    old_ids = arm["stats"].get("backing", {}).get("old_line_ids")
    out = {}
    for obj in arm["lines"]:
        old = old_ids[obj["line_id"]] if old_ids else obj["line_id"]
        if old is not None and obj["words"]:
            out[old] = obj
    return out


def same_timing(a: list[dict], b: list[dict]) -> bool:
    """Whether two arms show the same words, each within :data:`SAME_S`."""
    words_a = [w for obj in a for w in obj["words"]]
    words_b = [w for obj in b for w in obj["words"]]
    return len(words_a) == len(words_b) and all(
        x["word"] == y["word"]
        and abs(x["start"] - y["start"]) <= SAME_S
        and abs(x["end"] - y["end"]) <= SAME_S
        for x, y in zip(words_a, words_b)
    )


def group_arms(arms: dict[str, dict]) -> list[list[str]]:
    """The arms grouped so that those with the same timing share a file."""
    groups: list[list[str]] = []
    for name in ARMS:
        for group in groups:
            if same_timing(arms[group[0]]["lines"], arms[name]["lines"]):
                group.append(name)
                break
        else:
            groups.append([name])
    return groups


def line_difference(shown: list[dict[int, dict]], lid: int) -> float:
    """The most two arms differ on sheet line ``lid``'s start or end; infinite when only
    some arms show it."""
    objs = [arm.get(lid) for arm in shown]
    if all(o is None for o in objs):
        return 0.0
    if any(o is None for o in objs):
        return float("inf")
    return max(max(o[edge] for o in objs) - min(o[edge] for o in objs) for edge in ("start", "end"))


def spot_window(song: Song, shown: list[dict[int, dict]], lids: list[int]) -> tuple[float, float]:
    """What a spot plays: from before the earliest of its lines' cues and shown times to
    after the latest, the same for every file."""
    spans = [song.cue_spans[lid] for lid in lids]
    spans += [(a[lid]["start"], a[lid]["end"]) for a in shown for lid in lids if lid in a]
    return max(0.0, min(s for s, _e in spans) - LEAD_S), max(e for _s, e in spans) + TAIL_S


def pick_spots(song: Song, shown: list[dict[int, dict]]) -> list[list[int]]:
    """Up to :data:`SPOTS_PER_SONG` groups of sheet line ids: the named faults, then the
    lines the arms differ most on that no spot plays yet; in song order."""
    named = [
        [i for i, (c0, _c1) in enumerate(song.cue_spans) if lo <= c0 < hi]
        for lo, hi in SONGS[song.key].named
    ]
    spots = [spot for spot in named if spot]
    differ = sorted(
        ((line_difference(shown, lid), lid) for lid in range(len(song.display))),
        key=lambda d: (-d[0], d[1]),
    )
    for diff, lid in differ:
        if len(spots) >= SPOTS_PER_SONG or diff < DIFFER_S:
            break
        c0, c1 = song.cue_spans[lid]
        played = (spot_window(song, shown, spot) for spot in spots)
        if not any(w0 <= c0 and c1 <= w1 for w0, w1 in played):
            spots.append([lid])
    return sorted(spots)


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


def _vlc(video: Path, ass: Path, span: tuple[float, float]) -> str:
    return (
        f'vlc --play-and-exit --no-sub-autodetect-file --sub-file="{ass}" '
        f'--start-time={span[0]:.2f} --stop-time={span[1]:.2f} "{video}"'
    )


def song_sheet(song: Song, arms: dict[str, dict], out: Path) -> tuple[list[str], list[str]]:
    """Write one song's ``.ass`` files and return its part of ``LISTEN.md`` and ``KEY.txt``."""
    groups = group_arms(arms)
    random.Random(f"ctc-cue first look {song.key}").shuffle(groups)
    folder = out / song.key
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.ass"):
        old.unlink()
    files = {}
    for letter, group in zip("ABC", groups):
        files[letter] = folder / f"{letter}.ass"
        files[letter].write_text(
            generate_ass(arms[group[0]]["lines"], PipelineConfig()), encoding="utf-8"
        )
    key = [f"{song.key}: " + "; ".join(f"{n} = {', '.join(g)}" for n, g in zip("ABC", groups))]
    sheet = [f"## {song.stem_name}", ""]
    if len(groups) < len(ARMS):
        sheet += [
            f"Some versions are identical on this song, so there are {len(groups)} files.",
            "",
        ]
    shown = [by_sheet_line(arms[name]) for name in ARMS]
    spots = pick_spots(song, shown) if len(groups) > 1 else []
    for number, lids in enumerate(spots, 1):
        span = spot_window(song, shown, lids)
        sheet += [f"### Spot {number}, {_clock(song.cue_spans[lids[0]][0])}", ""]
        sheet += [f"> {song.display[lid]}" + "  " for lid in lids]
        sheet += ["", "```sh"] + [_vlc(song.video, ass, span) for ass in files.values()]
        sheet += ["```", "", "Best to worst:", ""]
    sheet += ["### This song overall", "", "Best to worst:", ""]
    return sheet, key


SHEET_HEAD = """# CTC inside cue align: listen

Each song has up to three subtitle files, A, B and C. The letters are shuffled per song, so
A on one song is not A on the next.

- At each spot run the commands, then answer "Best to worst" with the letters; ties allowed
  (`B = A > C`). "all the same" or "all wrong" are fine answers.
- End each song with one overall ranking. That ranking is what decides.
- To hear a whole song, drop `--start-time` and `--stop-time` from a command.
- Do not open `KEY.txt`, the `work` folder, `report.md`, or the plan's log before you have
  answered everything.
"""


def load_arms(out: Path, key: str) -> dict[str, dict]:
    return {name: _read_json(out / "work" / key / f"arm_{name}.json") for name in ARMS}


def overlaps(lines: list[dict]) -> list[tuple[float, int, int]]:
    """Every pair of shown lines on screen together in their words, longest first."""
    shown = [obj for obj in lines if obj["words"]]
    found = [
        (
            round(min(a["end"], b["end"]) - max(a["start"], b["start"]), 2),
            a["line_id"],
            b["line_id"],
        )
        for i, a in enumerate(shown)
        for b in shown[i + 1 :]
    ]
    return sorted((o for o in found if o[0] > 0), reverse=True)


def rescue_reasons(arm: dict, heard: list[dict]) -> tuple[int, Counter]:
    """How many lines the rescue acted on, and what the section align gave each of them (a
    line can show several)."""
    acted = set(arm["realigned_tries"]) | set(arm["stats"]["repace"]["repaced_line_ids"])
    offset = arm["stats"]["repace"]["offset_s"]
    line_toks = _tokenise_lines(arm["align"])
    audio_spans = [(c0 + offset, c1 + offset) for c0, c1 in arm["spans"]]
    slacks, _found, _run = _match_lines(
        line_toks, arm["align"], arm["spans"], audio_spans, heard, ()
    )
    reasons: Counter = Counter()
    for obj in arm["sections"]:
        lid, words = obj["line_id"], obj["words"]
        if lid not in acted:
            continue
        c0, c1 = audio_spans[lid]
        slack = slacks.get(lid, PAUSE_SLACK_S)
        faults = {
            "missing words": len(words) < len(line_toks[lid]),
            "short words": any(w["end"] - w["start"] < INSTANT_WORD_DUR_S for w in words),
            "a gap": any(b["start"] - a["end"] > DRIFT_GAP_S for a, b in zip(words, words[1:])),
            "out of span": bool(words) and (obj["start"] < c0 - slack or obj["end"] > c1 + slack),
        }
        reasons.update(name for name, seen in faults.items() if seen)
        reasons.update(["none of these"] if not any(faults.values()) else [])
    return len(acted), reasons


def _events(ass: str) -> list[tuple[float, str]]:
    """``(start_s, plain text)`` of each dialogue line of an ``.ass``."""
    out = []
    for line in ass.splitlines():
        if line.startswith("Dialogue:"):
            fields = line.split(",", 9)
            h, m, s = fields[1].split(":")
            text = " ".join(re.sub(r"\{[^}]*\}", " ", fields[9]).split())
            out.append((int(h) * 3600 + int(m) * 60 + float(s), text))
    return out


def against_library(w_arm: dict, library_ass: str) -> dict:
    """Arm W's line starts against the library's current ``.ass``, lines paired by text."""
    mine = _events(generate_ass(w_arm["lines"], PipelineConfig()))
    theirs = _events(library_ass)
    matcher = difflib.SequenceMatcher(
        a=[t for _s, t in mine], b=[t for _s, t in theirs], autojunk=False
    )
    pairs = [
        (mine[a + k], theirs[b + k]) for a, b, n in matcher.get_matching_blocks() for k in range(n)
    ]
    deltas = [(round(x[0] - y[0], 2), round(y[0], 2), x[1]) for x, y in pairs]
    return {
        "mine": len(mine),
        "theirs": len(theirs),
        "paired": len(pairs),
        "over_0.3": sum(abs(d) > 0.3 for d, _at, _t in deltas),
        "over_1": sorted((d for d in deltas if abs(d[0]) > 1), key=lambda d: -abs(d[0])),
    }


def fault_start(arm: dict, text: str, cue_s: float) -> str:
    """The arm's start for the line reading ``text`` whose sheet cue is nearest ``cue_s``."""
    # A re-sectioned song's spans were moved by its first pass's lead: undo that.
    moved = arm["stats"]["offset_s"] if arm["stats"]["resectioned"] else 0.0
    near = [
        (abs(arm["spans"][obj["line_id"]][0] - moved - cue_s), obj)
        for obj in arm["lines"]
        if arm["display"][obj["line_id"]] == text
    ]
    if not near or min(near, key=lambda n: n[0])[0] > 2.0:
        return "no line"
    start = min(near, key=lambda n: n[0])[1]["start"]
    return "hidden" if start is None else f"{start:.2f}"


def second_baby(arm: dict, sheet_lid: int) -> str:
    obj = by_sheet_line(arm).get(sheet_lid)
    babies = [w for w in obj["words"] if _normalize_token(w["word"]) == "baby"] if obj else []
    return f"{babies[1]['start']:.2f}" if len(babies) > 1 else "no word"


def _arm_row(key: str, name: str, song: Song, arm: dict) -> str:
    stats, repace = arm["stats"], arm["stats"]["repace"]
    not_sent = [w for text in arm["align"] for w in text.split() if not model_form(w)]
    worst = overlaps(arm["lines"])
    cells = [
        key,
        name,
        f"{stats['n_sections']}{' (moved)' if stats['resectioned'] else ''}",
        f"{repace['offset_s']:+.2f}",
        len(arm["lines"]),
        repace["n_repaced"],
        repace["n_realigned"],
        len(repace["crammed_line_ids"]),
        f"{len(repace['unsure_line_ids'])} / {len(repace['unsure_kept_line_ids'])}"
        if "unsure_line_ids" in repace
        else "-",
        repace["n_guessed_words"],
        "-" if name == "W" else len(not_sent),
        len(stats["aligner_failed"]),
        f"{worst[0][0]:.2f}" if worst else "0",
    ]
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _table(header: list[str], rows: list[str]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + rows + [""]


def report(library: Path, out: Path, songs: list[Song]) -> str:
    """The raw tables of the plan's log."""
    ctc = _read_json(out / "work" / "ctc_model.json")
    whisper = _read_json(out / "work" / "whisper_model.json")
    arm_rows, reason_rows, fault_rows, repeat_rows, library_rows, second_rows = (
        [] for _ in "123456"
    )
    detail: list[str] = []
    for song in songs:
        arms = load_arms(out, song.key)
        transcript = _read_json(out / "work" / song.key / "transcript.json")
        arm_rows += [_arm_row(song.key, name, song, arms[name]) for name in ARMS]
        acted, reasons = rescue_reasons(arms["P"], transcript["words"])
        reason_rows.append(
            f"| {song.key} | {acted} | "
            + " | ".join(
                str(reasons[r])
                for r in ("missing words", "short words", "a gap", "out of span", "none of these")
            )
            + " |"
        )
        ass = (library / "karaoke" / f"{song.stem_name}.ass").read_text("utf-8")
        delta = against_library(arms["W"], ass)
        library_rows.append(
            f"| {song.key} | {delta['mine']} | {delta['theirs']} | {delta['paired']} | "
            f"{delta['over_0.3']} | {len(delta['over_1'])} |"
        )
        second_rows.append(
            f"| {song.key} | {transcript['gate_seconds']} | "
            f"{arms['W']['align_seconds']} ({arms['W']['align_calls']}) | "
            f"{ctc['emission_s'][song.key]} | {arms['P']['align_seconds']} "
            f"({arms['P']['align_calls']}) | {arms['C']['align_seconds']} "
            f"({arms['C']['align_calls']}) |"
        )
        detail += _song_detail(song, arms, transcript, delta)
        for key, lid, shown, cue, stem in FAULT_ROWS:
            if key == song.key:
                text = song.bundle["lyrics"]["lines"][lid]
                starts = " | ".join(fault_start(arms[n], text, cue) for n in ARMS)
                fault_rows.append(f"| {key} {lid} | {shown:.2f} | {cue:.2f} | {stem} | {starts} |")
        if song.key == "baby-one-more-time":
            for lid, shown, heard in REPEAT_ROWS:
                starts = " | ".join(second_baby(arms[n], lid) for n in ARMS)
                repeat_rows.append(f"| {lid} | {shown:.2f} | {heard:.2f} | {starts} |")
    lines = [
        f"Cutoff (arm C `min_score`): {ctc['min_score']:.4f}, the {CUTOFF_PERCENTILE}th percentile "
        f"of {ctc['n_confirmed_lines']} confirmed arm P lines. Margin 0.05.",
        "",
    ]
    lines += _table(
        "song arm sections lead lines filled re-aligned crammed unsure/kept guessed "
        "not-sent failed worst-overlap".split(),
        arm_rows,
    )
    lines += ["Arm P, lines the rescue acted on and what the section align gave them:", ""]
    lines += _table(
        ["song", "acted on", "missing words", "short words", "a gap", "out of span", "none"],
        reason_rows,
    )
    lines += ["Line starts at the logged faults (s):", ""]
    lines += _table(["song, line", "shown", "cue", "stem", *ARMS], fault_rows)
    lines += ['Baby One More Time, the second "baby" (s):', ""]
    lines += _table(["line", "shown", "heard", *ARMS], repeat_rows)
    lines += ["Arm W against the library's `.ass`, line starts:", ""]
    lines += _table(["song", "W", "library", "paired", "> 0.3 s", "> 1 s"], library_rows)
    lines += ["Seconds (calls):", ""]
    lines += _table(
        ["song", "transcribe", "W aligns", "CTC emission", "P aligns", "C aligns"], second_rows
    )
    lines += [
        f"Whisper worker start {whisper['load_s']} s, stop {whisper['unload_s']} s. "
        f"MMS_FA load {ctc['load_s']} s (in this process, torch already imported), "
        f"unload {ctc['unload_s']} s.",
        "",
    ]
    return "\n".join(lines + detail)


def _song_detail(song: Song, arms: dict, transcript: dict, delta: dict) -> list[str]:
    """One song's lists: overlaps over 0.5 s, failures, words not sent, W's large moves."""
    out = [f"**{song.key}** (de-reverb: {transcript['dereverb'] or 'not run'})", ""]
    for name in ARMS:
        big = ", ".join(f"{a}/{b} {s:.2f}" for s, a, b in overlaps(arms[name]["lines"]) if s > 0.5)
        out.append(f"- {name} overlaps over 0.5 s (lines, s): {big or 'none'}")
        failed = arms[name]["stats"]["aligner_failed"]
        if failed:
            out.append(f"- {name} aligner failures: {', '.join(failed)}")
    not_sent = [w for text in arms["P"]["align"] for w in text.split() if not model_form(w)]
    if not_sent:
        out.append(f"- words not sent to CTC: {' '.join(not_sent)}")
    moved = ", ".join(f"{at} ({d:+.2f})" for d, at, _text in delta["over_1"])
    if moved:
        out.append(f"- W against the library, over 1 s (library start s, W minus it): {moved}")
    return out + [""]


def stop_checks(out: Path, library: Path, songs: list[Song]) -> list[str]:
    """The plan's "stop and call Opus" conditions, each with whether it holds."""
    failed = Counter()
    sections = Counter()
    c_differs = False
    far = []
    for song in songs:
        arms = load_arms(out, song.key)
        for name in ("P", "C"):
            sections[name] += arms[name]["stats"]["n_sections"]
            failed[name] += sum(
                label.startswith("section") for label in arms[name]["stats"]["aligner_failed"]
            )
        c_differs |= not same_timing(arms["P"]["lines"], arms["C"]["lines"])
        ass = (library / "karaoke" / f"{song.stem_name}.ass").read_text("utf-8")
        delta = against_library(arms["W"], ass)
        if len(delta["over_1"]) > delta["theirs"] / 10:
            far.append(f"{song.key} ({len(delta['over_1'])} of {delta['theirs']})")
    out_lines = [
        f"{name}: {failed[name]} of {sections[name]} sections failed"
        + (" -- STOP" if failed[name] > sections[name] / 10 else "")
        for name in ("P", "C")
    ]
    out_lines.append("C differs from P: " + ("yes" if c_differs else "NEVER -- STOP"))
    out_lines.append(
        "W over 1 s from the library on a tenth of lines: "
        + (", ".join(far) + " -- STOP unless the log says why" if far else "no song")
    )
    return out_lines


def step_sheet(library: Path, out: Path) -> None:
    stage = LyricAlignStage(None, PipelineConfig())
    songs = [load_song(library, key, stage) for key in SONGS]
    folder = out / "first-look"
    sheet, key = [SHEET_HEAD], []
    for song in songs:
        part, answers = song_sheet(song, load_arms(out, song.key), folder)
        sheet += part
        key += answers
    (folder / "LISTEN.md").write_text("\n".join(sheet), encoding="utf-8")
    (folder / "KEY.txt").write_text("\n".join(key) + "\n", encoding="utf-8")
    (out / "report.md").write_text(report(library, out, songs), encoding="utf-8")
    print("\n".join(stop_checks(out, library, songs)))
    print(folder / "LISTEN.md")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("step", choices=("whisper", "ctc", "sheet"))
    parser.add_argument("--library", type=Path, required=True, help="only read")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s: %(message)s")
    library, out = args.library.resolve(), args.out.resolve()
    if out == library or library in out.parents:
        sys.exit("--out must be outside the library")
    {"whisper": step_whisper, "ctc": step_ctc, "sheet": step_sheet}[args.step](library, out)


if __name__ == "__main__":
    main()
