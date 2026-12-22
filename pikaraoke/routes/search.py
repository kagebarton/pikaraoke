"""YouTube search and download routes."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, replace

import flask_babel
from flask import (
    Response,
    get_template_attribute,
    jsonify,
    render_template,
    request,
    url_for,
)
from flask_smorest import Blueprint
from marshmallow import Schema, fields

from pikaraoke.lib import chinese_models
from pikaraoke.lib.bilibili import BilibiliLinkError, link_from_text
from pikaraoke.lib.chinese_text import LANGUAGES, has_han, title_triggers
from pikaraoke.lib.current_app import get_karaoke_instance, get_site_name
from pikaraoke.lib.genius import (
    HITS_PER_QUERY,
    GeniusHit,
    GeniusUnavailable,
    delete_choice,
    write_choice,
)
from pikaraoke.lib.genius_query import (
    LIBRARY_CALLS,
    SEARCH_PAGE_CALLS,
    find_song,
    title_in_video,
)
from pikaraoke.lib.library_regen import check_video_caption
from pikaraoke.lib.library_tools import is_whole_number
from pikaraoke.lib.metadata_parser import extract_video_id, extract_youtube_id
from pikaraoke.lib.official_rank import (
    FIRST_PAGE,
    Acts,
    OfficialKind,
    official_first,
    only_videos,
    read_first_page,
)
from pikaraoke.lib.song_match import SongIndex, similar_songs
from pikaraoke.lib.youtube_dl import (
    VIDEO_ID_RE,
    SearchResult,
    get_search_results,
    single_video_url,
    video_id_from_url,
)

_ = flask_babel.gettext

# What the page is told when a pasted Bilibili link is refused. Functions, because ``_()`` needs
# the request's language.
_BILIBILI_REFUSALS = {
    # MSG: Shown when the Advanced box gets a Bilibili link that is not a video (an av link, a user page)
    "not_video": lambda: _("That Bilibili link isn't a video. Copy the link that has BV in it."),
    # MSG: Shown when a b23.tv short link from Bilibili's Share button can't be opened
    "short_link": lambda: _("Couldn't open that b23.tv link. Try the full Bilibili link."),
}

search_bp = Blueprint("search", __name__)

# Library copies noted on a search page, so a long list would bury the results.
MAX_SIMILAR_SONGS = 3


class SearchMoreQuery(Schema):
    search_string = fields.String(
        required=True, metadata={"description": "The search to fetch the next results of"}
    )


class DownloadBody(Schema):
    song_url = fields.String(
        required=True, metadata={"description": "YouTube or Bilibili link to download"}
    )
    song_added_by = fields.String(
        required=True, metadata={"description": "Name of the user requesting the download"}
    )
    song_title = fields.String(
        required=True, metadata={"description": "Display title for the song"}
    )
    queue = fields.Boolean(
        load_default=False, metadata={"description": "Whether to queue the song after download"}
    )


@dataclass(frozen=True)
class SearchRow:
    """One result card: the YouTube hit, the library file that already carries its ID, whether
    it is badged as an original act's official upload, and the library songs noted on it."""

    result: SearchResult
    existing_path: str | None
    official: OfficialKind | None
    library_copies: tuple[str, ...] = ()

    @property
    def chinese(self) -> bool:
        """Whether the card's video is probably a Chinese song: the dialog then asks its
        language."""
        return title_triggers(self.result.title, self.result.channel)


def _note_library_copies(songs: Iterable[str], rows: list[SearchRow]) -> list[SearchRow]:
    """The rows with each library song that looks like a result under another YouTube ID noted
    on the first row it matches.

    A copy titled like the song matches nearly every upload of it, so noting it on each match
    would repeat one line down the page. A row already in the library is skipped (its own button
    queues it), and so is a song carrying any result's ID.
    """
    library = SongIndex.from_songs(songs)
    result_ids = {row.result.id for row in rows}
    noted: set[str] = set()
    noted_rows = []
    for row in rows:
        copies: tuple[str, ...] = ()
        if not row.existing_path and len(noted) < MAX_SIMILAR_SONGS:
            copies = tuple(
                path
                for path in similar_songs(row.result.title, library)
                if path not in noted and extract_youtube_id(path) not in result_ids
            )[: MAX_SIMILAR_SONGS - len(noted)]
            noted.update(copies)
        noted_rows.append(replace(row, library_copies=copies))
    return noted_rows


def _library_ids(songs: Iterable[str]) -> dict[str, str]:
    """``{video_id: path}`` for the library files that carry a video ID (YouTube or Bilibili)."""
    # Read from the song list, not find_by_id, which misses "Title [ID].mp4" and subfolders.
    return {video_id: path for path in songs if (video_id := extract_video_id(path))}


def _in_library_reply(video_id: str | None) -> Response | None:
    """The reply that points the page at the library's copy of a video, or None when the
    library has none.

    Sent instead of acting: the page queues the path through ``/enqueue``, so the queue hold,
    the refusal of a failed song and "already queued" all stay in one place.
    """
    path = _library_ids(get_karaoke_instance().song_manager.songs).get(video_id)
    if path is None:
        return None
    return jsonify({"status": "in_library", "song_path": path})


def _search_rows(
    songs: Iterable[str], results: list[SearchResult], query: str, acts: Acts
) -> list[SearchRow]:
    """Result cards in display order: the songs already in the library, then the official
    uploads, then YouTube's order."""
    library_ids = _library_ids(songs)
    rows = [
        SearchRow(r, library_ids.get(r.id), official)
        for r, official in official_first(results, query, acts)
    ]
    return sorted(rows, key=lambda row: row.existing_path is None)


@search_bp.route("/search", methods=["GET"])
def search():
    """YouTube search page."""
    k = get_karaoke_instance()
    site_name = get_site_name()
    search_string = request.args.get("search_string")
    search_rows = None
    show_more = False
    search_failed = False
    if search_string:
        try:
            results = get_search_results(search_string, FIRST_PAGE)
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            logging.error(f"Could not search YouTube for {search_string!r}: {e}")
            search_failed = True
        else:
            videos = only_videos(results)
            acts = read_first_page(videos, search_string)
            songs = list(k.song_manager.songs)
            search_rows = _note_library_copies(
                songs, _search_rows(songs, videos, search_string, acts)
            )
            # Counted before the drop, so a channel row does not hide Show more.
            show_more = len(results) >= FIRST_PAGE
    else:
        search_string = None
    return render_template(
        "search.html",
        site_title=site_name,
        title="Search",
        search_rows=search_rows,
        show_more=show_more,
        search_failed=search_failed,
        search_string=search_string,
    )


@search_bp.route("/search/more", methods=["GET"])
@search_bp.arguments(SearchMoreQuery, location="query")
def search_more(query):
    """The next page of result cards, as HTML without the page shell, for Show more.

    One fetch of two pages, with the originals voted over the first as on /search so the lifted
    rows agree; only the second page is returned.
    """
    k = get_karaoke_instance()
    search_string = query["search_string"]
    try:
        results = get_search_results(search_string, 2 * FIRST_PAGE)
    except subprocess.CalledProcessError as e:
        logging.error(f"Could not fetch more results for {search_string!r}: {e}")
        return "", 502
    # Slice, then drop: both routes vote over the same rows and no fetched row goes unshown.
    acts = read_first_page(only_videos(results[:FIRST_PAGE]), search_string)
    rows = _search_rows(
        k.song_manager.songs, only_videos(results[FIRST_PAGE:]), search_string, acts
    )
    result_card = get_template_attribute("search_result.html", "result_card")
    return "".join(result_card(row) for row in rows)


@search_bp.route("/caption_check")
def caption_check():
    """GET ``?yt_id=<id>`` -> ``{found, passed, failed, stream_url}``.

    Whether the video's manual English caption is dense enough to be the lyrics, so the
    dialog offers it only when it is. One yt-dlp call, which also returns a link the browser
    can play (``stream_url``, null when there is none); nothing is written. A missing link
    leaves the caption answer as it was.
    """
    yt_id = request.args.get("yt_id", "")
    if not VIDEO_ID_RE.fullmatch(yt_id):
        return jsonify({"error": "Invalid yt_id"}), 400
    check, stream_url = check_video_caption(yt_id)
    return jsonify(
        {
            "found": check.found,
            "passed": check.passed,
            "failed": check.failed,
            "stream_url": stream_url,
        }
    )


@search_bp.route("/download", methods=["POST"])
@search_bp.arguments(DownloadBody, location="json")
def download(form):
    """Download a video from YouTube or Bilibili, unless the library already has it.

    A stale page or a pasted link must not store a song twice, so a video the library carries
    is answered ``{"status": "in_library", "song_path"}``, nothing is queued, and a lyric choice
    saved for it is deleted. A Bilibili link is made canonical first (found in the pasted text,
    a b23.tv link resolved), so the library check, the Processing row and the queue hold all see
    one form of it.

    With ``queue``, the reply also says whether the guest has a queue slot (``queued``), and when
    not why (``message``, ``already_queued``): the song downloads either way.
    """
    k = get_karaoke_instance()
    text = form["song_url"]
    user = form["song_added_by"]
    title = form["song_title"]
    queue = form.get("queue", False)

    try:
        link = link_from_text(text)
    except BilibiliLinkError as e:
        logging.info("Refused Bilibili link %r: %s", text, e)
        return jsonify({"error": _BILIBILI_REFUSALS[e.reason]()}), 400
    song = single_video_url(link.url if link else text)

    video_id = video_id_from_url(song)
    if (owned := _in_library_reply(video_id)) is not None:
        # A download that landed between this page's /lyrics_select and now left its choice behind.
        if video_id:
            delete_choice(video_id)
        return owned

    # Queue the download (processed serially by the download worker); a video already waiting
    # is left as the first tap queued it. A new request is its own download, not what is left of
    # a failed playlist one.
    if k.download_manager.queue_download(song, user, title):
        k.library_tools.forget_playlist(video_id)

    if not queue:
        return jsonify({"status": "ok"})
    slot = k.queue_hold.hold_download(song, user, title or song)
    return jsonify({"status": "ok", **slot._asdict()})


def _hit_json(hit: GeniusHit, video_title: str, channel: str) -> dict:
    """A Genius hit for the page; ``chinese`` says whether picking it makes the song a Chinese one.

    The video's title and channel count too, and a kana in the video's title vetoes the hit
    (ruling 24), as it does the video.
    """
    return {
        "id": hit.id,
        "title": hit.title,
        "artist": hit.artist,
        "year": hit.year,
        "chinese": title_triggers(video_title, channel, hit.title, hit.artist),
    }


@search_bp.route("/lyrics_search")
def lyrics_search():
    """GET ``?title=<video title>[&channel=..&typed=..]`` or ``?q=<typed text>[&video_title=..]`` →
    ``{hits: [{id, title, artist, year, chinese}], preselect: id | null, chinese}``.

    ``chinese`` is the video's own flag (its title and channel, ``title`` searches only); each
    hit's says whether picking it makes the song a Chinese one. A typed search takes the video's
    title as ``video_title`` so a kana in it still vetoes.

    ``title`` finds the song the video is of (``genius_query.find_song``); a ``channel``
    parameter, even an empty one, marks the search page and allows three Genius calls rather
    than two. When the video's title has Han characters, ``title`` keeps only the hits whose title
    it names (``title_in_video``) and clears a preselect that drops; an English title on a
    Chinese channel is left as ``find_song`` found it. ``q`` is what someone typed:
    one call, as typed, in Genius's order, nothing preselected, nothing filtered. ``title`` wins
    when both are sent.

    200 with ``hits`` empty when Genius is disabled or finds nothing, so the UI can render an
    empty state; 503 when Genius failed and gave nothing, so a page can say so instead.
    """
    k = get_karaoke_instance()
    title = request.args.get("title", "").strip()
    typed_text = request.args.get("q", "").strip()
    channel = request.args.get("channel", "")
    video_title = title or request.args.get("video_title", "").strip()
    try:
        if title:
            found = find_song(
                lambda query: k.genius_client.search(query, limit=HITS_PER_QUERY),
                title,
                channel=channel,
                typed=request.args.get("typed", ""),
                max_calls=SEARCH_PAGE_CALLS if "channel" in request.args else LIBRARY_CALLS,
            )
            hits, preselect = found.hits, found.preselect
            if has_han(title):
                hits = [h for h in hits if title_in_video(h.title, title)]
                if preselect not in {h.id for h in hits}:
                    preselect = None
        else:
            hits = k.genius_client.search(typed_text) if typed_text else []
            preselect = None
    except GeniusUnavailable:
        return jsonify({"error": "Genius is not answering."}), 503
    return jsonify(
        {
            "hits": [_hit_json(h, video_title, channel) for h in hits],
            "preselect": preselect,
            "chinese": bool(title) and title_triggers(title, channel),
        }
    )


@search_bp.route("/lyrics_select", methods=["POST"])
def lyrics_select():
    """POST ``{ yt_id, genius_id?, lrclib_id?, mode?, yt_title?, language? }`` → 204.

    Validates *yt_id* is the 11-char YouTube ID.  One of
    ``{genius_id, lrclib_id, mode}`` must be present, and ``mode`` can only be ``srt``
    (the video's own caption).  Writes the sidecar; does not fetch lyrics yet.
    A video the library already has is answered ``{"status": "in_library", "song_path"}``
    instead, and nothing is written. A video already waiting to download keeps its first
    choice: a second tap answers 204 and writes nothing.

    ``language`` (``zh`` or ``yue``) rides the choice for a Chinese song and goes with a Genius
    or LRCLIB lyrics pick only (``lrclib_id`` needs it, since only a Chinese song takes LRCLIB
    lyrics): the download handler copies it to the song's row.

    Replaces the prototype's ``/lyrics_download`` route — the prototype
    fetched and saved lyrics text immediately; we only record the choice.
    """
    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):  # a body that is not a JSON object has no yt_id either
        data = {}
    yt_id = str(data.get("yt_id", "")).strip()

    if not VIDEO_ID_RE.fullmatch(yt_id):
        return (
            jsonify(
                {
                    "error": "Invalid yt_id: must be exactly 11 alphanumeric/underscore/dash characters"
                }
            ),
            400,
        )

    genius_id = data.get("genius_id")
    lrclib_id = data.get("lrclib_id")
    mode = data.get("mode")
    yt_title = str(data.get("yt_title", "")).strip()
    language = data.get("language")
    picks_lyrics = genius_id is not None or lrclib_id is not None
    if language is not None and (language not in LANGUAGES or not picks_lyrics):
        return jsonify({"error": "language must be zh or yue, with a lyrics pick"}), 400
    if lrclib_id is not None and (genius_id is not None or language is None):
        return jsonify({"error": "lrclib_id is one lyrics pick, and needs a language"}), 400

    if lrclib_id is not None:
        if not is_whole_number(lrclib_id):
            return jsonify({"error": "lrclib_id must be an integer"}), 400
        payload = {
            "yt_id": yt_id,
            "lrclib_id": lrclib_id,
            "yt_title": yt_title,
            "language": language,
        }
    elif genius_id is not None:
        try:
            genius_id = int(genius_id)
        except (ValueError, TypeError):
            return jsonify({"error": "genius_id must be an integer"}), 400
        payload = {"yt_id": yt_id, "genius_id": genius_id, "yt_title": yt_title}
        if language is not None:
            payload["language"] = language
    elif mode is not None:
        mode_str = str(mode).strip()
        if mode_str != "srt":
            return jsonify({"error": "mode must be 'srt'"}), 400
        payload = {"yt_id": yt_id, "mode": mode_str}
    else:
        return jsonify({"error": "One of genius_id, lrclib_id or mode is required"}), 400

    # A choice written for a video the library has would be read by that song's next lyrics run.
    if (owned := _in_library_reply(yt_id)) is not None:
        return owned

    if get_karaoke_instance().download_manager.is_waiting(yt_id):
        return "", 204

    write_choice(yt_id, payload)
    if language is not None:
        chinese_models.request_download(language)
    return "", 204
