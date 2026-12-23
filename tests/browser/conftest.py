"""The test server, a phone-sized Chromium, and helpers to drive one with the other.

Playwright is imported only inside fixtures, so a machine without it still collects the suite.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

import pytest

from tests.browser.server import ADMIN_PASSWORD

REPO = Path(__file__).parents[2]
INSTALL = (
    "browser tests need Playwright's Chromium: "
    "pip install playwright && python -m playwright install chromium"
)


# What stands in for the Queue page's drag-to-reorder script, which it loads from a CDN
SORTABLE = "window.Sortable = { create: () => ({ destroy() {} }) };"


def answer_the_outside(route: Any) -> None:
    """Nothing leaves this machine; a script that never loads would turn an in-page move into
    a reload, so outside requests get an empty answer instead."""
    script = route.request.resource_type == "script"
    route.fulfill(
        body=SORTABLE if "sortable" in route.request.url else "",
        content_type="text/javascript" if script else "text/plain",
    )


class Server:
    """The test server subprocess, and the commands that set up its state."""

    def __init__(self, url: str) -> None:
        self.url = url

    def command(self, command: str, **body: Any) -> dict:
        ask = urllib.request.Request(
            f"{self.url}/__test/{command}",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(ask, timeout=10) as reply:
            return json.load(reply)


class Held:
    """Requests matching ``pattern`` wait here until the test answers each, however it likes."""

    def __init__(self, page: Any, pattern: str) -> None:
        self.page = page
        self.routes: list[Any] = []
        page.route(pattern, lambda route: self.routes.append(route))

    def take(self) -> Any:
        """The oldest request still waiting; answer it with ``continue_`` or ``fulfill``."""
        deadline = time.monotonic() + 5
        while not self.routes:
            assert time.monotonic() < deadline, "the page sent no such request"
            self.page.wait_for_timeout(10)  # the route handler runs while the page is waited on
        return self.routes.pop(0)


class Phone:
    """One guest's browser: its page, the requests it made and the errors it threw."""

    def __init__(self, page: Any, server: Server) -> None:
        self.page = page
        self.server = server
        self.requests: list[str] = []
        self.page_errors: list[str] = []
        page.on("request", lambda r: self.requests.append(r.url.removeprefix(server.url)))
        page.on("pageerror", lambda e: self.page_errors.append(str(e)))

    def sent(self, prefix: str) -> list[str]:
        """The paths requested so far that start with ``prefix``."""
        return [path for path in self.requests if path.startswith(prefix)]

    def hold(self, pattern: str) -> Held:
        return Held(self.page, pattern)

    def settle(self) -> None:
        """Wait until the page has no request of its own out."""
        self.page.wait_for_function("jQuery.active === 0")

    def listen(self) -> None:
        """Connect to the server's pushes, so ``push`` knows when one has arrived."""
        self.page.wait_for_function("window.socket && window.socket.connected")
        self.page.evaluate("window.socket.on('test_pushed', n => { window.testPushed = n; })")

    def push(self, **changes: dict[str, Any]) -> None:
        """Change the server's state and wait until this page has been pushed it."""
        pushes = self.server.command("push", **changes)["pushes"]
        self.page.wait_for_function("n => window.testPushed >= n", arg=pushes)


@pytest.fixture(scope="package")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api", reason=INSTALL)
    with sync_api.sync_playwright() as playwright:
        try:
            chromium = playwright.chromium.launch()
        except sync_api.Error as error:
            if not any(
                m in str(error) for m in ("Executable doesn't exist", "missing dependencies")
            ):
                raise
            pytest.skip(INSTALL)
        yield chromium
        chromium.close()


@pytest.fixture(scope="package")
def server(browser, tmp_path_factory):
    home = tmp_path_factory.mktemp("browser_home")
    # Everything the app writes goes under the temp home, and the package under test is this
    # checkout's, not whichever one is installed
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "APPDATA": str(home)}
    env["PYTHONPATH"] = str(REPO)
    with open(home / "server.log", "w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "tests.browser.server", str(home)],
            cwd=REPO,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
        )
    port = process.stdout.readline().strip()
    if not port:
        process.wait(timeout=30)
        pytest.fail("the test server did not start:\n" + (home / "server.log").read_text())
    yield Server(f"http://127.0.0.1:{port}")
    process.communicate(timeout=30)  # closing its stdin stops it


@pytest.fixture
def open_phone(browser, server) -> Callable[..., Phone]:
    """Open a page on a new phone that has joined as Alice.

    Fails the test on an uncaught error in any page, or in a route of the server.
    """
    token = server.command("reset")["token"]
    phones: list[Phone] = []

    def open_page(path: str = "/", admin: bool = True) -> Phone:
        context = browser.new_context(
            base_url=server.url,
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
        )
        cookies = {"user": "Alice", "singer_token": token}
        if admin:
            cookies["admin"] = ADMIN_PASSWORD
        context.add_cookies(
            [{"name": n, "value": v, "url": server.url} for n, v in cookies.items()]
        )
        context.set_default_timeout(5000)  # a broken rule should fail in seconds, not 30
        context.route(lambda url: not url.startswith(server.url), answer_the_outside)
        phone = Phone(context.new_page(), server)
        phones.append(phone)
        phone.page.goto(path)
        return phone

    yield open_page
    errors = [error for phone in phones for error in phone.page_errors]
    for phone in phones:
        phone.page.context.close()
    assert not errors, "uncaught page errors"
    assert not server.command("errors")["errors"], "the server raised"
