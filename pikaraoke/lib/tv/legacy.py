"""The now-playing, timecode and up-next overlays as they were before the redesign.

They stay in one ``legacy`` layer until Phase 4 replaces them with the during-song cards, and
deletes this module. The screen between songs is ``inter_song`` now.
"""

from __future__ import annotations

from dataclasses import dataclass

from pikaraoke.lib.tv.draw import ass_escape
from pikaraoke.lib.tv.state import OverlayState, ScreenMode

# ASS colors are BGR: &HBBGGRR&
_COLOR_NOWPLAYING = "&H507FFF&"  # rgb(255,127,80)  orange — now-playing title
_COLOR_UPNEXT = "&HB48246&"  # rgb(70,130,180)  blue   — upnext row
_COLOR_TIMECODE = "&HAAD5FF&"  # rgb(255,213,170) light orange — timecode row
_COLOR_SINGER_BLUE = "&HFACD8C&"  # rgb(140,205,250) light blue  — singer name on the upnext row
_OVERLAY_STYLE = "\\bord3\\shad2\\3c&H000000&\\4c&H000000&\\4a&H80&"

_ICON_PLAY = "▶"  # U+25B6
_ICON_CLEF = "𝄞"  # U+1D11E
_ICON_NEXT = "⏭"  # U+23ED
_ICON_MIC_SINGER = "🎙"  # U+1F399  condenser — matches web UI singer name
_ICON_MIC_VOCAL = "🗣️"  # U+1F32C  head exhale — vocal volume level


@dataclass(frozen=True)
class Overlay:
    """Declarative description of one line of OSD text."""

    anchor: str  # ASS anchor tag, e.g. "\\an7"
    pos: tuple[float, float]  # logical coords on 1920x1080 canvas
    font_size: int
    color: str
    text: str


def _overlay_font_size(screen_h: int, scale: float = 1.0) -> int:
    """A third of the old QR bitmap's side, the base unit these overlays sized against."""
    return int(max(120, screen_h // 6) * scale) // 3


def _fmt_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def render_ass(o: Overlay) -> str:
    """Render an Overlay to an ASS event string."""
    x, y = o.pos
    return f"{{{o.anchor}\\pos({x},{y})\\fs{o.font_size}{_OVERLAY_STYLE}\\c{o.color}}}{o.text}"


def _build_nowplaying_overlay(state: OverlayState, fs: int) -> Overlay:
    return Overlay(
        anchor="\\an9",
        pos=(1920, 0),
        font_size=fs,
        color=_COLOR_NOWPLAYING,
        text=f"{_ICON_PLAY} {ass_escape(state.now_playing_title or '')}",
    )


def _build_timecode_overlay(state: OverlayState, fs: int) -> Overlay:
    y = int(fs * 0.9)
    elapsed = _fmt_time(state.position)
    total = _fmt_time(state.duration)
    st_str = f"+{state.semitones}st" if state.semitones > 0 else f"{state.semitones}st"
    text = (
        f"{_ICON_MIC_SINGER} {ass_escape(state.singer_name)} | "
        f"{elapsed} / {total} | {_ICON_CLEF} {st_str}"
    )
    if state.dual_stem:
        text += f" | {_ICON_MIC_VOCAL} {int(state.vocal_volume * 100)}%"
    return Overlay(
        anchor="\\an9",
        pos=(1920, y),
        font_size=fs - 15,
        color=_COLOR_TIMECODE,
        text=text,
    )


def _build_upnext_overlay(state: OverlayState, fs: int) -> Overlay:
    y = int(fs * 0.9) + int((fs - 10) * 1.05)
    song = state.queue_preview[0]
    singer_part = f"{{\\c{_COLOR_SINGER_BLUE}}}{_ICON_MIC_SINGER} {ass_escape(song.singer)}"
    return Overlay(
        anchor="\\an9",
        pos=(1920, y),
        font_size=fs - 10,
        color=_COLOR_UPNEXT,
        text=f"{_ICON_NEXT} {ass_escape(song.title)} {singer_part}",
    )


def legacy_events(state: OverlayState) -> list[str]:
    """The ASS events the old screens drew for ``state``, in their old stacking order."""
    fs = _overlay_font_size(state.screen_h, state.overlay_scale)
    overlays: list[Overlay] = []

    if state.mode in (ScreenMode.PLAYING, ScreenMode.PAUSED) and not state.hide_now_playing:
        if state.now_playing_title:
            overlays.append(_build_nowplaying_overlay(state, fs))
            overlays.append(_build_timecode_overlay(state, fs))
        if state.queue_preview:
            overlays.append(_build_upnext_overlay(state, fs))

    return [render_ass(o) for o in overlays]
