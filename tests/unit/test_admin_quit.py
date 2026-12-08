"""Quit, Reboot and Shut down delete PiKaraoke's own temp folder, never the folder the setting
names: a save rewrites ``k.temp_dir`` with the raw value at once."""

import os
from unittest.mock import MagicMock, patch

from pikaraoke.lib.get_platform import get_temp_directory
from pikaraoke.lib.preference_manager import PreferenceManager
from pikaraoke.routes.admin import delayed_halt


def test_quit_keeps_the_library_when_the_temp_setting_names_it(tmp_path):
    library = tmp_path / "songs"
    library.mkdir()
    song = library / "Song---dQw4w9WgXcQ.mp4"
    song.write_bytes(b"x")
    k = MagicMock()
    k.scratch_dir = get_temp_directory(str(library))
    PreferenceManager(str(tmp_path / "config.ini"), target=k).set("temp_dir", str(library))
    assert k.temp_dir == str(library)

    with patch("pikaraoke.routes.admin.time.sleep"), patch(
        "pikaraoke.routes.admin.os._exit"
    ) as exit_:
        delayed_halt(0, k)

    assert song.exists()
    assert not os.path.exists(k.scratch_dir)
    exit_.assert_called_once_with(0)
