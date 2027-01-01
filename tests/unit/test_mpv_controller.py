"""Unit tests for MpvController playback control, observers, and filters.

Complements test_mpv_controller_audio_device.py with the coverage C11 calls
for: callback registration, the song-end (idle) hook, the pause toggle,
property/playback setters, and the lavfi-complex filter builder. All libmpv
interaction is mocked; MpvController.__init__ does no I/O.
"""

import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import mpv
import pytest

from pikaraoke.lib.mpv_controller import (
    _RB_PRESERVED,
    _RB_SHIFTED,
    KARAOKE_SWEEP_LEAD_S,
    MpvController,
    _tv_screen_index,
)
from pikaraoke.lib.tv.fonts import FONTS_DIR


@pytest.fixture
def controller():
    c = MpvController()
    c._player = MagicMock()
    return c


# ── Callback registration ────────────────────────────────────────────────────


def test_set_callbacks_stores_the_song_end_hook():
    c = MpvController()
    end = MagicMock()
    c.set_callbacks(end)
    assert c._on_song_end is end


# ── Song-end hook (idle-active observer) ──────────────────────────────────────


def test_idle_active_fires_song_end_once_on_transition(controller):
    end = MagicMock()
    controller.set_callbacks(end)
    controller.is_idle = False

    controller._on_idle_active("idle-active", True)
    assert controller.is_idle is True
    end.assert_called_once()

    # Re-entry guard: already idle, must not fire again.
    controller._on_idle_active("idle-active", True)
    end.assert_called_once()


def test_idle_active_ignores_non_idle_value(controller):
    end = MagicMock()
    controller.set_callbacks(end)
    controller.is_idle = False
    controller._on_idle_active("idle-active", False)
    assert controller.is_idle is False
    end.assert_not_called()


# ── Pause ─────────────────────────────────────────────────────────────────────


def test_set_paused_sets_the_pause_property_and_reports_the_change(controller):
    controller._player.pause = False

    assert controller.set_paused(True) is True

    assert controller._player.pause is True
    assert controller.is_paused is True


def test_set_paused_to_the_state_it_is_in_changes_nothing(controller):
    """Regression: a phone's retried pause toggled the song back to playing."""
    controller._player.pause = True
    controller.is_paused = True

    assert controller.set_paused(True) is False

    assert controller._player.pause is True


def test_set_paused_noop_when_player_not_running():
    c = MpvController()  # _player is None
    assert c.set_paused(True) is None  # _safe short-circuits, no crash


# ── Property / playback setters ───────────────────────────────────────────────


def test_seek_issues_absolute_seek(controller):
    controller.seek(42.5)
    controller._player.command.assert_called_once_with("seek", 42.5, "absolute")


def test_restart_seeks_zero_and_unpauses(controller):
    controller.is_paused = True
    controller.restart()
    controller._player.command.assert_called_once_with("seek", 0, "absolute")
    assert controller._player.pause is False
    assert controller.is_paused is False


def test_set_subtitle_delay_sets_property_and_state(controller):
    controller._current_sub_mode = "srt"
    controller.set_subtitle_delay(0.4)
    assert controller._subtitle_delay == 0.4
    assert controller._player.sub_delay == 0.4


@pytest.fixture
def subtitled(controller, tmp_path):
    """A controller holding both subtitle files, with a user delay set."""
    paths = {"ass": tmp_path / "song.ass", "srt": tmp_path / "song.srt"}
    for path in paths.values():
        path.touch()
    controller._available_subs = {kind: str(path) for kind, path in paths.items()}
    controller._subtitle_delay = 0.4
    return controller


@pytest.mark.parametrize(
    "mode, delay", [("karaoke", -KARAOKE_SWEEP_LEAD_S), ("srt", 0.4), ("off", 0.0)]
)
def test_sub_delay_per_subtitle_mode(subtitled, mode, delay):
    subtitled.set_sub_mode(mode)
    assert subtitled._player.sub_delay == delay


def test_karaoke_without_a_file_has_no_delay(controller):
    controller.set_sub_mode("karaoke")
    assert controller._player.sub_delay == 0.0


def test_set_subtitle_delay_in_karaoke_keeps_the_sweep_lead(subtitled):
    subtitled.set_sub_mode("karaoke")
    subtitled.set_subtitle_delay(1.5)
    assert subtitled._player.sub_delay == -KARAOKE_SWEEP_LEAD_S

    subtitled.set_sub_mode("srt")
    assert subtitled._player.sub_delay == 1.5


def test_set_subtitle_style_scale_and_position(controller):
    controller._current_sub_mode = "srt"
    controller.set_subtitle_style(1.5, 20)
    assert controller._subtitle_scale == 1.5
    assert controller._subtitle_pos_offset == 20
    assert controller._player.sub_scale == 1.5
    # positive offset raises subtitles -> lower sub-pos (100 - 20)
    assert controller._player.sub_pos == 80
    assert controller._player.sub_ass_override == "no"


def test_set_subtitle_style_overrides_ass_for_karaoke(controller):
    controller._current_sub_mode = "karaoke"
    controller.set_subtitle_style(1.0, 0)
    # karaoke .ass needs override raised so size/position reach the script
    assert controller._player.sub_ass_override == "scale"
    assert controller._player.sub_pos == 100


def test_set_subtitle_style_clamps_position_to_mpv_range(controller):
    controller._current_sub_mode = "srt"
    controller.set_subtitle_style(1.0, -80)  # would push sub-pos to 180
    assert controller._player.sub_pos == 150


@pytest.fixture
def started(monkeypatch):
    """A controller whose start() ran against a mocked libmpv; quit() runs afterwards."""
    player_cls = MagicMock()
    player_cls.return_value.mpv_version_tuple = (0, 42, 0)
    monkeypatch.setattr(mpv, "MPV", player_cls)
    c = MpvController()
    monkeypatch.setattr(c, "load_placeholder", lambda: None)
    monkeypatch.setattr(c, "_detect_audio_backend", lambda: "wpctl")
    c.start()
    yield c, player_cls
    c.quit()


def test_start_loads_bundled_lato_and_restyles_karaoke_lyrics(started):
    _, player_cls = started
    options = player_cls.call_args.kwargs
    assert options["osd_fonts_dir"] == str(FONTS_DIR)
    assert options["sub_fonts_dir"] == str(FONTS_DIR)
    assert (
        options["sub_ass_style_overrides"]
        == "Karaoke.Fontname=Lato,Karaoke.Fontsize=66,Karaoke.Bold=-1"
    )


@pytest.mark.parametrize(("version", "supported"), [((0, 42, 0), True), ((0, 37, 1), False)])
def test_start_notes_whether_this_libmpv_can_crop(monkeypatch, version, supported):
    player_cls = MagicMock()
    player_cls.return_value.mpv_version_tuple = version
    monkeypatch.setattr(mpv, "MPV", player_cls)
    c = MpvController()
    monkeypatch.setattr(c, "load_placeholder", lambda: None)
    monkeypatch.setattr(c, "_detect_audio_backend", lambda: "wpctl")
    c.start()
    try:
        assert c._video_crop_supported is supported
    finally:
        c.quit()


# ── Overlay thread ────────────────────────────────────────────────────────────


def test_start_runs_the_overlay_thread_and_quit_stops_it(started):
    c, _ = started
    thread = c._overlay_manager._thread
    assert thread is not None and thread.is_alive()
    c.quit()
    assert not thread.is_alive()


def test_quit_stops_the_overlay_thread_before_closing_the_player(controller):
    order = []
    controller._overlay_manager.stop = lambda: order.append("overlay stopped") or True
    controller._player.quit.side_effect = lambda *_: order.append("player quit")
    controller.quit()
    assert order == ["overlay stopped", "player quit"]


def test_quit_leaves_the_handle_alone_while_the_overlay_thread_is_stuck(controller):
    player = controller._player
    controller._overlay_manager.stop = lambda: False
    controller.quit()
    player.quit.assert_called_once()
    player.terminate.assert_not_called()
    assert controller._player is None


def test_tick_overlays_wakes_the_overlay_thread(controller):
    controller._overlay_manager.wake = MagicMock()
    controller.tick_overlays()
    controller._overlay_manager.wake.assert_called_once_with()


def test_position_updates_do_not_render(controller):
    controller._overlay_manager.wake = MagicMock()
    controller._on_time_pos("time-pos", 12.5)
    assert controller.position == 12.5
    controller._overlay_manager.wake.assert_not_called()


def test_a_resize_resends_the_overlay_once_per_size(controller):
    controller._overlay_manager.invalidate = MagicMock()
    for name, value in [("osd-width", 1920), ("osd-height", 1080), ("osd-height", 1080)]:
        controller._on_osd_dim(name, value)
    controller._overlay_manager.invalidate.assert_called_once_with()
    controller._on_osd_dim("osd-height", 2160)
    assert controller._overlay_manager.invalidate.call_count == 2


def test_the_qr_bitmap_is_placed_at_the_given_corner(controller, tmp_path, monkeypatch):
    monkeypatch.setattr("pikaraoke.lib.get_platform.get_temp_directory", lambda: str(tmp_path))
    controller.overlay_add = MagicMock()
    controller.send_qr_bitmap("http://192.168.1.5:5555", 32, 24, 360)
    args = controller.overlay_add.call_args.args
    assert args[0] == 0 and args[1:3] == (32, 24)
    assert args[5:] == ("bgra", 360, 360, 1440)


def test_the_qr_bitmap_is_made_from_the_text_it_is_given(controller, tmp_path, monkeypatch):
    monkeypatch.setattr("pikaraoke.lib.get_platform.get_temp_directory", lambda: str(tmp_path))
    sent = []
    controller.overlay_add = MagicMock(side_effect=lambda *a: sent.append(Path(a[3]).read_bytes()))
    controller.send_qr_bitmap("http://192.168.1.5:5555", 0, 0, 180)
    controller.send_qr_bitmap("http://10.0.0.9:5555", 0, 0, 180)
    assert sent[0] != sent[1]


def test_a_crossfade_frame_is_an_opaque_mix_of_the_two_codes(controller, tmp_path, monkeypatch):
    monkeypatch.setattr("pikaraoke.lib.get_platform.get_temp_directory", lambda: str(tmp_path))
    sent = []
    controller.overlay_add = MagicMock(side_effect=lambda *a: sent.append(Path(a[3]).read_bytes()))
    old, new = "http://192.168.1.5:5555", "WIFI:T:WPA;S:home;P:secret;;"
    controller.send_qr_bitmap(old, 0, 0, 180)
    controller.send_qr_bitmap(new, 0, 0, 180)
    controller.send_qr_bitmap(new, 0, 0, 180, fade=(old, 0.5))

    before, after, half = sent
    assert half[3::4] == b"\xff" * (180 * 180)
    assert all(abs(h - (a + b) / 2) <= 1 for a, b, h in zip(before, after, half))
    assert half not in (before, after)


def test_the_qr_bitmap_file_is_gone_once_mpv_has_been_given_it(controller, tmp_path, monkeypatch):
    monkeypatch.setattr("pikaraoke.lib.get_platform.get_temp_directory", lambda: str(tmp_path))
    bitmap = tmp_path / "qr_overlay.bgra"
    there_for_mpv = []
    controller._player.command.side_effect = lambda *a: there_for_mpv.append(bitmap.exists())
    assert controller.send_qr_bitmap("WIFI:T:WPA;S:home;P:secret;;", 0, 0, 180) is True
    assert there_for_mpv == [True] and not bitmap.exists()

    controller._player.command.side_effect = RuntimeError("mpv said no")
    assert controller.send_qr_bitmap("WIFI:T:WPA;S:home;P:secret;;", 0, 0, 180) is None
    assert not bitmap.exists()


def test_the_qr_bitmap_reports_whether_it_was_shown(controller, tmp_path, monkeypatch):
    monkeypatch.setattr("pikaraoke.lib.get_platform.get_temp_directory", lambda: str(tmp_path))
    assert controller.send_qr_bitmap("http://x", 32, 24, 360) is True

    controller._player.command.side_effect = RuntimeError("mpv said no")
    assert controller.send_qr_bitmap("http://x", 32, 24, 360) is None
    assert controller.osd_overlay(1, "text") is None
    assert controller.clear_osd(1) is None
    assert controller.remove_qr_bitmap() is None


def test_apply_srt_style_draws_srt_in_lato_bold(controller):
    controller.apply_srt_style()
    player = controller._player
    assert player.sub_font == "Lato"
    assert player.sub_font_size == 44
    assert player.sub_bold == "yes"


def test_set_pitch_rebuilds_filter_at_new_pitch(controller):
    controller.set_pitch(2)
    assert controller._current_pitch == pytest.approx(2 ** (2 / 12))
    # single-stem, no normalization → rubberband-only graph at the rounded pitch
    assert "rubberband@rb=pitch=1.1225" in controller._player.lavfi_complex


def test_set_vocal_volume_noop_for_single_stem(controller):
    controller._dual_stem = False
    controller.set_vocal_volume(0.5)
    assert controller._current_vocal_volume == 1.0  # early return leaves it unchanged


def test_set_vocal_volume_rebuilds_filter_for_dual_stem(controller):
    controller._dual_stem = True
    controller.set_vocal_volume(0.3)
    assert controller._current_vocal_volume == 0.3
    # dual-stem graph rebuilt at the new vocal volume, with no live ZMQ channel
    assert "volume=0.3" in controller._player.lavfi_complex
    assert "azmq" not in controller._player.lavfi_complex


def test_set_normalization_rebuilds_the_dual_stem_graph_with_the_new_gain(controller):
    controller._dual_stem = True
    controller.set_normalization(-6.4)
    assert controller._current_normalization_db == -6.4
    assert controller._player.lavfi_complex.endswith("[mixed]volume=-6.4dB[ao]")

    controller.set_normalization(None)  # switched off mid-song
    assert "volume=-6.4dB" not in controller._player.lavfi_complex
    assert controller._player.lavfi_complex.endswith(
        "[vocal][nonvocal]amix=inputs=2:normalize=0[ao]"
    )


def test_set_normalization_leaves_a_single_stem_graph_alone(controller):
    controller._dual_stem = False
    controller._player.lavfi_complex = "untouched"
    controller.set_normalization(-6.4)
    assert controller._current_normalization_db == -6.4  # kept for the next song's graph
    assert controller._player.lavfi_complex == "untouched"


# ── osd_size property ──────────────────────────────────────────────────────────


def test_osd_size_defaults_to_1080p():
    assert MpvController().osd_size == (1920, 1080)


def test_osd_size_reflects_observed_dimensions(controller):
    controller._current_osd_dim = [1280, 720]
    assert controller.osd_size == (1280, 720)


# ── build_filter (pure) ─────────────────────────────────────────────────────────


def test_build_filter_single_stem_no_normalization():
    assert MpvController.build_filter(1.0) == f"[aid1]rubberband@rb=pitch=1.0:{_RB_PRESERVED}[ao]"


def test_build_filter_single_stem_ignores_normalization():
    """Only the stem remix is normalized; a song without stems plays as it is."""
    f = MpvController.build_filter(1.0, normalization_db=-3.5)
    assert f == f"[aid1]rubberband@rb=pitch=1.0:{_RB_PRESERVED}[ao]"


def test_build_filter_dual_stem_graph():
    f = MpvController.build_filter(1.0, dual_stem=True, vocal_volume=0.8)
    assert "[aid2]volume=0.8" in f
    assert "azmq" not in f  # no ZMQ filter: graph is portable to builds without it
    assert f"rubberband@vocalrb=pitch=1.0:{_RB_PRESERVED}[vocal]" in f
    assert f"rubberband@nonvocalrb=pitch=1.0:{_RB_SHIFTED}[nonvocal]" in f
    assert f.endswith("[vocal][nonvocal]amix=inputs=2:normalize=0[ao]")


def test_build_filter_dual_stem_with_normalization():
    f = MpvController.build_filter(1.0, normalization_db=-2.0, dual_stem=True, vocal_volume=1.0)
    assert "[vocal][nonvocal]amix=inputs=2:normalize=0[mixed]" in f
    assert f.endswith("[mixed]volume=-2.0dB[ao]")


# ── play(): duration reset (Review-fix: stale-duration race) ─────────────────


@pytest.fixture
def ready_controller(controller):
    """A mocked controller whose duration-ready wait resolves immediately."""
    controller._duration_ready = MagicMock()
    controller._duration_ready.wait.return_value = True
    controller._player.duration = 0
    return controller


def test_play_clears_stale_duration_when_new_file_reports_none(ready_controller):
    # Leftover duration from a previous song must not survive a load whose
    # observer never fires (the synchronous fallback read also finds nothing).
    ready_controller.duration = 212.0
    ready_controller.play("/tmp/song.mp4")
    assert ready_controller.duration == 0.0


def test_play_puts_the_volume_back_to_full_before_loading(ready_controller):
    # A skip's fade leaves mpv's own volume at 0; the next song must not start silent.
    player = ready_controller._player
    player.volume = 0
    at_load = []
    player.loadfile.side_effect = lambda path: at_load.append(player.volume)

    ready_controller.play("/tmp/song.mp4")

    assert at_load == [100]


def test_play_passes_the_crop_to_loadfile_as_a_per_file_option(ready_controller):
    ready_controller._video_crop_supported = True
    ready_controller.play("/tmp/song.mp4", video_crop="632x274+8+102")
    ready_controller._player.loadfile.assert_called_once_with(
        "/tmp/song.mp4", video_crop="632x274+8+102"
    )


def test_play_without_a_crop_loads_the_file_as_before(ready_controller):
    ready_controller._video_crop_supported = True
    ready_controller.play("/tmp/song.mp4")
    ready_controller._player.loadfile.assert_called_once_with("/tmp/song.mp4")


def test_play_drops_the_crop_on_a_libmpv_without_video_crop(ready_controller):
    ready_controller._video_crop_supported = False
    ready_controller.play("/tmp/song.mp4", video_crop="632x274+8+102")
    ready_controller._player.loadfile.assert_called_once_with("/tmp/song.mp4")


@pytest.mark.parametrize(("asked", "set_to"), [(40, 40), (0, 0), (100, 100), (150, 100), (-5, 0)])
def test_set_player_volume_sets_mpvs_own_volume_within_0_to_100(controller, asked, set_to):
    controller.set_player_volume(asked)
    assert controller._player.volume == set_to


def test_play_keeps_synchronous_duration_when_observer_misses(ready_controller):
    ready_controller._player.duration = 187.5  # fallback read succeeds
    ready_controller.play("/tmp/song.mp4")
    assert ready_controller.duration == 187.5


# ── play(): dual-stem audio-add wait (Review-fix: fixed-sleep race) ──────────


def test_audio_track_count_counts_only_audio(controller):
    controller._player.track_list = [
        {"type": "video"},
        {"type": "audio"},
        {"type": "audio"},
        {"type": "sub"},
    ]
    assert controller._audio_track_count() == 2


def test_audio_track_count_zero_without_player():
    assert MpvController()._audio_track_count() == 0


def test_wait_for_audio_tracks_returns_promptly_once_target_met(controller, monkeypatch):
    monkeypatch.setattr(controller, "_audio_track_count", lambda: 3)
    start = time.monotonic()
    controller._wait_for_audio_tracks(3, timeout=2.0)
    assert time.monotonic() - start < 0.5  # did not burn the whole budget


def test_wait_for_audio_tracks_times_out_with_warning(controller, monkeypatch, caplog):
    monkeypatch.setattr(controller, "_audio_track_count", lambda: 1)
    controller._wait_for_audio_tracks(3, timeout=0.05)  # never reaches target
    assert any("not ready" in r.message for r in caplog.records)


def test_play_dual_stem_adds_tracks_then_waits_for_them(ready_controller, monkeypatch):
    waited = []
    monkeypatch.setattr(ready_controller, "_audio_track_count", lambda: 1)
    monkeypatch.setattr(
        ready_controller,
        "_wait_for_audio_tracks",
        lambda target, timeout: waited.append((target, timeout)),
    )
    ready_controller.play("/tmp/v.mp4", vocal_path="/tmp/voc.wav", nonvocal_path="/tmp/inst.wav")
    issued = [c.args for c in ready_controller._player.command.call_args_list]
    assert ("audio-add", "/tmp/voc.wav", "auto") in issued
    assert ("audio-add", "/tmp/inst.wav", "auto") in issued
    assert waited == [(3, 2.0)]  # before-count (1) + 2 added, 2.0s budget


# ── play()/stop(): shutdown safety (Review-fix: teardown race) ───────────────


def test_play_noop_when_player_none():
    assert MpvController().play("/tmp/x.mp4") is None  # no AttributeError


def test_stop_noop_when_player_none():
    assert MpvController().stop() is None


def test_play_aborts_cleanly_on_shutdown(ready_controller):
    ready_controller._player.loadfile.side_effect = mpv.ShutdownError()
    assert ready_controller.play("/tmp/x.mp4") is None  # ShutdownError swallowed


def test_stop_aborts_cleanly_on_shutdown():
    class _ShutdownPlayer:
        @property
        def lavfi_complex(self):
            return ""

        @lavfi_complex.setter
        def lavfi_complex(self, value):
            raise mpv.ShutdownError()

    c = MpvController()
    c._player = _ShutdownPlayer()
    assert c.stop() is None  # ShutdownError swallowed, is_idle still set
    assert c.is_idle is True


# ── get_system_volume(): wpctl muted sink (Review-fix) ───────────────────────


def test_get_system_volume_wpctl_muted_reports_zero(controller, monkeypatch):
    controller._audio_backend = "wpctl"
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="Volume: 0.65 [MUTED]")
    )
    assert controller.get_system_volume() == 0


def test_get_system_volume_wpctl_unmuted_parses_percentage(controller, monkeypatch):
    controller._audio_backend = "wpctl"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="Volume: 0.65"))
    assert controller.get_system_volume() == 65


# ── play(): initial subtitle selection (Phase 4 review, finding 5) ───────────


def test_play_off_deselects_track_mpv_picked_itself(ready_controller):
    # A video's embedded subtitle track is auto-selected by mpv; "off" must clear it.
    ready_controller._player.sid = 1
    ready_controller.play("/tmp/song.mp4", initial_sub_mode="off")
    assert ready_controller._player.sid == "no"
    ready_controller._player.sub_add.assert_not_called()


def test_play_karaoke_without_file_deselects_track(ready_controller):
    ready_controller._player.sid = 1
    ready_controller.play("/tmp/song.mp4", initial_sub_mode="karaoke", ass_path=None)
    assert ready_controller._player.sid == "no"


def test_play_karaoke_with_file_selects_it_without_clearing_first(ready_controller, tmp_path):
    ass = tmp_path / "song.ass"
    ass.write_text("[Script Info]\n")
    ready_controller._player.sid = 1
    ready_controller.play("/tmp/song.mp4", initial_sub_mode="karaoke", ass_path=str(ass))
    ready_controller._player.sub_add.assert_called_once_with(str(ass), "select")
    assert ready_controller._player.sid == 1  # sub_add replaces the pick; no sid write


# ── TV screen pick ───────────────────────────────────────────────────────────

_LAPTOP_AND_TV = (
    "Monitors: 2\n"
    " 0: +*eDP 1920/344x1080/194+0+1080  eDP\n"
    " 1: +HDMI-A-0 1920/521x1080/293+0+0  HDMI-A-0\n"
)


def _xrandr(monkeypatch, stdout=None, error=None, installed=True):
    monkeypatch.setattr(
        "pikaraoke.lib.mpv_controller.shutil.which",
        lambda name: "/usr/bin/xrandr" if installed else None,
    )

    def run(*_args, **_kwargs):
        if error:
            raise error
        return SimpleNamespace(stdout=stdout)

    monkeypatch.setattr("pikaraoke.lib.mpv_controller.subprocess.run", run)


def test_tv_screen_is_the_first_non_primary_monitor(monkeypatch):
    _xrandr(monkeypatch, _LAPTOP_AND_TV)
    assert _tv_screen_index() == 1


def test_tv_screen_found_when_primary_is_listed_second(monkeypatch):
    _xrandr(
        monkeypatch,
        "Monitors: 2\n 0: +HDMI-A-0 1920/521x1080/293+0+0  HDMI-A-0\n"
        " 1: +*eDP 1920/344x1080/194+0+1080  eDP\n",
    )
    assert _tv_screen_index() == 0


def test_no_tv_screen_with_one_monitor(monkeypatch):
    _xrandr(monkeypatch, "Monitors: 1\n 0: +*eDP 1920/344x1080/194+0+0  eDP\n")
    assert _tv_screen_index() is None


def test_no_tv_screen_without_xrandr(monkeypatch):
    _xrandr(monkeypatch, installed=False)
    assert _tv_screen_index() is None


def test_no_tv_screen_when_xrandr_fails(monkeypatch):
    _xrandr(monkeypatch, error=subprocess.CalledProcessError(1, "xrandr"))
    assert _tv_screen_index() is None
