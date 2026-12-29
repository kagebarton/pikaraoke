"""Unit tests for the line-initial onset snap post-pass."""

import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from pikaraoke.lib import onset_snap
from pikaraoke.lib.onset_snap import (
    ENVELOPE_SR,
    HOP_S,
    decode_stem,
    envelope_db,
    rms_envelope_db,
    snap_line_edges,
    snap_line_ends,
    snap_line_onsets,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _env(total_s: float, segments: list[tuple[float, float, float]]) -> np.ndarray:
    """dB envelope: -60 everywhere except the given (t0, t1, level) spans."""
    env = np.full(int(total_s / HOP_S), -60.0)
    for t0, t1, level in segments:
        env[int(t0 / HOP_S) : int(t1 / HOP_S)] = level
    return env


def _line(*spans: tuple[float, float], **extra) -> dict:
    words = [{"word": f"w{i}", "start": s, "end": e} for i, (s, e) in enumerate(spans)]
    return {
        "words": words,
        "start": words[0]["start"] if words else None,
        "end": words[-1]["end"] if words else None,
        **extra,
    }


@pytest.fixture
def use_env(monkeypatch):
    """Inject a synthetic envelope in place of the ffmpeg decode."""

    def _install(env: np.ndarray) -> None:
        monkeypatch.setattr(onset_snap, "rms_envelope_db", lambda path: env)

    return _install


# ---------------------------------------------------------------------------
# snap_line_onsets
# ---------------------------------------------------------------------------


class TestSnapLineOnsets:
    def test_reverb_tail_start_snaps_to_rise(self, use_env):
        # Previous line to 1.0s, -40dB tail to 2.2s, voice at -28dB after.
        use_env(_env(5.0, [(0.0, 1.0, -30.0), (1.0, 2.2, -40.0), (2.2, 4.5, -28.0)]))
        obj = _line((1.2, 1.4), (2.5, 2.7), (3.0, 4.0), line_id=3)
        obj["words"][0]["probability"] = 0.9

        out, stats = snap_line_onsets([obj], "vocal.wav")

        w1 = out[0]["words"][0]
        assert w1["start"] == pytest.approx(2.15, abs=0.05)
        # Original end sat inside the gap: duration carried forward instead.
        assert w1["end"] == pytest.approx(w1["start"] + 0.2, abs=0.05)
        assert w1["probability"] == 0.9
        assert out[0]["start"] == w1["start"]
        assert out[0]["words"][1:] == obj["words"][1:]
        assert stats["n_snapped"] == 1
        assert stats["snaps"][0]["line_id"] == 3
        assert stats["snaps"][0]["shift_s"] == pytest.approx(0.95, abs=0.05)

    def test_plausible_end_is_kept(self, use_env):
        use_env(_env(5.0, [(1.0, 2.2, -40.0), (2.2, 4.5, -28.0)]))
        obj = _line((1.2, 3.4), (3.5, 3.7), (3.8, 4.0))

        out, _ = snap_line_onsets([obj], "vocal.wav")

        assert out[0]["words"][0]["start"] == pytest.approx(2.15, abs=0.05)
        assert out[0]["words"][0]["end"] == 3.4

    def test_on_time_line_untouched(self, use_env):
        use_env(_env(5.0, [(1.2, 4.0, -28.0)]))
        obj = _line((1.2, 1.5), (1.8, 2.0), (2.5, 4.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_snapped"] == 0

    def test_no_rise_untouched(self, use_env):
        # Flat -50dB: the reference is -50, below MIN_REF_DB, so the
        # low-ref gate claims this line before rise detection is reached.
        use_env(np.full(200, -50.0))
        obj = _line((1.2, 1.4), (2.5, 2.7), (3.0, 4.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_low_ref"] == 1
        assert stats["n_fired"] == 0
        assert stats["n_snapped"] == 0

    def test_step_below_threshold_counts_no_rise(self, use_env):
        # The guard fails (-41 < ref-8 = -40) so the line fires, but the
        # only step in the search window is -41 -> -32, 9dB < STEP_DB: no
        # rise qualifies.
        use_env(_env(5.0, [(0.5, 2.5, -41.0), (2.5, 4.5, -32.0)]))
        obj = _line((1.2, 1.4), (2.5, 2.7), (3.0, 4.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_fired"] == 1
        assert stats["n_no_rise"] == 1
        assert stats["n_below_min_shift"] == 0
        assert stats["n_snapped"] == 0

    def test_shift_below_jitter_threshold_untouched(self, use_env):
        use_env(_env(5.0, [(1.3, 4.0, -28.0)]))
        obj = _line((1.2, 1.5), (1.8, 2.0), (2.5, 4.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_fired"] == 1
        assert stats["n_below_min_shift"] == 1
        assert stats["n_no_rise"] == 0
        assert stats["n_snapped"] == 0

    def test_gap_artifact_below_sung_level_rejected(self, use_env):
        # A -45dB bump mid-gap is a >10dB step but lands far below the
        # line's -28dB sung level; the snap must wait for the real rise.
        use_env(_env(5.0, [(1.5, 1.9, -45.0), (2.2, 4.5, -28.0)]))
        obj = _line((1.2, 1.4), (2.5, 2.7), (3.0, 4.0))

        out, _ = snap_line_onsets([obj], "vocal.wav")

        assert out[0]["words"][0]["start"] == pytest.approx(2.15, abs=0.05)

    def test_soft_pickup_word_accepted(self, use_env):
        # A quietly sung pickup ("I'm doing...") sits well below the
        # line's belted level but sustains; the snap must land on it,
        # not skip ahead to the louder continuation at 2.6s.
        use_env(_env(5.0, [(2.0, 2.5, -38.0), (2.6, 4.5, -28.0)]))
        obj = _line((1.2, 1.4), (2.9, 3.1), (3.3, 4.0))

        out, _ = snap_line_onsets([obj], "vocal.wav")

        assert out[0]["words"][0]["start"] == pytest.approx(1.95, abs=0.05)

    def test_unsustained_soft_bump_rejected(self, use_env):
        # A breath bump has the same soft level but dies immediately;
        # the snap must wait for the real rise at 2.6s.
        use_env(_env(5.0, [(2.0, 2.1, -38.0), (2.6, 4.5, -28.0)]))
        obj = _line((1.2, 1.4), (2.9, 3.1), (3.3, 4.0))

        out, _ = snap_line_onsets([obj], "vocal.wav")

        assert out[0]["words"][0]["start"] == pytest.approx(2.55, abs=0.05)

    def test_stretched_word_over_tail_and_silence_snaps(self, use_env):
        # Word 1 stretched from the previous line's loud, bumpy reverb
        # tail across silence to just before word 2 (Bye Bye Bye's 5s
        # {\kf498}). Three traps at once: the tail at the claimed start
        # is within NEAR_SUNG_DB of the sung level (the on-time guard
        # must see the span collapse and not fire); word 1's own span
        # must not drag the sung-level reference down; and the tail's
        # sustained bump at 1.6s must fail the continuity-to-word-2
        # check so the snap reaches the real onset at 4.2s.
        use_env(
            _env(
                7.0,
                [
                    (0.0, 1.0, -28.0),
                    (1.0, 1.4, -30.0),
                    (1.6, 2.2, -27.0),
                    (2.2, 4.2, -90.0),
                    (4.2, 5.5, -26.0),
                ],
            )
        )
        obj = _line((1.05, 4.3), (4.4, 4.7))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        w1 = out[0]["words"][0]
        assert w1["start"] == pytest.approx(4.15, abs=0.05)
        assert w1["end"] == 4.3
        assert stats["n_snapped"] == 1

    def test_soft_rise_just_before_word2_accepted(self, use_env):
        # A soft attack landing within the sustain window of word 2
        # ("A" right before "kingdom") is already continuous with it;
        # the continuity median over that sliver must not reject it.
        use_env(_env(5.0, [(2.3, 2.375, -42.0), (2.375, 2.5, -52.0), (2.5, 3.5, -28.0)]))
        obj = _line((1.0, 2.4), (2.5, 2.8), (3.0, 3.5))

        out, _ = snap_line_onsets([obj], "vocal.wav")

        assert out[0]["words"][0]["start"] == pytest.approx(2.25, abs=0.05)

    def test_rise_truncated_by_stem_end_rejected(self, use_env):
        # The envelope ends at 5.0s (len(env)=200, b_env=197). Word 2 starts
        # at 4.95 (b_bound=198 > b_env), so the window is env-truncated, not
        # word-2-proximate. The soft tier accepts frame 187, one hop before
        # the 4.7s step, where b - i = 10 < sustain_frames = 16 -- the trust
        # branch fires, but b_bound > b_env means it must not trust it.
        use_env(_env(5.0, [(4.7, 5.0, -20.0)]))
        obj = _line((3.0, 4.6), (4.95, 5.4))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_no_rise"] == 1

    def test_on_time_word_before_pause_untouched(self, use_env):
        # Back-to-back lines leave no quiet before word 1. An on-time
        # staccato word followed by an intra-line pause must not get
        # snapped to word 2's onset.
        use_env(_env(5.0, [(0.0, 1.5, -28.0), (2.5, 3.5, -28.0)]))
        obj = _line((1.2, 1.5), (2.5, 2.8), (3.0, 3.5))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_snapped"] == 0

    def test_doubted_source_is_searched_past_a_loud_start(self, use_env):
        # Word 1 claims the previous line's held note (loud to 1.5 s); the
        # line's own voice rises at 2.2 s. Taken as on time unless doubted.
        use_env(_env(5.0, [(0.0, 1.5, -28.0), (2.2, 4.5, -28.0)]))
        plain = _line((1.2, 1.6), (2.5, 2.7), (3.0, 4.0), source="cue_align")
        doubted = _line((1.2, 1.6), (2.5, 2.7), (3.0, 4.0), source="cue_align_line")

        out, stats = snap_line_onsets(
            [plain, doubted], "vocal.wav", doubted_sources=frozenset({"cue_align_line"})
        )

        assert out[0] is plain
        assert out[1]["words"][0]["start"] == pytest.approx(2.15, abs=0.05)
        assert stats["n_snapped"] == 1

    def test_doubted_source_without_a_rise_untouched(self, use_env):
        use_env(_env(5.0, [(0.0, 4.5, -28.0)]))
        obj = _line((1.2, 1.6), (2.5, 2.7), (3.0, 4.0), source="cue_align_line")

        out, stats = snap_line_onsets(
            [obj], "vocal.wav", doubted_sources=frozenset({"cue_align_line"})
        )

        assert out[0] is obj
        assert stats["n_no_rise"] == 1

    def test_line_in_silence_untouched(self, use_env):
        # Without the gate the on-time guard's start check (-60 >= ref-8)
        # is False here, so it would NOT catch this line, and the 12dB
        # bump at 2.5s would pass the rise detector and snap to 2.45 --
        # this construction actually discriminates the new gate.
        use_env(_env(8.0, [(2.5, 3.0, -48.0), (3.2, 4.0, -50.0)]))
        obj = _line((2.0, 3.0), (3.2, 3.5), (3.6, 4.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_low_ref"] == 1
        assert stats["n_snapped"] == 0

    def test_empty_words_skipped(self, use_env):
        use_env(_env(5.0, [(2.2, 4.5, -28.0)]))
        empty = {"words": [], "start": None, "end": None}

        out, stats = snap_line_onsets([empty], "vocal.wav")

        assert out == [empty]
        assert stats["n_snapped"] == 0

    def test_single_word_smeared_start_snaps(self, use_env):
        # A single-word line's reference comes from its own claimed span
        # (80th percentile): 60 of 121 frames are the sung patch, enough
        # for the percentile to land at sung level and reject on-time.
        use_env(_env(8.0, [(3.5, 5.0, -20.0)]))
        obj = _line((2.0, 5.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0]["words"][0]["start"] == pytest.approx(3.425, abs=0.01)
        assert out[0]["words"][0]["end"] == pytest.approx(5.0, abs=0.01)
        assert stats["n_snapped"] == 1

    def test_single_word_on_time_untouched(self, use_env):
        use_env(_env(8.0, [(2.0, 4.0, -20.0)]))
        obj = _line((2.0, 4.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_fired"] == 0

    def test_single_word_in_silence_untouched(self, use_env):
        # pct80 over a wholly-unsung span sits at the floor, below
        # MIN_REF_DB, on both the onset and end paths.
        use_env(_env(12.0, [(1.0, 4.0, -28.0)]))
        obj = _line((6.0, 7.0))

        out, stats = snap_line_onsets([obj], "vocal.wav")
        assert out[0] is obj
        assert stats["n_low_ref"] == 1

        out, stats = snap_line_ends([obj], "vocal.wav")
        assert out[0] is obj
        assert stats["n_low_ref"] == 1

    def test_single_word_rise_near_own_end_rejected(self, use_env):
        # A 150 ms bump near the end of a 0.5 s one-word span sets its own
        # pct80 reference and rises within SUSTAIN_S of the claimed end.
        # That end is the timing being doubted, so the rise gets no
        # continuity shortcut and the line is left alone.
        use_env(_env(5.0, [(2.3, 2.45, -20.0)]))
        obj = _line((2.0, 2.5))
        out, stats = snap_line_onsets([obj], "vocals.wav")
        assert out[0] is obj
        assert stats["n_fired"] == 1
        assert stats["n_no_rise"] == 1

    @pytest.mark.parametrize(
        "exc",
        [
            FileNotFoundError("missing.wav"),
            PermissionError("ffmpeg not executable"),
            subprocess.CalledProcessError(1, "ffmpeg"),
        ],
    )
    def test_decode_failure_bails(self, monkeypatch, exc):
        # Any ffmpeg failure (missing, non-executable, nonzero exit) must
        # bail gracefully, not crash the alignment stage.
        def boom(path):
            raise exc

        monkeypatch.setattr(onset_snap, "rms_envelope_db", boom)
        obj = _line((1.2, 1.4), (2.5, 2.7))

        out, stats = snap_line_onsets([obj], "missing.wav")

        assert out == [obj]
        assert stats["bailed"] == "decode_failed"


# ---------------------------------------------------------------------------
# snap_line_onsets: a loud start the transcriber heard at a later rise
# ---------------------------------------------------------------------------

# The previous line's note is held to 1.5 s and this line's voice rises at 2.2 s.
HELD_NOTE = [(0.0, 1.5, -28.0), (2.2, 4.5, -28.0)]
HELD_SPANS = [(1.2, 1.6), (2.5, 2.7), (3.0, 4.0)]
DOUBTED = frozenset({"cue_align_line"})
# The first word is loud at its claimed start; the voice comes back at word 2.
REPEATED_NOTES = [(0.0, 1.5, -28.0), (2.5, 3.5, -28.0)]
REPEATED_SPANS = [(1.2, 1.5), (2.5, 2.8), (3.0, 3.5)]


def _heard(*words: tuple[str, float]) -> list[dict]:
    return [{"word": word, "start": start, "end": start + 0.3} for word, start in words]


def _doubted_start(env: np.ndarray, spans: list[tuple[float, float]]) -> float:
    """Where the snap puts the line's first word when it searches the line as doubted."""
    out, _ = snap_line_onsets([_line(*spans, source="cue_align_line")], "", env, DOUBTED)
    return out[0]["words"][0]["start"]


class TestHeardLoudStart:
    @pytest.fixture
    def repeated(self):
        # Word 2 repeats word 1: an on-time word followed by a pause, then the same word.
        env = _env(5.0, REPEATED_NOTES)
        obj = _line(*REPEATED_SPANS, source="cue_align", line_id=3)
        obj["words"][1]["word"] = "w0"
        return env, obj, _doubted_start(env, REPEATED_SPANS)

    @pytest.fixture
    def held(self):
        env = _env(5.0, HELD_NOTE)
        return (
            env,
            _line(*HELD_SPANS, source="cue_align", line_id=3),
            _doubted_start(env, HELD_SPANS),
        )

    def test_a_loud_start_moves_where_the_transcriber_heard_the_word(self, held):
        env, obj, doubted = held

        out, stats = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", doubted + 0.2)))

        assert doubted == pytest.approx(2.15, abs=0.05)
        assert out[0]["words"][0]["start"] == doubted
        assert out[0]["start"] == doubted
        assert stats["n_heard_snapped"] == 1
        assert stats["heard_snaps"][0]["line_id"] == 3
        assert stats["heard_snaps"][0]["shift_s"] == pytest.approx(doubted - 1.2, abs=0.001)
        assert stats["n_snapped"] == 0
        assert stats["n_fired"] == 0

    def test_a_heard_word_too_far_after_the_new_start_leaves_the_line(self, held):
        env, obj, doubted = held

        out, stats = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", doubted + 0.3)))

        assert out[0] is obj
        assert stats["n_heard_snapped"] == 0

    def test_a_heard_word_well_before_the_new_start_leaves_the_line(self, held):
        env, obj, doubted = held

        out, _ = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", doubted - 0.4)))

        assert out[0] is obj

    def test_a_heard_word_before_the_new_start_agrees(self, held):
        env, obj, doubted = held

        out, stats = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", doubted - 0.2)))

        assert out[0]["words"][0]["start"] == doubted
        assert stats["n_heard_snapped"] == 1

    def test_another_word_at_the_new_start_does_not_agree(self, held):
        env, obj, doubted = held

        out, _ = snap_line_onsets([obj], "", env, heard_words=_heard(("w1", doubted)))

        assert out[0] is obj

    def test_case_and_punctuation_are_ignored(self, held):
        env, obj, doubted = held

        out, _ = snap_line_onsets([obj], "", env, heard_words=_heard(("W0,", doubted + 0.2)))

        assert out[0]["words"][0]["start"] == doubted

    def test_a_first_word_with_no_letters_is_never_heard(self, held):
        env, obj, doubted = held
        obj["words"][0]["word"] = "..."

        out, _ = snap_line_onsets([obj], "", env, heard_words=_heard(("...", doubted)))

        assert out[0] is obj

    def test_on_time_word_before_pause_untouched_even_when_heard_at_its_start(self):
        # The skip exists for this: the heard word agrees with the claimed start,
        # not with the later rise a search would move the line to.
        env = _env(5.0, [(0.0, 1.5, -28.0), (2.5, 3.5, -28.0)])
        spans = [(1.2, 1.5), (2.5, 2.8), (3.0, 3.5)]
        obj = _line(*spans, source="cue_align")

        out, stats = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", 1.2)))

        assert _doubted_start(env, spans) > 2.0
        assert out[0] is obj
        assert stats["n_heard_snapped"] == 0

    @pytest.mark.parametrize("heard_words", [None, []])
    def test_no_heard_words_is_the_pass_without_them(self, held, heard_words):
        env, obj, _ = held

        out, stats = snap_line_onsets([obj], "", env, heard_words=heard_words)

        assert out[0] is obj
        assert stats == snap_line_onsets([obj], "", env)[1]

    def test_a_doubted_line_still_moves_without_an_agreeing_heard_word(self, held):
        env, _, doubted = held
        obj = _line(*HELD_SPANS, source="cue_align_line")

        out, stats = snap_line_onsets([obj], "", env, DOUBTED, _heard(("w1", doubted)))

        assert out[0]["words"][0]["start"] == doubted
        assert stats["n_snapped"] == 1
        assert stats["n_heard_snapped"] == 0

    def test_a_line_timed_from_the_heard_words_never_takes_the_exit(self, held):
        env, _, doubted = held
        obj = _line(*HELD_SPANS, source="transcribe")
        heard = _heard(("w0", doubted + 0.2))

        out, stats = snap_line_onsets(
            [obj], "", env, heard_words=heard, heard_timed_sources=frozenset({"transcribe"})
        )

        assert out[0] is obj
        assert stats["n_heard_snapped"] == 0
        # The exclusion is the only thing holding it.
        assert snap_line_onsets([obj], "", env, heard_words=heard)[1]["n_heard_snapped"] == 1

    def test_a_line_with_the_same_word_twice_that_is_heard_once_still_moves(self, repeated):
        env, obj, doubted = repeated

        out, stats = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", 2.5)))

        assert out[0]["words"][0]["start"] == doubted
        assert stats["n_heard_snapped"] == 1

    def test_an_earlier_heard_copy_of_the_first_word_keeps_the_start(self, repeated):
        env, obj, _ = repeated

        out, stats = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", 1.3), ("w0", 2.5)))

        assert out[0] is obj
        assert stats["n_heard_earlier"] == 1
        assert stats["n_heard_snapped"] == 0

    def test_a_heard_copy_before_the_claimed_start_does_not_hold_it(self, repeated):
        env, obj, doubted = repeated

        out, stats = snap_line_onsets([obj], "", env, heard_words=_heard(("w0", 0.9), ("w0", 2.5)))

        assert out[0]["words"][0]["start"] == doubted
        assert stats["n_heard_earlier"] == 0

    def test_a_copy_before_the_new_start_that_agrees_does_not_hold_it(self, held):
        env, obj, doubted = held

        out, stats = snap_line_onsets(
            [obj], "", env, heard_words=_heard(("w0", doubted - 0.2), ("w0", doubted + 0.2))
        )

        assert out[0]["words"][0]["start"] == doubted
        assert stats["n_heard_earlier"] == 0

    def test_a_doubted_line_ignores_an_earlier_heard_copy(self, repeated):
        env, _, doubted = repeated
        obj = _line(*REPEATED_SPANS, source="cue_align_line")
        obj["words"][1]["word"] = "w0"

        out, stats = snap_line_onsets([obj], "", env, DOUBTED, _heard(("w0", 1.3)))

        assert out[0]["words"][0]["start"] == doubted
        assert stats["n_snapped"] == 1
        assert stats["n_heard_earlier"] == 0


# ---------------------------------------------------------------------------
# snap_line_onsets: a line that starts on the previous line's held note
# ---------------------------------------------------------------------------


def _held(prev_end: float, *, voice_to: float = 5.5) -> tuple[list[dict], np.ndarray]:
    """A line at 3.0 s whose word 2 is at 4.5, after a line ending at ``prev_end``; the voice
    sings from 1.0 s to ``prev_end`` and, when it runs past that, on to ``voice_to``."""
    lines = [
        _line((1.0, 1.5), (1.5, prev_end), line_id=0),
        _line((3.0, 3.2), (4.5, 4.8), (4.8, 5.5), line_id=1),
    ]
    return lines, _env(8.0, [(1.0, max(prev_end, voice_to), -28.0), (3.0, 5.5, -28.0)])


def _quiet_between(prev_end: float) -> tuple[list[dict], np.ndarray]:
    lines, _ = _held(prev_end)
    return lines, _env(8.0, [(1.0, prev_end, -28.0), (3.0, 5.5, -28.0)])


# The second line's words, the first heard 1 s after its claimed start.
HELD_HEARD = _heard(("w0", 1.0), ("w1", 1.5), ("w0", 4.0), ("w1", 4.5), ("w2", 4.8))
NO_SAMPLES_NEEDED = np.zeros(1, dtype=np.float32)


def _change_at(at: float) -> np.ndarray:
    """A stem whose pitch changes at ``at`` seconds."""
    t = np.arange(int(8.0 * ENVELOPE_SR)) / ENVELOPE_SR
    hz = np.where(t < at, 220.0, 900.0)
    return (0.3 * np.sin(2 * np.pi * hz * t)).astype(np.float32)


CHANGE_AT_4_1 = _change_at(4.1)


def _held_snap(lines, env, heard=HELD_HEARD, samples=NO_SAMPLES_NEEDED, **kw):
    return snap_line_onsets(lines, "", env, heard_words=heard, samples=samples, **kw)


class TestSnapLineOnsetsHeldNote:
    def test_a_touching_line_moves_to_its_heard_first_word(self):
        lines, env = _held(3.0)

        out, stats = _held_snap(lines, env)

        assert out[1]["start"] == out[1]["words"][0]["start"] == pytest.approx(4.0)
        assert out[1]["words"][0]["end"] == pytest.approx(4.2)  # the duration carries
        assert out[1]["words"][1:] == lines[1]["words"][1:]
        assert lines[1]["words"][0]["start"] == 3.0
        assert stats["held_moves"] == [{"line_id": 1, "shift_s": 1.0, "by": "heard"}]
        assert (stats["n_held_moved"], stats["n_snapped"], stats["n_heard_snapped"]) == (1, 0, 0)

    @pytest.mark.parametrize("prev_end, moved", [(2.87, 1), (2.8, 0), (3.6, 1)])
    def test_a_line_must_start_on_the_previous_ones_end(self, prev_end, moved):
        lines, env = _quiet_between(prev_end)

        _, stats = _held_snap(lines, env)

        assert stats["n_held_moved"] == moved

    @pytest.mark.parametrize("prev_end, moved", [(2.0, 1), (2.7, 1), (2.8, 0)])
    def test_a_voice_running_on_counts_where_the_end_snap_would_stretch_it(self, prev_end, moved):
        # At 2.8 the last word has under MIN_SHIFT_S of room, so it is never stretched.
        lines, env = _held(prev_end)

        _, stats = _held_snap(lines, env)

        assert stats["n_held_moved"] == moved

    def test_a_release_before_the_start_does_not(self):
        lines, env = _held(2.0, voice_to=2.6)

        _, stats = _held_snap(lines, env)

        assert stats["n_held_moved"] == 0

    def test_a_previous_line_over_silence_runs_nowhere(self):
        lines, _ = _held(2.0)
        env = _env(8.0, [(3.0, 5.5, -28.0)])

        _, stats = _held_snap(lines, env)

        assert stats["n_held_moved"] == 0

    def test_the_first_line_is_left(self):
        lines, env = _held(3.0)

        out, stats = _held_snap(lines[1:], env, _heard(("w0", 4.0)))

        assert out == lines[1:]
        assert stats["held_moves"] == []

    def test_a_line_without_words_is_not_the_previous_line(self):
        (prev, line), env = _held(3.0)
        blank = {"words": [], "start": None, "end": None}

        _, after_worded = _held_snap([prev, blank, line], env)
        _, after_blank = _held_snap([blank, line], env, _heard(("w0", 4.0)))

        assert (after_worded["n_held_moved"], after_blank["n_held_moved"]) == (1, 0)

    @pytest.mark.parametrize("guessed, moved", [(1, 0), (0, 1), (2, 1)])
    def test_a_line_with_word_2_guessed_is_left(self, guessed, moved):
        lines, env = _held(3.0)
        lines[1]["words"][guessed]["guessed"] = True

        _, stats = _held_snap(lines, env)

        assert stats["n_held_moved"] == moved

    @pytest.mark.parametrize("prev_end, moved", [(2.0, 0), (3.0, 1)])
    def test_after_a_line_without_words_the_voice_running_on_does_not_count(self, prev_end, moved):
        (prev, line), env = _held(prev_end)
        blank = {"words": [], "start": None, "end": None}

        _, stats = _held_snap([prev, blank, line], env)

        assert stats["n_held_moved"] == moved

    def test_a_one_word_line_is_left(self):
        (prev, _), env = _held(3.0)

        _, stats = _held_snap([prev, _line((3.0, 4.5), line_id=1)], env)

        assert stats["n_held_moved"] == 0

    def test_the_rule_starts_from_where_todays_snap_left_the_line(self):
        (prev, line), _ = _held(3.5)
        line["source"] = "cue_align_line"
        env = _env(8.0, [(1.0, 3.5, -28.0), (3.6, 5.5, -28.0)])
        heard = _heard(("w0", 1.0), ("w1", 1.5), ("w0", 4.1))

        out, stats = _held_snap([prev, line], env, heard, doubted_sources=DOUBTED)

        [snap] = stats["snaps"]
        [held] = stats["held_moves"]
        assert snap["shift_s"] == pytest.approx(0.55, abs=0.05)
        assert snap["shift_s"] + held["shift_s"] == pytest.approx(1.1)
        assert out[1]["start"] == pytest.approx(4.1)

    def test_without_samples_the_line_is_left(self):
        lines, env = _held(3.0)

        out, stats = _held_snap(lines, env, samples=None)

        assert out == lines
        assert (stats["n_held_moved"], stats["held_moves"]) == (0, [])

    def test_an_unheard_first_word_is_guessed_short_of_the_change_of_sound(self):
        lines, env = _held(3.0)

        out, stats = _held_snap(lines, env, heard=None, samples=CHANGE_AT_4_1)

        assert out[1]["start"] == pytest.approx(3.85, abs=0.05)
        assert stats["held_moves"][0]["by"] == "sound"

    @pytest.mark.parametrize("prev_end, moved", [(3.14, 1), (3.16, 0)])
    def test_a_line_overlapping_the_previous_one_is_not_guessed(self, prev_end, moved):
        lines, env = _quiet_between(prev_end)

        _, stats = _held_snap(lines, env, heard=None, samples=CHANGE_AT_4_1)

        assert stats["n_held_moved"] == moved

    @pytest.mark.parametrize("doubted, moved", [(DOUBTED, 1), (frozenset(), 0)])
    def test_a_line_already_moved_on_a_heard_word_is_not_guessed(self, doubted, moved):
        # Both cases land on the rise at 3.6, on the previous line's end: only the one
        # today's snap moved because the word was heard there is kept from a guess.
        lines = [
            _line((1.0, 1.5), (1.5, 3.5), line_id=0),
            _line((3.0, 3.2), (5.2, 5.4), (5.4, 5.5), line_id=1, source="cue_align_line"),
        ]
        env = _env(8.0, [(1.0, 3.3, -28.0), (3.6, 5.5, -28.0)])

        _, stats = _held_snap(
            lines, env, _heard(("w0", 3.6)), samples=_change_at(4.95), doubted_sources=doubted
        )

        assert stats["n_snapped"] + stats["n_heard_snapped"] == 1
        assert stats["n_heard_snapped"] == 1 - moved
        assert stats["n_held_moved"] == moved

    def test_the_previous_last_word_follows_its_note_into_the_room(self):
        lines, env = _held(3.0)

        out, stats = snap_line_edges(
            lines, "", env=env, heard_words=HELD_HEARD, samples=NO_SAMPLES_NEEDED
        )

        assert out[0]["words"][-1]["end"] == pytest.approx(4.0 - onset_snap.NEXT_LINE_GAP_S)
        assert stats["onset"]["n_held_moved"] == 1
        assert stats["end"]["n_extended"] == 1


class TestDecodeStem:
    def test_one_decode_gives_samples_and_their_envelope(self, monkeypatch):
        samples = np.full(16000, 0.5, dtype=np.float32)
        monkeypatch.setattr(onset_snap, "decode_samples", lambda path: samples)

        stem = decode_stem("vocal.wav", "test")

        assert stem.samples is samples
        np.testing.assert_array_equal(stem.env, envelope_db(samples))

    def test_a_stem_that_will_not_decode_gives_neither(self, monkeypatch):
        def boom(path):
            raise subprocess.CalledProcessError(1, "ffmpeg")

        monkeypatch.setattr(onset_snap, "decode_samples", boom)

        assert decode_stem("bad.m4a", "test") == (None, None)


# ---------------------------------------------------------------------------
# snap_line_ends
# ---------------------------------------------------------------------------


class TestSnapLineEnds:
    def test_clipped_held_note_extends_to_release(self, use_env):
        # Voice holds at -28dB until 4.0s but the last word's claimed end
        # is 2.5s; the end must trace the run to its release.
        use_env(_env(8.0, [(1.0, 4.0, -28.0)]))
        clipped = _line((1.0, 1.3), (1.5, 2.5), line_id=7)
        following = _line((6.0, 6.3), (6.5, 7.0))

        out, stats = snap_line_ends([clipped, following], "vocal.wav")

        w_last = out[0]["words"][-1]
        assert w_last["end"] == pytest.approx(3.9, abs=0.1)
        assert w_last["start"] == 1.5
        assert out[0]["end"] == w_last["end"]
        assert out[0]["words"][:-1] == clipped["words"][:-1]
        assert out[1] is following
        assert stats["n_fired"] == 1
        assert stats["n_extended"] == 1
        assert stats["extends"][0]["line_id"] == 7
        assert stats["extends"][0]["extend_s"] == pytest.approx(1.4, abs=0.1)
        assert stats["extends"][0]["to_bound"] is False

    def test_interior_clipped_end_extends_to_release(self, use_env):
        # A 1.5s pause splits the line after word 2. That word is still at
        # sung level at its claimed 2.5s, so it is clipped exactly as a
        # line-final word would be, and traces to the fall at 3.0s. The
        # release window is an average, so it qualifies half a window
        # early, as it does for a line-final word.
        use_env(_env(8.0, [(1.0, 3.0, -28.0), (4.0, 5.0, -28.0)]))
        obj = _line((1.0, 1.3), (1.5, 2.5), (4.0, 4.5), (4.7, 5.0), line_id=3)

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0]["words"][1]["end"] == pytest.approx(2.9, abs=0.03)
        assert [out[0]["words"][i] for i in (0, 2, 3)] == [obj["words"][i] for i in (0, 2, 3)]
        assert out[0]["end"] == 5.0
        assert stats["n_runs"] == 2
        assert stats["n_fired"] == 1
        assert stats["n_extended"] == 1
        assert stats["extends"][0]["word_idx"] == 1
        assert stats["extends"][0]["to_bound"] is False

    def test_interior_end_bounded_by_next_run(self, use_env):
        # The voice never falls inside the pause, so the interior end
        # stops NEXT_LINE_GAP_S short of the next run's first word rather
        # than running into it.
        use_env(_env(8.0, [(1.0, 5.0, -28.0)]))
        obj = _line((1.0, 1.3), (1.5, 2.5), (4.0, 4.5), (4.7, 5.0))

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0]["words"][1]["end"] == pytest.approx(3.9, abs=0.03)
        assert out[0]["words"][2]["start"] == 4.0
        assert stats["extends"][0]["to_bound"] is True

    def test_sub_threshold_gap_stays_one_run(self, use_env):
        # 0.4s is below RUN_GAP_S, so word 2 does not end a run and its
        # clipped-looking end is left alone. The same shape with a 0.5s
        # gap extends (test_interior_clipped_end_extends_to_release).
        use_env(_env(8.0, [(1.0, 3.4, -28.0)]))
        obj = _line((1.0, 1.3), (1.5, 2.5), (2.9, 3.4))

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_runs"] == 1
        assert stats["n_fired"] == 0

    def test_correct_end_untouched(self, use_env):
        # Voice falls exactly at the claimed end: no clip evidence.
        use_env(_env(8.0, [(1.0, 2.5, -28.0)]))
        obj = _line((1.0, 1.3), (1.5, 2.5))

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_fired"] == 0
        assert stats["n_extended"] == 0

    def test_sub_jitter_extension_untouched(self, use_env):
        # Voice runs 0.2s past the claimed end; within whisper jitter.
        use_env(_env(8.0, [(1.0, 2.7, -28.0)]))
        obj = _line((1.0, 1.3), (1.5, 2.5))

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_fired"] == 1
        assert stats["n_below_min_shift"] == 1
        assert stats["n_extended"] == 0

    def test_tremolo_dip_ridden_over(self, use_env):
        # A 0.1s vibrato dip mid-hold must not register as the release;
        # the trace continues to the real fall at 4.0s.
        use_env(_env(8.0, [(1.0, 2.8, -28.0), (2.8, 2.9, -45.0), (2.9, 4.0, -28.0)]))
        obj = _line((1.0, 1.3), (1.5, 2.5))

        out, _ = snap_line_ends([obj], "vocal.wav")

        assert out[0]["words"][-1]["end"] == pytest.approx(3.9, abs=0.1)

    def test_melisma_bounded_by_next_line(self, use_env):
        # Voice continuous into the next line: no release before the
        # bound, so the end extends to just short of the next first word.
        use_env(_env(12.0, [(1.0, 6.0, -28.0)]))
        melisma = _line((1.0, 1.3), (1.5, 2.5))
        nxt = _line((5.0, 5.3), (5.5, 6.0))

        out, stats = snap_line_ends([melisma, nxt], "vocal.wav")

        assert out[0]["words"][-1]["end"] == pytest.approx(4.9, abs=0.03)
        assert out[1] is nxt
        assert stats["extends"][0]["to_bound"] is True

    def test_tail_dip_at_envelope_end_not_a_release(self, use_env):
        # Voice held to the end of the stem with a 2-frame dip at the very
        # tail (a fade artifact). A truncated window there must not pass
        # for a RELEASE_SUSTAIN_S fall; the hold extends to the bound.
        env = _env(4.0, [(1.0, 4.0, -28.0)])
        env[-2:] = -45.0
        use_env(env)
        obj = _line((1.0, 1.3), (1.5, 2.5))

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0]["words"][-1]["end"] == pytest.approx(4.0, abs=0.03)
        assert stats["extends"][0]["to_bound"] is True

    def test_line_in_silence_untouched(self, use_env):
        # A line misplaced over digital silence has its sung reference at
        # the noise floor, where "still near sung level" is trivially
        # true; the ref floor must keep its end from being dragged to the
        # next line.
        use_env(_env(12.0, [(1.0, 4.0, -28.0)]))
        silent = _line((6.0, 6.3), (6.5, 7.0))
        nxt = _line((9.0, 9.3), (9.5, 10.0))

        out, stats = snap_line_ends([silent, nxt], "vocal.wav")

        assert out[0] is silent
        assert out[1] is nxt
        assert stats["n_low_ref"] == 2
        assert stats["n_fired"] == 0
        assert stats["n_extended"] == 0

    def test_overlapping_next_line_skipped(self, use_env):
        # Doubled-chorus lines overlap: the next line starts before this
        # line's claimed end, leaving no room to extend.
        use_env(_env(8.0, [(1.0, 3.0, -28.0)]))
        doubled = _line((1.0, 1.3), (1.5, 2.5))
        overlap = _line((2.0, 2.3), (2.5, 3.0))

        out, stats = snap_line_ends([doubled, overlap], "vocal.wav")

        assert out[0] is doubled
        assert stats["n_fired"] == 0

    def test_empty_words_skipped(self, use_env):
        use_env(_env(8.0, [(1.0, 4.0, -28.0)]))
        empty = {"words": [], "start": None, "end": None}

        out, stats = snap_line_ends([empty], "vocal.wav")

        assert out == [empty]
        assert stats["n_extended"] == 0

    def test_single_word_clipped_end_extends(self, use_env):
        use_env(_env(10.0, [(2.0, 6.0, -20.0)]))
        obj = _line((2.0, 3.0))

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0]["words"][-1]["end"] == pytest.approx(5.875, abs=0.01)
        assert stats["n_fired"] == 1
        assert stats["n_extended"] == 1

    def test_end_ref_includes_long_word1(self, use_env):
        # Word 1 is a long held note (1.0-3.0 at -20dB); words 2-3 are
        # short trailing words in a quieter patch (-34dB). Excluding word
        # 1 would put the reference at -34 and read the claimed end as
        # still clipped; including it puts the reference at -20 (word 1's
        # 81 frames dominate the median) and reads the end as already
        # released -- 14dB below the line's true sung level.
        use_env(_env(10.0, [(1.0, 3.0, -20.0), (3.2, 5.5, -34.0)]))
        obj = _line((1.0, 3.0), (3.2, 3.4), (3.6, 4.0))

        out, stats = snap_line_ends([obj], "vocal.wav")

        assert out[0] is obj
        assert stats["n_fired"] == 0

    def test_decode_failure_bails(self, monkeypatch):
        def boom(path):
            raise FileNotFoundError("missing.wav")

        monkeypatch.setattr(onset_snap, "rms_envelope_db", boom)
        obj = _line((1.2, 1.4), (2.5, 2.7))

        out, stats = snap_line_ends([obj], "missing.wav")

        assert out == [obj]
        assert stats["bailed"] == "decode_failed"


# ---------------------------------------------------------------------------
# snap_line_edges
# ---------------------------------------------------------------------------


class TestSnapLineEdges:
    def test_single_decode_fixes_both_edges(self, monkeypatch):
        # A line smeared early at the start AND clipped at the end must
        # come out fixed on both edges from one envelope decode.
        calls = []

        def fake_env(path):
            calls.append(path)
            return _env(8.0, [(2.2, 4.5, -28.0)])

        monkeypatch.setattr(onset_snap, "rms_envelope_db", fake_env)
        obj = _line((1.2, 1.4), (2.5, 2.7), (3.0, 3.2))

        out, stats = snap_line_edges([obj], "vocal.wav")

        assert len(calls) == 1
        assert out[0]["words"][0]["start"] == pytest.approx(2.15, abs=0.05)
        assert out[0]["words"][-1]["end"] == pytest.approx(4.4, abs=0.1)
        assert stats["onset"]["n_snapped"] == 1
        assert stats["end"]["n_extended"] == 1

    def test_single_word_both_edges(self, monkeypatch):
        # The held-"Oooh" showcase: both edges derived from the envelope,
        # with no words 2..n on either pass.
        def fake_env(path):
            return _env(10.0, [(3.5, 6.5, -20.0)])

        monkeypatch.setattr(onset_snap, "rms_envelope_db", fake_env)
        obj = _line((2.0, 4.5))

        out, stats = snap_line_edges([obj], "vocal.wav")

        assert out[0]["words"][0]["start"] == pytest.approx(3.425, abs=0.01)
        assert out[0]["words"][-1]["end"] == pytest.approx(6.375, abs=0.01)
        assert stats["onset"]["n_snapped"] == 1
        assert stats["end"]["n_extended"] == 1

    def test_decode_failure_bails(self, monkeypatch):
        def boom(path):
            raise FileNotFoundError("missing.wav")

        monkeypatch.setattr(onset_snap, "rms_envelope_db", boom)
        obj = _line((1.2, 1.4), (2.5, 2.7))

        out, stats = snap_line_edges([obj], "missing.wav")

        assert out == [obj]
        assert stats["bailed"] == "decode_failed"

    def test_doubted_sources_reach_the_onset_pass(self):
        env = _env(5.0, [(0.0, 1.5, -28.0), (2.2, 4.5, -28.0)])
        obj = _line((1.2, 1.6), (2.5, 2.7), (3.0, 4.0), source="cue_align_line")

        out, stats = snap_line_edges(
            [obj], "vocal.wav", env=env, doubted_sources=frozenset({"cue_align_line"})
        )

        assert out[0]["words"][0]["start"] == pytest.approx(2.15, abs=0.05)
        assert stats["onset"]["n_snapped"] == 1

    def _back_to_back(self, source: str) -> tuple[np.ndarray, list[dict], float]:
        # Line 0's last note is held to 1.5 s; line 1 claims 1.2 s, on that note, and its
        # voice rises at 2.2 s.
        env = _env(6.0, [(0.3, 1.5, -28.0), (2.2, 4.5, -28.0)])
        spans = [(1.2, 1.6), (2.5, 2.7), (3.0, 4.0)]
        lines = [
            _line((0.3, 0.6), (0.6, 1.2), source="cue_align", line_id=0),
            _line(*spans, source=source, line_id=1),
        ]
        return env, lines, _doubted_start(env, spans)

    def test_heard_words_move_a_loud_start_and_free_room_for_the_line_before(self):
        env, lines, doubted = self._back_to_back("cue_align")
        heard = _heard(("w0", doubted + 0.2))

        plain, _ = snap_line_edges(lines, "", env=env)
        out, stats = snap_line_edges(lines, "", env=env, heard_words=heard)

        assert out[1]["words"][0]["start"] == doubted
        assert out[0]["end"] > plain[0]["end"]
        assert stats["onset"]["n_heard_snapped"] == 1

    def test_heard_timed_sources_reach_the_onset_pass(self):
        env, lines, doubted = self._back_to_back("transcribe")
        heard = _heard(("w0", doubted + 0.2))

        plain, _ = snap_line_edges(lines, "", env=env)
        out, stats = snap_line_edges(
            lines, "", env=env, heard_words=heard, heard_timed_sources=frozenset({"transcribe"})
        )

        assert out == plain
        assert stats["onset"]["n_heard_snapped"] == 0

    def test_precomputed_env_skips_decode(self, monkeypatch):
        # A caller (the stage) shares one envelope with the veto; passing it
        # in must skip the internal decode entirely.
        def boom(path):
            raise AssertionError("must not decode when env is supplied")

        monkeypatch.setattr(onset_snap, "rms_envelope_db", boom)
        env = _env(8.0, [(2.2, 4.5, -28.0)])
        obj = _line((1.2, 1.4), (2.5, 2.7), (3.0, 3.2))

        out, stats = snap_line_edges([obj], "vocal.wav", env=env)

        assert out[0]["words"][0]["start"] == pytest.approx(2.15, abs=0.05)
        assert stats["onset"]["n_snapped"] == 1


# ---------------------------------------------------------------------------
# rms_envelope_db
# ---------------------------------------------------------------------------


class TestRmsEnvelopeDb:
    def _run_with_pcm(self, monkeypatch, samples: np.ndarray) -> np.ndarray:
        def fake_run(cmd, capture_output, check):
            return SimpleNamespace(stdout=samples.astype(np.int16).tobytes())

        monkeypatch.setattr(onset_snap.subprocess, "run", fake_run)
        return rms_envelope_db("vocal.wav")

    def test_full_scale_and_silence_levels(self, monkeypatch):
        # 1s full-scale square wave then 1s silence at 16kHz.
        loud = np.full(16000, 32767)
        quiet = np.zeros(16000)
        env = self._run_with_pcm(monkeypatch, np.concatenate([loud, quiet]))

        assert env[2] == pytest.approx(0.0, abs=0.1)
        assert env[-2] == pytest.approx(-120.0, abs=1.0)

    def test_too_short_input(self, monkeypatch):
        env = self._run_with_pcm(monkeypatch, np.zeros(100))
        assert len(env) == 1
        assert env[0] == -120.0

    def test_decode_error_propagates(self, monkeypatch):
        def fake_run(cmd, capture_output, check):
            raise subprocess.CalledProcessError(1, cmd)

        monkeypatch.setattr(onset_snap.subprocess, "run", fake_run)
        with pytest.raises(subprocess.CalledProcessError):
            rms_envelope_db("bad.m4a")
