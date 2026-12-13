"""Bilibili links as the Advanced box takes them.

Turns any accepted form into the one link yt-dlp reads and the ID the song's filename carries
(a single part of a video, see :class:`BiliLink`). Pure: no Flask imports.
"""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

# The BV prefix is case-insensitive in a link; the ten characters after it are not.
BV_RE = re.compile(r"[bB][vV]([0-9A-Za-z]{10})")

# A Bilibili song's filename ID: the BV ID, plus ``_pN`` for part N > 1.
FILE_ID_PATTERN = r"BV[0-9A-Za-z]{10}(?:_p[1-9][0-9]*)?"

_HOSTS = frozenset({"bilibili.com", "www.bilibili.com", "m.bilibili.com"})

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
    try:
        parsed = urlparse(url if "://" in url else f"https://{url}")
        host = (parsed.hostname or "").lower()
    except ValueError:  # pasted text like "https://[x": not a link
        return None
    if host not in _HOSTS:
        return None
    path = _VIDEO_PATH_RE.fullmatch(parsed.path)
    bv = BV_RE.fullmatch(path.group(1)) if path else None
    if not bv:
        return None
    p = parse_qs(parsed.query).get("p", ["1"])[0]
    part = int(p) if p.isascii() and p.isdigit() and int(p) >= 1 else 1
    return BiliLink(f"BV{bv.group(1)}", part)
