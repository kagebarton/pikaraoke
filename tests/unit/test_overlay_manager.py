"""The TV overlay's animator and render thread: fades, stacking, resends, cadence, the QR."""

import logging
import threading
from unittest.mock import MagicMock

import pytest

from pikaraoke.lib import overlay_manager
from pikaraoke.lib.overlay_manager import OSD_ID, Animator, OverlayManager
from pikaraoke.lib.tv.layer import STEP_S, Frame, Layer
from pikaraoke.lib.tv.reels import REEL_FRAME_S
from pikaraoke.lib.tv.state import NowSong, OverlayState, ScreenMode
from pikaraoke.lib.tv.timeline import TimelineSnapshot

# ── Helpers ────────────────────────────────────────────────────────────────────


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def layer(key, *, z=1, fade_s=0.4, text=None):
    """A layer whose one event shows its text and the opacity it was drawn at."""
    text = text or key
    return Layer(key, z, lambda opacity: [f"{text}@{opacity:.3f}"], fade_s)


def opacities(output):
    return [float(event.split("@")[1]) for event in output.split("\n") if event]


def state(**overrides) -> OverlayState:
    """A playing state with no song, so only the corners draw (the screens are tested apart)."""
    defaults = dict(
        mode=ScreenMode.PLAYING,
        screen_h=1080,
        hide_url=False,
        hide_now_playing=False,
        hide_clock=False,
        server_url="http://pikaraoke.local:5555",
        song_countdown=8,
        clock_text="9:42 PM",
    )
    defaults.update(overrides)
    return OverlayState(**defaults)


def mock_mpv():
    return MagicMock()


def manager_for(provider, clock=None, mpv=None):
    mpv = mpv or mock_mpv()
    manager = OverlayManager(mpv, clock or FakeClock())
    manager.set_state_provider(provider)
    return manager, mpv


# ── Animator ───────────────────────────────────────────────────────────────────


class TestFadeIn:
    def test_a_400ms_fade_is_eight_steps(self):
        clock = FakeClock()
        animator = Animator(clock)
        seen = []
        for _ in range(8):
            seen.append(animator.frame([layer("a")]))
            clock.advance(0.05)
        assert [opacities(text)[0] for text, _ in seen] == [i / 8 for i in range(1, 9)]
        assert [moving for _, moving in seen] == [True] * 7 + [False]

    def test_nothing_changes_after_the_fade(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(8):
            animator.frame([layer("a")])
            clock.advance(0.05)
        done = animator.frame([layer("a")])
        clock.advance(5)
        assert animator.frame([layer("a")]) == done == ("a@1.000", False)

    def test_a_layer_with_no_fade_appears_at_once(self):
        animator = Animator(FakeClock())
        assert animator.frame([layer("a", fade_s=0)]) == ("a@1.000", False)

    def test_a_late_frame_skips_steps_instead_of_slowing_the_fade(self):
        clock = FakeClock()
        animator = Animator(clock)
        animator.frame([layer("a")])
        clock.advance(0.2)  # the thread was busy for four steps
        text, _ = animator.frame([layer("a")])
        assert opacities(text) == [5 / 8]

    def test_a_clock_sitting_exactly_on_a_step_counts_as_that_step(self):
        clock = FakeClock()
        animator = Animator(clock)
        animator.frame([layer("a")])
        clock.advance(0.15)  # 0.15 / 0.05 is 2.9999999999999996 in floats
        assert opacities(animator.frame([layer("a")])[0]) == [4 / 8]


class TestFadeOut:
    def test_a_vanished_layer_fades_out_then_is_dropped(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(9):  # fully in
            animator.frame([layer("a")])
            clock.advance(0.05)

        seen = []
        for _ in range(8):
            seen.append(animator.frame([]))
            clock.advance(0.05)
        assert [opacities(text) for text, _ in seen[:7]] == [[i / 8] for i in range(7, 0, -1)]
        assert seen[7] == ("", False)
        assert animator.frame([]) == ("", False)

    def test_a_vanished_layer_keeps_drawing_what_it_last_showed(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(9):
            animator.frame([layer("a", text="old")])
            clock.advance(0.05)
        text, _ = animator.frame([])
        assert text.startswith("old@")

    def test_a_layer_with_no_fade_goes_at_once(self):
        animator = Animator(FakeClock())
        animator.frame([layer("a", fade_s=0)])
        assert animator.frame([]) == ("", False)


class TestReversal:
    def test_a_key_that_returns_mid_fade_ramps_up_from_where_it_was(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(9):
            animator.frame([layer("a")])
            clock.advance(0.05)
        for _ in range(4):  # down to 4/8
            text, _ = animator.frame([])
            clock.advance(0.05)
        assert opacities(text) == [4 / 8]

        text, moving = animator.frame([layer("a")])
        assert opacities(text) == [5 / 8] and moving
        clock.advance(0.05)
        assert opacities(animator.frame([layer("a")])[0]) == [6 / 8]

    def test_a_fade_out_that_starts_mid_fade_in_goes_down_from_there(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(3):
            text, _ = animator.frame([layer("a")])
            clock.advance(0.05)
        assert opacities(text) == [3 / 8]
        assert opacities(animator.frame([])[0]) == [2 / 8]


class TestCrossfade:
    def test_old_fades_out_while_new_fades_in(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(9):
            animator.frame([layer("full")])
            clock.advance(0.05)

        text, moving = animator.frame([layer("compact")])
        assert moving
        assert text.split("\n") == ["full@0.875", "compact@0.125"]  # new draws over old
        clock.advance(0.2)
        text, _ = animator.frame([layer("compact")])
        assert text.split("\n") == ["full@0.375", "compact@0.625"]


class TestStacking:
    def _settled(self, layers):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(9):
            text = animator.frame(layers)[0]
            clock.advance(0.05)
        return text.split("\n")

    def test_higher_z_draws_later_whatever_the_list_order(self):
        order = self._settled([layer("corner", z=2), layer("card", z=1), layer("black", z=0)])
        assert [e.split("@")[0] for e in order] == ["black", "card", "corner"]

    def test_equal_z_follows_the_list(self):
        order = self._settled([layer("a"), layer("b"), layer("c")])
        assert [e.split("@")[0] for e in order] == ["a", "b", "c"]

    def test_a_leaver_keeps_its_place_among_the_rest(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(9):
            animator.frame([layer("a"), layer("b"), layer("c")])
            clock.advance(0.05)
        text, _ = animator.frame([layer("a"), layer("c")])  # b leaves, c moves up the list
        assert [e.split("@")[0] for e in text.split("\n")] == ["a", "b", "c"]

    def test_each_layer_fades_over_its_own_length(self):
        clock = FakeClock()
        animator = Animator(clock)
        for _ in range(4):
            text, _ = animator.frame([layer("long", fade_s=0.4), layer("short", fade_s=0.2)])
            clock.advance(0.05)
        assert opacities(text) == [4 / 8, 1.0]


# ── OverlayManager.render_frame ────────────────────────────────────────────────


class TestRenderFrame:
    def test_no_provider_draws_nothing(self):
        manager = OverlayManager(mock_mpv(), FakeClock())
        assert manager.render_frame() == overlay_manager._IDLE_S
        manager._mpv.osd_overlay.assert_not_called()

    def test_the_overlay_goes_out_as_one_string_on_one_id(self):
        manager, mpv = manager_for(state)
        manager.render_frame()
        mpv.osd_overlay.assert_called_once()
        osd_id, text = mpv.osd_overlay.call_args.args
        assert osd_id == OSD_ID
        assert "9:42 PM" in text and "Add a song" in text

    def test_a_400ms_fade_resends_exactly_eight_times_then_stops(self):
        clock = FakeClock()
        manager, mpv = manager_for(state, clock)
        sent = []
        for _ in range(8):
            manager.render_frame()
            clock.advance(0.05)
        sent = [c.args[1] for c in mpv.osd_overlay.call_args_list]
        assert len(sent) == 8 and len(set(sent)) == 8

        mpv.osd_overlay.reset_mock()
        for _ in range(20):
            manager.render_frame()
            clock.advance(0.25)
        mpv.osd_overlay.assert_not_called()

    def test_a_change_in_the_state_resends_in_place_under_the_same_key(self):
        clock = FakeClock()
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"], clock)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)
        mpv.osd_overlay.reset_mock()

        current["state"] = state(clock_text="9:43 PM")
        manager.render_frame()
        mpv.osd_overlay.assert_called_once()
        assert "9:43 PM" in mpv.osd_overlay.call_args.args[1]

    def test_an_empty_screen_clears_the_overlay_once(self):
        manager, mpv = manager_for(lambda: state(hide_url=True, hide_clock=True))
        manager.render_frame()
        manager.render_frame()
        mpv.osd_overlay.assert_not_called()
        mpv.clear_osd.assert_not_called()  # nothing was ever sent, so nothing to clear

    def test_hiding_everything_fades_it_out_then_clears(self):
        clock = FakeClock()
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"], clock)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)

        current["state"] = state(hide_url=True, hide_clock=True)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)
        mpv.clear_osd.assert_called_once_with(OSD_ID)
        manager.render_frame()
        mpv.clear_osd.assert_called_once()

    def test_invalidate_resends_what_is_shown_and_the_qr(self):
        clock = FakeClock()
        manager, mpv = manager_for(state, clock)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)
        mpv.osd_overlay.reset_mock()
        mpv.send_qr_bitmap.reset_mock()

        manager.invalidate()
        manager.render_frame()
        mpv.osd_overlay.assert_called_once()
        mpv.send_qr_bitmap.assert_called_once()
        manager.render_frame()
        mpv.osd_overlay.assert_called_once()  # only the one frame after a resize

    def test_invalidate_still_clears_what_became_unwanted(self):
        # It must not forget what was sent: the next frame still has to clear it.
        clock = FakeClock()
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"], clock)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)

        manager.invalidate()
        current["state"] = state(hide_url=True, hide_clock=True)
        for _ in range(10):
            manager.render_frame()
            clock.advance(0.05)
        mpv.clear_osd.assert_called_once_with(OSD_ID)
        mpv.remove_qr_bitmap.assert_called_once()

    def test_a_failed_text_send_is_sent_again_on_the_next_frame(self):
        manager, mpv = manager_for(state)
        mpv.osd_overlay.return_value = None  # mpv refused it

        manager.render_frame()
        manager.render_frame()
        assert mpv.osd_overlay.call_count == 2

        mpv.osd_overlay.return_value = True
        manager.render_frame()
        manager.render_frame()
        assert mpv.osd_overlay.call_count == 3  # sent once it worked, then left alone

    def test_a_failed_resend_after_a_resize_is_tried_again(self):
        clock = FakeClock()
        manager, mpv = manager_for(state, clock)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)
        mpv.osd_overlay.reset_mock()
        mpv.send_qr_bitmap.reset_mock()
        mpv.osd_overlay.return_value = mpv.send_qr_bitmap.return_value = None

        manager.invalidate()
        manager.render_frame()
        mpv.osd_overlay.return_value = mpv.send_qr_bitmap.return_value = True
        manager.render_frame()
        manager.render_frame()

        assert mpv.osd_overlay.call_count == 2 and mpv.send_qr_bitmap.call_count == 2

    def test_a_failed_qr_send_is_sent_again_and_a_failed_removal_too(self):
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"])
        mpv.send_qr_bitmap.return_value = False  # no QR image yet

        manager.render_frame()
        manager.render_frame()
        assert mpv.send_qr_bitmap.call_count == 2

        mpv.send_qr_bitmap.return_value = True
        manager.render_frame()
        manager.render_frame()
        assert mpv.send_qr_bitmap.call_count == 3

        current["state"] = state(hide_url=True)
        mpv.remove_qr_bitmap.return_value = None
        manager.render_frame()
        manager.render_frame()
        assert mpv.remove_qr_bitmap.call_count == 2
        mpv.remove_qr_bitmap.return_value = True
        manager.render_frame()
        manager.render_frame()
        assert mpv.remove_qr_bitmap.call_count == 3

    def test_a_failed_clear_is_tried_again(self):
        clock = FakeClock()
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"], clock)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)
        mpv.clear_osd.return_value = None
        current["state"] = state(hide_url=True, hide_clock=True)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)
        failed = mpv.clear_osd.call_count
        assert failed > 1

        mpv.clear_osd.return_value = True
        manager.render_frame()
        manager.render_frame()
        assert mpv.clear_osd.call_count == failed + 1

    def test_the_cards_over_a_song_are_drawn_under_the_corners(self):
        clock = FakeClock()
        playing = state(
            song=NowSong("Halo", "Beyonce", "Ann", 0, False, 0.0, 12.0, 240.0),
            timeline=TimelineSnapshot(started=True, play_s=12.0),
        )
        manager, mpv = manager_for(lambda: playing, clock)
        for _ in range(9):
            manager.render_frame()
            clock.advance(0.05)
        events = mpv.osd_overlay.call_args.args[1].split("\n")
        card = max(i for i, event in enumerate(events) if event.endswith("Halo"))
        clock_pill = next(i for i, event in enumerate(events) if event.endswith("9:42 PM"))
        assert card < clock_pill


class TestCadence:
    def test_the_frame_reports_motion_while_a_fade_runs_and_not_after(self):
        clock = FakeClock()
        manager, _ = manager_for(state, clock)
        results = []
        for _ in range(10):
            results.append(manager.render_frame())
            clock.advance(0.05)
        assert results == [STEP_S] * 7 + [overlay_manager._IDLE_S] * 3

    def test_a_frame_that_animates_on_its_own_keeps_the_fast_cadence(self, monkeypatch):
        clock = FakeClock()
        manager, _ = manager_for(state, clock)
        monkeypatch.setattr(
            overlay_manager,
            "compute_layers",
            lambda s: Frame((layer("a", fade_s=0),), animating=True),
        )
        assert manager.render_frame() == STEP_S
        assert manager.render_frame() == STEP_S

    def test_spinning_reels_get_frames_faster_than_the_fades(self, monkeypatch):
        clock = FakeClock()
        manager, mpv = manager_for(state, clock)
        mpv.osd_overlay.side_effect = lambda *args: clock.advance(0.01) or True
        texts = iter(("one", "two"))
        monkeypatch.setattr(
            overlay_manager,
            "compute_layers",
            lambda s: Frame(
                (layer("a", fade_s=0, text=next(texts)),), animating=True, spinning=True
            ),
        )
        assert manager.render_frame() == pytest.approx(REEL_FRAME_S - 0.01)  # less its own cost


class TestQr:
    def test_sent_at_the_margin_on_the_first_frame(self):
        manager, mpv = manager_for(lambda: state(overlay_margin=16))
        manager.render_frame()
        mpv.send_qr_bitmap.assert_called_once_with(
            "http://pikaraoke.local:5555", 16, 16, 180, fade=None
        )

    def test_not_resent_when_nothing_changed(self):
        manager, mpv = manager_for(state)
        manager.render_frame()
        mpv.send_qr_bitmap.reset_mock()
        manager.render_frame()
        mpv.send_qr_bitmap.assert_not_called()

    def test_moves_with_the_margin_and_resizes_with_the_scale(self):
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"])
        manager.render_frame()
        current["state"] = state(overlay_margin=40, overlay_scale=2.0)
        manager.render_frame()
        assert mpv.send_qr_bitmap.call_args_list[-1].args[1:] == (40, 40, 360)

    def test_resent_when_only_the_address_changes(self):
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"])
        manager.render_frame()
        current["state"] = state(server_url="http://10.0.0.9:5555")
        manager.render_frame()
        assert mpv.send_qr_bitmap.call_count == 2
        assert mpv.send_qr_bitmap.call_args.args[0] == "http://10.0.0.9:5555"

    def test_scales_with_the_screen_height(self):
        manager, mpv = manager_for(lambda: state(screen_h=2160, overlay_margin=16))
        manager.render_frame()
        mpv.send_qr_bitmap.assert_called_once_with(
            "http://pikaraoke.local:5555", 32, 32, 360, fade=None
        )

    def test_never_sent_when_the_url_is_hidden(self):
        manager, mpv = manager_for(lambda: state(hide_url=True))
        manager.render_frame()
        mpv.send_qr_bitmap.assert_not_called()
        mpv.remove_qr_bitmap.assert_not_called()

    def test_removed_once_when_the_url_gets_hidden(self):
        current = {"state": state()}
        manager, mpv = manager_for(lambda: current["state"])
        manager.render_frame()
        current["state"] = state(hide_url=True)
        manager.render_frame()
        manager.render_frame()
        mpv.remove_qr_bitmap.assert_called_once_with()


URL = "http://pikaraoke.local:5555"
WIFI = "WIFI:T:WPA;S:Home;P:s3cret;;"


class TestQrSwap:
    """A code whose text alone changes dissolves into the new one."""

    @staticmethod
    def running(**first):
        """A manager one frame in, its clock, and the state to change."""
        clock = FakeClock()
        current = {"state": state(**first)}
        manager, mpv = manager_for(lambda: current["state"], clock)
        manager.render_frame()
        clock.advance(1.0)
        mpv.send_qr_bitmap.reset_mock()
        return manager, mpv, clock, current

    @staticmethod
    def frames(manager, clock, count):
        waits = []
        for _ in range(count):
            waits.append(manager.render_frame())
            clock.advance(STEP_S)
        return waits

    def test_twelve_steps_and_then_the_new_code_alone(self):
        manager, mpv, clock, current = self.running(wifi_qr=WIFI, wifi_turn=False)
        current["state"] = state(wifi_qr=WIFI, wifi_turn=True)
        waits = self.frames(manager, clock, 14)

        sent = mpv.send_qr_bitmap.call_args_list
        assert [c.args[0] for c in sent] == [WIFI] * 12
        assert [c.kwargs["fade"][0] for c in sent[:-1]] == [URL] * 11
        assert [c.kwargs["fade"][1] for c in sent[:-1]] == pytest.approx(
            [n / 12 for n in range(1, 12)]
        )
        assert sent[-1].kwargs["fade"] is None
        assert waits[:11] == [STEP_S] * 11 and waits[-1] == overlay_manager._IDLE_S

    @pytest.mark.parametrize(
        ("before", "after", "dissolves"),
        [
            ({"wifi_turn": False}, {"wifi_turn": True}, True),
            ({"wifi_turn": True}, {"wifi_turn": False}, True),
            # the laptop changes network: a new code of the same kind
            ({"wifi_turn": False}, {"server_url": "http://10.0.0.9:5555"}, False),
            ({"wifi_turn": True}, {"wifi_turn": True, "wifi_qr": "WIFI:S:Other;;"}, False),
        ],
    )
    def test_the_words_dissolve_only_when_the_turn_does(
        self, monkeypatch, before, after, dissolves
    ):
        mixes = []
        real = overlay_manager.compute_layers
        monkeypatch.setattr(
            overlay_manager, "compute_layers", lambda s: mixes.append(s.swap_mix) or real(s)
        )
        manager, mpv, clock, current = self.running(**{"wifi_qr": WIFI, **before})
        current["state"] = state(**{"wifi_qr": WIFI, **after})
        self.frames(manager, clock, 1)

        assert mpv.send_qr_bitmap.call_args.kwargs["fade"] is not None
        assert mixes[-1] == pytest.approx(1 / 12 if dissolves else 1.0)

    def test_a_move_in_the_middle_of_it_is_at_once(self):
        manager, mpv, clock, current = self.running(wifi_qr=WIFI, wifi_turn=False)
        current["state"] = state(wifi_qr=WIFI, wifi_turn=True)
        self.frames(manager, clock, 3)
        current["state"] = state(wifi_qr=WIFI, wifi_turn=True, overlay_margin=40)
        self.frames(manager, clock, 2)

        assert mpv.send_qr_bitmap.call_count == 4
        assert mpv.send_qr_bitmap.call_args.args == (WIFI, 40, 40, 180)
        assert mpv.send_qr_bitmap.call_args.kwargs["fade"] is None

    def test_a_failed_step_sends_the_whole_new_code_again(self):
        manager, mpv, clock, current = self.running(wifi_qr=WIFI, wifi_turn=False)
        current["state"] = state(wifi_qr=WIFI, wifi_turn=True)
        mpv.send_qr_bitmap.return_value = None
        self.frames(manager, clock, 1)
        mpv.send_qr_bitmap.return_value = True
        self.frames(manager, clock, 3)

        assert mpv.send_qr_bitmap.call_count == 2
        assert mpv.send_qr_bitmap.call_args.args[0] == WIFI
        assert mpv.send_qr_bitmap.call_args.kwargs["fade"] is None

    def test_a_resize_of_the_osd_resends_the_step_it_is_on(self):
        manager, mpv, clock, current = self.running(wifi_qr=WIFI, wifi_turn=False)
        current["state"] = state(wifi_qr=WIFI, wifi_turn=True)
        manager.render_frame()
        manager.invalidate()
        manager.render_frame()

        assert mpv.send_qr_bitmap.call_count == 2
        assert mpv.send_qr_bitmap.call_args.kwargs["fade"] == (URL, pytest.approx(1 / 12))


# ── The thread ─────────────────────────────────────────────────────────────────


class _RecordingWake:
    """Stands in for the thread's wake event: records the waits and stops after ``rounds``."""

    def __init__(self, manager, rounds, between=lambda: None):
        self.manager, self.rounds, self.between = manager, rounds, between
        self.timeouts = []

    def clear(self):
        pass

    def set(self):
        pass

    def wait(self, timeout):
        self.timeouts.append(timeout)
        self.between()
        if len(self.timeouts) >= self.rounds:
            self.manager._stopping.set()


class TestRunLoop:
    def test_waits_fast_while_something_moves_and_slow_otherwise(self):
        clock = FakeClock()
        manager, _ = manager_for(state, clock)
        manager._wake = _RecordingWake(manager, 4, between=lambda: clock.advance(0.2))
        manager._run()
        # 0.2 s per wait: frames 1-2 are mid-fade (50 ms), then the fade is over (250 ms).
        assert manager._wake.timeouts == [0.05, 0.05, 0.25, 0.25]

    def test_each_round_clears_the_wake_before_its_frame_and_then_waits(self):
        # Cleared first, a wake() during the frame still brings the next one at once; left set,
        # the wait would return immediately and the thread would spin.
        log = []

        class Wake(_RecordingWake):
            def clear(self):
                log.append("clear")

            def wait(self, timeout):
                log.append("wait")
                super().wait(timeout)

        def provider():
            log.append("frame")
            return state()

        manager, _ = manager_for(provider)
        manager._wake = Wake(manager, 3)
        manager._run()
        assert log == ["clear", "frame", "wait"] * 3

    def test_a_failing_frame_is_logged_once_and_the_loop_goes_on(self, caplog):
        def provider():
            raise ValueError("no state today")

        manager, _ = manager_for(provider)
        manager._wake = _RecordingWake(manager, 4)
        with caplog.at_level(logging.ERROR, logger=overlay_manager.log.name):
            manager._run()
        assert len(manager._wake.timeouts) == 4  # kept looping
        assert [r.getMessage() for r in caplog.records] == ["TV overlay frame failed"]

    def test_the_same_failure_is_logged_again_after_a_good_frame(self, caplog):
        calls = []

        def provider():
            calls.append(1)
            if len(calls) in (1, 2, 4):
                raise ValueError("flaky")
            return state()

        manager, _ = manager_for(provider)
        manager._wake = _RecordingWake(manager, 4)
        with caplog.at_level(logging.ERROR, logger=overlay_manager.log.name):
            manager._run()
        assert len(caplog.records) == 2  # frames 1 and 4; frame 2 repeated frame 1

    def test_a_failure_whose_message_changes_each_frame_is_still_logged_once(self, caplog):
        count = iter(range(100))

        def provider():
            raise ValueError(f"bad value {next(count)}")

        manager, _ = manager_for(provider)
        manager._wake = _RecordingWake(manager, 4)
        with caplog.at_level(logging.ERROR, logger=overlay_manager.log.name):
            manager._run()
        assert len(caplog.records) == 1

    def test_a_different_failure_is_logged_too(self, caplog):
        errors = iter([ValueError("a"), KeyError("b"), KeyError("b")])

        def provider():
            raise next(errors)

        manager, _ = manager_for(provider)
        manager._wake = _RecordingWake(manager, 3)
        with caplog.at_level(logging.ERROR, logger=overlay_manager.log.name):
            manager._run()
        assert len(caplog.records) == 2


class TestThread:
    def test_start_draws_and_wake_redraws_and_stop_joins(self):
        mpv = mock_mpv()
        sent = threading.Event()
        mpv.osd_overlay.side_effect = lambda *_: sent.set()
        current = {"state": state()}
        manager = OverlayManager(mpv)
        manager.set_state_provider(lambda: current["state"])

        manager.start()
        thread = manager._thread
        try:
            assert sent.wait(2), "the thread never drew a frame"

            sent.clear()
            current["state"] = state(clock_text="9:43 PM")
            manager.wake()
            assert sent.wait(2), "wake() did not draw the changed state"
        finally:
            manager.stop()
        assert not thread.is_alive()

    def test_start_twice_runs_one_thread(self):
        manager = OverlayManager(mock_mpv())
        manager.start()
        first = manager._thread
        manager.start()
        try:
            assert manager._thread is first
        finally:
            manager.stop()

    def test_stop_without_start_is_harmless(self):
        assert OverlayManager(mock_mpv()).stop() is True

    def test_a_stop_that_times_out_says_so_and_keeps_the_thread(self, monkeypatch):
        # A frame stuck past the wait: the caller must not free the player, and start() must not
        # run a second thread beside the stuck one.
        monkeypatch.setattr(overlay_manager, "_STOP_WAIT_S", 0.05)
        inside, release = threading.Event(), threading.Event()

        def provider():
            inside.set()
            release.wait(5)
            return state()

        manager = OverlayManager(mock_mpv())
        manager.set_state_provider(provider)
        manager.start()
        stuck = manager._thread
        try:
            assert inside.wait(2)
            assert manager.stop() is False
            manager.start()
            assert manager._thread is stuck
        finally:
            release.set()
            stuck.join(2)
        assert not stuck.is_alive()
        assert manager.stop() is True

    def test_the_provider_may_be_set_after_the_thread_started(self):
        mpv = mock_mpv()
        sent = threading.Event()
        mpv.osd_overlay.side_effect = lambda *_: sent.set()
        manager = OverlayManager(mpv)
        manager.start()
        try:
            manager.set_state_provider(state)
            manager.wake()
            assert sent.wait(2)
        finally:
            manager.stop()
