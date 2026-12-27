"""Song Info's alignment timeline on a phone: the filters, the taps and the bar that stays put."""

from __future__ import annotations

from typing import Any, Callable
from urllib.parse import quote

import pytest

from pikaraoke.lib.alignment_capture import SCHEMA_VERSION
from tests.browser.conftest import Phone

LINES = 40
LENGTH_S = 200.0
REALIGNED = (3, 30)
GUESSED = tuple(i for i in range(LINES) if i not in REALIGNED)


def bundle() -> dict:
    """Line ``i`` runs from 5 * i to 5 * i + 3 s, and every one is guessed or re-aligned."""
    lines = ["zim zam flub blip"] * LINES
    return {
        "schema_version": SCHEMA_VERSION,
        "captured_at": "2026-10-19T18:03:52+00:00",
        "lyrics": {"origin": "srt", "lines": lines, "align_lines": lines},
        "pipeline_decisions": {"method_used": "cue_align"},
        "joint_stats": {
            "repace": {
                "n_repaced": len(GUESSED),
                "repaced_line_ids": list(GUESSED),
                "n_realigned": len(REALIGNED),
                "realigned_line_ids": list(REALIGNED),
                "n_guessed_words": 0,
                "guessed_word_line_ids": [],
            }
        },
        "output_line_timings": [
            {"line_id": i, "start": 5.0 * i, "end": 5.0 * i + 3, "n_words": 4} for i in range(LINES)
        ],
        "output_summary": {"line_count": LINES, "lines_with_words": LINES},
        "media_duration_s": LENGTH_S,
    }


@pytest.fixture
def song_info(open_phone, server) -> Callable[..., Phone]:
    """Open the Alignment tab of a song, by default one whose lines run off the screen."""

    def open_tab(song_bundle: dict | None = None) -> Phone:
        phone = open_phone()
        song = server.command("bundle", bundle=song_bundle or bundle())["song"]
        phone.page.goto(f"/song_info?song={quote(song)}")
        phone.page.locator('.si-tabs li[data-tab="alignment"]').click()
        return phone

    return open_tab


def times(phone: Phone) -> list[str]:
    """The start times of the lines listed."""
    return phone.page.locator(".tl-row:visible .tl-time").all_inner_texts()


def marked(phone: Phone) -> list[str]:
    return phone.page.locator(".tl-row.is-marked .tl-time").all_inner_texts()


def box(phone: Phone, selector: str) -> dict[str, Any]:
    return phone.page.locator(selector).bounding_box()


def test_the_tab_opens_on_the_guessed_lines_and_each_button_adds_or_takes_its_own(song_info):
    phone = song_info()
    guessed = phone.page.get_by_role("button", name=f"Guessed {len(GUESSED)}")
    realigned = phone.page.get_by_role("button", name=f"Re-aligned {len(REALIGNED)}")

    assert len(times(phone)) == len(GUESSED) and "0:15" not in times(phone)
    assert phone.page.locator(".tl-mark:visible").count() == len(GUESSED)

    realigned.click()
    assert len(times(phone)) == LINES
    assert realigned.get_attribute("aria-pressed") == "true"

    guessed.click()
    assert times(phone) == ["0:15", "2:30"]
    assert phone.page.locator(".tl-mark:visible").count() == len(REALIGNED)

    realigned.click()
    assert times(phone) == []
    assert phone.page.get_by_text("Pick Guessed or Re-aligned").is_visible()


def tap_bar(phone: Phone, seconds: float) -> None:
    """Tap the bar at ``seconds``, wherever the page's scroll has left it."""
    height = box(phone, ".tl-tap")["height"]
    phone.page.locator(".tl-tap").click(position={"x": 30, "y": height * seconds / LENGTH_S})


def test_a_tap_on_the_bar_goes_to_the_nearest_line_listed(song_info):
    phone = song_info()

    # 0:15 is a re-aligned line, not listed, so the tap there takes the line before it.
    tap_bar(phone, 14.5)
    assert marked(phone) == ["0:10"]

    tap_bar(phone, 152)
    assert marked(phone) == ["2:35"]  # 2:30 is re-aligned
    row = box(phone, ".tl-row.is-marked")
    assert 0 <= row["y"] and row["y"] + row["height"] <= 844
    assert phone.page.locator(".tl-ring").is_visible()


def test_a_tap_low_on_a_long_mark_takes_that_line_and_not_the_next(song_info):
    long_then_short = bundle()
    long_then_short["output_line_timings"] = [
        {"line_id": 0, "start": 10.0, "end": 20.0, "n_words": 4},
        {"line_id": 1, "start": 21.0, "end": 24.0, "n_words": 4},
    ]
    phone = song_info(long_then_short)

    tap_bar(phone, 17)

    assert marked(phone) == ["0:10"]


def test_a_tap_on_a_line_outlines_it_on_the_bar(song_info):
    phone = song_info()
    assert not phone.page.locator(".tl-ring").is_visible()

    phone.page.locator(".tl-row:visible").nth(1).click()

    bar, ring = box(phone, ".tl-bar"), box(phone, ".tl-ring")
    assert marked(phone) == ["0:05"]
    assert ring["y"] == pytest.approx(bar["y"] + bar["height"] * 5 / LENGTH_S - 3, abs=1.5)


def test_the_bar_stays_on_screen_and_shows_which_lines_are_on_it(song_info):
    phone = song_info()
    phone.page.locator(".tl-range").wait_for()
    below = "box => box.getBoundingClientRect().top - box.parentNode.getBoundingClientRect().top"
    at_first = phone.page.locator(".tl-range").evaluate(below)

    phone.page.locator(".tl-row:visible").nth(25).scroll_into_view_if_needed()
    phone.page.evaluate("window.scrollBy(0, 200)")

    nav, bar = box(phone, ".navbar"), box(phone, ".tl-bar")
    assert bar["y"] >= nav["y"] + nav["height"] and bar["y"] + bar["height"] <= 844
    phone.page.wait_for_function(
        f"y => ({below})(document.querySelector('.tl-range')) > y", arg=at_first
    )


def test_the_timeline_works_on_a_page_reached_without_a_reload(open_phone, server):
    phone = open_phone()
    song = server.command("bundle", bundle=bundle())["song"]
    phone.page.evaluate(
        "url => $('<a id=\"to-song\">song</a>').attr('href', url).appendTo('.box').get(0).click()",
        f"/song_info?song={quote(song)}",
    )
    phone.page.locator('.si-tabs li[data-tab="alignment"]').click()

    phone.page.locator(".tl-row:visible").first.click()

    assert marked(phone) == ["0:00"]
    assert phone.sent("/static/song-timeline.js")
