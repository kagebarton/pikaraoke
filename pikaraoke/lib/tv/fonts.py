"""The Lato files bundled for the TV overlays and the lyrics.

libass loads them straight from ``FONTS_DIR`` (mpv's ``osd-fonts-dir`` and ``sub-fonts-dir``),
so the TV looks the same whether or not Lato is installed on the host.
"""

from pathlib import Path

FONTS_DIR = Path(__file__).resolve().parents[2] / "static" / "fonts"

# The CSS font-weights the boards use, one per bundled file.
W_REGULAR, W_BOLD, W_BLACK = 400, 700, 900

FONT_FILES = {
    W_REGULAR: FONTS_DIR / "Lato-Regular.ttf",
    W_BOLD: FONTS_DIR / "Lato-Bold.ttf",
    W_BLACK: FONTS_DIR / "Lato-Black.ttf",
}

# ASS ``\fn`` names. Regular and Bold share the family (Bold is ``\b1``); Black is a family of
# its own, so it is picked by name.
FONT_NAME = "Lato"
FONT_NAME_BLACK = "Lato Black"

# The .ass karaoke lines' playback size (PlayRes 1920x1080 px, bold): mpv's style overrides apply it
# and the writer sizes Chinese lines to it.
KARAOKE_PLAYBACK_PX = 66
