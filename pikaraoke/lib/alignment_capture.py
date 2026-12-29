"""Debug capture for offline tuning of lyric-alignment knobs.

Writes one JSON bundle per processed song into ``alignment_debug/`` next
to the ``karaoke/`` and ``subtitles/`` dirs. The bundle preserves the
exact matcher inputs (whisper word list + lyric lines) plus the knob
values and per-pass telemetry that came out of the run.

Why save the inputs verbatim: with them, either matcher can be re-run
offline at any future knob values to recompute stats — without paying
for whisper again. Stats alone would let us evaluate the as-run config
but not search neighboring knob values.

Schema version is bumped whenever a field is renamed/removed. New
optional fields don't bump the version.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from pikaraoke.lib.version_pin import clear_pin

logger = logging.getLogger(__name__)


# v13: first words off the previous line's held note (lib/held_note_onsets.py). A
#     milestone bump (run-affecting) -- no field renamed or removed, but
#     output_line_timings move, so regen treats v12 bundles as stale:
#   - on the joint and cue-align routes, a line of two or more words with word 2
#     at least 0.8 s in, starting on the previous line's end or while its voice
#     still runs on, has its first word moved later, to the transcriber's time
#     for it (a move under 0.5 s is not made). Where that time is missing or far
#     from word 2, the word is guessed from the strongest change of sound short
#     of word 2: only a change 1.0 s or more in counts, the word goes 0.25 s
#     before it, and there is no guess on a line in heard_snaps, one starting
#     over 0.15 s before the previous line's end, or one whose first word was
#     heard over 0.25 s before the line. Left alone: a line whose word 2 has
#     guessed timing (filled lines and interpolated words, on either route);
#     after lines without words, only a start on the previous line's end counts,
#     not its voice running on.
#   - the end snap runs after it, so the previous line's last word now stretches
#     into the room the move opened.
#     Additive fields (no bump of their own): joint_stats.edge_snap.onset gains
#     n_held_moved and held_moves (line_id, shift_s past the start the other
#     onset moves left, and by: "heard" or "sound"). A line can be in held_moves
#     and in snaps or heard_snaps, whose invariants still hold. The Chinese route
#     does not run it (ctc.onset_snap is unchanged).
# v12: loud-start onset exit (plans/onset-loud-start.md). A milestone bump
#     (run-affecting) -- no field renamed or removed, but output_line_timings
#     move, so regen treats v11 bundles as stale:
#   - the onset snap moves a line it took as on time (a loud start) when the
#     transcriber heard the line's first word within 0.25 s of a later rise and
#     did not also hear it earlier in the line. A line timed from the heard
#     words (source "transcribe") never takes the exit.
#     Additive fields (no bump of their own): joint_stats.edge_snap.onset gains
#     n_heard_snapped, heard_snaps (line_id and shift_s per move, shaped like
#     snaps) and n_heard_earlier (lines the guard kept). These moves are not
#     counted in n_snapped or n_fired, so n_fired == n_snapped + n_no_rise +
#     n_below_min_shift still holds.
# Additive since v11 (no bump -- additions only):
#   - ctc: Chinese songs only (pipeline_decisions.method_used == "ctc"; None on
#     the other routes, absent from earlier bundles). The character-CTC run:
#     ``language``, ``repo``, ``revision`` of the model, ``unit_count``,
#     ``untimed_count`` (units the model had no token for), ``long_sweeps``
#     (``line``, ``unit``, ``gap`` after the onset snap), ``unshown_lines``
#     (0-based lines with no unit, so never on screen), ``onset_snap``
#     (``n_snapped``, ``snaps``) and ``units``: each unit's [start, end, score] as
#     the model gave it (score: the mean probability of its tokens, 0-1; bundles
#     from before the score hold two values), null where untimed. Bumping the version would mark every
#     song behind, so this is not a milestone bump.
#   - cue_inputs: cue-align runs only (None on the other routes, absent from
#     earlier bundles). What the per-line rescue consumed, so it and the edge
#     snaps re-run offline without whisper: ``spans``, the [start, end] cue
#     spans the rescue was given (offset-shifted when the song re-sectioned);
#     ``sections``, the line objects (line_id/text/words/start/end/source) the
#     section align produced before any rescue; ``realigns``, one {line_id, w0, w1, words} per one-line
#     re-align in call order, ``words`` the aligner's raw result at absolute
#     song time, null when the align failed. When backing vocals were kept (line
#     ids are the song's new ones): ``spans`` and ``sections`` hold
#     the added lines too, an added line with no words; ``rescue_offset``, the
#     display lead the rescue was given (today's lines' lead, exact float) so
#     an offline replay passes it back to ``repace_bad_lines(offset=)``, and
#     the ids of the added lines to ``added_lines=`` (read from
#     ``joint_stats.backing.old_line_ids``, the entries that are null), and of
#     those the ones whose kept ``groups`` are all ``edited`` to
#     ``edited_lines=``.
#   - joint_stats.backing: cue-align runs whose sheet has parenthetical groups
#     and whose transcript judged them. ``groups``, one per group: ``cue``
#     (the cue's place in the sheet), ``group``, ``kind`` (inline / paren_only),
#     ``verdict`` (heard, vocable, consistency, edited, quote, not_heard,
#     unplaced, overlap), ``share``, and for a kept group its ``line_id`` and ``tokens``
#     [first, end) in that line's words: its align tokens less those that
#     normalise to nothing, a lone "-" or "," (null for a dropped one). With a
#     keep: ``old_line_ids``, each line's id before the keep (null for an added
#     line), and ``aligned_sections``, the [lid_lo, lid_hi] of each section
#     sent back to the aligner. The bundle's ``lyrics.lines`` and ``align_lines``
#     are then the song's lines with the kept groups in, not the sheet's.
# v11: interior-pause end repair (plans/edge-snap-coverage-accuracy.md
#     Phase 6). A milestone bump (run-affecting) -- no field renamed or
#     removed, but output_line_timings move, so regen treats v10 bundles as
#     stale:
#   - the end snap repairs every voiced run in a line, not only the
#     line-final one. A word before an intra-line pause is clipped the same
#     way a line-final word is, and a pause is the one place inside a line
#     where the envelope can see a release. An interior run extends toward
#     the next run's first word; only the last run extends toward the next
#     line's.
#     Additive fields (no bump of their own): joint_stats.edge_snap.end
#     gains n_runs, and its extend records gain word_idx (the run-final word
#     the record belongs to). The n_fired == n_extended + n_below_min_shift
#     invariant now counts per run, not per line.
# v10: edge-snap coverage/accuracy pass (plans/edge-snap-coverage-accuracy.md
#     Phases 1-5.1) plus lyric-text normalization ahead of the aligner. A
#     milestone bump (run-affecting) -- no field renamed or removed, but
#     output_line_timings move, so regen treats v9 bundles as stale:
#   - the snap now gates onsets on a floor-level reference too, rejects rises
#     truncated by the stem end, carries one-word lines through both edges
#     (own-span percentile reference), includes a substantial word 1 in the
#     end-path reference, and drops the continuity shortcut on one-word
#     onsets.
#   - SRT captions typed in all caps are recased (caption text is both the
#     aligner input and the karaoke word text), lyric-site watermark letters
#     are folded, and a Genius wrap join is kept only when its delimiter
#     balances.
#     Additive fields that shipped with the snap phases (no bump of their
#     own): joint_stats.edge_snap.onset gains n_low_ref, n_fired, n_no_rise,
#     n_below_min_shift, n_undetectable, n_single_word (invariant n_fired ==
#     n_snapped + n_no_rise + n_below_min_shift); joint_stats.edge_snap.end
#     gains n_below_min_shift and n_single_word (invariant n_fired ==
#     n_extended + n_below_min_shift). A one-word line's records are not
#     tagged; join line_id against output_line_timings[].n_words.
# v9: LRCLIB gated fill (E1) shipped to production -- plans/
#     lrclib-fill-absence-study.md Phase L4 verdict, wired by plans/
#     lrclib-fill-production-wiring.md. A milestone bump (run-affecting on
#     genius-origin songs with an available LRCLIB variant): matcher-unplaced
#     lines may now render, filled at LRCLIB-cue-plus-offset times. Added:
#   - lyrics.lrclib: for genius-origin songs, the LRCLIB variant read for
#     fill this run -- {lrc_file (relative path to the persisted <song>/
#     lyrics/<stem>.lrc), trackName, artistName, albumName, duration, id}
#     (reconstructed from the .lrc's own header tags, not the search
#     response -- absent fields the header didn't carry are simply missing).
#     Present only when a .lrc was on disk to read; distinct in shape from
#     the v5-era field of the same name (removed in v7), which carried the
#     raw search response instead.
#   - joint_stats.lrclib_fill: the fill planner's stats (see
#     pikaraoke.lib.lrclib_fill.plan_fills) -- n_cues_mapped, arm_a,
#     slope_fit, eligible, reason, n_candidates, fills, filled_lids. Present
#     only when planning ran (joint route, knob on, a .lrc was on disk).
#   - config_snapshot.lrclib_fill: the knob's value this run.
# v8: line-end snap shipped alongside the line-onset snap. A milestone bump
#     (run-affecting) — output_line_timings now carry extended line-final word
#     ends on ~1/4 of lines, so regen treats v7 bundles as stale. Renamed:
#     joint_stats.onset_snap -> joint_stats.edge_snap, reshaped from the flat
#     onset-snap stats to {onset: <onset-snap stats>, end: <end-snap stats>}.
# v7: YouTube ASR promoted from a timing prior to the joint matcher's third
#     candidate source; all timing-prior post-processing removed. A milestone
#     bump (run-affecting) — regen treats v6 bundles as stale and reprocesses.
#     Removed fields: joint_stats.{srt_prior, lrclib_prior}, lyrics.lrclib, and
#     config_snapshot.{joint_srt_prior, joint_lrclib_prior}. Added:
#   - lyrics.ytasr: for txt-sourced songs whose YouTube ASR caption was adopted
#     — {asr_file (relative path to the persisted <song>/subtitles/
#     <stem>.en.asr.json3), n_words, wpm}.
#   - config_snapshot.joint_beta: the YTASR agreement weight, symmetric to
#     joint_alpha.
#   - joint_stats gains the third-source counts the matcher emits
#     (n_ytasr_words, n_ytasr_candidates, ytasr_won) on adopted-caption runs.
# v6: walk and tiling matchers removed — the joint matcher is the sole
#     alignment path. Removed fields: walk_stats, tiling_stats (top-level),
#     and config.match_method / config.align_failure_escalation /
#     config.collapse_escalation_threshold from config_snapshot, plus
#     pipeline_decisions.align_check_fail_ratio / collapse_ratio /
#     escalated_to_tiling / escalation_trigger. joint_stats is now always
#     present on alignment-mode captures.
#     Also closes the offline-replay gaps for the post-pass-1 stages — with
#     these the whole alignment pipeline replays from the bundle alone, no
#     inference and no user input. Added:
#   - joint_stats.pass1_line_timings: line timings (line_id/start/end/
#     n_words, the shape of top-level output_line_timings) snapshotted
#     right after the pass-1 joint DP — before windowed re-align and the
#     timing priors mutate the placements. The baseline an offline pass-1
#     re-run validates against; output_line_timings holds the FINAL
#     (post-realign, post-prior) placements, which diverge whenever either
#     ran.
#   - joint_stats.windowed_realign.spans: per-span replay inputs so the
#     windowed re-align replays offline with no inference. One entry per
#     re-aligned span, in merge order: the span geometry (lid_lo/lid_hi/
#     anchor_lo/anchor_hi/t0/t1) plus align_words — the slice's refined
#     align words shifted to absolute song time, or null when the slice
#     align failed/was skipped (span kept pass-1). Feed each through
#     windowed_realign.replay_span + merge_spans (with top-level words/
#     transcribe_words) to reproduce the merged placements.
#   - joint_stats.{srt_prior,lrclib_prior}.cue_spans_by_line: the offset-
#     uncorrected per-line cue spans the prior actually consumed, keyed by
#     line id (string), values [start, end] in seconds. Makes the prior
#     replayable from the bundle alone — no re-reading the SRT/.lrc, no
#     re-running cue cleaning.
#   - lyrics.genius: for genius-origin songs, the chosen Genius identity —
#     {id, title, artist}. Lets a regen re-fetch the lyrics / re-query LRCLIB
#     deterministically instead of re-prompting for an artist-title search.
#     Absent on songs from other origins and on bundles written before this
#     field shipped.
# v5: LRCLIB timing prior shipped to production. A milestone bump even
#     though the changes are additive — it marks the first run-affecting
#     matcher change since v4. Added:
#   - lyrics.lrclib: for txt-sourced songs, the chosen LRCLIB variant —
#     {lrc_file (relative path to the persisted <song>/lyrics/<stem>.lrc),
#     record (the specific search result: id/trackName/artistName/albumName/
#     duration), query}.
#   - joint_stats.lrclib_prior: the prior's per-song stats, parallel to
#     joint_stats.srt_prior. On a successful apply: offset_s/mad_s/
#     n_anchors_fit/n_snapped/n_filled (+ snapped/filled line ids). On
#     bail-out: only n_anchors_fit + bailed (the reason), same shape as
#     srt_prior.
#   - media_duration_s: source media duration (ffprobe), the LRCLIB
#     selection tiebreak and a drift-aware-eval input.
#   - config_snapshot now records the joint/prior knobs that shape output:
#     joint_alpha, joint_margin_s, joint_max_edit_ratio, joint_srt_prior,
#     joint_lrclib_prior.
# Additive since v4 (no bump — additions only):
#   - joint_stats: stats dict from the joint matcher
#     (lib/joint_match.py:match_words_to_lines_joint_with_stats), captured
#     when pipeline_decisions.method_used == "joint".
#   - transcribe_words: the transcribe word list the joint matcher consumed
#     alongside the align words (top-level ``words`` field continues to
#     hold the align/refine words on joint runs). Both sources are saved
#     verbatim so the joint matcher can be re-run at future α values
#     without paying for whisper. Cue-align runs save the words the de-reverb
#     gate transcribed too: the heard words the cue rescue weighs against the
#     cues (a replay needs them), the edge snap checks a loud start against, and
#     a movie-subtitle slice is checked against. Bundles from before hold None.
# v4: tiling scores are raw matched-token counts (n - dist), not
#     normalized ratios. Previously score in [0, 1]; now score in [0, n].
#     Affects tiling_stats.selected_windows[].score,
#     tiling_stats.per_unit_best_score[], tiling_stats.selected_score_sum.
# v3: added output_line_timings, walk_stats.empty_line_reasons,
#     lyrics.origin, full config.whisper snapshot.
# v2: added tiling per-unit fields (units, zero_candidate_unit_ids,
#     anchor_recovered_unit_ids, selected_windows replacing window_widths).
# v1: initial.
SCHEMA_VERSION = 13


def build_bundle(
    *,
    song_stem: str,
    config_snapshot: dict[str, Any],
    lyrics: dict[str, Any],
    pipeline_decisions: dict[str, Any],
    words: list[dict] | None,
    words_source: str | None,
    output_summary: dict[str, Any],
    output_line_timings: list[dict],
    ground_truth_refs: dict[str, Any],
    joint_stats: dict | None = None,
    cue_inputs: dict | None = None,
    transcribe_words: list[dict] | None = None,
    ctc: dict | None = None,
    media_duration_s: float | None = None,
) -> dict[str, Any]:
    """Assemble the capture dict. Pure — no I/O.

    Returns a JSON-serialisable dict; the caller writes it.
    """
    return {
        "schema_version": SCHEMA_VERSION,
        "song_stem": song_stem,
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": config_snapshot,
        "lyrics": lyrics,
        "media_duration_s": media_duration_s,
        "pipeline_decisions": pipeline_decisions,
        "words": words or [],
        "words_source": words_source,
        "joint_stats": joint_stats,
        "cue_inputs": cue_inputs,
        "transcribe_words": transcribe_words,
        "ctc": ctc,
        "output_summary": output_summary,
        "output_line_timings": output_line_timings,
        "ground_truth_refs": ground_truth_refs,
    }


def _json_default(obj: Any) -> Any:
    """Coerce the numpy scalars/arrays the matcher stack leaks into the bundle.

    Word timings come off stable-ts as ``np.float64`` and propagate into every
    derived stat (a fitted offset's ``np.bool_``, line start/end floats). The
    default JSON encoder rejects those, so a stray numpy value would sink the
    best-effort capture write; ``.item()``/``.tolist()`` land native types.
    """
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def write_bundle(song_path: Path, bundle: dict[str, Any]) -> Path:
    """Write the bundle to ``<song_dir>/alignment_debug/<stem>.json``.

    Returns the written path. Overwrites any existing capture for this
    song so re-processing always reflects the latest run.
    """
    debug_dir = song_path.parent / "alignment_debug"
    debug_dir.mkdir(exist_ok=True)
    out = debug_dir / f"{song_path.stem}.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False, default=_json_default),
        encoding="utf-8",
    )
    tmp.replace(out)
    clear_pin(song_path.parent, song_path.stem)  # a new bundle is no longer the restored version
    return out


def output_line_timings(line_objects: list[dict]) -> list[dict]:
    """Per-line start/end the matcher emitted, for offline comparison
    against an independent reference (e.g. a non-circular YouTube SRT).

    Joint line_objects carry an explicit ``line_id`` field; the fallback
    to positional index keeps this robust to any line-object shape.
    """
    out: list[dict] = []
    for idx, obj in enumerate(line_objects):
        out.append(
            {
                "line_id": obj.get("line_id", idx),
                "start": obj.get("start"),
                "end": obj.get("end"),
                "n_words": len(obj.get("words", [])),
            }
        )
    return out


def summarize_line_objects(line_objects: list[dict]) -> dict[str, Any]:
    """Cheap aggregate summary of the final line_objects."""
    sung = [o for o in line_objects if o.get("words")]
    summary: dict[str, Any] = {
        "line_count": len(line_objects),
        "lines_with_words": len(sung),
        "first_line_start": sung[0]["start"] if sung else None,
        "last_line_end": sung[-1]["end"] if sung else None,
    }
    if sung:
        word_counts = sorted(len(o["words"]) for o in sung)
        summary["median_words_per_sung_line"] = word_counts[len(word_counts) // 2]
    else:
        summary["median_words_per_sung_line"] = None
    return summary
