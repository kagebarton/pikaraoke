"""The TV screens as layers: which layers a state wants, and where the corners sit."""

import re

import pytest

from pikaraoke.lib.tv.layer import Z_CORNERS, Z_SCREEN
from pikaraoke.lib.tv.screens import compute_layers, qr_placement
from pikaraoke.lib.tv.state import OverlayState, ScreenMode
from pikaraoke.lib.tv.text_fit import ELLIPSIS, text_width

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
        x, y, side = qr_placement(state(overlay_margin=margin, overlay_scale=scale))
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


class TestQrPlacement:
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
        placed = qr_placement(state(screen_h=screen_h, overlay_margin=margin, overlay_scale=scale))
        assert placed == expected

    def test_none_when_the_url_is_hidden(self):
        assert qr_placement(state(hide_url=True)) is None
