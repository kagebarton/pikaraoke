"""The Add playlist page's Find official: swapping a video for an official upload."""

from __future__ import annotations

from typing import Any, Callable

import pytest

from tests.browser.conftest import INSTALL, Phone

expect = pytest.importorskip("playwright.sync_api", reason=INSTALL).expect

PAGE = "/library/playlist?url=https://www.youtube.com/playlist?list=PLparty"
# The titles of server.PLAYLIST_VIDEOS: only the first has official uploads to find
WATERLOO, PARTY_MIX = "ABBA - Waterloo (lyrics)", "Summer party mix 2019"
UPLOAD = "ABBA - Waterloo (Official Music Video)"


@pytest.fixture
def playlist_page(open_phone) -> Callable[[], Phone]:
    """The page with its playlist checked."""

    def open_page() -> Phone:
        phone = open_phone(PAGE)
        expect(phone.page.locator(".pl-item")).to_have_count(2)
        return phone

    return open_page


def row(phone: Phone, index: int = 0) -> Any:
    """A video's row, by its place in the playlist: a swap changes its title."""
    return phone.page.locator(".pl-item").nth(index)


def title(phone: Phone) -> Any:
    return row(phone).locator(".sr-title")


def use_upload(phone: Phone) -> None:
    row(phone).locator(".pl-find").tap()
    row(phone).locator(".pl-up", has_text=UPLOAD).locator(".pl-use").tap()


@pytest.mark.parametrize("ticked", [True, False], ids=["ticked", "left out"])
def test_use_swaps_the_row_and_undo_restores_it(playlist_page, ticked):
    phone = playlist_page()
    box = row(phone).locator(".pl-pick input")
    box.set_checked(ticked)

    use_upload(phone)
    expect(title(phone)).to_have_text(UPLOAD)
    expect(box).to_be_checked()

    row(phone).get_by_role("button", name="Undo").tap()
    expect(title(phone)).to_have_text(WATERLOO)
    expect(box).to_be_checked(checked=ticked)


def test_skip_leaves_the_video_out(playlist_page):
    phone = playlist_page()
    row(phone).locator(".pl-find").tap()

    row(phone).locator(".pl-skip").tap()

    expect(row(phone).locator(".pl-pick input")).not_to_be_checked()
    expect(row(phone).locator(".pl-ups")).to_have_count(0)
    expect(phone.page.locator("#pl-go")).to_have_text("Download 1")


def test_a_search_that_found_nothing_can_be_run_again(playlist_page):
    phone = playlist_page()
    find = row(phone, 1).locator(".pl-find")

    find.tap()
    expect(row(phone, 1).locator(".pl-note")).to_have_text("No official upload found.")
    with phone.page.expect_request("**/library/playlist/find"):
        find.tap()


def test_a_failed_search_can_be_run_again(playlist_page):
    phone = playlist_page()
    held = phone.hold("**/library/playlist/find")
    find = row(phone).locator(".pl-find")

    find.tap()
    held.take().fulfill(status=400, json={"success": False, "error": "YouTube is down."})
    expect(row(phone).locator(".pl-note")).to_have_text("YouTube is down.")

    find.tap()
    held.take().continue_()
    expect(row(phone).locator(".pl-up")).to_have_count(2)


def test_a_search_from_before_a_new_check_is_dropped(playlist_page):
    phone = playlist_page()
    held = phone.hold("**/library/playlist/find")
    row(phone).locator(".pl-find").tap()
    old = held.take()

    phone.page.locator("#pl-check").tap()
    expect(phone.page.locator(".pl-item")).to_have_count(2)
    old.continue_()
    phone.settle()

    expect(row(phone).locator(".pl-find")).to_be_enabled()  # no spinner carried over
    expect(row(phone).locator(".pl-ups")).to_have_count(0)


def test_a_check_overtaken_by_a_new_one_is_dropped(playlist_page):
    phone = playlist_page()
    held = phone.hold("**/library/playlist/check")
    url = phone.page.locator("#pl-url")
    url.press("Enter")
    old = held.take()
    url.press("Enter")  # the button is off while a check is out; the link box is not
    held.take().continue_()
    expect(phone.page.locator("#pl-result")).to_be_visible()

    old.fulfill(status=400, json={"success": False, "error": "The old link failed."})
    phone.settle()

    expect(phone.page.locator("#pl-message")).to_be_hidden()
