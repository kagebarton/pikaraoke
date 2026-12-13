"""Tests for the PreferenceManager."""

from __future__ import annotations

import configparser
import logging
import os
import tempfile
import threading

import pytest

from pikaraoke.lib.preference_manager import PreferenceManager, configured_song_folder


@pytest.fixture
def temp_config_file():
    """Create a temporary config file for testing."""
    fd, path = tempfile.mkstemp(suffix=".ini")
    os.close(fd)
    yield path
    # Cleanup
    if os.path.exists(path):
        os.remove(path)


def test_preference_manager_get_nonexistent_preference(temp_config_file):
    """Test getting a preference that doesn't exist returns default value."""
    prefs = PreferenceManager(temp_config_file)
    result = prefs.get("nonexistent", "default")
    assert result == "default"


def test_preference_manager_get_nonexistent_preference_none(temp_config_file):
    """Test getting a preference that doesn't exist with no default returns None."""
    prefs = PreferenceManager(temp_config_file)
    result = prefs.get("nonexistent")
    assert result is None


def test_preference_manager_set_and_get(temp_config_file):
    """Test setting and getting a preference."""
    prefs = PreferenceManager(temp_config_file)

    success, message = prefs.set("test_pref", "test_value")
    assert success is True
    assert "successfully" in message.lower()

    result = prefs.get("test_pref")
    assert result == "test_value"


def test_preference_manager_type_conversion_bool_true(temp_config_file):
    """Test that boolean values are correctly converted (true variants)."""
    prefs = PreferenceManager(temp_config_file)

    for val in ["true", "True", "TRUE", "yes", "Yes", "on", "On"]:
        prefs.set("bool_pref", val)
        result = prefs.get("bool_pref")
        assert result is True, f"Failed for value: {val}"


def test_preference_manager_type_conversion_bool_false(temp_config_file):
    """Test that boolean values are correctly converted (false variants)."""
    prefs = PreferenceManager(temp_config_file)

    for val in ["false", "False", "FALSE", "no", "No", "off", "Off"]:
        prefs.set("bool_pref", val)
        result = prefs.get("bool_pref")
        assert result is False, f"Failed for value: {val}"


def test_preference_manager_type_conversion_int(temp_config_file):
    """Test that integer values are correctly converted."""
    prefs = PreferenceManager(temp_config_file)

    prefs.set("int_pref", "42")
    result = prefs.get("int_pref")
    assert result == 42
    assert isinstance(result, int)

    prefs.set("negative_int", "-10")
    result = prefs.get("negative_int")
    assert result == -10
    assert isinstance(result, int)


def test_preference_manager_type_conversion_float(temp_config_file):
    """Test that float values are correctly converted."""
    prefs = PreferenceManager(temp_config_file)

    prefs.set("float_pref", "3.14")
    result = prefs.get("float_pref")
    assert result == 3.14
    assert isinstance(result, float)

    prefs.set("negative_float", "-2.5")
    result = prefs.get("negative_float")
    assert result == -2.5
    assert isinstance(result, float)


def test_preference_manager_type_conversion_string(temp_config_file):
    """Test that string values remain as strings."""
    prefs = PreferenceManager(temp_config_file)

    prefs.set("string_pref", "hello world")
    result = prefs.get("string_pref")
    assert result == "hello world"
    assert isinstance(result, str)


def test_preference_manager_clear(temp_config_file):
    """Test clearing user preferences removes their keys from [USERPREFERENCES]."""
    prefs = PreferenceManager(temp_config_file)

    # Set some preferences
    prefs.set("pref1", "value1")
    prefs.set("pref2", "value2")

    # Verify they exist
    assert prefs.get("pref1") == "value1"
    assert prefs.get("pref2") == "value2"

    # Clear preferences
    success, message = prefs.clear()
    assert success is True
    assert "successfully" in message.lower()

    # Config file should still exist (not deleted)
    assert os.path.exists(temp_config_file)

    # Critical: verify cached values are cleared and defaults are returned
    assert prefs.get("pref1", "default1") == "default1"
    assert prefs.get("pref2", "default2") == "default2"
    assert prefs.get("volume", 1.0) == 1.0  # Should return fallback, not old value


def test_preference_manager_clear_nonexistent_file():
    """Test clearing preferences when config file doesn't exist.

    This is considered successful since the desired state (no config) is achieved.
    """
    prefs = PreferenceManager("/nonexistent/config.ini")

    success, message = prefs.clear()
    assert success is True
    assert "successfully" in message.lower()


def test_preference_manager_clear_resets_to_defaults(temp_config_file):
    """Test that clear() resets preferences to DEFAULTS, not just deletes file.

    This tests the bug where cached config object retained old values after file deletion.
    """
    prefs = PreferenceManager(temp_config_file)

    # Change some preferences from their defaults
    prefs.set("volume", "0.5")  # Default is 0.85
    prefs.set("limit_user_songs_by", "5")  # Default is 0
    prefs.set("song_countdown", "10")  # Default is 8

    # Verify non-default values are stored
    assert prefs.get("volume") == 0.5
    assert prefs.get("limit_user_songs_by") == 5
    assert prefs.get("song_countdown") == 10

    # Clear preferences
    success, message = prefs.clear()
    assert success is True

    # Verify preferences reset to defaults (using get_or_default)
    assert prefs.get_or_default("volume") == 0.85
    assert prefs.get_or_default("limit_user_songs_by") == 0
    assert prefs.get_or_default("song_countdown") == 8


def test_preference_manager_multiple_preferences(temp_config_file):
    """Test managing multiple preferences."""
    prefs = PreferenceManager(temp_config_file)

    # Set multiple preferences of different types
    prefs.set("volume", "0.85")
    prefs.set("high_quality", "true")
    prefs.set("song_countdown", "5")
    prefs.set("logo_path", "/path/to/logo.png")

    # Verify all preferences are stored and converted correctly
    assert prefs.get("volume") == 0.85
    assert prefs.get("high_quality") is True
    assert prefs.get("song_countdown") == 5
    assert prefs.get("logo_path") == "/path/to/logo.png"


def test_preference_manager_overwrite_preference(temp_config_file):
    """Test overwriting an existing preference."""
    prefs = PreferenceManager(temp_config_file)

    prefs.set("test_pref", "original_value")
    assert prefs.get("test_pref") == "original_value"

    prefs.set("test_pref", "new_value")
    assert prefs.get("test_pref") == "new_value"


def test_preference_manager_persistence(temp_config_file):
    """Test that preferences persist across manager instances."""
    prefs1 = PreferenceManager(temp_config_file)
    prefs1.set("persistent_pref", "persistent_value")

    # Create a new manager instance with the same config file
    prefs2 = PreferenceManager(temp_config_file)
    result = prefs2.get("persistent_pref")

    assert result == "persistent_value"


def test_preference_manager_empty_string_value(temp_config_file):
    """Test that empty strings are handled correctly."""
    prefs = PreferenceManager(temp_config_file)

    prefs.set("empty_pref", "")
    result = prefs.get("empty_pref")
    assert result == ""
    assert isinstance(result, str)


def test_preference_manager_unicode_characters(temp_config_file):
    """Test saving and reading preferences with non-ASCII Unicode characters.

    Regression test for encoding bug where Chinese characters caused:
    'charmap' codec can't encode characters in position X-Y: character maps to <undefined>
    """
    prefs = PreferenceManager(temp_config_file)

    # Test Chinese characters (simplified and traditional)
    chinese_text = "你好世界! 繁體字測試 12345!"
    success, message = prefs.set("temp_dir", chinese_text)
    assert success is True
    assert "successfully" in message.lower()

    result = prefs.get("temp_dir")
    assert result == chinese_text

    # Test emoji and special Unicode characters
    emoji_text = "Great job! 🎤 🎵 ⭐"
    prefs.set("temp_dir", emoji_text)
    result = prefs.get("temp_dir")
    assert result == emoji_text

    # Test accented characters
    accented_text = "Très bien! Excelente! Schön!"
    prefs.set("temp_dir", accented_text)
    result = prefs.get("temp_dir")
    assert result == accented_text

    # Test persistence: create new instance and verify Unicode persists
    prefs2 = PreferenceManager(temp_config_file)
    assert prefs2.get("temp_dir") == accented_text


def test_preference_manager_defaults_exist():
    """Test that DEFAULTS dictionary contains all expected preferences."""
    expected_keys = {
        "hide_url",
        "hide_notifications",
        "high_quality",
        "song_countdown",
        "volume",
        "normalize_audio",
        "loudness_target",
        "hide_now_playing_overlay",
        "overlay_scale",
        "overlay_margin",
        "limit_user_songs_by",
        "random_min_views",
        "random_hide",
        "enable_fair_queue",
        "hide_clock",
        "auto_crop_bars",
        "subtitle_delay",
        "subtitle_scale",
        "subtitle_pos_offset",
        "audio_delay",
        "temp_dir",
        "blocked_processing_words",
        "vocal_volume",
        "admin_password",
        "genius_token",
        "audio_device",
    }

    assert set(PreferenceManager.DEFAULTS.keys()) == expected_keys


def test_preference_manager_defaults_types():
    """Test that DEFAULTS values have the correct types."""
    defaults = PreferenceManager.DEFAULTS

    # Boolean preferences
    assert isinstance(defaults["hide_url"], bool)
    assert isinstance(defaults["hide_notifications"], bool)
    assert isinstance(defaults["high_quality"], bool)
    assert isinstance(defaults["normalize_audio"], bool)
    assert isinstance(defaults["hide_now_playing_overlay"], bool)
    assert isinstance(defaults["enable_fair_queue"], bool)

    # Integer preferences
    assert isinstance(defaults["song_countdown"], int)
    assert isinstance(defaults["overlay_margin"], int)
    assert isinstance(defaults["limit_user_songs_by"], int)
    assert isinstance(defaults["random_min_views"], int)
    assert isinstance(defaults["subtitle_delay"], (int, float))
    assert isinstance(defaults["audio_delay"], (int, float))

    # Float preferences
    assert isinstance(defaults["volume"], float)
    assert isinstance(defaults["vocal_volume"], float)
    assert isinstance(defaults["overlay_scale"], float)
    assert isinstance(defaults["loudness_target"], float)

    # String preferences
    assert isinstance(defaults["temp_dir"], str)
    assert isinstance(defaults["genius_token"], str)


def test_preference_manager_get_or_default_returns_default(temp_config_file):
    """Test get_or_default returns default when preference not in config."""
    prefs = PreferenceManager(temp_config_file)

    # Should return default value from DEFAULTS dictionary
    result = prefs.get_or_default("volume")
    assert result == 0.85

    result = prefs.get_or_default("high_quality")
    assert result is False

    result = prefs.get_or_default("song_countdown")
    assert result == 8


def test_preference_manager_get_or_default_returns_config_value(temp_config_file):
    """Test get_or_default returns config value when preference is set."""
    prefs = PreferenceManager(temp_config_file)

    # Set a preference
    prefs.set("volume", "0.5")
    prefs.set("high_quality", "true")
    prefs.set("song_countdown", "10")

    # Should return config value, not default
    assert prefs.get_or_default("volume") == 0.5
    assert prefs.get_or_default("high_quality") is True
    assert prefs.get_or_default("song_countdown") == 10


def test_preference_manager_get_or_default_unknown_key(temp_config_file):
    """Test get_or_default returns None for unknown preference keys."""
    prefs = PreferenceManager(temp_config_file)

    # Unknown key should return None (not in DEFAULTS)
    result = prefs.get_or_default("unknown_key")
    assert result is None


# --- Tests for Karaoke._load_preferences() integration ---


class MinimalKaraoke:
    """Minimal mock for testing _load_preferences() in isolation."""

    def __init__(self, config_file_path: str):
        self.preferences = PreferenceManager(config_file_path, target=self)

    # Import the actual _load_preferences method to test
    from pikaraoke.karaoke import Karaoke

    _load_preferences = Karaoke._load_preferences


def test_load_preferences_sets_all_instance_attributes(temp_config_file):
    """Test that _load_preferences sets all preference attributes on the instance."""
    k = MinimalKaraoke(temp_config_file)

    # Call _load_preferences with no CLI overrides
    k._load_preferences()

    # Verify all DEFAULTS keys become instance attributes with default values
    for pref, default_value in PreferenceManager.DEFAULTS.items():
        assert hasattr(k, pref), f"Missing attribute: {pref}"
        assert getattr(k, pref) == default_value, f"Wrong value for {pref}"


def test_load_preferences_cli_overrides_config(temp_config_file):
    """Test that CLI args override config file values and persist to config."""
    k = MinimalKaraoke(temp_config_file)

    # Set a value in config file first
    k.preferences.set("volume", "0.5")
    k.preferences.set("song_countdown", "10")

    # Call _load_preferences with CLI overrides
    k._load_preferences(volume=0.9, song_countdown=5)

    # CLI values should override config values
    assert k.volume == 0.9
    assert k.song_countdown == 5

    # CLI values should be persisted to config
    assert k.preferences.get("volume") == 0.9
    assert k.preferences.get("song_countdown") == 5


def test_load_preferences_boolean_flag_handling(temp_config_file):
    """Test boolean CLI flag handling: True means flag was passed, False means not passed."""
    k = MinimalKaraoke(temp_config_file)

    # Set boolean preferences in config file
    k.preferences.set("normalize_audio", "true")
    k.preferences.set("high_quality", "true")

    # Call with normalize_audio=True (flag passed) and high_quality=False (flag not passed)
    # For booleans: True = flag was explicitly passed, False = flag was not passed
    k._load_preferences(normalize_audio=True, high_quality=False)

    # normalize_audio=True means flag was passed, so use CLI value (True)
    assert k.normalize_audio is True

    # high_quality=False means flag was NOT passed, so use config value (True)
    assert k.high_quality is True


def test_set_preserves_existing_preferences_across_instances(temp_config_file):
    """Regression test: set() should preserve existing preferences when called from new instance.

    Bug scenario (issue #XXX): Running `pikaraoke --hide-url` would wipe all other
    preferences from config.ini. This happened because hide_url is first in DEFAULTS,
    and set() didn't read the config file before writing.

    Steps to reproduce:
    1. Create config with multiple preferences
    2. Create NEW PreferenceManager instance (simulating app restart)
    3. Call set() on one preference
    4. Verify other preferences are preserved
    """
    # Setup: Create initial config with multiple preferences
    prefs1 = PreferenceManager(temp_config_file)
    prefs1.set("volume", "0.5")
    prefs1.set("song_countdown", "10")
    prefs1.set("high_quality", "true")

    # Verify initial state
    assert prefs1.get("volume") == 0.5
    assert prefs1.get("song_countdown") == 10
    assert prefs1.get("high_quality") is True

    # Simulate app restart: create new PreferenceManager instance
    prefs2 = PreferenceManager(temp_config_file)

    # Set a single preference (this would previously wipe others)
    prefs2.set("hide_url", "true")

    # Verify the new preference was set
    assert prefs2.get("hide_url") is True

    # CRITICAL: Verify other preferences are preserved (not wiped)
    assert prefs2.get("volume") == 0.5, "volume should be preserved"
    assert prefs2.get("song_countdown") == 10, "song_countdown should be preserved"
    assert prefs2.get("high_quality") is True, "high_quality should be preserved"

    # Verify persistence: create third instance and check again
    prefs3 = PreferenceManager(temp_config_file)
    assert prefs3.get("hide_url") is True
    assert prefs3.get("volume") == 0.5
    assert prefs3.get("song_countdown") == 10
    assert prefs3.get("high_quality") is True


def test_a_read_from_another_thread_during_set_cannot_revert_it(temp_config_file, monkeypatch):
    """The TV overlay thread reads preferences while a Flask thread saves one.

    Both share one parser that every call replaces with what config.ini holds. A read that lands
    after set() changed the parser but before it wrote the file would see the old value or a half
    written file. The read is forced into exactly that gap.
    """
    prefs = PreferenceManager(temp_config_file)
    prefs.set("overlay_scale", "1.0")

    parser_set = configparser.ConfigParser.set
    readers: list[threading.Thread] = []
    reader_values: list = []

    def set_then_read_elsewhere(*args, **kwargs):
        parser_set(*args, **kwargs)
        reader = threading.Thread(
            target=lambda: reader_values.append(prefs.get_or_default("overlay_scale"))
        )
        readers.append(reader)
        reader.start()
        reader.join(timeout=0.2)  # with the lock, the reader waits for set() to finish

    monkeypatch.setattr(configparser.ConfigParser, "set", set_then_read_elsewhere)
    ok, _ = prefs.set("overlay_scale", "1.5")
    monkeypatch.undo()

    readers[0].join(timeout=2)
    assert ok
    assert PreferenceManager(temp_config_file).get("overlay_scale") == 1.5
    assert reader_values == [1.5]


# --- Tests for target object synchronization ---


class MockTarget:
    """Mock target object for testing attribute synchronization."""

    pass


def test_set_syncs_target_object(temp_config_file):
    """Test that set() automatically syncs the target object attribute."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)

    # Set a preference that is not in the per-song-override skip list
    success, message = prefs.set("song_countdown", "5")
    assert success is True

    # Verify target object was synced with typed value
    assert hasattr(target, "song_countdown")
    assert target.song_countdown == 5
    assert isinstance(target.song_countdown, int)


def test_set_without_target_does_not_fail(temp_config_file):
    """Test that set() works normally when no target is registered."""
    prefs = PreferenceManager(temp_config_file)  # No target

    success, message = prefs.set("volume", "0.7")
    assert success is True

    # Preference is still persisted to config
    assert prefs.get("volume") == 0.7


def test_apply_all_hydrates_target(temp_config_file):
    """Test that apply_all() sets all preferences as attributes on target."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)

    # Set some preferences in config
    prefs.set("volume", "0.5")
    prefs.set("song_countdown", "10")
    prefs.set("high_quality", "true")

    # Create new target and apply all preferences
    new_target = MockTarget()
    prefs._target = new_target
    prefs.apply_all()

    # Verify all DEFAULTS are hydrated on target
    for pref, default in PreferenceManager.DEFAULTS.items():
        assert hasattr(new_target, pref), f"Missing attribute: {pref}"

    # Verify config values override defaults
    assert new_target.volume == 0.5
    assert new_target.song_countdown == 10
    assert new_target.high_quality is True

    # Verify other preferences use defaults
    assert new_target.hide_url is False


def test_apply_all_cli_overrides_take_priority(temp_config_file):
    """Test that CLI arguments override config file values in apply_all()."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)

    # Set values in config file
    prefs.set("volume", "0.5")
    prefs.set("song_countdown", "10")

    # Create new target and apply with CLI overrides
    new_target = MockTarget()
    prefs._target = new_target
    prefs.apply_all(volume=0.9, song_countdown=5)

    # CLI values should override config values
    assert new_target.volume == 0.9
    assert new_target.song_countdown == 5

    # CLI values should be persisted to config
    assert prefs.get("volume") == 0.9
    assert prefs.get("song_countdown") == 5


def test_apply_all_boolean_cli_handling(temp_config_file):
    """Test boolean CLI flag handling in apply_all()."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)

    # Set boolean preferences in config
    prefs.set("normalize_audio", "true")
    prefs.set("high_quality", "true")

    # Create new target
    new_target = MockTarget()
    prefs._target = new_target

    # Call with normalize_audio=True (flag passed) and high_quality=False (flag not passed)
    prefs.apply_all(normalize_audio=True, high_quality=False)

    # normalize_audio=True means flag was passed, so use CLI value (True)
    assert new_target.normalize_audio is True

    # high_quality=False means flag was NOT passed, so use config value (True)
    assert new_target.high_quality is True


def test_apply_all_without_target_does_not_fail(temp_config_file):
    """Test that apply_all() works gracefully when no target is registered."""
    prefs = PreferenceManager(temp_config_file)  # No target

    # Should not raise an error (just returns early)
    prefs.apply_all(volume=0.9)

    # Since there's no target, apply_all() returns early and does nothing
    # The config is not updated because there's no target to hydrate
    assert prefs.get("volume") is None


def test_reset_all_restores_defaults(temp_config_file):
    """Test that reset_all() clears config and resets target to defaults."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)

    # Set some custom preferences
    prefs.set("volume", "0.5")
    prefs.set("song_countdown", "10")
    prefs.set("high_quality", "true")

    # Apply to target
    prefs.apply_all()
    assert target.volume == 0.5
    assert target.song_countdown == 10
    assert target.high_quality is True

    # Reset all
    success, message = prefs.reset_all()
    assert success is True
    assert "successfully" in message.lower()

    # Config file should still exist (keys removed, not file deleted)
    assert os.path.exists(temp_config_file)

    # Verify target attributes are reset to defaults
    assert target.song_countdown == 8  # Default
    assert target.high_quality is False  # Default


def test_reset_all_leaves_live_values(temp_config_file):
    """reset_all() resets the saved defaults but not the current song's live values."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)
    prefs.set("volume", "0.5")
    prefs.set("subtitle_delay", "1.5")
    prefs.set("vocal_volume", "0.2")
    prefs.apply_all()
    target.volume = 0.3  # the admin turned it down mid-song

    success, _ = prefs.reset_all()

    assert success is True
    assert target.volume == 0.3
    assert target.subtitle_delay == 1.5
    assert target.vocal_volume == 0.2
    assert prefs.get_or_default("volume") == 0.85
    assert prefs.get_or_default("subtitle_delay") == 0
    assert prefs.get_or_default("vocal_volume") == 0.4


def test_reset_all_without_target(temp_config_file):
    """Test that reset_all() works when no target is registered."""
    prefs = PreferenceManager(temp_config_file)  # No target

    # Set some preferences
    prefs.set("volume", "0.5")

    # Reset all
    success, message = prefs.reset_all()
    assert success is True

    # Config file should still exist (keys removed, not file deleted)
    assert os.path.exists(temp_config_file)

    # Preferences should return defaults
    assert prefs.get_or_default("volume") == 0.85


# --- Tests for multi-section support ---


def test_get_and_set_custom_section(temp_config_file):
    """Test get/set with a non-default section name."""
    prefs = PreferenceManager(temp_config_file)

    # Set a value in a custom section
    success, _ = prefs.set("my_key", "my_value", section="CUSTOM")
    assert success is True

    # Retrieve from the custom section
    assert prefs.get("my_key", section="CUSTOM") == "my_value"

    # Default section should not have this key
    assert prefs.get("my_key") is None


def test_clear_preserves_other_sections(temp_config_file):
    """Test that clear() removes USERPREFERENCES but preserves other sections."""
    prefs = PreferenceManager(temp_config_file)

    # Set values in both USERPREFERENCES and a custom section
    prefs.set("volume", "0.5")
    prefs.set("api_key", "secret123", section="API_KEYS")

    # Verify both exist
    assert prefs.get("volume") == 0.5
    assert prefs.get("api_key", section="API_KEYS") == "secret123"

    # Clear (should only remove USERPREFERENCES)
    success, _ = prefs.clear()
    assert success is True

    # USERPREFERENCES values should be gone
    assert prefs.get("volume", "default") == "default"

    # Custom section should be preserved
    assert prefs.get("api_key", section="API_KEYS") == "secret123"


def test_reset_all_preserves_other_sections(temp_config_file):
    """Test that reset_all() only clears USERPREFERENCES, not other sections."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)

    # Set values in USERPREFERENCES and a custom section
    prefs.set("song_countdown", "10")
    prefs.set("db_path", "/data/db.sqlite", section="ADMIN")
    prefs.apply_all()

    # Reset all user preferences
    success, _ = prefs.reset_all()
    assert success is True

    # Target should have defaults
    assert target.song_countdown == 8

    # Admin section should survive the reset
    assert prefs.get("db_path", section="ADMIN") == "/data/db.sqlite"


def test_reset_all_keeps_hidden_settings(temp_config_file):
    """reset_all() removes the page's preferences but not the admin password or song folder."""
    target = MockTarget()
    prefs = PreferenceManager(temp_config_file, target=target)
    prefs.set("volume", "0.5")
    prefs.set("high_quality", "true")
    prefs.set("admin_password", "hunter2")
    prefs.set("download_path", "/music/library")
    prefs.apply_all()
    assert target.admin_password == "hunter2"

    success, _ = prefs.reset_all()

    assert success is True
    assert prefs.get("admin_password", "") == "hunter2"
    assert prefs.get("download_path", "") == "/music/library"
    assert prefs.get("volume", "gone") == "gone"
    assert prefs.get("high_quality", "gone") == "gone"
    assert target.high_quality is False
    assert target.admin_password == "hunter2"


# --- Tests for scaffolding hidden (config-only) settings ---


def test_scaffold_seeds_blank_keys_for_hidden_settings(temp_config_file):
    """scaffold_hidden_settings writes blank placeholders that read as unset."""
    prefs = PreferenceManager(temp_config_file)

    prefs.scaffold_hidden_settings()

    for key in PreferenceManager.HIDDEN_SETTINGS:
        # Placeholder exists in the file (sentinel default proves it's present)
        # and reads back as the unset default (blank means "use default").
        assert prefs.get(key, "MISSING") == "", f"{key} not seeded"


def test_scaffold_does_not_overwrite_existing_values(temp_config_file):
    """scaffold_hidden_settings must never clobber a user-set value."""
    prefs = PreferenceManager(temp_config_file)
    prefs.set("admin_password", "hunter2")
    prefs.set("download_path", "/music/library")

    prefs.scaffold_hidden_settings()

    assert prefs.get("admin_password", "") == "hunter2"
    assert prefs.get("download_path", "") == "/music/library"


def test_scaffold_preserves_other_preferences(temp_config_file):
    """Seeding hidden settings leaves unrelated preferences intact."""
    prefs = PreferenceManager(temp_config_file)
    prefs.set("volume", "0.5")

    prefs.scaffold_hidden_settings()

    assert prefs.get("volume") == 0.5


def test_migrate_splash_delay_carries_the_saved_wait_to_song_countdown(temp_config_file):
    """A saved wait stays the wait, including a 2, which is not the new default."""
    prefs = PreferenceManager(temp_config_file)
    prefs.set("splash_delay", "2")

    prefs.migrate_splash_delay()

    assert prefs.get("song_countdown") == 2
    assert prefs.get("splash_delay", "MISSING") == "MISSING"
    assert "splash_delay" not in open(temp_config_file, encoding="utf-8").read()


def test_migrate_splash_delay_keeps_a_song_countdown_that_is_already_saved(temp_config_file):
    prefs = PreferenceManager(temp_config_file)
    prefs.set("splash_delay", "2")
    prefs.set("song_countdown", "12")

    prefs.migrate_splash_delay()

    assert prefs.get("song_countdown") == 12
    assert prefs.get("splash_delay", "MISSING") == "MISSING"


def test_migrate_splash_delay_without_a_saved_wait_leaves_the_default(temp_config_file):
    prefs = PreferenceManager(temp_config_file)
    prefs.set("volume", "0.5")

    prefs.migrate_splash_delay()

    assert prefs.get_or_default("song_countdown") == 8
    assert prefs.get("volume") == 0.5


def test_migrate_splash_delay_is_a_no_op_the_second_time(temp_config_file):
    prefs = PreferenceManager(temp_config_file)
    prefs.set("splash_delay", "5")
    prefs.migrate_splash_delay()
    prefs.set("song_countdown", "9")

    prefs.migrate_splash_delay()

    assert prefs.get("song_countdown") == 9


@pytest.mark.parametrize(
    "saved, expected",
    [(5, 5), (-3, 0), (500, 99), ("", 8), ("soon", 8), (True, 8)],
)
def test_get_number_holds_a_saved_value_to_its_range(temp_config_file, saved, expected):
    """A value outside the range is clamped; one that is no number reads as the default."""
    prefs = PreferenceManager(temp_config_file)
    prefs.set("song_countdown", saved)

    assert prefs.get_number("song_countdown", 0, 99) == expected


_BROKEN_FILES = {
    "duplicate option": b"[USERPREFERENCES]\nsong_countdown = 3\nsong_countdown = 4\n",
    "no section header": b"song_countdown = 3\n",
    "not utf-8": b"[USERPREFERENCES]\nsong_countdown = \xff\n",
}


class TestBrokenFile:
    """A hand edit that leaves config.ini unreadable while the app runs."""

    @pytest.fixture(params=_BROKEN_FILES.values(), ids=_BROKEN_FILES.keys())
    def broken(self, request, tmp_path):
        """(prefs that read a good file, its path, the broken bytes now in it)."""
        config = tmp_path / "config.ini"
        target = MockTarget()
        prefs = PreferenceManager(str(config), target=target)
        prefs.set("song_countdown", 5)
        config.write_bytes(request.param)
        return prefs, config, request.param

    def test_the_last_good_settings_stay_and_it_is_logged_once(self, broken, caplog):
        prefs, _, _ = broken
        with caplog.at_level(logging.ERROR):
            assert [prefs.get_or_default("song_countdown") for _ in range(3)] == [5, 5, 5]
        assert len(caplog.records) == 1

    def test_no_save_writes_over_it(self, broken):
        prefs, config, content = broken

        assert prefs.set("song_countdown", 9)[0] is False
        assert prefs.clear()[0] is False
        assert prefs.reset_all()[0] is False
        prefs.scaffold_hidden_settings()
        prefs.migrate_splash_delay()

        assert config.read_bytes() == content
        assert prefs._target.song_countdown == 5

    def test_a_repaired_file_is_read_again_and_a_new_break_logged(self, broken, caplog):
        prefs, config, content = broken
        with caplog.at_level(logging.ERROR):
            prefs.get_or_default("song_countdown")
            config.write_text("[USERPREFERENCES]\nsong_countdown = 6\n", encoding="utf-8")
            assert prefs.get_or_default("song_countdown") == 6
            config.write_bytes(content)
            assert prefs.get_or_default("song_countdown") == 6
        assert len(caplog.records) == 2

    @pytest.mark.parametrize("content", _BROKEN_FILES.values(), ids=_BROKEN_FILES.keys())
    def test_a_file_broken_at_the_first_read_raises(self, content, tmp_path):
        config = tmp_path / "config.ini"
        config.write_bytes(content)

        with pytest.raises((configparser.Error, UnicodeDecodeError)):
            PreferenceManager(str(config)).scaffold_hidden_settings()
        assert config.read_bytes() == content


class TestConfiguredSongFolder:
    def test_the_configured_download_path_wins(self, tmp_path):
        config = tmp_path / "config.ini"
        config.write_text(
            f"[USERPREFERENCES]\ndownload_path = {tmp_path}/songs\n", encoding="utf-8"
        )

        assert configured_song_folder(str(config)) == f"{tmp_path}/songs"

    def test_a_blank_or_missing_path_falls_back_to_the_platform_default(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(
            "pikaraoke.lib.preference_manager.get_default_dl_dir",
            lambda platform: "~/default-songs",
        )
        blank = tmp_path / "config.ini"
        blank.write_text("[USERPREFERENCES]\ndownload_path =\n", encoding="utf-8")
        expected = os.path.expanduser("~/default-songs")

        assert configured_song_folder(str(blank)) == expected
        assert configured_song_folder(str(tmp_path / "absent.ini")) == expected
