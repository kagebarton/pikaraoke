"""Cue-anchored windowed alignment: word timings from trusted SRT line cues.

The production path for SRT songs (the joint matcher handles txt/genius).
The SRT already solves the matcher's job -- line -> time, 1:1 -- so this path
never places lines from audio. It only derives per-word timing *within* the
trusted cue structure, which makes the global-placement artifacts (candidate
straddle, repeat pile-up, slow-crawl) structurally impossible rather than
something to patch.

Pipeline-agnostic by design: every function here is pure. :func:`align_song`
is the driver, but all GPU/ffmpeg I/O is injected as its ``slice_align``
callable, so the caller owns the audio. ``LyricAlignStage`` routes SRT songs
here, injecting its forced aligner; the module emits the same ``line_objects``
shape the existing ASS/SRT generators consume.

Approach:

1. Group consecutive cues into *sections* split at real phrase gaps
   (:func:`segment_by_gaps`), so every section boundary falls in silence.
   Aligning a contiguous phrase as one slice means forced alignment never
   clips a sung word at a slice edge and never bleeds one line's words onto a
   neighbour's audio -- both are window-edge faults that vanish when the edges
   sit in silence.
2. Force-align each section's joined text once (driver), then split the
   returned words back to lines (:func:`split_section_to_lines`). The aligner
   drops words it could not time (``remove_instant_words``), so the split is a
   monotone assignment (:func:`_match_words_to_tokens`): maximise matched
   words, break ties by closeness to each token's cue-expected time. Text
   equality alone would let one unmatchable word stall the scan and let a
   dropped repeated line steal its twin's words; the time tiebreak uses the
   trusted cue structure to prevent both.
3. Rescue the lines the align could not cover (:func:`repace_bad_lines`): the
   per-song display lead is fit from the cleanly-aligned lines
   (:func:`fit_offset`), each bad line gets one narrow per-line align attempt
   over its offset-corrected cue window (the injected ``realign``), and only
   if that also fails is it re-built with paced words across the window. The
   transcriber's words outrank the cue here: a line they confirm is kept where
   it sits, and a line heard far from its cue is first looked for where it was
   heard. A line missing only some of its words, or holding words the aligner left
   zero-length, is rescued too: the re-align replaces it only if it times more
   of them, and any word still missing is shown with guessed timing at the
   line's own pace -- a lyric word is never dropped from the screen. Captions
   often end before the singing does, so given the vocal stem's envelope a
   rescue window runs out to where that line's singing stops, and the aligner
   finds a held tail itself. Only bad, partial or crammed lines are touched,
   so a sloppy offset never degrades a good one. The driver also
   re-sections the whole song on offset-shifted cues when the fitted lead
   exceeds the slice pad -- past that, every section window provably clips its
   leading words.
4. Backing vocals ("(oh, oh)" in a caption or LRC sheet) the transcriber heard, and every
   one in an edited sheet, join the song's lines after the first pass
   (:func:`pikaraoke.lib.backing_vocals.judge`):
   the words of an inline group go into their line and its section is aligned again,
   and a cue that is only a group becomes a line with no words, which the rescue times
   as it times any line the section align could not.
"""

import copy
import logging
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from statistics import median

import numpy as np

from pikaraoke.lib.backing_vocals import Backed, Verdict, judge, with_backing
from pikaraoke.lib.heard_lines import HeardLine, confirms, heard_lines, runs_heard
from pikaraoke.lib.joint_match import _tokenise_lines
from pikaraoke.lib.onset_snap import HOP_S, MIN_REF_DB, SUSTAIN_NEAR_DB, _sung_level_ref
from pikaraoke.lib.srt_cues import ParenCue
from pikaraoke.lib.token_align import (
    INSTANT_WORD_DUR_S,
    MIN_LINE_COVERAGE,
    _normalize_token,
    _token_expected_times,
    match_words_to_tokens,
)

logger = logging.getLogger(__name__)

# Silent gap to the next cue, above which a section boundary is cut. Karaoke
# lines run back-to-back (<0.5 s apart); a breath/phrase gap is ~1-2 s. Cutting
# here puts every section edge in silence, so the slice never bisects a sung
# word.
SECTION_GAP_S = 1.5

# How far a section's slice extends into the flanking silence so the first/last
# sung word is never clipped. Clamped to the gap midpoint (below) so adjacent
# sections never claim the same audio.
SECTION_PAD_S = 0.75

# A section's raw cue-to-cue span (before padding) is capped to this. Most
# songs' gaps already fall under SECTION_GAP_S, but some SRTs caption
# continuously with no gap at all (Phase 5a corpus survey: 2/16 SRT songs
# collapse to one 170-220 s section) -- an oversized single slice is the same
# whole-song-drift risk segment_by_gaps exists to prevent, just triggered by
# dense authoring instead of a missing gap. A section over the cap is split at
# its widest internal gap even though that gap is by definition under
# SECTION_GAP_S: a boundary outside true silence still beats none, and the
# pad/clamp/repace machinery already bounds the damage from an imperfect one.
MAX_SECTION_DUR_S = 60.0

# A single aligned word's sweep is capped to this, anchored at its start, so a
# held note or a mis-stretched edge word cannot crawl. Set above the legit slow
# line band (corpus crawls are >=1.9 s/word, legit lines <=1.3 s/word -- see
# plans/alignment-crawl-overlap-fixes.md) and well under the ~1.3 s crawl
# perception threshold's safety margin, so real durations pass through.
MAX_WORD_DUR_S = 1.5

# An internal silent gap wider than this between two consecutive words of one
# line is the forced-align drift signature (the aligner lost sync mid-section
# and parked the rest). Such a line is re-paced from its cue. Set tighter than
# the driver's report flag (3 s) so drift is repaired before it is report-worthy
# and well above any legitimate within-line breath.
DRIFT_GAP_S = 2.0

# A line that is mostly words shorter than INSTANT_WORD_DUR_S has a broken sweep
# and is re-paced from its cue.
MAX_INSTANT_FRACTION = 0.5

# Fewer cleanly-aligned lines than this and the per-song display-lead median is
# not robust; fall back to a zero offset (raw cue times -- an uploader SRT's
# lead is small, so re-pacing on raw cues still beats leaving a line drifted).
CUE_MIN_ANCHORS = 4

# A wide internal word-gap is exonerated (a legit long mid-line pause, not
# drift) only when the whole line still sits inside its offset-corrected cue
# span, within this slack. Kept under SECTION_PAD_S so a tail parked at a
# slice edge (cue end + pad) is never mistaken for a covered pause.
PAUSE_SLACK_S = 0.5

# A rescued line's window end follows the vocal stem's volume where an envelope is
# given. A caption often ends before the singing does (a held note, a line timed
# short); the aligner can only time words it is handed, so a window ending at the
# caption drops the tail of the line. The end therefore moves out to where the
# line's singing stops, never in, and the start stays on the caption: cue starts
# are the trusted times. Section windows are not widened: that changes how the
# aligner spreads words over the whole section, not only the held tail. The search
# for the stop begins this far before the caption's end, so a release that began
# just before it is measured whole rather than mistaken for a short pause.
EDGE_SEARCH_SLACK_S = 0.5

# A frame is quiet when it sits this far below the louder neighbouring line's
# sung level (the same distance onset_snap uses to call a note still sustained),
# so reverb decaying off a held note counts as quiet but a sung word does not.
QUIET_DIP_DB = SUSTAIN_NEAR_DB

# The singing has stopped when the quiet running into the next caption is this long.
# Pauses inside a line held past its caption run to ~0.5 s (Baby One More Time,
# Stronger), though a breath before its last words can be longer (Incomplete: 0.9 s);
# a line that is not quiet this long before the next caption sang straight into it.
# The quiet may end up to EDGE_SEARCH_SLACK_S before that caption: the next line's
# singer often comes in that early.
RELEASE_QUIET_S = 0.75

# A louder blip shorter than this (a click, a breath) does not split a quiet stretch.
QUIET_BLIP_S = 0.1

# A line's singing runs on at most this far past its caption. Vocals that go on
# longer without a pause are not its tail (an uncaptioned part, ad-libs over a
# break), so that end keeps the caption rule. No line in the library that drops
# words sings more than 3.7 s past its caption. The song's last line is exempt:
# nothing follows it, and final notes are held longest.
MAX_HOLD_S = 4.0

# Captions overlapping by more than this are sung over each other (a duet, a backing
# line), so one line may start before the other ends. Smaller overlaps are display
# timing: movie subtitles run 0.1-0.3 s into the next; duets overlap 1.9-4.7 s.
DUET_OVERLAP_S = 1.0

# A line the transcriber heard this far or more from where its cue puts it is looked for
# where it was heard. Past caption jitter (a clean line is trusted up to
# :data:`PAUSE_SLACK_S` plus authoring jitter), short of a whole repeat period.
HEARD_SHIFT_S = 1.5

# An unsure line (:meth:`_Rescue.is_unsure`) is replaced only by a re-align whose score is
# higher by at least this much.
SURER_BY = 0.05

SOURCE = "cue_align"
# Provenance for a line whose timing came from the cue re-pace fallback rather
# than the audio align (mirrors the SRT prior's "filled" tag).
SOURCE_FILL = "cue_align_fill"
# Provenance for a bad line recovered by a narrow per-line re-align over its
# offset-corrected cue window -- real audio timing, unlike SOURCE_FILL. A backing-vocal
# line added to the song (a caption cue of only "(oh, oh)") is timed by this retry too, so
# it carries the tag.
SOURCE_REALIGN = "cue_align_line"


@dataclass(frozen=True)
class Section:
    """A contiguous run of lines plus the audio window to align them in.

    ``lid_lo``/``lid_hi`` are inclusive line ids; ``t0``/``t1`` is the slice
    window in seconds (already padded into the flanking silence).
    """

    lid_lo: int
    lid_hi: int
    t0: float
    t1: float

    @property
    def line_ids(self) -> range:
        return range(self.lid_lo, self.lid_hi + 1)


def _widest_internal_gap(lo: int, hi: int, cue_spans: list[tuple[float, float]]) -> int:
    """Index ``i`` (``lo <= i < hi``) of the widest gap between cues ``i``/``i+1``.

    The caller has already established this section needs a split; ties break
    toward the gap nearest the section's time midpoint, for the most even cut.
    Gaps can be negative (stacked duet cues overlap, to about -5 s in this
    corpus), so the argmax runs over the raw values with no sentinel floor.
    """
    mid = (cue_spans[lo][0] + cue_spans[hi][1]) / 2
    return max(
        range(lo, hi),
        key=lambda i: (
            cue_spans[i + 1][0] - cue_spans[i][1],
            -abs((cue_spans[i][1] + cue_spans[i + 1][0]) / 2 - mid),
        ),
    )


def _split_oversized(
    lo: int, hi: int, cue_spans: list[tuple[float, float]], max_dur_s: float
) -> list[int]:
    """Line ids that must start a new section to keep every raw span under ``max_dur_s``.

    Recurses on both halves after each cut -- an uneven split can still leave
    one side oversized. A single-line section (``lo == hi``) is left alone
    regardless of its own duration; there is nothing left to split.
    """
    if hi == lo or cue_spans[hi][1] - cue_spans[lo][0] <= max_dur_s:
        return []
    split = _widest_internal_gap(lo, hi, cue_spans)
    return (
        _split_oversized(lo, split, cue_spans, max_dur_s)
        + [split + 1]
        + _split_oversized(split + 1, hi, cue_spans, max_dur_s)
    )


def _section_starts(cue_spans: list[tuple[float, float]], gap_s: float) -> list[int]:
    """Line ids that start a section: 0, every line after a gap over ``gap_s``, and every
    cap split of a section still longer than :data:`MAX_SECTION_DUR_S`."""
    n = len(cue_spans)
    starts = [0] + [i + 1 for i in range(n - 1) if cue_spans[i + 1][0] - cue_spans[i][1] > gap_s]
    bounds = starts + [n]
    split_starts = [
        s
        for lo, nxt in zip(bounds, bounds[1:])
        for s in _split_oversized(lo, nxt - 1, cue_spans, MAX_SECTION_DUR_S)
    ]
    # Split points are strictly interior to their section, so the lists are
    # disjoint; sorting interleaves them into the boundary order.
    return sorted(starts + split_starts)


def _loudest_sung_level(env: np.ndarray, spans: list[tuple[float, float]]) -> float | None:
    """The louder of the spans' sung levels in ``env``, or None when none is singing.

    A span's level is :data:`onset_snap.SINGLE_WORD_REF_PCT` percentile of its frames: no
    words exist yet, so the single-word reference is the one that fits. Below
    :data:`onset_snap.MIN_REF_DB` the audio is not singing and every relative test is moot.
    """
    levels = [_sung_level_ref(env, [{"start": c0, "end": c1}]) for c0, c1 in spans]
    best = max((level for level in levels if level is not None), default=None)
    return best if best is not None and best >= MIN_REF_DB else None


def _quiet_runs(
    env: np.ndarray, lo_s: float, hi_s: float, sung_db: float
) -> list[tuple[float, float]]:
    """Each stretch of ``env`` within ``[lo_s, hi_s]`` at least :data:`QUIET_DIP_DB`
    below ``sung_db``, as ``(start_s, end_s)`` in time order; a blip under
    :data:`QUIET_BLIP_S` inside a stretch does not split it."""
    i0 = max(0, int(lo_s / HOP_S))
    i1 = min(len(env), int(hi_s / HOP_S) + 1)
    if i1 <= i0:
        return []
    quiet = np.concatenate(([False], env[i0:i1] < sung_db - QUIET_DIP_DB, [False]))
    changes = np.flatnonzero(quiet[1:] != quiet[:-1])
    runs: list[tuple[float, float]] = []
    for a, b in zip(changes[::2].tolist(), changes[1::2].tolist()):
        start, end = (i0 + a) * HOP_S, (i0 + b) * HOP_S
        if runs and start - runs[-1][1] < QUIET_BLIP_S:
            runs[-1] = (runs[-1][0], end)
        else:
            runs.append((start, end))
    return runs


def _volume_end(
    env: np.ndarray, cue: tuple[float, float], next_cue: tuple[float, float], pad_s: float
) -> float | None:
    """Where a line's rescue window should end, from where its singing stops.

    ``cue``/``next_cue`` are the cue spans of the line and of the line after it. The
    singing stops at the last quiet stretch before ``next_cue``'s start when it lasts
    at least :data:`RELEASE_QUIET_S` and ends within :data:`EDGE_SEARCH_SLACK_S` of that
    start (the next singer may come in early), not at an earlier one: a long breath
    inside the line, with singing after it, is not its end. The window reaches
    ``pad_s`` into that stretch, no further than its midpoint. A line with no such stretch sang straight
    into ``next_cue``, and the window ends at ``next_cue``'s start. None when there is
    no singing to measure, the envelope ends before ``next_cue``, ``next_cue`` starts
    before the search would (overlapping cues leave no stretch to measure), or the stop
    lies more than :data:`MAX_HOLD_S` past the caption.
    """
    if next_cue[0] <= cue[1] - EDGE_SEARCH_SLACK_S:
        return None
    sung_db = _loudest_sung_level(env, [cue, next_cue])
    if sung_db is None or next_cue[0] > len(env) * HOP_S:
        return None
    runs = _quiet_runs(env, cue[1] - EDGE_SEARCH_SLACK_S, next_cue[0], sung_db)
    release = runs[-1] if runs else None
    if (
        release is None
        or release[1] - release[0] < RELEASE_QUIET_S
        or next_cue[0] - release[1] > EDGE_SEARCH_SLACK_S
    ):
        stop = t1 = next_cue[0]
    else:
        stop, t1 = release[0], min(release[0] + pad_s, sum(release) / 2)
    return t1 if stop <= cue[1] + MAX_HOLD_S else None


def _volume_tail(
    env: np.ndarray, cue: tuple[float, float], pad_s: float, duration: float | None
) -> float | None:
    """Where the song's last line's rescue window should end: ``pad_s`` after the stem's
    last sung frame.

    Not capped by :data:`MAX_HOLD_S`: nothing follows to take the audio from, and a
    song's final note is often its longest. None when the line has no singing to
    measure.
    """
    sung_db = _loudest_sung_level(env, [cue])
    if sung_db is None:
        return None
    i0 = max(0, int(cue[0] / HOP_S))
    # Never empty: the level is a percentile of frames at and after i0.
    sung = np.flatnonzero(env[i0:] >= sung_db - QUIET_DIP_DB)
    t1 = (i0 + int(sung[-1]) + 1) * HOP_S + pad_s
    return t1 if duration is None else min(duration, t1)


def _singing_end(
    env: np.ndarray | None,
    cue_spans: list[tuple[float, float]],
    lid: int,
    pad_s: float,
    duration: float | None,
) -> float | None:
    """Where line ``lid``'s singing stops (:func:`_volume_end`; :func:`_volume_tail` for
    the song's last line), or None without an envelope or where it cannot be measured."""
    if env is None:
        return None
    if lid == len(cue_spans) - 1:
        return _volume_tail(env, cue_spans[lid], pad_s, duration)
    return _volume_end(env, cue_spans[lid], cue_spans[lid + 1], pad_s)


def segment_by_gaps(
    cue_spans: list[tuple[float, float]],
    *,
    gap_s: float = SECTION_GAP_S,
    pad_s: float = SECTION_PAD_S,
    duration: float | None = None,
) -> list[Section]:
    """Group 1:1 cue spans into sections split at phrase gaps.

    ``cue_spans`` is the per-line ``(start, end)`` list in line order. The
    spans need not be offset-corrected -- only the *relative* gaps between
    consecutive cues drive the split, and those survive an unknown constant
    display lead. A boundary is cut wherever the silent gap to the next cue
    exceeds ``gap_s``; a section still longer than :data:`MAX_SECTION_DUR_S`
    after that (a densely-captioned run with no qualifying gap) is further
    split at its widest internal gap, recursively, via :func:`_split_oversized`.

    Each section's window extends ``pad_s`` into the flanking silence, clamped
    to the gap midpoint (so neighbouring sections never overlap-claim silent
    audio) and to ``[0, duration]`` when ``duration`` is known. A cap split can
    land inside cue overlap (negative gap) where there is no silence to share:
    each window then keeps its own cues' full span, unpadded. With duet overlap an
    earlier line can outlast a section's last one, so the end follows whichever
    line ends latest.
    """
    if not cue_spans:
        return []
    n = len(cue_spans)
    bounds = _section_starts(cue_spans, gap_s) + [n]
    sections: list[Section] = []
    for lo, nxt in zip(bounds, bounds[1:]):
        hi = nxt - 1
        start = cue_spans[lo][0]
        end = max(c1 for _c0, c1 in cue_spans[lo : hi + 1])
        if lo == 0:
            t0 = max(0.0, start - pad_s)
        else:
            # Share the preceding gap with the previous section at its
            # midpoint; a negative gap (cap split inside cue overlap) pads
            # zero rather than inverting into the boundary line's audio.
            t0 = start - min(pad_s, max(0.0, (start - cue_spans[lo - 1][1]) / 2))
        if hi == n - 1:
            t1 = end + pad_s
            if duration is not None:
                t1 = min(duration, t1)
        else:
            t1 = end + min(pad_s, max(0.0, (cue_spans[hi + 1][0] - end) / 2))
        sections.append(Section(lo, hi, round(max(0.0, t0), 3), round(t1, 3)))
    return sections


def _match_words_to_tokens(
    token_norms: list[str],
    token_times: list[float],
    aligned_words: list[dict],
) -> list[int | None]:
    """Adapter: unpack aligned-word dicts for the shared assignment DP.

    See :func:`token_align.match_words_to_tokens` for the contract. Here the
    expected times are cue-derived, so the deviation tiebreak arbitrates
    repeats on the trusted cue structure; a constant display lead shifts
    every deviation equally and cannot flip a correct assignment.
    """
    return match_words_to_tokens(
        token_norms,
        token_times,
        [_normalize_token(w["word"]) for w in aligned_words],
        [w["start"] for w in aligned_words],
    )


def _aligned_word(text: str, aligned: dict, max_word_dur: float) -> dict:
    """Lyric word ``text`` on the aligner's timing, its sweep capped, with the aligner's
    score where it gives one."""
    start = aligned["start"]
    word = {"word": text, "start": start, "end": min(aligned["end"], start + max_word_dur)}
    if "score" in aligned:
        word["score"] = aligned["score"]
    return word


def split_section_to_lines(
    section: Section,
    aligned_words: list[dict],
    display_lines: list[str],
    align_lines: list[str],
    cue_spans: list[tuple[float, float]],
    *,
    max_word_dur: float = MAX_WORD_DUR_S,
    min_coverage: float = MIN_LINE_COVERAGE,
) -> list[dict]:
    """Map a section's aligned words back to its individual lines.

    ``aligned_words`` are the section slice's forced-align words in *absolute
    song time*, in order. The aligner drops words it could not time, so the
    stream is a subsequence of the section's lyric tokens, not a 1:1 list.
    Words are assigned to tokens by :func:`_match_words_to_tokens`, with each
    token's expected time paced across its line's cue span -- the cue
    structure arbitrates which twin a repeated word belongs to.

    Each kept word's sweep is capped to ``max_word_dur`` (anchored at its
    start). A line whose covered-token fraction falls below ``min_coverage`` is
    emitted with no words -- left for :func:`repace_bad_lines` to fill from the
    cue rather than rendered from too little timing.

    Returns one line object per section line, in line order, in the canonical
    ``line_objects`` shape (``words=[]`` and ``start/end=None`` for a line with
    no usable timing).
    """
    line_toks = _tokenise_lines([align_lines[lid] for lid in section.line_ids])
    token_norms: list[str] = []
    token_raws: list[str] = []
    token_times: list[float] = []
    for toks, lid in zip(line_toks, section.line_ids):
        c0, c1 = cue_spans[lid]
        expected = _token_expected_times(len(toks), c0, c1)
        for (norm, raw), t in zip(toks, expected):
            token_norms.append(norm)
            token_raws.append(raw)
            token_times.append(t)
    assign = _match_words_to_tokens(token_norms, token_times, aligned_words)
    out: list[dict] = []
    ti = 0
    for toks, lid in zip(line_toks, section.line_ids):
        n = len(toks)
        words: list[dict] = []
        for _ in toks:
            wi = assign[ti]
            if wi is not None:
                words.append(_aligned_word(token_raws[ti], aligned_words[wi], max_word_dur))
            ti += 1
        if n and len(words) / n < min_coverage:
            words = []
        out.append(_line_object(lid, display_lines[lid], words))
    return out


@dataclass(frozen=True)
class _Window:
    """Where one rescued line is looked for, on the audio clock: its offset-corrected cue
    span ``[t0, t1]`` (clamped to the audio), where its singing stops (None when that cannot
    be measured), the end ``aim_end`` the re-align is aimed at (``t1``, or the singing's end
    if later) and the padded slice ``[w0, w1]``."""

    t0: float
    t1: float
    singing_end: float | None
    aim_end: float
    w0: float
    w1: float


def _match_lines(
    line_toks: list[list[tuple[str, str]]],
    align_lines: list[str],
    cue_spans: list[tuple[float, float]],
    audio_spans: list[tuple[float, float]],
    heard_words: list[dict] | None,
    edited_lines: Collection[int],
) -> tuple[dict[int, float], list[HeardLine | None], list[bool]]:
    """What comparing the lines with each other and with the transcript gives, by line id:
    the repeat slacks, the heard lines and whether each line's run was heard.

    ``edited_lines`` are read as absent. Nothing was heard for them, so one repeating a
    neighbour's words would take the words heard for it, or split its run of identical lines.
    """
    lids = [lid for lid in range(len(line_toks)) if lid not in edited_lines]
    spanned = [lid for lid in lids if lid < len(cue_spans)]
    toks = [line_toks[lid] for lid in lids]
    slacks = _repeat_detection_slacks(toks, [cue_spans[lid] for lid in spanned])
    found = heard_lines(
        [align_lines[lid] for lid in lids], [audio_spans[lid] for lid in spanned], heard_words
    )
    heard: list[HeardLine | None] = [None] * len(line_toks)
    run_heard = [True] * len(line_toks)
    for lid, line, in_full in zip(lids, found, runs_heard(toks, found)):
        heard[lid], run_heard[lid] = line, in_full
    return {lids[i]: slack for i, slack in slacks.items()}, heard, run_heard


class _Rescue:
    """One song's rescue pass: what every step reads, and the line ids each step records."""

    def __init__(
        self,
        line_objects: list[dict],
        cue_spans: list[tuple[float, float]],
        display_lines: list[str],
        align_lines: list[str],
        heard_words: list[dict] | None,
        *,
        drift_gap_s: float,
        min_anchors: int,
        max_word_dur: float,
        duration: float | None,
        realign: Callable[[int, float, float], list[dict] | None] | None,
        env: np.ndarray | None,
        pad_s: float,
        offset: float | None = None,
        added_lines: Collection[int] = (),
        edited_lines: Collection[int] = (),
        min_score: float | None = None,
    ):
        self.cue_spans = cue_spans
        self.min_score = min_score
        self.added_lines = frozenset(added_lines)
        self.display_lines = display_lines
        self.drift_gap_s = drift_gap_s
        self.max_word_dur = max_word_dur
        self.duration = duration
        self.realign = realign
        self.env = env
        self.pad_s = pad_s
        self.offset = (
            fit_offset(
                line_objects,
                cue_spans,
                align_lines,
                drift_gap_s=drift_gap_s,
                min_anchors=min_anchors,
            )
            if offset is None
            else offset
        )
        self.line_toks = _tokenise_lines(align_lines)
        # The envelope and the transcriber's words are on the audio clock, so singing
        # ends and heard lines are searched on these.
        self.audio_spans = [(c0 + self.offset, c1 + self.offset) for c0, c1 in cue_spans]
        self.repeat_slacks, self.heard, self.run_heard = _match_lines(
            self.line_toks, align_lines, cue_spans, self.audio_spans, heard_words, edited_lines
        )
        self.windows: dict[int, _Window] = {}
        self.repaced: list[int] = []
        self.realigned: list[int] = []
        self.crammed: list[int] = []
        self.widened: list[int] = []
        self.unmeasured: list[int] = []
        self.heard_kept: list[int] = []
        self.guard_lifted: list[int] = []
        self.heard_aimed: list[int] = []
        self.heard_aimed_kept: list[int] = []
        self.unsure: list[int] = []
        self.unsure_kept: list[int] = []

    def process(self, obj: dict, out: list[dict]) -> None:
        """Append to ``out`` what line ``obj`` becomes: itself, its re-align, or a fill."""
        lid = obj["line_id"]
        if lid >= len(self.cue_spans) or not self.line_toks[lid]:
            out.append(obj)  # past the cues, or display-only (no alignable tokens)
            return
        toks = self.line_toks[lid]
        placed = self.is_placed(obj)
        if placed:
            if _timed_words(obj["words"]) >= len(toks):
                if not self.is_unsure(obj):
                    out.append(obj)
                    return
                self.unsure.append(lid)
            elif len(obj["words"]) >= len(toks):
                self.crammed.append(lid)
        shift = self.heard_shift(lid)
        if shift is not None:
            fixed = self.heard_aimed_line(obj, out, placed, shift)
            if fixed is not None:
                out.append(fixed)
                self.realigned.append(lid)
                return
        win = self.adopt(lid, self.window(lid))
        fixed = self.realigned_line(obj, out, win, placed)
        if fixed is not None:
            out.append(fixed)
            self.realigned.append(lid)
        elif placed:
            out.append(obj)
            if lid in self.unsure:
                self.unsure_kept.append(lid)
        else:
            out.append(
                _repace_line(lid, self.display_lines[lid], toks, win.t0, win.t1, self.max_word_dur)
            )
            self.repaced.append(lid)

    def confirmed(self, obj: dict) -> bool:
        """Whether the transcriber's words for ``obj``'s line agree with where it sits."""
        lid = obj["line_id"]
        return confirms(obj, len(self.line_toks[lid]), self.heard[lid], self.run_heard[lid])

    def is_unsure(self, obj: dict) -> bool:
        """Whether a placed line with all its words timed is to be looked for again: the
        aligner's own score for it is under ``min_score`` and the transcriber does not confirm
        it. An aligner that times every word even when guessing shows no other sign."""
        if self.min_score is None:
            return False
        score = _line_score(obj["words"])
        return score is not None and score < self.min_score and not self.confirmed(obj)

    def is_better(self, fixed: dict, obj: dict) -> bool:
        """Whether the re-align ``fixed`` may replace the placed line ``obj``: surer by
        :data:`SURER_BY` for an unsure line, else with more words timed."""
        if obj["line_id"] in self.unsure:
            return _line_score(fixed["words"]) >= _line_score(obj["words"]) + SURER_BY
        return _timed_words(fixed["words"]) > _timed_words(obj["words"])

    def is_placed(self, obj: dict) -> bool:
        """Whether the align placed ``obj`` well enough to keep.

        Rule A: a line the cue test fails still counts as placed when the transcriber
        confirms it, so a cue timed seconds off the singing cannot overrule the audio.
        """
        lid = obj["line_id"]
        if lid in self.repeat_slacks:
            placed = _line_in_span(
                obj, self.cue_spans[lid], self.offset, slack=self.repeat_slacks[lid]
            )
        else:
            placed = _line_is_good(obj, self.cue_spans[lid], self.offset, self.drift_gap_s)
        if not placed and self.confirmed(obj):
            self.heard_kept.append(lid)
            return True
        return placed

    def window(self, lid: int, shift: float = 0.0) -> _Window:
        """Line ``lid``'s rescue window with its cue span moved ``shift`` s on the audio clock.

        The singing-end search reads the moved span too (the next line's cue stays where it
        is), so the window, the end it is aimed at and the slice all follow the move.
        """
        cue_start, cue_end = self.audio_spans[lid]
        t0 = max(0.0, cue_start + shift)
        t1 = cue_end + shift
        if self.duration is not None and t1 > self.duration:
            # SRT overruns the media: keep the fill inside the audio, pinning
            # a cue that starts past the end to the last half-second.
            t1 = self.duration
            if t0 >= t1:
                t0 = max(0.0, t1 - 0.5)
        spans = list(self.audio_spans)
        spans[lid] = (cue_start + shift, cue_end + shift)
        singing_end = _singing_end(self.env, spans, lid, self.pad_s, self.duration)
        aim_end = t1 if singing_end is None else max(t1, singing_end)
        w0 = max(0.0, t0 - self.pad_s)
        w1 = max(t1 + self.pad_s, aim_end)
        if self.duration is not None:
            w1 = min(self.duration, w1)
        return _Window(t0, t1, singing_end, aim_end, w0, w1)

    def adopt(self, lid: int, win: _Window) -> _Window:
        """Record ``win`` as the window line ``lid`` is rescued in (the guess pass reads it)."""
        if win.singing_end is None:
            self.unmeasured.append(lid)
        elif win.singing_end > win.t1:
            self.widened.append(lid)
        self.windows[lid] = win
        return win

    def can_realign(self, win: _Window) -> bool:
        """Whether there is an aligner and the slice ``win`` gives it is long enough to use."""
        return self.realign is not None and win.w1 - win.w0 >= 0.2

    def heard_shift(self, lid: int) -> float | None:
        """How far from its cue the transcriber heard line ``lid`` start, when rule B looks
        for it there: heard with its first token among the matched, at least
        :data:`HEARD_SHIFT_S` from ``cue start + offset``, and not in a run of identical
        lines the transcriber did not hear in full (no re-align there can be confirmed).
        Never for an added line: an echo's words are its lead's or a repeat's, so the heard
        match can deal them to another line's audio, and its own cue window is the one place
        to look for it (a line kept as ``edited`` was not heard at all, and is shown on its
        cue). Else None."""
        if lid in self.added_lines:
            return None
        heard = self.heard[lid]
        if heard is None or not heard.first or not self.run_heard[lid]:
            return None
        shift = heard.start - self.audio_spans[lid][0]
        return shift if abs(shift) >= HEARD_SHIFT_S else None

    def retry(
        self, obj: dict, out: list[dict], win: _Window, placed: bool, shift: float
    ) -> tuple[dict | None, bool]:
        """One-line re-align of ``obj`` over ``win`` (its cue span moved ``shift`` s), and
        whether the transcriber's confirmation lifted part of its start bound.

        The line is None unless it comes back covered and inside the window it was aimed at
        (:func:`_line_in_span`) and, for a line that is placed, is better than ``obj``
        (:meth:`is_better`).
        """
        lid = obj["line_id"]
        raw_words = self.realign(lid, win.w0, win.w1)
        fixed = (
            _line_from_realigned(
                lid,
                self.display_lines[lid],
                self.line_toks[lid],
                win.t0,
                win.aim_end,
                raw_words,
                self.max_word_dur,
            )
            if raw_words
            else None
        )
        lifted = False
        if fixed is not None:
            fixed, lifted = self.start_bounded(fixed, out, shift)
        # The window it was aimed at, in cue time: the check adds the offset back.
        cue_start, cue_end = self.cue_spans[lid]
        aimed = (cue_start + shift, max(cue_end + shift, win.aim_end - self.offset))
        if fixed is None or not _line_in_span(fixed, aimed, self.offset):
            return None, False
        if placed and not self.is_better(fixed, obj):
            return None, False
        return fixed, lifted

    def realigned_line(self, obj: dict, out: list[dict], win: _Window, placed: bool) -> dict | None:
        """The one-line re-align of ``obj`` over its cue window when it is to replace the
        line, else None."""
        if not self.can_realign(win):
            return None
        lid = obj["line_id"]
        fixed, lifted = self.retry(obj, out, win, placed, 0.0)
        if fixed is None:
            return None
        if lifted:
            self.guard_lifted.append(lid)
        return fixed

    def heard_aimed_line(
        self, obj: dict, out: list[dict], placed: bool, shift: float
    ) -> dict | None:
        """Rule B: the re-align of ``obj`` over its cue span moved ``shift`` s, to where the
        transcriber heard it, when the transcriber confirms the result; else None and the
        line takes the cue-aimed retry as before."""
        lid = obj["line_id"]
        win = self.window(lid, shift)
        if not self.can_realign(win):
            return None
        self.heard_aimed.append(lid)
        fixed, lifted = self.retry(obj, out, win, placed, shift)
        if fixed is None or not self.confirmed(fixed):
            return None
        self.adopt(lid, win)
        self.heard_aimed_kept.append(lid)
        if lifted:
            self.guard_lifted.append(lid)
        return fixed

    def start_bounded(self, raw: dict, out: list[dict], shift: float) -> tuple[dict | None, bool]:
        """Re-align ``raw`` cut to start where the lines before it allow (None when too little
        is left), and whether the transcriber's confirmation lifted part of that bound.
        ``shift`` is how far the line's cue span was moved (rule B).

        A re-align confirmed as the aligner returned it sits on the words heard for the
        line, so it is not held to the previous line's end: two lines may share a held
        note, and the previous line's last word is not evidence against this one. The
        slice's lead-in still bounds it (:func:`_lead_in_bound`).
        """
        lid = raw["line_id"]
        bound = _start_bound(out, self.cue_spans, lid, self.offset, shift)
        fixed = _start_from(raw, bound)
        if raw["start"] < bound and self.confirmed(raw):
            freed = _start_from(raw, _lead_in_bound(self.cue_spans[lid][0] + shift, self.offset))
            if freed is not None and freed != fixed and self.confirmed(freed):
                return freed, True
        return fixed, False


def _guess_missing_words(
    out: list[dict],
    windows: dict[int, _Window],
    line_toks: list[list[tuple[str, str]]],
    max_word_dur: float,
) -> dict[int, int]:
    """Give each kept line a guessed-timing word for every token it lacks a timed word for,
    in place in ``out``. Returns ``{line_id: words guessed}``.

    A token lacks one when the aligner dropped its word or, in a line with a word for every
    token, left it zero-length. A line with no timed word is left as it is: there is nothing
    to pace the guesses from. So is a fill: its words are paced across the cue, not aligned,
    so a short one is not a failed alignment.
    """
    guessed: dict[int, int] = {}
    for i, obj in enumerate(out):
        lid = obj["line_id"]
        # A line past the cues or with no tokens never gets a window, so test that first.
        if lid not in windows or obj["source"] == SOURCE_FILL or not obj["words"]:
            continue
        toks = line_toks[lid]
        if len(obj["words"]) > len(toks):
            continue
        slots = _timed_slots(obj["words"], toks)
        missing = slots.count(None)
        if missing in (0, len(slots)):
            continue
        # Guessed words stay between the neighbouring lines' words and inside the window,
        # widened to the line's own words: a clean line is kept even off its cue.
        previous = _previous_line(out[:i])
        after = previous["end"] if previous is not None else 0.0
        before = next((nxt["start"] for nxt in out[i + 1 :] if nxt["words"]), float("inf"))
        win = windows[lid]
        after = max(after, min(win.w0, obj["start"]))
        before = min(before, max(win.w1, obj["end"]))
        out[i] = _with_guessed_words(obj, toks, slots, after, before, max_word_dur)
        guessed[lid] = missing
    return guessed


def repace_bad_lines(
    line_objects: list[dict],
    cue_spans: list[tuple[float, float]],
    display_lines: list[str],
    align_lines: list[str],
    *,
    drift_gap_s: float = DRIFT_GAP_S,
    min_anchors: int = CUE_MIN_ANCHORS,
    max_word_dur: float = MAX_WORD_DUR_S,
    duration: float | None = None,
    realign: Callable[[int, float, float], list[dict] | None] | None = None,
    env: np.ndarray | None = None,
    pad_s: float = SECTION_PAD_S,
    heard_words: list[dict] | None = None,
    offset: float | None = None,
    added_lines: Collection[int] = (),
    edited_lines: Collection[int] = (),
    min_score: float | None = None,
) -> tuple[list[dict], dict]:
    """Rescue the lines the align could not place, from their cue spans.

    A line is *bad* if it has no usable words (under-covered), is mostly
    instant words, or holds an internal word-gap over ``drift_gap_s`` while
    overrunning its offset-corrected cue span (a wide gap *inside* the span is
    a caption-covered pause, not drift -- see :func:`_line_is_good`). Lines in
    a run of identical text skip that clean-trust: a repeat displaced onto a
    neighbouring occurrence comes back internally clean, so detection demands
    containment there, with slack widened to half the repeat period
    (:func:`_repeat_detection_slacks`). The display-lead offset comes from
    :func:`fit_offset` over the clean lines. A line otherwise placed but
    missing some of its words is *partial*; one with a word for every token,
    some of them zero-length (a sweep short of *mostly* instant), is
    *crammed*.

    ``heard_words`` (the transcriber's words for the whole song) outrank the cue. A line
    the transcriber *confirms* (:func:`heard_lines.confirms`: its words sit on the words
    heard for it) counts as placed even where the cue test fails it. A re-align confirmed
    as the aligner returned it is also not cut to start after the previous line's last
    word (:func:`_start_bound`); the window's lead-in still bounds it. A bad, partial or crammed
    line the transcriber heard :data:`HEARD_SHIFT_S` or more from its cue (with its first
    word among those matched, and its whole run heard if it repeats) is first re-aligned
    over its cue span moved to where it was heard, window, singing end, aimed span and
    start bound included, and that result is kept only if it passes the checks below
    against the moved span and the transcriber confirms it; otherwise the line takes the
    cue-aimed retry as before. Without heard words, or for a line the transcriber did not
    hear, the cue decides as before. ``added_lines`` (the ids of the lines added to the song
    for a backing vocal) are never looked for where heard: an echo's words are its lead's or
    a repeat's, so the heard match can deal them to another line's audio. They take the
    cue-aimed retry. ``edited_lines`` (those of them shown only because the sheet was edited,
    :meth:`backing_vocals.Backed.edited_line_ids`) were not heard, so they are shown on their
    cue and are also left out of the heard match and the runs of identical text, which the
    other lines get as without them.

    Each bad, partial or crammed line is rescued in two steps:
    ``realign(lid, w0, w1)`` -- an injected narrow per-line forced align over
    the offset-corrected window padded by ``pad_s`` (clamped to ``duration``),
    returning absolute-time words or None -- is tried first, and its result is
    kept only if it comes back covered and *inside the window it was aimed at*
    (:func:`_line_in_span`; tagged :data:`SOURCE_REALIGN`), and for a partial
    or crammed line only if it times more words (:func:`_timed_words`). With
    ``env`` (the vocal stem's dB envelope) the window's end is the larger of
    that and where the line's own singing stops (:func:`_singing_end`), and
    the line is aimed at the same end, so a note held past the caption is
    inside the slice. A first word the aligner dragged back before where the
    line may start -- the window's lead-in, or the previous line's last word
    (:func:`_start_bound`) -- is cut to start there (:func:`_start_from`), or
    the re-align is not kept when too little of it is left. Otherwise a bad
    line is rebuilt with paced words across its cue window (tagged
    :data:`SOURCE_FILL`), clamped to ``duration`` when known, and a partial or
    crammed line keeps the words it has. Because only these lines are rewritten, a coarse
    offset can never degrade a well-aligned line.

    Finally every word a kept line still lacks a timed word for is shown with guessed
    timing (:func:`_with_guessed_words`) inside that line's window, or out to its own
    words where a kept line sits past it, so no lyric word is dropped from the screen. That
    includes the zero-length words of a kept line that has a word for every token: a
    failed alignment, not a word, so it is re-timed like one the aligner dropped. A fill's
    words were never aligned, so it keeps them as paced.

    ``min_score`` is for an aligner whose words carry a ``score``. A placed line with all its
    words timed, a mean score under ``min_score`` and no confirmation from the transcriber is
    *unsure*: it is rescued like a partial one, but a re-align replaces it only if it passes
    the same checks and scores at least :data:`SURER_BY` higher. ``None`` asks nothing of
    the scores.

    ``offset`` is the display lead when the caller already has it (the song's lines changed
    since it was fitted); ``None`` fits it here.

    Returns ``(line_objects, stats)``. ``cue_spans`` is indexed by ``line_id``. With
    ``min_score``, the stats also name the unsure lines and those of them that kept their
    own timing.
    """
    rescue = _Rescue(
        line_objects,
        cue_spans,
        display_lines,
        align_lines,
        heard_words,
        drift_gap_s=drift_gap_s,
        min_anchors=min_anchors,
        max_word_dur=max_word_dur,
        duration=duration,
        realign=realign,
        env=env,
        pad_s=pad_s,
        offset=offset,
        added_lines=added_lines,
        edited_lines=edited_lines,
        min_score=min_score,
    )
    out: list[dict] = []
    for obj in line_objects:
        rescue.process(obj, out)
    guessed = _guess_missing_words(out, rescue.windows, rescue.line_toks, max_word_dur)
    stats = {
        "offset_s": round(rescue.offset, 3),
        "n_repaced": len(rescue.repaced),
        "repaced_line_ids": rescue.repaced,
        "n_realigned": len(rescue.realigned),
        "realigned_line_ids": rescue.realigned,
        "n_guessed_words": sum(guessed.values()),
        "guessed_word_line_ids": list(guessed),
        "crammed_line_ids": rescue.crammed,
        "n_windows": len(rescue.windows),
        "windows_widened_line_ids": rescue.widened,
        "windows_unmeasured_line_ids": rescue.unmeasured,
        "n_heard_lines": sum(1 for h in rescue.heard if h is not None),
        "heard_kept_line_ids": rescue.heard_kept,
        "guard_lifted_line_ids": rescue.guard_lifted,
        "heard_aimed_line_ids": rescue.heard_aimed,
        "heard_aimed_kept_line_ids": rescue.heard_aimed_kept,
    }
    if min_score is not None:
        stats["unsure_line_ids"] = rescue.unsure
        stats["unsure_kept_line_ids"] = rescue.unsure_kept
    logger.info(
        "cue rescue: offset=%+.2fs, %d line(s) re-aligned, %d/%d re-paced from cue, "
        "%d word(s) guessed in %d line(s), %d crammed line(s) asked for a re-align; "
        "%d/%d window(s) widened to the singing, %d left unmeasured; "
        "%d line(s) heard, %d kept where heard, %d start(s) freed of the previous line, "
        "%d line(s) looked for where heard, %d kept there",
        rescue.offset,
        len(rescue.realigned),
        len(rescue.repaced),
        len(line_objects),
        stats["n_guessed_words"],
        len(guessed),
        len(rescue.crammed),
        len(rescue.widened),
        len(rescue.windows),
        len(rescue.unmeasured),
        stats["n_heard_lines"],
        len(rescue.heard_kept),
        len(rescue.guard_lifted),
        len(rescue.heard_aimed),
        len(rescue.heard_aimed_kept),
    )
    return out, stats


def _assign_in_order(token_norms: list[str], words: list[dict]) -> list[int | None]:
    """Index of the word timing each token: each word takes the next token with its text.

    The words are a subsequence of the tokens. With a repeated token a word takes the
    earliest repeat still free, so a line timed only on a later repeat shows that word
    early; the time match (:func:`_match_words_to_tokens`) errs the other way, handing a
    line's last word to a later repeat.
    """
    assign: list[int | None] = [None] * len(token_norms)
    k = 0
    for wi, word in enumerate(words):
        norm = _normalize_token(word["word"])
        found = next((j for j in range(k, len(token_norms)) if token_norms[j] == norm), None)
        if found is not None:
            assign[found] = wi
            k = found + 1
    return assign


def _timed_slots(words: list[dict], toks: list[tuple[str, str]]) -> list[dict | None]:
    """One entry per token: the word timing it, None where it has no timed word.

    A line with a word for every token has them by index, those under
    :data:`INSTANT_WORD_DUR_S` being the untimed (a failed alignment, not a word). Else the
    words are matched to the tokens in order (:func:`_assign_in_order`), so the ones the
    aligner dropped are the tokens left over; a zero-length word among them keeps its slot.
    """
    if len(words) == len(toks):
        return [w if w["end"] - w["start"] >= INSTANT_WORD_DUR_S else None for w in words]
    assign = _assign_in_order([norm for norm, _raw in toks], words)
    return [words[wi] if wi is not None else None for wi in assign]


def _with_guessed_words(
    obj: dict,
    toks: list[tuple[str, str]],
    slots: list[dict | None],
    after: float,
    before: float,
    max_word_dur: float,
) -> dict:
    """``obj`` with a word for every token that has none in ``slots`` (:func:`_timed_slots`;
    at least one filled, at least one empty).

    A guessed word keeps the line's own pace (its timed words' median duration, capped at
    ``max_word_dur``). A missing tail runs on from the last timed word and ends by
    ``before`` (the next line's first word or the window's end); a missing head runs back
    from the first timed word and starts no earlier than ``after``; a missing middle word
    shares the gap between its timed neighbours. Squeezed by a bound, the words are spaced
    evenly in what is left. With less room than an instant word each (touching neighbours,
    or a bound the timed word already reaches), the guessed words share their timed
    neighbour's own slot, so none is shown for no time or past the bound. The edge snap
    later stretches a guessed last word to the measured release.
    """
    out = list(slots)
    # A zero-length word in a partial line keeps its slot but is not the line's pace. A kept
    # line has at least half its words timed, so the median has one.
    durs = [w["end"] - w["start"] for w in out if w is not None]
    pace = min(median(d for d in durs if d >= INSTANT_WORD_DUR_S), max_word_dur)
    timed = [k for k, w in enumerate(out) if w is not None]

    def fill(ks: list[int], lo: float, hi: float) -> None:
        step = max(0.0, hi - lo) / len(ks)
        for j, k in enumerate(ks):
            start = lo + j * step
            out[k] = {"word": toks[k][1], "start": start, "end": start + min(step, pace)}

    def cramped(n: int, lo: float, hi: float) -> bool:
        return hi - lo < n * INSTANT_WORD_DUR_S

    first, last = timed[0], timed[-1]
    if first:
        start, slot_end = out[first]["start"], out[first]["end"]
        lo = min(start, max(after, start - first * pace))
        if cramped(first, lo, start) and slot_end > lo:
            fill(list(range(first + 1)), lo, slot_end)
        else:
            fill(list(range(first)), lo, start)
    for a, b in zip(timed, timed[1:]):
        if b - a > 1:
            lo, hi = out[a]["end"], out[b]["start"]
            if cramped(b - a - 1, lo, hi) and hi > out[a]["start"]:
                fill(list(range(a, b)), out[a]["start"], hi)
            else:
                fill(list(range(a + 1, b)), lo, hi)
    if last < len(toks) - 1:
        slot_start, end = out[last]["start"], out[last]["end"]
        n_tail = len(toks) - 1 - last
        hi = min(before, end + n_tail * pace)
        if cramped(n_tail, end, hi) and hi > slot_start:
            fill(list(range(last, len(toks))), slot_start, hi)
        else:
            fill(list(range(last + 1, len(toks))), end, hi)
    return _line_object(obj["line_id"], obj["text"], out, source=obj["source"])


def _line_score(words: list[dict]) -> float | None:
    """The mean of the aligner's scores for ``words``, None when it gave none."""
    scores = [w["score"] for w in words if "score" in w]
    return sum(scores) / len(scores) if scores else None


def _timed_words(words: list[dict]) -> int:
    """How many of ``words`` the aligner gave at least :data:`INSTANT_WORD_DUR_S`."""
    return sum(1 for w in words if w["end"] - w["start"] >= INSTANT_WORD_DUR_S)


def _instant_fraction(words: list[dict]) -> float:
    """Fraction of words the aligner emitted as near-zero-duration sweeps."""
    return (len(words) - _timed_words(words)) / len(words)


def _line_is_clean(obj: dict, drift_gap_s: float) -> bool:
    """A cleanly-aligned line -- strict enough to serve as an offset anchor.

    False if it has no words, holds an internal gap over ``drift_gap_s``, or
    is mostly instant words (a crammed sweep the aligner failed to place but
    did not drop).
    """
    words = obj["words"]
    if not words:
        return False
    gap = max((b["start"] - a["end"] for a, b in zip(words, words[1:])), default=0.0)
    if gap > drift_gap_s:
        return False
    return _instant_fraction(words) <= MAX_INSTANT_FRACTION


def _line_is_good(
    obj: dict, cue_span: tuple[float, float], offset: float, drift_gap_s: float
) -> bool:
    """Clean, or the only fault is a wide internal gap while the whole line
    sits inside its offset-corrected cue span.

    Clean lines are trusted even outside their cue span: caption cue times
    carry per-line authoring jitter well past :data:`PAUSE_SLACK_S`, and
    demoting every such line to a paced fill replaces real audio timing
    wholesale (a 5x flag-rate blowup on the SRT corpus). Only a per-line
    re-align's *result* is gated on containment alone (:func:`_line_in_span`),
    because there displacement is the failure mode being screened for --
    and lines in identical-text runs never reach this clean-trust path
    (:func:`_repeat_detection_slacks`).
    """
    if _line_is_clean(obj, drift_gap_s):
        return True
    return _line_in_span(obj, cue_span, offset)


def _line_in_span(
    obj: dict, cue_span: tuple[float, float], offset: float, slack: float = PAUSE_SLACK_S
) -> bool:
    """Has words, is not mostly instant, and sits inside its offset-corrected
    cue span (within ``slack``).

    A wide internal gap *inside* the span is a caption-covered pause, not
    drift, while a parked tail overruns the span and fails. Containment is
    the only tell for a tightly-packed re-align result that landed wholly
    outside its window: a one-word line has no internal gap for a drift test
    to catch.
    """
    words = obj["words"]
    if not words:
        return False
    if _instant_fraction(words) > MAX_INSTANT_FRACTION:
        return False
    c0, c1 = cue_span
    return obj["start"] >= c0 + offset - slack and obj["end"] <= c1 + offset + slack


def _previous_line(lines: list[dict]) -> dict | None:
    """The last of ``lines`` with words, or None."""
    return next((line for line in reversed(lines) if line["words"]), None)


def _lead_in_bound(cue_start: float, offset: float) -> float:
    """Earliest a re-aligned line cued at ``cue_start`` may start: the lead-in the slice
    gives the aligner is not part of the line (:func:`_line_in_span`'s slack)."""
    return cue_start + offset - PAUSE_SLACK_S


def _start_bound(
    out: list[dict],
    cue_spans: list[tuple[float, float]],
    lid: int,
    offset: float,
    shift: float,
) -> float:
    """Earliest a re-aligned line ``lid`` may start, given the lines already in ``out``.

    The slice's lead-in gives the aligner context, and it drags a first word's start back
    into it: the line may start no earlier than :func:`_line_in_span` allows. The lead-in
    also lets a first word land on the note the previous line is still holding, so two
    lines show the same stretch of audio: the line may start no earlier than the previous
    line's last word ends. A fill's words are paced across its cue, not heard, so they
    bound nothing; a line whose caption runs more than :data:`DUET_OVERLAP_S` into
    ``lid``'s is sung over it, and ``lid`` may rightly start before it ends. ``shift`` moves
    ``lid``'s cue span (rule B looks for the line where it was heard): the lead-in follows
    the move, the duet test does not, because it asks how the two captions overlap and the
    move changes neither.
    """
    bound = _lead_in_bound(cue_spans[lid][0] + shift, offset)
    previous = _previous_line(out)
    if previous is None or previous["source"] == SOURCE_FILL:
        return bound
    pid = previous["line_id"]
    if pid < len(cue_spans) and cue_spans[pid][1] - cue_spans[lid][0] > DUET_OVERLAP_S:
        return bound
    return max(bound, previous["end"])


def _start_from(obj: dict, bound: float) -> dict | None:
    """``obj`` with a first word starting before ``bound`` cut to start there; None when
    less than :data:`INSTANT_WORD_DUR_S` of the word is left after it.

    Only the start moves: the word keeps its end. A word left without a duration sat on
    audio before the line, the aligner's failure sign, so the re-align is not kept. The
    end side is not trimmed: a last word parked past the end bound is also the aligner's
    failure sign, and the span check rejects it (:data:`PAUSE_SLACK_S`).
    """
    first, *rest = obj["words"]
    if first["start"] >= bound:
        return obj
    if first["end"] < bound + INSTANT_WORD_DUR_S:
        return None
    return _line_object(
        obj["line_id"], obj["text"], [{**first, "start": bound}, *rest], source=obj["source"]
    )


def _repeat_detection_slacks(
    line_toks: list[list[tuple[str, str]]],
    cue_spans: list[tuple[float, float]],
) -> dict[int, float]:
    """Containment slack per line in a run of identical text, else absent.

    A repeat the section align displaced onto a neighbouring occurrence comes
    back internally clean, so clean-trust cannot see it -- and the displacement
    is a whole repeat period, not caption-jitter scale. For these lines only,
    detection requires containment, with slack at half the distance to the
    nearest identical neighbour's cue start (the aliasing decision boundary),
    never tighter than :data:`PAUSE_SLACK_S` so ordinary jitter still passes.
    """
    norms = [" ".join(norm for norm, _raw in toks) for toks in line_toks]
    slacks: dict[int, float] = {}
    n = min(len(norms), len(cue_spans))
    for lid in range(n):
        if not norms[lid]:
            continue
        periods = [
            abs(cue_spans[nbr][0] - cue_spans[lid][0])
            for nbr in (lid - 1, lid + 1)
            if 0 <= nbr < n and norms[nbr] == norms[lid]
        ]
        if periods:
            slacks[lid] = max(PAUSE_SLACK_S, min(periods) / 2)
    return slacks


def fit_offset(
    line_objects: list[dict],
    cue_spans: list[tuple[float, float]],
    align_lines: list[str] | None = None,
    *,
    drift_gap_s: float = DRIFT_GAP_S,
    min_anchors: int = CUE_MIN_ANCHORS,
) -> float:
    """Median display lead ``aligned_start - cue_start`` over the clean lines.

    With ``align_lines``, anchors are narrowed to full-coverage lines (every
    token got a word) when enough exist: a line whose leading words were
    dropped starts late, biasing its residual. 0.0 when too few lines aligned
    to fit robustly. Public because the driver uses the fitted lead to decide
    whether to re-section the song on shifted cues.
    """
    anchors = [
        obj
        for obj in line_objects
        if obj["line_id"] < len(cue_spans) and _line_is_clean(obj, drift_gap_s)
    ]
    if align_lines is not None:
        counts = [len(toks) for toks in _tokenise_lines(align_lines)]
        full = [obj for obj in anchors if len(obj["words"]) == counts[obj["line_id"]]]
        if len(full) >= min_anchors:
            anchors = full
    residuals = [obj["start"] - cue_spans[obj["line_id"]][0] for obj in anchors]
    if len(residuals) < max(1, min_anchors):
        return 0.0
    return median(residuals)


def _line_from_realigned(
    lid: int,
    display_text: str,
    toks: list[tuple[str, str]],
    t0: float,
    t1: float,
    raw_words: list[dict],
    max_word_dur: float,
) -> dict | None:
    """Line object from a per-line re-align's absolute-time words, or None if
    the result covers too little of the line to trust."""
    norms = [norm for norm, _raw in toks]
    assign = _match_words_to_tokens(norms, _token_expected_times(len(toks), t0, t1), raw_words)
    words: list[dict] = []
    for (_norm, raw), wi in zip(toks, assign):
        if wi is not None:
            words.append(_aligned_word(raw, raw_words[wi], max_word_dur))
    if len(words) / len(toks) < MIN_LINE_COVERAGE:
        return None
    return _line_object(lid, display_text, words, source=SOURCE_REALIGN)


def _repace_line(
    lid: int,
    display_text: str,
    toks: list[tuple[str, str]],
    t0: float,
    t1: float,
    max_word_dur: float,
) -> dict:
    """Line object with paced words across ``[t0, t1]``, each capped to
    ``max_word_dur``. Slots are weighted by normalised token length (a cheap
    syllable proxy) so a long word sweeps longer than a short one."""
    if t1 <= t0:
        t1 = t0 + 0.5
    weights = [max(1, len(norm)) for norm, _raw in toks]
    total = sum(weights)
    words: list[dict] = []
    t = t0
    for (_norm, raw), weight in zip(toks, weights):
        dur = (t1 - t0) * weight / total
        words.append({"word": raw, "start": t, "end": t + min(dur, max_word_dur)})
        t += dur
    return _line_object(lid, display_text, words, source=SOURCE_FILL)


def _line_object(lid: int, text: str, words: list[dict], *, source: str = SOURCE) -> dict:
    """Canonical line object; ``start/end`` are None for a hidden line."""
    return {
        "line_id": lid,
        "text": text,
        "words": words,
        "start": words[0]["start"] if words else None,
        "end": words[-1]["end"] if words else None,
        "source": source,
    }


def _shifted_spans(
    cue_spans: Sequence[tuple[float, float]], offset: float
) -> list[tuple[float, float]]:
    """``cue_spans`` moved ``offset`` s onto the audio clock, none before the start."""
    return [(max(0.0, c0 + offset), max(0.0, c0 + offset, c1 + offset)) for c0, c1 in cue_spans]


def _align_section(
    section: Section,
    display_lines: Sequence[str],
    align_lines: Sequence[str],
    spans: list[tuple[float, float]],
    slice_align: Callable[[float, float, str, str], list[dict] | None],
) -> list[dict] | None:
    """Force-align one section's window once and split the words back to its lines; None when
    the aligner failed."""
    sub_text = "\n".join(align_lines[lid] for lid in section.line_ids)
    words = slice_align(
        section.t0, section.t1, sub_text, f"section lines {section.lid_lo}-{section.lid_hi}"
    )
    if words is None:
        return None
    return split_section_to_lines(section, words, display_lines, align_lines, spans)


def _first_pass(
    cue_spans: list[tuple[float, float]],
    display_lines: Sequence[str],
    align_lines: Sequence[str],
    duration: float | None,
    slice_align: Callable[[float, float, str, str], list[dict] | None],
    show_progress: Callable[[list[Section]], Iterable[Section]],
    pad_s: float,
) -> tuple[list[dict], list[Section], list[tuple[float, float]], float, bool]:
    """The section align of every line on its cue span, and the display lead it shows.

    When the lead exceeds ``pad_s``, past which every section window provably clips its
    leading words, the cues are moved onto the audio clock and the song is aligned once more.
    Returns the line objects, their sections, the spans they were aligned on, the first
    pass's lead and whether the song was re-sectioned.
    """

    def align_pass(spans: list[tuple[float, float]]) -> tuple[list[dict], list[Section]]:
        sections = segment_by_gaps(spans, duration=duration)
        logger.info("cue-align: %d cues -> %d sections", len(spans), len(sections))
        objs: list[dict] = []
        for section in show_progress(sections):
            lines = _align_section(section, display_lines, align_lines, spans, slice_align)
            if lines is None:  # every line untimed, for the rescue
                lines = [_line_object(lid, display_lines[lid], []) for lid in section.line_ids]
            objs.extend(lines)
        return objs, sections

    line_objects, sections = align_pass(cue_spans)
    spans = cue_spans
    offset = fit_offset(line_objects, cue_spans, align_lines)
    resectioned = abs(offset) > pad_s
    if resectioned:
        # Beyond the pad, every section window provably clips its leading words; shift the
        # cues onto the audio clock and re-align once.
        logger.info(
            "cue-align: display lead %+.2fs exceeds pad %.2fs; re-sectioning", offset, pad_s
        )
        spans = _shifted_spans(cue_spans, offset)
        line_objects, sections = align_pass(spans)
    return line_objects, sections, spans, offset, resectioned


def _join_backing(
    backed: Backed,
    line_objects: list[dict],
    sections: list[Section],
    spans: list[tuple[float, float]],
    display_lines: Sequence[str],
    align_lines: Sequence[str],
    slice_align: Callable[[float, float, str, str], list[dict] | None],
    show_progress: Callable[[list[Section]], Iterable[Section]],
) -> tuple[list[dict], list[Section]]:
    """The first pass's lines with the kept backing vocals in, in the song's new line ids.

    Only a section holding a line that gained words goes back to the aligner, on its own
    window with the new text; every other line object is the first pass's, untouched. An
    added line has no words, which is what the section pass gives a line it could not time,
    so the rescue times it. When the aligner fails on a section, its lines that gained
    nothing keep the first pass's words and those that gained go to the rescue with none, as
    an added line does. Returns the lines and the sections sent back (in today's ids).
    """
    gained_display, gained_align = backed.old_texts(display_lines, align_lines)
    gaining = [
        section
        for section in sections
        if any(gained_align[lid] != align_lines[lid] for lid in section.line_ids)
    ]
    by_old = {obj["line_id"]: obj for obj in line_objects}
    for section in show_progress(gaining):
        lines = _align_section(section, gained_display, gained_align, spans, slice_align)
        if lines is None:
            lines = [
                _line_object(lid, gained_display[lid], [])
                for lid in section.line_ids
                if gained_align[lid] != align_lines[lid]
            ]
        for obj in lines:
            by_old[obj["line_id"]] = obj
    joined = [
        _line_object(new, backed.display_lines[new], [])
        if old is None
        else {**by_old[old], "line_id": new}
        for new, old in enumerate(backed.old_line_ids)
    ]
    return joined, gaining


def _backing_record(verdicts: list[Verdict], backed: Backed | None, sent: list[Section]) -> dict:
    """What the bundle keeps of the backing-vocal step: every group's verdict and, for a kept
    one, its line and align tokens ``[first, end)`` in the song's new ids; with a keep, each
    line's id in today's list (None for an added line) and the sections sent back to the
    aligner as ``[lid_lo, lid_hi]`` in new ids."""
    groups = []
    for v in verdicts:
        place = backed.placed.get((v.cue, v.group)) if backed else None
        groups.append(
            {
                "cue": v.cue,
                "group": v.group,
                "kind": v.kind,
                "verdict": v.verdict,
                "share": v.share,
                "line_id": place.line_id if place else None,
                "tokens": [place.first, place.end] if place else None,
            }
        )
    record: dict = {"groups": groups}
    if backed is not None:
        new_id = {old: new for new, old in enumerate(backed.old_line_ids) if old is not None}
        record["old_line_ids"] = backed.old_line_ids
        record["aligned_sections"] = [[new_id[s.lid_lo], new_id[s.lid_hi]] for s in sent]
    return record


def _log_backing(verdicts: list[Verdict], backed: Backed | None, sent: list[Section]) -> None:
    def tally(kept: bool) -> str:
        counts = Counter(v.verdict for v in verdicts if v.kept == kept)
        detail = ", ".join(f"{n} {name}" for name, n in sorted(counts.items()))
        return f"{sum(counts.values())} ({detail})"

    added = 0 if backed is None else len(backed.added_line_ids)
    logger.info(
        "cue-align backing vocals: kept %s, dropped %s; %d line(s) added, %d section(s) re-aligned",
        tally(True),
        tally(False),
        added,
        len(sent),
    )


def align_song(
    cue_spans: list[tuple[float, float]],
    display_lines: list[str],
    align_lines: list[str],
    duration: float | None,
    slice_align: Callable[[float, float, str, str], list[dict] | None],
    *,
    pad_s: float = SECTION_PAD_S,
    env: np.ndarray | None = None,
    progress: Callable[[list[Section]], Iterable[Section]] | None = None,
    heard_words: list[dict] | None = None,
    parens: Sequence[ParenCue] = (),
    keep_all_parens: bool = False,
    min_score: float | None = None,
) -> tuple[list[dict], dict, dict, tuple[list[str], list[str]]]:
    """Windowed-align one song from its 1:1 per-line cue spans.

    The cue-align driver: segment the cues into silence-bounded sections
    (:func:`segment_by_gaps`), force-align each section's window once via the
    injected ``slice_align`` (``(t0, t1, text, label) -> absolute-time words or
    None``), split the words back to lines (:func:`split_section_to_lines`), fit
    the display lead (:func:`fit_offset`) and -- when it exceeds ``pad_s``, past
    which every section window clips its leading words -- re-section once on
    offset-shifted cues, then re-pace the lines the align could not place
    (:func:`repace_bad_lines`, with a narrow per-line ``slice_align`` rescue).

    ``duration`` clamps the section/fill windows to the audio; ``None`` (an
    unreadable stem) drops the clamp and the song degrades to cue-paced timing.
    ``env`` (the aligned stem's dB envelope) runs a rescued line's window out to where
    its singing stops (:func:`repace_bad_lines`); ``None`` keeps the caption windows.
    ``heard_words`` (the transcriber's words for the song) let the rescue keep a line the
    transcriber confirms; ``None`` leaves the cue in charge.
    ``parens`` (the sheet's parenthetical groups, :func:`srt_cues.sheet_parens`) are judged
    by ``heard_words`` once the first pass has fitted the display lead, and the kept ones join
    the song's lines (:func:`_join_backing`): an inline group's words go into their line, a
    cue of only a group becomes a line of its own. The rescue then runs on those lines with
    the lead the first pass gives today's lines, and is told which are the added ones, which
    it never looks for where the transcriber heard them, and which of those are shown only
    because the sheet was edited (:func:`repace_bad_lines`). Without ``parens`` or
    ``heard_words``, or with nothing kept, every step and every aligner call is as without
    them. ``keep_all_parens`` keeps the groups the transcript would drop too, for an edited
    sheet (:func:`pikaraoke.lib.backing_vocals.judge`). ``min_score`` sends lines the
    aligner scored low to the rescue too (:func:`repace_bad_lines`).
    All GPU/ffmpeg I/O lives behind ``slice_align``, so this stays pure and
    ``test_cue_align`` can drive it with a stub aligner. Display is injected the
    same way: ``progress`` wraps the per-pass section list (e.g. ``tqdm``) so
    the caller owns the terminal; ``None`` iterates silently.

    Returns ``(line_objects, stats, cue_inputs, lines)``; ``stats`` carries the section
    count, the fitted offset, whether a re-section fired, the repace sub-stats,
    ``aligner_failed`` (the label of every slice the aligner gave up on, which a re-align
    a check refused is not) and, when the step ran, ``backing`` (:func:`_backing_record`).
    ``lines`` is the ``(display_lines, align_lines)`` the line objects were timed against: the inputs, or
    with a keep the song's new lines, whose ids the line objects use.
    ``cue_inputs`` is what the rescue consumed, copied out so a replay re-runs
    :func:`repace_bad_lines` and the edge snaps after it without the aligner:
    ``spans``, the cue spans it was given (shifted by the first pass's offset when the
    song re-sectioned); ``sections``, the line objects the section align produced
    before any rescue (an added line with no words); ``realigns``, one
    ``{line_id, w0, w1, words}`` per one-line re-align in call order (``words`` is the
    aligner's raw result, None when it failed); and, with a keep, ``rescue_offset``, the
    display lead the rescue was given instead of fitting one.
    """
    show_progress = progress or (lambda sections: sections)
    aligner_failed: list[str] = []

    def tracked(t0: float, t1: float, text: str, label: str) -> list[dict] | None:
        words = slice_align(t0, t1, text, label)
        if words is None:
            aligner_failed.append(label)
        return words

    line_objects, sections, spans, offset, resectioned = _first_pass(
        cue_spans, display_lines, align_lines, duration, tracked, show_progress, pad_s
    )

    verdicts = (
        judge(parens, cue_spans, heard_words, offset, keep_all_parens)
        if parens and heard_words is not None
        else []
    )
    backed = (
        with_backing(display_lines, align_lines, cue_spans, parens, verdicts)
        if any(v.kept for v in verdicts)
        else None
    )
    timed_display, timed_align, timed_spans = display_lines, align_lines, spans
    pinned: float | None = None
    sent: list[Section] = []
    if backed is not None:
        # The lead today's lines give, which the new lines would otherwise shift.
        pinned = fit_offset(line_objects, spans, align_lines)
        line_objects, sent = _join_backing(
            backed,
            line_objects,
            sections,
            spans,
            display_lines,
            align_lines,
            tracked,
            show_progress,
        )
        timed_display, timed_align = backed.display_lines, backed.align_lines
        timed_spans = _shifted_spans(backed.spans, offset) if resectioned else backed.spans

    realigns: list[dict] = []

    def realign(lid: int, w0: float, w1: float) -> list[dict] | None:
        words = tracked(w0, w1, timed_align[lid], f"line {lid}")
        realigns.append({"line_id": lid, "w0": w0, "w1": w1, "words": copy.deepcopy(words)})
        return words

    sections_aligned = copy.deepcopy(line_objects)
    line_objects, repace_stats = repace_bad_lines(
        line_objects,
        timed_spans,
        timed_display,
        timed_align,
        duration=duration,
        realign=realign,
        env=env,
        pad_s=pad_s,
        heard_words=heard_words,
        offset=pinned,
        added_lines=[] if backed is None else backed.added_line_ids,
        edited_lines=[] if backed is None else backed.edited_line_ids(verdicts),
        min_score=min_score,
    )
    stats = {
        "n_sections": len(sections),
        "offset_s": round(offset, 3),
        "resectioned": resectioned,
        "repace": repace_stats,
        "aligner_failed": aligner_failed,
    }
    cue_inputs = {"spans": list(timed_spans), "sections": sections_aligned, "realigns": realigns}
    if verdicts:
        stats["backing"] = _backing_record(verdicts, backed, sent)
        _log_backing(verdicts, backed, sent)
    if pinned is not None:
        cue_inputs["rescue_offset"] = pinned
    return line_objects, stats, cue_inputs, (timed_display, timed_align)
