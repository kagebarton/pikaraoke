"""Lyric alignment/transcription stage: generate ASS (and SRT) from vocal stem.

Two modes:
- Alignment (lyrics_path provided): aligns the given .txt or .srt lyrics to
  the vocal stem via stable-ts model.align() + refine, transcribes the stem
  independently, and feeds both placements into the joint matcher — which
  scores each lyric line's align candidate against its transcribe candidates
  and picks the max-score non-overlapping subset (see
  pikaraoke.lib.joint_match). Every lyric line ends up in the karaoke output.
- Transcription (no lyrics_path): runs model.transcribe() directly; stable-ts
  determines segment/word boundaries from the audio alone.

In both modes the same ASS and SRT generators are used. The difference is
how line objects are built: alignment maps words onto predefined lyric lines
via the joint matcher; transcription uses stable-ts segments directly as lines.

Each model call is wrapped in its own cancellation activity scope.
Alignment transcribes first (Phase.TRANSCRIBE, no refine) for the de-reverb
gate, then aligns (Phase.ALIGN, align + refine in one worker call) once on the
gated stem. Transcription mode stays a single Phase.TRANSCRIBE call.

On the alignment route, a reverb-washed vocal stem (whole-stem transcribe
yield below ``dereverb_yield_wpm``) triggers a de-reverb retry: the stem
worker swaps to the de-reverb roformer and re-transcribes on the dry stem,
which is then adopted for the single align pass. Any retry failure keeps the
wet-stem result — the retry can only improve a song, never fail it.

A first-time download timed from a Genius pick (an armed stage) checks LRCLIB
once, on the gate's words, before choosing its route: a record that passes the
bar of :mod:`lrc_auto_pick` becomes the song's sheet and the cue route times it;
every other outcome leaves the song on the joint route as it was.

ASS/SRT are written to ctx.tmp_dir first and moved to the final output
directory only after both writes succeed — preventing orphan files on
cancellation.
"""

import dataclasses
import datetime
import itertools
import logging
import os
import shutil
import time
import wave
from pathlib import Path
from typing import NamedTuple

import numpy as np
import srt
from tqdm import tqdm

from pikaraoke.lib import (
    alignment_capture,
    chinese_models,
    chinese_timing,
    lrc_auto_timing,
    lrclib,
    lrclib_fill,
    ytasr,
)
from pikaraoke.lib.backing_vocals import ORIGINS, show_parens
from pikaraoke.lib.chinese_text import is_chinese_text
from pikaraoke.lib.cue_align import SOURCE_REALIGN, align_song
from pikaraoke.lib.evidence_veto import veto_uncorroborated_lines
from pikaraoke.lib.ffmpeg import probe_duration
from pikaraoke.lib.genius_lyrics import parse_lyric_lines
from pikaraoke.lib.joint_match import (
    SOURCE_TRANSCRIBE,
    match_words_to_lines_joint_with_stats,
)
from pikaraoke.lib.lrc_auto_pick import Entry
from pikaraoke.lib.onset_snap import decode_env_db, snap_line_edges
from pikaraoke.lib.srt_cues import ParenCue, cue_spans_from_srt, sheet_parens
from pikaraoke.lib.srt_provenance import is_generated, mark_generated
from pikaraoke.lib.tv.fonts import KARAOKE_PLAYBACK_PX, W_BOLD
from pikaraoke.lib.tv.text_fit import text_width
from pikaraoke.lib.windowed_realign import (
    analyze_pass1,
    build_spans,
    merge_spans,
    replay_span,
    span_align_lines,
    span_needs_realign,
)
from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.context import (
    Phase,
    PickNeeded,
    PipelineCancelled,
    SetEvent,
    StageContext,
)
from pikaraoke.pipeline.gpu_room import GpuRoom
from pikaraoke.pipeline.stages._ffmpeg_helpers import run_ffmpeg
from pikaraoke.pipeline.stages.base import BaseStage
from pikaraoke.pipeline.workers.stem_worker import StemWorker, WorkerCancelledError
from pikaraoke.pipeline.workers.whisper_worker import (
    AlignmentCancelledError,
    WhisperWorker,
)

logger = logging.getLogger(__name__)


class _Gate(NamedTuple):
    """The de-reverb gate's result, which both routes take in place of the vocal stem: the
    stem alignment runs on, the words heard on it, and the retry's stats (None: no retry)."""

    stem: Path
    words: list[dict]
    dereverb: dict | None


class _PtyWriter:
    """Text sink over a borrowed PTY slave fd, for routing a tqdm bar there.

    Writes go straight to the fd (like ``_PtyHandler``) so the cue-align
    section bar lands on the processing terminal, alongside the pipeline's
    log records and where the per-slice bars used to render. The fd is
    borrowed, not owned — ``ProcessTerminal`` controls its lifetime, so this
    never closes it — and ``OSError`` is swallowed so a torn-down terminal
    can never sink alignment. ``isatty``/``fileno`` let tqdm detect the tty
    and its width for in-place redraws.
    """

    def __init__(self, fd: int) -> None:
        self._fd = fd

    def write(self, text: str) -> int:
        try:
            os.write(self._fd, text.encode("utf-8", errors="replace"))
        except OSError:
            pass
        return len(text)

    def flush(self) -> None:
        pass

    def fileno(self) -> int:
        return self._fd

    def isatty(self) -> bool:
        return os.isatty(self._fd)


class LyricAlignStage(BaseStage):
    """Align lyrics to vocal stem and generate karaoke ASS + optional SRT."""

    name = "lyric_align"

    def __init__(
        self,
        whisper_worker: WhisperWorker,
        config: PipelineConfig,
        stem_worker: StemWorker | None = None,
        auto_lrc_timing: bool = False,
        gpu_room: GpuRoom | None = None,
    ) -> None:
        self._worker = whisper_worker
        self._config = config
        # Used only by the joint route's de-reverb retry; None disables it.
        self._stem_worker = stem_worker
        # Set for a first-time download: only then may an LRCLIB record time the song.
        self._auto_lrc_timing = auto_lrc_timing
        # Set where Chinese songs are timed (the app); without it every song takes the normal
        # route, as the CLI tools do, which skip Chinese songs.
        self._gpu_room = gpu_room

    def run(self, ctx: StageContext) -> None:
        lyrics_path = ctx.artifacts.get("lyrics_path")
        vocal_wav = ctx.artifacts.get("vocal_wav")

        if vocal_wav is None:
            raise RuntimeError(f"[{self.name}] No vocal_wav in artifacts")

        # Debug-capture scratchpad: populated as the stage progresses,
        # written at the end only on the alignment-mode happy paths.
        capture_words: list | None = None
        capture_words_source: str | None = None
        capture_joint_stats: dict | None = None
        capture_cue_inputs: dict | None = None
        capture_transcribe_words: list | None = None
        capture_method_used: str | None = None
        capture_lrclib_auto: dict | None = None
        auto_entry: Entry | None = None

        if lyrics_path is not None:
            # --- Alignment mode ---
            lyrics_lines, align_lines, cue_spans = self._load_lyrics(lyrics_path)
            chinese = self._check_language(ctx.artifacts.get("language"), lyrics_lines)
            if chinese and self._gpu_room is not None:
                self._run_chinese(ctx, Path(lyrics_path), lyrics_lines, align_lines, vocal_wav)
                return
            if chinese:
                logger.warning(
                    f"[{self.name}] No Chinese timing model in this run; timing the lyrics "
                    "the normal way"
                )
            self._room_for_whisper(ctx)
            logger.info(f"[{self.name}] Aligning lyrics to vocal stem: {Path(vocal_wav).name}")

            gate = self._dereverb_gate(ctx, vocal_wav)
            auto = None if cue_spans else self._check_lrclib(ctx, gate.words)
            if auto is not None:
                capture_lrclib_auto = auto.record()
                auto_entry = auto.entry
            if auto_entry is not None:
                # A record passed the bar: its own lines are the sheet from here on, kept in
                # tmp_dir until the outputs are promoted.
                lyrics_path = ctx.tmp_dir / lrc_auto_timing.sheet_path(ctx.song_path).name
                lyrics_path.write_text(auto_entry.fit.srt, encoding="utf-8")
                lyrics_lines, align_lines, cue_spans = self._load_lyrics(lyrics_path)
                ctx.artifacts["lyrics_origin"] = lrc_auto_timing.ORIGIN
                # The YouTube auto-caption was stashed for the joint matcher, which no longer
                # runs; left set, the bundle would say the cue route used it.
                ctx.artifacts.pop("ytasr", None)

            if cue_spans:
                # SRT: cue-anchored windowed align driven by the uploader cues.
                # With a kept backing vocal the song's lines are the sheet's plus it, and the
                # parentheses and the bundle below go by those.
                (
                    line_objects,
                    capture_transcribe_words,
                    capture_joint_stats,
                    env,
                    capture_cue_inputs,
                    (lyrics_lines, align_lines),
                ) = self._run_cue_align(
                    ctx,
                    gate,
                    lyrics_lines,
                    align_lines,
                    cue_spans,
                    self._sheet_parens(lyrics_path, ctx.artifacts.get("lyrics_origin")),
                )
                capture_method_used = "cue_align"
            else:
                # txt/genius: joint DP matcher (align + transcribe + optional ytasr).
                (
                    line_objects,
                    capture_words,
                    capture_transcribe_words,
                    capture_joint_stats,
                ) = self._run_joint(
                    ctx,
                    gate,
                    "\n".join(align_lines),
                    lyrics_lines,
                    align_lines,
                )
                capture_words_source = "refine"
                capture_method_used = "joint"

            write_srt = self._should_write_srt(ctx.song_path)
        else:
            # --- Transcription mode ---
            self._check_language(ctx.artifacts.get("language"), None)
            self._room_for_whisper(ctx)
            logger.info(f"[{self.name}] Transcribing vocal stem: {Path(vocal_wav).name}")
            line_objects = _model_call(
                ctx,
                Phase.TRANSCRIBE,
                lambda: self._worker.transcribe_refine(
                    vocal_path=vocal_wav,
                    cancel_event=ctx.cancel.event if ctx.cancel else None,
                ),
            )
            write_srt = self._should_write_srt(ctx.song_path)
            capture_method_used = "transcribe"

        # Surface the lyric source + matcher combination on the context so
        # the processing-page row can render it (e.g. "genius+joint" shows
        # the lyric source at a glance). Independent of the debug capture
        # flag below — the UI label must work even with capture off.
        lyrics_origin = ctx.artifacts.get("lyrics_origin", "none")
        if lyrics_path is None:
            ctx.artifacts["lyric_method"] = "transcribe"
        else:
            ctx.artifacts["lyric_method"] = f"{lyrics_origin}+{capture_method_used}"

        # Line-edge word timings are whisper's least reliable: onsets smear
        # back into the preceding gap, and held line-final words get clipped
        # once their phonetic content stops. Snap both edges to the stem's
        # energy envelope (one decode, onsets then ends). Snap against the
        # stem alignment used — the de-reverb gate may have adopted a dry
        # stem; transcribe mode never gates, so it falls back to vocal_wav.
        snap_stem = ctx.artifacts.get("aligned_stem", vocal_wav)
        if capture_method_used != "cue_align":
            # The cue route already decoded this stem to place its windows.
            env = decode_env_db(snap_stem, "edge snap")

        # Joint route only, gated: plan LRCLIB fills for matcher-unplaced
        # lines (E1) on PRE-veto, PRE-snap line objects -- a veto-demoted
        # line was placed at planning time, so it is never a fill candidate
        # and stays demoted (the study never validated re-filling vetoed
        # lines). Splicing happens AFTER the snap below: fills ship with
        # their exact even-paced construction, never edge-snapped.
        fills: list[dict] = []
        cfg = self._config
        capture_lrclib_ref: dict | None = None
        if capture_method_used == "joint" and cfg.lrclib_fill:
            try:
                lrc = lrclib.read_song_lrc(ctx.song_path)
                if lrc.state == "unreadable":
                    # Not searched over either (ensure_lrc keeps any file): it was put there.
                    logger.warning(
                        "[%s] %s can't be read; no LRCLIB fill until it is fixed or deleted",
                        self.name,
                        lrclib.lrc_path(ctx.song_path),
                    )
                    capture_joint_stats["lrclib_fill"] = {
                        "eligible": False,
                        "reason": "unreadable_lrc",
                    }
                elif lrc.state != "missing":
                    capture_lrclib_ref = {
                        # .as_posix(): forward slashes so a bundle written on
                        # Windows still resolves on a Linux consumer (regen
                        # tool, offline harness) -- str() would leak backslashes.
                        "lrc_file": lrclib.lrc_path(ctx.song_path)
                        .relative_to(ctx.song_path.parent)
                        .as_posix(),
                        **(lrc.meta or {}),
                    }
                    if lrc.state == "skipped":
                        # Recorded as the admin's choice, not as a match whose lines didn't fit.
                        capture_joint_stats["lrclib_fill"] = {
                            "eligible": False,
                            "reason": "skipped",
                        }
                    elif env is None:
                        capture_joint_stats["lrclib_fill"] = {"eligible": False, "reason": "no_env"}
                    else:
                        fills, fill_stats = lrclib_fill.plan_fills(
                            line_objects,
                            lyrics_lines,
                            align_lines,
                            capture_transcribe_words,
                            lrc.text,
                            env,
                            margin_s=cfg.joint_margin_s,
                            max_edit_ratio=cfg.joint_max_edit_ratio,
                        )
                        capture_joint_stats["lrclib_fill"] = fill_stats
            except Exception:
                logger.exception(
                    "[%s] LRCLIB fill planning failed; continuing without fills", self.name
                )
                capture_joint_stats["lrclib_fill"] = {"eligible": False, "reason": "error"}

        # Joint route only: before the snap, demote zero-corroboration align
        # lines whose claimed span is near-silent in the stem — lyrics the
        # aligner smeared over an instrumental break with no transcribe or
        # ytasr support. Transcribe/cue objects carry no per-candidate
        # evidence, so the veto never sees them. Shares the snap's decode.
        if capture_method_used == "joint":
            if env is not None:
                line_objects, veto_stats = veto_uncorroborated_lines(line_objects, env)
            else:
                veto_stats = {"bailed": "decode_failed"}
            capture_joint_stats["evidence_veto"] = veto_stats

        # A cue re-align's first word may sit on the previous line's held note,
        # which reads as on time; onset snap searches those lines regardless. Any
        # other loud start is searched too, and moves when the heard words put the
        # first word at the rise -- except on a line timed from those words, which
        # would agree with itself.
        line_objects, edge_stats = snap_line_edges(
            line_objects,
            snap_stem,
            env=env,
            doubted_sources=frozenset({SOURCE_REALIGN}),
            heard_words=capture_transcribe_words,
            heard_timed_sources=frozenset({SOURCE_TRANSCRIBE}),
        )
        if capture_joint_stats is not None:
            capture_joint_stats["edge_snap"] = edge_stats

        if fills:
            line_objects = lrclib_fill.apply_fills(line_objects, fills)

        if lyrics_path is not None:
            # The aligner and the matchers saw the lines without parentheses; the karaoke
            # shows the ones a line's display text carries. Transcribe mode's words are the
            # transcriber's own, with no lyric line to take them from.
            line_objects = show_parens(line_objects, lyrics_lines, align_lines)

        self._write_outputs(ctx, line_objects, write_srt)

        if auto_entry is not None:
            lyrics_path = self._promote_auto_sheet(ctx, lyrics_path, auto_entry.record)

        if self._config.capture_alignment_debug and lyrics_path is not None:
            self._write_debug_capture(
                ctx,
                lyrics_path=lyrics_path,
                lyrics_lines=lyrics_lines,
                align_lines=align_lines,
                words=capture_words,
                words_source=capture_words_source,
                joint_stats=capture_joint_stats,
                cue_inputs=capture_cue_inputs,
                transcribe_words=capture_transcribe_words,
                method_used=capture_method_used,
                line_objects=line_objects,
                wrote_srt=write_srt,
                lrclib_ref=capture_lrclib_ref,
                lrclib_auto=capture_lrclib_auto,
            )

    # --- Helpers ---

    def _write_outputs(self, ctx: StageContext, line_objects: list[dict], write_srt: bool) -> None:
        """Write the karaoke ``.ass`` (and the generated ``.srt``) and move them into place.

        Written to ``tmp_dir`` first and moved only after both writes succeed, so a cancel
        leaves no orphan file.
        """
        ass_content = self._generate_ass(line_objects)
        srt_content = self._generate_srt(line_objects) if write_srt else None

        tmp_ass = ctx.tmp_dir / f"{ctx.song_path.stem}.ass"
        tmp_ass.write_text(ass_content, encoding="utf-8")

        tmp_srt = None
        if write_srt:
            tmp_srt = ctx.tmp_dir / f"{ctx.song_path.stem}.srt"
            tmp_srt.write_text(srt_content, encoding="utf-8")

        # Promote to final locations
        karaoke_dir = ctx.song_path.parent / "karaoke"
        karaoke_dir.mkdir(exist_ok=True)
        final_ass = karaoke_dir / tmp_ass.name
        shutil.move(str(tmp_ass), str(final_ass))
        ctx.artifacts["ass_file"] = final_ass
        logger.info(f"[{self.name}] ASS written: {final_ass}")

        if write_srt and tmp_srt is not None:
            subtitles_dir = ctx.song_path.parent / "subtitles"
            subtitles_dir.mkdir(exist_ok=True)
            final_srt = subtitles_dir / tmp_srt.name
            shutil.move(str(tmp_srt), str(final_srt))
            mark_generated(final_srt)
            ctx.artifacts["srt_file"] = final_srt
            logger.info(f"[{self.name}] SRT written: {final_srt}")

    def _wait_for_model(self, ctx: StageContext, language: str) -> None:
        """Wait for the language's model download that is running, if any.

        The queue behind this song waits too: the download happens once per language per
        machine. A model that is not on disk and not downloading (a failed download) puts the
        song on the list waiting for a pick, whose save starts the download again.
        """
        announced = False
        while chinese_models.is_downloading(language):
            if not announced:
                logger.info(f"[{self.name}] Waiting for the {language} timing model to download")
                announced = True
            if ctx.cancel is None:
                time.sleep(1.0)
                continue
            ctx.cancel.check_cancelled()
            ctx.cancel.event.wait(1.0)
        state, message = chinese_models.status(language)
        if state != chinese_models.READY:
            raise PickNeeded(
                "chinese",
                f"The {language} timing model is not downloaded ({state}"
                + (f": {message})" if message else ")"),
            )

    def _room_for_whisper(self, ctx: StageContext) -> None:
        """Put whisper back on the card when a Chinese song's model holds it."""
        if self._gpu_room is not None:
            _check_cancelled(ctx)
            self._gpu_room.for_whisper()

    def _run_chinese(
        self,
        ctx: StageContext,
        lyrics_path: Path,
        lyrics_lines: list[str],
        align_lines: list[str],
        vocal_wav: Path,
    ) -> None:
        """Time a Chinese song character by character with its language's CTC model.

        The lyric lines are the sheet (a ``.srt``'s cue times are ignored). The de-reverb gate,
        LRCLIB timing and fill, the YouTube ASR source and the evidence veto do not run: the
        probe's timing was heard without them. The onset and end snaps do, on one envelope decode.
        """
        language = ctx.artifacts["language"]
        logger.info(f"[{self.name}] Timing Chinese lyrics ({language}): {Path(vocal_wav).name}")
        # Only the joint matcher reads the YouTube caption; left set, the bundle would say this
        # route used it.
        ctx.artifacts.pop("ytasr", None)
        sheet = chinese_timing.parse_lines(lyrics_lines)
        units = sheet.texts()
        unshown = chinese_timing.unshown_lines(sheet)
        if unshown:
            logger.warning(
                f"[{self.name}] {len(unshown)} lyric line(s) hold no Chinese character or "
                f"English word to time and are not shown (first: line {unshown[0] + 1})"
            )
        self._wait_for_model(ctx, language)
        _check_cancelled(ctx)
        worker = self._gpu_room.for_chinese(language)
        spans = _model_call(
            ctx,
            Phase.ALIGN,
            lambda: worker.align(vocal_wav, units, ctx.cancel.event if ctx.cancel else None),
        )
        untimed = sum(span is None for span in spans)
        timings = chinese_timing.fill_untimed(
            [None if span is None else span[:2] for span in spans]
        )
        line_objects = chinese_timing.line_objects(sheet, timings)
        line_objects, edge_stats = snap_line_edges(line_objects, vocal_wav)
        # A failed decode returns one flat {"bailed": ...} in place of the two sections.
        onset_stats = edge_stats.get("onset", edge_stats)
        end_stats = edge_stats.get("end", {})
        sweeps = chinese_timing.long_sweeps(line_objects)
        if sweeps:
            logger.warning(
                f"[{self.name}] {len(sweeps)} character(s) held for over "
                f"{chinese_timing.LONG_SWEEP_S:.0f} s inside a line; check the lyrics for a "
                f"missing line (first: line {sweeps[0].line + 1}, {sweeps[0].gap:.1f} s)"
            )

        # Scored as the bundle records them, so this warning and the library's unsure count agree.
        ctc_units = chinese_timing.bundle_units(spans)
        low = chinese_timing.low_confidence_lines(
            sheet, [None if unit is None else unit[2] for unit in ctc_units]
        )
        if low:
            logger.warning(
                f"[{self.name}] {len(low)} line(s) the model is unsure of (mean unit score "
                f"under {chinese_timing.LOW_CONFIDENCE_MEAN}); check the lyrics against the "
                f"song (first: line {low[0] + 1})"
            )

        ctx.artifacts["lyric_method"] = f"{ctx.artifacts.get('lyrics_origin', 'none')}+ctc"
        write_srt = self._should_write_srt(ctx.song_path)
        self._write_outputs(ctx, line_objects, write_srt)

        if self._config.capture_alignment_debug:
            model = chinese_models.MODELS[language]
            self._write_debug_capture(
                ctx,
                lyrics_path=lyrics_path,
                lyrics_lines=lyrics_lines,
                align_lines=align_lines,
                words=None,
                words_source=None,
                joint_stats=None,
                cue_inputs=None,
                transcribe_words=None,
                method_used="ctc",
                line_objects=line_objects,
                wrote_srt=write_srt,
                lrclib_ref=None,
                lrclib_auto=None,
                ctc={
                    "language": language,
                    "repo": model.repo,
                    "revision": model.revision,
                    "unit_count": len(units),
                    "untimed_count": untimed,
                    "long_sweeps": [sweep._asdict() for sweep in sweeps],
                    "unshown_lines": unshown,
                    "onset_snap": {
                        k: v
                        for k, v in onset_stats.items()
                        if k in ("n_snapped", "snaps", "bailed")
                    },
                    "end_snap": {
                        k: v for k, v in end_stats.items() if k in ("n_extended", "extends")
                    },
                    "units": ctc_units,
                },
            )

    def _check_lrclib(
        self, ctx: StageContext, words: list[dict]
    ) -> lrc_auto_timing.AutoCheck | None:
        """The LRCLIB check, or None when this run is not one it applies to: an armed stage
        (a first-time download), lyrics from a Genius pick, and the fill knob on."""
        genius = ctx.artifacts.get("genius")
        if not (
            self._auto_lrc_timing
            and ctx.artifacts.get("lyrics_origin") == "genius"
            and genius
            and self._config.lrclib_fill
        ):
            return None
        clip_length = ctx.artifacts.get("media_duration_s") or probe_duration(ctx.song_path)
        if not clip_length:
            logger.warning("[%s] no video length; skipping the LRCLIB timing check", self.name)
            return lrc_auto_timing.AutoCheck(lrc_auto_timing.ERROR)
        auto = lrc_auto_timing.check(genius, words, clip_length)
        counts = auto.record()
        logger.info(
            "[%s] LRCLIB timing check: %s (%d records, %d passing)",
            self.name,
            auto.outcome,
            counts["records"],
            counts["passing"],
        )
        return auto

    @staticmethod
    def _promote_auto_sheet(ctx: StageContext, sheet: Path, record: dict) -> Path:
        """Move the picked record's sheet into ``lyrics/`` and write the record as the song's
        ``.lrc``; the sheet's final path. Called once the song's outputs are in place, so a run
        that is cancelled or fails leaves ``lyrics/`` as it was."""
        final = lrc_auto_timing.sheet_path(ctx.song_path)
        final.parent.mkdir(exist_ok=True)
        shutil.move(str(sheet), str(final))
        lrclib.write_lrc(lrclib.lrc_path(ctx.song_path), record)
        return final

    def _write_debug_capture(
        self,
        ctx: StageContext,
        *,
        lyrics_path: Path,
        lyrics_lines: list[str],
        align_lines: list[str],
        words: list | None,
        words_source: str | None,
        joint_stats: dict | None,
        cue_inputs: dict | None,
        transcribe_words: list | None,
        method_used: str | None,
        line_objects: list[dict],
        wrote_srt: bool,
        lrclib_ref: dict | None,
        lrclib_auto: dict | None,
        ctc: dict | None = None,
    ) -> None:
        """Assemble + write the alignment-debug JSON. Errors are logged
        and swallowed — capture failure must never fail the pipeline.

        ``wrote_srt`` is the stage's own SRT-write decision; it determines
        whether a *real* YouTube caption existed (see ``ground_truth_refs``).
        """
        try:
            cfg = self._config
            config_snapshot = {
                "joint_windowed_realign": cfg.joint_windowed_realign,
                "joint_alpha": cfg.joint_alpha,
                "joint_beta": cfg.joint_beta,
                "joint_margin_s": cfg.joint_margin_s,
                "joint_max_edit_ratio": cfg.joint_max_edit_ratio,
                "lrclib_fill": cfg.lrclib_fill,
                "whisper": dataclasses.asdict(cfg.whisper),
            }
            lyrics_suffix = Path(lyrics_path).suffix.lower().lstrip(".")
            try:
                lyrics_rel = str(Path(lyrics_path).relative_to(ctx.song_path.parent))
            except ValueError:
                lyrics_rel = str(lyrics_path)
            lyrics = {
                "origin": ctx.artifacts.get("lyrics_origin", "unknown"),
                "source_path": lyrics_rel,
                "source_kind": lyrics_suffix or "unknown",
                "lines": list(lyrics_lines),
                "align_lines": list(align_lines),
            }
            # The adopted YouTube ASR caption (txt-sourced songs): the persisted
            # .en.asr.json3 path plus word-count / wpm provenance.
            ytasr_ref = ctx.artifacts.get("ytasr")
            if ytasr_ref is not None:
                lyrics["ytasr"] = ytasr_ref
            # The Genius song identity (id/title/artist) for genius-origin songs,
            # so a regen can re-resolve the source without re-prompting.
            genius_ref = ctx.artifacts.get("genius")
            if genius_ref is not None:
                lyrics["genius"] = genius_ref
            # The LRCLIB variant read for the E1 gated-fill path, when a
            # lyrics/<stem>.lrc existed on disk for this run.
            if lrclib_ref is not None:
                lyrics["lrclib"] = lrclib_ref
            pipeline_decisions = {
                "method_used": method_used,
                "joint_alpha": cfg.joint_alpha if method_used == "joint" else None,
                "joint_beta": cfg.joint_beta if method_used == "joint" else None,
            }
            # The download's LRCLIB check, whatever it found; absent when it did not run.
            if lrclib_auto is not None:
                pipeline_decisions["lrclib_auto"] = lrclib_auto
            # A real YouTube caption existed iff the stage did NOT generate its
            # own SRT this run (``_should_write_srt`` is True only when no SRT
            # is on disk). Re-probing the filesystem here would re-find a
            # just-written — or stale, from a prior run — generated SRT at
            # ``subtitles/<stem>.srt`` and mislabel it as a caption.
            yt_srt = None if wrote_srt else _find_youtube_srt_path(ctx.song_path)
            # When the YT SRT *is* the lyric source (common — the lyrics
            # stage often hands us the YT captions directly), it can't
            # serve as an independent ground-truth reference. Detect via
            # resolved-path equality and null out the ref so offline
            # analysis can skip it cleanly.
            yt_srt_is_lyric_source = False
            if yt_srt is not None:
                try:
                    yt_srt_is_lyric_source = Path(yt_srt).resolve() == Path(lyrics_path).resolve()
                except OSError:
                    yt_srt_is_lyric_source = False
            ground_truth_refs = {
                "youtube_srt_present": yt_srt is not None,
                "youtube_srt_is_lyric_source": yt_srt_is_lyric_source,
                "youtube_srt_path": (
                    str(yt_srt.relative_to(ctx.song_path.parent))
                    if yt_srt is not None and not yt_srt_is_lyric_source
                    else None
                ),
            }
            bundle = alignment_capture.build_bundle(
                song_stem=ctx.song_path.stem,
                config_snapshot=config_snapshot,
                lyrics=lyrics,
                pipeline_decisions=pipeline_decisions,
                words=words,
                words_source=words_source,
                joint_stats=joint_stats,
                cue_inputs=cue_inputs,
                transcribe_words=transcribe_words,
                ctc=ctc,
                output_summary=alignment_capture.summarize_line_objects(line_objects),
                output_line_timings=alignment_capture.output_line_timings(line_objects),
                ground_truth_refs=ground_truth_refs,
                # Every route records the video's length; only some probe it earlier.
                media_duration_s=ctx.artifacts.get("media_duration_s")
                or probe_duration(ctx.song_path),
            )
            path = alignment_capture.write_bundle(ctx.song_path, bundle)
            logger.info(f"[{self.name}] Alignment-debug capture written: {path}")
        except Exception:
            logger.exception(f"[{self.name}] Failed to write alignment-debug capture")

    def _load_lyrics(
        self, lyrics_path: Path
    ) -> tuple[list[str], list[str], list[tuple[float, float]] | None]:
        """Return ``(display_lines, align_lines, cue_spans)``.

        For ``.srt``: each subtitle's content is run through
        :func:`clean_srt_line` (strips HTML tags, musical notes,
        ``[stage directions]``, ``(stage directions)``, collapses
        2-line wraps, normalizes curly quotes). Lines with no letters
        after cleanup are dropped. ``align_lines`` mirrors
        ``display_lines`` — SRT has no separate align/display
        distinction. ``cue_spans`` carries each kept line's
        uploader-synced ``(start, end)`` (consumed by the SRT cue-align
        path).

        For ``.txt``: split into per-line ``{text, align_text}`` via
        :func:`parse_lyric_lines`. ``align_lines`` has the bracket
        characters removed but keeps their contents (so ``"(I can't
        help) Falling in love"`` aligns as ``"I can't help Falling in
        love"`` while the display preserves the parens). ``cue_spans``
        is None — plain lyrics carry no timing.
        """
        suffix = Path(lyrics_path).suffix.lower()
        if suffix == ".srt":
            raw = lyrics_path.read_text(encoding="utf-8")
            lines, spans = cue_spans_from_srt(raw)
            return lines, list(lines), spans

        raw = lyrics_path.read_text(encoding="utf-8")
        parsed = parse_lyric_lines(raw)
        if not parsed:
            # Fallback for genuinely empty input — keep the matcher's
            # contract of always receiving lists.
            return [], [], None
        display_lines = [item["text"] for item in parsed]
        align_lines = [item["align_text"] for item in parsed]
        return display_lines, align_lines, None

    def _check_language(self, language: str | None, lyrics_lines: list[str] | None) -> bool:
        """The last guard for a Chinese song: raise :class:`PickNeeded` unless it can go on.

        A song needs both a language and Chinese lyric lines (``None``: there are no lyrics,
        the song would be transcribed). Lyrics that are not Chinese text under a picked
        language, a Japanese song with an all-kanji title, take the normal route. Returns
        whether the song is timed as Chinese: a language is picked and the lyrics are Chinese.
        """
        if lyrics_lines is None:
            if language:
                raise PickNeeded("chinese", f"Language {language} picked but no lyrics to time")
            return False
        chinese = is_chinese_text("\n".join(lyrics_lines))
        if chinese and not language:
            raise PickNeeded("chinese", "Chinese lyrics and no language picked")
        if language and not chinese:
            logger.info(
                f"[{self.name}] Language {language} picked but the lyrics are not Chinese text; "
                "timing them the normal way"
            )
        return bool(language) and chinese

    def _generate_ass(self, line_objects: list[dict]) -> str:
        return generate_ass(line_objects, self._config)

    def _generate_srt(self, line_objects: list[dict]) -> str:
        """Build .srt from line objects so SRT inherits the same segmentation as ASS.

        In alignment mode this preserves the lyric file's curated line breaks;
        in transcription mode line_objects mirror stable-ts segments.
        """
        subtitles = [
            srt.Subtitle(
                index=i,
                start=datetime.timedelta(seconds=line_obj["start"]),
                end=datetime.timedelta(seconds=line_obj["end"]),
                content=line_obj["text"],
            )
            for i, line_obj in enumerate(line_objects, start=1)
            if line_obj["words"]
        ]
        return srt.compose(subtitles)

    @staticmethod
    def _should_write_srt(song_path: Path) -> bool:
        """Skip SRT generation when yt-dlp already provided one."""
        return _find_youtube_srt_path(song_path) is None

    def _run_joint(
        self,
        ctx: StageContext,
        gate: _Gate,
        lyrics_text: str,
        lyrics_lines: list[str],
        align_lines: list[str],
    ) -> tuple[list[dict], list[dict], list[dict], dict]:
        """Run the joint matcher route: align + refine on the gated stem
        (:meth:`_dereverb_gate`'s result) → joint DP matcher.

        YouTube ASR words (when the lyrics-fetch stage adopted a caption) join
        align + transcribe as the third candidate source; absent, the matcher
        runs plain two-source.

        Returns ``(line_objects, refined_align_words, transcribe_words, joint_stats)``.
        Refined align words and the transcribe words are returned for the
        capture bundle — both are needed to re-run the joint matcher
        offline at different α values.
        """
        vocal_wav, transcribe_words, dereverb_stats = gate

        align_words = _model_call(
            ctx,
            Phase.ALIGN,
            lambda: self._worker.align_refine(
                vocal_path=vocal_wav,
                lyrics_text=lyrics_text,
                cancel_event=ctx.cancel.event if ctx.cancel else None,
            ),
        )

        ytasr_words = self._ytasr_words(ctx)
        line_objects, joint_stats = match_words_to_lines_joint_with_stats(
            align_words,
            transcribe_words,
            lyrics_lines,
            align_lines,
            alpha=self._config.joint_alpha,
            beta=self._config.joint_beta,
            margin_s=self._config.joint_margin_s,
            max_edit_ratio=self._config.joint_max_edit_ratio,
            ytasr_words=ytasr_words,
        )
        # Snapshot the pass-1 placements before windowed re-align mutates them —
        # the baseline an offline pass-1 re-run validates against
        # (output_line_timings holds the final placements).
        joint_stats["pass1_line_timings"] = alignment_capture.output_line_timings(line_objects)
        if dereverb_stats is not None:
            joint_stats["dereverb"] = dereverb_stats
        if self._config.joint_windowed_realign:
            try:
                line_objects = self._realign_windows(
                    ctx,
                    vocal_wav,
                    line_objects,
                    joint_stats,
                    lyrics_lines,
                    align_lines,
                    align_words,
                    transcribe_words,
                    ytasr_words,
                )
            except PipelineCancelled:
                raise
            except Exception:
                logger.exception(
                    "[%s] windowed re-align failed; keeping pass-1 placements", self.name
                )
        return line_objects, align_words, transcribe_words, joint_stats

    @staticmethod
    def _sheet_parens(lyrics_path: Path, origin: str | None) -> list[ParenCue]:
        """The sheet's parenthetical groups, for the origins the keep rule was measured on
        (:data:`backing_vocals.ORIGINS`); none for any other sheet."""
        if origin not in ORIGINS:
            return []
        return sheet_parens(lyrics_path.read_text(encoding="utf-8"))

    def _run_cue_align(
        self,
        ctx: StageContext,
        gate: _Gate,
        display_lines: list[str],
        align_lines: list[str],
        cue_spans: list[tuple[float, float]],
        parens: list[ParenCue],
    ) -> tuple[list[dict], list[dict], dict, np.ndarray | None, dict, tuple[list[str], list[str]]]:
        """Cue-anchored windowed align for SRT songs — uploader cues drive it.

        Takes the transcribe-first de-reverb gate's result, shared with the joint
        route, and hands the (possibly de-reverbed) stem's cue windows to
        :func:`cue_align.align_song`, injecting :meth:`_slice_align` as the
        forced aligner. All the sectioning/offset/re-pace logic lives in the
        library; this method only wires I/O and the audio duration.

        ``parens`` are the sheet's parenthetical groups; the transcript decides which are
        sung, and those join the song's lines (:func:`cue_align.align_song`).

        Returns ``(line_objects, transcribe_words, stats, env, cue_inputs, lines)`` — the
        gate's transcribe words, which the rescue weighs against the cues, the edge snap
        checks a loud start against, and the debug bundle keeps as the song's heard words
        (the reference a movie-subtitle slice
        is checked against), the cue-align telemetry (section count, offset,
        re-pace + de-reverb sub-stats), the aligned stem's envelope (None
        if it can't be decoded), which places the rescue windows' ends here and
        is reused by the edge snap, the rescue's inputs for the bundle
        (:func:`cue_align.align_song`), and the ``(display_lines, align_lines)`` the line
        objects were timed against: the sheet's, plus any backing vocals kept.
        """
        vocal_wav, transcribe_words, dereverb_stats = gate
        try:
            duration: float | None = _wav_duration(vocal_wav)
        except (wave.Error, OSError, EOFError):
            # Unreadable stem: without a clamp the cue windows can't be bounded,
            # so align_song degrades to cue-paced timing rather than crashing.
            logger.warning("[%s] cue-align: vocal duration unreadable; cue-pacing", self.name)
            duration = None
        # None keeps the caption windows for the line rescue; the decode logs why.
        env = decode_env_db(vocal_wav, "cue-align rescue windows")

        slice_counter = itertools.count()

        def slice_align(t0: float, t1: float, text: str, label: str) -> list[dict] | None:
            return self._slice_align(
                ctx, vocal_wav, t0, t1, text, f"cue_slice{next(slice_counter):03d}.wav", label
            )

        # Route the section bar to the processing terminal (where the pipeline
        # logs and the now-suppressed per-slice bars render), not the main
        # stderr. None off-PTY (Windows/no terminal) → tqdm falls back to
        # stderr, and disable=None then auto-hides it off-TTY (tests, daemons).
        pty_fd = ctx.artifacts.get("pty_slave_fd")
        progress_file = _PtyWriter(pty_fd) if pty_fd is not None else None

        def progress(sections):
            return tqdm(
                sections,
                desc="Cue-align sections",
                unit="section",
                file=progress_file,
                disable=None,
            )

        line_objects, stats, cue_inputs, lines = align_song(
            cue_spans,
            display_lines,
            align_lines,
            duration,
            slice_align,
            env=env,
            progress=progress,
            heard_words=transcribe_words,
            parens=parens,
        )
        if dereverb_stats is not None:
            stats["dereverb"] = dereverb_stats
        return line_objects, transcribe_words, stats, env, cue_inputs, lines

    def _ytasr_words(self, ctx: StageContext) -> list[dict] | None:
        """Words from the adopted YouTube ASR caption, for the joint 3rd source.

        The lyrics-fetch stage stashes ``ctx.artifacts["ytasr"]`` only for a
        caption that cleared the quality gates, so this just parses the
        persisted json3. Returns None (absent/unreadable) — the matcher then
        runs plain two-source.
        """
        ref = ctx.artifacts.get("ytasr")
        if not ref:
            return None
        try:
            text = (ctx.song_path.parent / ref["asr_file"]).read_text(encoding="utf-8")
            words, _ = ytasr.parse_json3(text)
            return words or None
        except (OSError, ValueError, KeyError):
            logger.warning("[%s] YTASR json3 unreadable; running two-source", self.name)
            return None

    def _dereverb_gate(self, ctx: StageContext, vocal_wav: Path) -> _Gate:
        """Transcribe-first de-reverb gate: the shared prefix of the audio routes, run once
        per alignment before the route is chosen.

        Transcribe (no refine) on the vocal stem; a reverb-washed stem starves
        transcribe (the one corpus case yields 14.4 wpm vs >= 50.5 everywhere
        else), which guts both joint scoring and windowed re-align. Below
        ``dereverb_yield_wpm`` the stem is de-reverbed and re-transcribed, and
        the dry stem is adopted; any failure keeps the wet stem. The one align
        pass then runs on the final stem.
        """
        logger.info(
            f"[{self.name}] Transcribing (no refine) for joint match: {Path(vocal_wav).name}"
        )
        transcribe_words = _model_call(
            ctx,
            Phase.TRANSCRIBE,
            lambda: self._worker.transcribe_words(
                vocal_path=vocal_wav,
                cancel_event=ctx.cancel.event if ctx.cancel else None,
                refine=False,
            ),
        )
        dereverb_stats: dict | None = None
        yield_wpm = self._transcribe_yield_wpm(transcribe_words, vocal_wav)
        if yield_wpm is not None and yield_wpm < self._config.dereverb_yield_wpm:
            logger.warning(
                "[%s] transcribe yield %.1f wpm < %.1f — vocal stem looks "
                "reverb-washed; retrying on a de-reverbed stem",
                self.name,
                yield_wpm,
                self._config.dereverb_yield_wpm,
            )
            dereverb_stats = {"yield_wpm": round(yield_wpm, 1), "succeeded": False}
            retried = self._dereverb_retry(ctx, vocal_wav)
            if retried is not None:
                vocal_wav, transcribe_words = retried
                retry_wpm = self._transcribe_yield_wpm(transcribe_words, vocal_wav)
                dereverb_stats["succeeded"] = True
                dereverb_stats["retry_yield_wpm"] = (
                    round(retry_wpm, 1) if retry_wpm is not None else None
                )
        # The stem alignment actually ran on — the edge snap must trace
        # this one, not the wet artifact: its release detector is defeated
        # by the reverb tail a de-reverbed stem removes.
        ctx.artifacts["aligned_stem"] = vocal_wav
        return _Gate(vocal_wav, transcribe_words, dereverb_stats)

    def _transcribe_yield_wpm(self, transcribe_words: list[dict], vocal_wav: Path) -> float | None:
        """Whole-stem transcribe yield in words per minute.

        None when the de-reverb retry is unavailable (no stem worker,
        knob disabled) or the stem duration can't be read — the gate
        treats None as "don't retry".
        """
        cfg = self._config
        if self._stem_worker is None or cfg.dereverb_yield_wpm <= 0 or not cfg.dereverb_model_name:
            return None
        try:
            minutes = _wav_duration(vocal_wav) / 60.0
        except (wave.Error, OSError, EOFError):
            return None
        if minutes <= 0:
            return None
        return len(transcribe_words) / minutes

    def _dereverb_retry(
        self,
        ctx: StageContext,
        vocal_wav: Path,
    ) -> tuple[Path, list[dict]] | None:
        """De-reverb the vocal stem and re-transcribe on it.

        Returns ``(dry_vocal_wav, transcribe_words)``, or None to keep the
        wet-stem result — a retry must never fail the song. The single align
        pass runs on whichever stem the gate returns, so no align happens here.
        Cancellation always propagates.
        """
        cancel_event = ctx.cancel.event if ctx.cancel else None
        try:
            dry_wav = self._load_cached_dereverb(ctx)
            if dry_wav is None:
                dry_wav, _reverb_tail = _model_call(
                    ctx,
                    Phase.DEREVERB,
                    lambda: self._stem_worker.separate(
                        wav_path=Path(vocal_wav),
                        output_dir=ctx.tmp_dir,
                        cancel_event=cancel_event,
                        model_name=self._config.dereverb_model_name,
                    ),
                )
                self._persist_dereverb(ctx, dry_wav)
            transcribe_words = _model_call(
                ctx,
                Phase.TRANSCRIBE,
                lambda: self._worker.transcribe_words(
                    vocal_path=dry_wav,
                    cancel_event=cancel_event,
                    refine=False,
                ),
            )
        except PipelineCancelled:
            raise
        except Exception as exc:
            logger.warning(
                "[%s] de-reverb retry failed, keeping wet-stem results: %s",
                self.name,
                exc,
            )
            return None
        return dry_wav, transcribe_words

    def _dereverb_cache_path(self, ctx: StageContext) -> Path:
        """Persisted de-reverb stem location: ``<song>/dereverb/<stem>---dereverb.m4a``.

        Mirrors the ``vocal/<stem>---vocal.m4a`` layout so the regen tool and a
        human can find it the same way.
        """
        return ctx.song_path.parent / "dereverb" / f"{ctx.song_path.stem}---dereverb.m4a"

    def _load_cached_dereverb(self, ctx: StageContext) -> Path | None:
        """Decode the cached de-reverb stem to WAV, or None to separate fresh.

        Returns None when caching is off, no cache exists, or the decode fails
        (a corrupt cache just means we re-separate). Cancellation propagates.
        """
        if not self._config.cache_dereverb_stem:
            return None
        cache = self._dereverb_cache_path(ctx)
        if not cache.is_file():
            return None
        dry_wav = ctx.tmp_dir / f"{ctx.song_path.stem}_dereverb.wav"
        try:
            run_ffmpeg(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "warning",
                    "-y",
                    "-i",
                    str(cache),
                    "-ac",
                    "2",
                    "-ar",
                    "44100",
                    "-sample_fmt",
                    "s16",
                    str(dry_wav),
                ],
                ctx,
                Phase.EXTRACT,
            )
        except PipelineCancelled:
            raise
        except RuntimeError:
            logger.warning("[%s] cached de-reverb stem decode failed; re-separating", self.name)
            return None
        logger.info("[%s] reusing cached de-reverb stem: %s", self.name, cache.name)
        return dry_wav

    def _persist_dereverb(self, ctx: StageContext, dry_wav: Path) -> None:
        """Transcode the dry stem to the de-reverb cache (best-effort).

        Caching failures are logged and swallowed — a missing cache only costs a
        re-separation next time, never the song. Cancellation propagates. Writes
        to ``tmp_dir`` first and moves into place so a cancel can't leave a
        partial m4a at the cache path.
        """
        if not self._config.cache_dereverb_stem:
            return
        cache = self._dereverb_cache_path(ctx)
        tmp_out = ctx.tmp_dir / cache.name
        try:
            run_ffmpeg(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "warning",
                    "-y",
                    "-threads",
                    self._config.ffmpeg_threads,
                    "-i",
                    str(dry_wav),
                    "-c:a",
                    "aac",
                    "-q:a",
                    self._config.aac_quality,
                    str(tmp_out),
                ],
                ctx,
                Phase.TRANSCODE,
            )
            cache.parent.mkdir(exist_ok=True)
            shutil.move(str(tmp_out), str(cache))
        except PipelineCancelled:
            raise
        except (RuntimeError, OSError):
            logger.warning("[%s] failed to cache de-reverb stem: %s", self.name, cache)
            return
        logger.info("[%s] cached de-reverb stem: %s", self.name, cache.name)

    def _realign_windows(
        self,
        ctx: StageContext,
        vocal_wav: Path,
        line_objects: list[dict],
        joint_stats: dict,
        lyrics_lines: list[str],
        align_lines: list[str],
        align_words: list[dict],
        transcribe_words: list[dict],
        ytasr_words: list[dict] | None,
    ) -> list[dict]:
        """Second pass: re-align suspect spans between trusted anchors.

        Per-span failures degrade to the pass-1 placement — a refinement
        must never fail the song. Cancellation always propagates.
        """
        cfg = self._config
        anchors, suspects, ratios = analyze_pass1(
            align_lines,
            line_objects,
            joint_stats,
            transcribe_words,
            margin_s=cfg.joint_margin_s,
            max_edit_ratio=cfg.joint_max_edit_ratio,
        )
        telemetry = {
            "n_anchors": len(anchors),
            "n_suspects": len(suspects),
            "n_spans": 0,
            "n_realigned": 0,
            "n_spans_kept_pass1": 0,
        }
        joint_stats["windowed_realign"] = telemetry
        if not suspects or not anchors:
            # No suspects: nothing to repair. No anchors (transcribe
            # found nothing to corroborate): the lone full-song span
            # would just repeat pass-1 at full GPU cost for no possible
            # gain — new placements need transcribe corroboration.
            logger.info(
                "[%s] windowed re-align skipped: %s",
                self.name,
                "no suspect lines" if not suspects else "no trusted anchors",
            )
            return line_objects

        spans = build_spans(anchors, len(lyrics_lines), _wav_duration(vocal_wav))
        todo = [s for s in spans if span_needs_realign(s, suspects)]
        telemetry["n_spans"] = len(spans)
        telemetry["n_realigned"] = len(todo)
        if not todo:
            return line_objects

        logger.info(
            "[%s] windowed re-align: %d/%d spans have suspect lines (%d anchors, %d suspects)",
            self.name,
            len(todo),
            len(spans),
            len(anchors),
            len(suspects),
        )
        results: list = []
        span_captures: list[dict] = []
        for k, span in enumerate(todo):
            result, span_words = self._realign_one_span(
                ctx, vocal_wav, span, k, lyrics_lines, align_lines, transcribe_words, ytasr_words
            )
            results.append(result)
            # Capture each span's refined align words (absolute song time) so
            # the re-align replays offline via replay_span + merge_spans with
            # no inference. align_words is None when the slice align failed or
            # was skipped — that span kept its pass-1 placement.
            span_captures.append({**span, "align_words": span_words})
        telemetry["spans"] = span_captures
        telemetry["n_spans_kept_pass1"] = sum(1 for r in results if r is None)
        return merge_spans(
            line_objects, todo, results, len(lyrics_lines), align_words, pass1_ratios=ratios
        )

    def _slice_align(
        self,
        ctx: StageContext,
        vocal_wav: Path,
        t0: float,
        t1: float,
        text: str,
        slice_name: str,
        label: str,
    ) -> list[dict] | None:
        """Slice ``[t0, t1]`` from ``vocal_wav``, force-align ``text`` over it,
        and return the words shifted to absolute song time.

        None when the slice align failed — ffmpeg errored or stable-ts gave up
        on a slice it could not align (surfaced as a worker RuntimeError). A
        dead worker restarts on the next job, so it degrades like any other
        failure; the caller carries the affected region. Cancellation
        propagates. Shared by the windowed re-align and cue-align routes.
        """
        slice_path = ctx.tmp_dir / slice_name
        try:
            # -ss/-to as input options: sample-exact for PCM WAV and
            # seeks instead of decoding everything before t0.
            run_ffmpeg(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-ss",
                    f"{t0:.3f}",
                    "-to",
                    f"{t1:.3f}",
                    "-i",
                    str(vocal_wav),
                    str(slice_path),
                ],
                ctx,
                Phase.EXTRACT,
            )
            words = _model_call(
                ctx,
                Phase.ALIGN,
                lambda: self._worker.align_refine(
                    vocal_path=slice_path,
                    lyrics_text=text,
                    cancel_event=ctx.cancel.event if ctx.cancel else None,
                    quiet=True,
                ),
            )
        except PipelineCancelled:
            raise
        except Exception as exc:
            logger.warning("[%s] %s slice-align failed, degrading: %s", self.name, label, exc)
            return None
        finally:
            slice_path.unlink(missing_ok=True)
        for w in words:
            w["start"] += t0
            w["end"] += t0
        return words

    def _realign_one_span(
        self,
        ctx: StageContext,
        vocal_wav: Path,
        span: dict,
        span_idx: int,
        lyrics_lines: list[str],
        align_lines: list[str],
        transcribe_words: list[dict],
        ytasr_words: list[dict] | None,
    ) -> tuple[tuple[dict[int, dict], dict[int, str]] | None, list[dict] | None]:
        """Slice + re-align one span.

        Returns ``(replay_result, span_words)``. ``replay_result`` is None
        when the span keeps pass-1 (nothing alignable, or the slice align
        failed). ``span_words`` is the slice's refined align words shifted
        to absolute song time — captured for offline replay — or None
        whenever no inference ran for the span.
        """
        sub_lines = span_align_lines(span, align_lines)
        if sub_lines is None:
            return None, None
        words = self._slice_align(
            ctx,
            vocal_wav,
            span["t0"],
            span["t1"],
            "\n".join(sub_lines),
            f"realign_span{span_idx:02d}.wav",
            f"span L{span['lid_lo']}-{span['lid_hi']}",
        )
        if words is None:
            return None, None
        replay_result = replay_span(
            span,
            words,
            transcribe_words,
            lyrics_lines,
            align_lines,
            alpha=self._config.joint_alpha,
            margin_s=self._config.joint_margin_s,
            max_edit_ratio=self._config.joint_max_edit_ratio,
            beta=self._config.joint_beta,
            ytasr_words=ytasr_words,
        )
        return replay_result, words


# ---------------------------------------------------------------------------
# Pipeline call wrapper
# ---------------------------------------------------------------------------


def _check_cancelled(ctx) -> None:
    """Raise PipelineCancelled before work a cancel cannot interrupt (a model swap)."""
    if ctx.cancel is not None:
        ctx.cancel.check_cancelled()


def _model_call(ctx, phase: Phase, fn):
    """Wrap a single model call in an activity scope (or run it bare
    when ctx.cancel is None).  Translates both workers' cancellation
    exceptions to PipelineCancelled so the orchestrator only needs to
    catch one exception type.
    """
    if ctx.cancel is None:
        return fn()
    cancel_event = ctx.cancel.event
    try:
        with ctx.cancel.activity(phase, SetEvent(cancel_event)):
            return fn()
    except (AlignmentCancelledError, WorkerCancelledError):
        raise PipelineCancelled(phase)


def _wav_duration(path: Path) -> float:
    """Duration in seconds from the WAV header.

    Both vocal-WAV producers (load_vocal's ffmpeg decode and the stem
    separator) emit 16-bit PCM, which the stdlib reader handles; an
    exotic format raises wave.Error, which the caller's degrade-to-pass-1
    guard absorbs.
    """
    with wave.open(str(path)) as wav:
        return wav.getnframes() / wav.getframerate()


def _find_youtube_srt_path(song_path: Path) -> Path | None:
    """Return the YouTube-supplied SRT for ``song_path`` if one exists.

    Mirrors the discovery logic in
    :meth:`pikaraoke.pipeline.stages.lyrics_fetch.LyricsFetchStage._find_srt`
    so both stages agree on which file represents the YT captions.
    """
    subs = song_path.parent / "subtitles"
    for name in (f"{song_path.stem}.en.srt", f"{song_path.stem}.srt"):
        candidate = subs / name
        if candidate.is_file() and not is_generated(candidate):
            return candidate
    return None


def generate_ass(line_objects: list[dict], cfg: PipelineConfig) -> str:
    """Build .ass content from line objects using the single Karaoke style."""
    styles_block = (
        f"Style: Karaoke,{cfg.font_name},{cfg.font_size},"
        f"{cfg.primary_color},{cfg.secondary_color},"
        f"{cfg.outline_color},{cfg.back_color},"
        f"0,0,0,0,100,100,0,0,1,"
        f"{cfg.outline_width},{cfg.shadow_offset},2,"
        f"{cfg.margin_left},{cfg.margin_right},{cfg.margin_vertical},1\n"
    )

    header = (
        f"[Script Info]\n"
        f"Title: Karaoke Subtitles\n"
        f"ScriptType: v4.00+\n"
        f"PlayResX: 1920\n"
        f"PlayResY: 1080\n"
        f"Timer: 100.0000\n"
        f"\n"
        f"[V4+ Styles]\n"
        f"Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        f"OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        f"ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        f"Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"{styles_block}"
        f"\n"
        f"[Events]\n"
        f"Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    events = []
    for line_obj in line_objects:
        words = line_obj["words"]
        if not words:
            continue

        # Pad the event window around the sung word boundaries
        event_start = max(0.0, words[0]["start"] - cfg.line_lead_in_cs / 100.0)
        event_end = words[-1]["end"] + cfg.line_lead_out_cs / 100.0
        if line_obj.get("cjk"):
            karaoke_text = _cjk_karaoke_text(words, event_start, cfg)
        else:
            karaoke_text = _spaced_karaoke_text(words, event_start)
        events.append(
            f"Dialogue: 0,{_seconds_to_ass_time(event_start)},"
            f"{_seconds_to_ass_time(event_end)},Karaoke,,0,0,0,,{karaoke_text}"
        )

    return header + "\n".join(events) + "\n"


def _spaced_karaoke_text(words: list[dict], event_start: float) -> str:
    """Words joined by spaces, each swept for at least 10 cs."""
    # Karaoke cursor starts at the event start time.
    prev_end = event_start
    parts = []
    for i, word_data in enumerate(words):
        word_dur_cs = max(10, round((word_data["end"] - word_data["start"]) * 100))

        # Silent cursor advance through any gap before this word.
        gap_cs = max(0, round((word_data["start"] - prev_end) * 100))
        if gap_cs > 0:
            parts.append(f"{{\\k{gap_cs}}}")

        # \kf = left-to-right fill sweep over word_dur_cs centiseconds
        parts.append(f"{{\\kf{word_dur_cs}}}{word_data['word']}")
        prev_end = word_data["end"]

        if i < len(words) - 1:
            parts.append(" ")
    return "".join(parts)


def _cjk_karaoke_text(words: list[dict], event_start: float, cfg: PipelineConfig) -> str:
    """A Chinese line: words as the sheet wrote them (no added spaces), one row, exact sweeps.

    Each sweep is the difference of rounded absolute times, so the line's sum cannot drift, and
    nothing floors it: a CTC character is often shorter than 10 cs and the floor would push every
    later character late.
    """
    cursor_cs = round(event_start * 100)
    parts = []
    for word_data in words:
        start_cs = round(word_data["start"] * 100)
        end_cs = round(word_data["end"] * 100)
        if start_cs > cursor_cs:
            parts.append(f"{{\\k{start_cs - cursor_cs}}}")
        parts.append(f"{{\\kf{end_cs - start_cs}}}{word_data['word']}")
        cursor_cs = end_cs
    return _one_row_scale(words, cfg) + "".join(parts)


def _one_row_scale(words: list[dict], cfg: PipelineConfig) -> str:
    """A scale tag that shrinks a line wider than the frame at playback size to one row, or "".

    A scale tag, not ``\\fs``, so the shrink stays relative to whatever size playback sets.
    """
    room = 1920 - cfg.margin_left - cfg.margin_right
    width = text_width("".join(w["word"] for w in words), KARAOKE_PLAYBACK_PX, W_BOLD)
    if width <= room:
        return ""
    percent = int(100 * room // width)
    return f"{{\\fscx{percent}\\fscy{percent}}}"


def _seconds_to_ass_time(seconds: float) -> str:
    """Convert seconds to ASS timestamp format: H:MM:SS.cc (centiseconds)."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int((seconds % 1) * 100)  # centiseconds
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"
