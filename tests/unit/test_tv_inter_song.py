"""The screen between songs: which layers show, what they say, and how long names are cut."""

import re

import pytest

from pikaraoke.lib.tv import draw
from pikaraoke.lib.tv.inter_song import counting
from pikaraoke.lib.tv.layer import CANVAS_H, CANVAS_W
from pikaraoke.lib.tv.queue_view import (
    ALL_PAUSED,
    GETTING_READY,
    NextSong,
    QueueRow,
    QueueView,
    Reveal,
)
from pikaraoke.lib.tv.reels import HOLD_S, REVEAL_COUNTDOWN_S, REVEAL_S
from pikaraoke.lib.tv.screens import compute_layers
from pikaraoke.lib.tv.state import OverlayState, ScreenMode
from pikaraoke.lib.tv.text_fit import ELLIPSIS, text_width
from pikaraoke.lib.tv.timeline import TimelineSnapshot, mmss

REGULAR, BOLD, BLACK = 400, 700, 900
URL = "http://pikaraoke.local:5555"


def next_song(singer="Mina", song="Bohemian Rhapsody", artist="Queen", key="q1") -> NextSong:
    return NextSong(key, singer, song, artist)


def row(number, singer="Jae", song="Dancing Queen", artist="ABBA", word="") -> QueueRow:
    return QueueRow(number, singer, song, artist, word)


def state(queue: QueueView = QueueView(), **overrides) -> OverlayState:
    defaults = dict(
        mode=ScreenMode.IDLE,
        screen_h=1080,
        hide_url=False,
        hide_now_playing=False,
        hide_clock=False,
        server_url=URL,
        song_countdown=8,
        clock_text="9:42 PM",
        queue=queue,
    )
    defaults.update(overrides)
    return OverlayState(**defaults)


def screen_layers(queue: QueueView, **overrides):
    """The inter-song layers by key, without the corners."""
    layers = compute_layers(state(queue, **overrides)).layers
    return {layer.key: layer for layer in layers if layer.key.startswith("inter:")}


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


def font_px(event: str) -> float:
    return round(float(re.search(r"\\fs([\d.]+)", event).group(1)) / 1.2, 2)


def colour(rgb: str) -> str:
    """The ``\\c`` tag an event painted in ``rgb`` carries."""
    return f"\\c{draw.ass_color(rgb)}"


def alpha(event: str) -> str:
    return re.search(r"\\1a(&H[0-9A-F]+&)", event).group(1)


def shape_extent(event: str) -> tuple[float, float, float, float]:
    """(x, y, width, height) of a shape's drawing, placed at its \\pos."""
    x, y = pos(event)
    nums = [float(n) for n in re.findall(r"[-\d.]+", event.split("\\p1}")[1])]
    xs, ys = nums[0::2], nums[1::2]
    return x + min(xs), y + min(ys), max(xs) - min(xs), max(ys) - min(ys)


def full_queue(**kw) -> QueueView:
    rows = (
        row(2, "Jae", "Dancing Queen", "ABBA"),
        row(3, "Ken", "Valerie", "Amy Winehouse", "processing"),
        row(4, "Priya", "Mr. Brightside", "The Killers", "paused"),
    )
    return QueueView(up_next=next_song(), rows=rows, **kw)


class TestWhichLayersShow:
    def test_up_next_with_a_queue_behind_it_has_the_column_the_panel_and_the_footer(self):
        assert set(screen_layers(full_queue())) == {
            "inter:upnext:q1",
            "inter:panel",
            "inter:footer",
        }

    def test_a_song_alone_in_the_queue_has_no_panel(self):
        keys = set(screen_layers(QueueView(up_next=next_song())))
        assert keys == {"inter:upnext:q1", "inter:footer"}

    def test_songs_queued_but_none_ready_show_the_message_and_the_panel(self):
        view = QueueView(rows=(row(1, word="downloading"),), waiting=GETTING_READY)

        assert set(screen_layers(view)) == {
            f"inter:wait:{GETTING_READY}",
            "inter:panel",
            "inter:footer",
        }

    def test_an_empty_queue_shows_only_the_empty_screen(self):
        assert set(screen_layers(QueueView())) == {"inter:empty"}

    def test_a_different_next_song_is_a_different_layer_so_it_crossfades(self):
        first = set(screen_layers(QueueView(up_next=next_song(key="a"))))
        second = set(screen_layers(QueueView(up_next=next_song(key="b"))))
        assert first != second

    @pytest.mark.parametrize("mode", [ScreenMode.PLAYING, ScreenMode.PAUSED])
    def test_nothing_between_songs_while_a_song_plays(self, mode):
        assert screen_layers(full_queue(), mode=mode) == {}

    def test_the_overlay_settings_leave_it_alone_but_the_corners_follow_them(self):
        """Except that the footer logo gives way to the address pill it would sit under."""
        base = screen_layers(full_queue())
        moved = screen_layers(full_queue(), overlay_scale=2.0, hide_now_playing=True)
        del base["inter:footer"]
        assert [e for layer in moved.values() for e in layer.draw(1.0)] == [
            e for layer in base.values() for e in layer.draw(1.0)
        ]


class TestUpNext:
    def layer(self, queue=None, **overrides):
        return screen_layers(queue or QueueView(up_next=next_song()), **overrides)[
            "inter:upnext:q1"
        ]

    def test_it_reads_up_next_the_singer_the_song_and_the_artist(self):
        assert texts(self.layer())[:4] == ["UP NEXT", "Mina", "Bohemian Rhapsody", "Queen"]

    def test_the_sizes_and_weights_follow_the_board(self):
        layer = self.layer()
        label, singer = event_with(layer, "UP NEXT"), event_with(layer, "Mina")
        song, artist = event_with(layer, "Bohemian Rhapsody"), event_with(layer, "Queen")
        assert (font_px(label), font_px(singer), font_px(song), font_px(artist)) == (
            36,
            150,
            76,
            52,
        )
        assert "\\fnLato\\b1" in label and colour(draw.MUTED) in label  # Bold grey
        assert "\\fnLato Black\\b0" in singer and colour(draw.GREEN) in singer  # Black green
        assert colour(draw.AMBER) in song and "\\fnLato\\b1" in song  # Bold amber
        assert "\\fnLato\\b0" in artist and colour(draw.SOFT) in artist  # Regular soft

    def test_no_artist_line_when_the_title_has_none(self):
        layer = self.layer(QueueView(up_next=next_song(artist="")))
        assert "Queen" not in texts(layer) and texts(layer)[2] == "Bohemian Rhapsody"

    def test_the_column_is_centred_in_its_box(self):
        events = self.layer().draw(1.0)
        label_y = pos(event_with(self.layer(), "UP NEXT"))[1]
        last = [e for e in events if not is_shape(e)][-1]
        bottom = pos(last)[1] + 40 * 1.2
        assert (label_y - 260) == pytest.approx(930 - bottom, abs=1)

    def test_a_singer_name_too_wide_for_the_box_is_cut_with_an_ellipsis(self):
        layer = self.layer(QueueView(up_next=next_song(singer="Mina and the Thursday Night Crew")))
        singer = texts(layer)[1]
        assert singer.endswith(ELLIPSIS)
        assert text_width(singer, 150, BLACK) <= 1204 - (88 + 104 + 28)

    def test_a_long_title_wraps_to_two_lines_and_the_second_is_cut(self):
        song = "Bohemian Rhapsody (Live at Wembley Stadium, Remastered 2011) Extended Mix"
        layer = self.layer(QueueView(up_next=next_song(song=song)))
        lines = [t for t in texts(layer) if t not in ("UP NEXT", "Mina", "Queen")]
        title = [t for t in lines if not t.startswith("Starts in")]
        assert len(title) == 2
        assert title[0].startswith("Bohemian") and title[1].endswith(ELLIPSIS)
        assert all(text_width(t, 76, BOLD) <= 1116 for t in title)

    def test_the_long_title_does_not_move_the_label_off_the_top_of_the_box(self):
        song = "Bohemian Rhapsody (Live at Wembley Stadium, Remastered 2011) Extended Mix"
        layer = self.layer(QueueView(up_next=next_song(song=song)))
        assert pos(event_with(layer, "UP NEXT"))[1] >= 260


class TestRevealedPick:
    def test_the_column_shows_the_real_lines_and_none_is_masked(self):
        hidden = NextSong(
            "q1", "?????", "????? ????? ????", "", Reveal("Mina", "Radio Ga Ga", "Queen")
        )
        layer = screen_layers(QueueView(up_next=hidden))["inter:upnext:q1"]

        assert texts(layer)[:4] == ["UP NEXT", "Mina", "Radio Ga Ga", "Queen"]
        assert not any("?" in text for text in texts(layer))


class TestReels:
    """The reveal: each hidden line spins clipped to its spot, and stops in turn."""

    ARTISTS = tuple(f"Artist {n}" for n in range(12))
    SONGS = tuple(f"Song {n}" for n in range(12))
    SINGERS = tuple(f"Guest {n}" for n in range(3))
    COUNTDOWN = REVEAL_COUNTDOWN_S

    def hidden(self, singers=SINGERS):
        reveal = Reveal("Mina", "Radio Ga Ga", "Queen", self.ARTISTS, self.SONGS, singers)
        return NextSong("q1", "?????", "????? ?? ??", "", reveal)

    def layer(self, elapsed, nxt=None):
        timeline = TimelineSnapshot("q1", self.COUNTDOWN - elapsed, self.COUNTDOWN)
        queue = QueueView(up_next=nxt or self.hidden())
        return screen_layers(queue, timeline=timeline)["inter:upnext:q1"]

    @staticmethod
    def clipped(layer, text_start):
        return [
            "\\clip(" in e
            for e in layer.draw(1.0)
            if not is_shape(e) and text_of(e).startswith(text_start)
        ]

    def test_at_the_start_no_real_hidden_line_is_drawn_and_the_reels_are_clipped(self):
        layer = self.layer(0.0)

        assert not {"Mina", "Radio Ga Ga", "Queen"} & set(texts(layer))
        assert all(self.clipped(layer, "Guest") + self.clipped(layer, "Song"))
        assert all(self.clipped(layer, "Artist"))

    def test_the_artist_stops_first_then_the_title_and_the_singer_last(self):
        # Three reels stop at a third, two thirds and the end of the reveal
        after_artist = self.layer(REVEAL_S * 0.5)
        assert "Queen" in texts(after_artist)
        assert self.clipped(after_artist, "Queen") == [False]
        assert "Radio Ga Ga" not in texts(after_artist) and "Mina" not in texts(after_artist)

        after_title = self.layer(REVEAL_S * 0.8)
        assert {"Queen", "Radio Ga Ga"} <= set(texts(after_title))
        assert "Mina" not in texts(after_title)

        # The singer is still on its reel (clipped) until the end of the reveal
        assert all(self.clipped(self.layer(REVEAL_S - 0.1), "Guest"))
        assert self.clipped(self.layer(REVEAL_S), "Mina") == [False]

    def test_once_the_reveal_is_over_the_events_are_the_plain_screens(self):
        plain = NextSong("q1", "Mina", "Radio Ga Ga", "Queen")
        timeline = TimelineSnapshot("q1", HOLD_S, self.COUNTDOWN)
        plain_layer = screen_layers(QueueView(up_next=plain), timeline=timeline)["inter:upnext:q1"]

        assert self.layer(REVEAL_S).draw(1.0) == plain_layer.draw(1.0)

    def test_with_the_singer_shown_it_is_real_from_the_start_and_two_reels_spin(self):
        layer = self.layer(0.0, self.hidden(singers=()))

        assert "Mina" in texts(layer)
        assert self.clipped(layer, "Mina") == [False]
        assert all(self.clipped(layer, "Artist")) and all(self.clipped(layer, "Song"))
        # Two reels stop halfway and at the end of the reveal
        assert "Queen" in texts(self.layer(REVEAL_S * 0.52, self.hidden(singers=())))

    def test_before_the_countdown_is_keyed_it_shows_the_countdown_and_the_reveal(self):
        queue = QueueView(up_next=self.hidden())

        layer = screen_layers(queue, song_countdown=8)["inter:upnext:q1"]

        assert f"Starts in {mmss(int(REVEAL_COUNTDOWN_S))}" in texts(layer)

    def test_the_frames_keep_coming_through_the_reveal(self):
        for elapsed in (0.0, REVEAL_S / 2, REVEAL_S - 0.1):
            timeline = TimelineSnapshot("q1", self.COUNTDOWN - elapsed, self.COUNTDOWN)
            frame = compute_layers(state(QueueView(up_next=self.hidden()), timeline=timeline))

            assert frame.animating is True

    def test_only_a_reveal_still_counting_has_spinning_reels(self):
        def spinning(elapsed, up_next=None, mode=ScreenMode.IDLE):
            timeline = TimelineSnapshot("q1", self.COUNTDOWN - elapsed, self.COUNTDOWN)
            queue = QueueView(up_next=up_next or self.hidden())
            return compute_layers(state(queue, timeline=timeline, mode=mode)).spinning

        assert spinning(0.0) and spinning(REVEAL_S - 0.1)
        assert not spinning(REVEAL_S)  # the hold on the real lines
        assert not spinning(1.0, up_next=next_song())
        assert not spinning(1.0, mode=ScreenMode.PLAYING)
        assert not compute_layers(state(QueueView(up_next=self.hidden()))).spinning


class TestCountdown:
    def layer(self, timeline, song_countdown=8, queue=None):
        queue = queue or QueueView(up_next=next_song())
        return screen_layers(queue, timeline=timeline, song_countdown=song_countdown)[
            "inter:upnext:q1"
        ]

    def fill(self, layer):
        """The blue bar's width, and the track's."""
        return [e for e in layer.draw(1.0) if colour(draw.BLUE) in e or colour(draw.TRACK) in e]

    def test_it_counts_the_seconds_left_up_rounded_as_minutes_and_seconds(self):
        layer = self.layer(TimelineSnapshot("q1", 3.2, 8))
        assert "Starts in 0:04" in texts(layer)
        assert "Starts in 1:05" in texts(self.layer(TimelineSnapshot("q1", 64.5, 99)))

    def test_the_bar_fills_by_the_share_of_time_gone(self):
        layer = self.layer(TimelineSnapshot("q1", 2.0, 8))
        track, fill = self.fill(layer)
        assert shape_extent(fill)[2] == pytest.approx(0.75 * shape_extent(track)[2], rel=0.01)

    def test_the_track_ends_where_the_text_begins_with_a_gap(self):
        layer = self.layer(TimelineSnapshot("q1", 8.0, 8))
        text_x = pos(event_with(layer, "Starts in 0:08"))[0]
        x, _, w, h = shape_extent(self.fill(layer)[0])
        assert (x, h) == (88, 14)
        assert x + w + 28 == pytest.approx(text_x, abs=0.01)
        assert text_x + text_width("Starts in 0:08", 40, BOLD) == pytest.approx(1204, abs=0.01)

    def test_a_countdown_that_has_not_started_shows_the_saved_length_and_an_empty_bar(self):
        layer = self.layer(TimelineSnapshot(), song_countdown=5)
        assert "Starts in 0:05" in texts(layer)
        assert len(self.fill(layer)) == 1  # the track only

    def test_a_countdown_for_another_song_does_not_count(self):
        layer = self.layer(TimelineSnapshot("someone-else", 1.0, 8), song_countdown=8)
        assert "Starts in 0:08" in texts(layer) and len(self.fill(layer)) == 1

    def test_a_countdown_of_zero_shows_a_full_bar(self):
        layer = self.layer(TimelineSnapshot("q1", 0.0, 0))
        track, fill = self.fill(layer)
        assert shape_extent(fill)[2] == pytest.approx(shape_extent(track)[2])

    def test_the_text_does_not_move_as_the_digits_change(self):
        starts = {
            pos(event_with(self.layer(TimelineSnapshot("q1", left, 8)), f"Starts in 0:0{left}"))[0]
            for left in range(1, 9)
        }
        assert len(starts) == 1

    def test_the_frame_animates_only_while_the_countdown_runs_for_the_next_song(self):
        def animating(timeline, queue=None):
            return compute_layers(
                state(queue or QueueView(up_next=next_song()), timeline=timeline)
            ).animating

        assert animating(TimelineSnapshot("q1", 3.0, 8)) is True
        assert animating(TimelineSnapshot("q1", 0.0, 8)) is False
        assert animating(TimelineSnapshot("other", 3.0, 8)) is False
        assert animating(TimelineSnapshot()) is False
        assert animating(TimelineSnapshot("q1", 3.0, 8), queue=QueueView()) is False

    def test_a_countdown_never_animates_a_screen_that_is_not_between_songs(self):
        snapshot = TimelineSnapshot("q1", 3.0, 8)
        frame = compute_layers(
            state(QueueView(up_next=next_song()), timeline=snapshot, mode=ScreenMode.PLAYING)
        )
        assert frame.animating is False

    def test_counting_needs_a_next_song_whose_countdown_has_time_left(self):
        assert counting(
            state(QueueView(up_next=next_song()), timeline=TimelineSnapshot("q1", 1, 8))
        )
        assert not counting(state(QueueView(), timeline=TimelineSnapshot("q1", 1, 8)))


class TestWaiting:
    @pytest.mark.parametrize("message", [GETTING_READY, ALL_PAUSED])
    def test_the_message_is_bold_white_76_and_starts_at_the_left_of_the_box(self, message):
        view = QueueView(rows=(row(1, word="paused"),), waiting=message)
        layer = screen_layers(view)[f"inter:wait:{message}"]
        first = layer.draw(1.0)[0]
        assert text_of(first).startswith(message.split()[0])
        assert font_px(first) == 76 and "\\fnLato\\b1" in first and colour(draw.WHITE) in first
        assert pos(first)[0] == 88

    def test_the_longer_message_wraps_to_a_second_line_inside_the_box(self):
        view = QueueView(rows=(row(1, word="paused"),), waiting=ALL_PAUSED)
        layer = screen_layers(view)[f"inter:wait:{ALL_PAUSED}"]
        lines = texts(layer)
        assert len(lines) == 2 and " ".join(lines) == ALL_PAUSED
        assert all(text_width(line, 76, BOLD) <= 1116 for line in lines)

    def test_the_shorter_message_stays_on_one_line(self):
        view = QueueView(rows=(row(1, word="downloading"),), waiting=GETTING_READY)
        assert texts(screen_layers(view)[f"inter:wait:{GETTING_READY}"]) == [GETTING_READY]


class TestPanel:
    def panel(self, queue=None, **overrides):
        return screen_layers(queue or full_queue(), **overrides)["inter:panel"]

    def test_the_heading_says_after_that_when_a_song_is_next_and_in_the_queue_when_none_is(self):
        assert texts(self.panel())[0] == "AFTER THAT"
        view = QueueView(rows=(row(1, word="paused"),), waiting=ALL_PAUSED)
        assert texts(self.panel(view))[0] == "IN THE QUEUE"

    def test_it_is_a_620_wide_box_at_the_top_right_margin_down_to_y_930(self):
        x, y, w, h = shape_extent(self.panel().draw(1.0)[0])
        assert (x + w, y, w, y + h) == (CANVAS_W - 16, 16, 620, 930)

    def test_the_margin_moves_it(self):
        x, y, w, h = shape_extent(self.panel(overlay_margin=40).draw(1.0)[0])
        assert (x + w, y, y + h) == (CANVAS_W - 40, 40, 930)

    def test_the_text_column_starts_after_the_slot_and_a_22_px_gap(self):
        layer = self.panel()
        left = CANVAS_W - 16 - 620 + 32  # the panel's padding box
        assert pos(event_with(layer, "Jae"))[0] == left + 80 + 22
        assert pos(event_with(layer, "Dancing Queen · ABBA"))[0] == left + 80 + 22

    def test_each_row_has_its_number_singer_and_song_with_artist(self):
        out = texts(self.panel())
        assert out[1:4] == ["2", "Jae", "Dancing Queen · ABBA"]

    def test_a_song_with_no_artist_shows_just_the_song(self):
        view = QueueView(up_next=next_song(), rows=(row(2, song="Valerie", artist=""),))
        assert "Valerie" in texts(self.panel(view))

    def test_a_song_too_long_for_the_row_is_cut_and_the_artist_goes(self):
        """As on the up-next card and the Next line: the artist yields before the song."""
        long_song = "Supercalifragilisticexpialidocious Extended Twelve Inch Club Remix"
        view = QueueView(up_next=next_song(), rows=(row(2, song=long_song, artist="ABBA"),))
        line = next(t for t in texts(self.panel(view)) if t.startswith("Supercali"))
        assert line.endswith(ELLIPSIS) and "·" not in line

    def test_rows_are_a_fixed_step_apart(self):
        layer = self.panel()
        singers = [pos(event_with(layer, name))[1] for name in ("Jae", "Ken", "Priya")]
        assert singers[1] - singers[0] == pytest.approx(singers[2] - singers[1])
        assert singers[1] - singers[0] == pytest.approx(44 * 1.1 + 6 + 30 * 1.2 + 26)

    def test_a_ready_row_has_a_filled_slot_a_white_number_and_no_word(self):
        layer = self.panel(QueueView(up_next=next_song(), rows=(row(2),)))
        slot = layer.draw(1.0)[2]  # panel, heading, then the first slot
        assert colour(draw.TRACK) in slot and shape_extent(slot)[2:] == (80, 80)
        number = event_with(layer, "2")
        assert "\\fnLato Black" in number and colour(draw.WHITE) in number and font_px(number) == 38

    @pytest.mark.parametrize("word", ["downloading", "processing", "lyrics", "paused"])
    def test_a_row_that_is_not_ready_has_a_dashed_slot_a_grey_number_and_its_word(self, word):
        layer = self.panel(QueueView(up_next=next_song(), rows=(row(2, word=word),)))
        slot = layer.draw(1.0)[2]
        assert colour(draw.DASH) in slot and shape_extent(slot)[2:] == (80, 80)
        assert slot.count("m ") > 4  # corners and dashes, not one box
        number, small = event_with(layer, "2"), event_with(layer, word)
        assert colour(draw.MUTED) in number and colour(draw.MUTED) in small
        assert font_px(small) == 14
        # The word sits 4 px under the number's 38 px line; both lines are 1.0 high, which
        # libass centres 0.1 x px higher than its 1.2 line.
        assert pos(small)[1] - pos(number)[1] == pytest.approx(38 + 4 + 0.1 * (38 - 14))

    def test_a_row_that_is_not_ready_dims_its_text_and_not_its_slot(self):
        layer = self.panel(
            QueueView(up_next=next_song(), rows=(row(2), row(3, "Ken", word="processing")))
        )
        assert alpha(event_with(layer, "Jae")) == "&H00&"  # a ready row: full strength
        assert alpha(event_with(layer, "Ken")) == "&H99&"  # 40%
        assert alpha(event_with(layer, "Dancing Queen · ABBA")) == "&H00&"
        slot = [e for e in layer.draw(1.0) if is_shape(e) and shape_extent(e)[2:] == (80, 80)][1]
        assert alpha(slot) == "&H00&"

    def test_long_names_are_cut_to_the_text_column(self):
        view = QueueView(
            up_next=next_song(),
            rows=(
                row(
                    2,
                    "Priyanka from accounts payable",
                    "Don't Stop Believin' (2022 Remaster)",
                    "Journey",
                ),
            ),
        )
        singer, song = texts(self.panel(view))[2:4]
        assert singer.endswith(ELLIPSIS) and song.endswith(ELLIPSIS)
        assert text_width(singer, 44, BLACK) <= 454 and text_width(song, 30, REGULAR) <= 454

    @staticmethod
    def queue_of(count: int) -> QueueView:
        return QueueView(up_next=next_song(), rows=tuple(row(n + 2) for n in range(count)))

    def numbered(self, view: QueueView, **overrides) -> list[str]:
        return [t for t in texts(self.panel(view, **overrides)) if t.isdigit()]

    def test_seven_songs_fill_the_panel_with_no_more_line(self):
        view = self.queue_of(7)
        assert self.numbered(view) == [str(n) for n in range(2, 9)]
        assert not any("more in the queue" in t for t in texts(self.panel(view)))

    def test_a_longer_queue_shows_six_rows_and_counts_the_rest_at_the_bottom(self):
        layer = self.panel(self.queue_of(10))
        assert self.numbered(self.queue_of(10)) == [str(n) for n in range(2, 8)]
        assert texts(layer)[-1] == "+ 4 more in the queue"
        assert pos(event_with(layer, "+ 4 more in the queue"))[1] == pytest.approx(930 - 32 - 33.6)

    def test_a_bigger_margin_shortens_the_panel_and_the_rows_with_it(self):
        view = self.queue_of(7)
        shown = self.numbered(view, overlay_margin=100)
        assert len(shown) == 5
        assert texts(self.panel(view, overlay_margin=100))[-1] == "+ 2 more in the queue"

    def test_no_more_line_when_nothing_is_left_out(self):
        assert not any("more in the queue" in t for t in texts(self.panel()))


class TestFooter:
    def test_the_wordmark_is_amber_gpu_then_white_karaoke_centred_on_the_screen(self):
        layer = screen_layers(full_queue())["inter:footer"]
        gpu, karaoke = event_with(layer, "gpu"), event_with(layer, "karaoke")
        assert colour(draw.AMBER) in gpu and colour(draw.WHITE) in karaoke
        assert "\\fsp-1" in gpu and font_px(gpu) == 38
        left = min(pos(e)[0] for e in layer.draw(1.0) if is_shape(e))  # the logo box's edge
        right = pos(karaoke)[0] + text_width("karaoke", 38, BLACK, -1)
        assert (left + right) / 2 == pytest.approx(CANVAS_W / 2, abs=0.5)

    def test_it_sits_20_px_above_the_bottom_edge(self):
        layer = screen_layers(full_queue())["inter:footer"]
        logo_tops = [pos(e)[1] for e in layer.draw(1.0) if is_shape(e)]
        assert logo_tops == [CANVAS_H - 20 - 52] * 2  # the 52 px box ends 20 px up

    @pytest.mark.parametrize("scale", [0.5, 1.0, 1.2])
    def test_it_shows_beside_the_address_pill_up_to_the_usual_scales(self, scale):
        assert "inter:footer" in screen_layers(full_queue(), overlay_scale=scale)

    def test_it_hides_when_the_address_pill_would_cover_it(self):
        assert "inter:footer" not in screen_layers(full_queue(), overlay_scale=2.0)

    def test_with_the_address_hidden_it_shows_at_any_scale(self):
        assert "inter:footer" in screen_layers(full_queue(), overlay_scale=2.0, hide_url=True)

    def test_it_is_four_bars_not_five(self):
        layer = screen_layers(full_queue())["inter:footer"]
        shapes = [e for e in layer.draw(1.0) if is_shape(e)]
        assert [e.count("m ") for e in shapes] == [4, 4]


class TestEmptyScreen:
    def layer(self, **overrides):
        return screen_layers(QueueView(), **overrides)["inter:empty"]

    def test_it_says_to_scan_the_code(self):
        assert texts(self.layer())[-1] == "The queue is empty. Scan the code to add a song."

    def test_it_says_to_use_the_phone_when_the_url_is_hidden(self):
        assert (
            texts(self.layer(hide_url=True))[-1]
            == "The queue is empty. Add a song from your phone."
        )

    @pytest.mark.parametrize("wifi_turn", [True, False])
    def test_it_says_to_join_the_wifi_first_while_the_codes_take_turns(self, wifi_turn):
        layer = self.layer(wifi_qr="WIFI:T:nopass;S:Home;;", wifi_turn=wifi_turn)
        assert texts(layer)[-1] == "Join the Wi-Fi, then scan the code to add a song."

    def test_the_big_logo_has_five_bars_the_wordmark_is_120_and_all_of_it_is_centred(self):
        layer = self.layer()
        shapes = [e for e in layer.draw(1.0) if is_shape(e)]
        assert [e.count("m ") for e in shapes] == [5, 5]
        gpu, karaoke = event_with(layer, "gpu"), event_with(layer, "karaoke")
        assert font_px(gpu) == font_px(karaoke) == 120
        word_w = text_width("gpukaraoke", 120, BLACK, -3)
        assert pos(gpu)[0] == pytest.approx((CANVAS_W - word_w) / 2, abs=0.01)
        message = texts(layer)[-1]
        assert pos(event_with(layer, message))[0] == pytest.approx(
            (CANVAS_W - text_width(message, 48, REGULAR)) / 2, abs=0.01
        )

    def test_the_column_is_centred_between_y_200_and_930(self):
        layer = self.layer()
        top = min(pos(e)[1] for e in layer.draw(1.0) if is_shape(e))  # the logo box's top
        message_y = pos(event_with(layer, texts(layer)[-1]))[1]
        bottom = message_y + 48 * 1.2
        assert (top - 200) == pytest.approx(930 - bottom, abs=0.5)


def test_every_event_takes_the_opacity_it_is_given():
    for layer in screen_layers(full_queue(), timeline=TimelineSnapshot("q1", 3.0, 8)).values():
        for event in layer.draw(0.5):
            if "\\1a" in event:
                assert alpha(event) in ("&H80&", "&HCC&"), event  # 50%, or 40% of it
