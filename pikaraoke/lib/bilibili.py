"""Bilibili links as the Advanced box takes them.

Finds a link in whatever was pasted and turns any accepted form into the one link yt-dlp reads
and the ID the song's filename carries (a single part of a video, see :class:`BiliLink`).
Only :func:`resolve_short` touches the network. No Flask imports.
"""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlparse

import requests

_BV_BODY = r"[0-9A-Za-z]{10}"
# The BV prefix is case-insensitive in a link; the ten characters after it are not.
BV_RE = re.compile(rf"[bB][vV]({_BV_BODY})")
BV_PATTERN = rf"BV{_BV_BODY}"

# A Bilibili song's filename ID: the BV ID, plus ``_pN`` for part N > 1. ``_p1`` is accepted
# because yt-dlp's own ``%(id)s`` names part 1 that way; ``extract_video_id`` drops it.
FILE_ID_PATTERN = rf"{BV_PATTERN}(?:_p[1-9][0-9]*)?"

_HOSTS = frozenset({"bilibili.com", "www.bilibili.com", "m.bilibili.com"})
_SHORT_HOST = "b23.tv"
_MAX_REDIRECTS = 3
_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0"

# A Bilibili or b23.tv link inside pasted text, up to the first character a URL can't hold (a
# Share button's "】", a space). The lookbehind keeps a host from starting inside a longer one
# or inside another site's path (``evil.com/www.bilibili.com/...``).
_URL_CHARS = r"[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]"
_LINK_RE = re.compile(
    r"(?<![A-Za-z0-9.@/-])(?:https?://)?(?:[A-Za-z0-9-]+\.)*"
    rf"(?:bilibili\.com|{re.escape(_SHORT_HOST)})(?![A-Za-z0-9.-])(?:[/?#]{_URL_CHARS}*)?",
    re.IGNORECASE,
)

# ``/video/<BV>``, optionally behind a two-letter language segment (``/en/video/``).
_VIDEO_PATH_RE = re.compile(r"/(?:[A-Za-z]{2}/)?video/([^/]+)/?")


@dataclass(frozen=True)
class BiliLink:
    """One part of a Bilibili video."""

    bvid: str  # "BV" + 10 characters, prefix normalised to "BV"
    part: int = 1

    @property
    def file_id(self) -> str:
        """The ID the song's filename ends in: ``bvid``, with ``_pN`` from part 2 on."""
        return self.bvid if self.part == 1 else f"{self.bvid}_p{self.part}"

    @property
    def url(self) -> str:
        """The one link form yt-dlp's Bilibili extractor reads, whatever the pasted form was."""
        return f"https://www.bilibili.com/video/{self.bvid}?p={self.part}"


def parse_link(url: str) -> BiliLink | None:
    """The video part a Bilibili link points at; None for anything else.

    ``av`` links, space and festival pages, ``bilibili.tv`` and non-Bilibili links are None. The
    part is the ``p`` query value when it is a whole number from 1, else 1.
    """
    if _host(url) not in _HOSTS:
        return None
    parsed = urlparse(_with_scheme(url))  # cannot raise: _host parsed it
    path = _VIDEO_PATH_RE.fullmatch(parsed.path)
    bv = BV_RE.fullmatch(path.group(1)) if path else None
    if not bv:
        return None
    p = parse_qs(parsed.query).get("p", ["1"])[0]
    part = int(p) if p.isascii() and p.isdigit() and int(p) >= 1 else 1
    return BiliLink(f"BV{bv.group(1)}", part)


class BilibiliLinkError(Exception):
    """A pasted Bilibili link the app can't download; ``reason`` is "not_video" or "short_link"."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


def _with_scheme(url: str) -> str:
    """A pasted link without a scheme (``www.bilibili.com/...``) as ``https://``."""
    return url if "://" in url else f"https://{url}"


def _host(url: str) -> str:
    try:
        return (urlparse(_with_scheme(url)).hostname or "").lower()
    except ValueError:  # pasted text like "https://[x": not a link
        return ""


def _is_bilibili_host(host: str) -> bool:
    return host == "bilibili.com" or host.endswith(".bilibili.com")


def _is_short_host(host: str) -> bool:
    return host == _SHORT_HOST or host.endswith(f".{_SHORT_HOST}")


def find_link(text: str) -> str | None:
    """The first Bilibili or b23.tv link in pasted text, None when there is none.

    The Bilibili app's Share button copies text like ``【title-哔哩哔哩】 https://b23.tv/AbCdEf``,
    and a phone paste into the Advanced box lands after its prefilled YouTube link, so the link
    is looked for, not assumed to be the whole text.
    """
    match = _LINK_RE.search(text)
    return match.group(0).rstrip(".,;:!?)]'") if match else None


def resolve_short(url: str) -> str:
    """Follow a b23.tv share link to the Bilibili link it points at.

    Redirects are followed by hand, at most three, and each must stay on a ``b23.tv`` or
    ``bilibili.com`` host, so a pasted link can't make the server fetch anywhere else.
    """
    current = _with_scheme(url)
    for _ in range(_MAX_REDIRECTS):
        try:
            with requests.get(
                current,
                allow_redirects=False,
                timeout=10,
                stream=True,
                headers={"User-Agent": _USER_AGENT},
            ) as response:
                status, location = response.status_code, response.headers.get("Location")
        except requests.RequestException as e:
            raise BilibiliLinkError("short_link", str(e)) from e
        if not 300 <= status < 400 or not location:
            raise BilibiliLinkError("short_link", f"{current} answered {status}, not a redirect")
        current = urljoin(current, location)
        host = _host(current)
        if _is_bilibili_host(host):
            return current
        if not _is_short_host(host):
            raise BilibiliLinkError("short_link", f"redirect to {host or current!r}")
    raise BilibiliLinkError("short_link", f"more than {_MAX_REDIRECTS} redirects")


def link_from_text(text: str) -> BiliLink | None:
    """The video part a pasted text links to, or None when it holds no Bilibili link.

    Raises :class:`BilibiliLinkError` when it holds one the app can't download: a link that is
    not a video (an ``av`` link, a space or festival page) or a b23.tv link that won't resolve.
    """
    found = find_link(text)
    if found is None:
        return None
    if _is_short_host(_host(found)):
        found = resolve_short(found)
    link = parse_link(found)
    if link is None:
        raise BilibiliLinkError("not_video", found)
    return link
