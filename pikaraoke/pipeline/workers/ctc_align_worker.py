"""CTC align worker: one Chinese character-CTC model in a subprocess, timing a sheet's units.

Shaped like :class:`WhisperWorker`: a spawned subprocess loads one language's model at fp16 on
the card (fp32 on the CPU) and stays loaded across jobs; a cancel lands between 30 s windows and
leaves the model loaded; an out-of-memory error ends the subprocess. The pure helpers
(``chunked_emission``, ``unit_tokens``, ``unit_spans``) are the probe's
``scripts/zh_probe/arms.py`` (``chinese_karaoke``) reimplemented, so a unit's frames match what
Ken heard; ``transformers`` and OpenCC are imported in the subprocess only.

Never loaded beside the whisper model: :class:`pikaraoke.pipeline.gpu_room.GpuRoom` starts and
stops both.
"""

import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from multiprocessing import Pipe
from multiprocessing.connection import Connection
from pathlib import Path
from typing import TYPE_CHECKING

from pikaraoke.pipeline.workers._ipc import (
    WORKER_CONTEXT,
    WorkerDiedError,
    drain_pipe,
    forward_cancel,
    redirect_stdio_to_pty,
)
from pikaraoke.pipeline.workers.whisper_worker import AlignmentCancelledError

if TYPE_CHECKING:
    import numpy as np
    import torch

logger = logging.getLogger(__name__)

# The slowest start is a first load of Cantonese's 2.4 GB weights from a cold disk.
CTC_LOAD_TIMEOUT_SEC = 120

SAMPLE_RATE = 16000
WINDOW_S = 30.0  # audio per model call
CONTEXT_S = 2.0  # neighbouring audio shown to each call and then dropped

# One unit's (start, end, score): frames in seconds and the mean probability the model gave its
# tokens, or None when the unit has no token in the model
Span = tuple[float, float, float] | None


class _Cancelled(Exception):
    """Raised between windows when a cancel arrived; the model stays loaded."""


# ============================================================================
# Pure helpers (run in the subprocess; tested with a fake model)
# ============================================================================


def chunked_emission(
    emit: Callable[["np.ndarray"], "torch.Tensor"],
    audio: "np.ndarray",
    frame_s: float,
    cancelled: Callable[[], bool] = lambda: False,
) -> "torch.Tensor":
    """Log-probabilities (frames, classes) for a whole song from fixed windows.

    Each window of ``WINDOW_S`` is shown ``CONTEXT_S`` of its neighbours, whose frames are
    dropped, so memory stays flat for a 5-minute song and window edges do not show. A tail
    shorter than the context joins the window before it: cut short by the song's end, that
    window could not give a full window of frames. ``cancelled`` is asked before each window and
    raises :class:`_Cancelled`.
    """
    import torch

    window, context = round(WINDOW_S * SAMPLE_RATE), round(CONTEXT_S * SAMPLE_RATE)
    per_window = round(WINDOW_S / frame_s)
    starts = range(0, max(len(audio) - context, 0) + 1, window)
    pieces = []
    for a in starts:
        if cancelled():
            raise _Cancelled
        last = a == starts[-1]
        lo, hi = max(0, a - context), len(audio) if last else a + window + context
        skip = round((a - lo) / SAMPLE_RATE / frame_s)
        frames = emit(audio[lo:hi])[skip:]
        pieces.append(frames if last else frames[:per_window])
    if any(len(p) != per_window for p in pieces[:-1]):
        raise ValueError(f"window frame counts differ: {[len(p) for p in pieces]}")
    return torch.cat(pieces)


def make_lookup(
    vocab: dict[str, int], converters: tuple[Callable[[str], str], ...]
) -> Callable[[str], int | None]:
    """A character's token id: its own, else its case or Traditional/Simplified counterpart.

    ``converters`` are the two OpenCC conversions (``t2s``, ``s2t``); the order is the probe's
    (as written, upper, lower, then the conversions).
    """

    def lookup(char: str) -> int | None:
        for variant in (char, char.upper(), char.lower(), *(c(char) for c in converters)):
            if variant in vocab:
                return vocab[variant]
        return None

    return lookup


def unit_tokens(units: list[str], lookup: Callable[[str], int | None]) -> list[list[int]]:
    """Each unit's token ids; a unit with a character the model lacks gets none (untimed)."""
    out = []
    for text in units:
        ids = [lookup(c) for c in text]
        out.append([] if None in ids else ids)
    return out


def unit_spans(
    emission: "torch.Tensor", tokens: list[list[int]], blank: int, frame_s: float
) -> list[Span]:
    """CTC forced alignment: each unit's (first frame, end frame, score), None for no tokens.

    The score is the mean of the unit's tokens' mean probability over their frames, so a Latin
    word averages its letters.
    """
    import torch
    import torchaudio.functional as taf

    flat = [t for ids in tokens for t in ids]
    if not flat:
        return [None] * len(tokens)
    targets = torch.tensor([flat], dtype=torch.int32)
    aligned, scores = taf.forced_align(emission[None], targets, blank=blank)
    token_spans = taf.merge_tokens(aligned[0], scores[0].exp(), blank=blank)
    if len(token_spans) != len(flat):
        raise ValueError(f"aligned {len(token_spans)} tokens of {len(flat)}")
    out: list[Span] = []
    k = 0
    for ids in tokens:
        group = token_spans[k : k + len(ids)]
        k += len(ids)
        out.append(
            (
                group[0].start * frame_s,
                group[-1].end * frame_s,
                sum(t.score for t in group) / len(group),
            )
            if group
            else None
        )
    return out


def decode_16k_mono(path: str) -> "np.ndarray":
    """The stem as float32 mono at the model's sample rate."""
    import numpy as np

    raw = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", path, "-ac", "1"]
        + ["-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


# ============================================================================
# Parent-side handle
# ============================================================================


class CtcAlignWorker:
    """One language's CTC model in a subprocess.

    ``start()`` loads the model and blocks until it is ready; ``align()`` times a list of units
    against a vocal stem; ``stop()`` ends the process (its memory goes back to the card).
    """

    def __init__(
        self,
        language: str,
        folder: Path,
        frame_s: float,
        pty_slave_path: str | None = None,
        log_level: int = logging.INFO,
    ) -> None:
        self.language = language
        self._folder = folder
        self._frame_s = frame_s
        self._pty_slave_path = pty_slave_path
        self._log_level = log_level
        self._process = None
        self._job_send: Connection | None = None
        self._result_recv: Connection | None = None
        self._cancel_send: Connection | None = None
        self._cancel_recv: Connection | None = None
        self._ends: list[Connection] = []

    # ------------------------------------------------------------------
    # Subprocess lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Spawn the subprocess with fresh IPC channels, wait until the model is loaded.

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
            target=_worker_main,
            args=(
                job_recv,
                result_send,
                self._cancel_recv,
                str(self._folder),
                self._frame_s,
                self._log_level,
                self._pty_slave_path,
            ),
            daemon=True,
        )
        self._process.start()
        logger.info("CTC worker (%s) subprocess started (PID %d)", self.language, self._process.pid)

        deadline = time.monotonic() + CTC_LOAD_TIMEOUT_SEC
        while True:
            if self._result_recv.poll(0.5):
                try:
                    msg = self._result_recv.recv()
                except EOFError:
                    raise WorkerDiedError(
                        f"CTC worker pipe closed during model load "
                        f"(exit={self._process.exitcode})"
                    )
                if msg == ("ready",):
                    logger.info("CTC worker (%s) ready", self.language)
                    return
                raise RuntimeError(f"Unexpected boot message: {msg}")
            if not self._process.is_alive():
                raise WorkerDiedError(
                    f"CTC worker died during model load (exit={self._process.exitcode})"
                )
            if time.monotonic() > deadline:
                self.kill()
                raise TimeoutError("CTC worker did not become ready in time")

    def stop(self) -> None:
        """Graceful shutdown: send the sentinel, join, fall back to kill."""
        if self._process is None or not self._process.is_alive():
            self._close_all_connections()
            return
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

    def kill(self) -> None:
        """SIGKILL the subprocess if it is still running and discard its IPC channels."""
        if self._process is not None and self._process.is_alive():
            try:
                self._process.kill()
                self._process.join(timeout=3)
            except OSError:
                pass
        self._close_all_connections()

    def is_alive(self) -> bool:
        return self._process is not None and self._process.is_alive()

    # ------------------------------------------------------------------
    # Inference
    # ------------------------------------------------------------------

    def align(
        self,
        vocal_path: Path,
        units: list[str],
        cancel_event: threading.Event | None = None,
    ) -> list[Span]:
        """Time each unit (a Han character or a Latin word) against the vocal stem.

        Returns one ``(start_s, end_s, score)`` per unit, None for a unit with a character the
        model has no token for.

        Raises:
            AlignmentCancelledError: If cancelled between windows (model still loaded).
            WorkerDiedError: If the subprocess dies during the job.
            RuntimeError: If the subprocess reports an error (out of memory included).
        """
        proc, job_send, results = self._process, self._job_send, self._result_recv
        if proc is None or job_send is None or results is None:
            raise WorkerDiedError("CTC worker is not running")
        if not proc.is_alive():
            raise WorkerDiedError(f"CTC worker died between jobs (exit={proc.exitcode})")

        if self._cancel_recv is not None:
            drain_pipe(self._cancel_recv)  # a stale cancel from an earlier job
        job_send.send(("align", str(vocal_path), units))

        forwarder_done: threading.Event | None = None
        if cancel_event is not None and self._cancel_send is not None:
            forwarder_done = threading.Event()
            threading.Thread(
                target=forward_cancel,
                args=(cancel_event, self._cancel_send, forwarder_done),
                daemon=True,
            ).start()
        try:
            while True:
                if results.poll(0.5):
                    try:
                        msg = results.recv()
                    except EOFError:
                        raise WorkerDiedError(
                            f"CTC worker pipe closed during job (exit={proc.exitcode})"
                        )
                    break
                if not proc.is_alive():
                    raise WorkerDiedError(f"CTC worker died during job (exit={proc.exitcode})")
        finally:
            if forwarder_done is not None:
                forwarder_done.set()
            if self._cancel_recv is not None:
                drain_pipe(self._cancel_recv)

        if msg[0] == "ok":
            return msg[1]
        if msg[0] == "cancelled":
            raise AlignmentCancelledError("CTC align cancelled (model still loaded)")
        raise RuntimeError(f"CTC worker error: {msg[1]}")

    def _close_all_connections(self) -> None:
        for conn in self._ends:
            try:
                conn.close()
            except OSError:
                pass
        self._ends = []
        self._job_send = self._result_recv = self._cancel_send = self._cancel_recv = None


# ============================================================================
# Subprocess entry point
# ============================================================================


def _worker_main(
    job_recv: Connection,
    result_send: Connection,
    cancel_recv: Connection,
    folder: str,
    frame_s: float,
    log_level: int,
    pty_slave_path: str | None,
) -> None:
    """Load the model, send ``("ready",)``, then serve ``("align", path, units)`` jobs.

    Answers: ``("ok", spans)``, ``("cancelled",)`` or ``("error", message)``.
    """
    redirect_stdio_to_pty(pty_slave_path)
    try:
        _serve(job_recv, result_send, cancel_recv, folder, frame_s, log_level)
    except BaseException:
        import traceback

        from pikaraoke.lib.get_platform import get_temp_directory

        try:
            crash_log = os.path.join(get_temp_directory(), "ctc_worker_crash.log")
            with open(crash_log, "a") as f:
                f.write(f"--- ctc worker crash (pid {os.getpid()}) ---\n")
                traceback.print_exc(file=f)
        except OSError:
            pass
        raise


def _serve(
    job_recv: Connection,
    result_send: Connection,
    cancel_recv: Connection,
    folder: str,
    frame_s: float,
    log_level: int,
) -> None:
    worker_log = _setup_worker_logger(log_level)
    worker_log.info("CTC worker process started (PID %d)", os.getpid())
    # Before torch initializes CUDA, as the other workers do: lets the allocator share a small
    # card with mpv and the stem worker.
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

    import numpy as np
    import torch
    from opencc import OpenCC
    from transformers import AutoModelForCTC, AutoProcessor

    oom_types: tuple[type[BaseException], ...] = (
        getattr(torch.cuda, "OutOfMemoryError", RuntimeError),
        MemoryError,
    )
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    started = time.time()
    processor = AutoProcessor.from_pretrained(folder)
    # Converted on the CPU so that fp32 weights never reach the card.
    model = AutoModelForCTC.from_pretrained(folder).to(dtype).to(device).eval()
    vocab = processor.tokenizer.get_vocab()
    blank = model.config.pad_token_id
    worker_log.info("CTC model loaded in %.1fs (%s, %s)", time.time() - started, device, dtype)

    lookup = make_lookup(vocab, (OpenCC("t2s").convert, OpenCC("s2t").convert))

    def emit(chunk: "np.ndarray") -> "torch.Tensor":
        features = processor(chunk, sampling_rate=SAMPLE_RATE, return_tensors="pt")
        key = "input_values" if "input_values" in features else "input_features"
        with torch.inference_mode():
            logits = model(features[key].to(device, dtype)).logits[0]
        return torch.log_softmax(logits.float(), dim=-1).cpu()

    result_send.send(("ready",))
    try:
        while True:
            item = job_recv.recv()
            if item is None:
                break
            _, vocal_path, units = item
            drain_pipe(cancel_recv)
            try:
                audio = decode_16k_mono(vocal_path)
                emission = chunked_emission(emit, audio, frame_s, lambda: cancel_recv.poll(0))
                spans = unit_spans(emission, unit_tokens(units, lookup), blank, frame_s)
                if not torch.isfinite(emission).all():
                    worker_log.warning("CTC emission holds non-finite values")
                result_send.send(("ok", spans))
            except _Cancelled:
                worker_log.info("Cancelled between windows; model still loaded")
                result_send.send(("cancelled",))
            except oom_types as e:
                worker_log.error("OOM during CTC align of %s: %s", vocal_path, e)
                try:
                    result_send.send(("error", f"OOM during CTC align: {e}"))
                except (OSError, BrokenPipeError):
                    pass
                return  # a fresh subprocess is the only safe recovery from OOM
            except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as e:
                worker_log.exception("CTC align failed")
                result_send.send(("error", str(e) or type(e).__name__))
            finally:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                drain_pipe(cancel_recv)
    finally:
        del model
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        worker_log.info("CTC model unloaded")


def _setup_worker_logger(log_level: int) -> logging.Logger:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("[%(asctime)s] %(levelname)s: %(message)s", datefmt="%H:%M:%S")
    )
    worker_logger = logging.getLogger(__name__)
    worker_logger.handlers = []
    worker_logger.addHandler(handler)
    worker_logger.propagate = False
    worker_logger.setLevel(log_level)
    return worker_logger
