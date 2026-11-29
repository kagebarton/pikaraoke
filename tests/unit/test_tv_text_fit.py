"""The TV text measurer: widths from the bundled Lato files, cutting with an ellipsis, wrapping."""

import pytest

from pikaraoke.lib.tv.text_fit import (
    ELLIPSIS,
    WIDE_EM,
    fit,
    fit_pair,
    fit_tail,
    text_width,
    wrap,
)

REGULAR, BOLD, BLACK = 400, 700, 900


class TestTextWidth:
    def test_narrow_text_is_read_from_the_bundled_file(self):
        # Pillow's reading of Lato-Regular.ttf; libass's own box for the same string at the
        # same size is within a px or two (plan, Phase 1 check 2).
        assert text_width("Hamburgefonstiv", 100, REGULAR) == pytest.approx(759.7, abs=0.5)

    def test_scales_with_size(self):
        assert text_width("Hamburgefonstiv", 50, BLACK) * 2 == pytest.approx(
            text_width("Hamburgefonstiv", 100, BLACK)
        )

    def test_heavier_weights_are_wider(self):
        widths = [text_width("Hamburgefonstiv", 100, w) for w in (REGULAR, BOLD, BLACK)]
        assert widths == sorted(widths) and len(set(widths)) == 3

    @pytest.mark.parametrize("char", ["中", "한", "ひ", "Ａ"])
    def test_wide_characters_count_a_fixed_share_of_an_em(self, char):
        assert text_width(char, 36, BLACK) == pytest.approx(WIDE_EM * 36)
        assert text_width(char * 7, 36, BLACK) == pytest.approx(7 * WIDE_EM * 36)

    def test_wide_share_matches_the_fallback_fonts_size(self):
        # Noto Sans CJK sits in a 1.448 em line box under Lato's 1.2 (plan, Ruling 2026-11-28).
        assert WIDE_EM == pytest.approx(1.2 / 1.448, abs=0.005)

    def test_mixed_text_adds_the_two_kinds(self):
        mixed = text_width("Song 晴天 end", 30, REGULAR)
        parts = text_width("Song ", 30, REGULAR) + text_width(" end", 30, REGULAR)
        assert mixed == pytest.approx(parts + 2 * WIDE_EM * 30)

    def test_spacing_is_added_after_every_character_wide_or_not(self):
        plain = text_width("ab中", 10, REGULAR)
        assert text_width("ab中", 10, REGULAR, spacing=2) == pytest.approx(plain + 6)
        assert text_width("ab", 10, REGULAR, spacing=-1) == pytest.approx(
            text_width("ab", 10, REGULAR) - 2
        )

    def test_empty_text_has_no_width(self):
        assert text_width("", 36, BLACK) == 0


class TestFit:
    def test_text_that_fits_is_returned_whole(self):
        width = text_width("Rolling in the Deep", 36, BLACK)
        assert fit("Rolling in the Deep", width, 36, BLACK) == "Rolling in the Deep"

    def test_cut_text_ends_with_an_ellipsis_and_fits(self):
        text = "Don't Stop Believin' (Live at the Hollywood Bowl)"
        cut = fit(text, 400, 36, BLACK)
        assert cut.endswith(ELLIPSIS) and cut != text
        assert text_width(cut, 36, BLACK) <= 400

    def test_cut_is_as_long_as_it_can_be(self):
        text = "Don't Stop Believin' (Live at the Hollywood Bowl)"
        cut = fit(text, 400, 36, BLACK)
        longer = text[: len(cut)].rstrip() + ELLIPSIS  # one more character than the cut kept
        assert text_width(longer, 36, BLACK) > 400

    def test_no_space_is_left_before_the_ellipsis(self):
        # "Hello world" cut after "Hello " must not read "Hello …".
        cut = fit("Hello world", text_width("Hello w", 36, BLACK) + 1, 36, BLACK)
        assert cut == "Hello" + ELLIPSIS

    def test_wide_characters_are_cut_by_their_measured_width(self):
        text = "周杰倫" * 10
        cut = fit(text, 300, 36, BLACK)
        assert cut.endswith(ELLIPSIS)
        assert text_width(cut, 36, BLACK) <= 300
        assert text_width(text[: len(cut)] + ELLIPSIS, 36, BLACK) > 300

    def test_spacing_counts_toward_the_limit(self):
        text = "WIDE LETTER SPACING"
        wide = fit(text, 200, 28, BOLD, spacing=5)
        tight = fit(text, 200, 28, BOLD, spacing=0)
        assert len(wide) < len(tight)
        assert text_width(wide, 28, BOLD, 5) <= 200

    def test_nothing_fits_gives_the_bare_ellipsis(self):
        assert fit("anything", 1, 36, BLACK) == ELLIPSIS


class TestFitPair:
    """``first · rest`` on one line: the rest yields first."""

    def test_both_whole_when_they_fit(self):
        assert fit_pair("Halo", "Beyonce", 1000, 30, BOLD, REGULAR) == ("Halo", "Beyonce")

    def test_the_rest_is_cut_to_what_the_first_and_the_separator_leave(self):
        room = text_width("Halo · Bey", 30, REGULAR)
        first, rest = fit_pair("Halo", "Beyonce", room, 30, REGULAR, REGULAR)
        assert first == "Halo" and rest.endswith(ELLIPSIS)
        assert text_width(f"{first} · {rest}", 30, REGULAR) <= room + 0.5

    def test_the_rest_goes_when_not_even_an_ellipsis_fits_after_the_first(self):
        room = text_width("Halo · ", 30, REGULAR)
        assert fit_pair("Halo", "Beyonce", room, 30, REGULAR, REGULAR) == ("Halo", "")

    def test_a_first_too_long_for_the_line_is_cut_and_leaves_no_rest(self):
        first, rest = fit_pair("Bohemian Rhapsody", "Queen", 150, 30, BOLD, REGULAR)
        assert first.endswith(ELLIPSIS) and rest == ""

    def test_no_rest_is_the_first_alone(self):
        assert fit_pair("Halo", "", 1000, 30, BOLD, REGULAR) == ("Halo", "")


class TestFitTail:
    def test_cut_like_fit_when_an_ellipsis_fits(self):
        assert fit_tail("Bohemian Rhapsody", 150, 30, REGULAR) == fit(
            "Bohemian Rhapsody", 150, 30, REGULAR
        )

    def test_nothing_when_not_even_an_ellipsis_fits(self):
        assert fit_tail("Bohemian Rhapsody", 1, 30, REGULAR) == ""


class TestWrap:
    def test_short_text_stays_on_one_line(self):
        assert wrap("Rolling in the Deep", 800, 2, 76, BOLD) == ["Rolling in the Deep"]

    def test_breaks_at_spaces(self):
        lines = wrap("Don't Stop Believin' Live", 480, 2, 76, BOLD)
        assert len(lines) == 2
        assert " ".join(lines) == "Don't Stop Believin' Live"
        assert all(text_width(line, 76, BOLD) <= 480 for line in lines)

    def test_cuts_the_last_line_when_text_remains(self):
        text = "A very long song title that cannot possibly fit on two lines of this width"
        lines = wrap(text, 400, 2, 76, BOLD)
        assert len(lines) == 2
        assert not lines[0].endswith(ELLIPSIS)
        assert lines[1].endswith(ELLIPSIS)
        assert all(text_width(line, 76, BOLD) <= 400 for line in lines)

    def test_never_returns_more_lines_than_asked(self):
        for n in (1, 2, 3):
            assert len(wrap("word " * 60, 300, n, 36, BLACK)) == n

    def test_breaks_between_wide_characters(self):
        # No spaces anywhere: ten characters fit a line, so 35 fill three lines and cut the third.
        limit = 10 * WIDE_EM * 36 + 1
        lines = wrap("中" * 35, limit, 3, 36, BLACK)
        assert lines[:2] == ["中" * 10, "中" * 10]
        assert lines[2].endswith(ELLIPSIS)
        assert text_width(lines[2], 36, BLACK) <= limit

    def test_wide_text_that_fits_is_not_cut(self):
        limit = 10 * WIDE_EM * 36 + 1
        assert wrap("中" * 30, limit, 3, 36, BLACK) == ["中" * 10] * 3

    def test_a_word_longer_than_a_line_is_cut_where_it_stands(self):
        lines = wrap("Supercalifragilisticexpialidocious is long", 150, 2, 36, BLACK)
        assert lines[0].endswith(ELLIPSIS)
        assert text_width(lines[0], 36, BLACK) <= 150
        assert lines[1] == "is long"

    def test_a_long_word_after_a_short_one_starts_the_next_line(self):
        lines = wrap("Hi Supercalifragilisticexpialidocious", 200, 3, 36, BLACK)
        assert lines[0] == "Hi"
        assert lines[1].endswith(ELLIPSIS)

    def test_extra_spaces_do_not_widen_the_text(self):
        assert wrap("a   b", 500, 2, 36, BLACK) == ["a b"]
