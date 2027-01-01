"""The watcher that follows the host's network: what it reports, and what it ignores."""

import logging
import threading
from unittest.mock import MagicMock

import pytest

from pikaraoke.lib import network_watcher
from pikaraoke.lib.network_watcher import NetworkWatcher

CODE = "WIFI:T:WPA;S:Home;P:s3cret;;"


@pytest.fixture
def seen_ip(monkeypatch):
    """The address get_ip will find next; set ``seen_ip.return_value``."""
    get_ip = MagicMock(return_value="192.168.1.5")
    monkeypatch.setattr(network_watcher, "get_ip", get_ip)
    return get_ip


@pytest.fixture(autouse=True)
def seen_wifi(monkeypatch):
    """The join code current_wifi will find next; no test may ask the real nmcli."""
    current_wifi = MagicMock(return_value=CODE)
    monkeypatch.setattr(network_watcher, "current_wifi", current_wifi)
    return current_wifi


def watcher_at(ip="192.168.1.5", wanted=lambda: False):
    on_address, on_wifi = MagicMock(), MagicMock()
    return NetworkWatcher("linux", ip, on_address, wanted, on_wifi), on_address


def wifi_watcher(switch):
    on_wifi = MagicMock()
    watcher = NetworkWatcher(
        "linux", "192.168.1.5", MagicMock(), lambda: switch["on"], on_wifi=on_wifi
    )
    return watcher, on_wifi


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
    watcher = NetworkWatcher("linux", "192.168.1.5", on_address, lambda: False, MagicMock())
    watcher.start()
    try:
        assert reported.wait(timeout=2)
    finally:
        watcher.stop()
    watcher._thread.join(timeout=2)
    assert not watcher._thread.is_alive()


def test_the_wifi_is_not_read_while_the_switch_is_off(seen_ip, seen_wifi):
    watcher, on_wifi = wifi_watcher({"on": False})
    watcher.check()
    seen_wifi.assert_not_called()
    on_wifi.assert_not_called()
    assert watcher.wifi is None


def test_the_code_is_followed_across_networks(seen_ip, seen_wifi):
    watcher, on_wifi = wifi_watcher({"on": True})
    watcher.check()
    watcher.check()
    assert watcher.wifi == CODE and on_wifi.call_count == 1
    seen_wifi.return_value = None  # unplugged from the Wi-Fi, or one that has no code
    watcher.check()
    assert watcher.wifi is None and on_wifi.call_count == 2


def test_switching_off_drops_the_code(seen_ip):
    switch = {"on": True}
    watcher, on_wifi = wifi_watcher(switch)
    watcher.check()
    switch["on"] = False
    watcher.check()
    assert watcher.wifi is None and on_wifi.call_count == 2


def test_the_password_is_not_logged(seen_ip, caplog):
    caplog.set_level(logging.DEBUG)
    watcher, _ = wifi_watcher({"on": True})
    watcher.check()
    assert "s3cret" not in caplog.text
