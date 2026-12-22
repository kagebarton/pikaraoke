"""The pin on a song whose admin put an older alignment version back.

A pin is the file ``alignment_debug/<stem>.restored``. It starts with the stem, so the song
owns it: a rename moves it, a delete removes it and a backup carries it. Nothing here reads
the bundle, and the bundle readers ignore the pin. A run that writes a new bundle ends it.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

PIN_SUFFIX = ".restored"


@dataclass(frozen=True)
class Pin:
    captured_at: str  # the restored version's bundle captured_at
    backup: str  # the regen_backups/ folder it was restored from


def pin_path(folder: Path, stem: str) -> Path:
    return folder / "alignment_debug" / f"{stem}{PIN_SUFFIX}"


def read_pin(folder: Path, stem: str) -> Pin | None:
    """The song's pin; None when it has none or the file is unreadable (logged)."""
    path = pin_path(folder, stem)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Pin(captured_at=data["captured_at"], backup=data["backup"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.warning("Ignoring unreadable pin %s: %s", path, e)
        return None


def write_pin(folder: Path, stem: str, pin: Pin) -> None:
    path = pin_path(folder, stem)
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps({"captured_at": pin.captured_at, "backup": pin.backup}), encoding="utf-8"
    )
    tmp.replace(path)


def clear_pin(folder: Path, stem: str) -> None:
    pin_path(folder, stem).unlink(missing_ok=True)
