"""Lyrics fetch stage: resolve the lyrics source for the job.

Runs first after ``PreparePtyStage`` so Genius failures surface before
expensive audio extraction.  Sets:

- ``ctx.artifacts["lyrics_path"]``: ``Path``
- ``ctx.artifacts["lyrics_origin"]``: ``"genius"`` | ``"srt"`` | ``"override"``

A song with a language set (a Chinese song) takes only branch a: with no Genius pick it raises
:class:`PickNeeded` (``chinese``), as does a Genius text in Chinese when no language is set, and
a Genius pick that Genius doesn't return fails the job, to be retried. All three raise before the
choice file is deleted, so the pick the admin already made stays.

A song with no lyrics source at all is never transcribed: it raises :class:`PickNeeded`
(``no_caption``) to be listed for a pick. A Genius pick that Genius doesn't return, with no
caption to fall back to or one that fails the length gate, fails the job instead, as the pick
was already made.

Four branches:

a) Explicit Genius selection → fetch from Genius → write ``lyrics.txt``
   to ``ctx.tmp_dir``, set ``lyrics_path``, delete the choice file.
a2) Explicit LRCLIB lyrics selection (a Chinese song with no Genius page) → fetch the record
   → write its text as the song's custom sheet, with the record's id; the choice file stays
   until a finished run drops it.
   It needs a language like branch a: without one it raises :class:`PickNeeded`, and a record
   LRCLIB doesn't return fails the job, to be retried; both keep the choice file.
b) Explicit YouTube SRT selection → that caption, or a pick when it is gone.
c) No choice file → look for existing SRT, or a pick.
"""

from __future__ import annotations

import logging
from pathlib import Path

from pikaraoke.lib import lrclib, ytasr
from pikaraoke.lib.caption_gate import caption_passes, measure_wpm
from pikaraoke.lib.chinese_text import is_chinese_text
from pikaraoke.lib.ffmpeg import probe_duration
from pikaraoke.lib.genius import (
    PICKED_LYRICS_UNAVAILABLE,
    GeniusClient,
    GeniusSong,
    GeniusUnavailable,
    delete_choice,
    read_choice,
)
from pikaraoke.lib.genius_lyrics import parse_lyric_lines
from pikaraoke.lib.metadata_parser import extract_video_id
from pikaraoke.lib.srt_provenance import is_generated
from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.context import PickNeeded, StageContext
from pikaraoke.pipeline.stages.base import BaseStage

logger = logging.getLogger(__name__)

PICKED_LRCLIB_UNAVAILABLE = (
    "LRCLIB didn't return the lyrics picked for this song. Retry when LRCLIB answers."
)


class LyricsFetchStage(BaseStage):
    """Resolve the lyrics source for the job and populate ctx.artifacts."""

    name = "lyrics_fetch"

    def __init__(self, genius: GeniusClient, config: PipelineConfig) -> None:
        """``genius`` is always a :class:`GeniusClient` instance (Design Decision 2).

        When the token is empty, its methods degrade gracefully:
        ``search()`` returns ``[]``, ``fetch_lyrics()`` raises
        :class:`GeniusUnavailable`.
        """
        self._genius = genius
        self._config = config

    def run(self, ctx: StageContext) -> None:
        # Test-override short-circuit: the orchestrator pre-populates
        # ctx.artifacts["lyrics_path"] when run_one_async is called with
        # an explicit lyrics_path kwarg.  Respect it.
        # IMPORTANT: the orchestrator always sets
        # ctx.artifacts["lyrics_path"] = lyrics_path (even to None) at
        # line 212, so we must check "is not None", not "in"
        # (Design Decision 5).
        if ctx.artifacts.get("lyrics_path") is not None:
            ctx.artifacts.setdefault("lyrics_origin", "override")
            return

        yt_id = self._video_id(ctx.song_path)
        choice = read_choice(yt_id) if yt_id else None
        language = ctx.artifacts.get("language")
        genius_down: GeniusUnavailable | None = None

        # Branch a: explicit Genius selection
        if choice and "genius_id" in choice:
            try:
                song = self._genius.fetch_song(int(choice["genius_id"]))
                if not language and is_chinese_text(
                    "\n".join(item["text"] for item in parse_lyric_lines(song.text))
                ):
                    raise PickNeeded("chinese", "Chinese lyrics and no language picked")
                lyrics_path = ctx.tmp_dir / "lyrics.txt"
                lyrics_path.write_text(song.text, encoding="utf-8")
                ctx.artifacts["lyrics_path"] = lyrics_path
                ctx.artifacts["lyrics_origin"] = "genius"
                # Persist the Genius identity for the debug bundle so a later
                # regen can re-fetch the lyrics deterministically instead of
                # re-prompting for an artist-title search.
                ctx.artifacts["genius"] = {
                    "id": int(choice["genius_id"]),
                    "title": song.title,
                    "artist": song.artist,
                }
                logger.info(
                    "Lyrics: Genius — %r by %r (genius #%s)",
                    song.title,
                    song.artist,
                    choice["genius_id"],
                )
                self._resolve_ytasr(ctx)
                if self._config.lrclib_fill:
                    self._resolve_lrclib(ctx, song)
                return
            except GeniusUnavailable as e:
                # Do NOT delete the choice file — re-runs can retry.
                if language:
                    # Both picks are made: a Chinese song fails, to be retried, not picked again.
                    raise RuntimeError(PICKED_LYRICS_UNAVAILABLE) from e
                logger.warning("Genius fetch failed for %s: %s — falling back", yt_id, e)
                genius_down = e
                # Fall through to a caption, if the song has one.

        # Branch a2: explicit LRCLIB lyrics selection
        if choice and "lrclib_id" in choice:
            if not language:
                raise PickNeeded("chinese", "LRCLIB lyrics picked but no language picked")
            self._use_lrclib_lyrics(ctx, yt_id, choice["lrclib_id"])
            return

        if language:
            raise PickNeeded("chinese", f"Language {language} picked but no Genius lyrics to time")

        # Branch b: explicit YouTube SRT selection
        if choice and choice.get("mode") == "srt":
            srt_path = self._find_srt(ctx.song_path)
            if srt_path is None:
                delete_choice(yt_id)  # a pick that can't be used must not come back on a retry
                raise PickNeeded("no_caption", "The caption picked for this song is gone")
            ctx.artifacts["lyrics_path"] = srt_path
            ctx.artifacts["lyrics_origin"] = "srt"
            logger.info("Lyrics: YouTube SRT, user-selected (%s)", srt_path.name)
            return

        # Branch c: no pick; use a caption if the song has one
        srt_path = self._find_srt(ctx.song_path)
        if genius_down is not None and (
            srt_path is None or not self._caption_passes(ctx, srt_path)
        ):
            # A song given a Genius pick skipped the download's caption gate; a caption too
            # sparse to be lyrics would time a near-empty karaoke file.
            raise RuntimeError(PICKED_LYRICS_UNAVAILABLE) from genius_down
        if srt_path is not None:
            ctx.artifacts["lyrics_path"] = srt_path
            ctx.artifacts["lyrics_origin"] = "srt"
            logger.info("Lyrics: YouTube SRT (%s)", srt_path.name)
            return
        raise PickNeeded("no_caption", "No lyrics picked and no caption")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _use_lrclib_lyrics(self, ctx: StageContext, yt_id: str, record_id: int) -> None:
        """Save an LRCLIB record's text as the song's custom lyric sheet and time from it.

        The sheet is what every later regen replays, so the record's id goes in the bundle
        with it. A record LRCLIB doesn't return, one with no text, and one the custom-sheet rule
        refuses (too long, or no lyric lines) all fail the job (the choice stays, so a retry
        asks again).
        """
        # Imported here: library_regen imports this stage.
        from pikaraoke.lib.library_regen import (
            CUSTOM_ORIGIN,
            RegenError,
            custom_sheet_file,
        )
        from pikaraoke.lib.library_tools import custom_sheet_lines

        record = lrclib.get_record(record_id)
        text = lrclib.record_lyric_text(record) if record else ""
        try:
            custom_sheet_lines(text)
        except RegenError as e:
            logger.warning("LRCLIB record #%s can't be a custom sheet: %s", record_id, e)
            raise RuntimeError(PICKED_LRCLIB_UNAVAILABLE) from e
        sheet = custom_sheet_file(ctx.song_path, "custom")
        lrclib.write_text_atomic(sheet, text + "\n")
        ctx.artifacts["lyrics_path"] = sheet
        ctx.artifacts["lyrics_origin"] = CUSTOM_ORIGIN
        ctx.artifacts["lrclib_lyrics"] = {"id": record_id, "edited": False}
        logger.info("Lyrics: LRCLIB lyrics, record #%s (custom sheet %s)", record_id, sheet.name)
        self._resolve_ytasr(ctx)

    def _resolve_ytasr(self, ctx: StageContext) -> None:
        """Adopt an on-disk YouTube ASR caption as the joint matcher's 3rd source.

        Genius-origin only (called from Branch a); :func:`ytasr.resolve_on_disk`
        gates the caption. Stashes ``ctx.artifacts["ytasr"]`` (json3 path +
        word-count / wpm provenance) for the align stage and the debug bundle,
        and the probed duration the bundle also records. Absent or gated-out
        -> no ``ytasr`` stash -> the matcher runs plain two-source.
        """
        record, media_dur = ytasr.resolve_on_disk(ctx.song_path)
        if media_dur is not None:
            ctx.artifacts["media_duration_s"] = media_dur
        if record is not None:
            ctx.artifacts["ytasr"] = record

    def _media_duration(self, ctx: StageContext) -> float | None:
        """Media duration, probed once and cached in ctx.artifacts.

        Reuses _resolve_ytasr's probe when it ran (probing is an ffprobe
        subprocess); otherwise probes here and stashes the result, which the
        debug bundle also records.
        """
        media_dur = ctx.artifacts.get("media_duration_s")
        if media_dur is None:
            media_dur = probe_duration(ctx.song_path)
            if media_dur is not None:
                ctx.artifacts["media_duration_s"] = media_dur
        return media_dur

    def _caption_passes(self, ctx: StageContext, srt_path: Path) -> bool:
        """Whether ``srt_path`` passes the caption length gate (an unmeasurable one passes)."""
        wpm = measure_wpm(srt_path, lambda: self._media_duration(ctx), ctx.song_path.name)
        if caption_passes(wpm):
            return True
        logger.info("Caption %s too sparse to be lyrics (%.0f wpm)", srt_path.name, wpm)
        return False

    def _resolve_lrclib(self, ctx: StageContext, song: GeniusSong) -> None:
        """Fetch an LRCLIB synced variant for the E1 gated-fill path.

        Genius-origin only (called from Branch a). Resolves
        ``lyrics/<stem>.lrc`` via :func:`lrclib.ensure_lrc` -- reused on
        disk, else fetched, selected and persisted. No ``ctx.artifacts``
        stash: :class:`~pikaraoke.pipeline.stages.lyric_align.LyricAlignStage`
        re-reads the file from disk. Never raises; a miss just means no fill
        source for this song (the fill hook no-ops with no ``.lrc`` on disk).
        """
        try:
            sheet_lines = [item["text"] for item in parse_lyric_lines(song.text)]
            media_dur = self._media_duration(ctx)
            path = lrclib.ensure_lrc(ctx.song_path, song.title, song.artist, sheet_lines, media_dur)
            if path is None:
                logger.info("LRCLIB: no synced variant found — fill unavailable")
                return
            state = lrclib.read_song_lrc(ctx.song_path).state
            if state == "skipped":
                logger.info("LRCLIB: skipped by the admin's choice (%s), no fill", path.name)
            elif state == "unreadable":
                logger.info("LRCLIB: %s can't be read and is kept as placed, no fill", path.name)
            elif state == "match":
                logger.info("LRCLIB: variant available for fill (%s)", path.name)
            else:
                logger.info("LRCLIB: %s is gone, no fill", path.name)
        except Exception:
            logger.exception("LRCLIB: resolve failed — fill unavailable")

    @staticmethod
    def _video_id(song_path: Path) -> str | None:
        """Extract the video ID (YouTube or Bilibili) from the filename.

        Delegates to :func:`pikaraoke.lib.metadata_parser.extract_video_id`
        (Design Decision 6).  Returns ``None`` for files without a
        recognisable ID (manually-added library files).
        """
        return extract_video_id(str(song_path))

    @staticmethod
    def _find_srt(song_path: Path) -> Path | None:
        """Look for ``subtitles/<stem>.en.srt`` then ``subtitles/<stem>.srt``.

        Pure lookup; the calling branch logs the resolved source so the message
        can say whether the SRT was user-selected or an automatic fallback.
        """
        subs_dir = song_path.parent / "subtitles"
        for name in (f"{song_path.stem}.en.srt", f"{song_path.stem}.srt"):
            candidate = subs_dir / name
            if candidate.is_file() and not is_generated(candidate):
                return candidate
        return None
