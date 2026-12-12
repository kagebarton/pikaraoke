"""Tests for the Chinese CTC align worker: its pure helpers with a fake model, and its parent-side
lifecycle with a thread standing in for the subprocess."""

import threading
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import torch

from pikaraoke.pipeline.workers import ctc_align_worker as ctc
from pikaraoke.pipeline.workers._ipc import WorkerDiedError
from pikaraoke.pipeline.workers.ctc_align_worker import (
    SAMPLE_RATE,
    CtcAlignWorker,
    _Cancelled,
    chunked_emission,
    make_lookup,
    unit_spans,
    unit_tokens,
)
from pikaraoke.pipeline.workers.whisper_worker import AlignmentCancelledError

FRAME_S = 0.02


def fake_emit(chunk: np.ndarray) -> torch.Tensor:
    """One class-1 frame per FRAME_S of audio, the way the model's frame count follows length."""
    frames = int(len(chunk) / SAMPLE_RATE / FRAME_S)
    return torch.full((frames, 2), float(len(chunk)))


class TestChunkedEmission:
    def test_a_song_comes_back_as_exactly_its_frames(self):
        audio = np.zeros(SAMPLE_RATE * 65, dtype=np.float32)  # two full windows and a 5 s tail

        emission = chunked_emission(fake_emit, audio, FRAME_S)

        assert emission.shape[0] == 65 * 50  # one frame per 0.02 s, no frames from context

    def test_each_window_is_shown_two_seconds_of_its_neighbours(self):
        seen = []

        def emit(chunk):
            seen.append(len(chunk) / SAMPLE_RATE)
            return fake_emit(chunk)

        chunked_emission(emit, np.zeros(SAMPLE_RATE * 65, dtype=np.float32), FRAME_S)

        # 30 s + 2 s right; 2 + 30 + 2; 2 s left + the 5 s tail
        assert seen == [32.0, 34.0, 7.0]

    def test_a_tail_shorter_than_the_context_joins_the_window_before_it(self):
        # wav2vec2's frame count: a 400-sample receptive field at a 320-sample stride, so a
        # window cut short by the song's end by under one frame loses its last frame.
        seen = []

        def emit(chunk):
            seen.append(len(chunk))
            return torch.zeros((len(chunk) - 400) // 320 + 1, 2)

        audio = np.zeros(SAMPLE_RATE * 60 + 40, dtype=np.float32)

        emission = chunked_emission(emit, audio, FRAME_S)

        assert seen == [32 * SAMPLE_RATE, len(audio) - 28 * SAMPLE_RATE]
        assert emission.shape[0] == 1500 + 1499  # the joined window ends with the song

    def test_a_cancel_is_checked_before_each_window(self):
        calls = []

        def cancelled():
            calls.append(1)
            return len(calls) > 1

        with pytest.raises(_Cancelled):
            chunked_emission(
                fake_emit, np.zeros(SAMPLE_RATE * 65, dtype=np.float32), FRAME_S, cancelled
            )
        assert len(calls) == 2


class TestTokens:
    VOCAB = {"你": 1, "好": 2, "A": 3, "國": 4}

    def lookup(self):
        t2s = lambda c: {"國": "国"}.get(c, c)  # noqa: E731
        s2t = lambda c: {"国": "國"}.get(c, c)  # noqa: E731
        return make_lookup(self.VOCAB, (t2s, s2t))

    def test_a_character_is_found_as_written_by_case_or_by_script(self):
        lookup = self.lookup()

        assert lookup("你") == 1
        assert lookup("a") == 3  # the model has the upper case
        assert lookup("国") == 4  # the model has the Traditional form
        assert lookup("x") is None

    def test_a_unit_with_a_character_the_model_lacks_has_no_tokens(self):
        tokens = unit_tokens(["你", "好a", "你x", "x"], self.lookup())

        assert tokens == [[1], [2, 3], [], []]


class TestSpans:
    @staticmethod
    def emission(frames: list[int], classes: int = 5) -> torch.Tensor:
        """A log-probability row per frame, almost all of it on the frame's class."""
        out = torch.full((len(frames), classes), -20.0)
        for i, c in enumerate(frames):
            out[i, c] = 0.0
        return out

    def test_each_unit_gets_its_first_and_end_frame_in_seconds(self):
        # blank=0; token 1 on frames 1-2, blank, token 2 on frame 4, token 3 on frames 6-7
        emission = self.emission([0, 1, 1, 0, 2, 0, 3, 3, 0])

        spans = unit_spans(emission, [[1], [2], [3]], blank=0, frame_s=0.5)

        assert [s[:2] for s in spans] == [(0.5, 1.5), (2.0, 2.5), (3.0, 4.0)]

    def test_a_unit_with_two_tokens_runs_from_the_first_to_the_end_of_the_last(self):
        emission = self.emission([0, 1, 1, 2, 0, 3, 0])

        spans = unit_spans(emission, [[1, 2], [3]], blank=0, frame_s=1.0)

        assert [s[:2] for s in spans] == [(1.0, 4.0), (5.0, 6.0)]

    def test_a_unit_without_tokens_is_none_and_the_rest_still_align(self):
        emission = self.emission([0, 1, 0, 2, 0])

        spans = unit_spans(emission, [[1], [], [2]], blank=0, frame_s=1.0)

        assert [s and s[:2] for s in spans] == [(1.0, 2.0), None, (3.0, 4.0)]

    def test_a_unit_scores_the_probability_the_model_gave_its_tokens(self):
        # Token 1 near certain, token 2 weak (0.1 against a 0.9 blank), token 3 in between
        emission = torch.full((6, 5), -20.0)
        for frame, cls, p in [(0, 0, 1.0), (1, 1, 0.99), (2, 0, 1.0), (3, 2, 0.1)] + [
            (4, 0, 1.0),
            (5, 3, 0.6),
        ]:
            emission[frame, cls] = torch.log(torch.tensor(p))
        emission[3, 0] = torch.log(torch.tensor(0.9))
        emission[5, 0] = torch.log(torch.tensor(0.4))

        spans = unit_spans(emission, [[1], [2], [3]], blank=0, frame_s=1.0)

        scores = [s[2] for s in spans]
        assert scores == pytest.approx([0.99, 0.1, 0.6], abs=0.01)
        assert scores[0] > scores[2] > scores[1]
        assert all(0.0 <= score <= 1.0 for score in scores)

    def test_a_two_token_unit_scores_the_mean_of_its_tokens(self):
        emission = torch.full((5, 5), -20.0)
        for frame, cls, p in [(0, 0, 1.0), (1, 1, 0.9), (2, 2, 0.5), (3, 0, 1.0), (4, 0, 1.0)]:
            emission[frame, cls] = torch.log(torch.tensor(p))

        [span] = unit_spans(emission, [[1, 2]], blank=0, frame_s=1.0)

        assert span[2] == pytest.approx(0.7, abs=0.01)

    def test_a_sheet_with_no_tokens_at_all_is_all_none(self):
        assert unit_spans(self.emission([0, 0]), [[], []], blank=0, frame_s=1.0) == [None, None]


# ---------------------------------------------------------------------------
# Parent side, with a thread for the subprocess
# ---------------------------------------------------------------------------


class FakeProcess:
    """Runs the worker's entry point's stand-in on a thread, as ``WORKER_CONTEXT.Process`` would."""

    pid = 4242
    exitcode = None

    def __init__(self, target, args, daemon):
        self._thread = threading.Thread(target=target, args=args, daemon=True)

    def start(self):
        self._thread.start()

    def is_alive(self):
        return self._thread.is_alive()

    def join(self, timeout=None):
        self._thread.join(timeout)

    def kill(self):
        pass


class FakeContext:
    def __init__(self, main):
        self._main = main

    def Process(self, target, args, daemon):  # noqa: N802 - the multiprocessing spelling
        return FakeProcess(self._main, args, daemon)


def serve(reply):
    """A stand-in entry point: ready, then ``reply(item, cancel_recv)`` for each job."""

    def main(job_recv, result_send, cancel_recv, folder, frame_s, log_level, pty):
        result_send.send(("ready",))
        while (item := job_recv.recv()) is not None:
            result_send.send(reply(item, cancel_recv))

    return main


def make_worker(main) -> CtcAlignWorker:
    worker = CtcAlignWorker("zh", Path("/models/zh"), 0.02)
    patcher = patch.object(ctc, "WORKER_CONTEXT", FakeContext(main))
    patcher.start()
    worker.start()
    patcher.stop()
    return worker


@pytest.fixture
def stopped():
    workers = []
    yield workers.append
    for w in workers:
        w.stop()


class TestLifecycle:
    def test_start_waits_for_ready_and_align_returns_the_spans(self, stopped):
        worker = make_worker(serve(lambda item, _: ("ok", [(0.0, 1.0)] * len(item[2]))))
        stopped(worker)

        assert worker.is_alive()
        assert worker.language == "zh"
        assert worker.align(Path("stem.wav"), ["你", "好"]) == [(0.0, 1.0), (0.0, 1.0)]

    def test_the_job_carries_the_stem_and_the_units(self, stopped):
        seen = []
        worker = make_worker(serve(lambda item, _: (seen.append(item), ("ok", []))[1]))
        stopped(worker)

        worker.align(Path("/a/stem.wav"), ["你", "Hello"])

        assert seen == [("align", "/a/stem.wav", ["你", "Hello"])]

    def test_a_cancel_comes_back_as_alignment_cancelled(self, stopped):
        worker = make_worker(serve(lambda item, _: ("cancelled",)))
        stopped(worker)

        with pytest.raises(AlignmentCancelledError):
            worker.align(Path("stem.wav"), ["你"], threading.Event())

    def test_an_error_reply_raises_with_its_text(self, stopped):
        worker = make_worker(serve(lambda item, _: ("error", "OOM during CTC align: x")))
        stopped(worker)

        with pytest.raises(RuntimeError, match="OOM during CTC align"):
            worker.align(Path("stem.wav"), ["你"])

    def test_a_worker_that_dies_during_boot_raises(self):
        def dies(job_recv, result_send, *_):
            result_send.close()

        with pytest.raises(WorkerDiedError):
            make_worker(dies)

    def test_a_worker_that_died_between_jobs_is_not_silently_restarted(self, stopped):
        def one_job(job_recv, result_send, *_):
            result_send.send(("ready",))
            job_recv.recv()
            result_send.send(("ok", []))

        worker = make_worker(one_job)
        stopped(worker)
        worker.align(Path("stem.wav"), [])
        worker._process.join(2)

        with pytest.raises(WorkerDiedError):
            worker.align(Path("stem.wav"), [])

    def test_stop_sends_the_sentinel_and_the_worker_ends(self):
        worker = make_worker(serve(lambda item, _: ("ok", [])))

        worker.stop()

        assert not worker.is_alive()
        worker.stop()  # a second stop is a no-op

    def test_a_worker_that_was_never_started_is_not_alive(self):
        assert not CtcAlignWorker("yue", Path("/m"), 0.04).is_alive()

    def test_align_without_a_started_worker_raises(self):
        with pytest.raises(WorkerDiedError):
            CtcAlignWorker("zh", Path("/m"), 0.02).align(Path("s.wav"), ["你"])
