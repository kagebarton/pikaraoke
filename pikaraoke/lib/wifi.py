"""The Wi-Fi network the host is on, as the text of a QR code that joins it (Linux, nmcli)."""

from __future__ import annotations

import logging
import re
import subprocess

log = logging.getLogger(__name__)

_TIMEOUT_S = 5
# WPA2 and WPA3 personal: one password for everyone, and one QR type for both.
_PASSWORD_KEYS = ("wpa-psk", "sae")


def current_wifi() -> str | None:
    """The join code for the Wi-Fi this machine is connected to, or None.

    None covers no Wi-Fi, a network that wants a login per person (or WEP) and a password that
    cannot be read. The text holds the password: never log it or put it in a response.
    """
    try:
        return _read_join_code()
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
        # The type alone: a decoding error's message quotes bytes of what was being read
        log.debug("Could not read the Wi-Fi network: %s", type(e).__name__)
        return None


def _nmcli(*args: str) -> str:
    """What nmcli prints, unescaped. Ask for one field a call, so no separator needs parsing."""
    result = subprocess.run(
        ["nmcli", "-e", "no", *args],
        capture_output=True,
        encoding="utf-8",
        timeout=_TIMEOUT_S,
        check=True,
    )
    # Only the line ending: a network name or a password may end in a space
    return result.stdout.removesuffix("\n")


def _connected_uuid() -> str | None:
    """The connection in use on the first connected Wi-Fi device."""
    for device in _nmcli("-g", "DEVICE", "device").splitlines():
        if _nmcli("-g", "GENERAL.TYPE", "device", "show", device) != "wifi":
            continue
        # "100 (connected)": the number is the part that no locale translates
        if _nmcli("-g", "GENERAL.STATE", "device", "show", device).startswith("100"):
            return _nmcli("-g", "GENERAL.CON-UUID", "device", "show", device)
    return None


def _read_join_code() -> str | None:
    uuid = _connected_uuid()
    if uuid is None:
        return None

    def field(name: str, *flags: str) -> str:
        return _nmcli(*flags, "-g", name, "connection", "show", "uuid", uuid)

    # Empty when the connection has no security at all: an open network
    key = field("802-11-wireless-security.key-mgmt")
    if key and key not in _PASSWORD_KEYS:
        return None
    parts = [
        "T:WPA" if key else "T:nopass",
        f"S:{_escape(field('802-11-wireless.ssid'))}",
    ]
    if key:
        # -s: without it nmcli prints "<hidden>" in place of the password
        password = field("802-11-wireless-security.psk", "-s")
        if not password:
            return None
        parts.append(f"P:{_escape(password)}")
    if field("802-11-wireless.hidden") == "yes":
        parts.append("H:true")
    return "WIFI:" + "".join(f"{part};" for part in parts) + ";"


def _escape(value: str) -> str:
    return re.sub(r'([\\;,:"])', r"\\\1", value)
