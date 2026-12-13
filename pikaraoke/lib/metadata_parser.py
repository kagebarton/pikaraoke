"""Song file-name helpers: regex tidying and video ID suffixes.

Pure library module — no Flask imports.
"""

import os
import re

from pikaraoke.lib import bilibili

# Pictographs and the symbol blocks titles decorate with ("▶", "★", "♥", "⬇"),
# but no CJK block, so Chinese, Japanese and Korean text stays. A zero-width joiner goes
# only when it joins emoji ("👨‍👩‍👧"); in Indic and Persian words it is part of the spelling.
_EMOJI_CHARS = (
    "\U000024C2-\U00002BFF"  # enclosed letters, shapes, symbols, dingbats, arrows
    "\U00003030\U0000303D\U00003297\U00003299"  # the emoji inside the CJK blocks
    "\U0000FE0F"  # emoji presentation selector
    "\U0001F000-\U0001FAFF"  # cards, enclosed letters, pictographs
)
EMOJI_PATTERN = re.compile(
    rf"(?:[{_EMOJI_CHARS}]|(?<=[{_EMOJI_CHARS}])\u200d|\u200d(?=[{_EMOJI_CHARS}]))+"
)

NOISE_WORDS = [
    r"\bofficial\b",
    r"\bmusic\b",
    r"\bvideo\b",
    r"\baudio\b",
    r"\blyrics?\b",
    r"\bkaraoke\b",
    r"\bkaraokê\b",
    r"\bcomplete\b",
    r"\bcompleto\b",
    r"\bao vivo\b",
    r"\blive\b",
    r"\bremix\b",
    r"\bversion\b",
    r"\bfeat\.?\b",
    r"\bft\.?\b",
    r"\bremaster\b",
    r"\bas popularized by\b",
    r"\bkarafun\b",
    r"\binstrumental\b",
    r"\bminus one\b",
    r"\bminusone\b",
    r"\bmade famous by\b",
    r"\bby\b",
    r"\bkaraoke version\b",
    r"\bhd\b",
    r"\bhq\b",
    r"\bcoversph\b",
    r"\bsingkaraoke\b",
    r"\bin the style of\b",
    r"\bno lead vocal\b",
    r"\bwith lyrics\b",
    r"\bcc\b",
]
NOISE_PATTERN = re.compile("|".join(NOISE_WORDS), flags=re.IGNORECASE)

# Attribution phrases that embed the artist name in karaoke filenames
ATTRIBUTION_PATTERNS = [
    # Parenthetical: "(Made Famous by Artist)", "(In the Style of Artist)", etc.
    re.compile(
        r"\((?:as\s+)?(?:made\s+famous\s+by|in\s+the\s+style\s+of"
        r"|originally\s+performed\s+by|as\s+popularized\s+by)[:\s]+([^)]+)\)",
        re.IGNORECASE,
    ),
    # Trailing inline: "Title made famous by Artist [noise]"
    re.compile(
        r"\b(?:made\s+famous\s+by|in\s+the\s+style\s+of"
        r"|originally\s+performed\s+by|as\s+popularized\s+by)[:\s]+(.+?)(?:\s*[\(\[]|$)",
        re.IGNORECASE,
    ),
]

# A trailing bracket holding a junk word is upload junk ("(Official HD Video)",
# "[4K]", "【MV】"), except for the version it names: "(Official Live Video)" keeps "(Live)".
# Any other bracket is part of the name ("(Live)", "(feat. Latto)", "(Titanic, 1997)") and
# stays. Two patterns, not one, so a long title can't make the match backtrack over every
# junk word. Full-width brackets count as their ASCII twins: Bilibili titles use them.
_BRACKET = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|（[^（）]*）|【[^【】]*】")
_TRAILING_BRACKET = re.compile(rf"({_BRACKET.pattern})\s*$")
_JUNK_WORD = re.compile(
    r"\b(?:official|video|audio|lyrics?|visuali[sz]er|mv|m/v|hd|hq|uhd|4k|\d{3,4}p"
    r"|remaster(?:ed)?|blu-ray|karaoke|instrumental)\b",
    re.IGNORECASE,
)

_VERSION_WORD = re.compile(r"\b(?:live|acoustic|instrumental)\b", re.IGNORECASE)

TRAILING_NOISE_PATTERNS = [
    # "karaoke" at the trailing end means everything after it is noise
    # (source channels, version labels, etc.) — no need to enumerate them
    re.compile(r"\s*\bkaraoke\b.*$", re.IGNORECASE),
    re.compile(
        r"\s*\b(?:official\s+(?:(?:music\s+)?video|m/?v)|lyrics?"
        r"|hd|hq|instrumental|with\s+lyrics|no\s+lead\s+vocal|cc)\b[\s.!]*$",
        re.IGNORECASE,
    ),
]


# ---------------------------------------------------------------------------
# Search query cleaning
# ---------------------------------------------------------------------------


def clean_search_query(song_name: str) -> str:
    """Strip noise words, brackets, and emoji to isolate the core song identity."""
    song_name = EMOJI_PATTERN.sub("", song_name)
    song_name = song_name.replace("_", " ")
    song_name = re.sub(r"\([^)]*\)", "", song_name)
    song_name = re.sub(r"\[[^\]]*\]", "", song_name)

    song_name = NOISE_PATTERN.sub("", song_name)
    song_name = re.sub(r"\s+", " ", song_name.strip())

    return song_name


# ---------------------------------------------------------------------------
# regex_tidy and provenance helpers
# ---------------------------------------------------------------------------


def _extract_attribution_artist(name: str) -> str | None:
    """Try to extract an artist from karaoke attribution phrases."""
    for pattern in ATTRIBUTION_PATTERNS:
        match = pattern.search(name)
        if match:
            return match.group(1).strip()
    return None


def _version_of(junk_bracket: str) -> str:
    """The version words a junk bracket names, bracketed ("(Official Live Video)" -> "(Live)").

    Empty when it names none. Without them, a live, acoustic or instrumental cut would tidy
    to the same name as the studio one.
    """
    words = dict.fromkeys(word.capitalize() for word in _VERSION_WORD.findall(junk_bracket))
    return f"({' '.join(words)})" if words else ""


def _strip_trailing_junk(name: str) -> str:
    """Drop trailing junk brackets, however many are stacked, then trailing noise.

    The versions the junk brackets named are put back last, in their original order.
    """
    versions: list[str] = []
    while (bracket := _TRAILING_BRACKET.search(name)) and _JUNK_WORD.search(bracket[1]):
        name = name[: bracket.start()].rstrip()
        if version := _version_of(bracket[1]):
            versions.insert(0, version)
    for noise_pat in TRAILING_NOISE_PATTERNS:
        prev = None
        while prev != name:
            prev = name
            name = noise_pat.sub("", name)
    if not versions:
        return name
    return " ".join([re.sub(r"\s*-\s*$", "", name), *versions])  # not "Song - (Live)"


def _strip_attribution_and_noise(name: str) -> str:
    """Remove the matched attribution phrase and trailing noise from the title."""
    for pattern in ATTRIBUTION_PATTERNS:
        name = pattern.sub("", name)
    name = _strip_trailing_junk(name)
    # Strip dangling separator left by noise removal (e.g. "Title -")
    # before the caller composes "Title - Artist"
    name = re.sub(r"\s*-\s*$", "", name)
    return name.strip()


def regex_tidy(filename: str) -> str:
    """Clean a song filename using regex-only heuristics (no API calls).

    1. Strip emoji, replace underscores
    2. Extract attribution artist if present -> restructure as "Title - Artist"
    3. Otherwise strip trailing noise
    4. Normalize separators and whitespace
    """
    name = EMOJI_PATTERN.sub("", filename)
    # Collapse whitespace first: a long run of it makes every ``\s*`` below quadratic.
    name = re.sub(r"\s+", " ", name.replace("_", " "))

    # Try to extract artist from attribution phrases
    artist = _extract_attribution_artist(name)
    if artist:
        title = _strip_attribution_and_noise(name)
        name = f"{title} - {artist}"
    else:
        name = _strip_trailing_junk(name)

    # Normalize separators: en-dash/em-dash -> " - "
    name = re.sub(r"\s*[\u2013\u2014]\s*", " - ", name)
    # Collapse whitespace
    name = re.sub(r"\s+", " ", name).strip()
    # Strip trailing dash left over from noise removal
    name = re.sub(r"\s*-\s*$", "", name)
    return name


YOUTUBE_ID_PATTERN = r"[A-Za-z0-9_-]{11}"
# A YouTube ID is 11 characters and a Bilibili file ID 12 or more, so the two never overlap.
_ID = rf"(?:{YOUTUBE_ID_PATTERN}|{bilibili.FILE_ID_PATTERN})"
_ID_SUFFIX_RE = re.compile(rf"(---{_ID})$")
_BRACKETED_ID_SUFFIX_RE = re.compile(rf"(\s*\[{_ID}\])$")
# yt-dlp's own name for part 1 of a multi-part video; the song's ID is the bare BV ID.
_BILIBILI_PART_ONE_RE = re.compile(rf"({bilibili.BV_PATTERN})_p1")


def video_id_suffix(file_path: str) -> str:
    """Extract the video ID suffix (YouTube or Bilibili) from a filename.

    Returns the suffix string (e.g. '---dQw4w9WgXcQ', ' [dQw4w9WgXcQ]' or
    '---BV1Jj411c7zG_p2') or empty string if no video ID is present. Operates
    on the stem (without extension) of the basename.
    """
    stem = os.path.splitext(os.path.basename(file_path))[0]
    match = _ID_SUFFIX_RE.search(stem) or _BRACKETED_ID_SUFFIX_RE.search(stem)
    return match.group(1) if match else ""


def extract_video_id(file_path: str) -> str | None:
    """Extract the bare video ID (YouTube or Bilibili) from a filename.

    Canonical implementation that calls :func:`video_id_suffix` and strips
    delimiters (``---`` or ``[ ]``) to return the bare ID. For callers that use
    the ID as the song's identity; callers that build a YouTube link or call
    YouTube want :func:`extract_youtube_id`.

    Returns ``None`` for files without a recognisable ID (manually-added
    library files, etc.).
    """
    suffix = video_id_suffix(file_path)
    if not suffix:
        return None
    video_id = suffix[3:] if suffix.startswith("---") else suffix.strip(" []")
    part_one = _BILIBILI_PART_ONE_RE.fullmatch(video_id)
    return part_one.group(1) if part_one else video_id


def extract_youtube_id(file_path: str) -> str | None:
    """Extract the bare 11-char YouTube ID from a filename, None for any other ID.

    For callers that build a YouTube link or call YouTube (captions, thumbnails,
    popularity); a Bilibili song has no YouTube ID.
    """
    video_id = extract_video_id(file_path)
    return video_id if video_id and re.fullmatch(YOUTUBE_ID_PATTERN, video_id) else None
