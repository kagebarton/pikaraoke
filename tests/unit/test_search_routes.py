"""Unit tests for search routes: /lyrics_search, /lyrics_select, /download and /caption_check."""

import json
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest
import werkzeug
from flask import Flask

# Monkeypatch werkzeug.__version__ for Flask compatibility if missing
if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"

from pikaraoke.lib.bilibili import BilibiliLinkError
from pikaraoke.lib.genius import GeniusClient, GeniusHit, GeniusUnavailable
from pikaraoke.lib.genius_query import Found, ladder, parse
from pikaraoke.lib.library_regen import CaptionCheck
from pikaraoke.lib.queue_hold import SlotAnswer
from pikaraoke.routes.search import search_bp

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


# A library file whose ID no test asks for, so the guard looks at a real, non-matching library.
OTHER_SONG = "/fake/path/Other Song---aaaaaaaaaaa.mp4"


@pytest.fixture
def app(tmp_path):
    """Create a Flask app for testing with mocked Karaoke instance."""
    test_app = Flask(__name__)
    test_app.secret_key = "test"
    test_app.register_blueprint(search_bp)
    test_app.extensions["babel"] = MagicMock()

    # Mock the Karaoke instance that routes access via current_app
    mock_karaoke = MagicMock()
    mock_karaoke.genius_client = GeniusClient(api_token="")  # always constructed (DD2)
    mock_karaoke.song_manager = MagicMock()
    mock_karaoke.song_manager.songs = [OTHER_SONG]
    mock_karaoke.download_path = "/fake/path"
    mock_karaoke.download_manager.is_waiting.return_value = False

    test_app.config["KARAOKE_INSTANCE"] = mock_karaoke
    test_app.config["SITE_NAME"] = "TestKaraoke"
    test_app.config["ADMIN_PASSWORD"] = None

    return test_app


@pytest.fixture
def client(app):
    return app.test_client()


def _get_karaoke(app):
    return app.config["KARAOKE_INSTANCE"]


# ---------------------------------------------------------------------------
# /lyrics_search
# ---------------------------------------------------------------------------


class TestLyricsSearch:
    """GET /lyrics_search: ``?title=`` finds the song a video is of, ``?q=`` searches as typed."""

    TITLE = "Rick Astley - Never Gonna Give You Up (Official Video)"  # a three-rung ladder
    SURE = GeniusHit(
        id=1,
        title="Never Gonna Give You Up",
        artist="Rick Astley",
        primary_artist="Rick Astley",
        year=1987,
        views=5000,
    )

    @pytest.fixture
    def genius(self, client):
        """The app's Genius client, replaced by one that finds nothing and records its calls."""
        k = _get_karaoke(client.application)
        k.genius_client = MagicMock(spec=GeniusClient)
        k.genius_client.search.return_value = []
        with patch("pikaraoke.routes.search.get_karaoke_instance", return_value=k):
            yield k.genius_client

    @staticmethod
    def _queries(genius) -> list[str]:
        return [call.args[0] for call in genius.search.call_args_list]

    def test_no_query_answers_empty_without_asking_genius(self, client, genius):
        for url in ("/lyrics_search", "/lyrics_search?q=", "/lyrics_search?q=+&title="):
            resp = client.get(url)
            assert resp.status_code == 200
            assert resp.json == {"hits": [], "preselect": None, "chinese": False}
        genius.search.assert_not_called()

    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_genius_off_answers_empty_hits(self, mock_get_k, client):
        """A client with no token finds nothing for either form; the route still answers 200."""
        mock_get_k.return_value = _get_karaoke(client.application)
        typed = client.get("/lyrics_search?q=rick+astley")
        assert typed.status_code == 200
        assert typed.json == {"hits": [], "preselect": None, "chinese": False}

        found = client.get("/lyrics_search", query_string={"title": self.TITLE, "channel": ""})
        assert found.status_code == 200
        assert found.json == {"hits": [], "preselect": None, "chinese": False}

    def test_a_failed_genius_answers_503_and_stops_the_ladder(self, client, genius):
        genius.search.side_effect = GeniusUnavailable("timed out")

        found = client.get("/lyrics_search", query_string={"title": self.TITLE, "channel": ""})
        typed = client.get("/lyrics_search?q=rick+astley")

        assert (found.status_code, typed.status_code) == (503, 503)
        assert len(genius.search.call_args_list) == 2  # one call each, not a rung per call

    def test_typed_text_is_one_call_as_typed_in_genius_order(self, client, genius):
        genius.search.return_value = [
            GeniusHit(id=200, title="Together Forever", artist="Rick Astley", year=1988),
            GeniusHit(id=100, title="Never Gonna Give You Up", artist="Rick Astley"),
        ]
        resp = client.get("/lyrics_search", query_string={"q": "  Rick Astley Karaoke_(HD) 🎤  "})

        genius.search.assert_called_once_with("Rick Astley Karaoke_(HD) 🎤")
        assert resp.status_code == 200
        assert resp.json == {
            "hits": [
                {
                    "id": 200,
                    "title": "Together Forever",
                    "artist": "Rick Astley",
                    "year": 1988,
                    "chinese": False,
                },
                {
                    "id": 100,
                    "title": "Never Gonna Give You Up",
                    "artist": "Rick Astley",
                    "year": None,
                    "chinese": False,
                },
            ],
            "preselect": None,
            "chinese": False,
        }

    def test_title_with_channel_asks_three_calls_of_twenty_hits(self, client, genius):
        rungs = ladder(parse(self.TITLE))
        assert len(rungs) >= 3

        resp = client.get("/lyrics_search", query_string={"title": self.TITLE, "channel": "Rick"})

        assert self._queries(genius) == rungs[:3]
        assert {call.kwargs["limit"] for call in genius.search.call_args_list} == {20}
        assert resp.status_code == 200

    def test_empty_channel_still_means_the_search_page(self, client, genius):
        client.get("/lyrics_search", query_string={"title": self.TITLE, "channel": ""})
        assert len(self._queries(genius)) == 3

    def test_title_without_channel_asks_two_calls(self, client, genius):
        client.get("/lyrics_search", query_string={"title": self.TITLE})
        assert self._queries(genius) == ladder(parse(self.TITLE))[:2]

    def test_typed_term_is_asked_last_and_only_when_a_call_is_left(self, client, genius):
        typed = "never gonna give you up lyrics"
        short = "Never Gonna Give You Up"  # two rungs with this channel: a third call is left
        args = {"title": short, "channel": "Rick Astley", "typed": typed}
        client.get("/lyrics_search", query_string=args)
        assert self._queries(genius) == [*ladder(parse(short, "Rick Astley")), typed]

        genius.search.reset_mock()  # three rungs use every call the search page allows
        client.get("/lyrics_search", query_string={**args, "title": self.TITLE})
        assert typed not in self._queries(genius)

    def test_a_sure_first_hit_is_preselected_and_ends_the_search(self, client, genius):
        genius.search.return_value = [self.SURE]
        resp = client.get("/lyrics_search", query_string={"title": self.TITLE, "channel": ""})

        assert len(self._queries(genius)) == 1
        assert resp.json == {
            "hits": [
                {
                    "id": 1,
                    "title": "Never Gonna Give You Up",
                    "artist": "Rick Astley",
                    "year": 1987,
                    "chinese": False,
                }
            ],
            "preselect": 1,
            "chinese": False,
        }

    def test_a_chinese_video_is_flagged_and_so_is_each_hit(self, client, genius):
        genius.search.return_value = [GeniusHit(id=5, title="晴天", artist="周杰倫")]

        resp = client.get("/lyrics_search", query_string={"title": "周杰倫 晴天", "channel": "Jay Chou"})

        assert resp.json["chinese"] is True
        assert resp.json["hits"][0]["chinese"] is True

    def test_a_chinese_hit_flags_itself_for_an_english_video(self, client, genius):
        genius.search.return_value = [
            GeniusHit(id=5, title="晴天", artist="周杰倫"),
            GeniusHit(id=6, title="Sunny Day", artist="Jay Chou"),
        ]

        resp = client.get(
            "/lyrics_search", query_string={"title": "Jay Chou - Sunny Day", "channel": "Jay"}
        )

        assert resp.json["chinese"] is False
        assert {hit["id"]: hit["chinese"] for hit in resp.json["hits"]} == {5: True, 6: False}

    def test_a_typed_search_flags_hits_and_kana_in_the_video_title_vetoes(self, client, genius):
        genius.search.return_value = [GeniusHit(id=5, title="晴天", artist="周杰倫")]

        plain = client.get("/lyrics_search", query_string={"q": "晴天"})
        vetoed = client.get("/lyrics_search", query_string={"q": "晴天", "video_title": "テスト 晴天"})

        assert plain.json["hits"][0]["chinese"] is True
        assert plain.json["chinese"] is False  # a typed search has no video
        assert vetoed.json["hits"][0]["chinese"] is False

    def _ids(self, client, title, channel=""):
        resp = client.get("/lyrics_search", query_string={"title": title, "channel": channel})
        return [h["id"] for h in resp.json["hits"]], resp.json["preselect"]

    def test_a_chinese_video_loses_the_genius_hits_that_are_other_songs(self, client, genius):
        names = ["愛你", "Ai Zai Shen Qiu (Romanized)", "秋意濃", "Autumn Love"]
        genius.search.return_value = [
            GeniusHit(id=i, title=name, artist="譚詠麟") for i, name in enumerate(names, 1)
        ]

        assert self._ids(client, "譚詠麟 愛在深秋 Karaoke") == ([], None)

    def test_a_chinese_video_keeps_only_the_hit_its_title_names(self, client, genius):
        genius.search.return_value = [
            GeniusHit(id=1, title="吻別", artist="張學友"),
            GeniusHit(id=2, title="祝福", artist="張學友"),
            GeniusHit(id=3, title="Wen Bie (Romanized)", artist="Genius Romanizations"),
        ]

        ids, _ = self._ids(client, "張學友 吻別 (Karaoke)", "Jacky")

        assert ids == [1]

    def test_a_hit_the_video_names_stays_preselected(self, client, genius):
        found = Found(hits=[GeniusHit(id=5, title="晴天", artist="周杰倫")], preselect=5)
        with patch("pikaraoke.routes.search.find_song", return_value=found):
            assert self._ids(client, "周杰倫 晴天", "Jay Chou") == ([5], 5)

    def test_a_dropped_preselect_is_cleared_not_moved(self, client, genius):
        found = Found(
            hits=[
                GeniusHit(id=7, title="Qing Tian (Romanized)", artist=""),
                GeniusHit(id=8, title="晴天", artist="周杰倫"),
            ],
            preselect=7,
        )
        with patch("pikaraoke.routes.search.find_song", return_value=found):
            assert self._ids(client, "周杰倫 晴天") == ([8], None)

    def test_a_simplified_genius_page_stays_for_a_traditional_title(self, client, genius):
        genius.search.return_value = [GeniusHit(id=4, title="爱在深秋", artist="谭咏麟")]

        assert self._ids(client, "譚詠麟 愛在深秋")[0] == [4]

    def test_an_english_video_keeps_every_hit(self, client, genius):
        genius.search.return_value = [
            GeniusHit(id=5, title="晴天", artist="周杰倫"),
            GeniusHit(id=6, title="Sunny Day", artist="Jay Chou"),
        ]

        assert set(self._ids(client, "Jay Chou - Sunny Day", "Jay")[0]) == {5, 6}

    def test_an_english_title_on_a_chinese_channel_is_not_filtered(self, client, genius):
        found = Found(hits=[GeniusHit(id=5, title="吻別", artist="張學友")], preselect=5)
        with patch("pikaraoke.routes.search.find_song", return_value=found):
            assert self._ids(client, "Jacky Cheung - Kiss Goodbye", "張學友") == ([5], 5)

    def test_a_short_latin_hit_is_not_found_inside_another_word(self, client, genius):
        genius.search.return_value = [
            GeniusHit(id=1, title="Ai (Romanized)", artist="Genius Romanizations")
        ]

        assert self._ids(client, "王菲 彩虹 Live in Taipei")[0] == []

    def test_a_latin_titled_hit_the_video_names_stays(self, client, genius):
        genius.search.return_value = [GeniusHit(id=2, title="Mojito", artist="周杰倫")]

        assert self._ids(client, "周杰倫 Mojito 官方MV")[0] == [2]

    def test_a_hit_with_a_full_width_bracket_stays(self, client, genius):
        genius.search.return_value = [GeniusHit(id=3, title="晴天（Sunny Day）", artist="周杰倫")]

        assert self._ids(client, "周杰倫 晴天")[0] == [3]

    def test_a_typed_search_is_not_filtered(self, client, genius):
        genius.search.return_value = [GeniusHit(id=9, title="別的歌", artist="某人")]

        resp = client.get("/lyrics_search", query_string={"q": "愛在深秋", "video_title": "愛在深秋"})

        assert [h["id"] for h in resp.json["hits"]] == [9]

    def test_title_wins_when_both_are_sent(self, client, genius):
        client.get("/lyrics_search", query_string={"title": self.TITLE, "q": "something typed"})
        assert "something typed" not in self._queries(genius)


# ---------------------------------------------------------------------------
# /lyrics_select
# ---------------------------------------------------------------------------


class TestLyricsSelect:
    """POST /lyrics_select → writes sidecar, returns 204."""

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_genius_id_writes_sidecar(self, mock_get_k, mock_write, client):
        mock_get_k.return_value = _get_karaoke(client.application)
        mock_write.return_value = MagicMock()

        resp = client.post(
            "/lyrics_select",
            data=json.dumps(
                {
                    "yt_id": "dQw4w9WgXcQ",
                    "genius_id": 4848515,
                    "yt_title": "Rick Astley - Never Gonna Give You Up",
                }
            ),
            content_type="application/json",
        )

        assert resp.status_code == 204
        mock_write.assert_called_once()
        call_args = mock_write.call_args
        assert call_args[0][0] == "dQw4w9WgXcQ"
        assert call_args[0][1]["genius_id"] == 4848515

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_a_language_rides_a_genius_pick(self, mock_get_k, mock_write, client):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post(
            "/lyrics_select",
            json={"yt_id": "dQw4w9WgXcQ", "genius_id": 5, "language": "yue"},
        )

        assert resp.status_code == 204
        assert mock_write.call_args[0][1]["language"] == "yue"

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_a_language_starts_its_model_download(self, mock_get_k, mock_write, client):
        mock_get_k.return_value = _get_karaoke(client.application)
        with patch("pikaraoke.routes.search.chinese_models.request_download") as request:
            client.post(
                "/lyrics_select", json={"yt_id": "dQw4w9WgXcQ", "genius_id": 5, "language": "zh"}
            )
            client.post("/lyrics_select", json={"yt_id": "dQw4w9WgXcQ", "genius_id": 5})

        request.assert_called_once_with("zh")

    @pytest.mark.parametrize(
        "body",
        [
            {"genius_id": 5, "language": "ja"},
            {"genius_id": 5, "language": ""},
            {"mode": "srt", "language": "zh"},
        ],
    )
    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_a_language_that_is_not_one_or_has_no_genius_pick_is_turned_away(
        self, mock_get_k, mock_write, client, body
    ):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post("/lyrics_select", json={"yt_id": "dQw4w9WgXcQ", **body})

        assert resp.status_code == 400
        mock_write.assert_not_called()

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_an_lrclib_lyrics_pick_writes_its_id_and_language_and_starts_the_model(
        self, mock_get_k, mock_write, client
    ):
        mock_get_k.return_value = _get_karaoke(client.application)
        with patch("pikaraoke.routes.search.chinese_models.request_download") as request:
            resp = client.post(
                "/lyrics_select",
                json={"yt_id": "dQw4w9WgXcQ", "lrclib_id": 812, "language": "yue", "yt_title": "T"},
            )

        assert resp.status_code == 204
        mock_write.assert_called_once_with(
            "dQw4w9WgXcQ",
            {"yt_id": "dQw4w9WgXcQ", "lrclib_id": 812, "yt_title": "T", "language": "yue"},
        )
        request.assert_called_once_with("yue")

    @pytest.mark.parametrize(
        "body",
        [
            {"lrclib_id": 812},
            {"lrclib_id": "812", "language": "zh"},
            {"lrclib_id": True, "language": "zh"},
            {"lrclib_id": 812, "genius_id": 5, "language": "zh"},
        ],
    )
    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_an_lrclib_pick_without_a_language_or_with_a_bad_id_is_turned_away(
        self, mock_get_k, mock_write, client, body
    ):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post("/lyrics_select", json={"yt_id": "dQw4w9WgXcQ", **body})

        assert resp.status_code == 400
        mock_write.assert_not_called()

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_no_language_writes_none(self, mock_get_k, mock_write, client):
        mock_get_k.return_value = _get_karaoke(client.application)

        client.post("/lyrics_select", json={"yt_id": "dQw4w9WgXcQ", "genius_id": 5})

        assert "language" not in mock_write.call_args[0][1]

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_srt_mode_writes_sidecar(self, mock_get_k, mock_write, client):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post(
            "/lyrics_select",
            data=json.dumps({"yt_id": "dQw4w9WgXcQ", "mode": "srt"}),
            content_type="application/json",
        )

        assert resp.status_code == 204
        mock_write.assert_called_once_with("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "mode": "srt"})

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_raw_mode_is_turned_away_and_writes_nothing(self, mock_get_k, mock_write, client):
        """The dialog no longer offers Raw Transcription; the library tools write that choice
        themselves, so nothing sends it here."""
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post(
            "/lyrics_select",
            data=json.dumps({"yt_id": "dQw4w9WgXcQ", "mode": "raw"}),
            content_type="application/json",
        )

        assert resp.status_code == 400
        mock_write.assert_not_called()

    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_invalid_yt_id_returns_400(self, mock_get_k, client):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post(
            "/lyrics_select",
            data=json.dumps(
                {
                    "yt_id": "too-short",
                    "genius_id": 123,
                }
            ),
            content_type="application/json",
        )

        assert resp.status_code == 400

    @pytest.mark.parametrize("body", ['["dQw4w9WgXcQ"]', '"dQw4w9WgXcQ"', "4848515", "null"])
    @patch("pikaraoke.routes.search.write_choice")
    def test_a_body_that_is_not_an_object_returns_400(self, mock_write, client, body):
        resp = client.post("/lyrics_select", data=body, content_type="application/json")

        assert resp.status_code == 400
        mock_write.assert_not_called()

    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_yt_id_exactly_11_chars_accepted(self, mock_get_k, client):
        """Exactly 11 alphanumeric/underscore/dash chars should be accepted."""
        mock_get_k.return_value = _get_karaoke(client.application)

        with patch("pikaraoke.routes.search.write_choice") as mock_write:
            mock_write.return_value = MagicMock()
            resp = client.post(
                "/lyrics_select",
                data=json.dumps(
                    {
                        "yt_id": "dQw4w9WgXcQ",
                        "genius_id": 123,
                    }
                ),
                content_type="application/json",
            )

            assert resp.status_code == 204

    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_yt_id_12_chars_rejected(self, mock_get_k, client):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post(
            "/lyrics_select",
            data=json.dumps(
                {
                    "yt_id": "dQw4w9WgXcQ1",
                    "genius_id": 123,
                }
            ),
            content_type="application/json",
        )

        assert resp.status_code == 400

    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_missing_both_genius_id_and_mode_returns_400(self, mock_get_k, client):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post(
            "/lyrics_select",
            data=json.dumps(
                {
                    "yt_id": "dQw4w9WgXcQ",
                }
            ),
            content_type="application/json",
        )

        assert resp.status_code == 400

    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_non_integer_genius_id_returns_400(self, mock_get_k, client):
        mock_get_k.return_value = _get_karaoke(client.application)

        resp = client.post(
            "/lyrics_select",
            data=json.dumps(
                {
                    "yt_id": "dQw4w9WgXcQ",
                    "genius_id": "not_a_number",
                }
            ),
            content_type="application/json",
        )

        assert resp.status_code == 400

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_string_genius_id_coerced_to_int(self, mock_get_k, mock_write, client):
        """genius_id as a numeric string should be accepted and coerced."""
        mock_get_k.return_value = _get_karaoke(client.application)
        mock_write.return_value = MagicMock()

        resp = client.post(
            "/lyrics_select",
            data=json.dumps(
                {
                    "yt_id": "dQw4w9WgXcQ",
                    "genius_id": "12345",
                }
            ),
            content_type="application/json",
        )

        assert resp.status_code == 204
        call_args = mock_write.call_args
        assert call_args[0][1]["genius_id"] == 12345

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_video_already_waiting_keeps_its_first_choice(self, mock_get_k, mock_write, client):
        """A second tap on a video that is queued or downloading must not overwrite the choice
        the first tap made."""
        k = _get_karaoke(client.application)
        mock_get_k.return_value = k
        k.download_manager.is_waiting.return_value = True

        resp = client.post(
            "/lyrics_select",
            data=json.dumps({"yt_id": "dQw4w9WgXcQ", "genius_id": 4848515}),
            content_type="application/json",
        )

        assert resp.status_code == 204
        k.download_manager.is_waiting.assert_called_once_with("dQw4w9WgXcQ")
        mock_write.assert_not_called()

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_owned_video_answers_in_library_and_writes_nothing(
        self, mock_get_k, mock_write, client
    ):
        """The lyrics stage reads a pending choice by video ID, so one written for a song the
        library has would change that song's next run."""
        k = _get_karaoke(client.application)
        mock_get_k.return_value = k
        owned = "/fake/path/Rick Astley - Never Gonna Give You Up---dQw4w9WgXcQ.mp4"
        k.song_manager.songs = [OTHER_SONG, owned]

        resp = client.post(
            "/lyrics_select",
            data=json.dumps({"yt_id": "dQw4w9WgXcQ", "genius_id": 4848515}),
            content_type="application/json",
        )

        assert resp.status_code == 200
        assert resp.get_json() == {"status": "in_library", "song_path": owned}
        mock_write.assert_not_called()

    @patch("pikaraoke.routes.search.write_choice")
    @patch("pikaraoke.routes.search.get_karaoke_instance")
    def test_invalid_choice_is_refused_before_the_library_is_asked(
        self, mock_get_k, mock_write, client
    ):
        k = _get_karaoke(client.application)
        mock_get_k.return_value = k
        k.song_manager.songs = ["/fake/path/Song---dQw4w9WgXcQ.mp4"]

        resp = client.post(
            "/lyrics_select",
            data=json.dumps({"yt_id": "dQw4w9WgXcQ"}),
            content_type="application/json",
        )

        assert resp.status_code == 400
        mock_write.assert_not_called()


# ---------------------------------------------------------------------------
# /download
# ---------------------------------------------------------------------------

OWNED_ID = "dQw4w9WgXcQ"
OWNED_URL = f"https://www.youtube.com/watch?v={OWNED_ID}"


def _post_download(client, url=OWNED_URL, queue=True):
    return client.post(
        "/download",
        data=json.dumps(
            {"song_url": url, "song_added_by": "Ken", "song_title": "A Title", "queue": queue}
        ),
        content_type="application/json",
    )


class TestDownload:
    """POST /download queues a download, unless the library already has the video."""

    @pytest.fixture(autouse=True)
    def _karaoke(self, client):
        with patch("pikaraoke.routes.search.get_karaoke_instance") as mock_get_k:
            mock_get_k.return_value = _get_karaoke(client.application)
            mock_get_k.return_value.queue_hold.hold_download.return_value = SlotAnswer()
            yield

    @pytest.fixture(autouse=True)
    def delete_choice(self):
        with patch("pikaraoke.routes.search.delete_choice") as deleted:
            yield deleted

    def test_owned_video_drops_the_lyric_choice_left_by_the_race(self, client, delete_choice):
        """A download landing between /lyrics_select and /download leaves a choice that the
        song's next lyrics run would read."""
        k = _get_karaoke(client.application)
        k.song_manager.songs = [f"/fake/path/Title---{OWNED_ID}.mp4"]

        _post_download(client)

        delete_choice.assert_called_once_with(OWNED_ID)

    @pytest.mark.parametrize("queued", [True, False])
    def test_only_a_download_it_queued_forgets_the_playlist_marks(self, queued, client):
        """A video already waiting is still the playlist's download."""
        k = _get_karaoke(client.application)
        k.download_manager.queue_download.return_value = queued

        _post_download(client)

        assert k.library_tools.forget_playlist.call_args_list == (
            [call(OWNED_ID)] if queued else []
        )

    def test_unowned_video_keeps_its_lyric_choice(self, client, delete_choice):
        _post_download(client)

        delete_choice.assert_not_called()

    @pytest.mark.parametrize("queue", [True, False])
    @pytest.mark.parametrize(
        "owned",
        [
            f"/fake/path/Title---{OWNED_ID}.mp4",
            f"/fake/path/Title [{OWNED_ID}].mp4",
            f"/fake/path/Some Folder/Title---{OWNED_ID}.mp4",
        ],
    )
    def test_owned_video_answers_in_library_and_queues_nothing(self, client, owned, queue):
        k = _get_karaoke(client.application)
        k.song_manager.songs = [OTHER_SONG, owned]

        resp = _post_download(client, queue=queue)

        assert resp.status_code == 200
        assert resp.get_json() == {"status": "in_library", "song_path": owned}
        k.download_manager.queue_download.assert_not_called()

    @pytest.mark.parametrize(
        "part, owned_name",
        [(1, "Title---BV1Jj411c7zG.mp4"), (2, "Title---BV1Jj411c7zG_p2.mp4")],
    )
    def test_an_owned_bilibili_part_is_caught_and_another_part_is_not(
        self, client, part, owned_name
    ):
        k = _get_karaoke(client.application)
        owned = f"/fake/path/{owned_name}"
        k.song_manager.songs = [owned]
        link = "https://www.bilibili.com/video/BV1Jj411c7zG?p="

        resp = _post_download(client, url=f"{link}{part}")
        assert resp.get_json() == {"status": "in_library", "song_path": owned}

        other = 3 - part
        _post_download(client, url=f"{link}{other}")
        k.download_manager.queue_download.assert_called_once()

    @pytest.mark.parametrize("suffix", ["&list=PLabc123", "&t=30", "&list=PLabc123&index=2"])
    def test_link_with_extra_parameters_to_an_owned_video_is_caught(self, client, suffix):
        k = _get_karaoke(client.application)
        owned = f"/fake/path/Title---{OWNED_ID}.mp4"
        k.song_manager.songs = [owned]

        resp = _post_download(client, url=OWNED_URL + suffix)

        assert resp.get_json() == {"status": "in_library", "song_path": owned}
        k.download_manager.queue_download.assert_not_called()

    @pytest.mark.parametrize(
        "url",
        [
            f"https://youtu.be/{OWNED_ID}?t=30",
            f"https://www.youtube.com/v/{OWNED_ID}",
            f"{OWNED_URL}#t=30",
        ],
    )
    def test_other_link_forms_to_an_owned_video_are_caught(self, client, url):
        k = _get_karaoke(client.application)
        owned = f"/fake/path/Title [{OWNED_ID}].mp4"
        k.song_manager.songs = [owned]

        resp = _post_download(client, url=url)

        assert resp.get_json() == {"status": "in_library", "song_path": owned}
        k.download_manager.queue_download.assert_not_called()

    @pytest.mark.parametrize("queue", [True, False])
    def test_unowned_video_is_queued_for_download(self, client, queue):
        k = _get_karaoke(client.application)

        resp = _post_download(client, queue=queue)

        assert resp.status_code == 200
        k.download_manager.queue_download.assert_called_once_with(OWNED_URL, "Ken", "A Title")
        if queue:
            k.queue_hold.hold_download.assert_called_once_with(OWNED_URL, "Ken", "A Title")
            assert resp.get_json() == {
                "status": "ok",
                "queued": True,
                "message": "",
                "already_queued": False,
            }
        else:
            k.queue_hold.hold_download.assert_not_called()
            assert resp.get_json() == {"status": "ok"}

    def test_a_refused_slot_is_relayed_with_its_reason(self, client):
        k = _get_karaoke(client.application)
        k.queue_hold.hold_download.return_value = SlotAnswer(False, "Taken", True)

        resp = _post_download(client)

        assert resp.get_json() == {
            "status": "ok",
            "queued": False,
            "message": "Taken",
            "already_queued": True,
        }
        k.download_manager.queue_download.assert_called_once()

    def test_a_playlist_link_downloads_and_holds_the_one_video(self, client):
        k = _get_karaoke(client.application)

        _post_download(client, url=f"{OWNED_URL}&list=PLabc123")

        k.download_manager.queue_download.assert_called_once_with(OWNED_URL, "Ken", "A Title")
        k.queue_hold.hold_download.assert_called_once_with(OWNED_URL, "Ken", "A Title")

    def test_a_pasted_bilibili_link_reaches_the_queue_as_the_canonical_link(self, client):
        k = _get_karaoke(client.application)
        pasted = (
            "https://www.youtube.com/watch?v="
            "https://www.bilibili.com/en/video/BV1Jj411c7zG?p=2&spm_id_from=333.788"
        )

        resp = _post_download(client, url=pasted, queue=True)

        assert resp.get_json()["status"] == "ok"
        k.download_manager.queue_download.assert_called_once_with(
            "https://www.bilibili.com/video/BV1Jj411c7zG?p=2", "Ken", "A Title"
        )

    def test_a_b23_share_is_resolved_before_the_library_check(self, client):
        k = _get_karaoke(client.application)
        owned = "/fake/path/Title---BV1Jj411c7zG.mp4"
        k.song_manager.songs = [owned]
        target = "https://www.bilibili.com/video/BV1Jj411c7zG"

        with patch("pikaraoke.lib.bilibili.resolve_short", return_value=target) as resolve:
            resp = _post_download(client, url="【title】 https://b23.tv/AbCdEf")

        resolve.assert_called_once_with("https://b23.tv/AbCdEf")
        assert resp.get_json() == {"status": "in_library", "song_path": owned}
        k.download_manager.queue_download.assert_not_called()

    @pytest.mark.parametrize(
        "reason, message",
        [
            ("not_video", "That Bilibili link isn't a video. Copy the link that has BV in it."),
            ("short_link", "Couldn't open that b23.tv link. Try the full Bilibili link."),
        ],
    )
    def test_a_refused_bilibili_link_is_answered_400_with_its_message(
        self, client, reason, message
    ):
        k = _get_karaoke(client.application)

        with patch(
            "pikaraoke.routes.search.link_from_text", side_effect=BilibiliLinkError(reason, "x")
        ), patch("pikaraoke.routes.search._", side_effect=lambda text: text):
            resp = _post_download(client, url="https://www.bilibili.com/video/av218419933")

        assert resp.status_code == 400
        assert resp.get_json() == {"error": message}
        k.download_manager.queue_download.assert_not_called()

    def test_an_av_link_is_refused_as_not_a_video(self, client):
        with patch("pikaraoke.routes.search._", side_effect=lambda text: text):
            resp = _post_download(client, url="https://www.bilibili.com/video/av218419933")

        assert resp.status_code == 400
        assert "isn't a video" in resp.get_json()["error"]

    def test_a_link_that_is_not_a_video_still_reaches_the_download_queue(self, client):
        """No ID to look up, so the guard has nothing to say; the download manager decides."""
        k = _get_karaoke(client.application)
        k.song_manager.songs = [f"/fake/path/Title---{OWNED_ID}.mp4"]

        resp = _post_download(client, url="https://example.com/video")

        assert resp.get_json()["status"] == "ok"
        k.download_manager.queue_download.assert_called_once()


# ---------------------------------------------------------------------------
# /caption_check
# ---------------------------------------------------------------------------


class TestCaptionCheck:
    """GET /caption_check → the dialog's one lookup: the caption's gate and the preview link."""

    @patch("pikaraoke.routes.search.check_video_caption")
    def test_checks_the_video_by_its_id_alone(self, mock_check, client):
        mock_check.return_value = (
            CaptionCheck(found=True, wpm=3.0, passed=False),
            "https://example.test/v",
        )

        resp = client.get("/caption_check?yt_id=dQw4w9WgXcQ")

        mock_check.assert_called_once_with("dQw4w9WgXcQ")
        assert resp.get_json() == {
            "found": True,
            "passed": False,
            "failed": False,
            "stream_url": "https://example.test/v",
        }

    @patch("pikaraoke.routes.search.check_video_caption")
    def test_no_link_answers_a_null_stream_url(self, mock_check, client):
        mock_check.return_value = (CaptionCheck(found=True, wpm=60.0, passed=True), None)

        resp = client.get("/caption_check?yt_id=dQw4w9WgXcQ")

        assert resp.get_json() == {
            "found": True,
            "passed": True,
            "failed": False,
            "stream_url": None,
        }

    @patch("pikaraoke.routes.search.check_video_caption")
    def test_invalid_yt_id_returns_400(self, mock_check, client):
        resp = client.get("/caption_check?yt_id=../etc")

        assert resp.status_code == 400
        mock_check.assert_not_called()

    def test_preview_is_gone(self, client):
        assert client.get("/preview?url=https://youtu.be/dQw4w9WgXcQ").status_code == 404

    @patch("pikaraoke.lib.youtube_dl._impersonate_args", return_value=[])
    @patch("pikaraoke.lib.youtube_dl.get_installed_js_runtime", return_value=None)
    def test_one_yt_dlp_call_answers_the_caption_and_the_link(
        self, mock_js, mock_impersonate, client, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("pikaraoke.lib.library_regen.get_temp_directory", lambda: str(tmp_path))

        def fake_run(cmd, **kwargs):
            srt = cmd[cmd.index("-o") + 1].replace("%(ext)s", "en.srt")
            words = " ".join(["la"] * 60)
            Path(srt).write_text(f"1\n00:00:01,000 --> 00:00:04,000\n{words}\n", encoding="utf-8")
            return MagicMock(returncode=0, stdout=b"https://example.test/v.mp4\n60\n", stderr=b"")

        with patch("subprocess.run", side_effect=fake_run) as mock_run:
            resp = client.get("/caption_check?yt_id=dQw4w9WgXcQ")

        assert mock_run.call_count == 1
        assert resp.get_json() == {
            "found": True,
            "passed": True,
            "failed": False,
            "stream_url": "https://example.test/v.mp4",
        }
        assert list(tmp_path.iterdir()) == []
