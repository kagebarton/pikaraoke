"""The Lato files bundled for the TV overlays and the lyrics.

libass loads them straight from ``FONTS_DIR`` (mpv's ``osd-fonts-dir`` and ``sub-fonts-dir``),
so the TV looks the same whether or not Lato is installed on the host.
"""

from pathlib import Path

FONTS_DIR = Path(__file__).resolve().parents[2] / "static" / "fonts"

# CSS font-weight -> file.
FONT_FILES = {
    400: FONTS_DIR / "Lato-Regular.ttf",
    700: FONTS_DIR / "Lato-Bold.ttf",
    900: FONTS_DIR / "Lato-Black.ttf",
}

# ASS ``\fn`` names. Regular and Bold share the family (Bold is ``\b1``); Black is a family of
# its own, so it is picked by name.
FONT_NAME = "Lato"
FONT_NAME_BLACK = "Lato Black"
