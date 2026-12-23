"""The search page's download dialog: which answers it takes, and what Queue sends."""

from __future__ import annotations

from typing import Any, Callable

import pytest

from tests.browser.conftest import INSTALL, Phone

expect = pytest.importorskip("playwright.sync_api", reason=INSTALL).expect

# The two videos of server.SEARCH_RESULTS: only the first has lyrics safe to preselect
WATERLOO, PARTY_MIX = "waterloo001", "partymix001"
NO_LINK = {"found": False, "passed": False, "failed": False, "stream_url": None}


@pytest.fixture
def search_page(open_phone) -> Callable[[], Phone]:
    def open_page() -> Phone:
        phone = open_phone("/search?search_string=abba")
        phone.settle()
        return phone

    return open_page


def open_dialog(phone: Phone, video_id: str) -> None:
    phone.page.locator(f'li[data-ytid="{video_id}"] .search_result_items_select').tap()
    expect(phone.page.locator("#modal-js-example")).to_be_visible()


def part(phone: Phone, ident: str) -> Any:
    return phone.page.locator(f"#{ident}")


def test_an_answer_after_the_dialog_closed_is_dropped(search_page):
    phone = search_page()
    lookups = phone.hold("**/caption_check*")

    open_dialog(phone, WATERLOO)
    first = lookups.take()
    part(phone, "modal-close").tap()
    open_dialog(phone, PARTY_MIX)
    lookups.take()  # the open dialog's own stays out

    first.fulfill(json=NO_LINK)
    phone.page.wait_for_function("jQuery.active === 1")  # only the second lookup is left
    expect(part(phone, "modal-preview-unavailable")).to_be_hidden()
    expect(part(phone, "lyrics-wait")).to_have_text("Checking YouTube for captions…")


def test_an_answer_after_leaving_the_page_is_dropped(search_page):
    phone = search_page()
    lookups = phone.hold("**/caption_check*")
    phone.page.evaluate("window.samePage = true")

    open_dialog(phone, WATERLOO)
    first = lookups.take()
    for page in ("queue", "search"):  # the dialog covers the navbar, so no tap reaches it
        phone.page.evaluate("id => document.getElementById(id).click()", page)
        phone.page.wait_for_url(f"**/{page}")
    assert phone.page.evaluate("window.samePage"), "the move reloaded the whole page"
    open_dialog(phone, PARTY_MIX)
    lookups.take()

    first.fulfill(json=NO_LINK)
    phone.page.wait_for_function("jQuery.active === 1")
    expect(part(phone, "modal-preview-unavailable")).to_be_hidden()


def test_a_preselected_hit_is_selected(search_page):
    phone = search_page()
    # The server lists its preselect first, where the list would land on it anyway
    hits = [
        {"id": i, "title": f"Song {i}", "artist": "Act", "year": None, "chinese": False}
        for i in (2, 1)
    ]
    phone.page.route(
        "**/lyrics_search*",
        lambda r: r.fulfill(json={"hits": hits, "preselect": 1, "chinese": False}),
    )
    open_dialog(phone, WATERLOO)

    expect(part(phone, "lyrics-dropdown")).to_have_value("1")
    expect(part(phone, "lyrics-queue-btn")).to_be_enabled()


def test_with_no_preselect_the_guest_has_to_choose(search_page):
    phone = search_page()
    open_dialog(phone, PARTY_MIX)

    expect(phone.page.locator("#lyrics-dropdown option:checked")).to_have_text("Choose the lyrics")
    expect(part(phone, "lyrics-queue-btn")).to_be_disabled()
    part(phone, "lyrics-dropdown").select_option("1")
    expect(part(phone, "lyrics-queue-btn")).to_be_enabled()


def test_the_list_stays_locked_after_queue(search_page):
    phone = search_page()
    held = phone.hold("**/lyrics_select")
    open_dialog(phone, WATERLOO)

    part(phone, "lyrics-queue-btn").tap()
    request = held.take()
    expect(part(phone, "lyrics-dropdown")).to_be_disabled()
    expect(part(phone, "lyrics-queue-btn")).to_be_disabled()

    request.continue_()
    expect(part(phone, "lyrics-queue-btn")).to_have_text("Queued")
    expect(part(phone, "lyrics-dropdown")).to_be_disabled()


def test_a_failed_send_says_so_and_unlocks(search_page):
    phone = search_page()
    phone.page.route(
        "**/download", lambda r: r.fulfill(status=500, json={"error": "The disk is full."})
    )
    open_dialog(phone, WATERLOO)

    part(phone, "lyrics-queue-btn").tap()

    expect(part(phone, "lyrics-send-error")).to_have_text("The disk is full.")
    expect(part(phone, "lyrics-dropdown")).to_be_enabled()  # after the "!" has shown for 3 s
    expect(part(phone, "lyrics-queue-btn")).to_be_enabled()
    expect(part(phone, "lyrics-queue-btn")).to_have_text("Queue")


@pytest.mark.parametrize(
    "ticked,label", [(True, "Queue"), (False, "Add to library")], ids=["ticked", "unticked"]
)
def test_the_button_says_what_the_add_to_queue_box_will_send(search_page, ticked, label):
    phone = search_page()
    part(phone, "show-advanced").check()
    part(phone, "add-to-queue").set_checked(ticked)
    open_dialog(phone, WATERLOO)
    expect(part(phone, "lyrics-queue-btn")).to_have_text(label)

    with phone.page.expect_request("**/download") as download:
        part(phone, "lyrics-queue-btn").tap()

    assert download.value.post_data_json["queue"] is ticked


def test_a_video_that_will_not_play_says_so_and_lyrics_can_still_be_picked(search_page):
    phone = search_page()
    open_dialog(phone, PARTY_MIX)
    expect(part(phone, "lyrics-dropdown")).to_be_visible()

    part(phone, "modal-play").tap()

    expect(part(phone, "modal-preview-unavailable")).to_be_visible()
    part(phone, "lyrics-dropdown").select_option("1")
    expect(part(phone, "lyrics-queue-btn")).to_be_enabled()
