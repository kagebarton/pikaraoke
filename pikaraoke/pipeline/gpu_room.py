"""GpuRoom: which of the whisper and Chinese CTC models holds the card.

The whisper model and a CTC model do not fit the 6 GB card together with the stem worker, so
this is the only code that starts or stops either after startup (the stem worker is never
touched). Invariants:

* Whisper and a CTC model are never loaded together.
* A Chinese song's align step stops whisper (if it is up) and loads its language's model; a
  same-language model stays loaded for the next Chinese song, so back-to-back Chinese songs
  share one stop and restart.
* Any other song's align step, or an idle queue, puts whisper back and stops the CTC model.

Calls come from the loop thread or the job thread the loop is waiting on, never both at once;
the lock makes that safe to rely on.
"""

import logging
import threading
from collections.abc import Callable

from pikaraoke.pipeline.workers.ctc_align_worker import CtcAlignWorker
from pikaraoke.pipeline.workers.whisper_worker import WhisperWorker

logger = logging.getLogger(__name__)


class GpuRoom:
    def __init__(
        self, whisper_worker: WhisperWorker, make_ctc_worker: Callable[[str], CtcAlignWorker]
    ) -> None:
        self._whisper = whisper_worker
        self._make_ctc_worker = make_ctc_worker
        self._ctc: CtcAlignWorker | None = None
        self._lock = threading.Lock()

    def for_chinese(self, language: str) -> CtcAlignWorker:
        """The started CTC worker for ``language``, whisper stopped to make room for it."""
        with self._lock:
            if self._ctc is not None and (
                self._ctc.language != language or not self._ctc.is_alive()
            ):
                self._stop_ctc()
            if self._whisper.is_alive():
                logger.info("Stopping whisper to make room for the %s timing model", language)
                self._whisper.stop()
            if self._ctc is None:
                worker = self._make_ctc_worker(language)
                try:
                    worker.start()
                except Exception:
                    worker.kill()
                    raise
                self._ctc = worker
            return self._ctc

    def for_whisper(self) -> None:
        """Stop the CTC worker if it is up, then start whisper if it is down."""
        with self._lock:
            self._stop_ctc()
            if not self._whisper.is_alive():
                logger.info("Starting whisper again")
                self._whisper.start()

    def release_if_idle(self) -> None:
        """Give the card back to whisper when a CTC model still holds it (the queue went idle)."""
        with self._lock:
            holding = self._ctc is not None
        if holding:
            self.for_whisper()

    def recover(self) -> None:
        """After a job: restart whisper when it is down and no CTC worker holds the card.

        A deliberate stop for a Chinese song is not a crash, so whisper stays down while a CTC
        worker is alive; a CTC worker that died (out of memory) is dropped and whisper restarts.
        """
        with self._lock:
            if self._ctc is not None and not self._ctc.is_alive():
                self._stop_ctc()
            if self._ctc is None and not self._whisper.is_alive():
                self._whisper.start()

    def stop(self) -> None:
        """Shutdown: stop the CTC worker (the orchestrator stops whisper)."""
        with self._lock:
            self._stop_ctc()

    def _stop_ctc(self) -> None:
        if self._ctc is not None:
            logger.info("Stopping the %s timing model", self._ctc.language)
            self._ctc.stop()
            self._ctc = None
