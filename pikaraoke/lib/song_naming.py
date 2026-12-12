"""Suggest a song's file name in the style the library already uses.

``genius_query.parse`` reads a video title or file name into parts; this module rebuilds them as
``Artist - Title (Translation) (feat. X) (Tag) (Film, Year)``, or ``Film (Year) - Title ...`` for a
film song. The naming rules are in ``plans/batch-rename.md`` section 4; what the library knows
(which films have which year, which names are artists) comes in as ``LibraryHints``.

``tests/unit/data/song_naming`` pins the behaviour per song, so the rules may be rewritten while
every ``exact`` row still holds.
"""

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache

from pikaraoke.lib.genius_query import CJK, CJK_RUN, Parsed, parse

HANGUL = re.compile(r"[가-힯]")

# 'Frozen (2013) - Let It Go': a film-first name. Only these name a film's year; a '(Film, Year)'
# suffix names the remake of a pop single ('Reflection (Mulan, 2020)' beside 'Mulan (1998)').
FILM_FIRST = re.compile(r"^(?P<film>.+?) \((?P<year>(?:19|20)\d\d)\) - ")
CURATED_FILM = re.compile(r"\(\s*[^()]+?,\s*(?:19|20)\d\d\s*\)\s*$")
FEATURED = re.compile(
    r"(?:[(\[]\s*)?(?:\b(?:feat|ft|featuring)\b\.?|\bw/)\s*(?P<who>[^()\[\]|]+?)\s*"
    r"(?=[)\]|(\[]|\s[-–—]\s|$)",
    re.I,
)
SING_ALONG = re.compile(r"(?<![a-z])sing-?along(?![a-z])", re.I)  # '_Sing-Along)' in a file name
LIVE = re.compile(r"\(\s*live\s*\)|\blive\s+(?:performance|at)\b", re.I)
END_TITLE = re.compile(r"\s*\(\s*end title\s*\)", re.I)
CANTONESE = re.compile(r"\s*\(\s*粵語版\s*\)")
# "(from DreamWorks Animation's 'TROLLS')": a studio's tie-in on a pop single, not a film's cast song
STUDIO_FILM = re.compile(r"\(\s*from\s+[^()'\"‘’“”]+?['’]s\s+['\"‘“]", re.I)
UNSAFE = re.compile(r'[?*"<>:\\]')  # what Windows file names refuse; the library lives on one
SEVERAL = re.compile(r"\s*,\s*|\s+&\s+")
# '【官方MV】': a CJK bracket of upload words only. genius_query reads any 【...】 as the song title
# ('周杰倫【雙截棍 Nunchucks】'), so these go before it parses.
JUNK_LENTICULAR = re.compile(
    r"\s*【(?:\s*(?:官方|official|music|video|mv|hd|4k|高清|完整版|歌詞|歌词|lyrics?|動態|动态"
    r"|字幕|audio|首播|版)[\s_/-]*)+】",
    re.I,
)
# 'Genius English Translations', 'Genius Romanizations': a Genius account's page, not the song's
GENIUS_ACCOUNT = re.compile(r"^Genius\b", re.I)
GENIUS_TAG = re.compile(r"\s+\([A-Z]{2,4}\)$")  # 'A-Lin (TWN)': Genius's disambiguation tag


def _key(name: str) -> str:
    return re.sub(r"\W+", "", unicodedata.normalize("NFKC", name).casefold())


@dataclass(frozen=True)
class GeniusPick:
    """The Genius song a song's alignment bundle recorded at ``lyrics.genius``."""

    artist: str
    title: str


@dataclass(frozen=True)
class LibraryHints:
    """What the library's own names say about films and artists."""

    film_years: dict[str, frozenset[int]]
    artists: frozenset[str]

    @classmethod
    def from_names(cls, names: Iterable[str]) -> "LibraryHints":
        """Read the library's display names (ID stripped, untidied)."""
        years: dict[str, set[int]] = {}
        artists: set[str] = set()
        for name in names:
            film_first = FILM_FIRST.match(name)
            if film_first:
                years.setdefault(_key(film_first["film"]), set()).add(int(film_first["year"]))
            elif " - " in name:
                left = name.split(" - ", 1)[0]
                artists.update(_key(a) for a in (left, *SEVERAL.split(left)))
        return cls({film: frozenset(ys) for film, ys in years.items()}, frozenset(artists))

    def is_film(self, name: str) -> bool:
        return _key(name) in self.film_years

    def is_artist(self, name: str) -> bool:
        return _key(name) in self.artists

    def year_of(self, film: str) -> int | None:
        """The film's year when the library names exactly one."""
        years = self.film_years.get(_key(film), frozenset())
        return next(iter(years)) if len(years) == 1 else None


def _several_artists(artist: str) -> str:
    """'A, B, C' and 'A & B' both read 'A, B & C'; a bracket (an act's members) is left alone."""
    if "(" in artist:
        return artist
    names = SEVERAL.split(artist)
    return f"{', '.join(names[:-1])} & {names[-1]}" if len(names) > 1 else artist


def _native_then_latin(artist: str) -> str:
    """'Jay Chou 周杰倫' and '周杰倫 (Jay Chou)' both read '周杰倫 Jay Chou'.

    Native first so every such song files under '#' in the A-Z bar, not scattered by the Latin name.
    Hangul is dropped when a Latin name is there: '정국 (Jung Kook)' reads 'Jung Kook', since the
    singers are not known by their Korean names.
    """
    if not CJK.search(artist):
        return _several_artists(artist)
    latin = re.sub(r"\s+", " ", re.sub(r"[()\[\]]", " ", CJK_RUN.sub(" ", artist))).strip()
    runs = [run.strip() for run in CJK_RUN.findall(artist)]
    if latin:
        runs = [run for run in runs if not HANGUL.search(run)]
    return f"{' '.join(runs)} {latin}".strip()


def _usable_pick(genius: Callable[[], GeniusPick | None]) -> GeniusPick | None:
    """The pick with Genius's own tag dropped from its artist; None for a Genius account's page."""
    pick = genius()
    if pick is None or GENIUS_ACCOUNT.match(pick.artist):
        return None
    return GeniusPick(GENIUS_TAG.sub("", pick.artist), pick.title)


def _translation(song: str, parsed: Parsed, genius: Callable[[], GeniusPick | None]) -> str:
    """The English for a native ``song``: the video's own, else the Genius pick's '<native> (<Latin>)'."""
    if parsed.alts and song == parsed.title:
        return parsed.alts[0].strip("() ")
    if CJK.search(song) and (pick := genius()):
        match = re.fullmatch(rf"{re.escape(song)}\s*\((.+)\)", pick.title.strip())
        if match:
            return match[1]
    return ""


def _tags(text: str) -> list[str]:
    """The version tags worth keeping, in the order the name writes them."""
    tags = []
    if SING_ALONG.search(text):
        tags.append("Sing-Along")
    if LIVE.search(text):
        tags.append("Live")
    if END_TITLE.search(text):
        tags.append("End Title")
    if CANTONESE.search(text):
        tags.append("粵語版")
    return tags


def _dots_before(text: str, part: str) -> str:
    """The run of dots that sits directly before ``part`` in ``text`` ('Artist - ...Title')."""
    match = re.search(rf"(\.+){re.escape(part)}", text)
    return match[1] if match else ""


def _read_sides(parsed: Parsed, hints: LibraryHints) -> tuple[str, str]:
    """(artist, title), turned round when the library knows the two sides the other way."""
    artist, title = parsed.artist, parsed.title
    if parsed.swap == "pipe" and hints.is_film(title):  # 'Mulan | I'll Make a Man Out of You'
        return title, artist
    if parsed.swap == "dash" and artist and hints.is_artist(title) and not hints.is_artist(artist):
        return title, artist  # 'You and I - Ingrid Michaelson'
    return artist, title


def _compose(artist: str, song: str, film: str, year: int | None, singer_first: bool) -> str:
    """``Artist - Song (Film, Year)``, ``Film (Year) - Song`` or just ``Song``."""
    if film and singer_first:
        return f"{_native_then_latin(artist)} - {song} ({film}, {year})"
    if film:
        # 'Camp Rock 2 - The Final Jam - Song' would read back as artist 'Camp Rock 2'
        film = film.replace(" - ", " ")
        return f"{film} ({year}) - {song}" if year else f"{film} - {song}"
    return f"{_native_then_latin(artist)} - {song}" if artist else song


def suggest_name(
    title: str, hints: LibraryHints, genius: Callable[[], GeniusPick | None] = lambda: None
) -> str | None:
    """The name the library's style gives a video title or file name; None when no song reads.

    ``genius`` reads the song's Genius pick, at most once and only when the name needs it: for the
    artist when the title names neither an artist nor a film, or for a native title's translation.
    """
    pick_once = cache(lambda: _usable_pick(genius))
    text = JUNK_LENTICULAR.sub("", re.sub(r"\bw_(?=\s)", "w/", title))
    parsed = parse(text)
    artist, song = _read_sides(parsed, hints)
    if not song:
        return None
    film, year = parsed.film, parsed.year
    if artist and STUDIO_FILM.search(text):
        film = ""
    if not film and hints.is_film(artist):
        film, artist = artist, ""
    singer_first = bool(film and artist and CURATED_FILM.search(text))
    if film and not singer_first:
        artist = ""  # film songs go film-first, the singer dropped
    elif not (artist or film) and (pick := pick_once()):
        artist = pick.artist
    year = year or (hints.year_of(film) if film else None)

    featured = FEATURED.search(text)
    extras = [
        _translation(song, parsed, pick_once),
        f"feat. {featured['who']}" if featured else "",
        *_tags(text),
    ]
    song = CANTONESE.sub("", END_TITLE.sub("", song))
    song = " ".join([_dots_before(text, song) + song, *(f"({part})" for part in extras if part)])
    name = _compose(artist, song, film, year, singer_first)
    name = UNSAFE.sub("", name.replace("’", "'").replace("‘", "'"))
    return re.sub(r"\s+", " ", name).strip()
