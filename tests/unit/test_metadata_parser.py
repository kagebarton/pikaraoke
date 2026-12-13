"""Unit tests for metadata_parser module."""

import pytest

from pikaraoke.lib.metadata_parser import (
    clean_search_query,
    extract_video_id,
    extract_youtube_id,
    regex_tidy,
    video_id_suffix,
)


class TestCleanSearchQuery:
    """Tests for the clean_search_query function."""

    def test_removes_karaoke_suffix(self):
        result = clean_search_query("Artist - Song karaoke")
        assert "karaoke" not in result.lower()

    def test_removes_official_video(self):
        result = clean_search_query("Artist - Song Official Music Video")
        assert "official" not in result.lower()
        assert "video" not in result.lower()

    def test_removes_lyrics(self):
        result = clean_search_query("Artist - Song with lyrics")
        assert "lyrics" not in result.lower()

    def test_removes_parentheses_content(self):
        result = clean_search_query("Artist - Song (Official Video)")
        assert "(" not in result
        assert ")" not in result
        assert "Official" not in result

    def test_removes_brackets_content(self):
        result = clean_search_query("Artist - Song [HD]")
        assert "[" not in result
        assert "]" not in result
        assert "HD" not in result

    def test_replaces_underscores_with_spaces(self):
        result = clean_search_query("Artist_Name_-_Song_Title")
        assert "_" not in result
        assert "Artist Name" in result

    def test_removes_instrumental(self):
        result = clean_search_query("Artist - Song Instrumental")
        assert "instrumental" not in result.lower()

    def test_removes_hd_hq(self):
        result = clean_search_query("Artist - Song HD HQ")
        assert "hd" not in result.lower()
        assert "hq" not in result.lower()

    def test_removes_feat(self):
        result = clean_search_query("Artist feat. Other - Song")
        assert "feat" not in result.lower()

    def test_removes_remaster(self):
        result = clean_search_query("Artist - Song Remaster")
        assert "remaster" not in result.lower()

    def test_preserves_artist_and_title(self):
        result = clean_search_query("Coldplay - Viva La Vida")
        assert "Coldplay" in result
        assert "Viva La Vida" in result

    def test_removes_emojis(self):
        result = clean_search_query("Artist - Song \U0001f3a4\U0001f3b5")
        assert "\U0001f3a4" not in result
        assert "\U0001f3b5" not in result

    def test_strips_whitespace(self):
        result = clean_search_query("  Artist - Song  ")
        assert not result.startswith(" ")
        assert not result.endswith(" ")

    def test_complex_query_cleanup(self):
        query = (
            "Artist_Name - Song Title (Official Music Video) [HD] karaoke with lyrics \U0001f3a4"
        )
        result = clean_search_query(query)
        assert "Artist Name" in result
        assert "Song Title" in result
        assert "karaoke" not in result.lower()
        assert "lyrics" not in result.lower()
        assert "[" not in result
        assert "(" not in result


class TestRegexTidy:
    """Tests for the regex_tidy function."""

    def test_strips_trailing_karaoke(self):
        assert regex_tidy("Artist - Song karaoke") == "Artist - Song"

    def test_strips_trailing_hd(self):
        assert regex_tidy("Artist - Song HD") == "Artist - Song"

    def test_strips_trailing_instrumental(self):
        assert regex_tidy("Artist - Song instrumental") == "Artist - Song"

    def test_strips_trailing_lyrics(self):
        assert regex_tidy("Artist - Song lyrics") == "Artist - Song"

    def test_strips_trailing_with_lyrics(self):
        assert regex_tidy("Artist - Song with lyrics") == "Artist - Song"

    def test_strips_trailing_parenthesised_content(self):
        assert regex_tidy("Artist - Song (Official Video)") == "Artist - Song"

    def test_strips_trailing_bracketed_content(self):
        assert regex_tidy("Artist - Song [HD]") == "Artist - Song"

    def test_replaces_underscores(self):
        result = regex_tidy("Artist_Name - Song_Title")
        assert "_" not in result
        assert "Artist Name - Song Title" == result

    def test_removes_emoji(self):
        result = regex_tidy("Artist - Song \U0001f3a4")
        assert "\U0001f3a4" not in result

    def test_normalizes_em_dash(self):
        assert regex_tidy("Artist \u2014 Song") == "Artist - Song"

    def test_normalizes_en_dash(self):
        assert regex_tidy("Artist \u2013 Song") == "Artist - Song"

    def test_strips_trailing_dash(self):
        assert regex_tidy("Artist - Song -") == "Artist - Song"

    def test_collapses_whitespace(self):
        result = regex_tidy("Artist  -  Song   Title")
        assert "  " not in result

    def test_attribution_made_famous_by(self):
        result = regex_tidy("My Heart Will Go On (Made Famous by Celine Dion)")
        assert result == "My Heart Will Go On - Celine Dion"

    def test_attribution_in_the_style_of(self):
        result = regex_tidy("Bohemian Rhapsody (In the Style of Queen)")
        assert result == "Bohemian Rhapsody - Queen"

    def test_attribution_originally_performed_by(self):
        result = regex_tidy("Yesterday (Originally Performed by The Beatles)")
        assert result == "Yesterday - The Beatles"

    def test_attribution_inline_trailing(self):
        result = regex_tidy("Sweet Caroline made famous by Neil Diamond")
        assert result == "Sweet Caroline - Neil Diamond"

    def test_strips_karaoke_version_from_source(self):
        assert (
            regex_tidy("ABBA - Fernando - Karaoke Version from Zoom Karaoke") == "ABBA - Fernando"
        )

    def test_strips_karaoke_from_source(self):
        assert regex_tidy("Artist - Song Karaoke from KaraFun") == "Artist - Song"

    def test_strips_karaoke_dash_source(self):
        assert regex_tidy("Artist - Song - Karaoke - Sing King") == "Artist - Song"

    def test_strips_karaoke_by_source(self):
        assert regex_tidy("Artist - Song - Karaoke by Stingray") == "Artist - Song"

    def test_no_dangling_separator_after_noise_and_attribution_removal(self):
        result = regex_tidy("Fernando - KARAOKE VERSION - as popularized by ABBA")
        assert result == "Fernando - ABBA"

    def test_no_change_when_clean(self):
        assert regex_tidy("Artist - Song Title") == "Artist - Song Title"

    @pytest.mark.parametrize(
        "name",
        [
            "Jay Chou 周杰倫 - 晴天 (Sunny Day)",
            "Jung Kook 정국 - Seven",
            "YOASOBI - アイドル",
        ],
    )
    def test_keeps_chinese_korean_and_japanese_text(self, name):
        assert regex_tidy(name) == name

    @pytest.mark.parametrize(
        "name",
        [
            "Artist - Song ♥️",
            "▶ Artist - Song",
            "Artist - Song (Official Video) ⬇",
            "Artist - Song 〽️",
        ],
    )
    def test_strips_symbol_emoji(self, name):
        assert regex_tidy(name) == "Artist - Song"

    @pytest.mark.parametrize(
        "name",
        [
            "Céline Dion - My Heart Will Go On (Titanic, 1997)",
            "Jung Kook - Seven (feat. Latto)",
            "Ed Sheeran - Best Part Of Me (Live At Abbey Road)",
            "Frozen (2013) - In Summer (Sing-Along)",
            "Backstreet Boys - Quit Playing Games (With My Heart)",
        ],
    )
    def test_keeps_a_trailing_bracket_that_is_part_of_the_name(self, name):
        assert regex_tidy(name) == name

    @pytest.mark.parametrize(
        "name",
        [
            "Artist - Song (Official 25th Anniversary Alternate Music Video)",
            "Artist - Song (Official Video) [HD]",
            "Artist - Song (Blu-ray 1080p HD)",
            "Artist - Song [4K]",
            "Artist - Song (Remastered 2009)",
            "Artist - Song (Official MV)",
            "Artist - Song（Official Video）",
            "Artist - Song【MV】",
            "Artist - Song 【Official HD Video】",
        ],
    )
    def test_strips_trailing_junk_brackets(self, name):
        assert regex_tidy(name) == "Artist - Song"

    @pytest.mark.parametrize("name", ["Artist - Song Official MV", "Artist - Song official M/V"])
    def test_strips_a_bare_trailing_official_mv(self, name):
        assert regex_tidy(name) == "Artist - Song"

    @pytest.mark.parametrize("name", ["米津玄師 - 夢（Live）", "Artist - Song【Live】"])
    def test_keeps_a_full_width_bracket_that_is_part_of_the_name(self, name):
        assert regex_tidy(name) == name

    @pytest.mark.parametrize(
        "name, tidied",
        [
            ("Artist - Song (Official Live Video)", "Artist - Song (Live)"),
            ("Artist - Song (Acoustic Video)", "Artist - Song (Acoustic)"),
            ("Artist - Song (Instrumental Version)", "Artist - Song (Instrumental)"),
            ("Artist - Song (Official Live Video) [HD]", "Artist - Song (Live)"),
            ("Artist - Song 【Official Live Video】", "Artist - Song (Live)"),
            ("Artist - Song - (Official Live Video)", "Artist - Song (Live)"),
        ],
    )
    def test_a_junk_bracket_keeps_the_version_it_names(self, name, tidied):
        assert regex_tidy(name) == tidied

    @pytest.mark.parametrize(
        "name",
        [
            "Artist - Song (Official MV) 👨\u200d👩\u200d👧",
            "Artist - Song 👨\u200d👩\u200d👧 (Official MV)",
            "Artist - Song 👨\u200d👩\u200d👧",
        ],
    )
    def test_a_joined_emoji_leaves_no_invisible_joiner(self, name):
        assert regex_tidy(name) == "Artist - Song"

    def test_a_joiner_between_letters_is_part_of_the_spelling(self):
        assert regex_tidy("বাংলা\u200d গান (Official MV)") == "বাংলা\u200d গান"


class TestVideoIdSuffix:
    """Tests for the video_id_suffix function."""

    def test_pikaraoke_format(self):
        assert video_id_suffix("/songs/Artist - Song---dQw4w9WgXcQ.mp4") == "---dQw4w9WgXcQ"

    def test_ytdlp_bracket_format(self):
        assert video_id_suffix("/songs/Artist - Song [dQw4w9WgXcQ].mp4") == " [dQw4w9WgXcQ]"

    def test_no_youtube_id(self):
        assert video_id_suffix("/songs/My Song.mp4") == ""

    def test_short_bracket_not_matched(self):
        assert video_id_suffix("/songs/Song [short].mp4") == ""

    @pytest.mark.parametrize(
        "name, suffix",
        [
            ("Song---BV1Jj411c7zG.mp4", "---BV1Jj411c7zG"),
            ("Song---BV1Jj411c7zG_p2.mp4", "---BV1Jj411c7zG_p2"),
            ("Song---BV1Jj411c7zG_p20.mp4", "---BV1Jj411c7zG_p20"),
            ("Song [BV1Jj411c7zG].mp4", " [BV1Jj411c7zG]"),
            ("Song---BV1Jj411c7zG_p0.mp4", ""),
            ("Song---BV1Jj411c7zG_px.mp4", ""),
        ],
    )
    def test_bilibili_ids(self, name, suffix):
        assert video_id_suffix(f"/songs/{name}") == suffix

    def test_eleven_characters_after_bv_is_a_youtube_id(self):
        assert video_id_suffix("/songs/Song---BV1Jj411c7z.mp4") == "---BV1Jj411c7z"


class TestExtractVideoId:
    @pytest.mark.parametrize(
        "name, expected",
        [
            ("Artist - Song---dQw4w9WgXcQ.mp4", "dQw4w9WgXcQ"),
            ("Artist - Song [dQw4w9WgXcQ].mp4", "dQw4w9WgXcQ"),
            ("Song---BV1Jj411c7zG.mp4", "BV1Jj411c7zG"),
            ("Song---BV1Jj411c7zG_p2.mp4", "BV1Jj411c7zG_p2"),
            ("Song [BV1Jj411c7zG].mp4", "BV1Jj411c7zG"),
            ("Song---BV1Jj411c7zG_p0.mp4", None),
            # yt-dlp's own name for part 1; the song's ID is the bare BV ID.
            ("Song---BV1Jj411c7zG_p1.mp4", "BV1Jj411c7zG"),
            ("Song---BV1Jj411c7zG_p12.mp4", "BV1Jj411c7zG_p12"),
            ("Song---abcdefgh_p1.mp4", "abcdefgh_p1"),
            ("Just A Song.mp4", None),
        ],
    )
    def test_both_sources(self, name, expected):
        assert extract_video_id(f"/songs/{name}") == expected


class TestExtractYoutubeId:
    """Tests for the extract_youtube_id function (canonical bare-ID extraction, DD6)."""

    def test_pikaraoke_format(self):
        assert extract_youtube_id("/songs/Artist - Song---dQw4w9WgXcQ.mp4") == "dQw4w9WgXcQ"

    def test_ytdlp_bracket_format(self):
        assert extract_youtube_id("/songs/Artist - Song [dQw4w9WgXcQ].mp4") == "dQw4w9WgXcQ"

    def test_no_youtube_id(self):
        assert extract_youtube_id("/songs/Just A Song.mp4") is None

    @pytest.mark.parametrize(
        "name", ["Song---BV1Jj411c7zG.mp4", "Song---BV1Jj411c7zG_p2.mp4", "Song [BV1Jj411c7zG].mp4"]
    )
    def test_a_bilibili_song_has_no_youtube_id(self, name):
        assert extract_youtube_id(f"/songs/{name}") is None

    def test_pikaraoke_preferred_over_ytdlp(self):
        """When both formats present, pikaraoke (---) takes priority."""
        result = extract_youtube_id("/songs/Song [AAAAAAAAAAA]---BBBBBBBBBBB.mp4")
        assert result == "BBBBBBBBBBB"

    def test_returns_bare_id_no_delimiters(self):
        """Returned ID must not include --- or [ ] delimiters."""
        result = extract_youtube_id("/songs/Song---dQw4w9WgXcQ.mp4")
        assert "---" not in result
        assert "[" not in result
        assert "]" not in result
