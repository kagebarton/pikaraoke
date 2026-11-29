"""The ASS drawing kit for the TV screens: colours, escaping, text events and vector shapes."""

import re

import pytest

from pikaraoke.lib.tv import draw


def _points(path: str) -> list[tuple[float, float]]:
    """The end point of every segment, in order (a bezier's control points are skipped)."""
    points = []
    for cmd, args in re.findall(r"([mlb])((?:\s+-?[\d.]+)+)", path):
        nums = [float(n) for n in args.split()]
        pairs = list(zip(nums[0::2], nums[1::2]))
        points.extend(pairs[2::3] if cmd == "b" else pairs)
    return points


def _signed_area(path: str) -> float:
    """Shoelace area of the path's end points: the sign says which way it winds on screen."""
    pts = _points(path)
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1])) / 2


def _subpaths(path: str) -> list[str]:
    return ["m " + part.strip() for part in path.split("m ")[1:]]


class TestColourAndAlpha:
    def test_colour_is_blue_first(self):
        assert draw.ass_color("#2ecc71") == "&H71CC2E&"
        assert draw.ass_color("1abc9c") == "&H9CBC1A&"

    @pytest.mark.parametrize(
        ("opacity", "expected"),
        [
            (1.0, "&H00&"),
            (0.0, "&HFF&"),
            (0.7, "&H4D&"),
            # A 70% black panel faded to half: opacities multiply, so it comes out at 35%.
            (0.7 * 0.5, "&HA6&"),
            (1.4, "&H00&"),
            (-0.2, "&HFF&"),
        ],
    )
    def test_alpha_counts_transparency(self, opacity, expected):
        assert draw.ass_alpha(opacity) == expected


class TestEscape:
    def test_override_delimiters_cannot_survive(self):
        escaped = draw.ass_escape("A {\\an1} B\\N C")
        assert "{" not in escaped and "}" not in escaped and "\\" not in escaped

    def test_newlines_become_spaces(self):
        # A newline would start a new event in the one string the overlay is sent as.
        assert draw.ass_escape("Ann\nLee\r\nSmith\r") == "Ann Lee  Smith "

    def test_plain_text_is_untouched(self):
        assert draw.ass_escape("Beyoncé - Halo (2008)") == "Beyoncé - Halo (2008)"


class TestTextEvent:
    def test_tags_and_position(self):
        event = draw.text_event(
            10,
            20,
            "Hi",
            px=36,
            color="#f1b70e",
            weight=900,
            opacity=0.5,
            spacing=-1,
            line_height=1.1,
        )
        # fs is px x 1.2; a 1.1 line box sits (1.2 - 1.1) x px / 2 above where 1.2 would.
        assert event == (
            "{\\an7\\pos(10,18.2)\\q2\\fnLato Black\\b0\\fs43.2\\fsp-1\\bord0\\shad0"
            "\\c&H0EB7F1&\\1a&H80&}Hi"
        )

    @pytest.mark.parametrize(
        ("weight", "tags"),
        [(400, "\\fnLato\\b0"), (700, "\\fnLato\\b1"), (900, "\\fnLato Black\\b0")],
    )
    def test_weight_selects_the_bundled_file(self, weight, tags):
        assert tags in draw.text_event(0, 0, "x", px=30, color="#ffffff", weight=weight)

    def test_text_is_escaped(self):
        event = draw.text_event(0, 0, "{\\b1}Bob\nSmith", px=30, color="#ffffff")
        assert event.endswith("}(⧵b1)Bob Smith")
        assert event.count("{") == 1

    def test_default_line_height_has_no_offset(self):
        assert "\\pos(5,7)" in draw.text_event(5, 7, "x", px=30, color="#ffffff")

    def test_clip_only_when_given_and_before_the_text(self):
        assert "\\clip" not in draw.text_event(0, 0, "x", px=30, color="#ffffff")
        clipped = draw.text_event(0, 0, "x", px=30, color="#ffffff", clip="m 1 1 l 2 2")
        assert clipped.endswith("\\clip(m 1 1 l 2 2)}x")


class TestShapeEvent:
    def test_fill_and_alpha(self):
        event = draw.shape_event(5, 6, "m 0 0 l 1 1", "#000000", opacity=0.35)
        assert event == "{\\an7\\pos(5,6)\\bord0\\shad0\\c&H000000&\\1a&HA6&\\p1}m 0 0 l 1 1"

    def test_clip_only_when_given(self):
        assert "\\clip" not in draw.shape_event(0, 0, "m 0 0", "#ffffff")
        clipped = draw.shape_event(0, 0, "m 0 0", "#ffffff", clip="m 1 1")
        assert "\\clip(m 1 1)\\p1}" in clipped


class TestRoundedRect:
    def test_spans_exactly_the_box(self):
        pts = _points(draw.rrect_path(100, 50, 10, dx=7, dy=3))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        assert (min(xs), max(xs), min(ys), max(ys)) == (7, 107, 3, 53)

    def test_radius_cannot_pass_half_the_short_side(self):
        pill = draw.rrect_path(100, 20, 99)
        assert draw.rrect_path(100, 20, 10) == pill

    def test_reverse_winds_the_other_way(self):
        forward = _signed_area(draw.rrect_path(100, 50, 10))
        backward = _signed_area(draw.rrect_path(100, 50, 10, reverse=True))
        assert forward > 0 > backward
        assert forward == pytest.approx(-backward)


class TestRing:
    def test_inner_path_cuts_a_hole_inset_by_the_thickness(self):
        outer, inner = _subpaths(draw.ring_path(100, 50, 14, 3))
        assert _signed_area(outer) > 0 > _signed_area(inner)
        xs, ys = zip(*_points(inner))
        assert (min(xs), max(xs), min(ys), max(ys)) == (3, 97, 3, 47)

    def test_it_can_start_away_from_the_origin(self):
        pts = _points(draw.ring_path(100, 50, 14, 3, dx=20, dy=10))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        assert (min(xs), max(xs), min(ys), max(ys)) == (20, 120, 10, 60)

    def test_thick_border_keeps_a_valid_inner_radius(self):
        # r < t would make a negative inner radius; it must clamp to square corners.
        _, inner = _subpaths(draw.ring_path(100, 50, 2, 6))
        assert "-" not in inner


class TestDashedRing:
    def test_has_corners_and_dashes(self):
        subpaths = _subpaths(draw.dashed_ring_path(100, 50, 10, 2))
        assert len(subpaths) > 4  # four solid corners, then the dashes
        for sub in subpaths:
            assert _signed_area(sub) != 0  # every piece is a filled shape

    def test_dashes_end_flush_against_the_corners(self):
        dashes = draw._dashes(10, 80, 6, 5)
        assert dashes[0][0] == 10
        last_start, last_size = dashes[-1]
        assert last_start + last_size == pytest.approx(90)
        gaps = [b[0] - (a[0] + a[1]) for a, b in zip(dashes, dashes[1:])]
        assert gaps == pytest.approx([5.0] * len(gaps))

    def test_dash_count_is_whole_and_sizes_stay_near_the_request(self):
        for length in (30, 80, 212, 640):
            dashes = draw._dashes(0, length, 6, 5)
            assert all(4 < size < 8 for _, size in dashes), length

    def test_a_run_shorter_than_one_dash_is_one_dash(self):
        assert draw._dashes(4, 3, 6, 5) == [(4, 3)]
        assert draw._dashes(4, 0, 6, 5) == []

    def test_stays_inside_the_box(self):
        pts = _points(draw.dashed_ring_path(100, 50, 10, 2))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        assert min(xs) >= 0 and max(xs) <= 100 and min(ys) >= 0 and max(ys) <= 50
        assert re.fullmatch(r"[mlb\d. -]+", draw.dashed_ring_path(100, 50, 10, 2))


class TestMic:
    def test_every_piece_but_the_hole_winds_the_same_way_so_they_join(self):
        pieces = _subpaths(draw.mic_path(24))
        windings = [_signed_area(piece) for piece in pieces]
        assert len(pieces) == 6  # capsule outer and hole, cup, two caps, stem
        assert sorted(w < 0 for w in windings) == [False] * 5 + [True]  # only the hole is reversed

    @pytest.mark.parametrize("size", [24, 52, 104])
    def test_it_fills_the_box_the_boards_svg_does_and_no_more(self, size):
        pts = _points(draw.mic_path(size))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        k = size / 24
        # The capsule starts 0.9 down, the stem ends 1.1 past 22, and the cup's caps reach 3.9 across.
        assert min(ys) == pytest.approx(0.9 * k, abs=0.01 * k)
        assert max(ys) == pytest.approx(23.1 * k, abs=0.01 * k)
        assert min(xs) == pytest.approx(3.9 * k, abs=0.01 * k)
        assert max(xs) == pytest.approx(20.1 * k, abs=0.01 * k)

    def test_it_is_centred_on_the_boxs_middle_line(self):
        pts = _points(draw.mic_path(24))
        xs = [p[0] for p in pts]
        assert (min(xs) + max(xs)) / 2 == pytest.approx(12)


class TestLogo:
    def test_two_events_amber_then_teal(self):
        amber, teal = draw.logo_events(10, 20, 200, 4)
        assert "\\c&H0EB7F1&" in amber and "\\c&H9CBC1A&" in teal
        assert "\\pos(10,20)" in amber and "\\pos(10,20)" in teal

    @pytest.mark.parametrize(("bars", "size"), [(4, 52), (5, 240)])
    def test_each_colour_has_a_rounded_bar_per_column_inside_the_box(self, bars, size):
        for event in draw.logo_events(0, 0, size, bars):
            path = event.split("\\p1}")[1]
            assert len(_subpaths(path)) == bars
            pts = _points(path)
            assert min(p[0] for p in pts) >= 0 and max(p[0] for p in pts) <= size
            assert min(p[1] for p in pts) >= 0 and max(p[1] for p in pts) <= size

    def test_the_big_mark_has_one_more_bar_than_the_footers(self):
        four = draw.logo_events(0, 0, 100, 4)
        five = draw.logo_events(0, 0, 100, 5)
        assert [e.count("m ") for e in four] == [4, 4]
        assert [e.count("m ") for e in five] == [5, 5]

    def test_opacity_reaches_both_colours(self):
        assert all("\\1a&H80&" in e for e in draw.logo_events(0, 0, 52, 4, 0.5))
