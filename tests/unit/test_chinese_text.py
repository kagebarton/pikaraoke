"""Tests for the Chinese trigger and the lyric text test."""

import pytest

from pikaraoke.lib.chinese_text import is_chinese_text, title_triggers

# The sixteen probe songs, as (YouTube title, channel) from the probe's corpus table.
SIXTEEN = [
    ("周杰倫 晴天", "周杰倫 Jay Chou"),
    ("周杰倫 龍捲風", "周杰倫 Jay Chou"),
    ("周杰倫 雙截棍", "周杰倫 Jay Chou"),
    ("周杰倫 & 費玉清 千里之外", "周杰倫 Jay Chou"),
    ("鄧麗君 月亮代表我的心", "鄧麗君 Teresa Teng テレサ・テン"),
    ("孫燕姿 遇見", "Timeless Music"),
    ("陳奕迅 十年", "英皇娛樂 eeg music"),
    ("陳奕迅 愛情轉移", "Eason Chan"),
    ("陳奕迅 明年今日", "英皇娛樂 eeg music"),
    ("陳奕迅 富士山下", "Eason Chan"),
    ("Beyond 海闊天空", "滾石唱片 ROCK RECORDS"),
    ("張國榮 風繼續吹", "華星唱片 Capital Artists"),
    ("楊千嬅 少女的祈禱", "華星唱片 Capital Artists"),
    ("王菲 容易受傷的女人 (粵語版)", "FayeWongVEVO"),
    ("林子祥 男兒當自強", "Timeless Music Hong Kong"),
    ("Twins 下一站天后", "英皇娛樂 eeg music"),
]


class TestTitleTriggers:
    @pytest.mark.parametrize("title, channel", SIXTEEN)
    def test_fires_on_every_probe_song(self, title, channel):
        assert title_triggers(title, channel)

    def test_a_kana_channel_does_not_hide_a_chinese_title(self):
        assert title_triggers("月亮代表我的心", "鄧麗君 Teresa Teng テレサ・テン")

    def test_kana_in_the_title_vetoes(self):
        assert not title_triggers("米津玄師 - Lemon レモン", "米津玄師")

    @pytest.mark.parametrize("title", ["紅蓮華", "千本桜", "残響散歌"])
    def test_an_all_kanji_japanese_title_still_fires(self, title):
        """The lyric text test, not the title, sends these the normal way (ruling 27)."""
        assert title_triggers(title, "LiSA")

    def test_english_title_and_channel_do_not_fire(self):
        assert not title_triggers("Adele - Hello", "AdeleVEVO")

    def test_the_genius_match_can_fire_it(self):
        assert not title_triggers("Sunny Day", "Jay Chou")
        assert title_triggers("Sunny Day", "Jay Chou", genius_title="晴天")
        assert title_triggers("Sunny Day", "Jay Chou", genius_artist="周杰倫")

    def test_missing_fields(self):
        assert not title_triggers(None, None)
        assert title_triggers("Song", None, genius_title="晴天")


class TestIsChineseText:
    def test_a_chinese_lyric(self):
        assert is_chinese_text("故事的小黃花\n從出生那年就飄著\n童年的盪鞦韆\n隨記憶一直晃到現在")

    def test_a_chinese_lyric_with_one_kana(self):
        lyric = "故事的小黃花\n從出生那年就飄著\n童年的盪鞦韆\n隨記憶一直晃到現在\n夢の中"
        assert is_chinese_text(lyric)

    def test_a_japanese_lyric(self):
        assert not is_chinese_text("夢を見ていた\n君の声が聞こえる\n星空の下で")

    def test_an_english_lyric_with_one_chinese_line(self):
        lyric = "I walk alone\nThrough the night\nAnd the stars shine bright\n晴天 晴天"
        assert not is_chinese_text(lyric)

    def test_chinese_with_a_few_latin_words(self):
        assert is_chinese_text("Re So So Si\n愛你愛你愛你\n我的心 my heart\n月亮代表我的心")

    def test_english_and_empty(self):
        assert not is_chinese_text("Never gonna give you up")
        assert not is_chinese_text("")
