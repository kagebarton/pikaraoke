"""The cards over the song: which boxes show, where they sit, and what they say."""

import re

import pytest

from pikaraoke.lib.tv.during_song import Stage, during_song_layers, row_moving, stage
from pikaraoke.lib.tv.layer import CANVAS_W, Z_SCREEN
from pikaraoke.lib.tv.queue_view import NextSong, QueueView, Reveal
from pikaraoke.lib.tv.screens import compute_layers
from pikaraoke.lib.tv.state import NowSong, OverlayState, ScreenMode
from pikaraoke.lib.tv.text_fit import ELLIPSIS, text_width
from pikaraoke.lib.tv.timeline import TimelineSnapshot

REGULAR, BOLD, BLACK = 400, 700, 900
RIGHT = CANVAS_W - 16  # the stack's right edge at the default margin

NEXT = NextSong("a.mp4:Jae", "Jae", "Dancing Queen", "ABBA")


def now_song(**overrides) -> NowSong:
    defaults = dict(
        song="Bohemian Rhapsody",
        artist="Queen",
        singer="Mina",
        semitones=2,
        dual_stem=True,
        vocal_volume=0.4,
        position=102.0,
        duration=355.0,
    )
    defaults.update(overrides)
    return NowSong(**defaults)


_DEFAULT = object()


def state(
    *,
    play_s: float = 102.0,
    started: bool = True,
    paused: bool = False,
    next_song: NextSong | None = NEXT,
    song: NowSong | None = _DEFAULT,
    **overrides,
) -> OverlayState:
    """A song playing with ``play_s`` seconds on its play clock, ``next_song`` waiting behind it."""
    defaults = dict(
        mode=ScreenMode.PAUSED if paused else ScreenMode.PLAYING,
        song=now_song() if song is _DEFAULT else song,
        screen_h=1080,
        hide_url=False,
        hide_now_playing=False,
        hide_clock=False,
        server_url="http://pikaraoke.local:5555",
        song_countdown=8,
        queue=QueueView(up_next=next_song),
        timeline=TimelineSnapshot(started=started, since_start=play_s, play_s=play_s),
    )
    defaults.update(overrides)
    return OverlayState(**defaults)


def at(position: float, duration: float = 355.0, **kwargs) -> OverlayState:
    """A state whose play clock and video position agree, as they do until someone seeks."""
    return state(play_s=position, song=now_song(position=position, duration=duration), **kwargs)


def layers_by_key(st: OverlayState) -> dict:
    return {layer.key: layer for layer in during_song_layers(st)}


def approx(value):
    """Event coordinates are written with two decimals."""
    return pytest.approx(value, abs=0.01)


def is_shape(event: str) -> bool:
    return "\\p1}" in event


def text_of(event: str) -> str:
    return event.split("}", 1)[1]


def texts(layer, opacity=1.0) -> list[str]:
    return [text_of(e) for e in layer.draw(opacity) if not is_shape(e)]


def event_with(layer, text: str, opacity=1.0) -> str:
    return next(e for e in layer.draw(opacity) if not is_shape(e) and text_of(e) == text)


def pos(event: str) -> tuple[float, float]:
    return tuple(map(float, re.search(r"\\pos\(([-\d.]+),([-\d.]+)\)", event).groups()))


def font_size(event: str) -> float:
    return float(re.search(r"\\fs([\d.]+)", event).group(1))


def box(event: str) -> tuple[float, float, float, float]:
    """(x, y, width, height) of a drawn rounded-rect event."""
    x, y = pos(event)
    nums = [float(n) for n in re.findall(r"[-\d.]+", event.split("\\p1}")[1])]
    return x, y, max(nums[0::2]), max(nums[1::2])


def backing(layer, opacity=1.0) -> tuple[float, float, float, float]:
    """The card's backing panel: the layer's first event."""
    return box(layer.draw(opacity)[0])


# ── Which boxes show ───────────────────────────────────────────────────────────

FULL, COMPACT = "full", "compact"


@pytest.mark.parametrize(
    ("st", "expected"),
    [
        # The full card runs on playing time, and the rest of the stack follows from it.
        (at(3), Stage(FULL, next_line=True, up_next=False)),
        (at(14.9), Stage(FULL, next_line=True, up_next=False)),
        (at(15.0), Stage(COMPACT, next_line=True, up_next=False)),
        (at(102), Stage(COMPACT, next_line=True, up_next=False)),
        # The up-next card comes with 30 s left, and takes the Next line's place.
        (at(324.9), Stage(COMPACT, next_line=True, up_next=False)),
        (at(325.0), Stage(COMPACT, next_line=False, up_next=True)),
        (at(350), Stage(COMPACT, next_line=False, up_next=True)),
        # With nobody queued, the middle of the song is the compact card alone.
        (at(3, next_song=None), Stage(FULL, next_line=False, up_next=False)),
        (at(102, next_song=None), Stage(COMPACT, next_line=False, up_next=False)),
        (at(350, next_song=None), Stage(COMPACT, next_line=False, up_next=False)),
        # Pause brings the full card back at any time; in the last 30 s the up-next card stays.
        (at(102, paused=True), Stage(FULL, next_line=True, up_next=False)),
        (at(340, paused=True), Stage(FULL, next_line=False, up_next=True)),
        (at(102, paused=True, next_song=None), Stage(FULL, next_line=False, up_next=False)),
        # A song under 45 s splits its time evenly between the full card and the up-next card.
        (at(19.9, duration=40), Stage(FULL, next_line=True, up_next=False)),
        (at(20.0, duration=40), Stage(COMPACT, next_line=False, up_next=True)),
        (at(15.0, duration=45), Stage(COMPACT, next_line=False, up_next=True)),
        (at(15.0, duration=44.9), Stage(FULL, next_line=True, up_next=False)),
        # Both halves run on the play clock, so mpv's position running ahead of it (the setup
        # after the duration arrives) neither overlaps the two cards nor leaves a gap between them.
        (state(play_s=19.0, song=now_song(position=21.0, duration=40)), Stage(FULL, True, False)),
        (
            state(play_s=21.0, song=now_song(position=19.0, duration=40)),
            Stage(COMPACT, False, True),
        ),
        # Paused in the second half: the full card comes back over the up-next card.
        (at(30, duration=40, paused=True), Stage(FULL, next_line=False, up_next=True)),
        (at(30, duration=40, next_song=None), Stage(COMPACT, next_line=False, up_next=False)),
        # A duration mpv has not reported leaves the time left unknown: no up-next card.
        (at(100, duration=0), Stage(COMPACT, next_line=True, up_next=False)),
        # Seeking moves the video but not the play clock, so the full card does not come back...
        (state(play_s=100, song=now_song(position=5.0)), Stage(COMPACT, True, False)),
        # ...and the up-next card follows the time left, so seeking out of the last 30 s ends it.
        (state(play_s=330, song=now_song(position=100.0)), Stage(COMPACT, True, False)),
        (state(play_s=3, song=now_song(position=340.0)), Stage(FULL, False, True)),
    ],
)
def test_stage_table(st, expected):
    assert stage(st) == expected


class TestNothingShows:
    def test_before_the_song_has_started(self):
        assert stage(state(started=False)) is None
        assert during_song_layers(state(started=False)) == []

    def test_between_songs(self):
        assert during_song_layers(state(song=None, mode=ScreenMode.IDLE)) == []

    def test_when_the_cards_are_hidden(self):
        for play_s in (3, 102, 340):
            assert during_song_layers(at(play_s, hide_now_playing=True)) == []

    def test_in_the_last_second(self):
        assert stage(at(300, duration=301.5)) is not None
        assert stage(at(300.5, duration=301.5)) is None
        assert during_song_layers(at(354.5)) == []

    def test_while_a_skip_fades_out(self):
        skipping = TimelineSnapshot(started=True, since_start=50, play_s=50, since_ending=0.0)
        assert stage(state(timeline=skipping)) is None

    def test_a_song_of_unknown_length_has_no_last_second(self):
        assert stage(at(100, duration=0)) is not None

    def test_hiding_the_cards_leaves_the_corners(self):
        keys = {l.key for l in compute_layers(at(102, hide_now_playing=True)).layers}
        assert keys == {"corner:clock", "corner:address"}

    def test_the_idle_screen_draws_no_cards(self):
        keys = {l.key for l in compute_layers(state(mode=ScreenMode.IDLE)).layers}
        assert not keys & {"full", "compact"}


# ── Keys: what crossfades ──────────────────────────────────────────────────────


class TestKeys:
    def test_each_stage_has_its_own_keys(self):
        assert list(layers_by_key(at(3))) == ["full", "next:a.mp4:Jae"]
        assert list(layers_by_key(at(102))) == ["compact", "smallnext:a.mp4:Jae"]
        assert list(layers_by_key(at(340))) == ["compact", "upnext:a.mp4:Jae:under-compact"]

    def test_the_card_alone_when_nobody_is_next(self):
        assert list(layers_by_key(at(102, next_song=None))) == ["compact"]

    def test_the_stage_change_is_a_new_key_so_it_crossfades(self):
        assert set(layers_by_key(at(14.9))) & set(layers_by_key(at(15.0))) == set()

    def test_a_pause_in_the_last_30_s_moves_the_up_next_card_to_a_new_key(self):
        playing, paused = layers_by_key(at(340)), layers_by_key(at(340, paused=True))
        assert [k for k in playing if k.startswith("upnext")] == ["upnext:a.mp4:Jae:under-compact"]
        assert [k for k in paused if k.startswith("upnext")] == ["upnext:a.mp4:Jae:under-full"]

    def test_the_time_ticking_does_not_change_a_key(self):
        assert list(layers_by_key(at(40))) == list(layers_by_key(at(41)))

    def test_a_different_next_song_is_a_new_key(self):
        other = NextSong("b.mp4:Leo", "Leo", "Africa", "Toto")
        assert list(layers_by_key(at(102, next_song=other))) == ["compact", "smallnext:b.mp4:Leo"]

    def test_every_box_sits_in_the_screen_level_under_the_corners(self):
        assert all(layer.z == Z_SCREEN for layer in during_song_layers(at(3)))


# ── The full card ──────────────────────────────────────────────────────────────


class TestFullCard:
    def test_it_is_656_wide_top_right_at_the_margin(self):
        x, y, w, h = backing(layers_by_key(at(3))["full"])
        assert (x, y, w) == (RIGHT - 656, 16, 656)

    def test_it_backs_the_text_with_70_percent_black(self):
        assert "\\1a&H4D&" in layers_by_key(at(3))["full"].draw(1.0)[0]  # 30% see-through
        assert "\\1a&HA6&" in layers_by_key(at(3))["full"].draw(0.5)[0]  # 70% x 50% = 35%

    def test_the_title_is_amber_black_44_and_the_artist_soft_regular_34(self):
        full = layers_by_key(at(3))["full"]
        title, artist = event_with(full, "Bohemian Rhapsody"), event_with(full, "Queen")
        assert pos(title) == (RIGHT - 656 + 16, 16 + 12)
        assert font_size(title) == approx(44 * 1.2)
        assert "\\fnLato Black" in title and "\\c&H0EB7F1&" in title
        assert font_size(artist) == approx(34 * 1.2)
        assert "\\c&HE0DEDB&" in artist
        assert pos(artist)[1] == approx(16 + 12 + 53 + 4)  # under the 53 px head row, 4 apart

    def test_the_singer_is_green_black_40_at_the_right_edge_after_its_mic(self):
        full = layers_by_key(at(3))["full"]
        singer = event_with(full, "Mina")
        block_w = 34 + 10 + text_width("Mina", 40, BLACK)
        assert pos(singer)[0] == approx(RIGHT - 16 - block_w + 34 + 10)
        assert font_size(singer) == approx(40 * 1.2)
        assert "\\c&H71CC2E&" in singer
        mic = next(e for e in full.draw(1.0) if is_shape(e) and "\\c&H71CC2E&" in e)
        assert pos(mic)[0] == approx(RIGHT - 16 - block_w)

    def test_the_settings_row_has_the_key_and_the_vocal_level_then_the_time(self):
        full = layers_by_key(at(102 - 100))["full"]  # 2 s in
        assert texts(full)[-3:] == ["Key +2", "Original Vocals 40%", "0:02 / 5:55"]

    def test_the_time_is_right_aligned_in_soft_regular_30(self):
        full = layers_by_key(at(3))["full"]
        time = event_with(full, "0:03 / 5:55")
        assert font_size(time) == approx(30 * 1.2)
        assert pos(time)[0] == approx(RIGHT - 16 - text_width("0:03 / 5:55", 30, REGULAR))

    @pytest.mark.parametrize(
        ("semitones", "label"), [(0, "Key 0"), (2, "Key +2"), (-1, "Key -1"), (12, "Key +12")]
    )
    def test_the_key_tag(self, semitones, label):
        song = now_song(semitones=semitones, position=3.0)
        assert label in texts(layers_by_key(state(play_s=3, song=song))["full"])

    def test_a_song_with_one_track_has_no_vocal_tag(self):
        song = now_song(dual_stem=False, position=3.0)
        listed = texts(layers_by_key(state(play_s=3, song=song))["full"])
        assert "Key +2" in listed and not any("Vocals" in t for t in listed)

    def test_the_vocal_level_is_a_rounded_percent(self):
        song = now_song(vocal_volume=0.175, position=3.0)
        assert "Original Vocals 18%" in texts(layers_by_key(state(play_s=3, song=song))["full"])

    def test_paused_swaps_the_time_for_a_pause_mark_and_the_word(self):
        full = layers_by_key(at(3, paused=True))["full"]
        listed = texts(full)
        assert "Paused" in listed and "0:03 / 5:55" not in listed
        playing = layers_by_key(at(3))["full"]
        assert len(full.draw(1.0)) == len(playing.draw(1.0)) + 1  # the mark is a shape event
        assert "\\c&HFFFFFF&" in event_with(full, "Paused")
        assert pos(event_with(full, "Paused"))[0] + text_width("Paused", 30, BOLD) == approx(
            RIGHT - 16
        )

    def test_the_next_line_sits_8_px_under_the_card(self):
        keys = layers_by_key(at(3))
        _, y, _, h = backing(keys["full"])
        nx, ny, nw, _ = backing(keys["next:a.mp4:Jae"])
        assert (nx, nw) == (RIGHT - 656, 656)
        assert ny == approx(y + h + 8)

    def test_the_next_line_reads_next_then_the_singer_then_the_song_on_one_baseline(self):
        line = layers_by_key(at(3))["next:a.mp4:Jae"]
        label, singer, song = (event_with(line, t) for t in ("NEXT", "Jae", "Dancing Queen"))
        assert [font_size(e) / 1.2 for e in (label, singer, song)] == approx([24, 34, 30])
        # Each text's baseline is its top plus 0.987 of its size, and they all agree.
        baselines = [pos(e)[1] + 0.987 * font_size(e) / 1.2 for e in (label, singer, song)]
        assert baselines == approx([baselines[0]] * 3)
        assert pos(singer)[0] > pos(label)[0] and pos(song)[0] > pos(singer)[0]

    def test_a_song_with_no_artist_has_no_artist_line(self):
        song = now_song(artist="", position=3.0)
        full = layers_by_key(state(play_s=3, song=song))["full"]
        assert "Queen" not in texts(full)
        with_artist = backing(layers_by_key(at(3))["full"])[3]
        assert backing(full)[3] == approx(with_artist - 4 - 34 * 1.2)


class TestFullCardLongText:
    TITLE = "Bohemian Rhapsody (Live at Wembley Stadium, Remastered 2011) Extended Cut Edition"
    SINGER = "Mina and the Thursday Night Crew"

    def test_a_long_title_wraps_to_two_lines_and_the_second_is_cut(self):
        song = now_song(song=self.TITLE, position=3.0)
        full = layers_by_key(state(play_s=3, song=song))["full"]
        lines = [text_of(e) for e in full.draw(1.0) if "\\c&H0EB7F1&" in e and not is_shape(e)]
        assert len(lines) == 2
        assert lines[1].endswith(ELLIPSIS)
        assert not lines[0].endswith(ELLIPSIS)

    def test_the_card_grows_by_a_line_for_a_two_line_title(self):
        short = backing(layers_by_key(at(3))["full"])[3]
        song = now_song(song=self.TITLE, position=3.0)
        tall = backing(layers_by_key(state(play_s=3, song=song))["full"])[3]
        # The head row is never under the singer block's 53 px, so one line is 53 and two are 105.6.
        assert tall == approx(short + 2 * 44 * 1.2 - 53)

    def test_a_long_singer_is_cut_to_260_and_the_title_gets_what_is_left(self):
        song = now_song(singer=self.SINGER, position=3.0)
        full = layers_by_key(state(play_s=3, song=song))["full"]
        name = next(t for t in texts(full) if t.startswith("Mina and"))
        assert name.endswith(ELLIPSIS) and text_width(name, 40, BLACK) <= 260

    def test_a_long_artist_is_cut_on_one_line(self):
        song = now_song(artist="The Very Long Named Orchestra " * 4, position=3.0)
        full = layers_by_key(state(play_s=3, song=song))["full"]
        artist = next(t for t in texts(full) if t.startswith("The Very"))
        assert artist.endswith(ELLIPSIS) and text_width(artist, 34, REGULAR) <= 624

    def test_markup_in_a_name_is_neutralised(self):
        song = now_song(song="Evil {\\b1}Song}", singer="DJ {x}", position=3.0)
        full = layers_by_key(state(play_s=3, song=song))["full"]
        assert "Evil (⧵b1)Song)" in texts(full) and "DJ (x)" in texts(full)

    def test_the_widest_settings_row_still_fits_beside_its_time(self):
        song = now_song(semitones=-12, vocal_volume=1.0, position=603.0, duration=3599.0)
        full = layers_by_key(state(play_s=3, song=song))["full"]
        x, _, w, _ = backing(full)
        last_tag = max(
            pos(e)[0] + text_width(text_of(e), 28, BOLD)
            for e in full.draw(1.0)
            if not is_shape(e) and text_of(e) in ("Key -12", "Original Vocals 100%")
        )
        time = event_with(full, "10:03 / 59:59")
        assert last_tag + 10 < pos(time)[0] and pos(time)[0] + 1 > x


# ── The compact card ───────────────────────────────────────────────────────────


class TestCompactCard:
    def test_it_is_as_wide_as_its_text_between_420_and_560(self):
        short = now_song(song="Halo", artist="Beyonce", singer="Ann", position=100.0)
        _, _, w, _ = backing(layers_by_key(state(song=short))["compact"])
        assert w == 420
        long = now_song(song="Bohemian Rhapsody (Live at Wembley)", position=100.0)
        _, _, w, _ = backing(layers_by_key(state(song=long))["compact"])
        assert w == 560
        mid = now_song(song="Bohemian Rhapsody", position=100.0)
        _, _, w, _ = backing(layers_by_key(state(song=mid))["compact"])
        assert 420 < w < 560

    def test_it_sits_top_right_and_is_tall_enough_for_two_lines_and_the_strip_clearance(self):
        x, y, w, h = backing(layers_by_key(at(102))["compact"])
        assert x + w == approx(RIGHT) and y == 16
        assert h == approx(6 + 36 * 1.2 + 2 + 28 * 1.2 + 12)

    def test_it_shows_neither_the_key_nor_the_vocal_level(self):
        listed = texts(layers_by_key(at(102))["compact"])
        assert not any("Key" in t or "Vocals" in t for t in listed)

    def test_line_one_has_the_title_left_and_the_singer_right(self):
        compact = layers_by_key(at(102))["compact"]
        x, _, w, _ = backing(compact)
        title, singer = event_with(compact, "Bohemian Rhapsody"), event_with(compact, "Mina")
        assert pos(title)[0] == approx(x + 12)
        assert font_size(title) == approx(36 * 1.2)
        block_w = 28 + 10 + text_width("Mina", 34, BLACK)
        assert pos(singer)[0] == approx(x + w - 12 - block_w + 28 + 10)
        assert font_size(singer) == approx(34 * 1.2)

    def test_line_two_has_the_artist_left_and_the_time_right(self):
        compact = layers_by_key(at(102))["compact"]
        x, y, w, _ = backing(compact)
        artist, time = event_with(compact, "Queen"), event_with(compact, "1:42 / 5:55")
        assert pos(artist)[0] == approx(x + 12)
        assert pos(time)[0] == approx(x + w - 12 - text_width("1:42 / 5:55", 28, REGULAR))
        assert pos(artist)[1] == pos(time)[1] == approx(y + 6 + 36 * 1.2 + 2)
        assert font_size(artist) == approx(28 * 1.2)

    def test_with_no_artist_the_time_stands_alone_on_the_right(self):
        song = now_song(artist="", position=102.0)
        compact = layers_by_key(state(song=song))["compact"]
        assert [t for t in texts(compact) if t[0].isdigit()] == ["1:42 / 5:55"]
        assert "Queen" not in texts(compact)

    def test_a_long_title_is_cut_on_one_line_to_fit_beside_the_singer(self):
        song = now_song(song="Bohemian Rhapsody (Live at Wembley Stadium, Remastered)")
        compact = layers_by_key(state(song=song))["compact"]
        title = next(t for t in texts(compact) if t.startswith("Bohemian"))
        block_w = 28 + 10 + text_width("Mina", 34, BLACK)
        assert title.endswith(ELLIPSIS)
        assert text_width(title, 36, BLACK) <= 560 - 24 - 20 - block_w

    def test_the_singer_is_cut_to_220(self):
        song = now_song(singer="Mina and the Thursday Night Crew")
        name = next(t for t in texts(layers_by_key(state(song=song))["compact"]) if "Mina" in t)
        assert name.endswith(ELLIPSIS) and text_width(name, 34, BLACK) <= 220

    def test_the_width_does_not_change_when_the_clock_gains_a_digit(self):
        # Line two is the wider one here. Lato's digits are one width, so 9:59 -> 10:00 would
        # widen the time by one digit if it were measured as it stands.
        wide = dict(song="Hi", artist="Ab Cd Ef Gh Ij Kl Mn", duration=720.0)
        a = backing(layers_by_key(state(song=now_song(position=599.0, **wide)))["compact"])
        b = backing(layers_by_key(state(song=now_song(position=600.0, **wide)))["compact"])
        assert 420 < a[2] < 560 and a == b

    def test_the_progress_strip_is_the_share_played_in_info_blue_over_a_pale_track(self):
        compact = layers_by_key(at(100, duration=400))["compact"]
        x, y, w, h = backing(compact)
        track, fill = [e for e in compact.draw(1.0) if is_shape(e) and "\\clip" in e]
        assert "\\c&HDC9832&" in fill  # #3298dc
        assert box(track)[2] == approx(w) and box(fill)[2] == approx(w * 0.25)
        assert box(track)[3] == 6 and pos(track)[1] == approx(y + h - 6)

    def test_the_strip_is_clipped_to_the_cards_rounded_corners(self):
        compact = layers_by_key(at(100, duration=400))["compact"]
        x, y, w, h = backing(compact)
        track = next(e for e in compact.draw(1.0) if "\\clip" in e)
        clip = re.search(r"\\clip\(([^)]*)\)", track).group(1)
        nums = [float(n) for n in re.findall(r"[-\d.]+", clip)]
        assert (min(nums[0::2]), max(nums[0::2])) == (approx(x), approx(x + w))
        assert (min(nums[1::2]), max(nums[1::2])) == (approx(y), approx(y + h))

    def test_with_no_duration_the_strip_is_an_empty_track(self):
        compact = layers_by_key(at(100, duration=0))["compact"]
        assert len([e for e in compact.draw(1.0) if "\\clip" in e]) == 1

    def test_the_small_next_line_sits_under_it_right_aligned(self):
        keys = layers_by_key(at(102))
        _, y, _, h = backing(keys["compact"])
        x, ny, w, nh = backing(keys["smallnext:a.mp4:Jae"])
        assert x + w == approx(RIGHT) and ny == approx(y + h + 8)
        assert nh == approx(6 + 28 * 1.2)
        assert texts(keys["smallnext:a.mp4:Jae"]) == ["Next", "Jae", "· Dancing Queen"]

    def test_a_long_next_song_is_cut_to_560_wide(self):
        other = NextSong("b.mp4:Leo", "Leo", "Dancing Queen " * 8, "ABBA")
        line = layers_by_key(at(102, next_song=other))["smallnext:b.mp4:Leo"]
        _, _, w, _ = backing(line)
        assert w <= 560 and texts(line)[-1].endswith(ELLIPSIS)

    def test_a_singer_too_long_for_the_line_leaves_the_song_out(self):
        other = NextSong("b.mp4:Leo", "Leo the Long " * 10, "Africa", "Toto")
        line = layers_by_key(at(102, next_song=other))["smallnext:b.mp4:Leo"]
        assert backing(line)[2] <= 560 and len(texts(line)) == 2


# ── The up-next card ───────────────────────────────────────────────────────────


class TestUpNextCard:
    def test_it_is_596_wide_right_aligned_under_the_compact_card(self):
        keys = layers_by_key(at(340))
        _, y, _, h = backing(keys["compact"])
        x, uy, w, _ = backing(keys["upnext:a.mp4:Jae:under-compact"])
        assert (x, w) == (RIGHT - 596, 596) and uy == approx(y + h + 8)

    def test_it_sits_under_the_full_card_when_paused(self):
        keys = layers_by_key(at(340, paused=True))
        _, y, _, h = backing(keys["full"])
        _, uy, _, _ = backing(keys["upnext:a.mp4:Jae:under-full"])
        assert uy == approx(y + h + 8)

    def test_it_has_75_percent_black_and_a_green_border_ring(self):
        events = layers_by_key(at(340))["upnext:a.mp4:Jae:under-compact"].draw(1.0)
        assert "\\1a&H40&" in events[0] and "\\c&H000000&" in events[0]
        assert "\\c&H71CC2E&" in events[1] and "\\1a&H00&" in events[1]
        assert events[1].count(" m ") == 1  # the outer rounded rect and the inner one, reversed

    def test_it_names_the_singer_then_the_song_amber_then_the_artist(self):
        card = layers_by_key(at(340))["upnext:a.mp4:Jae:under-compact"]
        assert texts(card) == ["Jae, you're up next", "Dancing Queen", "· ABBA"]
        head, song = event_with(card, "Jae, you're up next"), event_with(card, "Dancing Queen")
        assert font_size(head) == approx(46 * 1.2) and font_size(song) == approx(32 * 1.2)
        assert "\\c&H0EB7F1&" in song and "\\fnLato\\b1" in song
        x = RIGHT - 596 + 3 + 16
        assert pos(head)[0] == pos(song)[0] == approx(x)

    def test_the_artist_follows_the_song_after_a_space(self):
        card = layers_by_key(at(340))["upnext:a.mp4:Jae:under-compact"]
        song_w = text_width("Dancing Queen", 32, BOLD)
        assert pos(event_with(card, "· ABBA"))[0] == approx(
            RIGHT - 596 + 19 + song_w + text_width(" ", 32, REGULAR)
        )

    def test_a_hidden_pick_shows_the_masks_and_never_the_real_lines(self):
        hidden = NextSong("b.mp4:Leo", "?????", "???? ?????", "", Reveal("Leo", "Africa", "Toto"))
        card = layers_by_key(at(340, next_song=hidden))["upnext:b.mp4:Leo:under-compact"]
        assert texts(card) == ["?????, you're up next", "???? ?????"]

    def test_a_song_with_no_artist_is_the_song_alone(self):
        other = NextSong("b.mp4:Leo", "Leo", "Africa", "")
        card = layers_by_key(at(340, next_song=other))["upnext:b.mp4:Leo:under-compact"]
        assert texts(card) == ["Leo, you're up next", "Africa"]

    def test_a_long_singer_is_cut_before_the_words_you_are_up_next(self):
        other = NextSong("b.mp4:Leo", "Mina and the Thursday Night Crew of Seven", "Africa", "Toto")
        card = layers_by_key(at(340, next_song=other))["upnext:b.mp4:Leo:under-compact"]
        head = texts(card)[0]
        assert head.endswith(ELLIPSIS + ", you're up next")
        assert text_width(head, 46, BLACK) <= 596 - 38

    def test_a_long_artist_is_cut_before_the_song(self):
        other = NextSong("b.mp4:Leo", "Leo", "Africa", "The Very Long Named Orchestra " * 3)
        card = layers_by_key(at(340, next_song=other))["upnext:b.mp4:Leo:under-compact"]
        assert texts(card)[1] == "Africa" and texts(card)[2].endswith(ELLIPSIS)

    def test_a_long_song_is_cut_and_takes_the_artist_with_it(self):
        other = NextSong("b.mp4:Leo", "Leo", "Africa and Other Long Songs " * 4, "Toto")
        card = layers_by_key(at(340, next_song=other))["upnext:b.mp4:Leo:under-compact"]
        assert len(texts(card)) == 2 and texts(card)[1].endswith(ELLIPSIS)


# ── Scale, margin and fading ───────────────────────────────────────────────────


class TestScaleMarginAndFade:
    @pytest.mark.parametrize("margin", [0, 16, 40])
    def test_the_stack_sits_the_margin_in_from_the_top_and_right(self, margin):
        for st in (at(3, overlay_margin=margin), at(102, overlay_margin=margin)):
            card = next(iter(layers_by_key(st).values()))
            x, y, w, _ = backing(card)
            assert (x + w, y) == (CANVAS_W - margin, margin)

    def test_the_scale_multiplies_every_size_but_not_the_margin(self):
        x, y, w, h = backing(layers_by_key(at(3))["full"])
        x2, y2, w2, h2 = backing(layers_by_key(at(3, overlay_scale=2.0))["full"])
        assert (w2, x2 + w2, y2) == (2 * w, RIGHT, 16)
        assert h2 > 1.9 * h  # texts measure a little differently at 2x, so not exactly double

    def test_the_text_scales_with_the_card(self):
        title = event_with(layers_by_key(at(3, overlay_scale=2.0))["full"], "Bohemian Rhapsody")
        assert font_size(title) == approx(2 * 44 * 1.2)

    def test_a_fading_card_multiplies_its_opacity_into_every_alpha(self):
        full = layers_by_key(at(3))["full"]
        events = full.draw(0.5)
        assert "\\1a&HA6&" in events[0]
        assert all("\\1a&H80&" in e for e in events if "\\fnLato Black" in e)


# ── The settings row on the compact card ───────────────────────────────────────


def with_row(progress, changed, play_s=102.0, song=None, **kwargs) -> OverlayState:
    """A song with the settings row ``progress`` grown for a ``changed`` setting."""
    song = song or now_song(position=play_s)
    timeline = TimelineSnapshot(
        started=True, play_s=play_s, row_progress=progress, row_changed=changed
    )
    return state(play_s=play_s, song=song, timeline=timeline, **kwargs)


ROW_FULL = 8 + 8 + 26 * 1.2  # the gap under line two (2 + 6), then the tags at 26 px


class TestSettingsRow:
    def compact(self, progress, changed="key", **kwargs):
        return layers_by_key(with_row(progress, changed, **kwargs))["compact"]

    def test_the_card_grows_by_the_row_as_far_as_it_has_progressed(self):
        base = backing(layers_by_key(at(102))["compact"])[3]
        for progress in (0.0, 0.25, 0.5, 1.0):
            assert backing(self.compact(progress))[3] == approx(base + ROW_FULL * progress)

    def test_a_row_with_no_progress_draws_no_tags_and_leaves_the_card_alone(self):
        plain = layers_by_key(at(102))["compact"].draw(1.0)
        assert self.compact(0.0).draw(1.0) == plain

    def test_the_grown_card_has_a_tag_for_the_key_and_one_for_the_vocal_level(self):
        listed = texts(self.compact(1.0))
        assert listed[-2:] == ["Key +2", "Original Vocals 40%"]
        assert event_with(self.compact(1.0), "Key +2") and font_size(
            event_with(self.compact(1.0), "Key +2")
        ) == approx(26 * 1.2)

    def test_the_tags_sit_8_px_under_line_two_inside_the_card(self):
        compact = self.compact(1.0)
        x, y, w, h = backing(compact)
        key = event_with(compact, "Key +2")
        line_two = y + 6 + 36 * 1.2 + 2
        assert pos(key) == (approx(x + 12 + 10), approx(line_two + 28 * 1.2 + 8 + 4))
        assert pos(key)[1] + 26 * 1.2 < y + h - 12  # clear of the strip's padding

    def test_the_second_tag_follows_the_first_10_px_on(self):
        compact = self.compact(1.0)
        x = backing(compact)[0]
        second = event_with(compact, "Original Vocals 40%")
        first_w = text_width("Key +2", 26, BOLD) + 20
        assert pos(second)[0] == approx(x + 12 + first_w + 10 + 10)

    def test_the_tag_that_changed_is_amber_and_the_other_a_dimmer_soft_grey(self):
        key, vocals = (
            event_with(self.compact(1.0, "key"), t) for t in ("Key +2", "Original Vocals 40%")
        )
        assert "\\c&H0EB7F1&" in key and "\\1a&H00&" in key
        assert "\\c&HE0DEDB&" in vocals and "\\1a&H4D&" in vocals  # 70%

    def test_the_highlight_follows_the_setting(self):
        key, vocals = (
            event_with(self.compact(1.0, "vocals"), t) for t in ("Key +2", "Original Vocals 40%")
        )
        assert "\\c&HE0DEDB&" in key and "\\c&H0EB7F1&" in vocals

    def test_the_tags_fade_in_with_the_rows_progress(self):
        key = event_with(self.compact(0.5), "Key +2")
        assert "\\1a&H80&" in key  # amber at 50%
        box = next(
            e
            for e in self.compact(0.5).draw(1.0)
            if is_shape(e) and "\\clip" in e and "\\c&HFFFFFF&" in e
        )
        assert "\\1a&HED&" in box  # the 14% white box at 50% is 7%

    def test_the_tags_are_clipped_to_the_card_as_it_stands(self):
        compact = self.compact(0.5)
        x, y, w, h = backing(compact)
        clip = re.search(r"\\clip\(([^)]*)\)", event_with(compact, "Key +2")).group(1)
        nums = [float(n) for n in re.findall(r"[-\d.]+", clip)]
        assert (min(nums[1::2]), max(nums[1::2])) == (approx(y), approx(y + h))
        assert (min(nums[0::2]), max(nums[0::2])) == (approx(x), approx(x + w))

    def test_the_strip_stays_on_the_cards_bottom_edge_as_it_grows(self):
        compact = self.compact(0.5)
        x, y, w, h = backing(compact)
        track = next(
            e for e in compact.draw(1.0) if is_shape(e) and "\\c&HFFFFFF&" in e and box(e)[3] == 6
        )
        assert pos(track)[1] == approx(y + h - 6)

    def test_whatever_sits_under_the_card_moves_down_with_it(self):
        for progress in (0.0, 0.375, 1.0):
            keys = layers_by_key(with_row(progress, "key"))
            _, y, _, h = backing(keys["compact"])
            assert backing(keys["smallnext:a.mp4:Jae"])[1] == approx(y + h + 8)

    def test_the_up_next_card_moves_down_with_it_too(self):
        keys = layers_by_key(with_row(1.0, "key", play_s=340.0))
        _, y, _, h = backing(keys["compact"])
        assert backing(keys["upnext:a.mp4:Jae:under-compact"])[1] == approx(y + h + 8)

    def test_a_song_with_one_track_has_the_key_alone(self):
        song = now_song(dual_stem=False)
        compact = layers_by_key(with_row(1.0, "key", song=song))["compact"]
        assert texts(compact)[-1] == "Key +2" and "Original Vocals 40%" not in texts(compact)

    def test_the_width_does_not_change_with_the_row(self):
        assert backing(self.compact(1.0))[:3] == backing(layers_by_key(at(102))["compact"])[:3]

    def test_the_row_scales_with_the_card(self):
        base = backing(layers_by_key(at(102, overlay_scale=2.0))["compact"])[3]
        grown = backing(self.compact(1.0, overlay_scale=2.0))[3]
        assert grown == approx(base + 2 * ROW_FULL)

    def test_the_full_card_updates_its_own_row_in_place_with_no_highlight(self):
        song = now_song(semitones=5, vocal_volume=0.7, position=3.0)
        plain = state(play_s=3, song=song)
        marked = with_row(1.0, "key", play_s=3.0, song=song)
        full = layers_by_key(marked)["full"]
        assert full.draw(1.0) == layers_by_key(plain)["full"].draw(1.0)
        assert "Key +5" in texts(full) and "Original Vocals 70%" in texts(full)
        assert "\\c&HFFFFFF&" in event_with(full, "Key +5")
        assert not any("\\clip" in e for e in full.draw(1.0))

    def test_the_row_is_still_up_when_the_full_card_gives_way_to_the_compact_one(self):
        # A change made while the full card was up counts for the compact card's 4 s too.
        marked = with_row(1.0, "key")
        assert "Key +2" in texts(layers_by_key(marked)["compact"])


class TestFramesKeepComing:
    def test_the_row_being_up_at_any_progress_keeps_the_fast_cadence(self):
        for progress in (0.0, 0.5, 1.0):
            assert row_moving(with_row(progress, "key"))
            assert compute_layers(with_row(progress, "key")).animating is True

    def test_no_row_means_no_motion(self):
        assert not row_moving(at(102))
        assert compute_layers(at(102)).animating is False

    def test_a_row_with_no_compact_card_to_grow_is_still(self):
        """The full card has its own settings row, and hidden cards have none."""
        assert not row_moving(with_row(1.0, "key", play_s=3))
        assert not row_moving(with_row(1.0, "key", paused=True))
        assert not row_moving(with_row(1.0, "key", hide_now_playing=True))

    def test_the_countdown_still_animates_the_screen_between_songs(self):
        idle = state(
            mode=ScreenMode.IDLE,
            song=None,
            queue=QueueView(up_next=NEXT),
            timeline=TimelineSnapshot(countdown_key=NEXT.key, countdown_left=5.0, countdown_s=8.0),
        )
        assert compute_layers(idle).animating is True
