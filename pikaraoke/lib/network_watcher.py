"""Follows the network the host is on, so the TV shows an address that still works."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from pikaraoke.lib.network import get_ip

log = logging.getLogger(__name__)

_POLL_S = 5.0


class NetworkWatcher:
    """Looks at the network every few seconds and reports what changed.

    On a thread of its own: neither the overlay nor the playback thread may wait on the system.
    """

    def __init__(self, platform: str, ip: str, on_address: Callable[[str], None]) -> None:
        self._platform = platform
        self._ip = ip
        self._on_address = on_address
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="network-watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()

    def check(self) -> None:
        """Look once. A dropped network keeps the last good address."""
        ip = get_ip(self._platform)
        if not ip.startswith("127.") and ip != self._ip:
            self._ip = ip
            self._on_address(ip)

    def _run(self) -> None:
        while not self._stopping.wait(_POLL_S):
            try:
                self.check()
            except Exception:  # the thread must outlive any one bad look
                log.exception("Network check failed")
