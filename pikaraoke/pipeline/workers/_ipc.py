"""Shared IPC for model worker subprocesses.

The stem, whisper and CTC workers each run one model in a spawned subprocess and share the
main-app side: :class:`ModelWorker` owns the pipes, the start-up wait, stop and kill, and the job
call (restart if dead, forward the cancel, wait for the answer). The primitives it is built from
(cancel forwarding, pipe draining, stdio redirect) are module functions the subprocess side uses
too.

Always 'spawn': fork-after-CUDA is unsafe, since any prior torch.cuda.* call in the parent leaves
the child with a duplicated, broken CUDA context.
"""

import logging
import multiprocessing as mp
import os
import threading
import time
from collections.abc import Callable
from multiprocessing import Pipe
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from typing import Any

logger = logging.getLogger(__name__)

# Always use 'spawn' for worker subprocesses. fork-after-CUDA is
# unsafe: any prior torch.cuda.* call in the parent (intentional or
# not) leaves the child with a duplicated, broken CUDA context.
# Using a dedicated context here ensures all three workers are immune
# regardless of what the parent process does.
WORKER_CONTEXT = mp.get_context("spawn")


class WorkerDiedError(Exception):
    """Raised when a worker subprocess dies during a job or boot."""


def forward_cancel(event: threading.Event, cancel_send: Connection, done: threading.Event) -> None:
    """Daemon-thread target: forward the cancel event to the cancel pipe.

    Bridges the main-process threading world to the subprocess Pipe world.
    Exits when the cancel fires (one byte sent — a job only needs one) or
    when ``done`` is set by the job finishing. Without the ``done`` exit,
    every uncancelled job would strand a thread blocked on ``event.wait()``
    for the life of the process.
    """
    while not done.is_set():
        if event.wait(0.5):
            if not done.is_set():
                try:
                    cancel_send.send(1)
                except (OSError, BrokenPipeError):
                    pass
            return


def drain_pipe(conn: Connection) -> None:
    """Non-blocking: read and discard any pending messages."""
    while conn.poll(0):
        try:
            conn.recv()
        except (EOFError, OSError):
            break


def redirect_stdio_to_pty(pty_slave_path: str | None) -> None:
    """Point this subprocess's stdout and stderr at the processing terminal's PTY.

    The worker is spawned, so it cannot inherit the parent's fd and opens the device by path.
    The dup2 is at fd level so C-level writes (CTranslate2, CUDA) are caught too. Permanent for
    the subprocess lifetime; falls back to the parent's stdout/stderr when the PTY cannot be
    opened (the parent already tore the terminal down).
    """
    if pty_slave_path is None:
        return
    try:
        pty_fd = os.open(pty_slave_path, os.O_WRONLY)
        os.dup2(pty_fd, 1)
        os.dup2(pty_fd, 2)
        os.close(pty_fd)
    except OSError:
        pass


class ModelWorker:
    """Main-app side of one model subprocess; a subclass adds its job methods.

    The subprocess entry point takes ``(job_recv, result_send, cancel_recv, *entry_args)``, sends
    ``("ready",)`` once its model is loaded, then answers each job with ``("ok", ...)``,
    ``("cancelled",)`` or ``("error", message)`` until it reads ``None``. A subclass sets
    ``name``, ``load_timeout`` and ``cancelled_error``, supplies ``entry_point`` and
    ``entry_args``, and overrides ``_answer`` when its ``"ok"`` payload is not ``msg[1]``.

    The cancel pipe is drained here only before a job is sent, never after its answer: the
    subprocess drains its own end, and a second reader could eat the next job's cancel.
    """

    name = "Worker"
    load_timeout = 60.0
    cancelled_error: type[Exception] = RuntimeError

    def __init__(self) -> None:
        self._process: BaseProcess | None = None
        self._job_send: Connection | None = None
        self._result_recv: Connection | None = None
        self._cancel_send: Connection | None = None
        self._cancel_recv: Connection | None = None
        self._ends: list[Connection] = []
        self._started = False  # has started once and not been stopped: a dead handle restarts

    def entry_point(self) -> Callable:
        """The subprocess's ``main(job_recv, result_send, cancel_recv, *entry_args)``."""
        raise NotImplementedError

    def entry_args(self) -> tuple:
        """The subprocess arguments that follow the three pipe ends."""
        raise NotImplementedError

    def _answer(self, msg: tuple) -> Any:
        """The job's result from its ``("ok", ...)`` message."""
        return msg[1]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Spawn the subprocess with fresh pipes and block until its model is loaded.

        Raises:
            WorkerDiedError: If the subprocess dies during model load.
            TimeoutError: If the subprocess doesn't become ready in time.
        """
        self._close_all_connections()
        job_recv, self._job_send = Pipe(duplex=False)
        self._result_recv, result_send = Pipe(duplex=False)
        self._cancel_recv, self._cancel_send = Pipe(duplex=False)
        self._ends = [self._job_send, self._result_recv, self._cancel_send]
        self._ends += [job_recv, result_send, self._cancel_recv]
        self._process = WORKER_CONTEXT.Process(
            target=self.entry_point(),
            args=(job_recv, result_send, self._cancel_recv, *self.entry_args()),
            daemon=True,
        )
        self._process.start()
        logger.info("%s subprocess started (PID %d)", self.name, self._process.pid)

        try:
            msg = self._await_message("model load", time.monotonic() + self.load_timeout)
            if msg != ("ready",):
                raise RuntimeError(f"Unexpected boot message: {msg}")
        except Exception:
            self.kill()
            raise
        self._started = True
        logger.info("%s ready", self.name)

    def stop(self) -> None:
        """Graceful shutdown: send the sentinel, join, fall back to kill.

        A stopped worker stays stopped: the next job raises instead of restarting it.
        """
        if self._process is not None and self._process.is_alive():
            if self._job_send is not None:
                try:
                    self._job_send.send(None)
                except OSError:
                    pass
            try:
                self._process.join(timeout=10)
            except OSError:
                pass
        self.kill()
        self._started = False

    def kill(self) -> None:
        """SIGKILL the subprocess if it is still running and discard its pipes and handle."""
        if self._process is not None and self._process.is_alive():
            try:
                self._process.kill()
                self._process.join(timeout=3)
            except OSError:
                pass
        self._process = None
        self._close_all_connections()

    def is_alive(self) -> bool:
        return self._process is not None and self._process.is_alive()

    # ------------------------------------------------------------------
    # Jobs
    # ------------------------------------------------------------------

    def _run_job(self, job: tuple, cancel_event: threading.Event | None) -> Any:
        """Send ``job`` and wait for its answer, restarting a dead subprocess first.

        A subprocess that was started and then died or was killed (a load timeout, an out of
        memory) restarts here; one never started, or stopped, raises.

        Raises:
            ``cancelled_error``: On ``("cancelled",)``, or when ``cancel_event`` is already set
                by the time the job would be sent (nothing is sent).
            WorkerDiedError: If the subprocess is not running or dies during the job.
            RuntimeError: On ``("error", message)``.
        """
        if self._process is None and not self._started:
            raise WorkerDiedError(f"{self.name} is not running")
        if self._process is None or not self._process.is_alive():
            logger.warning(
                "%s subprocess (PID %s) is not alive; restarting before next job",
                self.name,
                self._process.pid if self._process else None,
            )
            self.start()
        # The subprocess drains the cancel pipe when it takes a job, which would eat a cancel
        # forwarded at once for an event that is already set.
        if cancel_event is not None and cancel_event.is_set():
            raise self.cancelled_error(f"{self.name} job cancelled before it was sent")

        drain_pipe(self._cancel_recv)  # a stale cancel from an earlier job
        self._job_send.send(job)

        forwarder_done: threading.Event | None = None
        if cancel_event is not None and self._cancel_send is not None:
            forwarder_done = threading.Event()
            threading.Thread(
                target=forward_cancel,
                args=(cancel_event, self._cancel_send, forwarder_done),
                daemon=True,
            ).start()
        try:
            msg = self._await_message("job")
        finally:
            if forwarder_done is not None:
                forwarder_done.set()

        if msg[0] == "ok":
            return self._answer(msg)
        if msg[0] == "cancelled":
            raise self.cancelled_error(f"{self.name} job cancelled (model still loaded)")
        raise RuntimeError(f"{self.name} error: {msg[1]}")

    def _await_message(self, phase: str, deadline: float | None = None) -> tuple:
        """The subprocess's next message; death or a closed pipe is a WorkerDiedError."""
        proc, results = self._process, self._result_recv
        while True:
            if results.poll(0.5):
                try:
                    return results.recv()
                except EOFError:
                    raise WorkerDiedError(
                        f"{self.name} pipe closed during {phase} (exit={proc.exitcode})"
                    )
            if not proc.is_alive():
                raise WorkerDiedError(f"{self.name} died during {phase} (exit={proc.exitcode})")
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError(f"{self.name} did not become ready in time")

    def _close_all_connections(self) -> None:
        for conn in self._ends:
            try:
                conn.close()
            except OSError:
                pass
        self._ends = []
        self._job_send = self._result_recv = self._cancel_send = self._cancel_recv = None
