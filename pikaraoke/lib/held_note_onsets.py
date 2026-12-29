"""Where the first word of a line that starts on a held note is really sung.

The previous line's last word is often still sounding at a line's claimed start,
so the start is loud and the envelope shows no rise at the true one. This finds
it by other evidence: the transcriber's time for the word, or else a guess from
the strongest change of sound short of word 2. Which lines are asked about, and
which may be guessed, is :func:`pikaraoke.lib.onset_snap.snap_line_onsets`'s call.
"""

from collections import defaultdict

import numpy as np

from pikaraoke.lib.token_align import _normalize_token

# Lines whose word 2 is closer to their start than this are left alone: the
# listen that passed the rule heard no others.
MIN_WORD2_GAP_S = 0.8

# The transcriber's time is used when it falls no further than this before word 2.
HEARD_REACH_S = 0.8

# A first word moves at least this far, and lands this far short of word 2.
MIN_MOVE_S = 0.5
WORD2_MARGIN_S = 0.1

# The change of sound is looked for from SEARCH_BACK_S before word 2 (never
# within SEARCH_CLEAR_S of the line's start), favouring a point BELL_BACK_S
# before word 2.
SEARCH_BACK_S = 1.0
SEARCH_CLEAR_S = 0.15
BELL_BACK_S = 0.35
BELL_WIDTH_S = 0.25

# A guess moves words late more often than the transcriber's time does, so it is
# kept only when it is gross, and the word goes short of it: an early start reads
# better than a late one. A first word heard well before the line's start says
# the fault is not this one, and there is no guess then.
GUESS_MIN_MOVE_S = 1.0
GUESS_LEAD_S = 0.25
GUESS_HEARD_EARLY_S = 0.25

# The excerpt measured. Its loudest band sets the floor, so a longer or shorter
# one can give another answer.
LEAD_S = 0.5
TAIL_S = 0.6
FLOOR_DB = 60.0

# Spectrum, in samples of the 16 kHz stem: a window every HOP, BANDS log-spaced
# bands, and CONTEXT frames compared on each side of a point.
WINDOW = 512
HOP = 160
BANDS = 32
BAND_RANGE_HZ = (100, 7500)
CONTEXT = 6

# Matching shown words to heard ones: the furthest apart a pair can start, and
# the score each second apart takes from the 1 a match is worth.
MATCH_REACH_S = 7.0
MATCH_COST_PER_S = 0.11


def heard_first_words(lines: list[dict], heard_words: list[dict]) -> dict[int, float]:
    """The heard start of each line's first word, by index into ``lines``.

    The whole song's shown words are matched to the heard words in order, so a
    repeated word takes the copy that fits the words around it, which a look at
    one word alone cannot do. A line whose first word was not heard is absent.
    """
    shown = [
        (line, k, word)
        for line, obj in enumerate(lines)
        for k, word in enumerate(obj.get("words") or [])
    ]
    copies: dict[str, list[int]] = defaultdict(list)
    for j, heard in enumerate(heard_words):
        if token := _normalize_token(heard["word"]):
            copies[token].append(j)

    # score[j]: the best total for the shown words so far, using the first j heard.
    n = len(heard_words)
    score = np.zeros(n + 1)
    trail = []
    for _, _, word in shown:
        taken = score.copy()
        source = np.full(n + 1, -1)
        for j in copies.get(_normalize_token(word["word"]), ()):
            apart = abs(heard_words[j]["start"] - word["start"])
            total = score[j] + 1 - MATCH_COST_PER_S * apart
            if apart <= MATCH_REACH_S and total > taken[j + 1]:
                taken[j + 1], source[j + 1] = total, j
        score = np.maximum.accumulate(taken)
        rose = np.r_[True, taken[1:] > score[:-1]]
        trail.append((np.maximum.accumulate(np.where(rose, np.arange(n + 1), 0)), source))

    found: dict[int, float] = {}
    j = n
    for (line, k, _), (best_at, source) in zip(reversed(shown), reversed(trail)):
        j = best_at[j]
        if source[j] >= 0:
            j = source[j]
            if k == 0:
                found[line] = heard_words[j]["start"]
    return found


def sung_start(
    samples: np.ndarray,
    sample_rate: int,
    start: float,
    word2_start: float,
    heard_start: float | None,
    *,
    may_guess: bool,
) -> tuple[float, str] | None:
    """Where a first word claimed at ``start`` is sung, or None to leave it there.

    Returns the time and which estimate set it: ``"heard"`` (the transcriber's
    ``heard_start``) or ``"sound"`` (a guess from the change of sound in
    ``samples``, made only with ``may_guess``).
    """
    if word2_start - start < MIN_WORD2_GAP_S:
        return None
    if heard_start is not None and word2_start - heard_start <= HEARD_REACH_S:
        if start + MIN_MOVE_S <= heard_start <= word2_start - WORD2_MARGIN_S:
            return heard_start, "heard"
        return None
    if not may_guess or (heard_start is not None and start - heard_start > GUESS_HEARD_EARLY_S):
        return None
    change_at = _change_of_sound(samples, sample_rate, start, word2_start)
    if change_at is None or change_at - start < GUESS_MIN_MOVE_S:
        return None
    return change_at - GUESS_LEAD_S, "sound"


def _change_of_sound(
    samples: np.ndarray, sample_rate: int, start: float, word2_start: float
) -> float | None:
    """Time of the strongest change of sound short of word 2, weighted towards
    where a first word usually begins. None when the stem ends before the search does.

    A change is the difference between the spectrum just before a point and
    just after it, up or down: a new word over a held note changes the sound
    without getting louder.
    """
    t0 = max(0.0, start - LEAD_S)
    excerpt = samples[round(t0 * sample_rate) : round((word2_start + TAIL_S) * sample_rate)]
    if len(excerpt) < WINDOW:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(excerpt, WINDOW)[::HOP]
    power = np.abs(np.fft.rfft(frames * np.hanning(WINDOW), axis=1)) ** 2
    edges = np.unique((np.geomspace(*BAND_RANGE_HZ, BANDS + 1) / sample_rate * WINDOW).astype(int))
    bands = np.stack([power[:, a:b].mean(axis=1) for a, b in zip(edges, edges[1:])], axis=1)
    db = 10 * np.log10(bands + 1e-7)
    db = np.maximum(db, db.max() - FLOOR_DB)

    hop_s = HOP / sample_rate
    a = int((max(start + SEARCH_CLEAR_S, word2_start - SEARCH_BACK_S) - t0) / hop_s)
    b = min(int((word2_start - WORD2_MARGIN_S - t0) / hop_s), len(db) - CONTEXT)
    if b <= a:
        return None
    change = np.array(
        [
            np.abs(db[i : i + CONTEXT].mean(axis=0) - db[i - CONTEXT : i].mean(axis=0)).mean()
            for i in range(a, b)
        ]
    )
    times = t0 + np.arange(a, b) * hop_s
    bell = np.exp(-0.5 * ((times - (word2_start - BELL_BACK_S)) / BELL_WIDTH_S) ** 2)
    return float(times[np.argmax(change * bell)])
