"""Snap line-edge word timings to the vocal stem's energy envelope.

Whisper's word onsets after an instrumental gap are its least reliable
timestamps: cross-attention smears the first word's start back into the
gap, and VAD/silence suppression can't correct it because a separated
vocal stem carries reverb tails and bleed there rather than silence.
Rendered as karaoke, that reads as "first word sweeps early, line
recovers at word 2" (the ASS writer re-anchors at every inter-word gap).

This post-pass repairs it at one point for every timing source. For each
line's first word it searches ``[word1.start, word2.start]`` in the
stem's RMS envelope for the first sustained rise that lands near the
line's own sung level, then shifts the word start forward to it. A
reverb tail decays monotonically, so it cannot fake a rise — the exact
failure mode that defeats an absolute silence threshold. Shifts are
forward-only and bounded by word 2. A line already loud at its claimed
start has no rise to find and is taken as on time, with two exceptions
(see :func:`snap_line_onsets`): the transcriber heard its first word at a
later rise, or it starts on the previous line's held note, where
:mod:`pikaraoke.lib.held_note_onsets` looks for other evidence.
"""

import logging
import subprocess
from pathlib import Path
from typing import NamedTuple

import numpy as np

from pikaraoke.lib import held_note_onsets
from pikaraoke.lib.token_align import _normalize_token

logger = logging.getLogger(__name__)

# Envelope resolution: 50 ms RMS windows every 25 ms at 16 kHz mono.
ENVELOPE_SR = 16000
HOP_S = 0.025
WIN_S = 0.050

# A rise is EDGE_FRAMES of mean level jumping by at least STEP_DB.
STEP_DB = 10.0
EDGE_FRAMES = 3

# The post-rise level must land within this of the line's median sung
# level, so a mid-gap artifact bump can't register as the voice.
NEAR_SUNG_DB = 8.0

# Soft-onset tier: a rise landing this far below the sung level still
# counts if it then SUSTAINS near that level — a quietly sung pickup
# word ("I'm doing...") holds its energy, while a breath bump or reverb
# tail dies within a couple frames. Without this tier the detector
# skips soft pickups and locks onto the louder continuation, turning an
# early word 1 into a late one.
SOFT_NEAR_DB = 16.0
SUSTAIN_S = 0.4
SUSTAIN_NEAR_DB = 12.0

# Snap slightly before the detected rise frame so the sweep catches the
# true attack.
SNAP_MARGIN_S = 0.05

# Shifts below this are within whisper's normal jitter; leave them.
MIN_SHIFT_S = 0.15

# Never shrink word 1 below this, and skip search windows narrower.
MIN_WORD_DUR_S = 0.1

# A loud start the snap took as on time moves anyway when the transcriber
# heard the line's first word this close to the rise it finds. The distance
# is what Ken's ear passed at GATE S (plans/onset-loud-start.md).
HEARD_AGREE_S = 0.25

# A line starting no further than this after the previous line's end starts on it.
TOUCH_GAP_S = 0.15

# Line-end snap: a line-final word has released once the level stays
# below the sung reference (by SUSTAIN_NEAR_DB) for this long. Shorter
# than SUSTAIN_S — it only confirms the fall is a release rather than a
# tremolo dip, not that a word is being sung.
RELEASE_SUSTAIN_S = 0.2

# Extended ends stop this short of the next line's first word.
NEXT_LINE_GAP_S = 0.1

# Lines whose sung reference sits below this are not singing anywhere in
# their claimed span (misplaced over near-silence). With the reference at
# the noise floor every relative check degenerates — "near sung level"
# becomes trivially true — so leave those lines alone. Steady bleed above
# the floor defeats the relative checks the same way, but no envelope
# floor can catch it; such lines are an upstream misplacement problem.
MIN_REF_DB = -45.0

# Intra-line gaps at least this long end a voiced run. The word before
# such a gap is clipped the same way a line-final word is, and a pause is
# the one place inside a line where the envelope can see a release.
RUN_GAP_S = 0.5

# Single-word lines have no words 2..n to reference. A high percentile of
# the word's own claimed span works instead: smeared gap frames are LOW
# outliers, so with >= ~20% of the span genuinely sung the percentile lands
# at the sung level; a span lying wholly in a gap yields a floor-level
# reference that MIN_REF_DB rejects. Validated at 35/36 usable on corpus.
SINGLE_WORD_REF_PCT = 80.0


def decode_samples(audio_path: str | Path) -> np.ndarray:
    """``audio_path`` (any ffmpeg-readable format) as mono float samples at
    :data:`ENVELOPE_SR`.

    Raises ``subprocess.CalledProcessError`` if ffmpeg cannot decode the file.
    """
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(audio_path),
        "-ac",
        "1",
        "-ar",
        str(ENVELOPE_SR),
        "-f",
        "s16le",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def envelope_db(pcm: np.ndarray) -> np.ndarray:
    """dB RMS envelope of :func:`decode_samples` output.

    3-frame median smoothed; one value per :data:`HOP_S`.
    """
    win = int(WIN_S * ENVELOPE_SR)
    hop = int(HOP_S * ENVELOPE_SR)
    if len(pcm) < win:
        return np.full(1, -120.0, dtype=np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(pcm, win)[::hop]
    rms = np.sqrt((frames**2).mean(axis=1))
    db = 20.0 * np.log10(np.maximum(rms, 1e-6))
    if len(db) >= 3:
        db[1:-1] = np.median(np.stack([db[:-2], db[1:-1], db[2:]]), axis=0)
    return db


def rms_envelope_db(audio_path: str | Path) -> np.ndarray:
    """:func:`envelope_db` of ``audio_path``; raises as :func:`decode_samples` does."""
    return envelope_db(decode_samples(audio_path))


class Stem(NamedTuple):
    """One decode of a vocal stem, both fields None when it could not be read."""

    samples: np.ndarray | None
    env: np.ndarray | None


def _decode_or_bail(decode, vocal_path: str | Path, label: str) -> np.ndarray | None:
    try:
        return decode(vocal_path)
    except (subprocess.CalledProcessError, OSError) as exc:
        logger.warning("%s: cannot decode %s (%s); skipped", label, vocal_path, exc)
        return None


def decode_stem(vocal_path: str | Path, label: str) -> Stem:
    """:func:`decode_env_db` for a caller that also needs the samples."""
    samples = _decode_or_bail(decode_samples, vocal_path, label)
    return Stem(samples, None if samples is None else envelope_db(samples))


def decode_env_db(vocal_path: str | Path, label: str) -> np.ndarray | None:
    """Decode ``vocal_path``'s RMS envelope, or None if ffmpeg can't read it.

    Shared decode-or-bail for the snap entry points and the evidence veto;
    a None return is each caller's cue to leave the timings unchanged.
    ``label`` names the pass in the warning.
    """
    return _decode_or_bail(rms_envelope_db, vocal_path, label)


def _sung_level_ref(env: np.ndarray, words: list[dict], end: bool = False) -> float | None:
    """Sung-level reference for the line, or None if its span is empty.

    For 2+ words: the median envelope level over the spans of words 2..n,
    plus word 1's own span when ``end`` is true and word 1 is longer than
    :data:`MIN_WORD_DUR_S`. Word 1 is excluded by default: when its start
    was stretched across a preceding gap, including it drags the reference
    down until reverb tails pass for singing. The end path runs after
    onsets have already repaired that start, so a substantial word 1 is
    safe to include there — and on a line that is mostly one long held
    note plus short trailing words, leaving it out misstates the sung
    level.

    For a single word: the :data:`SINGLE_WORD_REF_PCT` percentile over its
    own claimed span, since there are no words 2..n. Smeared gap frames are
    low outliers, so with enough of the span genuinely sung the percentile
    still lands at the sung level. Independent of ``end``.
    """
    if len(words) == 1:
        w = words[0]
        span_idx = np.arange(int(w["start"] / HOP_S), int(w["end"] / HOP_S) + 1)
        span_idx = span_idx[(span_idx >= 0) & (span_idx < len(env))]
        if len(span_idx) == 0:
            return None
        return float(np.percentile(env[span_idx], SINGLE_WORD_REF_PCT))
    ref_words = words[1:]
    if end and words[0]["end"] - words[0]["start"] > MIN_WORD_DUR_S:
        ref_words = [words[0]] + ref_words
    span_idx = np.concatenate(
        [np.arange(int(w["start"] / HOP_S), int(w["end"] / HOP_S) + 1) for w in ref_words]
    )
    span_idx = span_idx[(span_idx >= 0) & (span_idx < len(env))]
    if len(span_idx) == 0:
        return None
    return float(np.median(env[span_idx]))


def _detect_rise(
    env: np.ndarray, t0: float, t1: float, ref_db: float, trust_bound: bool
) -> float | None:
    """Time of the first qualifying energy rise in ``[t0, t1]``, else None.

    A rise qualifies either by landing near the sung level outright, or
    by landing softly (:data:`SOFT_NEAR_DB`) and then sustaining near
    that level for :data:`SUSTAIN_S`. Either way the voice must then hold
    through to ``t1`` (word 2's start, or word 1's own claimed end on a
    one-word line): word 1's true onset begins a voiced run that
    continues at least that far, while a bump in a noisy reverb tail
    collapses back into the gap.

    A rise within :data:`SUSTAIN_S` of ``t1`` is accepted as already
    continuous with it only when ``trust_bound`` is true, i.e. ``t1`` is
    word 2's start. On a one-word line ``t1`` is the word's own claimed
    end, the timing being doubted, so such a rise is rejected.
    """
    a = max(EDGE_FRAMES, int(t0 / HOP_S))
    b_bound = int(t1 / HOP_S)
    b_env = len(env) - EDGE_FRAMES
    b = min(b_bound, b_env)
    sustain_frames = int(SUSTAIN_S / HOP_S)
    for i in range(a, b):
        pre = env[i - EDGE_FRAMES : i].mean()
        post = env[i : i + EDGE_FRAMES].mean()
        if post - pre < STEP_DB:
            continue
        if post < ref_db - NEAR_SUNG_DB and not (
            post >= ref_db - SOFT_NEAR_DB
            and env[i : i + sustain_frames].mean() >= ref_db - SUSTAIN_NEAR_DB
        ):
            continue
        # A rise within the sustain window of the bound is already
        # continuous with it; the median over that sliver would only
        # measure the attack itself.
        if b - i < sustain_frames:
            # Continuity with the bound is trustworthy only when the
            # bound is independent evidence and lies inside the envelope:
            # onsets near the stem end are unreliable, and a one-word
            # line's bound is its own claimed end.
            if trust_bound and b_bound <= b_env:
                return i * HOP_S
            continue
        if float(np.median(env[i:b])) >= ref_db - SUSTAIN_NEAR_DB:
            return i * HOP_S
    return None


def _search_new_start(
    env: np.ndarray, words: list[dict], ref: float, bound: float
) -> tuple[str, float | None]:
    """Where a searched line's first word moves to, and the exit the search takes.

    ``("snapped", new_start)``, or ``("no_rise", None)`` when no rise qualifies, or
    ``("below_min_shift", None)`` when the move is within whisper's jitter.
    """
    w1s = words[0]["start"]
    onset = _detect_rise(env, w1s, bound, ref, trust_bound=len(words) >= 2)
    if onset is None:
        return "no_rise", None
    new_start = min(max(onset - SNAP_MARGIN_S, w1s), bound - MIN_WORD_DUR_S)
    if new_start - w1s < MIN_SHIFT_S:
        return "below_min_shift", None
    return "snapped", new_start


def _moved_line(obj: dict, new_start: float, bound: float) -> dict:
    """Copy of ``obj`` with its first word starting at ``new_start``."""
    words = obj["words"]
    w1s, w1e = words[0]["start"], words[0]["end"]
    # Whisper's word ends are bounded by the next word's attention, so
    # keep the end when it still lies past the snapped start; otherwise
    # the whole span sat in the gap — carry the duration forward.
    if w1e >= new_start + MIN_WORD_DUR_S:
        new_end = w1e
    else:
        new_end = min(max(new_start + (w1e - w1s), new_start + MIN_WORD_DUR_S), bound)

    new_obj = dict(obj)
    new_obj["words"] = [{**words[0], "start": new_start, "end": new_end}] + words[1:]
    new_obj["start"] = new_start
    return new_obj


def _loud_at_start(env: np.ndarray, words: list[dict], ref: float) -> bool:
    """Whether word 1 is near sung level at its claimed start and across its claimed span.

    Such a line is taken as on time and not searched, or an on-time word followed by an
    intra-line pause would snap to the NEXT word's onset (back-to-back lines leave no quiet
    before word 1 for the rise detector). The span check keeps a loud reverb tail at the
    start from passing as on time: a tail collapses over the span, sustained singing holds.
    """
    w1s, w1e = words[0]["start"], words[0]["end"]
    # Clamp into the envelope like _detect_rise: a first word at/after the stem's end
    # (the envelope omits the final window) would slice empty and warn.
    a = min(max(int(w1s / HOP_S), 0), max(len(env) - EDGE_FRAMES, 0))
    span1 = env[a : max(int(w1e / HOP_S), a + 1)]
    return bool(
        env[a : a + EDGE_FRAMES].mean() >= ref - NEAR_SUNG_DB
        and float(np.median(span1)) >= ref - SUSTAIN_NEAR_DB
    )


def _agrees(start: float, t: float) -> bool:
    return abs(start - t) <= HEARD_AGREE_S


def _heard_near(heard: list[tuple[float, str]], first_word: str, t: float) -> bool:
    """Whether a heard word equal to ``first_word`` starts within :data:`HEARD_AGREE_S` of ``t``.

    ``heard`` is the transcriber's words as ``(start, normalized token)`` pairs.
    """
    token = _normalize_token(first_word)
    return bool(token) and any(
        _agrees(start, t) and heard_token == token for start, heard_token in heard
    )


def _heard_earlier(heard: list[tuple[float, str]], first_word: str, w1s: float, t: float) -> bool:
    """Whether a heard word equal to ``first_word`` starts in ``[w1s, t)`` without agreeing.

    "Agreeing" is :func:`_heard_near`'s test against ``t``. A line whose second word repeats
    its first would otherwise move to a sliver before the second word, passing the
    transcriber's earlier copy of the first.
    """
    token = _normalize_token(first_word)
    return bool(token) and any(
        heard_token == token and w1s <= start < t and not _agrees(start, t)
        for start, heard_token in heard
    )


def _heard_exit(
    env: np.ndarray, words: list[dict], ref: float, bound: float, heard: list[tuple[float, str]]
) -> tuple[str, float | None]:
    """Where an on-time line's first word moves on the heard words, and the exit taken.

    ``("moved", new_start)`` when a heard copy of the first word agrees with the searched
    start; ``("held", None)`` when another copy starts earlier in the line without agreeing
    (:func:`_heard_earlier`); otherwise ``("kept", None)``.
    """
    _, new_start = _search_new_start(env, words, ref, bound)
    first_word = words[0]["word"]
    if new_start is None or not _heard_near(heard, first_word, new_start):
        return "kept", None
    if _heard_earlier(heard, first_word, words[0]["start"], new_start):
        return "held", None
    return "moved", new_start


def _starts_on_previous(
    env: np.ndarray, prev_words: list[dict], start: float, *, runs_on: bool
) -> bool:
    """Whether a line at ``start`` begins on the line before it.

    It does when it starts no more than :data:`TOUCH_GAP_S` after that line's
    end (before the end counts), or, with ``runs_on``, when that line's voice
    runs on to it: the end snap will stretch the last word all the way to this
    start, so the two only look apart until then.
    """
    if start - prev_words[-1]["end"] <= TOUCH_GAP_S:
        return True
    if not runs_on:
        return False
    ref = _sung_level_ref(env, prev_words, end=True)
    if ref is None or ref < MIN_REF_DB:
        return False
    w_end, bound = prev_words[-1]["end"], start - NEXT_LINE_GAP_S
    return bound - w_end >= MIN_SHIFT_S and _voiced_until(env, w_end, ref, bound) == bound


def _move_off_held_notes(
    lines: list[dict],
    env: np.ndarray,
    samples: np.ndarray,
    heard_words: list[dict],
    heard_snapped: set[int | None],
) -> tuple[list[dict], list[dict]]:
    """Move first words off the previous line's held note; ``(lines, moves)``.

    Line by line in order, so the previous line is already final. The previous
    line is the last one before that has words. Where lines without words lie
    between, its voice running on says nothing: they are sung there, unplaced.

    A line whose word 2 is ``guessed`` is left: how far its first word moves is
    measured from word 2, and a guess is no measure.

    A first word the transcriber does not place is guessed from the sound, but not
    on a line in ``heard_snapped`` (line ids already moved on its word) nor on one
    starting over :data:`TOUCH_GAP_S` before the previous line's end: guesses there
    came out late as often as not.
    """
    heard = held_note_onsets.heard_first_words(lines, heard_words)
    out = list(lines)
    moves: list[dict] = []
    prev_words: list[dict] = []
    after_wordless = False
    for i, obj in enumerate(lines):
        words = obj.get("words") or []
        if not words:
            after_wordless = True
            continue
        start = words[0]["start"]
        if (
            len(words) >= 2
            and prev_words
            and not words[1].get("guessed")
            and _starts_on_previous(env, prev_words, start, runs_on=not after_wordless)
        ):
            may_guess = (
                obj.get("line_id") not in heard_snapped
                and prev_words[-1]["end"] - start <= TOUCH_GAP_S
            )
            found = held_note_onsets.sung_start(
                samples,
                ENVELOPE_SR,
                start,
                words[1]["start"],
                heard.get(i),
                may_guess=may_guess,
            )
            if found:
                new_start, by = found
                out[i] = _moved_line(obj, new_start, words[1]["start"])
                moves.append(
                    {
                        "line_id": obj.get("line_id"),
                        "shift_s": round(new_start - start, 3),
                        "by": by,
                    }
                )
        prev_words = out[i]["words"]
        after_wordless = False
    return out, moves


def snap_line_onsets(
    line_objects: list[dict],
    vocal_path: str | Path,
    env: np.ndarray | None = None,
    doubted_sources: frozenset[str] = frozenset(),
    heard_words: list[dict] | None = None,
    heard_timed_sources: frozenset[str] = frozenset(),
    samples: np.ndarray | None = None,
) -> tuple[list[dict], dict]:
    """Snap each line's first word to the detected vocal onset.

    A single-word line is searched up to its own claimed end rather than
    word 2's start (see ``bound`` below). That end is not independent
    evidence, so every rise must pass :func:`_detect_rise`'s continuity
    check over at least :data:`SUSTAIN_S` before it. For a held note this
    is correct: whisper clips the end early, so the claimed end sits
    inside the true run. A staccato word with a wildly long claimed span
    won't snap, and neither will one claimed shorter than about
    ``SUSTAIN_S + SNAP_MARGIN_S + MIN_SHIFT_S`` — the safe direction,
    since the line is merely left untouched rather than moved to a false
    onset.

    A line whose ``source`` is in ``doubted_sources`` is always searched: its
    first word's placement is not evidence that the line is on time. The cue
    route's one-line re-align opens its window before the caption and is
    trimmed to the previous line's end, so a loud claimed start there is
    usually that line's held note, not this line's onset.

    A loud start still counts as on time and this search leaves the line, unless the
    transcriber heard the line's first word at a later rise: the line is
    then searched as a doubted one is, and moves only when a word in
    ``heard_words`` (``word``, ``start``, in song time) equal to its first
    word starts within :data:`HEARD_AGREE_S` of the new start. This is the
    one case a back-to-back line shows, its first word placed on the
    previous line's held note. It stays put, counted in ``n_heard_earlier``,
    when the transcriber also heard that word from the claimed start up to
    the new start without it agreeing: a line whose second word repeats its
    first would otherwise move to a sliver before the second. Where the
    transcriber heard only the second copy, that line still moves. Doubted lines
    and the fired path never consult this. A line whose ``source`` is in
    ``heard_timed_sources`` took its word times from ``heard_words``, so
    its first word would agree with itself and it never takes this exit.
    No ``heard_words`` means no on-time line is searched. These moves are
    counted apart from the snaps, in ``heard_snaps`` / ``n_heard_snapped``.

    Where the previous line's note is held there is often no rise at all, so
    with the stem's ``samples`` (:func:`decode_samples`) a second pass then
    runs over the snapped lines: a line of two or more words that starts on the
    previous one has its first word moved to where
    :func:`~pikaraoke.lib.held_note_onsets.sung_start` puts it, doubted or
    not, unless its word 2 is marked ``guessed``. Lines in ``heard_snaps`` and
    lines overlapping the previous one move only on the transcriber's time, never
    on a guess. Those moves are in
    ``held_moves`` / ``n_held_moved``, each with the estimate that set it
    (``by``), and a line can be there as well as in the lists above. No
    ``samples`` means no such pass: the Chinese route, which was never
    listened to, gives none.

    Returns ``(line_objects, stats)``. Lines are replaced by copies only
    when moved; on decode failure the input is returned unchanged and
    ``stats["bailed"]`` names the reason. ``env`` reuses a precomputed
    :func:`rms_envelope_db` envelope instead of decoding ``vocal_path``.
    """
    if env is None:
        env = decode_env_db(vocal_path, "onset snap")
        if env is None:
            return line_objects, {"bailed": "decode_failed"}

    heard = [(w["start"], _normalize_token(w["word"])) for w in heard_words or []]
    snaps: list[dict] = []
    heard_snaps: list[dict] = []
    n_low_ref = n_heard_earlier = 0
    n_fired = n_no_rise = n_below_min_shift = n_undetectable = n_single_word = 0
    out: list[dict] = []
    for obj in line_objects:
        words = obj.get("words") or []
        if not words:
            out.append(obj)
            continue
        if len(words) == 1:
            n_single_word += 1
        w1s = words[0]["start"]
        bound = words[1]["start"] if len(words) >= 2 else words[0]["end"]
        if bound - w1s < MIN_WORD_DUR_S:
            out.append(obj)
            continue

        ref = _sung_level_ref(env, words)
        if ref is None:
            out.append(obj)
            continue
        if ref < MIN_REF_DB:
            n_low_ref += 1
            out.append(obj)
            continue

        if obj.get("source") not in doubted_sources and _loud_at_start(env, words, ref):
            # On time unless the transcriber heard this line's first word at
            # a later rise. Never counted among the fired lines.
            if not heard or obj.get("source") in heard_timed_sources:
                out.append(obj)
                continue
            exit_name, new_start = _heard_exit(env, words, ref, bound, heard)
            if exit_name == "held":
                n_heard_earlier += 1
            moves = heard_snaps
        else:
            n_fired += 1
            lo = min(int(w1s / HOP_S), len(env) - 1)
            hi = min(max(int(bound / HOP_S), lo + 1), len(env))
            p20 = float(np.percentile(env[lo:hi], 20))
            if ref - p20 < STEP_DB:
                n_undetectable += 1
            exit_name, new_start = _search_new_start(env, words, ref, bound)
            if exit_name == "no_rise":
                n_no_rise += 1
            elif exit_name == "below_min_shift":
                n_below_min_shift += 1
            moves = snaps

        if new_start is None:
            out.append(obj)
            continue
        out.append(_moved_line(obj, new_start, bound))
        moves.append({"line_id": obj.get("line_id"), "shift_s": round(new_start - w1s, 3)})

    held_moves: list[dict] = []
    if samples is not None:
        heard_snapped = {move["line_id"] for move in heard_snaps}
        out, held_moves = _move_off_held_notes(out, env, samples, heard_words or [], heard_snapped)

    # Invariant: n_fired == n_snapped + n_no_rise + n_below_min_shift.
    # Invariant: n_heard_snapped == len(heard_snaps); those lines are not among n_fired.
    stats = {
        "n_lines": len(line_objects),
        "n_snapped": len(snaps),
        "n_heard_snapped": len(heard_snaps),
        "n_heard_earlier": n_heard_earlier,
        "n_low_ref": n_low_ref,
        "n_fired": n_fired,
        "n_no_rise": n_no_rise,
        "n_below_min_shift": n_below_min_shift,
        "n_undetectable": n_undetectable,
        "n_single_word": n_single_word,
        "snaps": snaps,
        "heard_snaps": heard_snaps,
        "n_held_moved": len(held_moves),
        "held_moves": held_moves,
    }
    moved = snaps + heard_snaps
    if moved:
        logger.info(
            "onset snap: %d/%d line starts moved forward (max %+.2fs)",
            len(moved),
            len(line_objects),
            max(s["shift_s"] for s in moved),
        )
    if held_moves:
        logger.info("onset snap: %d line starts moved off a held note", len(held_moves))
    return out, stats


def _run_last_indices(words: list[dict]) -> list[int]:
    """Indices of the words that end a voiced run.

    Every word followed by a gap of at least :data:`RUN_GAP_S`, plus the
    line's last word. Whisper clips a held word before an intra-line pause
    for the same reason it clips a line-final one, and the pause is where
    the envelope can see the release, so both get the same repair. A line
    with no such gap yields just its last word.
    """
    return [
        k for k in range(len(words) - 1) if words[k + 1]["start"] - words[k]["end"] >= RUN_GAP_S
    ] + [len(words) - 1]


def _voiced_until(env: np.ndarray, w_end: float, ref: float, bound: float) -> float | None:
    """How long the voice holds a word past its claimed end, no further than ``bound``.

    None when the level has already fallen away at ``w_end``: the end is
    plausibly right, so a correctly ended staccato word is never touched.
    Otherwise the first point where the level stays below the sung reference
    for :data:`RELEASE_SUSTAIN_S` (a tremolo dip recovers within a couple
    frames and does not qualify), or ``bound`` itself when there is none: the
    voice runs on into it (a melisma). Only full-length windows count -- near
    the bound or the envelope end a truncated window would let a single quiet
    frame (or the next run's audio) pass for a sustained fall.
    """
    e = min(max(int(w_end / HOP_S), 0), max(len(env) - EDGE_FRAMES, 0))
    if env[e : e + EDGE_FRAMES].mean() < ref - NEAR_SUNG_DB:
        return None
    release_frames = int(RELEASE_SUSTAIN_S / HOP_S)
    b = min(int(bound / HOP_S), len(env))
    for i in range(e, b - release_frames + 1):
        if env[i : i + release_frames].mean() < ref - SUSTAIN_NEAR_DB:
            return i * HOP_S
    return bound


def snap_line_ends(
    line_objects: list[dict], vocal_path: str | Path, env: np.ndarray | None = None
) -> tuple[list[dict], dict]:
    """Extend each clipped run-final word to the vocal release.

    Mirror of :func:`snap_line_onsets` for ends: whisper truncates a held
    word because nothing anchors its end once the phonetic content stops,
    so the karaoke fill finishes while the note still sounds. For each
    word that ends a voiced run (see :func:`_run_last_indices`) and is
    still near the line's sung level at its claimed end (evidence of
    clipping), the end is pushed forward to the first sustained fall below
    that level. Gated this way the detector never models a hold duration —
    it traces the voiced run the word is already inside until the run
    ends. Extensions are forward-only and bounded by the next run's first
    word, or by the next line's, so a correctly ended word is never made
    worse.

    A single-word line's reference comes from its own claimed span (see
    :func:`_sung_level_ref`). Because onsets run first, that span is
    already the snapped, cleaner one by the time this reference is taken.

    Returns ``(line_objects, stats)`` with the same copy, bail, and
    ``env`` reuse semantics as :func:`snap_line_onsets`.
    """
    if env is None:
        env = decode_env_db(vocal_path, "end snap")
        if env is None:
            return line_objects, {"bailed": "decode_failed"}

    extends: list[dict] = []
    n_fired = n_low_ref = n_below_min_shift = n_single_word = n_runs = 0
    out: list[dict] = []
    for idx, obj in enumerate(line_objects):
        words = obj.get("words") or []
        if not words:
            out.append(obj)
            continue
        if len(words) == 1:
            n_single_word += 1
        run_ends = _run_last_indices(words)
        n_runs += len(run_ends)

        line_bound = len(env) * HOP_S
        for nxt in line_objects[idx + 1 :]:
            nxt_words = nxt.get("words") or []
            if nxt_words:
                line_bound = nxt_words[0]["start"] - NEXT_LINE_GAP_S
                break

        # An interior run stops short of the next run's first word — a raw
        # whisper start, since onsets only ever move a line's first word;
        # only the last run stops short of the next line's, which onsets
        # have already snapped. Runs with no room to extend are dropped
        # before the reference is taken, so n_low_ref keeps counting the
        # lines this pass could otherwise have repaired.
        bounds = {
            j: (words[j + 1]["start"] - NEXT_LINE_GAP_S if j + 1 < len(words) else line_bound)
            for j in run_ends
        }
        candidates = [j for j in run_ends if bounds[j] - words[j]["end"] >= MIN_SHIFT_S]
        if not candidates:
            out.append(obj)
            continue

        # end=True: onsets already ran, so a substantial word 1 no longer
        # needs excluding to protect the reference from onset smear, and
        # including it fixes lines that are mostly one held note plus
        # short trailing words. A run-final word's own claimed span is
        # genuinely sung either way — a clipped span is a subset of the
        # true one — so referencing it is fair regardless.
        ref = _sung_level_ref(env, words, end=True)
        if ref is None:
            out.append(obj)
            continue
        if ref < MIN_REF_DB:
            n_low_ref += 1
            out.append(obj)
            continue

        new_words = list(words)
        for j in candidates:
            w_end = words[j]["end"]
            bound = bounds[j]

            new_end = _voiced_until(env, w_end, ref, bound)
            if new_end is None:
                continue
            n_fired += 1
            if new_end - w_end < MIN_SHIFT_S:
                n_below_min_shift += 1
                continue

            new_words[j] = {**words[j], "end": new_end}
            extends.append(
                {
                    "line_id": obj.get("line_id"),
                    "word_idx": j,
                    "extend_s": round(new_end - w_end, 3),
                    # No release found before the bound — the
                    # harmony/melisma blind-spot suspects.
                    "to_bound": new_end == bound,
                }
            )

        if new_words == words:
            out.append(obj)
            continue
        new_obj = dict(obj)
        new_obj["words"] = new_words
        new_obj["end"] = new_words[-1]["end"]
        out.append(new_obj)

    # Invariant: n_fired == n_extended + n_below_min_shift, per run.
    stats = {
        "n_lines": len(line_objects),
        "n_runs": n_runs,
        "n_low_ref": n_low_ref,
        "n_fired": n_fired,
        "n_below_min_shift": n_below_min_shift,
        "n_extended": len(extends),
        "n_single_word": n_single_word,
        "extends": extends,
    }
    if extends:
        logger.info(
            "end snap: %d/%d run ends extended (max %+.2fs)",
            len(extends),
            n_runs,
            max(s["extend_s"] for s in extends),
        )
    return out, stats


def snap_line_edges(
    line_objects: list[dict],
    vocal_path: str | Path,
    env: np.ndarray | None = None,
    doubted_sources: frozenset[str] = frozenset(),
    heard_words: list[dict] | None = None,
    heard_timed_sources: frozenset[str] = frozenset(),
    samples: np.ndarray | None = None,
) -> tuple[list[dict], dict]:
    """Run the onset and end snaps sharing a single envelope decode.

    Onsets first: a snapped-forward line start widens the room the
    previous line's end may legitimately extend into. ``env`` reuses a
    precomputed :func:`rms_envelope_db` envelope instead of decoding
    ``vocal_path`` (the stage shares it with the evidence veto).
    ``doubted_sources``, ``heard_words``, ``heard_timed_sources`` and ``samples``
    as in :func:`snap_line_onsets`; the previous line's last word then follows its
    held note into whatever room a moved start opened.
    """
    if env is None:
        env = decode_env_db(vocal_path, "edge snap")
        if env is None:
            return line_objects, {"bailed": "decode_failed"}
    out, onset_stats = snap_line_onsets(
        line_objects, vocal_path, env, doubted_sources, heard_words, heard_timed_sources, samples
    )
    out, end_stats = snap_line_ends(out, vocal_path, env)
    return out, {"onset": onset_stats, "end": end_stats}
