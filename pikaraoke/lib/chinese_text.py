"""Chinese text tests: does a title or a lyric call for Mandarin/Cantonese character timing.

Pure string functions, shared by the pages' server side, the backstop and the align stage so
the trigger has one definition. Units follow the probe's lyric sheet (scripts/zh_probe/sheet.py
on chinese_karaoke): a Han character or a Latin word, plus each kana character here.
"""

import re
from functools import lru_cache

# The two languages a user can pick; codes are what the songs table stores.
LANGUAGES = ("zh", "yue")

HAN_CHARS = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f"
KANA_CHARS = "\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f"

_HAN_RE = re.compile(f"[{HAN_CHARS}]")
_KANA_RE = re.compile(f"[{KANA_CHARS}]")
_UNIT_RE = re.compile(f"[{HAN_CHARS}{KANA_CHARS}]|[A-Za-z]+(?:'[A-Za-z]+)*")

_MIN_HAN_SHARE = 0.5
_MAX_KANA_SHARE = 0.1


def has_han(text: str | None) -> bool:
    return bool(text) and _HAN_RE.search(text) is not None


def han_runs(text: str, min_len: int = 2) -> list[str]:
    """The runs of ``min_len`` or more Han characters in ``text``, in order."""
    return re.findall(f"[{HAN_CHARS}]{{{min_len},}}", text)


@lru_cache(maxsize=1)
def _t2s():
    """OpenCC's Traditional-to-Simplified converter, built once (loading its tables is slow)."""
    from opencc import OpenCC  # Imported here: only the Chinese lyric search needs it.

    return OpenCC("t2s")


def to_simplified(text: str) -> str:
    """``text`` with its Traditional characters converted to Simplified."""
    return _t2s().convert(text)


def has_kana(text: str | None) -> bool:
    return bool(text) and _KANA_RE.search(text) is not None


def title_triggers(
    title: str | None,
    channel: str | None,
    genius_title: str | None = None,
    genius_artist: str | None = None,
) -> bool:
    """Whether a video (and its Genius match, once known) is probably a Chinese song.

    Han in any of the four, and no kana in the YouTube title. The veto reads the title only: a
    kana channel name (Teresa Teng's) must not hide a Chinese title. A Japanese song with an
    all-kanji title still triggers; the lyric text test then sends it the normal way.
    """
    if has_kana(title):
        return False
    return any(has_han(text) for text in (title, channel, genius_title, genius_artist))


def is_chinese_text(text: str) -> bool:
    """Whether lyric text is Chinese: Han units at least half of all, and almost no kana.

    Japanese lyrics run far above the kana limit; a stray の in a Chinese lyric is far below
    it. An English lyric with one Chinese line stays under the Han share.
    """
    han = kana = other = 0
    for match in _UNIT_RE.finditer(text):
        unit = match.group()
        if _HAN_RE.fullmatch(unit):
            han += 1
        elif _KANA_RE.fullmatch(unit):
            kana += 1
        else:
            other += 1
    if han == 0 or han < _MIN_HAN_SHARE * (han + kana + other):
        return False
    return kana < _MAX_KANA_SHARE * (han + kana)
