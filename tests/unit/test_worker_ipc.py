"""Tests for ModelWorker, the main-app side shared by the stem, whisper and CTC workers.

A thread stands in for the subprocess: it speaks the worker protocol over the real pipes the
handle creates, so the start-up wait, the job call and the death paths run for real.
"""

import threading
from multiprocessing import Pipe

import pytest

from pikaraoke.pipeline.workers import _ipc
from pikaraoke.pipeline.workers._ipc import (
    WORKER_CONTEXT,
    ModelWorker,
    WorkerDiedError,
    drain_pipe,
    forward_cancel,
)
from tests.unit.worker_fakes import FakeContext


class Cancelled(Exception):
    pass


class FakeWorker(ModelWorker):
    name = "Fake worker"
    load_timeout = 5
    cancelled_error = Cancelled

    def __init__(self, main):
        super().__init__()
        self._main = main
        self.starts = 0

    def entry_point(self):
        return self._main

    def entry_args(self):
        return ("extra",)

    def start(self):
        self.starts += 1
        super().start()

    def _answer(self, msg):
        return list(msg[1:])

    def job(self, item, cancel_event=None):
        return self._run_job(item, cancel_event)


def serve(reply):
    """An entry point: ready, then ``reply(item, cancel_recv)`` for each job until ``None``."""

    def main(job_recv, result_send, cancel_recv, extra):
        result_send.send(("ready",))
        while (item := job_recv.recv()) is not None:
            result_send.send(reply(item, cancel_recv))

    return main


def one_job_then_exit(job_recv, result_send, cancel_recv, extra):
    result_send.send(("ready",))
    job_recv.recv()
    result_send.send(("ok", 1))


@pytest.fixture(autouse=True)
def thread_for_subprocess(monkeypatch):
    monkeypatch.setattr(_ipc, "WORKER_CONTEXT", FakeContext())


@pytest.fixture
def started():
    workers = []

    def make(main) -> FakeWorker:
        worker = FakeWorker(main)
        workers.append(worker)
        worker.start()
        return worker

    yield make
    for w in workers:
        w.stop()


class TestIpcPrimitives:
    """The spawn, forward and drain helpers the handle and the subprocess side share."""

    def test_worker_context_is_spawn(self):
        # fork-after-CUDA is unsafe; every worker must spawn.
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
        # A job that completes without cancelling sets ``done``; the forwarder must exit
        # without sending, rather than strand a thread blocked on the never-fired event.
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


class TestStart:
    def test_start_waits_for_ready_and_passes_the_entry_args(self, started):
        seen = []

        def main(job_recv, result_send, cancel_recv, extra):
            seen.append(extra)
            result_send.send(("ready",))

        worker = started(main)
        worker._process.join(2)

        assert seen == ["extra"]

    def test_a_worker_that_closes_its_pipe_during_load_raises(self):
        def dies(job_recv, result_send, cancel_recv, extra):
            result_send.close()

        with pytest.raises(WorkerDiedError, match="during model load"):
            FakeWorker(dies).start()

    def test_a_worker_that_exits_during_load_raises(self):
        def exits(job_recv, result_send, cancel_recv, extra):
            pass

        with pytest.raises(WorkerDiedError, match="Fake worker"):
            FakeWorker(exits).start()

    def test_a_message_other_than_ready_raises(self):
        def odd(job_recv, result_send, cancel_recv, extra):
            result_send.send(("hello",))

        with pytest.raises(RuntimeError, match="Unexpected boot message"):
            FakeWorker(odd).start()

    def test_a_failed_start_leaves_no_process_and_closed_pipes(self):
        def odd(job_recv, result_send, cancel_recv, extra):
            result_send.send(("hello",))

        worker = FakeWorker(odd)
        with pytest.raises(RuntimeError):
            worker.start()

        assert worker._process is None
        assert worker._job_send is None
        assert not worker.is_alive()

    def test_a_load_that_outlasts_the_timeout_is_killed(self):
        stuck = threading.Event()

        def never_ready(job_recv, result_send, cancel_recv, extra):
            stuck.wait(5)

        worker = FakeWorker(never_ready)
        worker.load_timeout = 0.2

        with pytest.raises(TimeoutError):
            worker.start()
        stuck.set()

        assert worker._process is None


class TestJob:
    def test_the_answer_goes_through_the_subclass_mapping(self, started):
        worker = started(serve(lambda item, _: ("ok", item, "more")))

        assert worker.job(("a", 1)) == [("a", 1), "more"]

    def test_a_cancelled_answer_raises_the_subclass_error(self, started):
        worker = started(serve(lambda item, _: ("cancelled",)))

        with pytest.raises(Cancelled, match="Fake worker"):
            worker.job(("a",))

    def test_an_error_answer_raises_with_the_name_and_text(self, started):
        worker = started(serve(lambda item, _: ("error", "out of memory")))

        with pytest.raises(RuntimeError, match="Fake worker error: out of memory"):
            worker.job(("a",))

    def test_a_worker_that_was_never_started_raises(self):
        with pytest.raises(WorkerDiedError, match="not running"):
            FakeWorker(serve(lambda item, _: ("ok",))).job(("a",))

    def test_a_pipe_closed_during_the_job_raises(self, started):
        def closes(job_recv, result_send, cancel_recv, extra):
            result_send.send(("ready",))
            job_recv.recv()
            result_send.close()

        worker = started(closes)

        with pytest.raises(WorkerDiedError, match="during job"):
            worker.job(("a",))

    def test_a_process_that_dies_during_the_job_raises(self, started):
        def exits(job_recv, result_send, cancel_recv, extra):
            result_send.send(("ready",))
            job_recv.recv()

        worker = started(exits)

        with pytest.raises(WorkerDiedError, match="during job"):
            worker.job(("a",))


class TestRestart:
    def test_a_subprocess_that_died_between_jobs_is_restarted_before_the_next(self, started):
        worker = started(one_job_then_exit)
        assert worker.job(("a",)) == [1]
        worker._process.join(2)
        assert not worker.is_alive()

        assert worker.job(("b",)) == [1]
        assert worker.starts == 2

    def test_a_load_timeout_in_a_restart_does_not_end_restarts_for_the_next_job(self, started):
        loads = []

        def main(job_recv, result_send, cancel_recv, extra):
            loads.append(1)
            if len(loads) == 2:  # the first restart never becomes ready
                threading.Event().wait(5)
                return
            result_send.send(("ready",))
            while (item := job_recv.recv()) is not None:
                result_send.send(("ok", len(loads)))
                return

        worker = started(main)
        worker.job(("a",))
        worker._process.join(2)
        worker.load_timeout = 0.2
        with pytest.raises(TimeoutError):
            worker.job(("b",))
        worker.load_timeout = 5

        assert worker.job(("c",)) == [3]

    def test_a_stopped_worker_does_not_restart_for_a_job(self, started):
        worker = started(serve(lambda item, _: ("ok",)))
        worker.stop()

        with pytest.raises(WorkerDiedError, match="not running"):
            worker.job(("a",))

        assert worker.starts == 1

    def test_a_cancel_already_set_when_the_restart_finishes_sends_nothing(self, started):
        sent = []

        def main(job_recv, result_send, cancel_recv, extra):
            result_send.send(("ready",))
            while (item := job_recv.recv()) is not None:
                sent.append(item)
                result_send.send(("ok", 1))
                return

        worker = started(main)
        worker.job(("a",))
        worker._process.join(2)
        cancel = threading.Event()
        cancel.set()

        with pytest.raises(Cancelled, match="before it was sent"):
            worker.job(("b",), cancel)

        assert sent == [("a",)]
        assert worker.starts == 2


class TestCancel:
    def test_a_cancel_set_before_the_job_raises_and_sends_nothing(self, started):
        sent = []
        worker = started(serve(lambda item, _: (sent.append(item), ("ok",))[1]))
        cancel = threading.Event()
        cancel.set()

        with pytest.raises(Cancelled, match="before it was sent"):
            worker.job(("a",), cancel)

        assert sent == []
        assert worker.is_alive()

    def test_a_set_event_reaches_the_subprocess_during_the_job(self, started):
        def reply(item, cancel_recv):
            return ("cancelled",) if cancel_recv.poll(3) else ("ok", 1)

        worker = started(serve(reply))
        cancel = threading.Event()
        threading.Timer(0.2, cancel.set).start()

        with pytest.raises(Cancelled):
            worker.job(("a",), cancel)

    def test_a_cancel_left_from_an_earlier_job_is_drained_before_the_next(self, started):
        worker = started(serve(lambda item, cancel_recv: ("ok", cancel_recv.poll(0.3))))
        worker._cancel_send.send(1)

        assert worker.job(("a",)) == [False]

    def test_the_cancel_pipe_is_not_read_after_the_answer(self, started):
        holder = []

        def reply(item, cancel_recv):
            holder[0]._cancel_send.send(1)  # a late cancel lands just as the job ends
            return ("ok", 1)

        worker = started(serve(reply))
        holder.append(worker)

        worker.job(("a",))

        assert worker._cancel_recv.poll(0.5)


class TestStopAndKill:
    def test_stop_ends_the_subprocess_and_a_second_stop_is_a_noop(self):
        received = []

        def main(job_recv, result_send, cancel_recv, extra):
            result_send.send(("ready",))
            received.append(job_recv.recv())

        worker = FakeWorker(main)
        worker.start()

        worker.stop()

        assert received == [None]

        assert not worker.is_alive()
        assert worker._process is None
        worker.stop()

    def test_stop_on_a_dead_subprocess_closes_its_pipes(self, started):
        worker = started(one_job_then_exit)
        worker.job(("a",))
        worker._process.join(2)
        job_send = worker._job_send

        worker.stop()

        assert job_send.closed
        assert worker._job_send is None

    def test_kill_clears_the_process_handle_and_the_pipes(self, started):
        worker = started(serve(lambda item, _: ("ok",)))
        job_send = worker._job_send

        worker.kill()

        assert worker._process is None
        assert job_send.closed
        assert not worker.is_alive()

    def test_a_worker_that_was_never_started_is_not_alive_and_stops_quietly(self):
        worker = FakeWorker(serve(lambda item, _: ("ok",)))

        assert not worker.is_alive()
        worker.stop()
        worker.kill()
