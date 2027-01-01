"""The TV screens as layers: which layers a state wants, and where the corners sit."""

import dataclasses
import re

import pytest

from pikaraoke.lib.tv.layer import Z_BLACK, Z_CORNERS, Z_SCREEN
from pikaraoke.lib.tv.queue_view import NextSong, QueueView
from pikaraoke.lib.tv.screens import compute_layers, qr_code
from pikaraoke.lib.tv.state import NowSong, OverlayState, ScreenMode
from pikaraoke.lib.tv.text_fit import ELLIPSIS, text_width
from pikaraoke.lib.tv.timeline import TimelineSnapshot

BOLD, REGULAR = 700, 400
URL = "http://pikaraoke.local:5555"


def state(**overrides) -> OverlayState:
    """A playing state with no song, so only the corners draw."""
    defaults = dict(
        mode=ScreenMode.PLAYING,
        screen_h=1080,
        hide_url=False,
        hide_now_playing=False,
        hide_clock=False,
        server_url=URL,
        song_countdown=8,
        clock_text="9:42 PM",
    )
    defaults.update(overrides)
    return OverlayState(**defaults)


def layers_by_key(**overrides):
    return {layer.key: layer for layer in compute_layers(state(**overrides)).layers}


def pill_box(event: str) -> tuple[float, float, float, float]:
    """(x, y, width, height) of a drawn rounded-rect event."""
    x, y = map(float, re.search(r"\\pos\(([-\d.]+),([-\d.]+)\)", event).groups())
    nums = [float(n) for n in re.findall(r"[-\d.]+", event.split("\\p1}")[1])]
    return x, y, max(nums[0::2]), max(nums[1::2])


def text_at(event: str) -> tuple[float, float]:
    return tuple(map(float, re.search(r"\\pos\(([-\d.]+),([-\d.]+)\)", event).groups()))


def font_size(event: str) -> float:
    return float(re.search(r"\\fs([\d.]+)", event).group(1))


class TestWhichLayersShow:
    def test_both_corners_by_default_on_every_screen(self):
        for mode in ScreenMode:
            assert {"corner:clock", "corner:address"} <= set(layers_by_key(mode=mode))

    def test_hide_clock_drops_only_the_clock(self):
        keys = set(layers_by_key(hide_clock=True))
        assert "corner:clock" not in keys and "corner:address" in keys

    def test_hide_url_drops_only_the_address(self):
        keys = set(layers_by_key(hide_url=True))
        assert "corner:address" not in keys and "corner:clock" in keys

    def test_both_hidden_leaves_an_empty_frame(self):
        assert compute_layers(state(hide_clock=True, hide_url=True)).layers == ()

    def test_the_corners_never_fade_while_listed_and_sit_over_the_screens(self):
        corners = layers_by_key()
        assert all(layer.z == Z_CORNERS for layer in corners.values())
        assert Z_CORNERS > Z_SCREEN

    def test_the_frame_is_not_animating_on_its_own(self):
        assert compute_layers(state()).animating is False


@pytest.mark.parametrize("scale", [1.0, 2.0])
@pytest.mark.parametrize("margin", [0, 16, 40])
class TestCornerPlacement:
    def test_clock_pill_sits_in_the_bottom_left_corner(self, margin, scale):
        pill, text = layers_by_key(overlay_margin=margin, overlay_scale=scale)["corner:clock"].draw(
            1.0
        )
        x, y, w, h = pill_box(pill)
        px = 52 * scale
        assert x == margin
        assert y + h == pytest.approx(1080 - margin)
        assert h == pytest.approx(px * 1.15)
        assert w == pytest.approx(text_width("9:42 PM", px, BOLD) + 2 * 12 * scale, abs=0.01)
        # A 1.15 line box centres libass's 1.2 line, so the text starts (1.15 - 1.2) x px / 2 up.
        assert text_at(text) == (
            pytest.approx(x + 12 * scale),
            pytest.approx(y + (1.15 - 1.2) * px / 2, abs=0.01),
        )
        assert font_size(text) == pytest.approx(px * 1.2)

    def test_address_pill_sits_in_the_bottom_right_corner(self, margin, scale):
        pill, label, url = layers_by_key(overlay_margin=margin, overlay_scale=scale)[
            "corner:address"
        ].draw(1.0)
        x, y, w, h = pill_box(pill)
        px = 34 * scale
        label_w = text_width("Add a song", px, BOLD)
        assert x + w == pytest.approx(1920 - margin, abs=0.01)
        assert y + h == pytest.approx(1080 - margin)
        assert h == pytest.approx(2 * 2 * scale + px * 1.2)
        assert w == pytest.approx(
            24 * scale + label_w + 14 * scale + text_width(URL, px, REGULAR), abs=0.01
        )
        assert text_at(label)[0] == pytest.approx(x + 12 * scale, abs=0.01)
        assert text_at(url)[0] == pytest.approx(x + 12 * scale + label_w + 14 * scale, abs=0.01)
        assert text_at(label)[1] == text_at(url)[1] == pytest.approx(y + 2 * scale, abs=0.01)

    def test_the_margin_is_not_scaled_but_the_qr_is(self, margin, scale):
        _, x, y, side = qr_code(state(overlay_margin=margin, overlay_scale=scale))
        assert (x, y) == (margin, margin)
        assert side == 180 * scale


class TestCornerLook:
    def test_texts_and_pills_follow_the_boards(self):
        clock = layers_by_key()["corner:clock"].draw(1.0)
        pill, label, url = layers_by_key()["corner:address"].draw(1.0)
        assert "\\1a&H99&" in pill  # 40% black
        assert "\\fnLato\\b1" in clock[1] and "\\c&HFFFFFF&" in clock[1]  # Bold white
        assert "\\fnLato\\b1" in label and "\\c&HFFFFFF&" in label
        assert "\\fnLato\\b0" in url and "\\c&H9CBC1A&" in url  # Regular teal #1abc9c
        assert url.endswith(URL)

    def test_a_fading_corner_multiplies_its_opacity_into_every_alpha(self):
        pill, label, url = layers_by_key()["corner:address"].draw(0.5)
        assert "\\1a&HCC&" in pill  # 40% x 50% = 20%
        assert "\\1a&H80&" in label and "\\1a&H80&" in url

    def test_a_url_too_long_for_the_room_beside_the_clock_is_cut(self):
        long_url = "http://karaoke-livingroom.local:5555"
        clock, _ = layers_by_key(server_url=long_url, overlay_scale=2.0)["corner:clock"].draw(1.0)
        pill, _, url = layers_by_key(server_url=long_url, overlay_scale=2.0)["corner:address"].draw(
            1.0
        )
        clock_x, _, clock_w, _ = pill_box(clock)
        assert url.endswith(ELLIPSIS)
        assert pill_box(pill)[0] >= clock_x + clock_w + 16 * 2.0 - 0.01

    def test_with_the_clock_hidden_the_url_gets_the_whole_width(self):
        long_url = "http://karaoke-livingroom.local:5555"
        _, _, url = layers_by_key(server_url=long_url, overlay_scale=2.0, hide_clock=True)[
            "corner:address"
        ].draw(1.0)
        assert url.endswith(long_url)

    def test_the_url_is_escaped(self):
        _, _, url = layers_by_key(server_url="http://x/{evil}")["corner:address"].draw(1.0)
        assert url.endswith("http://x/(evil)")


class TestQrCode:
    @pytest.mark.parametrize(
        ("screen_h", "margin", "scale", "expected"),
        [
            (1080, 16, 1.0, (16, 16, 180)),
            (2160, 16, 1.0, (32, 32, 360)),
            (1080, 16, 2.0, (16, 16, 360)),
            (2160, 40, 0.5, (80, 80, 180)),
            (1080, 0, 1.0, (0, 0, 180)),
            (720, 16, 1.0, (11, 11, 120)),
        ],
    )
    def test_canvas_units_become_screen_pixels(self, screen_h, margin, scale, expected):
        placed = qr_code(state(screen_h=screen_h, overlay_margin=margin, overlay_scale=scale))
        assert placed == (URL, *expected)

    def test_none_when_the_url_is_hidden(self):
        assert qr_code(state(hide_url=True)) is None


class TestBlackLayer:
    """The black a song fades through: out at its end or a skip, in at its start."""

    CORNERS = {"corner:clock", "corner:address"}

    @staticmethod
    def playing(position=100.0, duration=200.0, hide_now_playing=False, **timeline) -> OverlayState:
        """A song well into its play, with ``timeline`` fields overriding the snapshot's."""
        song = NowSong("Song", "Artist", "Mina", 0, False, 0.0, position, duration)
        fields = dict(started=True, since_start=50.0, play_s=50.0) | timeline
        return state(
            song=song, hide_now_playing=hide_now_playing, timeline=TimelineSnapshot(**fields)
        )

    @staticmethod
    def level(st: OverlayState) -> float:
        """How black the frame is, 0-1: the black layer's opacity, 0 when it is not listed."""
        layer = next((l for l in compute_layers(st).layers if l.key == "black"), None)
        if layer is None:
            return 0.0
        alpha = int(re.search(r"\\1a&H([0-9A-F]{2})&", layer.draw(1.0)[0]).group(1), 16)
        return 1 - alpha / 255

    def test_no_black_in_the_middle_of_a_song_or_on_the_inter_song_screen(self):
        assert self.level(self.playing()) == 0
        assert self.level(state(mode=ScreenMode.IDLE)) == 0
        assert compute_layers(self.playing()).animating is False

    @pytest.mark.parametrize(
        ("time_left", "expected"),
        [(2.0, 0), (1.0, 0), (0.75, 0.25), (0.5, 0.5), (0.25, 0.75), (0.0, 1), (-0.3, 1)],
    )
    def test_a_song_that_plays_to_its_end_fades_to_black_over_its_last_second(
        self, time_left, expected
    ):
        st = self.playing(position=200.0 - time_left)
        assert self.level(st) == pytest.approx(expected, abs=0.003)

    def test_a_song_of_unknown_length_never_fades(self):
        assert self.level(self.playing(position=500.0, duration=0.0)) == 0

    def test_the_fade_to_the_end_wants_frames_a_little_before_it_starts_and_until_it_is_over(self):
        assert compute_layers(self.playing(position=198.5)).animating is False  # 1.5 s left
        assert compute_layers(self.playing(position=198.8)).animating is True  # 1.2 s left
        assert compute_layers(self.playing(position=199.5)).animating is True

    def test_a_skip_fades_to_black_over_a_second_then_holds(self):
        def skipping(since_ending):
            return self.playing(since_ending=since_ending)

        assert self.level(skipping(0.5)) == pytest.approx(0.5, abs=0.003)
        assert compute_layers(skipping(0.5)).animating is True
        for held in (1.0, 1.7):
            assert self.level(skipping(held)) == 1
            assert compute_layers(skipping(held)).animating is False

    def test_a_skip_holds_black_after_the_song_is_gone_until_the_timeline_clears(self):
        # end_song resets the now-playing state, so the mode is idle for a moment before the
        # placeholder has replaced the video.
        st = state(mode=ScreenMode.IDLE, timeline=TimelineSnapshot(since_ending=1.2))
        assert self.level(st) == 1

    def test_the_screen_is_black_while_the_song_loads(self):
        before_the_pop = state(mode=ScreenMode.IDLE, timeline=TimelineSnapshot(starting=True))
        loading = self.playing(started=False, since_start=0.0, play_s=0.0, starting=True)
        assert self.level(before_the_pop) == self.level(loading) == 1

    @pytest.mark.parametrize(
        ("since_start", "expected"), [(0.0, 1), (0.25, 0.75), (0.5, 0.5), (0.75, 0.25), (1.0, 0)]
    )
    def test_the_video_fades_in_from_black_over_the_first_second(self, since_start, expected):
        st = self.playing(position=since_start, since_start=since_start, play_s=since_start)
        assert self.level(st) == pytest.approx(expected, abs=0.003)
        assert compute_layers(st).animating is (since_start < 1.0)

    def test_it_moves_in_twentieths_one_per_frame(self):
        for hundredths in range(101):
            level = self.level(self.playing(since_start=hundredths / 100))
            assert abs(level * 20 - round(level * 20)) < 0.05

    def test_it_is_a_full_screen_rect_that_never_fades_and_sits_under_everything(self):
        layer = next(
            l for l in compute_layers(self.playing(since_ending=0.5)).layers if l.key == "black"
        )
        assert (layer.z, layer.fade_s) == (Z_BLACK, 0)
        assert Z_BLACK < Z_SCREEN < Z_CORNERS
        (event,) = layer.draw(1.0)
        assert pill_box(event) == (0, 0, 1920, 1080)

    def test_it_follows_the_fade_the_animator_gives_it(self):
        layer = next(
            l for l in compute_layers(self.playing(since_ending=0.5)).layers if l.key == "black"
        )
        half = re.search(r"\\1a&H([0-9A-F]{2})&", layer.draw(0.5)[0]).group(1)
        assert int(half, 16) == round((1 - 0.25) * 255)

    def test_the_corners_stay_up_through_the_black(self):
        keys = {l.key for l in compute_layers(self.playing(since_ending=0.5)).layers}
        assert self.CORNERS < keys

    def test_hiding_the_cards_does_not_hide_the_black(self):
        assert self.level(self.playing(since_ending=0.5, hide_now_playing=True)) > 0

    def skipped_at(self, position: float, since_start: float = 50.0) -> list[float]:
        """The black level every 50 ms for 1.25 s from a skip made at ``position``."""
        return [
            self.level(self.playing(position + t, since_start=since_start + t, since_ending=t))
            for t in (step * 0.05 for step in range(25))
        ]

    @pytest.mark.parametrize(
        ("at_skip", "first"),
        [
            (dict(position=0.3, since_start=0.3), 0.7),  # the video still fading in
            (dict(position=199.8), 0.8),  # the song playing out its last fade
        ],
    )
    def test_a_skip_during_another_fade_darkens_on_from_where_it_was(self, at_skip, first):
        levels = self.skipped_at(**at_skip)

        assert levels[0] == pytest.approx(first, abs=0.003)
        assert levels == sorted(levels)  # never lighter, so the video never flashes back
        assert levels[-1] == 1

    def test_a_skip_during_the_load_stays_black_once_the_song_has_started(self):
        # Skipped 0.2 s before the load finished: started 0.2 s after since_ending began.
        for t in (0.2, 0.3, 0.6, 1.0):
            st = self.playing(position=t - 0.2, since_start=t - 0.2, since_ending=t)
            assert self.level(st) == 1

    def test_a_paused_song_near_its_end_wants_no_fast_frames(self):
        paused = self.playing(position=199.5)
        paused = dataclasses.replace(paused, mode=ScreenMode.PAUSED)
        assert self.level(paused) == pytest.approx(0.5, abs=0.003)
        assert compute_layers(paused).animating is False

    def test_a_song_past_its_end_wants_no_fast_frames(self):
        st = self.playing(position=200.4)
        assert self.level(st) == 1
        assert compute_layers(st).animating is False


class TestWhileTheSongStarts:
    """From the countdown running out to the song playing, the screen is black and the corners."""

    UP_NEXT = NextSong("a.mp4:Mina", "Mina", "Song", "Artist")

    @staticmethod
    def keys(**overrides) -> set[str]:
        return {l.key for l in compute_layers(state(mode=ScreenMode.IDLE, **overrides)).layers}

    @pytest.mark.parametrize("queue", [QueueView(up_next=UP_NEXT), QueueView()])
    def test_the_inter_song_screen_is_not_listed(self, queue):
        starting = TimelineSnapshot(starting=True)
        keys = self.keys(queue=queue, timeline=starting)
        assert keys == {"black", "corner:clock", "corner:address"}

    @pytest.mark.parametrize("queue", [QueueView(up_next=UP_NEXT), QueueView()])
    def test_before_it_the_inter_song_screen_is_listed(self, queue):
        assert any(key.startswith("inter:") for key in self.keys(queue=queue))


WIFI = "WIFI:T:WPA;S:Home;P:s3cret;;"


class TestWifiTurns:
    """Two codes in one place, each under a label that says which it is."""

    def test_the_qr_is_whichever_codes_turn_it_is(self):
        assert qr_code(state(wifi_qr=WIFI, wifi_turn=True))[0] == WIFI
        assert qr_code(state(wifi_qr=WIFI, wifi_turn=False))[0] == URL

    @pytest.mark.parametrize(
        ("wifi_turn", "words"),
        [(True, ("Join Wi-Fi", "Add a song")), (False, ("Add a song", "Join Wi-Fi"))],
    )
    def test_the_top_box_names_the_code_that_is_up(self, wifi_turn, words):
        events = layers_by_key(wifi_qr=WIFI, wifi_turn=wifi_turn)["corner:step"].draw(1.0)
        top_box, top, low_box, low = events
        assert (top.split("}")[-1], low.split("}")[-1]) == words
        assert "\\c&HFFFFFF&" in top_box and "\\1a&H00&" in top_box  # solid white
        assert "\\c&H000000&" in top and "\\1a&H00&" in top  # black words
        assert "\\c&H000000&" in low_box and "\\1a&H99&" in low_box  # 40% black
        assert "\\c&HFFFFFF&" in low and "\\1a&H4D&" in low  # 70% white words
        assert not any("Home" in event or "s3cret" in event for event in events)

    def test_the_words_dissolve_while_the_boxes_stay_solid(self):
        steps = layers_by_key(wifi_qr=WIFI, wifi_turn=True, swap_mix=0.25)["corner:step"]
        top_box, old_top, new_top, low_box, old_low, new_low = steps.draw(1.0)
        assert "\\1a&H00&" in top_box and "\\1a&H99&" in low_box
        assert old_top.endswith("Add a song") and new_top.endswith("Join Wi-Fi")
        assert old_low.endswith("Join Wi-Fi") and new_low.endswith("Add a song")
        assert "\\1a&H40&" in old_top and "\\1a&HBF&" in new_top  # 75% and 25%

    @pytest.mark.parametrize("margin", [0, 16, 40])
    def test_two_boxes_under_the_code(self, margin):
        events = layers_by_key(wifi_qr=WIFI, overlay_margin=margin)["corner:step"].draw(1.0)
        top, low = pill_box(events[0]), pill_box(events[2])
        assert top == (margin, margin + 180 + 4, 180, 28)
        assert low == (margin, margin + 180 + 4 + 28 + 2, 180, 28)

    def test_at_the_default_margin_they_end_above_the_column_between_songs(self):
        _, y, _, h = pill_box(layers_by_key(wifi_qr=WIFI)["corner:step"].draw(1.0)[2])
        assert y + h <= 260

    def test_the_labels_scale_with_the_overlay(self):
        events = layers_by_key(wifi_qr=WIFI, overlay_scale=2.0)["corner:step"].draw(1.0)
        assert pill_box(events[0]) == (16, 16 + 360 + 8, 360, 56)
        assert pill_box(events[2]) == (16, 16 + 360 + 8 + 56 + 4, 360, 56)
        assert font_size(events[1]) == pytest.approx(48 * 1.2)

    def test_the_boxes_leave_room_for_their_words(self):
        for label in ("Join Wi-Fi", "Add a song"):
            assert text_width(label, 24, BOLD) < 180

    def test_no_label_for_a_lone_code(self):
        assert "corner:step" not in layers_by_key()

    def test_hiding_the_url_hides_both_codes_and_the_label(self):
        assert "corner:step" not in layers_by_key(wifi_qr=WIFI, wifi_turn=True, hide_url=True)
        assert qr_code(state(wifi_qr=WIFI, wifi_turn=True, hide_url=True)) is None
