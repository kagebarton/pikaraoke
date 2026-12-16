"""Tests for the LRCLIB fetch/select/persist helpers (lib/lrclib.py)."""

import sys
import types
from unittest.mock import MagicMock, patch

import pytest
import requests

from pikaraoke.lib import chinese_text, lrclib
from pikaraoke.lib.lrclib import (
    ensure_lrc,
    map_lines_to_cues,
    normalize_line,
    parse_lrc_lines,
)
from pikaraoke.lib.lrclib_fill import plan_fills

_SYNCED_AB = "[00:01.00]hello world\n[00:05.00]goodbye world\n"


class TestCleanKey:
    def test_strips_parenthetical_and_feature_qualifiers(self):
        track, artist = lrclib.clean_key(
            "Best Part of Me (Live At Abbey Road)", "Ed Sheeran (Ft. Yebba)"
        )
        assert (track, artist) == ("Best Part of Me", "Ed Sheeran")

    def test_strips_trailing_feat(self):
        assert lrclib.clean_key("Song feat. Other", "Artist") == ("Song", "Artist")

    def test_leaves_clean_keys_untouched(self):
        assert lrclib.clean_key("Incomplete", "Backstreet Boys") == (
            "Incomplete",
            "Backstreet Boys",
        )

    def test_falls_back_when_cleaning_empties_a_field(self):
        # A title that is *only* a qualifier must not become empty.
        assert lrclib.clean_key("(Live)", "Artist") == ("(Live)", "Artist")


class TestQueryText:
    def test_joins_the_cleaned_title_and_artist(self):
        assert lrclib.query_text("Song (Live)", "Artist feat. Other") == "Song Artist"

    def test_a_missing_artist_leaves_just_the_title(self):
        assert lrclib.query_text("Song", "") == "Song"


class TestSearch:
    @patch("pikaraoke.lib.lrclib.time.sleep")
    @patch("pikaraoke.lib.lrclib.requests.get")
    def test_parses_response_and_sends_cleaned_keys(self, mock_get, _sleep):
        resp = MagicMock()
        resp.json.return_value = [{"id": 1, "syncedLyrics": _SYNCED_AB}]
        mock_get.return_value = resp

        out = lrclib.search("Song (Remastered)", "Artist")

        assert out == [{"id": 1, "syncedLyrics": _SYNCED_AB}]
        assert mock_get.call_args.kwargs["params"] == {
            "track_name": "Song",
            "artist_name": "Artist",
        }

    @patch("pikaraoke.lib.lrclib.time.sleep")
    @patch("pikaraoke.lib.lrclib.requests.get")
    def test_a_query_search_sends_the_words_as_typed(self, mock_get, _sleep):
        resp = MagicMock()
        resp.json.return_value = [{"id": 1, "syncedLyrics": _SYNCED_AB}]
        mock_get.return_value = resp

        out = lrclib.search_query("Song (Live) Artist")

        assert out == [{"id": 1, "syncedLyrics": _SYNCED_AB}]
        assert mock_get.call_args.kwargs["params"] == {"q": "Song (Live) Artist"}

    @patch("pikaraoke.lib.lrclib.requests.get", side_effect=requests.RequestException("boom"))
    def test_network_error_is_empty_for_the_pipeline_and_raised_for_an_admins_search(self, _get):
        assert lrclib.search("T", "A") == []
        with pytest.raises(lrclib.LrclibUnavailable):
            lrclib.search_query("T A")

    @patch("pikaraoke.lib.lrclib.time.sleep")
    @patch("pikaraoke.lib.lrclib.requests.get")
    def test_non_list_response_returns_empty(self, mock_get, _sleep):
        resp = MagicMock()
        resp.json.return_value = {"message": "not found"}
        mock_get.return_value = resp
        assert lrclib.search("T", "A") == []


class TestGetRecord:
    @patch("pikaraoke.lib.lrclib.time.sleep")
    @patch("pikaraoke.lib.lrclib.requests.get")
    def test_returns_the_record_json(self, mock_get, _sleep):
        record = {"id": 5, "trackName": "T", "syncedLyrics": _SYNCED_AB}
        resp = MagicMock()
        resp.json.return_value = record
        mock_get.return_value = resp

        assert lrclib.get_record(5) == record
        assert mock_get.call_args.args[0] == "https://lrclib.net/api/get/5"
        assert mock_get.call_args.kwargs["headers"] == {"User-Agent": lrclib.USER_AGENT}

    @patch("pikaraoke.lib.lrclib.requests.get")
    def test_http_error_returns_none(self, mock_get):
        resp = MagicMock()
        resp.raise_for_status.side_effect = requests.HTTPError("503")
        mock_get.return_value = resp

        assert lrclib.get_record(5) is None

    @patch("pikaraoke.lib.lrclib.requests.get")
    def test_bad_json_returns_none(self, mock_get):
        resp = MagicMock()
        resp.json.side_effect = ValueError("not json")
        mock_get.return_value = resp

        assert lrclib.get_record(5) is None

    @patch("pikaraoke.lib.lrclib.requests.get", side_effect=requests.RequestException("boom"))
    def test_network_error_returns_none(self, _get):
        assert lrclib.get_record(5) is None

    @patch("pikaraoke.lib.lrclib.time.sleep")
    @patch("pikaraoke.lib.lrclib.requests.get")
    def test_a_response_that_is_not_an_object_returns_none(self, mock_get, _sleep):
        resp = MagicMock()
        resp.json.return_value = ["not", "a", "record"]
        mock_get.return_value = resp

        assert lrclib.get_record(5) is None


class TestSnapshotRestore:
    def test_a_missing_file_has_no_snapshot_and_restores_to_no_file(self, tmp_path):
        lrc = tmp_path / "lyrics" / "Song.lrc"
        snapshot = lrclib.snapshot_file(lrc)
        assert snapshot is None

        lrclib.write_skip_marker(lrc)  # a run changed it
        lrclib.restore_file(lrc, snapshot)

        assert not lrc.exists()
        lrclib.restore_file(lrc, None)  # nothing to delete is fine

    def test_a_skip_marker_comes_back(self, tmp_path):
        lrc = tmp_path / "lyrics" / "Song.lrc"
        lrclib.write_skip_marker(lrc)
        snapshot = lrclib.snapshot_file(lrc)

        lrc.unlink()  # a new Genius id drops it
        lrclib.restore_file(lrc, snapshot)

        assert lrclib.read_song_lrc(tmp_path / "Song.mp4").state == "skipped"
        assert not lrc.with_name(lrc.name + ".tmp").exists()

    def test_a_record_comes_back_with_its_provenance(self, tmp_path):
        lrc = tmp_path / "lyrics" / "Song.lrc"
        record = {"id": 7, "trackName": "T", "artistName": "A", "syncedLyrics": _SYNCED_AB}
        lrclib.write_lrc(lrc, record)
        snapshot = lrclib.snapshot_file(lrc)
        before = lrclib.read_lrc(lrc)

        lrclib.write_lrc(lrc, {"id": 8, "trackName": "Other", "syncedLyrics": "[00:02.00]new\n"})
        lrclib.restore_file(lrc, snapshot)

        assert lrclib.read_lrc(lrc) == before
        assert lrclib.read_lrc(lrc)[1]["id"] == 7

    def test_a_file_in_another_encoding_comes_back_byte_for_byte(self, tmp_path):
        sheet = tmp_path / "lyrics" / "Song.custom.txt"
        sheet.parent.mkdir()
        original = "Café line\r\nnext\r\n".encode("cp1252")
        sheet.write_bytes(original)
        snapshot = lrclib.snapshot_file(sheet)

        sheet.unlink()
        lrclib.restore_file(sheet, snapshot)

        assert sheet.read_bytes() == original

    def test_a_file_that_cannot_be_read_raises(self, tmp_path):
        lrc = tmp_path / "Song.lrc"
        lrc.mkdir()  # a directory where the file should be

        with pytest.raises(OSError):
            lrclib.snapshot_file(lrc)


class TestSkipMarker:
    def test_a_marker_is_written_whole_and_reads_as_skipped(self, tmp_path):
        song = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        marker = lrclib.lrc_path(song)
        lrclib.write_skip_marker(marker)

        assert lrclib.read_song_lrc(song).state == "skipped"
        assert not marker.with_name(marker.name + ".tmp").exists()

    def test_ensure_lrc_returns_the_marker_without_searching(self, tmp_path):
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        marker = song_path.parent / "lyrics" / f"{song_path.stem}.lrc"
        lrclib.write_skip_marker(marker)

        with patch("pikaraoke.lib.lrclib.search") as mock_search:
            result = ensure_lrc(song_path, "T", "A", ["hello world"], 120.0)

        assert result == marker
        mock_search.assert_not_called()

    def test_ensure_lrc_keeps_a_file_it_cannot_read_without_searching(self, tmp_path):
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        placed = lrclib.lrc_path(song_path)
        placed.parent.mkdir()
        placed.write_bytes("[00:01.00]caf\xe9\n".encode("cp1252"))

        with patch("pikaraoke.lib.lrclib.search") as mock_search:
            result = ensure_lrc(song_path, "T", "A", ["hello world"], 120.0)

        assert result == placed
        assert placed.read_bytes() == "[00:01.00]caf\xe9\n".encode("cp1252")
        mock_search.assert_not_called()

    def test_the_fill_finds_no_cues_in_the_marker(self, tmp_path):
        marker = tmp_path / "Song.lrc"
        lrclib.write_skip_marker(marker)
        synced_text, meta = lrclib.read_lrc(marker)
        line_objects = [{"line_id": 0, "words": [], "start": None, "end": None, "source": "absent"}]

        fills, stats = plan_fills(
            line_objects,
            ["hello world"],
            ["hello world"],
            [],
            synced_text,
            None,
            margin_s=0.3,
            max_edit_ratio=0.75,
        )

        assert meta == {}
        assert fills == []
        assert stats["eligible"] is False
        assert stats["reason"] == "no_mapping"


class TestReadSongLrc:
    def test_each_state_of_the_songs_lrc(self, tmp_path):
        songs = {name: tmp_path / f"{name}---dQw4w9WgXcQ.mp4" for name in ("M", "S", "U", "X")}
        lrclib.write_lrc(
            lrclib.lrc_path(songs["M"]), {"id": 7, "trackName": "T", "syncedLyrics": _SYNCED_AB}
        )
        lrclib.write_skip_marker(lrclib.lrc_path(songs["S"]))
        lrclib.lrc_path(songs["U"]).write_bytes("[00:01.00]caf\xe9\n".encode("cp1252"))

        match = lrclib.read_song_lrc(songs["M"])

        assert (match.state, match.meta["id"]) == ("match", 7)
        assert parse_lrc_lines(match.text)[0] == ["hello world", "goodbye world"]
        assert lrclib.read_song_lrc(songs["S"]) == ("skipped", "", None)
        assert lrclib.read_song_lrc(songs["U"]) == ("unreadable", "", None)
        assert lrclib.read_song_lrc(songs["X"]) == ("missing", "", None)


class TestSelectCandidate:
    _SHEET = ["Hello world", "Goodbye world"]

    def test_picks_higher_mapping_rate(self):
        full = {"id": 1, "duration": 100.0, "syncedLyrics": _SYNCED_AB}
        partial = {"id": 2, "duration": 100.0, "syncedLyrics": "[00:01.00]hello world\n"}
        assert lrclib.select_candidate([partial, full], self._SHEET, None) is full

    def test_duration_breaks_map_rate_ties(self):
        near = {"id": 1, "duration": 198.0, "syncedLyrics": _SYNCED_AB}
        far = {"id": 2, "duration": 120.0, "syncedLyrics": _SYNCED_AB}
        assert lrclib.select_candidate([far, near], self._SHEET, 200.0) is near

    def test_none_when_no_synced_candidates(self):
        assert lrclib.select_candidate([{"id": 1, "plainLyrics": "x"}], self._SHEET, None) is None


class TestWriteReadLrc:
    def test_round_trips_synced_text_and_provenance(self, tmp_path):
        record = {
            "id": 42,
            "trackName": "T",
            "artistName": "A",
            "albumName": "Al",
            "duration": 187.0,
            "syncedLyrics": "[00:01.00]Hello\n[00:05.00]World\n",
        }
        path = tmp_path / "lyrics" / "Song.lrc"
        lrclib.write_lrc(path, record)

        text = path.read_text(encoding="utf-8")
        assert "[ti:T]" in text
        assert "[lrclib_id:42]" in text
        assert "[length:03:07]" in text

        synced, meta = lrclib.read_lrc(path)
        # duration round-trips via the [length] tag (whole-second precision).
        assert meta == {
            "id": 42,
            "trackName": "T",
            "artistName": "A",
            "albumName": "Al",
            "duration": 187.0,
        }
        # The header is invisible to the cue parser.
        texts, starts = parse_lrc_lines(synced)
        assert texts == ["Hello", "World"]
        assert starts == [1.0, 5.0]

    def test_without_id_tags_gives_back_the_records_own_text(self, tmp_path):
        # A bare stamp (a break) looks like an ID tag and must stay.
        synced = "[00:01.00]Hello\n[00:03.00]\n[00:05.00]World\n"
        record = {"id": 42, "trackName": "T", "duration": 187.0, "syncedLyrics": synced}
        path = tmp_path / "Song.lrc"
        lrclib.write_lrc(path, record)

        assert lrclib.without_id_tags(lrclib.read_lrc(path)[0]) == synced

    @pytest.mark.parametrize("brk", ["\n", "\r", "\r\n", " ", "\x85"])
    def test_a_line_break_in_a_name_stays_inside_its_tag(self, tmp_path, brk):
        synced = "[00:01.00]Hello\n"
        record = {"id": 42, "trackName": f"Song{brk}Live", "syncedLyrics": synced}
        path = tmp_path / "Song.lrc"
        lrclib.write_lrc(path, record)

        text, meta = lrclib.read_lrc(path)
        assert meta["trackName"] == "Song Live"
        assert lrclib.without_id_tags(text) == synced

    def test_a_byte_order_mark_does_not_hide_the_first_tag(self, tmp_path):
        path = tmp_path / "Song.lrc"
        path.write_bytes("﻿[ti:Song]\n[lrclib_id:7]\n[00:01.00]Hello\n".encode("utf-8"))

        text, meta = lrclib.read_lrc(path)
        assert (meta["trackName"], meta["id"]) == ("Song", 7)
        assert lrclib.without_id_tags(text) == "[00:01.00]Hello\n"


class TestEnsureLrc:
    _RECORD = {
        "id": 7,
        "trackName": "T",
        "artistName": "A",
        "duration": 120.0,
        "syncedLyrics": _SYNCED_AB,
    }

    def test_reuses_on_disk_file_without_searching(self, tmp_path):
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        lrc_dir = song_path.parent / "lyrics"
        lrc_dir.mkdir()
        existing = lrc_dir / f"{song_path.stem}.lrc"
        existing.write_text("[00:01.00]cached\n", encoding="utf-8")

        with patch("pikaraoke.lib.lrclib.search") as mock_search:
            result = ensure_lrc(song_path, "T", "A", ["hello world"], 120.0)

        assert result == existing
        mock_search.assert_not_called()

    @patch("pikaraoke.lib.lrclib.search")
    def test_fetches_selects_and_persists_on_a_miss(self, mock_search, tmp_path):
        mock_search.return_value = [self._RECORD]
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"

        result = ensure_lrc(song_path, "T", "A", ["hello world", "goodbye world"], 120.0)

        assert result == song_path.parent / "lyrics" / "Song---dQw4w9WgXcQ.lrc"
        assert result.is_file()
        assert "[lrclib_id:7]" in result.read_text(encoding="utf-8")

    @patch("pikaraoke.lib.lrclib.search", return_value=[])
    def test_no_candidate_persists_nothing_and_returns_none(self, _search, tmp_path):
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"

        result = ensure_lrc(song_path, "T", "A", ["hello world"], 120.0)

        assert result is None
        assert not (song_path.parent / "lyrics").exists()


class TestCueSpansForLines:
    def test_maps_lrc_cues_onto_sheet(self):
        spans = lrclib.cue_spans_for_lines(_SYNCED_AB, ["Hello world", "Goodbye world"])
        # Each line ends at the next start; the last holds LRC_LAST_LINE_HOLD_S.
        assert spans == {0: (1.0, 5.0), 1: (5.0, 9.0)}

    def test_returns_none_when_nothing_maps(self):
        assert lrclib.cue_spans_for_lines(_SYNCED_AB, ["totally different lyric"]) is None


class TestNormalizeLine:
    def test_strips_punctuation_and_case(self):
        assert normalize_line("Don't stop, believin'!") == "dont stop believin"
        assert normalize_line("Don’t stop, believin’!") == "dont stop believin"

    def test_acute_accent_apostrophe_deleted_not_split(self):
        # U+00B4 NFKD-decomposes to space + combining mark; apostrophe
        # deletion must run before ASCII folding or "don´t" -> "don t".
        assert normalize_line("don´t") == "dont"

    def test_folds_homoglyphs_and_diacritics(self):
        assert normalize_line("as it did when we wеre young") == "as it did when we were young"
        assert normalize_line("cheese soufflé") == "cheese souffle"

    def test_strips_musical_notes_and_collapses_whitespace(self):
        assert normalize_line("♪  Hello   world ♪") == "hello world"

    def test_strips_html_tags_from_older_cleanup(self):
        assert normalize_line("<i>But I won't cry</i>") == "but i wont cry"


class TestParseLrcLines:
    def test_basic_synced_lines(self):
        texts, starts = parse_lrc_lines(
            "[00:13.28] Tale as old as time\n[01:02.5] True as it can be\n"
        )
        assert texts == ["Tale as old as time", "True as it can be"]
        assert starts == [13.28, 62.5]

    def test_skips_metadata_unstamped_and_empty(self):
        lrc = "[ar:Artist]\n[offset:+200]\nno stamp here\n[00:10.00]\n[00:20.00] Real line\n"
        texts, starts = parse_lrc_lines(lrc)
        assert texts == ["Real line"]
        assert starts == [20.0]

    def test_multiple_stamps_emit_line_per_stamp_sorted(self):
        texts, starts = parse_lrc_lines("[00:30.00][00:10.00] Chorus\n[00:20.00] Verse\n")
        assert texts == ["Chorus", "Verse", "Chorus"]
        assert starts == [10.0, 20.0, 30.0]


class TestLrcStamps:
    def test_blank_stamps_are_kept_and_metadata_is_not(self):
        lrc = "[ar:Artist]\n[00:20.00] Real line\nno stamp here\n[00:10.00]\n[00:25.00][00:05.00] Hook\n"
        assert lrclib.lrc_stamps(lrc) == [
            (5.0, "Hook"),
            (10.0, ""),
            (20.0, "Real line"),
            (25.0, "Hook"),
        ]


class TestMapLinesToCues:
    def test_identical_lists_map_one_to_one(self):
        lines = ["alpha one", "beta two", "gamma three"]
        assert map_lines_to_cues(lines, list(lines)) == {0: 0, 1: 1, 2: 2}

    def test_cleanup_drift_in_punctuation_still_maps(self):
        bundle = ["don't stop", "♪ hello ♪"]
        cues = ["Dont stop!", "Hello"]
        assert map_lines_to_cues(bundle, cues) == {0: 0, 1: 1}

    def test_dropped_cue_skips_without_misparing(self):
        bundle = ["one", "two", "three"]
        cues = ["one", "three"]
        mapping = map_lines_to_cues(bundle, cues)
        assert mapping == {0: 0, 2: 1}

    def test_reworded_line_falls_out_of_mapping(self):
        bundle = ["one", "completely different words", "three"]
        cues = ["one", "two", "three"]
        mapping = map_lines_to_cues(bundle, cues)
        assert 1 not in mapping
        assert mapping[0] == 0 and mapping[2] == 2

    def test_near_equal_drift_still_maps(self):
        # g-dropping between lyric variants must not break the pairing.
        bundle = ["I've been waitin' forever right here"]
        cues = ["I've been waiting forever right here"]
        assert map_lines_to_cues(bundle, cues) == {0: 0}

    def test_repeated_chorus_pairs_each_instance_to_its_own_cues(self):
        # Both sides contain the chorus twice; the bundle's first instance
        # has small text drift. Exact-equality block matching used to pair
        # bundle instance 2 with cue instance 1, shifting every chorus cue
        # by a whole section (observed on NSYNC - Paradise).
        chorus = [
            "and all this time I've always wondered",
            "as it did when we were young",
            "right here for this moment",
        ]
        drifted = [
            "and all this time I've always wondered",
            "as it did when we wеre young",  # Cyrillic е watermark
            "right here for this moment",
        ]
        bundle = ["intro line one"] + drifted + ["bridge line here"] + chorus
        cues = ["intro line one"] + chorus + ["bridge line here"] + chorus
        mapping = map_lines_to_cues(bundle, cues)
        assert mapping == {i: i for i in range(len(bundle))}


class _FakeOpenCC:
    """Stands in for OpenCC's t2s, which the VM's test env lacks: maps a few characters."""

    def __init__(self, config):
        assert config == "t2s"

    def convert(self, text):
        return text.translate(str.maketrans("獻歇", "献歇")).replace("學", "学")


@pytest.fixture
def fake_opencc(monkeypatch):
    monkeypatch.setitem(sys.modules, "opencc", types.SimpleNamespace(OpenCC=_FakeOpenCC))
    chinese_text._t2s.cache_clear()
    yield
    chinese_text._t2s.cache_clear()


def _lyric_record(rid, plain=None, synced=None, duration=200.0, **extra):
    return {
        "id": rid,
        "trackName": "獻世",
        "artistName": "陳小春",
        "duration": duration,
        "plainLyrics": plain,
        "syncedLyrics": synced,
        **extra,
    }


@pytest.mark.usefixtures("fake_opencc")
class TestLyricRows:
    def test_records_differing_only_in_punctuation_and_spacing_merge(self):
        rows = lrclib.lyric_rows(
            [
                _lyric_record(1, "力歇 呀\n世界"),
                _lyric_record(2, "力歇呀，\n世界！", duration=190.0),
            ],
            200.0,
        )

        assert len(rows) == 1
        assert (rows[0]["count"], sorted(rows[0]["ids"])) == (2, [1, 2])
        # The closest-length record stands for the row.
        assert (rows[0]["id"], rows[0]["duration_diff_s"]) == (1, 0)

    def test_distinct_chinese_texts_stay_apart(self):
        rows = lrclib.lyric_rows([_lyric_record(1, "力歇\n世界"), _lyric_record(2, "力竭\n世界")], 200.0)

        assert len(rows) == 2

    def test_rows_run_by_length_gap_then_count(self):
        records = [
            _lyric_record(1, "甲", duration=230.0),
            _lyric_record(2, "乙", duration=201.0),
            _lyric_record(3, "丙", duration=230.0),
            _lyric_record(4, "丙", duration=230.0),
        ]

        rows = lrclib.lyric_rows(records, 200.0)

        assert [r["text"] for r in rows] == ["乙", "丙", "甲"]

    def test_a_row_with_no_length_comparison_comes_last(self):
        rows = lrclib.lyric_rows(
            [_lyric_record(1, "甲", duration=None), _lyric_record(2, "乙", duration=500.0)], 200.0
        )

        assert [r["id"] for r in rows] == [2, 1]
        assert rows[1]["duration_diff_s"] is None

    def test_script_tag_reads_the_text_against_its_simplified_form(self):
        rows = lrclib.lyric_rows(
            [_lyric_record(1, "獻世", duration=200.0), _lyric_record(2, "献世", duration=210.0)],
            200.0,
        )

        assert {r["id"]: r["script"] for r in rows} == {1: "traditional", 2: "simplified"}

    def test_text_with_no_han_characters_has_no_script(self):
        [row] = lrclib.lyric_rows([_lyric_record(1, "la la la\nyeah")], 200.0)

        assert row["script"] is None

    def test_the_converter_is_built_once_for_all_rows(self, monkeypatch):
        built = []

        class Counting(_FakeOpenCC):
            def __init__(self, config):
                built.append(config)
                super().__init__(config)

        monkeypatch.setitem(sys.modules, "opencc", types.SimpleNamespace(OpenCC=Counting))

        lrclib.lyric_rows([_lyric_record(1, "獻世"), _lyric_record(2, "力歇")], 200.0)

        assert built == ["t2s"]

    def test_a_synced_only_record_gives_its_text_without_stamps(self):
        rows = lrclib.lyric_rows(
            [_lyric_record(1, synced="[00:01.00]力歇\n[00:05.00]\n[00:09.00]世界\n")], 200.0
        )

        assert rows[0]["text"] == "力歇\n世界"

    def test_instrumental_empty_and_idless_records_are_dropped(self):
        rows = lrclib.lyric_rows(
            [
                _lyric_record(1, "力歇", instrumental=True),
                _lyric_record(2, "  \n "),
                _lyric_record(3),
                _lyric_record(None, "力歇"),
                _lyric_record(5, "世界"),
            ],
            200.0,
        )

        assert [r["id"] for r in rows] == [5]


@pytest.mark.usefixtures("fake_opencc")
class TestSearchLyricRows:
    def test_retries_with_the_title_alone_when_the_first_search_finds_nothing(self, monkeypatch):
        calls = []

        def fake_search(query):
            calls.append(query)
            return [_lyric_record(1, "力歇")] if query == "獻世" else []

        monkeypatch.setattr(lrclib, "search_query", fake_search)

        rows = lrclib.search_lyric_rows("陳小春 獻世", "獻世", 200.0)

        assert calls == ["陳小春 獻世", "獻世"]
        assert [r["id"] for r in rows] == [1]

    def test_no_retry_when_the_first_search_finds_text(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            lrclib, "search_query", lambda q: calls.append(q) or [_lyric_record(1, "力歇")]
        )

        lrclib.search_lyric_rows("陳小春 獻世", "獻世", 200.0)

        assert calls == ["陳小春 獻世"]

    def test_an_outage_raises_rather_than_listing_nothing(self, monkeypatch):
        def down(query):
            raise lrclib.LrclibUnavailable("down")

        monkeypatch.setattr(lrclib, "search_query", down)

        with pytest.raises(lrclib.LrclibUnavailable):
            lrclib.search_lyric_rows("a b", "b", None)
