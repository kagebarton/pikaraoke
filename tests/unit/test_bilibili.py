"""Tests for bilibili: pasted link forms to the one link and filename ID a download uses."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from pikaraoke.lib.bilibili import (
    BilibiliLinkError,
    BiliLink,
    find_link,
    link_from_text,
    parse_link,
    resolve_short,
)

BV = "BV1Jj411c7zG"


class TestParseLink:
    @pytest.mark.parametrize(
        "url",
        [
            f"https://www.bilibili.com/video/{BV}",
            f"https://bilibili.com/video/{BV}",
            f"https://m.bilibili.com/video/{BV}",
            f"https://www.bilibili.com/en/video/{BV}",
            f"www.bilibili.com/video/{BV}",
            f"https://www.bilibili.com/video/{BV}/",
            f"https://www.bilibili.com/video/{BV}?p=1",
            f"https://www.bilibili.com/video/{BV}#reply",
            f"https://www.bilibili.com/video/{BV}?spm_id_from=333.788&vd_source=abc",
            f"HTTPS://WWW.BILIBILI.COM/video/{BV}",
            f"https://www.bilibili.com/video/bv{BV[2:]}",
            f"https://www.bilibili.com/video/{BV}?p=0",
            f"https://www.bilibili.com/video/{BV}?p=x",
            f"https://www.bilibili.com/video/{BV}?p=-2",
        ],
    )
    def test_part_one_forms(self, url):
        assert parse_link(url) == BiliLink(BV, 1)

    def test_part_from_the_p_parameter(self):
        link = parse_link(f"https://www.bilibili.com/en/video/{BV}?spm_id_from=333.788&p=3")
        assert link == BiliLink(BV, 3)

    @pytest.mark.parametrize(
        "url",
        [
            "https://www.bilibili.com/video/av218419933",
            "https://space.bilibili.com/123",
            "https://www.bilibili.tv/en/video/123",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.bilibili.com/video/BV1Jj411c7zGx",  # 11 characters after BV
            "https://www.bilibili.com/video/BV1Jj411c7",  # 9
            "https://www.bilibili.com/video/BV1Jj411c7zG/extra",
            "https://evil.com/www.bilibili.com/video/BV1Jj411c7zG",
            "https://www.bilibili.com.evil.com/video/BV1Jj411c7zG",
            "https://[broken",
            "",
        ],
    )
    def test_anything_else_is_none(self, url):
        assert parse_link(url) is None


class TestBiliLink:
    def test_part_one_file_id_has_no_suffix(self):
        assert BiliLink(BV, 1).file_id == BV

    def test_later_parts_carry_p_n(self):
        assert BiliLink(BV, 3).file_id == f"{BV}_p3"

    def test_url_is_the_one_form_ytdlp_reads(self):
        assert BiliLink(BV, 1).url == f"https://www.bilibili.com/video/{BV}?p=1"
        assert BiliLink(BV, 3).url == f"https://www.bilibili.com/video/{BV}?p=3"


SHARE_TEXT = "【「官方港版KARAOKE」陈小春 - 献世-哔哩哔哩】 https://b23.tv/AbCdEf"


class TestFindLink:
    def test_finds_the_link_in_the_apps_share_text_and_stops_at_cjk_punctuation(self):
        assert find_link(SHARE_TEXT) == "https://b23.tv/AbCdEf"
        assert find_link("【https://b23.tv/AbCdEf】 献世") == "https://b23.tv/AbCdEf"

    def test_finds_it_after_the_advanced_boxs_youtube_prefix(self):
        text = f"https://www.youtube.com/watch?v=https://www.bilibili.com/video/{BV}?p=2"
        assert find_link(text) == f"https://www.bilibili.com/video/{BV}?p=2"

    def test_a_link_without_a_scheme(self):
        assert find_link(f"look: www.bilibili.com/video/{BV} ok") == f"www.bilibili.com/video/{BV}"

    def test_a_sentence_ending_dot_is_not_part_of_the_link(self):
        assert find_link("try https://b23.tv/AbCdEf.") == "https://b23.tv/AbCdEf"

    @pytest.mark.parametrize(
        "text",
        [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "no link at all",
            "",
            f"https://evil.com/www.bilibili.com/video/{BV}",
            f"https://notbilibili.com/video/{BV}",
            f"https://www.bilibili.com.evil.com/video/{BV}",
        ],
    )
    def test_none_when_there_is_no_bilibili_link(self, text):
        assert find_link(text) is None


def redirect(location: str | None, status: int = 302) -> MagicMock:
    """A ``requests.get`` result, usable as a context manager, that answers ``status``."""
    response = MagicMock(status_code=status, headers={"Location": location} if location else {})
    response.__enter__.return_value = response
    return response


class TestResolveShort:
    def get(self, *answers):
        return patch("pikaraoke.lib.bilibili.requests.get", side_effect=list(answers))

    def test_one_hop(self):
        with self.get(redirect(f"https://www.bilibili.com/video/{BV}")) as get:
            assert resolve_short("https://b23.tv/x") == f"https://www.bilibili.com/video/{BV}"
        assert get.call_args.kwargs["allow_redirects"] is False

    def test_a_relative_location_is_joined_and_hops_may_stay_on_b23(self):
        with self.get(redirect("/y"), redirect(f"https://www.bilibili.com/video/{BV}")) as get:
            assert resolve_short("b23.tv/x") == f"https://www.bilibili.com/video/{BV}"
        assert get.call_args_list[1].args[0] == "https://b23.tv/y"

    @pytest.mark.parametrize(
        "answers",
        [
            [redirect("https://evil.com/x")],
            [redirect("https://www.bilibili.com.evil.com/x")],
            [
                redirect("/a"),
                redirect("/b"),
                redirect("/c"),
                redirect(f"https://bilibili.com/{BV}"),
            ],
            [redirect(None, status=200)],
            [redirect(None, status=302)],
            [requests.ConnectionError("down")],
        ],
        ids=["foreign", "lookalike", "four-hops", "200", "no-location", "connection"],
    )
    def test_refused(self, answers):
        with self.get(*answers), pytest.raises(BilibiliLinkError) as raised:
            resolve_short("https://b23.tv/x")
        assert raised.value.reason == "short_link"

    def test_three_hops_is_allowed(self):
        answers = [redirect("/a"), redirect("/b"), redirect(f"https://www.bilibili.com/video/{BV}")]
        with self.get(*answers):
            assert resolve_short("https://b23.tv/x") == f"https://www.bilibili.com/video/{BV}"


class TestLinkFromText:
    def test_none_for_text_without_a_bilibili_link(self):
        assert link_from_text("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is None

    def test_a_b23_share_resolves_to_its_part(self):
        target = f"https://www.bilibili.com/en/video/{BV}?p=2&share_source=copy_web"
        with patch("pikaraoke.lib.bilibili.requests.get", return_value=redirect(target)):
            assert link_from_text(SHARE_TEXT) == BiliLink(BV, 2)

    def test_a_video_link_makes_no_request(self):
        with patch("pikaraoke.lib.bilibili.requests.get") as get:
            assert link_from_text(f"https://www.bilibili.com/video/{BV}?p=3") == BiliLink(BV, 3)
        get.assert_not_called()

    def test_an_av_link_is_not_a_video(self):
        with pytest.raises(BilibiliLinkError) as raised:
            link_from_text("https://www.bilibili.com/video/av218419933")
        assert raised.value.reason == "not_video"

    def test_a_b23_subdomain_link_is_resolved_too(self):
        target = f"https://www.bilibili.com/video/{BV}"
        with patch("pikaraoke.lib.bilibili.requests.get", return_value=redirect(target)) as get:
            assert link_from_text("https://www.b23.tv/AbCdEf") == BiliLink(BV, 1)
        assert get.call_args.args[0] == "https://www.b23.tv/AbCdEf"

    def test_a_short_link_to_a_non_video_page_is_not_a_video(self):
        with patch(
            "pikaraoke.lib.bilibili.requests.get",
            return_value=redirect("https://www.bilibili.com/festival/x"),
        ):
            with pytest.raises(BilibiliLinkError) as raised:
                link_from_text("https://b23.tv/x")
        assert raised.value.reason == "not_video"
