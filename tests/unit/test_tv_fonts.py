"""The Lato files bundled for the TV overlays and lyrics."""

import pytest
from PIL import ImageFont

from pikaraoke.lib.tv.fonts import FONT_FILES, FONTS_DIR


@pytest.mark.parametrize("weight", [400, 700, 900])
def test_bundled_lato_loads(weight):
    font = ImageFont.truetype(str(FONT_FILES[weight]), 20)
    assert font.getname()[0] == "Lato"


def test_license_ships_with_the_fonts():
    text = (FONTS_DIR / "OFL.txt").read_text(encoding="utf-8")
    assert "Open Font License" in text
    assert "Dziedzic" in text
