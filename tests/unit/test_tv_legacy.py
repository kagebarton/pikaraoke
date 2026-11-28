"""The old now-playing, timecode, up-next and idle-list overlays, kept until Phases 3-4."""

from pikaraoke.lib.tv.legacy import (
    Overlay,
    _overlay_font_size,
    legacy_events,
    render_ass,
)
from pikaraoke.lib.tv.state import OverlayState, QueuedSong, ScreenMode

_SONG_A = QueuedSong(title="Take On Me", singer="UserA")
_SONG_B = QueuedSong(title="Bohemian Rhapsody", singer="UserB")


def _state(**overrides) -> OverlayState:
    defaults = dict(
        mode=ScreenMode.PLAYING,
        now_playing_title="Never Gonna Give You Up",
        queue_preview=(_SONG_A,),
        semitones=0,
        position=42.0,
        duration=212.0,
        screen_h=1080,
        hide_url=False,
        hide_now_playing=False,
        hide_clock=False,
        server_url="http://pikaraoke.local:5555",
        dual_stem=False,
        vocal_volume=0.0,
        singer_name="Singer1",
    )
    defaults.update(overrides)
    return OverlayState(**defaults)


def _idle(**overrides) -> OverlayState:
    return _state(mode=ScreenMode.IDLE, now_playing_title=None, singer_name="", **overrides)


class TestIdle:
    def test_the_queue_list_shows_when_songs_are_waiting(self):
        events = legacy_events(_idle(queue_preview=(_SONG_A, _SONG_B)))
        assert len(events) == 1
        assert "Take On Me" in events[0] and "2. Bohemian Rhapsody" in events[0]

    def test_nothing_when_the_queue_is_empty(self):
        assert legacy_events(_idle(queue_preview=())) == []

    def test_nothing_when_now_playing_is_hidden(self):
        assert legacy_events(_idle(queue_preview=(_SONG_A,), hide_now_playing=True)) == []


class TestPlaying:
    def test_title_timecode_and_up_next(self):
        title, timecode, upnext = legacy_events(_state())
        assert "Never Gonna Give You Up" in title
        assert "0:42 / 3:32" in timecode and "Singer1" in timecode
        assert "Take On Me" in upnext

    def test_no_up_next_when_the_queue_is_empty(self):
        assert len(legacy_events(_state(queue_preview=()))) == 2

    def test_no_title_or_timecode_without_a_title(self):
        events = legacy_events(_state(now_playing_title=None))
        assert len(events) == 1 and "Take On Me" in events[0]

    def test_all_hidden_by_the_preference(self):
        assert legacy_events(_state(hide_now_playing=True)) == []

    def test_paused_draws_the_same_as_playing(self):
        assert legacy_events(_state(mode=ScreenMode.PAUSED)) == legacy_events(_state())

    def test_timecode_reflects_position_and_duration(self):
        timecode = legacy_events(_state(position=90.0, duration=210.0))[1]
        assert "1:30" in timecode and "3:30" in timecode

    def test_timecode_shows_pitch(self):
        assert "+3st" in legacy_events(_state(semitones=3))[1]
        assert "-2st" in legacy_events(_state(semitones=-2))[1]

    def test_timecode_shows_vocals_only_for_dual_stem(self):
        assert "🗣️" not in legacy_events(_state(dual_stem=False))[1]
        timecode = legacy_events(_state(dual_stem=True, vocal_volume=0.4))[1]
        assert "🗣️" in timecode and "40%" in timecode
        assert "0%" in legacy_events(_state(dual_stem=True, vocal_volume=0.0))[1]


class TestScale:
    def test_overlay_scale_threads_into_font_size(self):
        assert f"\\fs{_overlay_font_size(1080, 2.0)}" in legacy_events(_state(overlay_scale=2.0))[0]
        assert _overlay_font_size(1080, 2.0) > _overlay_font_size(1080, 1.0)


class TestRenderAss:
    def test_contains_anchor_position_size_and_text_last(self):
        o = Overlay("\\an7", (100.0, 0.0), 30, "&HFFFFFF&", "http://test")
        result = render_ass(o)
        assert "\\an7" in result and "\\pos(100.0,0.0)" in result and "\\fs30" in result
        assert result.endswith("http://test")


class TestUserTextIsEscaped:
    def test_title_braces_and_backslash_neutralized(self):
        title = legacy_events(_state(now_playing_title="Evil {\\b1}Title}"))[0]
        body = title.split("}", 1)[1]  # past the style block
        assert "{" not in body and "}" not in body and "\\" not in body

    def test_timecode_escapes_singer_name(self):
        timecode = legacy_events(_state(singer_name="DJ {evil}"))[1]
        assert "{evil}" not in timecode and "(evil)" in timecode

    def test_upnext_escapes_title_and_singer_but_keeps_its_own_colour_tag(self):
        song = QueuedSong(title="A{\\b1}B", singer="C}D")
        text = legacy_events(_state(queue_preview=(song,)))[2].split("}", 1)[1]
        assert "A(⧵b1)B" in text and "C)D" in text
        assert text.count("{") == 1 and text.count("}") == 1  # only the singer-colour block

    def test_queue_list_keeps_its_row_separator_but_escapes_the_title(self):
        songs = (QueuedSong(title="Row\\None", singer="S1"), QueuedSong(title="T2", singer="S2"))
        text = legacy_events(_idle(queue_preview=songs))[0]
        assert text.count("\\N") == 1 and "Row⧵None" in text
