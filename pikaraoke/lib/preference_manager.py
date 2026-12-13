"""User preferences management with config file persistence."""

from __future__ import annotations

import configparser
import logging
import os
import shutil
import threading
from typing import Any

from flask_babel import _

from pikaraoke.lib.get_platform import (
    get_data_directory,
    get_default_dl_dir,
    get_platform,
)


class PreferenceManager:
    """Single source of truth for user-configurable settings.

    Stores settings in config.ini under [USERPREFERENCES] section.
    Handles persistence, type conversion, and legacy config migration.
    """

    # Default values for all user preferences (single source of truth)
    DEFAULTS = {
        "hide_url": False,
        "hide_notifications": False,
        "high_quality": False,
        "song_countdown": 8,
        "volume": 0.85,
        "normalize_audio": False,
        "loudness_target": -24.0,
        "hide_now_playing_overlay": False,
        "overlay_scale": 1.0,
        "overlay_margin": 16,
        "limit_user_songs_by": 0,
        "random_min_views": 100_000_000,
        "random_hide": "show",
        "enable_fair_queue": False,
        "subtitle_delay": 0,
        "subtitle_scale": 1.0,
        "subtitle_pos_offset": 0,
        "audio_delay": 0.0,
        "hide_clock": False,
        "auto_crop_bars": False,
        "temp_dir": "",
        "blocked_processing_words": "",
        "vocal_volume": 0.4,
        "admin_password": "",
        "genius_token": "",
        "audio_device": "auto",
    }

    # User-preference keys with no Web UI field. Seeded as blank entries on
    # first run so they're discoverable by opening config.ini. A blank value
    # reads back as the unset default, so seeding never changes behavior. Only
    # keys whose empty string is a valid "use default" sentinel belong here.
    HIDDEN_SETTINGS = ("download_path", "admin_password")

    # Defaults the Karaoke instance reads at each song start; its attribute is the current song's
    # live value (the now-playing sliders), so saving or resetting a default must not touch it.
    LIVE_OVERRIDES = ("subtitle_delay", "volume", "vocal_volume")

    def __init__(self, config_file_path: str = "config.ini", target: object | None = None) -> None:
        """Initialize with config path and optional target object to sync.

        Args:
            config_file_path: Path to config.ini (relative paths go in data directory)
            target: Optional object to sync attributes on when preferences change
        """
        self._config_obj = configparser.ConfigParser()
        # Every method re-reads config.ini into the one shared parser, and the TV overlay thread
        # reads several times a second, so a read landing inside a set() would put the old value
        # back before set() writes it.
        self._lock = threading.Lock()
        self._loaded = False  # config.ini has parsed at least once
        self._broken = False  # it does not now, and that has been logged
        self._target = target  # Object to sync attributes on

        # Migrate config.ini from old default to new data directory
        if config_file_path == "config.ini":
            self._migrate_legacy_config()

        # Set the config file path
        if not os.path.isabs(config_file_path):
            self.config_file_path = os.path.join(get_data_directory(), config_file_path)
        else:
            self.config_file_path = config_file_path

        logging.debug(f"Using config file: {self.config_file_path}")

    def _migrate_legacy_config(self) -> None:
        """Migrate config.ini from cwd to data directory for backward compatibility."""
        legacy_config = "config.ini"  # Represents ./config.ini
        new_config_dir = get_data_directory()
        new_config_path = os.path.join(new_config_dir, "config.ini")

        # Move only if legacy exists and new one does not (don't overwrite)
        if os.path.exists(legacy_config) and not os.path.exists(new_config_path):
            logging.info(f"Migrating legacy config.ini from {os.getcwd()} to {new_config_dir}")
            try:
                shutil.move(legacy_config, new_config_path)
            except OSError as e:
                logging.error(f"Failed to migrate config file: {e}")

    def _read(self) -> bool:
        """Re-read config.ini into the parser; the caller holds the lock.

        False if an edit broke the file: the last good settings stay in use, and the caller must
        not write over it. A file already broken at the first read raises, since running on the
        defaults would drop the admin password and the song folder.
        """
        # A fresh parser each time: a failed read leaves the one it read into half filled
        parser = configparser.ConfigParser()
        try:
            found = parser.read(self.config_file_path, encoding="utf-8")
        except (configparser.Error, UnicodeDecodeError) as e:
            if not self._loaded:
                raise
            if not self._broken:
                logging.error(
                    f"Cannot read {self.config_file_path}, keeping the last good settings "
                    f"until it is fixed: {e}"
                )
                self._broken = True
            return False
        if found:  # a missing file leaves the settings as they are
            self._config_obj = parser
        self._loaded = True
        self._broken = False
        return True

    def get(
        self,
        preference: str,
        default_value: Any = None,
        section: str = "USERPREFERENCES",
    ) -> Any:
        """Get a preference value, auto-converting to bool/int/float."""
        with self._lock:
            self._read()

            if not self._config_obj.has_section(section):
                return default_value

            try:
                pref = self._config_obj.get(section, preference)
                if isinstance(default_value, str):
                    return pref
                return self._convert_value(pref)
            except (configparser.NoOptionError, ValueError):
                return default_value

    def get_or_default(self, preference: str) -> Any:
        """Get a preference value, falling back to DEFAULTS if not set."""
        return self.get(preference, self.DEFAULTS.get(preference))

    def get_number(self, preference: str, low: float, high: float) -> float:
        """A numeric preference held to ``low``-``high``; its default if the saved value is no number.

        A cleared number box on the settings page saves an empty string, which would otherwise
        raise wherever the value is used.
        """
        value = self.get_or_default(preference)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            value = self.DEFAULTS[preference]
        return min(high, max(low, value))

    def set(self, preference: str, val: Any, section: str = "USERPREFERENCES") -> tuple[bool, str]:
        """Update a preference, persist to config, and sync target object.

        Returns (success, message) tuple.
        """
        logging.debug(f"Changing preference [{section}] << {preference} >> to {val}")
        try:
            with self._lock:
                # Read existing config to preserve other preferences
                if not self._read():
                    return (False, _("Something went wrong! Your preferences were not changed"))

                if section not in self._config_obj:
                    self._config_obj.add_section(section)

                prefs = self._config_obj[section]
                prefs[preference] = str(val)

                with open(self.config_file_path, "w", encoding="utf-8") as conf:
                    self._config_obj.write(conf)

            # Auto-sync target object if registered
            if self._target is not None:
                if preference in self.LIVE_OVERRIDES:
                    return (True, _("Your preferences were changed successfully"))
                default = self.DEFAULTS.get(preference)
                typed_val = str(val) if isinstance(default, str) else self._convert_value(val)
                setattr(self._target, preference, typed_val)

            return (True, _("Your preferences were changed successfully"))
        except (OSError, configparser.Error) as e:
            logging.debug(f"Failed to change user preference << {preference} >>: {e}")
            return (False, _("Something went wrong! Your preferences were not changed"))

    def clear(self) -> tuple[bool, str]:
        """Remove every [USERPREFERENCES] key except HIDDEN_SETTINGS, keeping other sections.

        The hidden settings (admin password, song folder) have no field on the settings page, so
        the page's "reset" must not erase them: that would make every guest an admin after the
        next restart and send the library back to the default folder.
        """
        try:
            with self._lock:
                if not self._read():
                    return (False, _("Something went wrong! Your preferences were not cleared"))

                if self._config_obj.has_section("USERPREFERENCES"):
                    prefs = self._config_obj["USERPREFERENCES"]
                    for key in list(prefs):
                        if key not in self.HIDDEN_SETTINGS:
                            del prefs[key]

                    with open(self.config_file_path, "w", encoding="utf-8") as conf:
                        self._config_obj.write(conf)

                    logging.info(f"Cleared [USERPREFERENCES] from {self.config_file_path}")
                else:
                    logging.info("No [USERPREFERENCES] section found to clear.")

            return (True, _("Your preferences were cleared successfully"))
        except (OSError, configparser.Error) as e:
            logging.error(f"Failed to clear preferences: {e}")
            return (False, _("Something went wrong! Your preferences were not cleared"))

    def _convert_value(self, val: Any) -> Any:
        """Convert a string to bool/int/float if applicable, otherwise return as-is."""
        if not isinstance(val, str):
            return val

        val_lower = val.lower()
        if val_lower in ("true", "yes", "on"):
            return True
        if val_lower in ("false", "no", "off"):
            return False

        # Try numeric conversion: integer first, then float
        stripped = val.lstrip("-")
        if stripped.isdigit():
            return int(val)
        if stripped.replace(".", "", 1).isdigit():
            return float(val)

        return val

    def scaffold_hidden_settings(self) -> None:
        """Write blank placeholders for HIDDEN_SETTINGS that aren't set yet.

        These keys have no Web UI field; seeding them lets users discover them
        by opening config.ini. Existing values are never overwritten, and a
        blank placeholder reads back as the unset default.
        """
        with self._lock:
            if not self._read():
                return

            if "USERPREFERENCES" not in self._config_obj:
                self._config_obj.add_section("USERPREFERENCES")

            prefs = self._config_obj["USERPREFERENCES"]
            missing = [key for key in self.HIDDEN_SETTINGS if key not in prefs]
            if not missing:
                return

            for key in missing:
                prefs[key] = ""

            try:
                with open(self.config_file_path, "w", encoding="utf-8") as conf:
                    self._config_obj.write(conf)
            except OSError as e:
                logging.error(f"Failed to seed hidden settings in config: {e}")

    def migrate_splash_delay(self) -> None:
        """Carry a saved ``splash_delay`` over to ``song_countdown`` and remove the old key.

        The countdown on the TV replaced the wait between songs, so the saved wait stays the
        wait. A ``song_countdown`` that is already saved wins.
        """
        with self._lock:
            if not self._read():
                return
            if not self._config_obj.has_option("USERPREFERENCES", "splash_delay"):
                return

            prefs = self._config_obj["USERPREFERENCES"]
            if "song_countdown" not in prefs:
                prefs["song_countdown"] = prefs["splash_delay"]
            del prefs["splash_delay"]

            try:
                with open(self.config_file_path, "w", encoding="utf-8") as conf:
                    self._config_obj.write(conf)
            except OSError as e:
                logging.error(f"Failed to migrate splash_delay to song_countdown: {e}")

    def apply_all(self, **cli_overrides: Any) -> None:
        """Hydrate target object with all preferences from config/defaults.

        Priority: CLI argument (if provided) > config file > DEFAULTS

        CLI arguments that are explicitly provided are persisted to config
        so the Web UI reflects the startup flags.

        Args:
            **cli_overrides: CLI arguments that should override config values
        """
        if self._target is None:
            return

        for pref, default in self.DEFAULTS.items():
            cli_value = cli_overrides.get(pref)

            # CLI is "provided" if: boolean flag is True, or non-boolean has a value
            # (Boolean flags use store_true, so False means "not passed")
            cli_provided = cli_value is True if isinstance(default, bool) else cli_value is not None

            if cli_provided:
                setattr(self._target, pref, cli_value)
                self.set(pref, cli_value)  # Persist CLI arg to config
            else:
                setattr(self._target, pref, self.get(pref, default))

    def reset_all(self) -> tuple[bool, str]:
        """Clear the settings page's preferences and reset the target to their defaults.

        HIDDEN_SETTINGS stay as they are, in the file and on the target (see ``clear``), and
        LIVE_OVERRIDES stay as they are on the target: the next song starts at the default.

        Returns (success, message) tuple.
        """
        success, message = self.clear()
        if success and self._target is not None:
            for pref, default in self.DEFAULTS.items():
                if pref not in self.HIDDEN_SETTINGS and pref not in self.LIVE_OVERRIDES:
                    setattr(self._target, pref, default)
        return success, message


def configured_song_folder(config_file_path: str = "config.ini") -> str:
    """The song folder the app plays from: config.ini's ``download_path``, else the platform default.

    For scripts, whose ``--folder`` default must be the library the app runs on.
    """
    configured = PreferenceManager(config_file_path).get("download_path", "")
    return os.path.expanduser(configured or get_default_dl_dir(get_platform()))
