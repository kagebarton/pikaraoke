"""The watcher that follows the host's network: what it reports, and what it ignores."""

import threading
from unittest.mock import MagicMock

import pytest

from pikaraoke.lib import network_watcher
from pikaraoke.lib.network_watcher import NetworkWatcher


@pytest.fixture
def seen_ip(monkeypatch):
    """The address get_ip will find next; set ``seen_ip.return_value``."""
    get_ip = MagicMock(return_value="192.168.1.5")
    monkeypatch.setattr(network_watcher, "get_ip", get_ip)
    return get_ip


def watcher_at(ip="192.168.1.5"):
    on_address = MagicMock()
    return NetworkWatcher("linux", ip, on_address), on_address


def test_a_new_address_is_reported_once(seen_ip):
    watcher, on_address = watcher_at()
    seen_ip.return_value = "10.0.0.9"
    watcher.check()
    watcher.check()
    on_address.assert_called_once_with("10.0.0.9")


def test_the_same_address_is_not_reported(seen_ip):
    watcher, on_address = watcher_at()
    watcher.check()
    on_address.assert_not_called()


def test_a_dropped_network_keeps_the_last_good_address(seen_ip):
    watcher, on_address = watcher_at()
    seen_ip.return_value = "127.0.0.1"
    watcher.check()
    seen_ip.return_value = "192.168.1.5"
    watcher.check()
    on_address.assert_not_called()


def test_a_start_without_a_network_reports_the_address_when_it_comes(seen_ip):
    watcher, on_address = watcher_at("127.0.0.1")
    watcher.check()
    on_address.assert_called_once_with("192.168.1.5")


def test_the_thread_outlives_a_failed_look_and_stops(seen_ip, monkeypatch):
    monkeypatch.setattr(network_watcher, "_POLL_S", 0.001)
    reported = threading.Event()

    def on_address(ip):
        reported.set()

    looks = iter([OSError("no adapter")])

    def get_ip(platform):
        for error in looks:
            raise error
        return "10.0.0.9"

    seen_ip.side_effect = get_ip
    watcher = NetworkWatcher("linux", "192.168.1.5", on_address)
    watcher.start()
    try:
        assert reported.wait(timeout=2)
    finally:
        watcher.stop()
    watcher._thread.join(timeout=2)
    assert not watcher._thread.is_alive()
