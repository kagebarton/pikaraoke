"""Render test for the /search results page.

Guards the contract between the search route and search.html. The route wraps
each YouTube result in a SearchRow (the result and existing_path — the library
file carrying that ID). The master-era template unpacked a positional tuple and
was a name short, raising ValueError (too many values to unpack) -> 500 the
moment a search returned results. The bare /search page rendered fine, so a test
that actually submits a query is required to catch it.
"""

import json
import os
import re
import subprocess
from html.parser import HTMLParser
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import pytest
import werkzeug
from flask import Flask
from flask_babel import Babel

if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

import pikaraoke
from pikaraoke.lib.song_manager import SongManager
from pikaraoke.lib.youtube_dl import SearchResult
from pikaraoke.routes.search import search_bp

# Endpoints base.html / search.html resolve via url_for but are not on search_bp.
_STUB_ENDPOINTS = (
    "home.home",
    "queue.queue",
    "files.browse",
    "info.info",
    "processing.processing",
    "queue.enqueue",
    "song_info.lrclib_lyrics",
)


def _result(
    title: str,
    video_id: str,
    channel: str = "Some Channel",
    duration: str = "3:00",
    channel_verified: bool = False,
    description: str = "",
) -> SearchResult:
    return SearchResult(
        title=title,
        url=f"https://youtu.be/{video_id}",
        id=video_id,
        channel=channel,
        duration=duration,
        channel_verified=channel_verified,
        description=description,
    )


_RESULTS = [
    _result("Never Gonna Give You Up", "dQw4w9WgXcQ", "Rick Astley", "3:33"),
    _result("Africa", "FTQbiNvZqaY", "Toto", "4:55"),
]


@pytest.fixture
def app():
    pkg_dir = os.path.dirname(pikaraoke.__file__)
    test_app = Flask(
        __name__,
        template_folder=os.path.join(pkg_dir, "templates"),
        static_folder=os.path.join(pkg_dir, "static"),
    )
    test_app.register_blueprint(search_bp)
    for endpoint in _STUB_ENDPOINTS:
        test_app.add_url_rule(
            f"/__stub/{endpoint}", endpoint=endpoint, view_func=lambda *a, **k: ""
        )
    Babel(test_app)
    test_app.jinja_env.globals.update(
        filename_from_path=SongManager.filename_from_path, url_escape=quote
    )
    return test_app


@pytest.fixture
def client(app):
    return app.test_client()


def _mock_karaoke():
    k = MagicMock()
    # Empty library -> every row's existing_path is None.
    k.song_manager.songs.__iter__.side_effect = lambda: iter([])
    return k


@patch("pikaraoke.routes.search.get_search_results", return_value=_RESULTS)
@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_search_with_results_renders(mock_get, _site, _results, client):
    """A query that returns results renders the cards (regression: was 500)."""
    mock_get.return_value = _mock_karaoke()

    resp = client.get("/search?search_string=karaoke")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Never Gonna Give You Up" in body
    assert "Africa" in body
    assert "search_result_items" in body  # the results list rendered


@patch("pikaraoke.routes.search.get_search_results", return_value=_RESULTS)
@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_saved_search_term_is_a_script_string_of_the_query(mock_get, _site, _results, client):
    """A backslash or quote in the query must not break out of the script's string literal."""
    mock_get.return_value = _mock_karaoke()
    query = 'say "hi" </script> back\\'

    body = client.get(f"/search?search_string={quote(query)}").get_data(as_text=True)

    saved = _script_search_string(body)
    assert json.loads(saved) == query
    assert "</script>" not in saved


def _script_search_string(body: str) -> str:
    return re.search(r"const searchString = (.*);", body).group(1)


@pytest.mark.parametrize(
    "url, script_value",
    [("/search", "null"), ("/search?search_string=xqzzv", '"xqzzv"')],
    ids=["bare visit restores", "search with no results replaces"],
)
@patch("pikaraoke.routes.search.get_search_results", return_value=[])
@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_only_a_visit_without_a_query_restores_the_saved_cards(
    mock_get, _site, _results, client, url, script_value
):
    """A search that found nothing still tells the script a query was submitted, so it does not
    put back the previous search's cards and term (the page has no results block either way)."""
    mock_get.return_value = _mock_karaoke()

    body = client.get(url).get_data(as_text=True)

    assert 'id="container_search_result"' not in body
    assert _script_search_string(body) == script_value


@patch(
    "pikaraoke.routes.search.get_search_results",
    side_effect=subprocess.CalledProcessError(1, "yt-dlp"),
)
@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_failed_search_says_so_instead_of_an_error_page(mock_get, _site, _results, client):
    """yt-dlp failing (rate-limited, offline) is told apart from a search that found nothing."""
    mock_get.return_value = _mock_karaoke()

    resp = client.get("/search?search_string=karaoke")

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Couldn't search YouTube." in body
    assert 'id="container_search_result"' not in body


@patch("pikaraoke.routes.search.get_search_results", return_value=[])
@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_search_that_finds_nothing_is_not_a_failure(mock_get, _site, _results, client):
    mock_get.return_value = _mock_karaoke()

    body = client.get("/search?search_string=xqzzv").get_data(as_text=True)

    assert "search YouTube." not in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_saved_cards_use_a_new_session_key_so_an_old_copy_is_never_put_back(mock_get, client):
    """A copy saved by the old script can hold a stuck button or pre-restyle markup; it sits
    under the old key, which nothing reads or writes any more."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    assert "pikaraoke_search_cards" in body
    assert "pikaraoke_search_results" not in body


@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_bare_search_renders(mock_get, _site, client):
    """The search page with no query renders (the case that masked the 500)."""
    mock_get.return_value = _mock_karaoke()

    resp = client.get("/search")

    assert resp.status_code == 200


@pytest.mark.parametrize("query", ["", "?search_string=karaoke"], ids=["bare", "with-results"])
@patch("pikaraoke.routes.search.get_search_results", return_value=_RESULTS)
@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_guest_form_is_not_inside_the_page_container(mock_get, _site, _results, client, query):
    """An open guest form makes `body > .container` inert, so the form must sit beside it.

    The page's wrapper div used to close only when there were results, which left the
    container open on a bare /search and put the form inside it, where it could not be used.
    """
    mock_get.return_value = _mock_karaoke()

    classes = _ancestor_classes(
        client.get(f"/search{query}").get_data(as_text=True), "singer-modal"
    )

    assert classes is not None
    assert "container" not in classes


# ---------------------------------------------------------------------------
# The search box: a plain GET form
# ---------------------------------------------------------------------------


def _search_input(body: str) -> str:
    return re.search(r"<input[^>]*name=\"search_string\"[^>]*>", body).group(0)


@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_bare_page_has_a_plain_get_search_form(mock_get, _site, client):
    mock_get.return_value = _mock_karaoke()

    body = client.get("/search").get_data(as_text=True)

    form = next(tag for tag in re.findall(r"<form[^>]*>", body) if 'action="/search"' in tag)
    assert 'method="get"' in form
    box = _search_input(body)
    assert 'type="text"' in box
    assert 'autocomplete="off"' in box  # no past-searches list for a guest to tap by accident
    assert 'value=""' in box
    assert "selectize" not in body.lower()


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_results_page_fills_the_box_with_the_query(mock_get, client):
    query = 'say "hi" <b>'

    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]), query=query)

    assert 'value="say &#34;hi&#34; &lt;b&gt;"' in _search_input(body)


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_library_autocomplete_route_is_gone(mock_get, client):
    mock_get.return_value = _mock_karaoke()

    assert client.get("/autocomplete?q=mirrors").status_code == 404


@pytest.mark.parametrize("query", [None, "karaoke"], ids=["bare", "results"])
@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_one_ticked_add_to_queue_box_leads_advanced_with_or_without_results(
    mock_get, _site, client, query
):
    """Both downloads read it, so it must be on the page whether or not results are showing."""
    mock_get.return_value = _mock_karaoke()
    with patch("pikaraoke.routes.search.get_search_results", return_value=_RESULTS):
        url = "/search" if query is None else f"/search?search_string={query}"
        body = client.get(url).get_data(as_text=True)

    assert body.count('id="add-to-queue"') == 1
    assert re.search(r'<input[^>]*checked[^>]*id="add-to-queue"', body)
    assert (
        body.index('id="advanced-settings"')
        < body.index('id="add-to-queue"')
        < body.index('id="direct-download-url"')
    )
    assert "add-to-queue-search" not in body
    assert "add-to-queue-direct" not in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_only_the_search_box_pins_to_the_top_not_clear_or_advanced(mock_get, client):
    """Pinned rows cover what scrolls under them, so the pin holds just the box and its button;
    Clear and Advanced are seldom used and scroll away. The pin is Browse's shared class."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    assert "pin-top" in _ancestor_classes(body, "search-form")
    assert "pin-top" in _ancestor_classes(body, "search-link")
    for outside in (
        "clear-search",
        "show-advanced",
        "advanced-settings",
        "container_search_result",
    ):
        assert "pin-top" not in _ancestor_classes(body, outside)
    assert 'href="/static/phone-rows.css"' in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_search_page_takes_the_phone_look_without_bulmas_amber_button_or_box(mock_get, client):
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    assert 'id="search-link"' in body
    for tag, element_id in (("button", "search-link"), ("div", "advanced-settings")):
        element = re.search(rf'<{tag}[^>]*id="{element_id}"[^>]*>', body).group(0)
        assert not re.search(r"is-(warning|primary|rounded)|has-background|\bbox\b", element)
    download = re.search(r'<button[^>]*id="direct-download-button"[^>]*>', body).group(0)
    assert not re.search(r"is-(warning|primary|rounded)", download)
    # The Advanced inset's own rule is the only <hr> on the page; none sits above the results.
    page = body[body.index('id="search-form"') :]
    assert page.count("<hr") == 1
    assert page.index("<hr") < page.index('id="direct-download-url"')


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_labels_keep_their_text_and_show_more_reads_show_more(mock_get, client):
    """The restyle changes no msgid: the translations already made still apply."""
    body = _search_body(client, mock_get, _filler(30), _karaoke_with_library([]), query="abc")

    label = re.search(r'<p class="results-label">(.*?)</p>', body, re.S).group(1)
    assert " ".join(label.split()) == "Search results for <small><i>'abc'</i></small>"
    assert "Direct download link (YouTube or Bilibili):" in body
    assert re.search(r'id="show-more"[^>]*>\s*Show more\s*</button>', body)


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_heading_reads_search_like_the_nav_link(mock_get, client):
    """ "Add New" promised a second job; adding a song is only the downloads, from the cards."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    heading = re.search(r"<h1>(.*?)</h1>", body, re.S).group(1)
    assert heading.strip() == "Search"


# ---------------------------------------------------------------------------
# Library songs: cards first, and a copy under another YouTube ID noted on its card
# ---------------------------------------------------------------------------

_MENA_WNW = (
    "/songs/Mena Massoud, Naomi Scott - A Whole New World "
    "(from Aladdin) (Official Video)---eitDnP0_83k.mp4"
)
_ZAYN_WNW = "/songs/ZAYN, Zhavia Ward - A Whole New World (End Title)---rg_zwK_sSEY.mp4"
_MIRRORS = "/songs/Justin Timberlake - Mirrors (Official Video)---uuZE_IRwLNI.mp4"


def _karaoke_with_library(paths: list[str]):
    k = _mock_karaoke()
    k.song_manager.songs.__iter__.side_effect = lambda: iter(paths)
    return k


def _search_body(client, mock_get, results, karaoke, query="karaoke") -> str:
    mock_get.return_value = karaoke
    with patch("pikaraoke.routes.search.get_search_results", return_value=results):
        with patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke"):
            resp = client.get(f"/search?search_string={quote(query)}")
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def _cards(body: str) -> list[str]:
    return re.findall(r"<li data-ytID=.*?</li>", body, re.S)


class _Node:
    def __init__(self, tag: str, attrs: dict, parent: "_Node | None") -> None:
        self.tag, self.attrs, self.parent, self.children = tag, attrs, parent, []

    @property
    def classes(self) -> list[str]:
        return (self.attrs.get("class") or "").split()

    @property
    def text(self) -> str:
        return " ".join(
            " ".join(c if isinstance(c, str) else c.text for c in self.children).split()
        )

    def find_all(
        self, tag: str | None = None, cls: str | None = None, id: str | None = None
    ) -> list["_Node"]:
        found = []
        for child in self.children:
            if isinstance(child, str):
                continue
            if (
                (tag is None or child.tag == tag)
                and (cls is None or cls in child.classes)
                and (id is None or child.attrs.get("id") == id)
            ):
                found.append(child)
            found.extend(child.find_all(tag, cls, id))
        return found


class _Fragment(HTMLParser):
    """A card's markup as a tree, so a test reads what is inside what, not the text around it."""

    _VOID = {"img", "input", "br", "hr", "meta", "link"}

    def __init__(self, html: str) -> None:
        super().__init__()
        self.root = _Node("root", {}, None)
        self._open = self.root
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, dict(attrs), self._open)
        self._open.children.append(node)
        if tag not in self._VOID:
            self._open = node

    def handle_endtag(self, tag):
        node = self._open
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self._open = node.parent

    def handle_data(self, data):
        self._open.children.append(data)

    def find_all(
        self, tag: str | None = None, cls: str | None = None, id: str | None = None
    ) -> list[_Node]:
        return self.root.find_all(tag, cls, id)


def _ancestors(body: str, element_id: str) -> list[_Node] | None:
    """The elements the element with this id sits inside, outermost first; None if it is absent."""
    found = _Fragment(body).find_all(id=element_id)
    if not found:
        return None
    chain, node = [], found[0].parent
    while node.parent is not None:  # stop below the fragment's root
        chain.append(node)
        node = node.parent
    return chain[::-1]


def _ancestor_ids(body: str, element_id: str) -> list[str] | None:
    chain = _ancestors(body, element_id)
    return None if chain is None else [n.attrs["id"] for n in chain if n.attrs.get("id")]


def _ancestor_classes(body: str, element_id: str) -> list[str] | None:
    chain = _ancestors(body, element_id)
    return None if chain is None else [name for n in chain for name in n.classes]


def _badges(card: str) -> list[str]:
    """The text of each badge inside the card's thumbnail frame, left to right."""
    [frame] = _Fragment(card).find_all(cls="img-frame")
    return [badge.text for badge in frame.find_all(cls="card-badge")]


_NOTE = '<div class="library-copy">'  # the page's own style block names the class, so count markup


def _card_ids(body: str) -> list[str]:
    return [re.search(r'data-ytID="(\w+)"', card).group(1) for card in _cards(body)]


_NEVER = "never gonna give you up"


def _rick_lyrics(video_id="lyricsaaaaa"):
    return _result("Rick Astley - Never Gonna Give You Up (Lyrics)", video_id)


def _rick_audio():
    return _result(
        "Never Gonna Give You Up",
        "audioaaaaaa",
        channel="Rick Astley - Topic",
        description="Provided to YouTube by RCA Records",
    )


def _rick_video():
    return _result(
        "Rick Astley - Never Gonna Give You Up (Official Video)",
        "videoaaaaaa",
        channel="Rick Astley",
        channel_verified=True,
    )


def _rick_library(*video_ids: str) -> list[str]:
    return [f"/songs/Rick Astley - Never Gonna Give You Up---{i}.mp4" for i in video_ids]


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_song_in_the_library_comes_above_the_official_video(mock_get, client):
    results = [_rick_lyrics(), _rick_audio(), _rick_video()]
    k = _karaoke_with_library(_rick_library("lyricsaaaaa"))

    body = _search_body(client, mock_get, results, k, query=_NEVER)

    assert _card_ids(body) == ["lyricsaaaaa", "videoaaaaaa", "audioaaaaaa"]
    assert "Official video" in _cards(body)[1]  # the badge stays with the video


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_songs_in_the_library_keep_the_rankings_order_among_themselves(mock_get, client):
    """YouTube had the lyrics first; the ranking lifts the video, and both are in the library."""
    other = _result("Unrelated upload", "otheraaaaaa")
    results = [other, _rick_lyrics(), _rick_audio(), _rick_video()]
    k = _karaoke_with_library(_rick_library("lyricsaaaaa", "videoaaaaaa"))

    body = _search_body(client, mock_get, results, k, query=_NEVER)

    assert _card_ids(body) == ["videoaaaaaa", "lyricsaaaaa", "otheraaaaaa", "audioaaaaaa"]


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_puts_a_second_page_song_in_the_library_first_in_its_batch(mock_get, client):
    results = (
        _filler(30)
        + _filler(10, 30)
        + [_result("Justin Timberlake - Mirrors", "uuZE_IRwLNI")]
        + _filler(19, 41)
    )
    mock_get.return_value = _karaoke_with_library([_MIRRORS])
    with patch("pikaraoke.routes.search.get_search_results", return_value=results):
        body = client.get("/search/more?search_string=mirrors").get_data(as_text=True)

    assert _card_ids(body)[0] == "uuZE_IRwLNI"
    assert f'data-file-path="{_MIRRORS}"' in _cards(body)[0]


_WNW_LYRICS = "Aladdin - A Whole New World (Lyrics)"


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_library_copy_is_noted_inside_the_card_it_matched(mock_get, client):
    results = [
        _result("Ed Sheeran - Shape of You", "shapeaaaaaa"),
        _result(_WNW_LYRICS, "aaaaaaaaaaa"),
    ]
    k = _karaoke_with_library([_MENA_WNW, _ZAYN_WNW, _MIRRORS])

    body = _search_body(client, mock_get, results, k)

    shape, wnw = _cards(body)
    assert _NOTE not in shape
    mena, zayn = _Fragment(wnw).find_all(cls="library-copy")
    assert [label.text for label in mena.find_all(cls="sr-sub")] == ["In library"]
    [name] = mena.find_all("strong")
    assert name.text.startswith("Mena Massoud, Naomi Scott - A Whole New World")
    [queue] = mena.find_all(cls="library-copy-enqueue")
    assert queue.attrs["data-file-path"] == _MENA_WNW and queue.text == "Queue"
    assert f'library-copy-enqueue" data-file-path="{_ZAYN_WNW}"' in wnw
    assert "In library:" not in body  # the old one-line note, with its name inside the sentence
    assert "Mirrors" not in body
    assert "Already in the library" not in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_noted_file_name_is_escaped_in_its_row(mock_get, client):
    path = "/songs/Mena Massoud & Naomi <Scott> - A Whole New World---mmmmmmmmmmm.mp4"

    body = _search_body(
        client, mock_get, [_result(_WNW_LYRICS, "aaaaaaaaaaa")], _karaoke_with_library([path])
    )

    assert "<strong>Mena Massoud &amp; Naomi &lt;Scott&gt; - A Whole New World" in body
    assert "<Scott>" not in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_copy_matching_several_cards_is_noted_on_the_first_only(mock_get, client):
    results = [
        _result(_WNW_LYRICS, "aaaaaaaaaaa"),
        _result("Aladdin - A Whole New World (Karaoke)", "bbbbbbbbbbb"),
    ]

    body = _search_body(client, mock_get, results, _karaoke_with_library([_MENA_WNW]))

    first, second = _cards(body)
    assert f'library-copy-enqueue" data-file-path="{_MENA_WNW}"' in first
    assert _NOTE not in second


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_card_in_the_library_is_skipped_and_the_copy_goes_to_the_next_match(mock_get, client):
    results = [
        _result("Aladdin - A Whole New World (Karaoke)", "bbbbbbbbbbb"),
        _result(_WNW_LYRICS, "aaaaaaaaaaa"),
    ]
    own = "/songs/Aladdin - A Whole New World (Lyrics)---aaaaaaaaaaa.mp4"

    body = _search_body(client, mock_get, results, _karaoke_with_library([_MENA_WNW, own]))

    own_card, matched = _cards(body)
    assert f'data-file-path="{own}"' in own_card
    assert _NOTE not in own_card
    assert f'library-copy-enqueue" data-file-path="{_MENA_WNW}"' in matched
    assert body.count('library-copy-enqueue" data-file-path=') == 1


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_no_note_when_nothing_in_the_library_looks_like_a_result(mock_get, client):
    results = [_result("Ed Sheeran - Shape of You", "aaaaaaaaaaa")]
    k = _karaoke_with_library([_MENA_WNW, _MIRRORS])

    assert _NOTE not in _search_body(client, mock_get, results, k)


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_no_note_for_a_song_a_result_already_matches_by_id(mock_get, client):
    """A result's own card says Queue; another card would repeat that song as a note."""
    results = [
        _result("Justin Timberlake - Mirrors (Lyrics)", "uuZE_IRwLNI"),
        _result("Justin Timberlake - Mirrors (Karaoke)", "bbbbbbbbbbb"),
    ]
    k = _karaoke_with_library([_MIRRORS])

    body = _search_body(client, mock_get, results, k)

    assert _NOTE not in body
    assert f'data-file-path="{_MIRRORS}"' in _cards(body)[0]  # the row's own button


@pytest.mark.parametrize(
    "path",
    [
        "/songs/Justin Timberlake - Mirrors (Official Video) [uuZE_IRwLNI].mp4",
        "/songs/Pop/Justin Timberlake - Mirrors (Official Video)---uuZE_IRwLNI.mp4",
    ],
    ids=["bracketed-id", "subfolder"],
)
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_row_not_the_note_offers_a_file_find_by_id_misses(mock_get, client, path):
    """find_by_id sees only top-level ---ID files; the row must still find this one."""
    results = [_result("Justin Timberlake - Mirrors (Lyrics)", "uuZE_IRwLNI")]

    body = _search_body(client, mock_get, results, _karaoke_with_library([path]))

    assert _NOTE not in body
    assert f'data-file-path="{path}"' in body  # the row's own button


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_at_most_three_library_copies_are_noted_on_a_page(mock_get, client):
    titles = ["Rainbow Road", "Silver Lining", "Golden Hour", "Midnight Train"]
    library = [f"/songs/Singer {n} - {t}---{n:0>11}.mp4" for n, t in enumerate(titles)]
    results = [_result(f"{t} (Lyrics)", f"{n:a>11}") for n, t in enumerate(titles)]

    body = _search_body(client, mock_get, results, _karaoke_with_library(library))

    assert body.count(_NOTE) == body.count('library-copy-enqueue" data-file-path=') == 3


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_notes_no_library_copy(mock_get, client):
    results = _filler(30) + [_result(_WNW_LYRICS, "aaaaaaaaaab")] + _filler(29, 31)
    mock_get.return_value = _karaoke_with_library([_MENA_WNW])
    with patch("pikaraoke.routes.search.get_search_results", return_value=results):
        body = client.get("/search/more?search_string=whole+new+world").get_data(as_text=True)

    assert "library-copy" not in body  # a /search/more answer has no page shell, so no style block


# ---------------------------------------------------------------------------
# Result cards
# ---------------------------------------------------------------------------


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_card_offers_queue_only_for_a_library_copy_and_queue_dots_for_the_dialog(mock_get, client):
    results = [
        _result("Justin Timberlake - Mirrors", "uuZE_IRwLNI", "JT Channel", "8:04"),
        _result("Africa", "FTQbiNvZqaY", channel="", duration=""),
    ]

    body = _search_body(client, mock_get, results, _karaoke_with_library([_MIRRORS]))

    library_card, other_card = re.findall(r"<li data-ytID=.*?</li>", body, re.S)
    assert f'data-file-path="{_MIRRORS}"' in library_card
    assert re.search(r'is-success search_result_items_enqueue">Queue</button>', library_card)
    assert "search_result_items_select" not in library_card
    assert "8:04" in library_card
    assert "JT Channel" in library_card
    assert "data-file-path" not in other_card
    assert re.search(r'is-success search_result_items_select">Queue…</button>', other_card)
    assert "search_result_items_enqueue" not in other_card
    assert "duration-badge" not in other_card  # no duration, no badge
    assert "sr-sub" not in other_card  # no channel, no channel line
    assert "data-index" not in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_card_carries_its_channel_for_the_lyrics_search(mock_get, client):
    """The page sends the channel with the title; a channel with a quote must not break the tag."""
    results = [
        _result("Some Song", "aaaaaaaaaaa", channel='Dave "D" Band'),
        _result("Other Song", "bbbbbbbbbbb", channel=""),
    ]

    body = _search_body(client, mock_get, results, _karaoke_with_library([]))

    first, second = re.findall(r"<li data-ytID=[^>]*>", body)
    assert 'data-ytChannel="Dave &#34;D&#34; Band"' in first
    assert 'data-ytChannel=""' in second


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_chinese_video_card_says_so_for_the_dialog(mock_get, client):
    """The dialog must know before Genius answers, or Queue could take the caption shortcut."""
    results = [
        _result("周杰倫 晴天", "aaaaaaaaaaa", channel="周杰倫 Jay Chou"),
        _result("Never Gonna Give You Up", "bbbbbbbbbbb"),
        _result("月亮代表我的心", "ccccccccccc", channel="鄧麗君 Teresa Teng テレサ・テン"),
        _result("米津玄師 - Lemon レモン", "ddddddddddd", channel="米津玄師"),
    ]

    body = _search_body(client, mock_get, results, _karaoke_with_library([]))

    flags = [" data-chinese=" in tag for tag in re.findall(r"<li data-ytID=[^>]*>", body)]
    assert sorted(flags) == [False, False, True, True]
    assert 'data-ytID="bbbbbbbbbbb"' in body
    assert (
        ' data-chinese="1"' not in re.search(r"<li data-ytID=\"bbbbbbbbbbb\"[^>]*>", body).group()
    )


def test_the_dialog_script_never_offers_captions_for_a_chinese_song():
    """The dialog's rules, as the script states them (a Chinese song takes Genius lyrics only)."""
    template = os.path.join(os.path.dirname(pikaraoke.__file__), "templates", "search.html")
    with open(template, encoding="utf-8") as f:
        code = f.read()

    assert 'chinese: $li.attr("data-chinese") === "1"' in code
    assert 'return d.caption === "passed" && !d.chinese;' in code
    assert "choice.language = d.language" in code
    assert "(isChinese(d) && d.language === null)" in code
    assert "video_title: d.title" in code


def test_the_dialog_says_a_genius_outage_instead_of_showing_an_empty_list():
    """/lyrics_search's 503 reaches the guest on both searches: the title's and the typed one.

    The Repair and needs-a-pick pages read the server's message the same way, with the shared
    "Search failed. Try again." as the fallback.
    """
    template = os.path.join(os.path.dirname(pikaraoke.__file__), "templates", "search.html")
    with open(template, encoding="utf-8") as f:
        code = f.read()

    assert code.count("libraryPages.errorOf(xhr, TEXT.searchFailed)") == 2
    assert 'd.geniusError = found.error || "";' in code
    assert 'id="lyrics-genius-error"' in code
    # An outage is not "found nothing": neither the empty line nor the title-none note says so.
    assert '$("#lyrics-empty").toggleClass("is-hidden", offers || !!d.geniusError);' in code
    assert 'else if (!typed && !d.geniusError) shown["title-none"] = true;' in code


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_show_more_card_carries_its_channel_too(mock_get, client):
    results = _filler(30) + [_result("Late Song", "lateaaaaaaa", channel="Late Channel")]
    resp, _ = _more_body(client, mock_get, results)

    assert 'data-ytChannel="Late Channel"' in resp.get_data(as_text=True)


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_card_carries_its_length_for_the_dialog(mock_get, client):
    """The dialog opens from the card alone, so the length rides on it; none stays empty."""
    results = [
        _result("Some Song", "aaaaaaaaaaa", duration="4:55"),
        _result("Other Song", "bbbbbbbbbbb", duration=""),
    ]

    body = _search_body(client, mock_get, results, _karaoke_with_library([]))

    first, second = re.findall(r"<li data-ytID=[^>]*>", body)
    assert 'data-ytDuration="4:55"' in first
    assert 'data-ytDuration=""' in second


@pytest.mark.parametrize("page", ["search", "more"])
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_every_card_has_one_play_button_in_its_frame_and_no_thumbnail_link(mock_get, client, page):
    """The play button is the thumbnail's one control (it starts the card's preview), on a card
    in the library and one not, on the first page and on Show more. The thumbnail carries no
    link of its own to open the dialog from."""
    mirrors = _result("Justin Timberlake - Mirrors", "uuZE_IRwLNI")
    library = _karaoke_with_library([_MIRRORS])
    if page == "search":
        body = _search_body(client, mock_get, [mirrors, *_filler(2)], library)
    else:
        mock_get.return_value = library
        with patch(
            "pikaraoke.routes.search.get_search_results",
            return_value=_filler(30) + [mirrors, *_filler(2, 31)],
        ):
            body = client.get("/search/more?search_string=mirrors").get_data(as_text=True)

    cards = _cards(body)
    assert len(cards) == 3
    assert f'data-file-path="{_MIRRORS}"' in cards[0]  # an owned card is among them
    assert "data-file-path" not in cards[1]
    for card in cards:
        frame = re.search(r'<div class="img-frame">.*?</div>', card, re.S).group(0)
        buttons = re.findall(r'<button type="button" class="card-play" aria-label="[^"]+">', frame)
        assert len(buttons) == 1
        assert card.count('class="card-play"') == 1  # none outside the frame
        assert "data-url" not in card


_RICK = "Rick Astley - Never Gonna Give You Up"


def _page_cards(client, mock_get, page, results, library=()):
    """The cards of /search, or of /search/more with `results` on the second page."""
    mock_get.return_value = _karaoke_with_library(list(library))
    if page == "search":
        fetched, url = results, f"/search?search_string={quote(_NEVER)}"
    else:
        # The first page names the act (as the ranking's vote needs); `results` are page two.
        voters = [
            _result(f"{_RICK} (Lyrics)", i, channel="Lyrics Co", channel_verified=True)
            for i in _ids(3, 200)
        ]
        fetched = voters + _filler(27, 300) + results
        url = f"/search/more?search_string={quote(_NEVER)}"
    with patch("pikaraoke.routes.search.get_search_results", return_value=fetched):
        with patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke"):
            return _cards(client.get(url).get_data(as_text=True))


def _card_by_id(cards: list[str], video_id: str) -> str:
    return next(card for card in cards if f'data-ytID="{video_id}"' in card)


@pytest.mark.parametrize("page", ["search", "more"])
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_card_in_the_library_has_one_in_library_badge_in_its_frame_and_no_other_does(
    mock_get, client, page
):
    results = [_result("Justin Timberlake - Mirrors", "uuZE_IRwLNI"), *_filler(2, 100)]

    cards = _page_cards(client, mock_get, page, results, [_MIRRORS])

    assert len(cards) == 3
    assert _badges(_card_by_id(cards, "uuZE_IRwLNI")) == ["In library"]
    assert all(_badges(card) == [] for card in cards if "uuZE_IRwLNI" not in card)


@pytest.mark.parametrize("page", ["search", "more"])
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_an_official_card_has_its_badge_in_the_frame_and_no_tag_in_the_channel_line(
    mock_get, client, page
):
    """Official moved from beside the channel onto the thumbnail; with In library, that one
    comes first. Audio from a label's topic channel reads Official audio."""
    results = [_rick_lyrics(), _rick_audio(), _rick_video()]
    library = _rick_library("videoaaaaaa")

    owned = _page_cards(client, mock_get, page, results, library)
    video = _card_by_id(owned, "videoaaaaaa")
    audio = _card_by_id(owned, "audioaaaaaa")
    plain = _card_by_id(owned, "lyricsaaaaa")
    assert _badges(video) == ["In library", "Official video"]  # both, in that order
    assert _badges(audio) == ["Official audio"]
    assert _badges(plain) == []
    for card in (video, audio, plain):
        [meta] = _Fragment(card).find_all(cls="search_result_items_meta")
        assert not meta.find_all(cls="tag")
    [channel] = _Fragment(video).find_all(cls="sr-sub")
    assert channel.text == "Rick Astley"
    assert not [c for c in channel.children if not isinstance(c, str)]  # no element beside the name

    alone = _page_cards(client, mock_get, page, results)
    assert _badges(_card_by_id(alone, "videoaaaaaa")) == ["Official video"]


@pytest.mark.parametrize("page", ["search", "more"])
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_no_card_links_to_youtube(mock_get, client, page):
    """The thumbnail's play button previews the video in the card; a link would leave the app."""
    cards = _page_cards(client, mock_get, page, [_rick_lyrics(), _rick_video()])

    assert len(cards) == 2
    for card in cards:
        assert not _Fragment(card).find_all("a")
        assert "YouTube ↗" not in card


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_card_with_a_library_copy_offers_a_grey_download_and_the_rest_a_green_queue(
    mock_get, client
):
    """Download… steers a guest to the copy the library has; the dialog still opens from it."""
    results = [
        _result(_WNW_LYRICS, "aaaaaaaaaaa"),
        _result("Ed Sheeran - Shape of You", "shapeaaaaaa"),
        _result("Justin Timberlake - Mirrors", "uuZE_IRwLNI"),
    ]

    cards = _page_cards(client, mock_get, "search", results, [_MENA_WNW, _MIRRORS])

    def button(video_id):
        [found] = _Fragment(_card_by_id(cards, video_id)).find_all(
            "button", cls="search_result_items_select"
        ) or _Fragment(_card_by_id(cards, video_id)).find_all(
            "button", cls="search_result_items_enqueue"
        )
        return found

    noted = button("aaaaaaaaaaa")
    assert noted.text == "Download…" and "is-success" not in noted.classes
    assert "search_result_items_select" in noted.classes
    plain = button("shapeaaaaaa")
    assert plain.text == "Queue…" and "is-success" in plain.classes
    assert "search_result_items_select" in plain.classes
    owned = button("uuZE_IRwLNI")
    assert owned.text == "Queue" and "is-success" in owned.classes
    assert "search_result_items_enqueue" in owned.classes


@pytest.mark.parametrize("page", ["search", "more"])
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_cards_title_and_channel_use_the_shared_row_text_classes(mock_get, client, page):
    results = [
        _result("Africa", "FTQbiNvZqaY", channel="Toto"),
        _result("No Channel", "bbbbbbbbbbb", channel=""),
    ]

    cards = _page_cards(client, mock_get, page, results)

    africa = _Fragment(_card_by_id(cards, "FTQbiNvZqaY"))
    assert [n.text for n in africa.find_all(cls="sr-title")] == ["Africa"]
    assert [n.text for n in africa.find_all(cls="sr-sub")] == ["Toto"]
    unnamed = _Fragment(_card_by_id(cards, "bbbbbbbbbbb"))
    assert [n.text for n in unnamed.find_all(cls="sr-title")] == ["No Channel"]
    assert unnamed.find_all(cls="sr-sub") == []


@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_dialog_is_on_every_page_and_outside_the_results_a_visit_saves(mock_get, _site, client):
    """Show more saves #container_search_result for a return visit; a saved copy that held the
    dialog would put a second one on the page, and a page with no results would have none."""
    bare = client.get("/search")
    assert bare.status_code == 200
    assert _ancestor_ids(bare.get_data(as_text=True), "modal-js-example") is not None

    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    assert "container_search_result" not in _ancestor_ids(body, "modal-js-example")
    assert body.count('id="modal-js-example"') == 1


@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_one_card_player_is_on_every_page_outside_the_results_a_visit_saves(
    mock_get, _site, client
):
    """The player moves into the card that previews, so it must not be inside the saved copy
    either; its video has no native controls (a tap on one would reach the page as a tap on the
    video), and the page's own bar has labelled controls."""
    bare = client.get("/search").get_data(as_text=True)
    results = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    for body in (bare, results):
        assert body.count('id="card-player"') == 1
        assert "container_search_result" not in (_ancestor_ids(body, "card-player") or [])
        assert _ancestor_ids(body, "card-player") is not None
        video = re.search(r'<video id="card-video"[^>]*>', body).group(0)
        assert "playsinline" in video and " muted" in video
        assert "controls" not in video
        bar = re.search(r'<div id="card-bar">(.*?)</div>', body, re.S).group(1)
        buttons = re.findall(r"<button[^>]*>", bar)
        assert len(buttons) == 2
        assert all('type="button"' in b and 'aria-label="' in b for b in buttons)
        seek = re.search(r"<input[^>]*>", bar).group(0)
        assert 'type="range"' in seek and 'aria-label="' in seek


@patch("pikaraoke.routes.search.get_site_name", return_value="PiKaraoke")
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_dialog_has_its_info_notes_and_the_library_pages_script(mock_get, _site, client):
    """The dialog's (i) is the shared info_tip macro (its styles and script come from
    base.html), with one line per reason the list can give; the page loads library-pages.js
    for the Genius hit's byline."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    assert 'src="/static/library-pages.js"' in body
    notes = set(re.findall(r'class="info-tip-line" data-note="([a-z-]+)"', body))
    assert notes == {
        "passed",
        "sparse",
        "failed",
        "none",
        "title-hits",
        "title-none",
        "typed-hits",
        "lrclib",
        "lrclib-typed",
        "chinese",
        "empty",
    }
    # The captions view's note and the list view's both give "passed"; the join form's (i)s,
    # from base.html, give no reason lines.
    assert body.count('data-note="passed"') == 2


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_dialog_offers_lyrics_only_and_no_raw_transcription(mock_get, client):
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    for gone in ("__raw__", "Raw Transcription", "Other Options", "__custom__"):
        assert gone not in body
    # The typed search's own Enter handler binds to this id.
    assert body.count('id="lyrics-custom-input"') == 1


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_dialog_has_one_labelled_close_button_inside_its_card_and_no_bulma_close(
    mock_get, client
):
    """The X sits at the card's top right, inside it (Bulma's .modal-close hung off the page
    corner); a tap on the backdrop closes the dialog as well."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    page = _Fragment(body)
    [dialog] = page.find_all(id="modal-js-example")
    [card] = dialog.find_all(cls="modal-content")
    [close] = card.find_all(id="modal-close")
    assert close.tag == "button" and close.attrs["type"] == "button"
    assert close.attrs["aria-label"] == "Close"
    assert page.find_all(id="modal-close") == [close]  # the one close button on the page
    assert dialog.find_all(cls="modal-background")  # the backdrop still closes it
    assert not page.find_all(cls="modal-close")
    assert ".modal-close" not in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_typed_lyrics_search_is_one_row_with_a_plain_button(mock_get, client):
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    page = _Fragment(body)
    [row] = page.find_all(id="lyrics-custom-row")
    assert len(row.find_all(id="lyrics-custom-input")) == 1
    [button] = row.find_all(id="lyrics-custom-btn")
    assert "is-warning" not in button.classes
    [dialog] = page.find_all(id="modal-js-example")
    assert not dialog.find_all(cls="has-addons")


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_dialogs_queue_button_takes_its_colour_from_the_box_not_the_markup(mock_get, client):
    """Green means a tap that queues (decision 17): the script sets is-success beside the label
    from the box, so the markup carries no colour of its own (is-primary would stay on when the
    box is unticked and the button should be plain)."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    button = re.search(r'<button id="lyrics-queue-btn"[^>]*>', body).group(0)
    assert not re.search(r"is-(primary|success|info|link|warning|danger)", button)


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_dialog_offers_lrclib_lyrics_to_a_chinese_video_with_no_preselected_hit(
    mock_get, client
):
    """The list gets an LRCLIB group (up to five rows) once Genius answers with no preselect for
    a Chinese video, hits or not; Queue sends its record id, with the language. A typed search
    asks Genius and LRCLIB with the text as typed, and its answers replace both groups."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    assert "if (found.preselect === null && d.chinese) {" in body
    assert "d.lrclib.slice(0, LRCLIB_ROWS_SHOWN)" in body and "var LRCLIB_ROWS_SHOWN = 5;" in body
    assert "choice = { lrclib_id: parseInt(picked.slice(7), 10) };" in body
    assert "askLrclibLyrics(d, { q: query }" in body
    assert "d.lrclib = answers.rows;" in body
    assert 'data-note="lrclib"' in body and 'data-note="lrclib-typed"' in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_dialog_has_one_hidden_error_line_after_queue(mock_get, client):
    """Queue waits for the download's answer, so a failure has somewhere to say why: one hidden
    line under the button, inside the lyrics section, announced to screen readers."""
    body = _search_body(client, mock_get, _RESULTS, _karaoke_with_library([]))

    assert body.count('id="lyrics-send-error"') == 1
    assert "lyrics-section" in _ancestor_ids(body, "lyrics-send-error")
    line = re.search(r'<p id="lyrics-send-error"[^>]*>', body).group(0)
    assert "is-hidden" in line and 'role="alert"' in line
    assert body.index('id="lyrics-queue-btn"') < body.index('id="lyrics-send-error"')


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_the_official_video_comes_first_and_audio_beside_it_keeps_its_place_with_a_badge(
    mock_get, client
):
    lyrics = _result("Rick Astley - Never Gonna Give You Up (Lyrics)", "lyricsaaaaa")
    audio = _result(
        "Never Gonna Give You Up",
        "audioaaaaaa",
        channel="Rick Astley - Topic",
        description="Provided to YouTube by RCA Records",
    )
    video = _result(
        "Rick Astley - Never Gonna Give You Up (Official Video)",
        "videoaaaaaa",
        channel="Rick Astley",
        channel_verified=True,
    )

    body = _search_body(
        client,
        mock_get,
        [lyrics, audio, video],
        _karaoke_with_library([]),
        query="never gonna give you up",
    )

    cards = re.findall(r"<li data-ytID=.*?</li>", body, re.S)
    assert [re.search(r'data-ytID="(\w+)"', c).group(1) for c in cards] == [
        "videoaaaaaa",
        "lyricsaaaaa",
        "audioaaaaaa",
    ]
    assert "Official video" in cards[0]
    assert "Official" not in cards[1]
    assert "Official audio" in cards[2]


# ---------------------------------------------------------------------------
# Show more: /search/more and the button that calls it
# ---------------------------------------------------------------------------


def _ids(n: int, start: int = 0) -> list[str]:
    return [f"{i:a>11}" for i in range(start, start + n)]


def _filler(n: int, start: int = 0) -> list[SearchResult]:
    return [_result(f"Unrelated upload {video_id}", video_id) for video_id in _ids(n, start)]


def _more_body(client, mock_get, fetch, query="some song"):
    """GET /search/more with ``get_search_results`` patched to ``fetch`` (result or exception)."""
    mock_get.return_value = _karaoke_with_library([])
    patch_kwargs = (
        {"side_effect": fetch} if isinstance(fetch, Exception) else {"return_value": fetch}
    )
    with patch("pikaraoke.routes.search.get_search_results", **patch_kwargs) as search_mock:
        resp = client.get(f"/search/more?search_string={quote(query)}")
    return resp, search_mock


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_returns_the_second_page_cards_without_the_page_shell(mock_get, client):
    resp, search_mock = _more_body(client, mock_get, _filler(60))

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "<html" not in body
    assert search_mock.call_args.args == ("some song", 60)
    assert re.findall(r'<li data-ytID="(\w+)"', body) == _ids(30, start=30)


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_votes_the_originals_over_the_first_page_and_ranks_the_second(mock_get, client):
    """Over all 60 rows Beta would win the vote; the first page's 30 name Alpha."""
    first_page = [
        _result("Alpha - Some Song (Lyrics)", i, channel="Lyrics Co", channel_verified=True)
        for i in _ids(3)
    ] + _filler(27, start=3)
    beta = [
        _result("Beta - Some Song (Official Video)", i, channel="Beta", channel_verified=True)
        for i in _ids(6, start=30)
    ]
    alpha_video = _result(
        "Alpha - Some Song (Official Video)", "alphavideo1", channel="Alpha", channel_verified=True
    )
    second_page = beta + _filler(23, start=36) + [alpha_video]

    resp, _ = _more_body(client, mock_get, first_page + second_page)

    ids = re.findall(r'<li data-ytID="(\w+)"', resp.get_data(as_text=True))
    assert ids == ["alphavideo1"] + [r.id for r in second_page[:-1]]


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_leaves_second_page_audio_in_place_when_the_first_page_lifted_a_video(
    mock_get, client
):
    """Audio goes first only on a page with no official video; page two follows page one."""
    first_page = [
        _result(
            "Alpha - Some Song (Official Video)", "alphavideo1", "Alpha", channel_verified=True
        ),
        _result("Some Song", "alphaaudio1", channel="Alpha - Topic"),
        _result("Some Song", "alphaaudio2", channel="Alpha - Topic"),
    ] + _filler(27, start=3)
    second_page = _filler(29, start=30) + [
        _result("Some Song", "alphaaudio3", channel="Alpha - Topic")
    ]

    resp, _ = _more_body(client, mock_get, first_page + second_page)

    body = resp.get_data(as_text=True)
    ids = re.findall(r'<li data-ytID="(\w+)"', body)
    assert ids == [r.id for r in second_page]
    assert "Official audio" in re.findall(r"<li data-ytID=.*?</li>", body, re.S)[-1]


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_answers_502_when_yt_dlp_fails(mock_get, client):
    resp, _ = _more_body(client, mock_get, subprocess.CalledProcessError(1, "yt-dlp"))

    assert resp.status_code == 502


@pytest.mark.parametrize("n_results, button", [(30, True), (29, False), (0, False)])
@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_page_one_offers_show_more_only_when_youtube_filled_it(mock_get, client, n_results, button):
    # a query with a quote, ampersand and angle bracket: the button must carry it intact
    query = 'Rock "n" Roll & <b>'

    body = _search_body(client, mock_get, _filler(n_results), _karaoke_with_library([]), query)

    assert ('id="show-more"' in body) is button
    if button:
        assert 'data-search-string="Rock &#34;n&#34; Roll &amp; &lt;b&gt;"' in body


# A channel in the results is not a card
# ---------------------------------------------------------------------------

_CHANNEL_ID = "UC" + "c" * 22


def _channel_row(title: str = "Some Act") -> SearchResult:
    """A search can return the act's channel itself: a 24-character ID and a /channel/ URL."""
    return SearchResult(
        title=title,
        url=f"https://www.youtube.com/channel/{_CHANNEL_ID}",
        id=_CHANNEL_ID,
        channel=title,
        duration="",
        channel_verified=True,
        description="",
    )


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_a_channel_row_is_no_card_and_does_not_hide_show_more(mock_get, client):
    results = _filler(10) + [_channel_row()] + _filler(19, start=10)
    assert len(results) == 30

    body = _search_body(client, mock_get, results, _karaoke_with_library([]))

    assert _card_ids(body) == _ids(29)
    assert _CHANNEL_ID not in body
    assert 'id="show-more"' in body


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_shows_every_second_page_row_when_a_channel_row_is_on_the_first_page(mock_get, client):
    """Fetched rows 31-60, none skipped: the first page's dropped row does not shift the cut."""
    results = [_channel_row()] + _filler(29) + _filler(30, start=29)

    resp, _ = _more_body(client, mock_get, results)

    assert re.findall(r'<li data-ytID="(\w+)"', resp.get_data(as_text=True)) == _ids(30, start=29)


@patch("pikaraoke.routes.search.get_karaoke_instance")
def test_more_has_no_card_for_a_channel_row_on_the_second_page(mock_get, client):
    results = _filler(30) + _filler(10, start=30) + [_channel_row()] + _filler(19, start=40)

    resp, _ = _more_body(client, mock_get, results)

    body = resp.get_data(as_text=True)
    assert re.findall(r'<li data-ytID="(\w+)"', body) == _ids(29, start=30)
    assert _CHANNEL_ID not in body
