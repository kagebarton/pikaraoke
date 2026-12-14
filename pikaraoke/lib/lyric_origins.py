"""The bundle's ``lyrics.origin`` for each kind of lyric source, in one place.

Light enough for the align stage and the alignment libraries to import, which
``library_regen`` is not. ``"srt"`` already means a YouTube caption, and History reads
origins from old bundles where no file says the kind.
"""

CUSTOM_ORIGIN = "custom"
MOVIE_ORIGIN = "movie_srt"
LRC_ORIGIN = "lrclib_srt"
# The LRCLIB record the download's check picked by itself.
LRC_AUTO_ORIGIN = "lrclib_auto_srt"
# Timed from an LRCLIB record, picked by hand on Repair or by the check (at download, or
# the regen script's ``--lrclib-auto``).
LRC_ORIGINS = (LRC_ORIGIN, LRC_AUTO_ORIGIN)
