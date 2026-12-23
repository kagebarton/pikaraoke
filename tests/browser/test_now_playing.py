"""Now Playing's script: a push against a control in use, and the transport."""

from __future__ import annotations

import re
from typing import Any, Callable

import pytest

from tests.browser.conftest import INSTALL, Phone

expect = pytest.importorskip("playwright.sync_api", reason=INSTALL).expect


@pytest.fixture
def now_playing(open_phone) -> Callable[..., Phone]:
    """Now Playing, loaded and listening, with the song half way through."""

    def open_page(admin: bool = True) -> Phone:
        phone = open_phone("/", admin=admin)
        expect(phone.page.locator(".control-box")).to_be_visible()
        phone.listen()
        phone.push(mpv={"position": 100.0})
        phone.settle()
        phone.requests.clear()
        return phone

    return open_page


class Fingers:
    """Real touches, several at once, which Playwright's own ``tap`` cannot do."""

    def __init__(self, phone: Phone) -> None:
        self.cdp = phone.page.context.new_cdp_session(phone.page)
        self.down: dict[int, tuple[float, float]] = {}

    def _send(self, kind: str, points: dict[int, tuple[float, float]]) -> None:
        touches = [{"x": x, "y": y, "id": i} for i, (x, y) in points.items()]
        self.cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": touches})

    def press(self, finger: int, at: tuple[float, float]) -> None:
        self.down[finger] = at
        self._send("touchStart", self.down)

    def move(self, finger: int, to: tuple[float, float]) -> None:
        self.down[finger] = to
        self._send("touchMove", self.down)

    def lift(self, finger: int) -> None:
        point = self.down.pop(finger)
        # A touchEnd names the points that lift, or none for all of them
        self._send("touchEnd", {finger: point} if self.down else {})


def middle(phone: Phone, selector: str) -> tuple[float, float]:
    box = phone.page.locator(selector).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def knob(ident: str) -> str:
    return f".stepper:has(#{ident}) .stepper-knob"


def step(phone: Phone, ident: str, direction: int) -> Any:
    """The - (-1) or + (1) button of a stepper."""
    return phone.page.locator(f'.stepper:has(#{ident}) [data-dir="{direction}"]')


def seek_value(phone: Phone) -> float:
    return float(phone.page.input_value("#seek-bar"))


@pytest.mark.parametrize(
    "held,change,shown,before,after",
    [
        ("#seek-bar", {"mpv": {"position": 40.0}}, "#seek-bar", "50", "20"),
        (
            knob("transpose"),
            {"playback": {"now_playing_transpose": -3}},
            "#transpose",
            "0",
            "-3",
        ),
    ],
    ids=["seek bar", "key"],
)
def test_a_push_waits_for_a_held_control(now_playing, held, change, shown, before, after):
    phone = now_playing()
    fingers = Fingers(phone)
    phone.page.locator(held).scroll_into_view_if_needed()

    fingers.press(0, middle(phone, held))
    phone.push(**change)
    assert phone.page.input_value(shown) == before

    fingers.lift(0)  # nothing was sent, so letting go has to fetch what the push brought
    expect(phone.page.locator(shown)).to_have_value(after)


def test_a_push_waits_for_a_sending_control_which_reloads_when_it_settles(now_playing):
    phone = now_playing()
    held = phone.hold("**/transpose/*")

    step(phone, "transpose", 1).tap()
    request = held.take()
    # The next song starts while the request is out: the server drops the change and pushes
    # nothing more, so only a reload can show that song's Key
    phone.push(playback={"now_playing_transpose": -3})
    expect(phone.page.locator(knob("transpose"))).to_have_text("+1")

    request.fulfill(status=204)
    expect(phone.page.locator(knob("transpose"))).to_have_text("-3")
    assert phone.sent("/now_playing") == ["/now_playing"]


@pytest.mark.parametrize("second", ["elsewhere", "on the bar"])
def test_a_second_finger_lets_go_of_nothing(now_playing, second):
    phone = now_playing()
    fingers = Fingers(phone)
    x, y = middle(phone, "#seek-bar")

    fingers.press(0, (x, y))
    fingers.move(0, (x + 60, y))
    expect(phone.page.locator("#seek-bar")).not_to_have_value("50")
    fingers.press(1, middle(phone, "#up-next") if second == "elsewhere" else (x - 80, y))
    fingers.lift(1)
    # A second finger on the bar sends a seek: wait it out, or that alone would keep the bar still
    phone.page.wait_for_function("Object.keys(_sending).length === 0")
    under_the_finger = seek_value(phone)

    phone.push(mpv={"position": 40.0})
    assert seek_value(phone) == under_the_finger


def test_a_fresh_tap_takes_over_a_stranded_hold(now_playing):
    phone = now_playing()
    fingers = Fingers(phone)
    phone.page.locator(knob("transpose")).scroll_into_view_if_needed()
    phone.page.evaluate("_held['transpose'] = 9999")  # a press whose release was lost

    fingers.press(0, middle(phone, knob("transpose")))
    fingers.lift(0)

    phone.push(playback={"now_playing_transpose": -3})
    expect(phone.page.locator(knob("transpose"))).to_have_text("-3")


def test_steppers_stop_at_their_ends(now_playing):
    phone = now_playing(admin=False)  # a guest's Key runs from -3 to +3
    lower, raise_ = step(phone, "transpose", -1), step(phone, "transpose", 1)

    for _ in range(3):
        raise_.tap()
    expect(phone.page.locator(knob("transpose"))).to_have_text("+3")
    expect(raise_).to_be_disabled()
    expect(lower).to_be_enabled()

    for _ in range(6):
        lower.tap()
    expect(phone.page.locator(knob("transpose"))).to_have_text("-3")
    expect(lower).to_be_disabled()
    expect(raise_).to_be_enabled()


def test_pause_sends_once_and_shows_paused_at_the_tap(now_playing):
    phone = now_playing()
    held = phone.hold("**/pause/*")

    def expect_paused() -> None:
        expect(phone.page.locator("#pause-resume")).to_have_text("Resume")
        expect(phone.page.locator("#paused-tag")).to_be_visible()
        expect(phone.page.locator("#np-bars")).to_have_attribute("src", re.compile(r"png$"))

    phone.page.locator("#pause-resume").tap()
    expect_paused()
    request = held.take()
    phone.push()  # sent before the server took the pause
    expect_paused()

    request.continue_()
    phone.settle()
    expect_paused()
    assert phone.sent("/pause") == ["/pause/1"]


def set_hidden(phone: Phone, hidden: bool) -> None:
    """What the browser does when the phone locks or wakes."""
    phone.page.evaluate(
        """hidden => {
            Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
            Object.defineProperty(document, 'visibilityState',
                { configurable: true, get: () => hidden ? 'hidden' : 'visible' });
            document.dispatchEvent(new Event('visibilitychange'));
        }""",
        hidden,
    )


def test_a_hidden_page_lets_go_without_reloading(now_playing):
    phone = now_playing()
    fingers = Fingers(phone)
    phone.page.locator(knob("transpose")).scroll_into_view_if_needed()
    fingers.press(0, middle(phone, knob("transpose")))

    set_hidden(phone, True)
    phone.page.wait_for_timeout(300)  # nothing should happen
    assert phone.sent("/now_playing") == []

    set_hidden(phone, False)
    phone.settle()
    assert phone.sent("/now_playing") == ["/now_playing"]
    phone.push(playback={"now_playing_transpose": -3})
    expect(phone.page.locator(knob("transpose"))).to_have_text("-3")


def test_letting_go_after_leaving_the_page_reloads_nothing(now_playing):
    phone = now_playing()
    phone.page.locator(knob("transpose")).scroll_into_view_if_needed()
    # The mouse, because a touch's release never reaches an element the page swap removed
    phone.page.mouse.move(*middle(phone, knob("transpose")))
    phone.page.mouse.down()
    phone.page.evaluate("window.samePage = true; document.getElementById('queue').click()")
    phone.page.wait_for_url("**/queue")  # pushed once the new page's scripts have run
    assert phone.page.evaluate("window.samePage"), "the move reloaded the whole page"
    phone.settle()
    phone.requests.clear()

    phone.page.mouse.up()
    phone.page.wait_for_timeout(300)  # nothing should happen
    assert phone.sent("/now_playing") == []
