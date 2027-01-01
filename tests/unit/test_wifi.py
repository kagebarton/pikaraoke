"""The Wi-Fi join code, read from a mocked nmcli."""

import logging
import subprocess

import pytest

from pikaraoke.lib import wifi
from pikaraoke.lib.wifi import current_wifi

PASSWORD = "s3cret pass"


class FakeNmcli:
    """nmcli on a laptop with loopback, a down cable and Wi-Fi; set fields to change it."""

    def __init__(self):
        self.devices = {
            "lo": ("loopback", "100 (connected (externally))", "lo-uuid"),
            "enp2s0": ("ethernet", "20 (unavailable)", ""),
            "wlp3s0": ("wifi", "100 (connected)", "home-uuid"),
        }
        self.fields = {
            "802-11-wireless-security.key-mgmt": "wpa-psk",
            "802-11-wireless.ssid": "Home",
            "802-11-wireless-security.psk": PASSWORD,
            "802-11-wireless.hidden": "no",
        }
        self.calls = []

    def __call__(self, argv, **kwargs):
        assert argv[:3] == ["nmcli", "-e", "no"] and kwargs["timeout"] and kwargs["check"]
        self.calls.append(argv)
        args = argv[3:]
        secrets = args[0] == "-s"
        _, name, *rest = args[1:] if secrets else args
        if name == "DEVICE":
            out = "\n".join(self.devices)
        elif rest[0] == "device":
            kind, state, uuid = self.devices[rest[2]]
            out = {"GENERAL.TYPE": kind, "GENERAL.STATE": state, "GENERAL.CON-UUID": uuid}[name]
        else:
            assert rest == ["connection", "show", "uuid", "home-uuid"]
            out = self.fields[name]
            if name.endswith("psk") and not secrets:
                out = "<hidden>"
        return subprocess.CompletedProcess(argv, 0, stdout=out + "\n")


@pytest.fixture
def nmcli(monkeypatch):
    fake = FakeNmcli()
    monkeypatch.setattr(wifi.subprocess, "run", fake)
    return fake


def test_a_password_network(nmcli):
    assert current_wifi() == f"WIFI:T:WPA;S:Home;P:{PASSWORD};;"


def test_wpa3_is_the_same_type_to_a_phone(nmcli):
    nmcli.fields["802-11-wireless-security.key-mgmt"] = "sae"
    assert current_wifi().startswith("WIFI:T:WPA;")


def test_an_open_network_has_no_password(nmcli):
    nmcli.fields["802-11-wireless-security.key-mgmt"] = ""
    assert current_wifi() == "WIFI:T:nopass;S:Home;;"


def test_a_hidden_network_says_so(nmcli):
    nmcli.fields["802-11-wireless.hidden"] = "yes"
    assert current_wifi() == f"WIFI:T:WPA;S:Home;P:{PASSWORD};H:true;;"


def test_separators_are_escaped_and_spaces_kept(nmcli):
    nmcli.fields["802-11-wireless.ssid"] = 'a;b,c:d"e\\f '
    nmcli.fields["802-11-wireless-security.psk"] = " p;w"
    assert current_wifi() == 'WIFI:T:WPA;S:a\\;b\\,c\\:d\\"e\\\\f ;P: p\\;w;;'


@pytest.mark.parametrize("key", ["wpa-eap", "ieee8021x", "none", "owe"])
def test_no_code_for_a_network_that_one_password_does_not_open(nmcli, key):
    nmcli.fields["802-11-wireless-security.key-mgmt"] = key
    assert current_wifi() is None


def test_no_code_for_a_password_that_cannot_be_read(nmcli):
    nmcli.fields["802-11-wireless-security.psk"] = ""
    assert current_wifi() is None


def test_no_code_for_a_wired_only_machine(nmcli):
    nmcli.devices["wlp3s0"] = ("wifi", "30 (disconnected)", "")
    assert current_wifi() is None


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("nmcli"),
        subprocess.TimeoutExpired(["nmcli"], 5),
        subprocess.CalledProcessError(10, ["nmcli"]),
        UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad byte"),
    ],
)
def test_no_code_when_nmcli_cannot_be_asked(monkeypatch, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(wifi.subprocess, "run", fail)
    assert current_wifi() is None


def test_the_password_is_not_logged(nmcli, caplog):
    caplog.set_level(logging.DEBUG)
    current_wifi()
    assert PASSWORD not in caplog.text
    assert not any(PASSWORD in part for argv in nmcli.calls for part in argv)
