"""A thread standing in for a model worker's subprocess, shared by the worker tests.

``WORKER_CONTEXT`` is patched to :class:`FakeContext`, so the real ``ModelWorker`` creates real
pipes and the "subprocess" speaks the worker protocol over them from a thread.
"""

import threading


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
