"""Unit tests for pikaraoke.pipeline.stages.lyrics_fetch — LyricsFetchStage."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pikaraoke.lib.genius import (
    GeniusClient,
    GeniusSong,
    GeniusUnavailable,
    delete_choice,
    read_choice,
    write_choice,
)
from pikaraoke.lib.srt_provenance import mark_generated
from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.context import PickNeeded, StageContext
from pikaraoke.pipeline.stages.lyrics_fetch import LyricsFetchStage

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_ctx(
    song_path: Path,
    tmp_dir: Path,
    artifacts: dict | None = None,
) -> StageContext:
    """Create a minimal StageContext for testing."""
    return StageContext(
        song_path=song_path,
        tmp_dir=tmp_dir,
        config=PipelineConfig(),
        artifacts=artifacts if artifacts is not None else {},
    )


@pytest.fixture(autouse=True)
def _no_lrclib_network(monkeypatch):
    """``PipelineConfig.lrclib_fill`` defaults on, so any Branch-A test that
    doesn't explicitly exercise LRCLIB must not hit the network. Tests
    covering the LRCLIB resolve itself patch ``lrclib.ensure_lrc`` directly,
    which supersedes this."""
    monkeypatch.setattr("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.search", lambda *a, **k: [])


# ---------------------------------------------------------------------------
# _video_id
# ---------------------------------------------------------------------------


class TestExtractYtId:
    def test_pikaraoke_format(self):
        result = LyricsFetchStage._video_id(Path("/songs/Artist - Song---dQw4w9WgXcQ.mp4"))
        assert result == "dQw4w9WgXcQ"

    def test_ytdlp_bracket_format(self):
        result = LyricsFetchStage._video_id(Path("/songs/Artist - Song [dQw4w9WgXcQ].mp4"))
        assert result == "dQw4w9WgXcQ"

    @pytest.mark.parametrize("stem", ["Song---BV1Jj411c7zG", "Song---BV1Jj411c7zG_p2"])
    def test_a_bilibili_id(self, stem):
        assert LyricsFetchStage._video_id(Path(f"/songs/{stem}.mp4")) == stem.split("---")[1]

    def test_no_id_returns_none(self):
        result = LyricsFetchStage._video_id(Path("/songs/Just A Song.mp4"))
        assert result is None


# ---------------------------------------------------------------------------
# _find_srt
# ---------------------------------------------------------------------------


class TestFindSrt:
    def test_prefers_en_srt(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---abc123.en.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n")
        (subs / "Song---abc123.srt").write_text("fallback")

        result = LyricsFetchStage._find_srt(song)
        assert result == subs / "Song---abc123.en.srt"

    def test_falls_back_to_plain_srt(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---abc123.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n")

        result = LyricsFetchStage._find_srt(song)
        assert result == subs / "Song---abc123.srt"

    def test_returns_none_when_no_srt(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        result = LyricsFetchStage._find_srt(song)
        assert result is None

    def test_returns_none_when_subtitles_dir_missing(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        result = LyricsFetchStage._find_srt(song)
        assert result is None

    def test_marked_generated_srt_returns_none(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        subs = tmp_path / "subtitles"
        subs.mkdir()
        srt_path = subs / "Song---abc123.srt"
        srt_path.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n")
        mark_generated(srt_path)

        result = LyricsFetchStage._find_srt(song)
        assert result is None

    def test_marked_generated_srt_with_real_en_srt_prefers_en_srt(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---abc123.en.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n")
        srt_path = subs / "Song---abc123.srt"
        srt_path.write_text("1\n00:00:01,000 --> 00:00:02,000\nGenerated\n")
        mark_generated(srt_path)

        result = LyricsFetchStage._find_srt(song)
        assert result == subs / "Song---abc123.en.srt"


# ---------------------------------------------------------------------------
# Branch (a): Genius selection
# ---------------------------------------------------------------------------


class TestBranchAGeniusSelection:
    """Genius selection → fetch lyrics → write lyrics.txt → set artifacts."""

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_selection_sets_lyrics_path(self, mock_gtd, tmp_path):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)

        genius = MagicMock(spec=GeniusClient)
        genius.fetch_song.return_value = GeniusSong(
            text="[Verse 1]\nHello world\n", title="Hello", artist="World"
        )

        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        # Write a choice file
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})

        ctx = _make_ctx(song_path, job_tmp)
        stage = LyricsFetchStage(genius, PipelineConfig())
        stage.run(ctx)

        assert ctx.artifacts["lyrics_path"] == job_tmp / "lyrics.txt"
        assert ctx.artifacts["lyrics_origin"] == "genius"
        assert (job_tmp / "lyrics.txt").read_text() == "[Verse 1]\nHello world\n"

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_selection_stashes_identity(self, mock_gtd, tmp_path):
        """The chosen Genius id/title/artist is stashed for the debug bundle."""
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)

        genius = MagicMock(spec=GeniusClient)
        genius.fetch_song.return_value = GeniusSong(text="lyrics", title="Hello", artist="World")

        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})

        ctx = _make_ctx(song_path, job_tmp)
        LyricsFetchStage(genius, PipelineConfig()).run(ctx)

        assert ctx.artifacts["genius"] == {"id": 456, "title": "Hello", "artist": "World"}

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_selection_keeps_the_choice_for_a_retry(self, mock_gtd, tmp_path):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)

        genius = MagicMock(spec=GeniusClient)
        genius.fetch_song.return_value = GeniusSong(text="lyrics", title="t", artist="a")

        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})

        ctx = _make_ctx(song_path, job_tmp)
        stage = LyricsFetchStage(genius, PipelineConfig())
        stage.run(ctx)

        # Kept: a later stage can still fail, and its retry needs the pick
        assert read_choice("dQw4w9WgXcQ") is not None

    def _genius_down_with_caption(
        self, mock_gtd, tmp_path, caption_words: int, duration_s: float | None = 60.0
    ):
        """Genius is down for a picked song with a one-cue caption; ``duration_s`` None leaves
        the length to the probe."""
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)

        genius = MagicMock(spec=GeniusClient)
        genius.fetch_song.side_effect = GeniusUnavailable("API error")

        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        subs = tmp_path / "subtitles"
        subs.mkdir()
        caption = subs / "Song---dQw4w9WgXcQ.en.srt"
        words = " ".join(["la"] * caption_words)
        caption.write_text(f"1\n00:00:01,000 --> 00:00:30,000\n{words}\n")

        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})

        artifacts = {} if duration_s is None else {"media_duration_s": duration_s}
        ctx = _make_ctx(song_path, job_tmp, artifacts=artifacts)
        return ctx, LyricsFetchStage(genius, PipelineConfig()), caption

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_failure_falls_through_to_srt(self, mock_gtd, tmp_path):
        """Genius fetch failure → falls through to a caption long enough to be lyrics, keeps
        the choice."""
        ctx, stage, caption = self._genius_down_with_caption(mock_gtd, tmp_path, 20)

        stage.run(ctx)

        assert ctx.artifacts["lyrics_origin"] == "srt"
        assert ctx.artifacts["lyrics_path"] == caption
        # Choice file preserved for retry
        assert read_choice("dQw4w9WgXcQ") is not None

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_failure_with_a_sparse_srt_fails_for_a_retry(self, mock_gtd, tmp_path):
        """A caption too sparse to be lyrics is not timed in place of the Genius pick."""
        ctx, stage, caption = self._genius_down_with_caption(mock_gtd, tmp_path, 1)

        with pytest.raises(RuntimeError, match="Retry when Genius answers"):
            stage.run(ctx)

        assert "lyrics_path" not in ctx.artifacts
        assert read_choice("dQw4w9WgXcQ") is not None
        assert caption.is_file()

    @patch("pikaraoke.pipeline.stages.lyrics_fetch.probe_duration", return_value=None)
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_failure_with_an_unmeasurable_srt_still_falls_through(
        self, mock_gtd, _mock_probe, tmp_path
    ):
        """With no song length the gate can't measure the caption, so it is timed as before."""
        ctx, stage, caption = self._genius_down_with_caption(mock_gtd, tmp_path, 1, None)

        stage.run(ctx)

        assert ctx.artifacts["lyrics_origin"] == "srt"
        assert ctx.artifacts["lyrics_path"] == caption
        assert read_choice("dQw4w9WgXcQ") is not None

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_failure_with_no_srt_fails_for_a_retry_and_keeps_the_pick(
        self, mock_gtd, tmp_path
    ):
        """Genius failure + no caption → the job fails (the pick was made), never a transcription."""
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)

        genius = MagicMock(spec=GeniusClient)
        genius.fetch_song.side_effect = GeniusUnavailable("API error")

        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})

        ctx = _make_ctx(song_path, job_tmp)
        stage = LyricsFetchStage(genius, PipelineConfig())
        with pytest.raises(RuntimeError, match="Retry when Genius answers"):
            stage.run(ctx)

        assert read_choice("dQw4w9WgXcQ") is not None


# ---------------------------------------------------------------------------
# Branch (a): YouTube ASR third source (reuse-on-disk only)
# ---------------------------------------------------------------------------


def _asr_json3(*words):
    """Minimal word-level json3: first word at the event start, the rest
    offset — every word a word-level seg (high word-seg fraction)."""
    segs = [
        {"utf8": w} if i == 0 else {"utf8": f" {w}", "tOffsetMs": i * 500}
        for i, w in enumerate(words)
    ]
    return json.dumps({"events": [{"tStartMs": 0, "segs": segs}]})


class TestBranchAYtasr:
    """Genius branch: adopt an on-disk YouTube ASR caption as the joint 3rd
    source. Reuse-on-disk only — the live pipeline never fetches."""

    def _genius(self, title="Hello World", artist="The Band"):
        g = MagicMock(spec=GeniusClient)
        g.fetch_song.return_value = GeniusSong(text="Hello world", title=title, artist=artist)
        return g

    def _run(self, tmp_path, mock_gtd, *, asr_text=None):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        if asr_text is not None:
            subs = song_path.parent / "subtitles"
            subs.mkdir(exist_ok=True)
            (subs / "Song---dQw4w9WgXcQ.en.asr.json3").write_text(asr_text, encoding="utf-8")
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})
        ctx = _make_ctx(song_path, job_tmp)
        LyricsFetchStage(self._genius(), PipelineConfig()).run(ctx)
        return ctx

    @patch("pikaraoke.lib.ytasr.probe_duration", return_value=120.0)
    @patch("pikaraoke.pipeline.stages.lyrics_fetch.ytasr.is_usable", return_value=True)
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_adopts_on_disk_caption(self, mock_gtd, _usable, _probe, tmp_path):
        ctx = self._run(
            tmp_path, mock_gtd, asr_text=_asr_json3("hello", "world", "goodbye", "world")
        )
        ref = ctx.artifacts["ytasr"]
        assert ref["asr_file"] == "subtitles/Song---dQw4w9WgXcQ.en.asr.json3"
        assert ref["n_words"] == 4
        assert ref["wpm"] == 2.0  # 4 words / (120 / 60) minutes
        assert ctx.artifacts["media_duration_s"] == 120.0

    @patch("pikaraoke.lib.ytasr.probe_duration", return_value=120.0)
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_absent_caption_stashes_nothing(self, mock_gtd, _probe, tmp_path):
        # No download-time fetch here (reuse-on-disk only) → no artifact.
        ctx = self._run(tmp_path, mock_gtd, asr_text=None)
        assert "ytasr" not in ctx.artifacts
        assert ctx.artifacts["lyrics_origin"] == "genius"

    @patch("pikaraoke.lib.ytasr.probe_duration", return_value=120.0)
    @patch("pikaraoke.pipeline.stages.lyrics_fetch.ytasr.is_usable", return_value=False)
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_gated_out_caption_stashes_nothing(self, mock_gtd, _usable, _probe, tmp_path):
        ctx = self._run(tmp_path, mock_gtd, asr_text=_asr_json3("a", "b"))
        assert "ytasr" not in ctx.artifacts
        assert ctx.artifacts["lyrics_origin"] == "genius"

    @patch("pikaraoke.lib.ytasr.probe_duration", return_value=120.0)
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_unparseable_caption_never_fails_stage(self, mock_gtd, _probe, tmp_path):
        ctx = self._run(tmp_path, mock_gtd, asr_text="{ not valid json")
        assert "ytasr" not in ctx.artifacts
        assert ctx.artifacts["lyrics_origin"] == "genius"


# ---------------------------------------------------------------------------
# Branch (a): LRCLIB gated-fill source (E1)
# ---------------------------------------------------------------------------


class TestBranchALrclib:
    """Genius branch: fetch an LRCLIB synced variant for the E1 gated-fill
    path (``lyrics/<stem>.lrc``). Reuse-on-disk first, else
    fetch+select+persist; a miss or a disabled knob never blocks the stage."""

    def _genius(self, title="Hello World", artist="The Band", text="Hello world\n"):
        g = MagicMock(spec=GeniusClient)
        g.fetch_song.return_value = GeniusSong(text=text, title=title, artist=artist)
        return g

    def _ctx(self, tmp_path, mock_gtd):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})
        # Pre-seed the duration so _resolve_lrclib never falls to a real
        # probe_duration() call against the touched (non-media) fixture file.
        ctx = _make_ctx(song_path, job_tmp, artifacts={"media_duration_s": 200.0})
        return ctx, song_path

    def _lrc_path(self, song_path: Path) -> Path:
        return song_path.parent / "lyrics" / f"{song_path.stem}.lrc"

    @patch("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.search")
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_synced_candidate_is_persisted_with_provenance(self, mock_gtd, mock_search, tmp_path):
        mock_search.return_value = [
            {
                "id": 1,
                "trackName": "Hello World",
                "artistName": "The Band",
                "duration": 200.0,
                "syncedLyrics": "[00:01.00]Hello world\n",
            }
        ]
        ctx, song_path = self._ctx(tmp_path, mock_gtd)

        LyricsFetchStage(self._genius(), PipelineConfig()).run(ctx)

        lrc_path = self._lrc_path(song_path)
        assert lrc_path.is_file()
        text = lrc_path.read_text(encoding="utf-8")
        assert "[ti:Hello World]" in text
        assert "[ar:The Band]" in text
        assert "[lrclib_id:1]" in text

    @patch("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.search")
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_on_disk_lrc_skips_search(self, mock_gtd, mock_search, tmp_path):
        ctx, song_path = self._ctx(tmp_path, mock_gtd)
        lrc_path = self._lrc_path(song_path)
        lrc_path.parent.mkdir(parents=True)
        lrc_path.write_text("[00:01.00]cached\n", encoding="utf-8")

        LyricsFetchStage(self._genius(), PipelineConfig()).run(ctx)

        mock_search.assert_not_called()
        assert lrc_path.read_text(encoding="utf-8") == "[00:01.00]cached\n"

    @pytest.mark.parametrize(
        "content, logged, not_logged",
        [
            ("[lrclib_skipped:1]\n", "skipped by the admin's choice", "available for fill"),
            ("[00:01.00]cached\n", "available for fill", "skipped by the admin's choice"),
            ("[00:01.00]caf\udce9\n", "can't be read", "available for fill"),
        ],
        ids=["skip_marker", "real_lrc", "unreadable"],
    )
    @patch("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.search")
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_log_names_a_skip_marker_as_a_skip(
        self, mock_gtd, mock_search, tmp_path, caplog, content, logged, not_logged
    ):
        ctx, song_path = self._ctx(tmp_path, mock_gtd)
        lrc_path = self._lrc_path(song_path)
        lrc_path.parent.mkdir(parents=True)
        lrc_path.write_bytes(content.encode("utf-8", errors="surrogateescape"))

        with caplog.at_level("INFO", logger="pikaraoke.pipeline.stages.lyrics_fetch"):
            LyricsFetchStage(self._genius(), PipelineConfig()).run(ctx)

        lrclib_lines = [
            r.getMessage() for r in caplog.records if r.getMessage().startswith("LRCLIB:")
        ]
        assert any(logged in line and lrc_path.name in line for line in lrclib_lines)
        assert not any(not_logged in line for line in lrclib_lines)

    @patch("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.search")
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_search_failure_writes_no_file_and_completes(self, mock_gtd, mock_search, tmp_path):
        mock_search.return_value = []  # lrclib.search's own contract: [] on failure
        ctx, song_path = self._ctx(tmp_path, mock_gtd)

        LyricsFetchStage(self._genius(), PipelineConfig()).run(ctx)

        assert not self._lrc_path(song_path).exists()
        assert ctx.artifacts["lyrics_origin"] == "genius"

    @patch("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.search")
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_knob_off_skips_resolve_entirely(self, mock_gtd, mock_search, tmp_path):
        ctx, song_path = self._ctx(tmp_path, mock_gtd)

        LyricsFetchStage(self._genius(), PipelineConfig(lrclib_fill=False)).run(ctx)

        mock_search.assert_not_called()
        assert not self._lrc_path(song_path).parent.exists()

    @patch("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.search")
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_genius_fetch_failure_never_attempts_lrclib(self, mock_gtd, mock_search, tmp_path):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)
        genius = MagicMock(spec=GeniusClient)
        genius.fetch_song.side_effect = GeniusUnavailable("API error")
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})
        ctx = _make_ctx(song_path, job_tmp)

        with pytest.raises(RuntimeError):
            LyricsFetchStage(genius, PipelineConfig()).run(ctx)

        mock_search.assert_not_called()

    @patch("pikaraoke.pipeline.stages.lyrics_fetch.probe_duration", return_value=150.0)
    @patch("pikaraoke.pipeline.stages.lyrics_fetch.lrclib.ensure_lrc", return_value=None)
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_probes_duration_when_not_yet_cached(self, mock_gtd, mock_ensure, _probe, tmp_path):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "genius_id": 456})
        ctx = _make_ctx(song_path, job_tmp)  # no pre-seeded media_duration_s

        LyricsFetchStage(self._genius(), PipelineConfig()).run(ctx)

        mock_ensure.assert_called_once_with(
            song_path, "Hello World", "The Band", ["Hello world"], 150.0
        )
        assert ctx.artifacts["media_duration_s"] == 150.0


# ---------------------------------------------------------------------------
# Branch (b): explicit caption selection, and an old raw choice
# ---------------------------------------------------------------------------


class TestBranchBCaptionSelection:
    """A caption pick uses the caption; a missing one, or an old ``raw`` choice, is a pick."""

    @pytest.fixture
    def stage_parts(self, tmp_path):
        with patch("pikaraoke.lib.genius.get_temp_directory") as gtd:
            gtd.return_value = str(tmp_path / "temp")
            (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)
            song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
            song_path.touch()
            job_tmp = tmp_path / "job_tmp"
            job_tmp.mkdir()
            yield song_path, job_tmp, LyricsFetchStage(
                MagicMock(spec=GeniusClient), PipelineConfig()
            )

    def test_a_caption_pick_uses_the_caption_and_keeps_the_choice_for_a_retry(
        self, stage_parts, tmp_path
    ):
        song_path, job_tmp, stage = stage_parts
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---dQw4w9WgXcQ.en.srt").write_text("srt content")
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "mode": "srt"})
        ctx = _make_ctx(song_path, job_tmp)

        stage.run(ctx)

        assert ctx.artifacts["lyrics_path"] == subs / "Song---dQw4w9WgXcQ.en.srt"
        assert ctx.artifacts["lyrics_origin"] == "srt"
        assert read_choice("dQw4w9WgXcQ") is not None

    def test_a_caption_pick_whose_caption_is_gone_lists_the_song_for_a_pick(self, stage_parts):
        song_path, job_tmp, stage = stage_parts
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "mode": "srt"})
        ctx = _make_ctx(song_path, job_tmp)

        with pytest.raises(PickNeeded) as stopped:
            stage.run(ctx)

        assert stopped.value.reason == "no_caption"
        assert read_choice("dQw4w9WgXcQ") is None

    def test_an_old_raw_choice_is_read_as_no_choice(self, stage_parts):
        song_path, job_tmp, stage = stage_parts
        write_choice("dQw4w9WgXcQ", {"yt_id": "dQw4w9WgXcQ", "mode": "raw"})
        ctx = _make_ctx(song_path, job_tmp)

        with pytest.raises(PickNeeded) as stopped:
            stage.run(ctx)

        assert stopped.value.reason == "no_caption"
        assert "lyrics_path" not in ctx.artifacts or ctx.artifacts["lyrics_path"] is None


# ---------------------------------------------------------------------------
# Branch (c): SRT fallback (no choice file)
# ---------------------------------------------------------------------------


class TestBranchCSrtFallback:
    """No choice file → look for SRT → or list the song for a pick."""

    def test_srt_exists_sets_path(self, tmp_path):
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---dQw4w9WgXcQ.en.srt").write_text("srt content")

        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        ctx = _make_ctx(song_path, job_tmp)
        stage = LyricsFetchStage(genius, PipelineConfig())
        stage.run(ctx)

        assert ctx.artifacts["lyrics_path"] == subs / "Song---dQw4w9WgXcQ.en.srt"
        assert ctx.artifacts["lyrics_origin"] == "srt"

    def test_no_srt_lists_the_song_for_a_pick_and_never_transcribes(self, tmp_path):
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        ctx = _make_ctx(song_path, job_tmp)
        stage = LyricsFetchStage(genius, PipelineConfig())
        with pytest.raises(PickNeeded) as stopped:
            stage.run(ctx)

        assert stopped.value.reason == "no_caption"

    def test_plain_srt_fallback(self, tmp_path):
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "Song---abc1234567.mp4"
        song_path.touch()
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---abc1234567.srt").write_text("srt content")

        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        ctx = _make_ctx(song_path, job_tmp)
        stage = LyricsFetchStage(genius, PipelineConfig())
        stage.run(ctx)

        assert ctx.artifacts["lyrics_path"] == subs / "Song---abc1234567.srt"
        assert ctx.artifacts["lyrics_origin"] == "srt"


# ---------------------------------------------------------------------------
# Short-circuit: test override (DD5)
# ---------------------------------------------------------------------------


class TestShortCircuitOverride:
    """When ctx.artifacts['lyrics_path'] is pre-populated (not None), stage
    must short-circuit and NOT override (Design Decision 5)."""

    def test_pre_populated_lyrics_path_is_respected(self, tmp_path):
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "Song---abc1234567.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        override_path = Path("/override/lyrics.txt")
        ctx = _make_ctx(song_path, job_tmp, artifacts={"lyrics_path": override_path})

        stage = LyricsFetchStage(genius, PipelineConfig())
        stage.run(ctx)

        assert ctx.artifacts["lyrics_path"] == override_path
        assert ctx.artifacts["lyrics_origin"] == "override"
        # Genius client should NOT have been called
        genius.fetch_song.assert_not_called()

    def test_none_lyrics_path_is_not_short_circuit(self, tmp_path):
        """orchestrator sets lyrics_path=None before stage runs — must NOT
        short-circuit (DD5: check 'is not None', not 'in')."""
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "Song---abc1234567.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        ctx = _make_ctx(song_path, job_tmp, artifacts={"lyrics_path": None})

        stage = LyricsFetchStage(genius, PipelineConfig())
        with pytest.raises(PickNeeded):  # proceeds to branch (c): no caption, so a pick
            stage.run(ctx)

    def test_override_without_existing_origin_gets_default(self, tmp_path):
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "Song.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        ctx = _make_ctx(song_path, job_tmp, artifacts={"lyrics_path": Path("/x.txt")})
        stage = LyricsFetchStage(genius, PipelineConfig())
        stage.run(ctx)

        assert ctx.artifacts["lyrics_origin"] == "override"

    def test_override_with_existing_origin_preserves_it(self, tmp_path):
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "Song.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        ctx = _make_ctx(
            song_path,
            job_tmp,
            artifacts={"lyrics_path": Path("/x.txt"), "lyrics_origin": "test"},
        )
        stage = LyricsFetchStage(genius, PipelineConfig())
        stage.run(ctx)

        assert ctx.artifacts["lyrics_origin"] == "test"


# ---------------------------------------------------------------------------
# No YouTube ID in filename
# ---------------------------------------------------------------------------


class TestNoYouTubeId:
    """Manually-added library files with no yt_id → no choice lookup."""

    def test_no_yt_id_goes_to_srt_fallback_then_a_pick(self, tmp_path):
        genius = MagicMock(spec=GeniusClient)
        song_path = tmp_path / "My Song.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()

        ctx = _make_ctx(song_path, job_tmp)
        stage = LyricsFetchStage(genius, PipelineConfig())
        with pytest.raises(PickNeeded):
            stage.run(ctx)


# ---------------------------------------------------------------------------
# Chinese songs: the language and the Genius-only rule
# ---------------------------------------------------------------------------

CHINESE_LYRICS = "[Verse 1]\n故事的小黃花\n從出生那年就飄著\n童年的盪鞦韆\n隨記憶一直晃到現在\n"


class TestChineseSongs:
    """A language set means Genius lyrics or a pick; Chinese Genius lyrics need a language."""

    def _run(self, tmp_path, mock_gtd, *, choice, language, text=CHINESE_LYRICS, genius=None):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()
        if choice is not None:
            write_choice("dQw4w9WgXcQ", dict(choice))
        if genius is None:
            genius = MagicMock(spec=GeniusClient)
            genius.fetch_song.return_value = GeniusSong(text=text, title="晴天", artist="周杰倫")
        ctx = _make_ctx(song_path, job_tmp, {"language": language})
        LyricsFetchStage(genius, PipelineConfig()).run(ctx)
        return ctx

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_a_genius_pick_and_a_language_go_on(self, mock_gtd, tmp_path):
        ctx = self._run(tmp_path, mock_gtd, choice={"genius_id": 1}, language="zh")
        assert ctx.artifacts["lyrics_origin"] == "genius"

    @pytest.mark.parametrize(
        "choice", [None, {"mode": "raw"}, {"mode": "srt"}], ids=["none", "raw", "srt"]
    )
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_a_language_without_a_genius_pick_needs_a_pick(self, mock_gtd, tmp_path, choice):
        with pytest.raises(PickNeeded):
            self._run(tmp_path, mock_gtd, choice=choice, language="yue")
        if choice is not None:
            assert read_choice("dQw4w9WgXcQ") is not None

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_a_failed_genius_fetch_with_a_language_fails_to_be_retried_and_keeps_the_choice(
        self, mock_gtd, tmp_path
    ):
        """Both picks are made, so the song fails with a Retry rather than asking for them."""
        genius = MagicMock(spec=GeniusClient)
        genius.fetch_song.side_effect = GeniusUnavailable("down")
        with pytest.raises(RuntimeError, match="Retry when Genius answers") as raised:
            self._run(tmp_path, mock_gtd, choice={"genius_id": 1}, language="zh", genius=genius)
        assert not isinstance(raised.value, PickNeeded)
        assert read_choice("dQw4w9WgXcQ") == {"genius_id": 1, "yt_id": "dQw4w9WgXcQ"}

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_chinese_genius_lyrics_without_a_language_need_a_pick_and_keep_the_choice(
        self, mock_gtd, tmp_path
    ):
        with pytest.raises(PickNeeded):
            self._run(tmp_path, mock_gtd, choice={"genius_id": 1}, language=None)
        assert read_choice("dQw4w9WgXcQ") is not None

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_english_genius_lyrics_without_a_language_go_on(self, mock_gtd, tmp_path):
        ctx = self._run(
            tmp_path, mock_gtd, choice={"genius_id": 1}, language=None, text="Hello world\n"
        )
        assert ctx.artifacts["lyrics_origin"] == "genius"
        assert read_choice("dQw4w9WgXcQ") is not None


class TestBranchALrclibLyrics:
    """A Chinese song's LRCLIB lyrics pick becomes its custom lyric sheet, with the record's id."""

    RECORD = {"id": 812, "trackName": "獻世", "plainLyrics": "我沒有膽掛念\n你沒有心見面\n"}

    def _run(self, tmp_path, mock_gtd, monkeypatch, *, record, language="zh"):
        mock_gtd.return_value = str(tmp_path / "temp")
        (tmp_path / "temp" / "lyric_choices").mkdir(parents=True, exist_ok=True)
        song_path = tmp_path / "Song---dQw4w9WgXcQ.mp4"
        song_path.touch()
        job_tmp = tmp_path / "job_tmp"
        job_tmp.mkdir()
        write_choice("dQw4w9WgXcQ", {"lrclib_id": 812, "language": "zh"})
        fetched = self.fetched = []
        monkeypatch.setattr(
            "pikaraoke.pipeline.stages.lyrics_fetch.lrclib.get_record",
            lambda record_id: fetched.append(record_id) or record,
        )
        genius = MagicMock(spec=GeniusClient)
        ctx = _make_ctx(song_path, job_tmp, {"language": language})
        LyricsFetchStage(genius, PipelineConfig()).run(ctx)
        genius.fetch_song.assert_not_called()
        return ctx

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_the_records_text_is_saved_as_the_custom_sheet_with_its_id(
        self, mock_gtd, tmp_path, monkeypatch
    ):
        ctx = self._run(tmp_path, mock_gtd, monkeypatch, record=self.RECORD)

        sheet = tmp_path / "lyrics" / "Song---dQw4w9WgXcQ.custom.txt"
        assert sheet.read_text(encoding="utf-8") == "我沒有膽掛念\n你沒有心見面\n"
        assert ctx.artifacts["lyrics_path"] == sheet
        assert ctx.artifacts["lyrics_origin"] == "custom"
        assert ctx.artifacts["lrclib_lyrics"] == {"id": 812, "edited": False}
        assert self.fetched == [812]
        assert read_choice("dQw4w9WgXcQ") is not None  # a finished run drops it, not the stage

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_a_synced_only_record_gives_its_text_without_stamps(
        self, mock_gtd, tmp_path, monkeypatch
    ):
        record = {"id": 812, "syncedLyrics": "[00:01.00]我沒有膽掛念\n[00:05.00]你沒有心見面\n"}

        ctx = self._run(tmp_path, mock_gtd, monkeypatch, record=record)

        assert ctx.artifacts["lyrics_path"].read_text(encoding="utf-8") == "我沒有膽掛念\n你沒有心見面\n"

    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_without_a_language_it_needs_a_pick_before_asking_lrclib_and_keeps_the_choice(
        self, mock_gtd, tmp_path, monkeypatch
    ):
        with pytest.raises(PickNeeded) as needed:
            self._run(tmp_path, mock_gtd, monkeypatch, record=self.RECORD, language=None)

        assert needed.value.reason == "chinese"
        assert self.fetched == []
        assert read_choice("dQw4w9WgXcQ")["lrclib_id"] == 812

    @pytest.mark.parametrize(
        "record",
        [None, {"id": 812, "instrumental": True, "plainLyrics": "x"}, {"id": 812}],
        ids=["gone-or-down", "instrumental", "no-text"],
    )
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_a_record_that_does_not_come_back_fails_to_be_retried_and_keeps_the_choice(
        self, mock_gtd, tmp_path, monkeypatch, record
    ):
        with pytest.raises(RuntimeError, match="Retry when LRCLIB answers") as raised:
            self._run(tmp_path, mock_gtd, monkeypatch, record=record)

        assert not isinstance(raised.value, PickNeeded)
        assert read_choice("dQw4w9WgXcQ")["lrclib_id"] == 812
        assert not (tmp_path / "lyrics").exists()

    @pytest.mark.parametrize(
        "text",
        ["[Chorus]\n[Verse 1]\n", "字" * 100_001],
        ids=["only-section-headers", "over-the-length-cap"],
    )
    @patch("pikaraoke.lib.genius.get_temp_directory")
    def test_a_record_the_custom_sheet_rule_refuses_fails_like_a_missing_one(
        self, mock_gtd, tmp_path, monkeypatch, text
    ):
        record = {"id": 812, "plainLyrics": text}

        with pytest.raises(RuntimeError, match="Retry when LRCLIB answers") as raised:
            self._run(tmp_path, mock_gtd, monkeypatch, record=record)

        assert not isinstance(raised.value, PickNeeded)
        assert read_choice("dQw4w9WgXcQ")["lrclib_id"] == 812
        assert not (tmp_path / "lyrics").exists()
