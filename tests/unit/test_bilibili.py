"""Tests for bilibili: pasted link forms to the one link and filename ID a download uses."""

import pytest

from pikaraoke.lib.bilibili import BiliLink, parse_link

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
