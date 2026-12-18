"""Unit tests for the Phase D stem-separation worker/stage (C21).

The worker drives a spawned subprocess that loads a Melband-Roformer model;
none of that is touched here. Instead these tests mock the subprocess and use
real in-process ``Pipe``s to pin the robustness logic this commit absorbs:

- ``StemWorker.separate``'s job message and its ``ok``/``cancelled`` answers
  (the handle's lifecycle is tested in test_worker_ipc.py).
- ``_ipc`` cancel forwarding and pipe draining.
- the per-chunk forward pre-hook, including the re-raise when audio-separator
  swallows ``_CancelledInsideDemix`` and returns ``[]``.
- the vocal/instrumental stem-ID heuristic.
- ``StemSeparationStage``'s WorkerCancelled/WorkerDied translation matrix,
  which differs between the cancel and no-cancel paths.

The real separation is exercised end-to-end at C-PROC.
"""

import logging
import threading
from multiprocessing import Pipe
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.context import (
    CancelToken,
    Phase,
    PipelineCancelled,
    StageContext,
)
from pikaraoke.pipeline.stages.stem_separation import StemSeparationStage
from pikaraoke.pipeline.workers import _ipc, stem_worker
from pikaraoke.pipeline.workers._ipc import (
    WORKER_CONTEXT,
    WorkerDiedError,
    drain_pipe,
    forward_cancel,
)
from pikaraoke.pipeline.workers.stem_worker import (
    StemWorker,
    WorkerCancelledError,
    _CancelledInsideDemix,
    _run_separation_unpatched,
    _separate_with_cancel_check,
)

_LOG = logging.getLogger("test_stem_worker")


class TestIpcPrimitives:
    """The shared spawn/forward/drain helpers both workers depend on."""

    def test_worker_context_is_spawn(self):
        # fork-after-CUDA is unsafe; both workers must spawn.
        assert WORKER_CONTEXT.get_start_method() == "spawn"

    def test_forward_cancel_sends_one_byte_after_event(self):
        recv, send = Pipe()
        event = threading.Event()
        event.set()
        forward_cancel(event, send, threading.Event())  # done unset; sends the byte
        assert recv.recv() == 1

    def test_forward_cancel_swallows_broken_pipe(self):
        _recv, send = Pipe()
        send.close()
        event = threading.Event()
        event.set()
        forward_cancel(event, send, threading.Event())  # must not raise on a closed pipe

    def test_forward_cancel_exits_when_job_done(self):
        # A job that completes without cancelling sets ``done``; the forwarder
        # must exit without sending, rather than strand a thread blocked on the
        # never-fired cancel event for the life of the process.
        recv, send = Pipe()
        done = threading.Event()
        done.set()
        forward_cancel(threading.Event(), send, done)
        assert recv.poll(0) is False

    def test_drain_pipe_empties_pending_messages(self):
        recv, send = Pipe()
        send.send("a")
        send.send("b")
        drain_pipe(recv)
        assert recv.poll(0) is False


class FakeProcess:
    """A thread standing in for the spawned subprocess."""

    pid = 1234
    exitcode = None

    def __init__(self, target, args, daemon):
        self._thread = threading.Thread(target=self._run, args=(target, args), daemon=True)

    @staticmethod
    def _run(target, args):
        try:
            target(*args)
        except (EOFError, OSError):  # the handle closed the pipes: a real subprocess would end
            pass

    def start(self):
        self._thread.start()

    def is_alive(self):
        return self._thread.is_alive()

    def join(self, timeout=None):
        self._thread.join(timeout)

    def kill(self):
        pass


class FakeContext:
    def Process(self, target, args, daemon):  # noqa: N802 - the multiprocessing spelling
        return FakeProcess(target, args, daemon)


@pytest.fixture
def worker_with():
    """A started StemWorker whose subprocess answers each job with ``reply``.

    ``seen`` collects the jobs the subprocess received.
    """
    workers = []

    def make(reply):
        seen: list = []

        def main(job_recv, result_send, cancel_recv, *entry_args):
            result_send.send(("ready",))
            while (item := job_recv.recv()) is not None:
                seen.append(item)
                result_send.send(reply)

        worker = StemWorker(temp_dir="/tmp")
        with (
            patch.object(_ipc, "WORKER_CONTEXT", FakeContext()),
            patch.object(stem_worker, "_worker_main", main),
        ):
            worker.start()
        workers.append(worker)
        return worker, seen

    yield make
    for w in workers:
        w.stop()


class TestStemWorkerSeparate:
    """The job StemWorker sends and how it names the answers (lifecycle: test_worker_ipc.py)."""

    def test_ok_returns_stem_paths_and_sends_job(self, worker_with):
        worker, seen = worker_with(("ok", "/o/v.wav", "/o/i.wav"))

        out = worker.separate(Path("/in/x.wav"), Path("/o"))

        assert out == (Path("/o/v.wav"), Path("/o/i.wav"))
        assert seen == [("/in/x.wav", "/o", None)]

    def test_model_override_travels_in_job_tuple(self, worker_with):
        # A model_name override (e.g. the de-reverb roformer) rides in the
        # job tuple's third slot; the default job sends None there.
        worker, seen = worker_with(("ok", "/o/v.wav", "/o/i.wav"))

        worker.separate(Path("/in/x.wav"), Path("/o"), model_name="dereverb.ckpt")

        assert seen == [("/in/x.wav", "/o", "dereverb.ckpt")]

    def test_cancelled_tag_raises_worker_cancelled(self, worker_with):
        worker, _ = worker_with(("cancelled",))

        with pytest.raises(WorkerCancelledError):
            worker.separate(Path("/in/x.wav"), Path("/o"))

    def test_start_waits_for_the_model_and_a_load_that_dies_raises(self):
        def dies(job_recv, result_send, cancel_recv, *entry_args):
            result_send.close()

        with (
            patch.object(_ipc, "WORKER_CONTEXT", FakeContext()),
            patch.object(stem_worker, "_worker_main", dies),
        ):
            with pytest.raises(WorkerDiedError, match="Stem worker"):
                StemWorker(temp_dir="/tmp").start()

    def test_the_subprocess_args_follow_the_entry_point_signature(self):
        worker = StemWorker(
            temp_dir="/t",
            log_level=logging.DEBUG,
            model_dir="/m",
            model_name="x.ckpt",
            pty_slave_path="/dev/pts/2",
        )

        assert worker.entry_args() == ("/t", logging.DEBUG, "/m", "x.ckpt", "/dev/pts/2")
        assert worker.entry_point() is stem_worker._worker_main


# --- Worker-subprocess helpers: cancel hook + stem identification ----------


class _FakeHandle:
    def __init__(self):
        self.removed = False

    def remove(self):
        self.removed = True


class _FakeModelRun:
    """Stands in for the Roformer nn.Module the pre-hook attaches to."""

    def __init__(self):
        self.hook = None
        self.handle = _FakeHandle()

    def register_forward_pre_hook(self, fn):
        self.hook = fn
        return self.handle


class _FakeModelInstance:
    def __init__(self, model_run):
        self.model_run = model_run
        self.output_dir = None


class _FakeSeparator:
    """Drives a caller-supplied ``separate`` body in place of audio-separator."""

    def __init__(self, model_run, separate_impl):
        self.model_instance = _FakeModelInstance(model_run) if model_run else None
        self.output_dir = None
        self._impl = separate_impl

    def separate(self, _path):
        return self._impl(self)


class TestCancelHook:
    """The per-chunk forward pre-hook injected into the demix loop."""

    def test_pending_signal_raises_cancelled_inside_demix(self):
        recv, send = Pipe()
        send.send(1)  # cancel already pending
        model_run = _FakeModelRun()

        def impl(_sep):
            model_run.hook(model_run, ("chunk",))  # hook polls + raises
            return ["unreached"]

        sep = _FakeSeparator(model_run, impl)
        with pytest.raises(_CancelledInsideDemix):
            _separate_with_cancel_check(Path("a.wav"), Path("/o"), sep, recv, _LOG)
        assert model_run.handle.removed is True

    def test_reraises_when_separator_swallows_cancel(self):
        # audio-separator catches exceptions internally and returns []; the
        # stage must still surface the cancel, not a stem-ID RuntimeError.
        recv, send = Pipe()
        send.send(1)
        model_run = _FakeModelRun()

        def impl(_sep):
            try:
                model_run.hook(model_run, ("chunk",))
            except _CancelledInsideDemix:
                pass
            return []  # swallowed

        sep = _FakeSeparator(model_run, impl)
        with pytest.raises(_CancelledInsideDemix):
            _separate_with_cancel_check(Path("a.wav"), Path("/o"), sep, recv, _LOG)

    def test_clean_run_identifies_stems_and_removes_hook(self):
        recv, _send = Pipe()  # no pending signal
        model_run = _FakeModelRun()

        def impl(_sep):
            model_run.hook(model_run, ("chunk",))  # no raise; counter advances
            model_run.hook(model_run, ("chunk",))
            return ["Song_(Vocals).wav", "Song_(Instrumental).wav"]

        sep = _FakeSeparator(model_run, impl)
        vocal, instrumental = _separate_with_cancel_check(
            Path("a.wav"), Path("/o"), sep, recv, _LOG
        )
        assert vocal == Path("/o/Song_(Vocals).wav")
        assert instrumental == Path("/o/Song_(Instrumental).wav")
        assert model_run.handle.removed is True


class TestStemIdentification:
    """The vocal/instrumental heuristic over audio-separator's output names."""

    def _separator(self, outputs):
        return _FakeSeparator(model_run=None, separate_impl=lambda _s: outputs)

    def test_vocals_and_instrumental(self):
        sep = self._separator(["x_(Vocals).wav", "x_(Instrumental).wav"])
        vocal, inst = _run_separation_unpatched(Path("a.wav"), Path("/o"), sep, _LOG)
        assert vocal.name == "x_(Vocals).wav"
        assert inst.name == "x_(Instrumental).wav"

    def test_other_stem_counts_as_instrumental(self):
        # Non-karaoke Roformer emits (Other) rather than (Instrumental).
        sep = self._separator(["x_(Vocals).wav", "x_(Other).wav"])
        vocal, inst = _run_separation_unpatched(Path("a.wav"), Path("/o"), sep, _LOG)
        assert vocal.name == "x_(Vocals).wav"
        assert inst.name == "x_(Other).wav"

    def test_unidentifiable_output_raises(self):
        sep = self._separator(["x_(Drums).wav", "x_(Bass).wav"])
        with pytest.raises(RuntimeError, match="Could not identify"):
            _run_separation_unpatched(Path("a.wav"), Path("/o"), sep, _LOG)

    def test_no_vocals_stem_counts_as_instrumental(self):
        sep = self._separator(["x_(Vocals).wav", "x_(No Vocals).wav"])
        vocal, inst = _run_separation_unpatched(Path("a.wav"), Path("/o"), sep, _LOG)
        assert vocal.name == "x_(Vocals).wav"
        assert inst.name == "x_(No Vocals).wav"

    def test_dereverb_reverb_tags_win_over_embedded_vocals(self):
        # De-reverb output names embed the input's "(Vocals)" tag from the
        # earlier karaoke separation, so the (no)reverb checks must run first:
        # the dry (Noreverb) stem fills the vocal slot, the (Reverb) tail the
        # instrumental slot.
        sep = self._separator(
            [
                "clip_(Vocals)_(Noreverb)_dereverb.wav",
                "clip_(Vocals)_(Reverb)_dereverb.wav",
            ]
        )
        vocal, inst = _run_separation_unpatched(Path("a.wav"), Path("/o"), sep, _LOG)
        assert "(Noreverb)" in vocal.name
        assert "(Reverb)" in inst.name


# --- Stage adapter ---------------------------------------------------------


class _FakeWorker:
    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls = []

    def separate(self, wav_path, output_dir, cancel_event=None):
        self.calls.append((wav_path, output_dir, cancel_event))
        if self.exc is not None:
            raise self.exc
        return self.result


def _ctx(tmp_path, *, cancel=None, artifacts=None):
    return StageContext(
        song_path=tmp_path / "Song---abcdefghijk.mp4",
        tmp_dir=tmp_path,
        config=PipelineConfig(),
        artifacts=artifacts if artifacts is not None else {},
        cancel=cancel,
    )


class TestStemSeparationStage:
    """The stage's artifact wiring and exception-translation matrix."""

    def test_name(self):
        assert StemSeparationStage(_FakeWorker()).name == "stem_separation"

    def test_missing_extracted_wav_raises(self, tmp_path):
        stage = StemSeparationStage(_FakeWorker())
        with pytest.raises(RuntimeError, match="No extracted_wav"):
            stage.run(_ctx(tmp_path))

    def test_no_cancel_happy_path_populates_artifacts(self, tmp_path):
        worker = _FakeWorker(result=(tmp_path / "v.wav", tmp_path / "i.wav"))
        ctx = _ctx(tmp_path, artifacts={"extracted_wav": tmp_path / "in.wav"})
        StemSeparationStage(worker).run(ctx)
        assert ctx.artifacts["vocal_wav"] == tmp_path / "v.wav"
        assert ctx.artifacts["instrumental_wav"] == tmp_path / "i.wav"
        assert worker.calls[0][2] is None  # no cancel_event without a token

    def test_no_cancel_worker_died_raises_runtime(self, tmp_path):
        worker = _FakeWorker(exc=WorkerDiedError("gone"))
        ctx = _ctx(tmp_path, artifacts={"extracted_wav": tmp_path / "in.wav"})
        with pytest.raises(RuntimeError, match="died unexpectedly"):
            StemSeparationStage(worker).run(ctx)

    def test_no_cancel_worker_cancelled_raises_runtime(self, tmp_path):
        # Without a token there is no cancel scope, so a stray cancel is a bug.
        worker = _FakeWorker(exc=WorkerCancelledError("between chunks"))
        ctx = _ctx(tmp_path, artifacts={"extracted_wav": tmp_path / "in.wav"})
        with pytest.raises(RuntimeError, match="cancelled between chunks"):
            StemSeparationStage(worker).run(ctx)

    def test_cancel_token_happy_path_passes_event(self, tmp_path):
        worker = _FakeWorker(result=(tmp_path / "v.wav", tmp_path / "i.wav"))
        token = CancelToken(event=threading.Event())
        ctx = _ctx(tmp_path, cancel=token, artifacts={"extracted_wav": tmp_path / "in.wav"})
        StemSeparationStage(worker).run(ctx)
        assert worker.calls[0][2] is token.event
        assert ctx.artifacts["vocal_wav"] == tmp_path / "v.wav"

    def test_cancel_token_worker_cancelled_translates_to_pipeline_cancelled(self, tmp_path):
        worker = _FakeWorker(exc=WorkerCancelledError("between chunks"))
        token = CancelToken(event=threading.Event())
        ctx = _ctx(tmp_path, cancel=token, artifacts={"extracted_wav": tmp_path / "in.wav"})
        with pytest.raises(PipelineCancelled) as exc_info:
            StemSeparationStage(worker).run(ctx)
        assert exc_info.value.phase is Phase.STEM_SEPARATION

    def test_cancel_token_worker_died_raises_runtime(self, tmp_path):
        worker = _FakeWorker(exc=WorkerDiedError("gone"))
        token = CancelToken(event=threading.Event())
        ctx = _ctx(tmp_path, cancel=token, artifacts={"extracted_wav": tmp_path / "in.wav"})
        with pytest.raises(RuntimeError, match="died unexpectedly"):
            StemSeparationStage(worker).run(ctx)
