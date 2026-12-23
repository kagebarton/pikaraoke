"""The Processing page: rows that follow pushes, their buttons, and the Library tools tab."""

from __future__ import annotations

from typing import Any, Callable

import pytest

from tests.browser.conftest import INSTALL, Phone

expect = pytest.importorskip("playwright.sync_api", reason=INSTALL).expect

FIRST, SECOND = "/songs/ABBA - Waterloo.mp4", "/songs/Queen - Bohemian Rhapsody.mp4"


def queued(path: str) -> list:
    """A library tool's job for ``path``: the event that gives it a row."""
    return ["regen_queued", {"song_path": path, "label": "Update", "job": None}]


def done(path: str) -> list:
    return ["processing_complete", {"song_path": path, "lyric_method": "genius+joint"}]


def failed(path: str) -> list:
    return ["processing_error", {"song_path": path, "error": "RuntimeError: no model"}]


@pytest.fixture
def processing(open_phone) -> Callable[..., Phone]:
    def open_page(path: str = "/processing", admin: bool = True) -> Phone:
        phone = open_phone(path, admin=admin)
        phone.listen()  # a push sent before the socket connects is lost
        phone.settle()
        return phone

    return open_page


def row(phone: Phone, song: str) -> Any:
    return phone.page.locator(".pr-row", has_text=song)


@pytest.mark.parametrize(
    "end,shown",
    [(done, "Done · Genius"), (failed, "Processing failed: retry")],
    ids=["done", "failed"],
)
def test_a_row_follows_its_job_on_pushes(processing, end, shown):
    phone = processing()
    jobs = phone.server.command

    jobs("jobs", pending_jobs=[FIRST], events=[queued(FIRST)])
    expect(row(phone, "Waterloo")).to_contain_text("1st in line")

    jobs(
        "jobs",
        active_job=FIRST,
        active_phase="stem_separation",
        events=[["pipeline_stage_changed"]],
    )
    expect(phone.page.locator("#pr-now")).to_contain_text("Separating vocals")

    jobs("jobs", events=[end(FIRST)])
    expect(row(phone, "Waterloo")).to_contain_text(shown)
    expect(phone.page.locator("#pr-now")).to_be_hidden()


def test_retry_cancel_and_clear_send_one_request_each(processing):
    phone = processing()
    jobs = phone.server.command
    # A second visit to the page runs its script again: each button must still send once
    for link in ("queue", "processing"):
        phone.page.locator(f"#{link}").tap()
        phone.page.wait_for_url(f"**/{link}*")
    phone.settle()

    def posts(action: str) -> int:
        return sum(path.endswith(f"/{action}") for path in phone.requests)

    jobs("jobs", pending_jobs=[FIRST], events=[queued(FIRST)])
    jobs("jobs", events=[failed(FIRST)])
    row(phone, "Waterloo").locator(".pr-chev").tap()
    row(phone, "Waterloo").get_by_role("button", name="Retry").tap()
    phone.settle()
    assert posts("retry") == 1

    jobs("jobs", pending_jobs=[FIRST], events=[["pipeline_stage_changed"]])
    row(phone, "Waterloo").get_by_role("button", name="Cancel").tap()
    row(phone, "Waterloo").get_by_role("button", name="Cancel job").tap()
    phone.settle()
    assert posts("cancel") == 1

    jobs("jobs", pending_jobs=[SECOND], events=[queued(SECOND)])
    jobs("jobs", events=[done(SECOND)])
    phone.page.locator("#pr-clear").tap()
    expect(row(phone, "Bohemian")).to_have_count(0)
    assert posts("clear_finished") == 1


def test_an_open_row_stays_open_across_a_redraw(processing):
    phone = processing()
    jobs = phone.server.command
    jobs("jobs", pending_jobs=[FIRST, SECOND], events=[queued(FIRST), queued(SECOND)])
    row(phone, "Bohemian").locator(".pr-chev").tap()
    expect(row(phone, "Bohemian").locator(".pr-detail")).to_be_visible()

    # The job ahead ends, so the open row moves up and is drawn again
    jobs("jobs", pending_jobs=[SECOND], events=[done(FIRST)])

    expect(row(phone, "Bohemian")).to_contain_text("1st in line")
    expect(row(phone, "Bohemian").locator(".pr-detail")).to_be_visible()


def test_a_guest_gets_no_admin_buttons(open_phone):
    phone = open_phone("/processing", admin=False)

    expect(phone.page.locator("h1")).to_contain_text("Processing")
    expect(phone.page.locator(".pr-act, #pr-clear, #pr-sync, .pr-run-open")).to_have_count(0)


def test_the_library_tools_tab_opens_from_its_link(processing):
    phone = processing("/processing#tools-files")

    expect(phone.page.locator("#pr-tools")).to_be_visible()
    expect(phone.page.locator("#pr-jobs")).to_be_hidden()
    expect(phone.page.locator('.pr-pane[data-pill="files"]')).to_be_visible()
