"""Tests for ModelWorker, the main-app side shared by the stem, whisper and CTC workers.

A thread stands in for the subprocess: it speaks the worker protocol over the real pipes the
handle creates, so the start-up wait, the job call and the death paths run for real.
"""

import threading

import pytest

from pikaraoke.pipeline.workers import _ipc
from pikaraoke.pipeline.workers._ipc import ModelWorker, WorkerDiedError


class Cancelled(Exception):
    pass


class FakeProcess:
    pid = 4242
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

        with pytest.raises(Cancelled, match="restart"):
            worker.job(("b",), cancel)

        assert sent == [("a",)]
        assert worker.starts == 2


class TestCancel:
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
        worker = FakeWorker(serve(lambda item, _: ("ok",)))
        worker.start()

        worker.stop()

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
