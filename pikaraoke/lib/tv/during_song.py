"""The cards over the playing song: a full card for the first seconds, then a compact one, and a
big up-next card for the last seconds. Sizes are the board's (``DuringCards.dc.html``), each
multiplied by ``overlay_scale``; a CSS ``line-height: normal`` is Lato's 1.2.

``stage`` decides which boxes show, from the state alone. Each box is a layer of its own, so a
change of stage crossfades, and what changes inside a box (the time, the progress) is redrawn in
place. A key or vocal change grows the compact card by a row of settings: the same layer, taller,
so whatever sits under it moves down with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal

from pikaraoke.lib.tv.draw import (
    AMBER,
    ASCENT,
    BLACK,
    BLUE,
    GREEN,
    LINE_BOX,
    MUTED,
    SOFT,
    WHITE,
    mic_path,
    pause_path,
    ring_path,
    rrect_path,
    shape_event,
    text_event,
)
from pikaraoke.lib.tv.fonts import W_BLACK, W_BOLD, W_REGULAR
from pikaraoke.lib.tv.layer import CANVAS_W, Z_SCREEN, Layer
from pikaraoke.lib.tv.queue_view import NextSong
from pikaraoke.lib.tv.state import NowSong, OverlayState, ScreenMode
from pikaraoke.lib.tv.text_fit import ELLIPSIS, fit, text_width, wrap
from pikaraoke.lib.tv.timeline import mmss

# Playing seconds the full card stays up, and the time left at which the up-next card comes. A
# song shorter than SHORT_S splits its time evenly between the two.
FULL_S, UP_NEXT_S, SHORT_S = 15.0, 30.0, 45.0

_BACKING = 0.7  # black behind every card but the up-next one
_UP_NEXT_BACKING = 0.75
_STACK_GAP = 8  # between the boxes of the stack
_ROW_TAG_PX = 26  # the compact card's tags, a little under the full card's 28


@dataclass(frozen=True)
class Stage:
    """Which boxes the state wants, top to bottom: a card, then at most one box under it."""

    card: Literal["full", "compact"]
    next_line: bool  # the NEXT line (full card) or the small Next line (compact card)
    up_next: bool  # the big up-next card


def stage(state: OverlayState) -> Stage | None:
    """The boxes to show over the song, or None when there are none (hidden, or not playing yet)."""
    song, timeline = state.song, state.timeline
    if song is None or state.hide_now_playing or not timeline.started:
        return None
    duration, paused = song.duration, state.mode is ScreenMode.PAUSED
    has_next = state.queue.up_next is not None
    if 0 < duration < SHORT_S:
        # Both halves on the play clock: mpv's position runs ahead of it by the setup after the
        # duration arrives, so timing the up-next card on it would overlap the two or leave a gap.
        second_half = timeline.play_s >= duration / 2
        full = paused or not second_half
        up_next = has_next and second_half
    else:
        full = paused or timeline.play_s < FULL_S
        up_next = has_next and duration > 0 and duration - song.position <= UP_NEXT_S
    return Stage("full" if full else "compact", next_line=has_next and not up_next, up_next=up_next)


def row_moving(state: OverlayState) -> bool:
    """Whether the compact card's settings row is up (growing, held or shrinking), so frames must
    keep coming.

    Held rows count: the shrink begins at a time no event announces, and a frame at the idle
    cadence could start it 250 ms late. With no compact card on screen nothing moves.
    """
    shown = stage(state)
    return shown is not None and shown.card == "compact" and state.timeline.row_changed is not None


def during_song_layers(state: OverlayState) -> list[Layer]:
    """The layers of the cards over the song, one per box, stacked top-right."""
    shown = stage(state)
    if shown is None:
        return []
    song, nxt = state.song, state.queue.up_next
    top = float(state.overlay_margin)
    gap = _STACK_GAP * state.overlay_scale

    build = _full_card if shown.card == "full" else _compact_card
    card = build(state, song, top)
    layers = [Layer(shown.card, Z_SCREEN, card.draw)]
    top += card.height + gap
    if shown.up_next:
        box = _up_next_card(state, nxt, top)
        layers.append(Layer(f"upnext:{nxt.key}:under-{shown.card}", Z_SCREEN, box.draw))
    elif shown.next_line:
        if shown.card == "full":
            layers.append(Layer(f"next:{nxt.key}", Z_SCREEN, _next_line(state, nxt, top).draw))
        else:
            layers.append(
                Layer(f"smallnext:{nxt.key}", Z_SCREEN, _small_next(state, nxt, top).draw)
            )
    return layers


@dataclass(frozen=True)
class _Box:
    """A laid-out box: how tall it is and how to draw it at an opacity."""

    height: float
    draw: Callable[[float], list[str]]


# ── Shared pieces ──────────────────────────────────────────────────────────────


def _tail(text: str, room: float, px: float, weight: int) -> str:
    """``text`` cut to ``room``, or "" when not even an ellipsis fits: a line's last part yields."""
    return fit(text, room, px, weight) if room >= text_width(ELLIPSIS, px, weight) else ""


def _time_text(song: NowSong) -> str:
    return f"{mmss(int(song.position))} / {mmss(int(song.duration))}"


def _setting_tags(song: NowSong) -> list[tuple[str, str]]:
    """(which setting, its text): the key, and for a dual-stem song the vocal level."""
    tags = [("key", f"Key {song.semitones:+d}" if song.semitones else "Key 0")]
    if song.dual_stem:
        tags.append(("vocals", f"Original Vocals {round(song.vocal_volume * 100)}%"))
    return tags


def _tag_width(text: str, px: float, s: float) -> float:
    return text_width(text, px, W_BOLD) + 20 * s


def _tag_height(px: float, s: float) -> float:
    """A tag's box: its text line with 4 px padding above and below."""
    return 8 * s + px * LINE_BOX


def _tag_events(
    x: float,
    y: float,
    text: str,
    *,
    px: float,
    s: float,
    color: str,
    opacity: float,
    ink: float = 1.0,
    clip: str | None = None,
) -> list[str]:
    """One setting tag: a pale rounded box with its text (at ``ink`` of the opacity), 4 / 10 pad."""
    return [
        shape_event(
            x,
            y,
            rrect_path(_tag_width(text, px, s), _tag_height(px, s), 10 * s),
            WHITE,
            0.14 * opacity,
            clip=clip,
        ),
        text_event(
            x + 10 * s,
            y + 4 * s,
            text,
            px=px,
            color=color,
            weight=W_BOLD,
            opacity=opacity * ink,
            clip=clip,
        ),
    ]


def _singer_events(
    x: float, top: float, name: str, *, mic: float, px: float, height: float, gap: float, o: float
) -> list[str]:
    """The singer's mic and name, both centred in a block ``height`` tall whose top is ``top``."""
    return [
        shape_event(x, top + (height - mic) / 2, mic_path(mic), GREEN, o),
        text_event(
            x + mic + gap,
            top,
            name,
            px=px,
            color=GREEN,
            weight=W_BLACK,
            opacity=o,
            line_height=height / px,
        ),
    ]


def _singer_width(name: str, mic: float, px: float, gap: float) -> float:
    return mic + gap + text_width(name, px, W_BLACK)


# ── The full card ──────────────────────────────────────────────────────────────


def _full_card(state: OverlayState, song: NowSong, top: float) -> _Box:
    s = state.overlay_scale
    w = 656 * s
    x = CANVAS_W - state.overlay_margin - w
    pad_x, pad_y = 16 * s, 12 * s
    inner = w - 2 * pad_x
    title_px, artist_px = 44 * s, 34 * s

    name = fit(song.singer, 260 * s, 40 * s, W_BLACK)
    block_w = _singer_width(name, 34 * s, 40 * s, 10 * s)
    block_h = 53 * s
    title = wrap(song.song, inner - 24 * s - block_w, 2, title_px, W_BLACK)
    head_top = top + pad_y
    head_h = max(len(title) * title_px * LINE_BOX, block_h)
    artist = fit(song.artist, inner, artist_px, W_REGULAR) if song.artist else ""
    artist_top = head_top + head_h + 4 * s
    column_bottom = artist_top + artist_px * LINE_BOX if artist else head_top + head_h
    row = _settings_row(
        song, state.mode is ScreenMode.PAUSED, x + pad_x, column_bottom + 12 * s, inner, s
    )
    height = column_bottom + 12 * s + row.height + pad_y - top

    def draw(opacity: float) -> list[str]:
        events = [shape_event(x, top, rrect_path(w, height, 14 * s), BLACK, _BACKING * opacity)]
        for i, line in enumerate(title):
            events.append(
                text_event(
                    x + pad_x,
                    head_top + i * title_px * LINE_BOX,
                    line,
                    px=title_px,
                    color=AMBER,
                    weight=W_BLACK,
                    opacity=opacity,
                )
            )
        events += _singer_events(
            x + pad_x + inner - block_w,
            head_top,
            name,
            mic=34 * s,
            px=40 * s,
            height=block_h,
            gap=10 * s,
            o=opacity,
        )
        if artist:
            events.append(
                text_event(
                    x + pad_x,
                    artist_top,
                    artist,
                    px=artist_px,
                    color=SOFT,
                    weight=W_REGULAR,
                    opacity=opacity,
                )
            )
        return events + row.draw(opacity)

    return _Box(height, draw)


def _settings_row(
    song: NowSong, paused: bool, x: float, top: float, inner: float, s: float
) -> _Box:
    """The tags on the left and the time (or the pause mark) on the right, ``inner`` px across.

    Both always fit on one line: the widest case, ``Key -12`` and ``Original Vocals 100%`` beside
    ``10:03 / 59:59``, is 609 of the 624 px.
    """
    px, line_h = 28 * s, 30 * s * LINE_BOX
    tag_h = _tag_height(px, s)
    tags = _setting_tags(song)
    time = _time_text(song)
    right_w = (
        24 * s + 10 * s + text_width("Paused", 30 * s, W_BOLD)
        if paused
        else text_width(time, 30 * s, W_REGULAR)
    )
    right_y = top + (tag_h - line_h) / 2

    def draw(opacity: float) -> list[str]:
        events: list[str] = []
        tag_x = x
        for _, text in tags:
            events += _tag_events(tag_x, top, text, px=px, s=s, color=WHITE, opacity=opacity)
            tag_x += _tag_width(text, px, s) + 10 * s
        right_x = x + inner - right_w
        if paused:
            events.append(
                shape_event(
                    right_x, right_y + (line_h - 24 * s) / 2, pause_path(24 * s), WHITE, opacity
                )
            )
            events.append(
                text_event(
                    right_x + 34 * s,
                    right_y,
                    "Paused",
                    px=30 * s,
                    color=WHITE,
                    weight=W_BOLD,
                    opacity=opacity,
                )
            )
        else:
            events.append(
                text_event(
                    right_x,
                    right_y,
                    time,
                    px=30 * s,
                    color=SOFT,
                    weight=W_REGULAR,
                    opacity=opacity,
                )
            )
        return events

    return _Box(tag_h, draw)


def _next_line(state: OverlayState, nxt: NextSong, top: float) -> _Box:
    """``NEXT  Jae  Dancing Queen`` under the full card, the three sharing one baseline."""
    s = state.overlay_scale
    w = 656 * s
    x = CANVAS_W - state.overlay_margin - w
    pad_x, pad_y, gap = 16 * s, 8 * s, 16 * s
    label_px, singer_px, song_px = 24 * s, 34 * s, 30 * s
    inner = w - 2 * pad_x
    label_w = text_width("NEXT", label_px, W_BOLD, 4 * s)
    singer = fit(nxt.singer, inner - label_w - gap, singer_px, W_BLACK)
    singer_w = text_width(singer, singer_px, W_BLACK)
    song = _tail(nxt.song, inner - label_w - gap - singer_w - gap, song_px, W_REGULAR)
    baseline = top + pad_y + ASCENT * singer_px
    height = 2 * pad_y + singer_px * LINE_BOX

    def draw(opacity: float) -> list[str]:
        events = [shape_event(x, top, rrect_path(w, height, 12 * s), BLACK, _BACKING * opacity)]
        for text, px, color, weight, at, spacing in (
            ("NEXT", label_px, MUTED, W_BOLD, x + pad_x, 4 * s),
            (singer, singer_px, GREEN, W_BLACK, x + pad_x + label_w + gap, 0),
            (song, song_px, SOFT, W_REGULAR, x + pad_x + label_w + gap + singer_w + gap, 0),
        ):
            if text:
                events.append(
                    text_event(
                        at,
                        baseline - ASCENT * px,
                        text,
                        px=px,
                        color=color,
                        weight=weight,
                        opacity=opacity,
                        spacing=spacing,
                    )
                )
        return events

    return _Box(height, draw)


# ── The compact card ───────────────────────────────────────────────────────────


def _compact_card(state: OverlayState, song: NowSong, top: float) -> _Box:
    s = state.overlay_scale
    pad_x, pad_top, pad_bottom = 12 * s, 6 * s, 12 * s
    title_px, artist_px = 36 * s, 28 * s
    head_h, artist_h = title_px * LINE_BOX, artist_px * LINE_BOX

    name = fit(song.singer, 220 * s, 34 * s, W_BLACK)
    block_w = _singer_width(name, 28 * s, 34 * s, 10 * s)
    block_h = 34 * s * LINE_BOX
    # The time is measured at its widest (the duration's digits twice) so the card does not change
    # width, or cut the artist differently, as the clock ticks over a digit.
    total = mmss(int(song.duration))
    time = _time_text(song)
    widest = text_width(f"{total} / {total}", artist_px, W_REGULAR)
    time_w = max(text_width(time, artist_px, W_REGULAR), widest)
    artist_w = text_width(song.artist, artist_px, W_REGULAR) if song.artist else 0.0
    natural = max(
        text_width(song.song, title_px, W_BLACK) + 20 * s + block_w, artist_w + 16 * s + time_w
    )
    w = min(560 * s, max(420 * s, natural + 2 * pad_x))
    x = CANVAS_W - state.overlay_margin - w
    inner = w - 2 * pad_x

    title = fit(song.song, inner - 20 * s - block_w, title_px, W_BLACK)
    artist = fit(song.artist, inner - 16 * s - time_w, artist_px, W_REGULAR) if song.artist else ""
    # The settings row grows the card: 8 px under line two (the flex gap and the row's margin),
    # then the tags, as much of it as the timeline says.
    progress, changed = state.timeline.row_progress, state.timeline.row_changed
    row_h = (8 * s + _tag_height(_ROW_TAG_PX * s, s)) * progress
    height = pad_top + head_h + 2 * s + artist_h + row_h + pad_bottom
    line2_top = top + pad_top + head_h + 2 * s
    share = min(1.0, max(0.0, song.position / song.duration)) if song.duration > 0 else 0.0

    def draw(opacity: float) -> list[str]:
        events = [
            shape_event(x, top, rrect_path(w, height, 10 * s), BLACK, _BACKING * opacity),
            text_event(
                x + pad_x,
                top + pad_top,
                title,
                px=title_px,
                color=AMBER,
                weight=W_BLACK,
                opacity=opacity,
            ),
            *_singer_events(
                x + pad_x + inner - block_w,
                top + pad_top + (head_h - block_h) / 2,
                name,
                mic=28 * s,
                px=34 * s,
                height=block_h,
                gap=10 * s,
                o=opacity,
            ),
            text_event(
                x + w - pad_x - text_width(time, artist_px, W_REGULAR),
                line2_top,
                time,
                px=artist_px,
                color=SOFT,
                weight=W_REGULAR,
                opacity=opacity,
            ),
        ]
        if artist:
            events.append(
                text_event(
                    x + pad_x,
                    line2_top,
                    artist,
                    px=artist_px,
                    color=SOFT,
                    weight=W_REGULAR,
                    opacity=opacity,
                )
            )
        if progress > 0:
            events += _compact_tags(
                song,
                changed,
                x + pad_x,
                line2_top + artist_h + 8 * s,
                s,
                opacity * progress,
                rrect_path(w, height, 10 * s, dx=x, dy=top),
            )
        return events + _progress_strip(x, top, w, height, 10 * s, share, 6 * s, opacity)

    return _Box(height, draw)


def _compact_tags(
    song: NowSong,
    changed: str | None,
    x: float,
    top: float,
    s: float,
    opacity: float,
    clip: str,
) -> list[str]:
    """The key and vocal tags under the compact card: the one that changed in amber, the other
    dimmer. Clipped to the card, so a row only partly grown does not spill out of it."""
    events: list[str] = []
    for which, text in _setting_tags(song):
        hit = which == changed
        events += _tag_events(
            x,
            top,
            text,
            px=_ROW_TAG_PX * s,
            s=s,
            color=AMBER if hit else SOFT,
            opacity=opacity,
            ink=1.0 if hit else 0.7,
            clip=clip,
        )
        x += _tag_width(text, _ROW_TAG_PX * s, s) + 10 * s
    return events


def _progress_strip(
    x: float, top: float, w: float, h: float, radius: float, share: float, thick: float, o: float
) -> list[str]:
    """A strip along the bottom edge of the card at (x, top), cut to the card's rounded corners."""
    clip = rrect_path(w, h, radius, dx=x, dy=top)
    y = top + h - thick
    events = [shape_event(x, y, rrect_path(w, thick, 0), WHITE, 0.18 * o, clip=clip)]
    if share > 0:
        events.append(shape_event(x, y, rrect_path(w * share, thick, 0), BLUE, o, clip=clip))
    return events


def _small_next(state: OverlayState, nxt: NextSong, top: float) -> _Box:
    """``Next Jae · Dancing Queen``, one small line under the compact card."""
    s = state.overlay_scale
    px, pad_x, pad_y = 28 * s, 10 * s, 3 * s
    avail = 560 * s - 2 * pad_x
    head_w = text_width("Next ", px, W_REGULAR)
    gap_w = text_width(" ", px, W_REGULAR)
    singer = fit(nxt.singer, avail - head_w, px, W_BLACK)
    singer_w = text_width(singer, px, W_BLACK)
    room = avail - head_w - singer_w - gap_w
    song = _tail(nxt.song, room - text_width("· ", px, W_REGULAR), px, W_REGULAR)
    w = (
        2 * pad_x
        + head_w
        + singer_w
        + (gap_w + text_width(f"· {song}", px, W_REGULAR) if song else 0)
    )
    x = CANVAS_W - state.overlay_margin - w
    height = 2 * pad_y + px * LINE_BOX

    def draw(opacity: float) -> list[str]:
        events = [
            shape_event(x, top, rrect_path(w, height, 8 * s), BLACK, _BACKING * opacity),
            text_event(
                x + pad_x,
                top + pad_y,
                "Next",
                px=px,
                color=MUTED,
                weight=W_REGULAR,
                opacity=opacity,
            ),
            text_event(
                x + pad_x + head_w,
                top + pad_y,
                singer,
                px=px,
                color=GREEN,
                weight=W_BLACK,
                opacity=opacity,
            ),
        ]
        if song:
            events.append(
                text_event(
                    x + pad_x + head_w + singer_w + gap_w,
                    top + pad_y,
                    f"· {song}",
                    px=px,
                    color=SOFT,
                    weight=W_REGULAR,
                    opacity=opacity,
                )
            )
        return events

    return _Box(height, draw)


# ── The up-next card ───────────────────────────────────────────────────────────


def _up_next_card(state: OverlayState, nxt: NextSong, top: float) -> _Box:
    """``Jae, you're up next`` in a green-bordered card, with the song and artist under it."""
    s = state.overlay_scale
    w, border, pad_x, pad_y, radius = 596 * s, 3 * s, 16 * s, 12 * s, 14 * s
    x = CANVAS_W - state.overlay_margin - w
    inner = w - 2 * (border + pad_x)
    head_px, line_px = 46 * s, 32 * s

    suffix = ", you're up next"
    head = fit(nxt.singer, inner - text_width(suffix, head_px, W_BLACK), head_px, W_BLACK) + suffix
    song = fit(nxt.song, inner, line_px, W_BOLD)
    song_w = text_width(song, line_px, W_BOLD)
    gap_w = text_width(" ", line_px, W_REGULAR)
    artist = ""
    if (
        nxt.artist
    ):  # whatever the song leaves; a cut song leaves nothing, so the artist yields first
        room = inner - song_w - gap_w - text_width("· ", line_px, W_REGULAR)
        artist = _tail(nxt.artist, room, line_px, W_REGULAR)
    head_top = top + border + pad_y
    line_top = head_top + head_px * LINE_BOX + 6 * s
    height = line_top + line_px * LINE_BOX + pad_y + border - top

    def draw(opacity: float) -> list[str]:
        left = x + border + pad_x
        events = [
            shape_event(x, top, rrect_path(w, height, radius), BLACK, _UP_NEXT_BACKING * opacity),
            shape_event(x, top, ring_path(w, height, radius, border), GREEN, opacity),
            text_event(
                left, head_top, head, px=head_px, color=GREEN, weight=W_BLACK, opacity=opacity
            ),
            text_event(
                left, line_top, song, px=line_px, color=AMBER, weight=W_BOLD, opacity=opacity
            ),
        ]
        if artist:
            events.append(
                text_event(
                    left + song_w + gap_w,
                    line_top,
                    f"· {artist}",
                    px=line_px,
                    color=SOFT,
                    weight=W_REGULAR,
                    opacity=opacity,
                )
            )
        return events

    return _Box(height, draw)
