"""Unit tests for LyricAlignStage — lyrics loading, single-style ASS, joint route."""

import json
import re
import threading
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from pikaraoke.lib import chinese_models, lrclib
from pikaraoke.lib.alignment_capture import SCHEMA_VERSION, output_line_timings
from pikaraoke.lib.cue_align import SOURCE_REALIGN
from pikaraoke.lib.joint_match import match_words_to_lines_joint_with_stats
from pikaraoke.lib.library_regen import LRC_ORIGIN, MOVIE_ORIGIN
from pikaraoke.lib.lrc_auto_pick import UNCLAIMED, Entry
from pikaraoke.lib.lrc_auto_timing import (
    ERROR,
    NO_PICK,
    NO_RECORDS,
    PICKED,
    SEARCH_FAILED,
    AutoCheck,
)
from pikaraoke.lib.onset_snap import HOP_S, Stem
from pikaraoke.lib.srt_provenance import is_generated, mark_generated
from pikaraoke.lib.srt_slice_fit import FITS, REFUSED, SliceFit
from pikaraoke.lib.tv.fonts import KARAOKE_PLAYBACK_PX, W_BOLD
from pikaraoke.lib.tv.text_fit import text_width
from pikaraoke.lib.windowed_realign import merge_spans, replay_span
from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.context import CancelToken, PickNeeded, PipelineCancelled
from pikaraoke.pipeline.stages.lyric_align import LyricAlignStage, generate_ass
from pikaraoke.pipeline.workers.whisper_worker import AlignmentCancelledError

# ---------------------------------------------------------------------------
# _check_language: the last guard for a Chinese song
# ---------------------------------------------------------------------------


class TestCheckLanguage:
    CHINESE = ["故事的小黃花", "從出生那年就飄著", "童年的盪鞦韆"]

    @pytest.fixture
    def stage(self):
        return LyricAlignStage(whisper_worker=MagicMock(), config=PipelineConfig())

    def test_chinese_lines_and_a_language_are_timed_as_chinese(self, stage):
        assert stage._check_language("zh", self.CHINESE) is True

    def test_chinese_lines_with_no_language_need_a_pick(self, stage):
        with pytest.raises(PickNeeded):
            stage._check_language(None, self.CHINESE)

    def test_english_lines_go_on_with_or_without_a_language(self, stage, caplog):
        assert stage._check_language(None, ["Hello world"]) is False
        with caplog.at_level("INFO"):
            assert stage._check_language("zh", ["Hello world"]) is False
        assert "timing them the normal way" in caplog.text

    def test_japanese_lines_under_a_picked_language_take_the_normal_route(self, stage):
        assert stage._check_language("zh", ["夢を見ていた", "君の声が聞こえる"]) is False


class TestNoLyrics:
    def test_a_run_with_no_lyrics_stops_for_a_pick_and_never_transcribes(self, tmp_path):
        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["lyrics_path"] = None

        with pytest.raises(PickNeeded) as stopped:
            stage.run(ctx)

        assert stopped.value.reason == "no_caption"
        worker.transcribe_words.assert_not_called()
        worker.align_refine.assert_not_called()
        assert "lyric_method" not in ctx.artifacts

    def test_a_song_with_a_language_and_no_lyrics_stops_for_a_chinese_pick(self, tmp_path):
        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        ctx.artifacts.update(lyrics_path=None, language="yue")

        with pytest.raises(PickNeeded) as stopped:
            stage.run(ctx)

        assert stopped.value.reason == "chinese"
        worker.align_refine.assert_not_called()


# ---------------------------------------------------------------------------
# _load_lyrics
# ---------------------------------------------------------------------------


class TestLoadLyrics:
    """Tests for _load_lyrics returning (display_lines, align_lines, cue_spans)."""

    @pytest.fixture
    def stage(self):
        return LyricAlignStage(
            whisper_worker=MagicMock(),
            config=PipelineConfig(),
        )

    def test_srt_returns_lines(self, stage, tmp_path):
        srt_file = tmp_path / "test.srt"
        srt_file.write_text(
            "1\n00:00:01,000 --> 00:00:02,000\nHello\n"
            "\n2\n00:00:02,000 --> 00:00:03,000\nWorld\n",
            encoding="utf-8",
        )
        display, align, cues = stage._load_lyrics(srt_file)
        assert display == ["Hello", "World"]
        # SRT has no paren-strip distinction — display == align
        assert align == display
        assert cues == [(1.0, 2.0), (2.0, 3.0)]

    def test_srt_cleanup_strips_noise(self, stage, tmp_path):
        """SRT route runs each sub through clean_srt_line: musical
        notes, HTML tags, bracketed/paren stage directions, and 2-line
        wraps all vanish; entries that become empty are dropped."""
        srt_file = tmp_path / "test.srt"
        srt_file.write_text(
            "1\n00:00:01,000 --> 00:00:02,000\n(gentle music)\n"
            "\n2\n00:00:02,000 --> 00:00:03,000\n<i>♪ Hello\nworld ♪</i>\n"
            "\n3\n00:00:03,000 --> 00:00:04,000\n[together]\n♪ Beauty and the beast ♪\n",
            encoding="utf-8",
        )
        display, align, cues = stage._load_lyrics(srt_file)
        assert display == ["Hello world", "Beauty and the beast"]
        assert align == display
        # Cue spans stay parallel to the *kept* lines: the dropped
        # (gentle music) entry takes its timing with it.
        assert cues == [(2.0, 3.0), (3.0, 4.0)]

    def test_plain_txt(self, stage, tmp_path):
        txt_file = tmp_path / "lyrics.txt"
        txt_file.write_text("Just some lyrics\nNo headers here\n", encoding="utf-8")
        display, align, cues = stage._load_lyrics(txt_file)
        assert display == ["Just some lyrics", "No headers here"]
        assert align == display
        assert cues is None

    def test_txt_keeps_inline_paren_contents_for_align(self, stage, tmp_path):
        """Bracket chars stripped from align text, but enclosed words
        kept — those backing vocals are sung in the audio."""
        txt_file = tmp_path / "lyrics.txt"
        txt_file.write_text("(I can't help) Falling in love\n", encoding="utf-8")
        display, align, cues = stage._load_lyrics(txt_file)
        assert display == ["(I can't help) Falling in love"]
        assert align == ["I can't help Falling in love"]
        assert cues is None

    def test_txt_skips_blank_and_bracket_lines(self, stage, tmp_path):
        txt_file = tmp_path / "lyrics.txt"
        txt_file.write_text(
            "[Verse]\n\nFirst line\n[Chorus]\nSecond line\n",
            encoding="utf-8",
        )
        display, align, cues = stage._load_lyrics(txt_file)
        assert display == ["First line", "Second line"]
        assert cues is None


# ---------------------------------------------------------------------------
# _should_write_srt
# ---------------------------------------------------------------------------


class TestShouldWriteSrt:
    """Skip SRT generation when yt-dlp already provided one."""

    def test_no_existing_srt_returns_true(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        song.touch()
        assert LyricAlignStage._should_write_srt(song) is True

    def test_existing_en_srt_returns_false(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        song.touch()
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---abc123.en.srt").write_text("existing")
        assert LyricAlignStage._should_write_srt(song) is False

    def test_existing_plain_srt_returns_false(self, tmp_path):
        song = tmp_path / "Song---abc123.mp4"
        song.touch()
        subs = tmp_path / "subtitles"
        subs.mkdir()
        (subs / "Song---abc123.srt").write_text("existing")
        assert LyricAlignStage._should_write_srt(song) is False

    def test_marked_generated_srt_returns_true(self, tmp_path):
        # The only on-disk SRT is the pipeline's own prior output (marked),
        # not a real caption — a regen must refresh it, not skip.
        song = tmp_path / "Song---abc123.mp4"
        song.touch()
        subs = tmp_path / "subtitles"
        subs.mkdir()
        srt_path = subs / "Song---abc123.srt"
        srt_path.write_text("existing")
        mark_generated(srt_path)
        assert LyricAlignStage._should_write_srt(song) is True


# ---------------------------------------------------------------------------
# _generate_ass — single Karaoke style
# ---------------------------------------------------------------------------


class TestGenerateAss:
    @pytest.fixture
    def stage(self):
        return LyricAlignStage(
            whisper_worker=MagicMock(),
            config=PipelineConfig(),
        )

    def test_single_karaoke_style(self, stage):
        line_objects = [
            {
                "text": "Hello",
                "words": [{"word": "Hello", "start": 0.0, "end": 1.0}],
            }
        ]
        ass = stage._generate_ass(line_objects)
        assert "Style: Karaoke," in ass
        assert "Dialogue:" in ass
        # No per-speaker or ensemble styles should ever appear.
        assert "Karaoke_" not in ass

    def test_empty_words_line_skipped(self, stage):
        line_objects = [
            {"text": "Empty", "words": []},
            {
                "text": "Real",
                "words": [{"word": "Real", "start": 0.0, "end": 1.0}],
            },
        ]
        ass = stage._generate_ass(line_objects)
        # Only one Dialogue event (the line with words).
        assert ass.count("Dialogue:") == 1


class TestGenerateAssChinese:
    @pytest.fixture
    def cfg(self):
        return PipelineConfig()

    @staticmethod
    def _line(words, cjk=True):
        return {"text": "", "words": words, "cjk": cjk}

    @staticmethod
    def _body(ass):
        return ass.split("Dialogue:")[1].split("Karaoke,,0,0,0,,", 1)[1].rstrip("\n")

    def test_no_added_spaces_and_no_floor(self, cfg):
        words = [
            {"word": "\u6211", "start": 10.00, "end": 10.04},
            {"word": "\u4f60, ", "start": 10.04, "end": 10.50},
        ]
        body = self._body(generate_ass([self._line(words)], cfg))
        assert body == "{\\k80}{\\kf4}\u6211{\\kf46}\u4f60, "

    def test_sweeps_sum_to_rounded_line_span(self, cfg):
        starts = [0.0, 0.333, 0.667, 1.001, 1.334]
        words = [
            {"word": "\u5b57", "start": a, "end": b} for a, b in zip(starts, starts[1:] + [1.6])
        ]
        body = self._body(generate_ass([self._line(words)], cfg))
        sweeps = [int(x) for x in re.findall(r"\\kf(\d+)", body)]
        assert sum(sweeps) == round(1.6 * 100) - round(0.0 * 100)

    def test_long_line_shrinks_to_one_row(self, cfg):
        words = [{"word": "\u5b57", "start": i * 0.2, "end": (i + 1) * 0.2} for i in range(40)]
        body = self._body(generate_ass([self._line(words)], cfg))
        width = text_width("\u5b57" * 40, KARAOKE_PLAYBACK_PX, W_BOLD)
        pct = int(100 * (1920 - cfg.margin_left - cfg.margin_right) // width)
        assert body.startswith(f"{{\\fscx{pct}\\fscy{pct}}}")
        assert pct < 100

    def test_short_line_not_scaled(self, cfg):
        words = [{"word": "\u5b57", "start": 1.0, "end": 1.2}]
        assert "fscx" not in generate_ass([self._line(words)], cfg)

    def test_english_line_keeps_spaces_floor_and_no_scale(self, cfg):
        words = [
            {"word": "hi", "start": 1.0, "end": 1.04},
            {"word": "you", "start": 1.04, "end": 1.5},
        ]
        body = self._body(generate_ass([self._line(words, cjk=False)], cfg))
        assert body == "{\\k80}{\\kf10}hi {\\kf46}you"


# ---------------------------------------------------------------------------
# Joint alignment route
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _no_ffprobe(monkeypatch):
    """The bundle write probes the video's length when no earlier stage did."""
    monkeypatch.setattr("pikaraoke.pipeline.stages.lyric_align.probe_duration", lambda _path: None)


def _make_stage_and_ctx(tmp_path, *, dereverb_yield_wpm=0.0, auto_lrc_timing=False):
    from pikaraoke.pipeline.context import StageContext

    cfg = PipelineConfig()
    # Off by default so the de-reverb gate never trips on fixtures with
    # tiny word counts; TestDereverbRetry opts in explicitly.
    cfg.dereverb_yield_wpm = dereverb_yield_wpm

    worker = MagicMock()
    worker.align_refine.return_value = [
        {"word": "hello", "start": 0.0, "end": 1.0},
        {"word": "world", "start": 1.0, "end": 2.0},
    ]
    worker.transcribe_words.return_value = [
        {"word": "hello", "start": 0.0, "end": 1.0},
        {"word": "world", "start": 1.0, "end": 2.0},
    ]

    stage = LyricAlignStage(
        whisper_worker=worker,
        config=cfg,
        stem_worker=MagicMock(),
        auto_lrc_timing=auto_lrc_timing,
    )

    song_path = tmp_path / "song.mp4"
    song_path.write_bytes(b"")
    vocal_wav = tmp_path / "song.vocals.wav"
    vocal_wav.write_bytes(b"")
    lyrics_path = tmp_path / "song.txt"
    lyrics_path.write_text("hello world\n", encoding="utf-8")

    tmp_dir = tmp_path / "tmp"
    tmp_dir.mkdir()

    ctx = StageContext(
        song_path=song_path,
        tmp_dir=tmp_dir,
        config=cfg,
        artifacts={"vocal_wav": vocal_wav, "lyrics_path": lyrics_path},
        cancel=None,
    )
    return stage, ctx, worker


def _pass_through_snap() -> MagicMock:
    """A ``snap_line_edges`` stand-in that returns its lines as given and records the call."""

    def snap(
        objs,
        _path,
        env=None,
        doubted_sources=None,
        heard_words=None,
        heard_timed_sources=None,
        samples=None,
    ):
        return objs, {}

    return MagicMock(side_effect=snap)


class TestJointRoute:
    """Alignment mode runs align_refine + transcribe(refine=False) →
    joint matcher; no escalation, no gating."""

    def test_joint_calls_align_refine_and_transcribe_words_without_refine(self, tmp_path):
        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        stage.run(ctx)
        worker.align_refine.assert_called_once()
        worker.transcribe_words.assert_called_once()
        # transcribe runs with refine=False under joint — saves a whole-song
        # refine pass we don't use on transcribe-won lines.
        call = worker.transcribe_words.call_args
        assert call.kwargs.get("refine") is False

    def test_joint_clean_song_lines_use_align_timings(self, tmp_path):
        # Align and transcribe agree everywhere → align wins on ties →
        # per-word timings should be the align ones (exactly the input).
        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        # The fixture's align_words and transcribe_words already match
        # the lyrics ("hello world") at [0-1, 1-2].
        stage.run(ctx)
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        assert ass_path.exists()

    def test_joint_misplaced_long_line_goes_to_transcribe(self, tmp_path):
        # Align places the lyrics at a wrong time; transcribe finds them at
        # the correct sung time. Joint matcher should adopt transcribe's
        # placement for the misplaced line.
        stage, ctx, worker = _make_stage_and_ctx(tmp_path)

        # Long line so the transcribe_match outscores the joint_alpha prior:
        # 8 tokens of lyrics. Align maps them all to 3-9s (wrong audio).
        # Transcribe finds the matching content at 15-19s.
        lyric_words = ["no", "worries", "for", "the", "rest", "of", "your", "days"]
        ctx.artifacts["lyrics_path"].write_text(" ".join(lyric_words) + "\n", encoding="utf-8")
        worker.align_refine.return_value = [
            {"word": w, "start": 3.0 + i * 0.5, "end": 3.0 + i * 0.5 + 0.4}
            for i, w in enumerate(lyric_words)
        ]
        # Transcribe heard the line correctly at 15-19s plus some noise at 3-9s.
        noise = [
            {"word": w, "start": 3.0 + i, "end": 3.5 + i}
            for i, w in enumerate(["zzz", "qqq", "vvv", "xxx", "yyy", "ttt"])
        ]
        sung = [
            {"word": w, "start": 15.0 + i * 0.5, "end": 15.0 + i * 0.5 + 0.4}
            for i, w in enumerate(lyric_words)
        ]
        worker.transcribe_words.return_value = noise + sung

        stage.run(ctx)
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        assert ass_path.exists()
        ass_text = ass_path.read_text(encoding="utf-8")
        # The dialogue line should be timed near 15s, not 3s — assert no
        # event starts in [3, 9].
        dialogue = [line for line in ass_text.splitlines() if line.startswith("Dialogue:")]
        assert len(dialogue) == 1
        # Dialogue: 0,H:MM:SS.cc,H:MM:SS.cc,...
        start_str = dialogue[0].split(",", 2)[1]
        h, m, s = start_str.split(":")
        start_secs = int(h) * 3600 + int(m) * 60 + float(s)
        assert start_secs >= 14.0, f"expected start near 15s; got {start_secs}"


class TestShowParensWiring:
    """A line's display text keeps its parentheses on the karaoke words; no time changes."""

    @staticmethod
    def _ass(tmp_path, lyrics: str) -> str:
        tmp_path.mkdir()
        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["lyrics_path"].write_text(lyrics, encoding="utf-8")
        words = [
            {"word": w, "start": 1.0 + 0.5 * i, "end": 1.4 + 0.5 * i}
            for i, w in enumerate(["I", "can't", "help", "Falling"])
        ]
        worker.align_refine.return_value = words
        worker.transcribe_words.return_value = words
        stage.run(ctx)
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        return ass_path.read_text(encoding="utf-8")

    def test_the_joint_route_shows_a_lines_parentheses_at_unchanged_times(self, tmp_path):
        with_parens = self._ass(tmp_path / "with", "(I can't help) Falling\n")
        bare = self._ass(tmp_path / "bare", "I can't help Falling\n")
        assert "(I" in with_parens and "help)" in with_parens
        assert with_parens.replace("(I", "I").replace("help)", "help") == bare


# ---------------------------------------------------------------------------
# Windowed re-align second pass (joint route)
# ---------------------------------------------------------------------------


class TestWindowedRealign:
    """Orchestration of the second pass: gating, slice calls, merge,
    per-span error degradation. Merge/anchor semantics themselves are
    covered in tests/unit/test_windowed_realign.py."""

    LINE0 = "glowing river twilight ember"
    LINE1 = "phantom of the lost parade"

    def _make(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["lyrics_path"].write_text(f"{self.LINE0}\n{self.LINE1}\n", encoding="utf-8")

        def _words(specs):
            return [{"word": w, "start": s, "end": e} for w, s, e in specs]

        line0_words = _words(
            [
                ("glowing", 10.0, 10.4),
                ("river", 10.6, 10.9),
                ("twilight", 11.0, 11.4),
                ("ember", 11.5, 12.0),
            ]
        )
        line1_wrong = _words(
            [
                ("phantom", 20.0, 20.3),
                ("of", 20.4, 20.5),
                ("the", 20.6, 20.7),
                ("lost", 20.8, 21.2),
                ("parade", 21.4, 22.0),
            ]
        )
        # Slice words are slice-relative; the span starts at the anchor's
        # start minus pad: 10.0 - 0.75 = 9.25. Line 1 lands at 25-27 absolute.
        slice_words = _words(
            [
                ("glowing", 0.75, 1.15),
                ("river", 1.35, 1.65),
                ("twilight", 1.75, 2.15),
                ("ember", 2.25, 2.75),
                ("phantom", 15.75, 16.05),
                ("of", 16.15, 16.25),
                ("the", 16.35, 16.45),
                ("lost", 16.55, 16.95),
                ("parade", 17.15, 17.75),
            ]
        )

        worker.align_refine.side_effect = [line0_words + line1_wrong, slice_words]
        # Transcribe echoes only line 0 — line 1 is uncorroborated (suspect).
        worker.transcribe_words.return_value = list(line0_words)

        ffmpeg_calls = []
        monkeypatch.setattr(
            la_mod, "run_ffmpeg", lambda cmd, _ctx, _phase: ffmpeg_calls.append(cmd)
        )
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: 30.0)
        return stage, ctx, worker, ffmpeg_calls

    @staticmethod
    def _ass_start_seconds(ctx) -> list[float]:
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        starts = []
        for line in ass_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("Dialogue:"):
                h, m, s = line.split(",", 2)[1].split(":")
                starts.append(int(h) * 3600 + int(m) * 60 + float(s))
        return starts

    def test_suspect_span_is_sliced_realigned_and_merged(self, tmp_path, monkeypatch):
        stage, ctx, worker, ffmpeg_calls = self._make(tmp_path, monkeypatch)
        stage.run(ctx)

        # Second align ran on the span slice with the span's lyric lines.
        assert worker.align_refine.call_count == 2
        span_call = worker.align_refine.call_args_list[1]
        assert span_call.kwargs["lyrics_text"] == f"{self.LINE0}\n{self.LINE1}"
        cmd = ffmpeg_calls[0]
        assert cmd[cmd.index("-ss") + 1] == "9.250"
        assert cmd[cmd.index("-to") + 1] == "30.000"

        # Line 1's pass-1 placement (20s) was replaced by the slice
        # re-align (25s absolute); line 0 kept its anchor timing. ASS
        # timestamps truncate to centiseconds, hence the tolerance.
        starts = self._ass_start_seconds(ctx)
        lead_in = stage._config.line_lead_in_cs / 100.0
        assert starts == pytest.approx([10.0 - lead_in, 25.0 - lead_in], abs=0.011)

    def test_capture_enables_offline_realign_replay(self, tmp_path, monkeypatch):
        """The bundle carries enough to replay pass-1 + windowed re-align
        offline — no inference, exact reproduction of the as-run output."""
        stage, ctx, worker, _ = self._make(tmp_path, monkeypatch)
        stage.run(ctx)

        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        bundle = json.loads(debug.read_text(encoding="utf-8"))

        words = bundle["words"]
        transcribe_words = bundle["transcribe_words"]
        lines = bundle["lyrics"]["lines"]
        align_lines = bundle["lyrics"]["align_lines"]
        knobs = dict(
            alpha=bundle["config"]["joint_alpha"],
            margin_s=bundle["config"]["joint_margin_s"],
            max_edit_ratio=bundle["config"]["joint_max_edit_ratio"],
        )

        # Re-run pass-1 from the captured inputs and confirm it reproduces
        # the captured pass-1 baseline exactly (no inference paid).
        pass1_objs, _ = match_words_to_lines_joint_with_stats(
            words, transcribe_words, lines, align_lines, **knobs
        )
        assert output_line_timings(pass1_objs) == bundle["joint_stats"]["pass1_line_timings"]

        # The captured span words are shifted to absolute song time: the
        # second line's slice onset (15.75) landed at 25.0 after the +9.25
        # span shift.
        spans = bundle["joint_stats"]["windowed_realign"]["spans"]
        assert len(spans) == 1
        span_words = spans[0]["align_words"]
        assert span_words is not None
        assert span_words[4] == {"word": "phantom", "start": 25.0, "end": 25.3}

        # Replay the windowed re-align from the captured span words alone,
        # then confirm the merged result matches the final captured output.
        todo = [{k: v for k, v in s.items() if k != "align_words"} for s in spans]
        results = [
            replay_span(span, s["align_words"], transcribe_words, lines, align_lines, **knobs)
            if s["align_words"]
            else None
            for span, s in zip(todo, spans)
        ]
        merged = merge_spans(pass1_objs, todo, results, len(lines), words)
        assert output_line_timings(merged) == bundle["output_line_timings"]
        # Sanity: the replay actually moved line 1 off its pass-1 placement.
        assert bundle["joint_stats"]["pass1_line_timings"][1]["start"] == 20.0
        assert bundle["output_line_timings"][1]["start"] == 25.0

    def test_span_failure_keeps_pass1_placement(self, tmp_path, monkeypatch):
        stage, ctx, worker, _ = self._make(tmp_path, monkeypatch)
        pass1_words = next(iter(worker.align_refine.side_effect))
        worker.align_refine.side_effect = [
            pass1_words,
            RuntimeError("align_refine blew up on a degenerate slice"),
        ]
        stage.run(ctx)

        starts = self._ass_start_seconds(ctx)
        lead_in = stage._config.line_lead_in_cs / 100.0
        assert starts == pytest.approx([10.0 - lead_in, 20.0 - lead_in], abs=0.011)

    def test_no_suspects_skips_second_pass_entirely(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)

        def _boom(_p):
            raise AssertionError("duration probe must not run when nothing is suspect")

        monkeypatch.setattr(la_mod, "_wav_duration", _boom)
        stage.run(ctx)
        # Fixture lyrics are fully transcribe-corroborated: one align pass only.
        worker.align_refine.assert_called_once()

    def test_no_anchors_skips_second_pass(self, tmp_path, monkeypatch):
        # All lines suspect but nothing trustworthy to pin spans on:
        # the lone full-song span would just repeat pass-1, so skip.
        stage, ctx, worker, ffmpeg_calls = self._make(tmp_path, monkeypatch)
        worker.transcribe_words.return_value = []
        stage.run(ctx)
        worker.align_refine.assert_called_once()
        assert ffmpeg_calls == []

    def test_hook_failure_keeps_pass1_for_the_song(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker, _ = self._make(tmp_path, monkeypatch)

        def _broken(_p):
            raise RuntimeError("corrupt WAV header")

        monkeypatch.setattr(la_mod, "_wav_duration", _broken)
        stage.run(ctx)  # must not raise

        starts = self._ass_start_seconds(ctx)
        lead_in = stage._config.line_lead_in_cs / 100.0
        assert starts == pytest.approx([10.0 - lead_in, 20.0 - lead_in], abs=0.011)

    def test_ytasr_beta_and_ratios_reach_span_replay_and_merge(self, tmp_path, monkeypatch):
        """4a/4b stage plumbing: the adopted YTASR words and configured beta
        reach replay_span, and analyze_pass1's ratios reach merge_spans —
        wired all the way from _run_joint through the second pass."""
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker, _ = self._make(tmp_path, monkeypatch)
        # Lexically disjoint from both lyric lines so it contributes zero
        # ytasr candidates to pass-1 — this test is about wiring, not
        # placement, and must not perturb the existing suspect/anchor split.
        ctx.artifacts["ytasr"] = {"asr_file": "ytasr.json3"}
        json3 = {"events": [{"tStartMs": 5000, "segs": [{"utf8": "xyzzy", "tOffsetMs": 0}]}]}
        (ctx.song_path.parent / "ytasr.json3").write_text(json.dumps(json3), encoding="utf-8")

        replay_spy = MagicMock(wraps=la_mod.replay_span)
        merge_spy = MagicMock(wraps=la_mod.merge_spans)
        monkeypatch.setattr(la_mod, "replay_span", replay_spy)
        monkeypatch.setattr(la_mod, "merge_spans", merge_spy)

        stage.run(ctx)

        replay_spy.assert_called_once()
        replay_kwargs = replay_spy.call_args.kwargs
        assert replay_kwargs["beta"] == stage._config.joint_beta
        assert replay_kwargs["ytasr_words"] == [
            {"word": "xyzzy", "norm": "xyzzy", "start": 5.0, "end": 5.3}
        ]

        merge_spy.assert_called_once()
        pass1_ratios = merge_spy.call_args.kwargs["pass1_ratios"]
        # Line 0 is fully transcribe-corroborated (the anchor); the exact
        # value proves this is the real computed ratio, not an empty dict.
        assert pass1_ratios[0] == 1.0


# ---------------------------------------------------------------------------
# Cue-align route (SRT songs)
# ---------------------------------------------------------------------------


class TestCueAlignRoute:
    """SRT songs route through the cue-anchored windowed aligner, not the
    joint matcher; the de-reverb gate is shared with the joint route."""

    def _make_srt(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        subs = ctx.song_path.parent / "subtitles"
        subs.mkdir()
        srt_path = subs / f"{ctx.song_path.stem}.en.srt"
        srt_path.write_text(
            "1\n00:00:10,000 --> 00:00:12,000\nglowing river\n"
            "\n2\n00:00:13,000 --> 00:00:15,000\nphantom parade\n",
            encoding="utf-8",
        )
        ctx.artifacts["lyrics_path"] = srt_path
        ctx.artifacts["lyrics_origin"] = "srt"
        # One section (1 s inter-cue gap < 1.5 s). Slice-relative words land on
        # the cues after the +t0 (=9.25 s) shift: glowing@10, river@11,
        # phantom@13, parade@14.
        worker.align_refine.return_value = [
            {"word": "glowing", "start": 0.75, "end": 1.15},
            {"word": "river", "start": 1.75, "end": 2.15},
            {"word": "phantom", "start": 3.75, "end": 4.15},
            {"word": "parade", "start": 4.75, "end": 5.15},
        ]
        monkeypatch.setattr(la_mod, "run_ffmpeg", lambda cmd, _ctx, _phase: None)
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: 30.0)
        return stage, ctx, worker, la_mod

    def test_srt_routes_cue_align_not_joint(self, tmp_path, monkeypatch):
        stage, ctx, worker, la_mod = self._make_srt(tmp_path, monkeypatch)
        joint = MagicMock()
        monkeypatch.setattr(la_mod, "match_words_to_lines_joint_with_stats", joint)

        stage.run(ctx)

        joint.assert_not_called()
        # Section slice force-aligned once; no re-pace realign needed (clean).
        worker.align_refine.assert_called_once()
        assert (
            worker.align_refine.call_args.kwargs["lyrics_text"] == "glowing river\nphantom parade"
        )
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        assert ass_path.exists()
        assert ass_path.read_text(encoding="utf-8").count("Dialogue:") == 2
        assert ctx.artifacts["lyric_method"] == "srt+cue_align"

    def test_the_bundle_keeps_the_section_words_and_the_realigns(self, tmp_path, monkeypatch):
        """What the per-line rescue consumed, so it re-runs offline without whisper."""
        stage, ctx, worker, _ = self._make_srt(tmp_path, monkeypatch)
        section = [
            {"word": "glowing", "start": 0.75, "end": 1.15},
            {"word": "river", "start": 1.75, "end": 2.15},
            {"word": "phantom", "start": 3.75, "end": 4.15},
        ]  # "parade" untimed: line 1 is rescued by a one-line align
        line = [
            {"word": "phantom", "start": 0.75, "end": 1.15},
            {"word": "parade", "start": 1.75, "end": 2.15},
        ]
        worker.align_refine.side_effect = [section, line]

        stage.run(ctx)

        inputs = _read_bundle(ctx)["cue_inputs"]
        assert [[w["word"] for w in o["words"]] for o in inputs["sections"]] == [
            ["glowing", "river"],
            ["phantom"],
        ]
        (realign,) = inputs["realigns"]
        assert realign["line_id"] == 1
        assert realign["w1"] > realign["w0"]
        assert [(w["word"], w["start"]) for w in realign["words"]] == [
            ("phantom", pytest.approx(13.0)),
            ("parade", pytest.approx(14.0)),
        ]

    def test_srt_shares_dereverb_gate(self, tmp_path, monkeypatch):
        # The gate transcribes once; the cue route reuses its words rather than transcribing again.
        stage, ctx, worker, _ = self._make_srt(tmp_path, monkeypatch)
        stage.run(ctx)
        worker.transcribe_words.assert_called_once()
        assert worker.transcribe_words.call_args.kwargs["refine"] is False

    HEARD = [
        {"word": "glowing", "start": 10.0, "end": 10.4},
        {"word": "river", "start": 11.0, "end": 11.4},
    ]

    def test_the_gates_transcribe_words_reach_the_bundle(self, tmp_path, monkeypatch):
        """A movie-subtitle slice is checked against the heard words a song's bundle
        keeps, and a replay of the rescue needs them."""
        stage, ctx, worker, _ = self._make_srt(tmp_path, monkeypatch)
        worker.transcribe_words.return_value = self.HEARD

        stage.run(ctx)

        bundle = _read_bundle(ctx)
        assert bundle["pipeline_decisions"]["method_used"] == "cue_align"
        assert bundle["transcribe_words"] == self.HEARD

    def test_the_edge_snap_checks_a_loud_start_against_the_gates_words(self, tmp_path, monkeypatch):
        stage, ctx, worker, la_mod = self._make_srt(tmp_path, monkeypatch)
        worker.transcribe_words.return_value = self.HEARD
        snap = _pass_through_snap()
        monkeypatch.setattr(la_mod, "snap_line_edges", snap)

        stage.run(ctx)

        assert snap.call_args.kwargs["heard_words"] == self.HEARD
        assert snap.call_args.kwargs["heard_timed_sources"] == frozenset({"transcribe"})

    def test_the_gates_words_reach_the_rescue(self, tmp_path, monkeypatch):
        stage, ctx, worker, la_mod = self._make_srt(tmp_path, monkeypatch)
        worker.transcribe_words.return_value = self.HEARD
        align = MagicMock(wraps=la_mod.align_song)
        monkeypatch.setattr(la_mod, "align_song", align)

        stage.run(ctx)

        assert align.call_args.kwargs["heard_words"] == self.HEARD

    def test_one_decode_places_the_windows_and_feeds_the_edge_snap(self, tmp_path, monkeypatch):
        stage, ctx, _worker, la_mod = self._make_srt(tmp_path, monkeypatch)
        env = np.full(1201, -20.0)  # 30 s, sung throughout
        samples = np.zeros(16000, dtype=np.float32)
        decode = MagicMock(return_value=Stem(samples, env))
        align = MagicMock(wraps=la_mod.align_song)
        snap = _pass_through_snap()
        monkeypatch.setattr(la_mod, "decode_stem", decode)
        monkeypatch.setattr(la_mod, "align_song", align)
        monkeypatch.setattr(la_mod, "snap_line_edges", snap)

        stage.run(ctx)

        decode.assert_called_once()
        assert decode.call_args.args[0] == ctx.artifacts["aligned_stem"]
        assert align.call_args.kwargs["env"] is env
        assert snap.call_args.kwargs["env"] is env
        assert snap.call_args.kwargs["samples"] is samples

    def test_the_edge_snap_doubts_re_aligned_starts(self, tmp_path, monkeypatch):
        stage, ctx, _worker, la_mod = self._make_srt(tmp_path, monkeypatch)
        snap = _pass_through_snap()
        monkeypatch.setattr(la_mod, "snap_line_edges", snap)

        stage.run(ctx)

        assert snap.call_args.kwargs["doubted_sources"] == frozenset({SOURCE_REALIGN})

    def test_a_failed_decode_keeps_the_caption_windows(self, tmp_path, monkeypatch):
        stage, ctx, _worker, la_mod = self._make_srt(tmp_path, monkeypatch)
        align = MagicMock(wraps=la_mod.align_song)
        monkeypatch.setattr(la_mod, "decode_stem", MagicMock(return_value=Stem(None, None)))
        monkeypatch.setattr(la_mod, "align_song", align)

        stage.run(ctx)

        assert align.call_args.kwargs["env"] is None
        assert (ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass").exists()

    def test_after_a_dereverb_retry_the_bundle_holds_the_dry_stems_words(
        self, tmp_path, monkeypatch
    ):
        stage, ctx, worker, _ = self._make_srt(tmp_path, monkeypatch)
        stage._config.dereverb_yield_wpm = 30.0  # 2 words over the 30 s stem trips the gate
        stage._stem_worker.separate.return_value = (
            ctx.tmp_dir / "vocal_(Noreverb)_dereverb.wav",
            ctx.tmp_dir / "vocal_(Reverb)_dereverb.wav",
        )
        wet = [{"word": "glowing", "start": 10.0, "end": 10.4}]
        dry = [
            {"word": "glowing", "start": 10.0, "end": 10.4},
            {"word": "river", "start": 11.0, "end": 11.4},
            {"word": "phantom", "start": 13.0, "end": 13.4},
        ]
        worker.transcribe_words.side_effect = [wet, dry]

        stage.run(ctx)

        assert _read_bundle(ctx)["transcribe_words"] == dry


# ---------------------------------------------------------------------------
# Vocal-energy veto wiring
# ---------------------------------------------------------------------------


class TestBackingVocalsWiring:
    """Caption and LRC songs show the backing vocals the transcriber heard, on the lines the
    bundle then records."""

    SHEET = (
        "1\n00:00:10,000 --> 00:00:12,000\nglowing river (hey)\n"
        "\n2\n00:00:12,500 --> 00:00:13,500\n(oh, oh)\n"
        "\n3\n00:00:14,000 --> 00:00:16,000\nphantom parade\n"
    )
    # What each align text is sung as (absolute seconds), and what the transcriber heard.
    SUNG = {
        "glowing river": [(10.0, 10.4), (10.5, 10.9)],
        "glowing river hey": [(10.0, 10.4), (10.5, 10.9), (11.5, 11.9)],
        "glowing river tonight": [(10.0, 10.4), (10.5, 10.9), (11.5, 11.9)],
        "oh, oh": [(12.6, 12.8), (12.9, 13.1)],
        "phantom parade": [(14.0, 14.4), (14.5, 14.9)],
    }
    HEARD = [
        {"word": w, "start": s, "end": s + 0.3}
        for w, s in [
            ("glowing", 10.0),
            ("river", 10.5),
            ("hey", 11.5),
            ("oh", 12.6),
            ("oh", 12.9),
            ("phantom", 14.0),
            ("parade", 14.5),
        ]
    ]

    def _make(self, tmp_path, monkeypatch, sheet=SHEET, origin="srt", suffix=".en.srt"):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        subs = ctx.song_path.parent / "subtitles"
        subs.mkdir()
        srt_path = subs / f"{ctx.song_path.stem}{suffix}"
        srt_path.write_text(sheet, encoding="utf-8")
        ctx.artifacts["lyrics_path"] = srt_path
        ctx.artifacts["lyrics_origin"] = origin
        slice_start = {}

        def ffmpeg(cmd, _ctx, _phase):
            slice_start["t0"] = float(cmd[cmd.index("-ss") + 1])

        def align(*, lyrics_text, **_kwargs):
            return [
                {"word": tok, "start": s - slice_start["t0"], "end": e - slice_start["t0"]}
                for line in lyrics_text.split("\n")
                for tok, (s, e) in zip(line.split(), self.SUNG.get(line, ()))
            ]

        worker.align_refine.side_effect = align
        worker.transcribe_words.return_value = self.HEARD
        monkeypatch.setattr(la_mod, "run_ffmpeg", ffmpeg)
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: 30.0)
        return stage, ctx, worker, la_mod

    @staticmethod
    def _ass(ctx) -> str:
        path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        return path.read_text(encoding="utf-8")

    def test_a_caption_sheet_shows_a_paren_only_echo_and_an_inline_one(self, tmp_path, monkeypatch):
        stage, ctx, _worker, _la = self._make(tmp_path, monkeypatch)

        stage.run(ctx)

        bundle = _read_bundle(ctx)
        assert bundle["lyrics"]["lines"] == ["glowing river (hey)", "(oh, oh)", "phantom parade"]
        assert bundle["lyrics"]["align_lines"] == ["glowing river hey", "oh, oh", "phantom parade"]
        assert [t["line_id"] for t in bundle["output_line_timings"]] == [0, 1, 2]
        backing = bundle["joint_stats"]["backing"]
        assert backing["old_line_ids"] == [0, None, 1]
        assert [(g["verdict"], g["line_id"]) for g in backing["groups"]] == [
            ("heard", 0),
            ("heard", 1),
        ]
        ass = self._ass(ctx)
        assert ass.count("Dialogue:") == 3
        assert "(hey)" in ass and "(oh," in ass and "oh)" in ass

    def test_an_lrclib_sheet_takes_the_same_path_as_a_caption(self, tmp_path, monkeypatch):
        stage, ctx, _worker, _la = self._make(tmp_path, monkeypatch, origin=LRC_ORIGIN)

        stage.run(ctx)

        assert _read_bundle(ctx)["lyrics"]["lines"] == [
            "glowing river (hey)",
            "(oh, oh)",
            "phantom parade",
        ]

    def test_a_movie_sheet_is_timed_as_today(self, tmp_path, monkeypatch):
        stage, ctx, _worker, la_mod = self._make(tmp_path, monkeypatch, origin=MOVIE_ORIGIN)
        align = MagicMock(wraps=la_mod.align_song)
        monkeypatch.setattr(la_mod, "align_song", align)

        stage.run(ctx)

        assert align.call_args.kwargs["parens"] == []
        bundle = _read_bundle(ctx)
        assert bundle["lyrics"]["lines"] == ["glowing river", "phantom parade"]
        assert "backing" not in bundle["joint_stats"]
        assert "(hey)" not in self._ass(ctx)

    def test_an_edited_sheet_with_its_groups_cleaned_out_is_timed_as_today(
        self, tmp_path, monkeypatch
    ):
        cleaned = (
            "1\n00:00:10,000 --> 00:00:12,000\nglowing river\n"
            "\n2\n00:00:14,000 --> 00:00:16,000\nphantom parade\n"
        )
        stage, ctx, _worker, la_mod = self._make(tmp_path, monkeypatch, cleaned)
        align = MagicMock(wraps=la_mod.align_song)
        monkeypatch.setattr(la_mod, "align_song", align)

        stage.run(ctx)

        assert align.call_args.kwargs["parens"] == []
        bundle = _read_bundle(ctx)
        assert bundle["lyrics"]["lines"] == ["glowing river", "phantom parade"]
        assert "backing" not in bundle["joint_stats"]

    @pytest.mark.parametrize(
        ("suffix", "lines"),
        [
            (".caption-edited.srt", ["glowing river (tonight)", "phantom parade"]),
            (".en.srt", ["glowing river", "phantom parade"]),
        ],
        ids=["edited", "plain_caption"],
    )
    def test_only_an_edited_sheet_keeps_a_group_nobody_heard(
        self, tmp_path, monkeypatch, suffix, lines
    ):
        sheet = (
            "1\n00:00:10,000 --> 00:00:12,000\nglowing river (tonight)\n"
            "\n2\n00:00:14,000 --> 00:00:16,000\nphantom parade\n"
        )
        stage, ctx, _worker, _la = self._make(tmp_path, monkeypatch, sheet, suffix=suffix)

        stage.run(ctx)

        assert _read_bundle(ctx)["lyrics"]["lines"] == lines

    def test_the_joint_route_gets_no_parens(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, _worker = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["lyrics_origin"] = "srt"
        parens = MagicMock()
        align = MagicMock()
        monkeypatch.setattr(la_mod, "sheet_parens", parens)
        monkeypatch.setattr(la_mod, "align_song", align)

        stage.run(ctx)

        parens.assert_not_called()
        align.assert_not_called()


def _read_bundle(ctx) -> dict:
    path = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class TestAutoLrcTiming:
    """An armed stage checks LRCLIB for a Genius song that would go joint; a record that
    passes the bar times it on the cue route, anything else leaves it on joint as today."""

    GENIUS = {"id": 7, "title": "Some Song", "artist": "Artist"}
    # The picked record's sheet, and what the check's fit turned it into.
    SHEET = TestBackingVocalsWiring.SHEET
    HEARD = TestBackingVocalsWiring.HEARD
    RECORD = {
        "id": 4,
        "trackName": "Some Song",
        "artistName": "Artist",
        "albumName": "Album",
        "duration": 30.0,
        "syncedLyrics": "[00:10.00] glowing river (hey)\n[00:14.00] phantom parade\n",
    }
    FETCHED_LRC = "[lrclib_id:1]\n[00:01.00] what the download fetched\n"

    @classmethod
    def result(cls, outcome: str) -> AutoCheck:
        if outcome == PICKED:
            fit = SliceFit(FITS, srt=cls.SHEET)
            return AutoCheck(PICKED, "Some Song Artist", (Entry(cls.RECORD, fit, None, 1),))
        if outcome == NO_PICK:
            refused = Entry(cls.RECORD, SliceFit(REFUSED), UNCLAIMED, 1)
            return AutoCheck(NO_PICK, "Some Song Artist", (refused,))
        return AutoCheck(outcome, "Some Song Artist")

    def _make(
        self,
        tmp_path,
        monkeypatch,
        outcome=PICKED,
        *,
        armed=True,
        origin="genius",
        genius=True,
        lrclib_fill=True,
        duration=30.0,
    ):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path, auto_lrc_timing=armed)
        stage._config.lrclib_fill = lrclib_fill
        ctx.artifacts["lyrics_origin"] = origin
        if genius:
            ctx.artifacts["genius"] = self.GENIUS
        if duration:
            ctx.artifacts["media_duration_s"] = duration
        # The lyrics stage's .lrc, which a pick overwrites and nothing else touches.
        lyrics = ctx.song_path.parent / "lyrics"
        lyrics.mkdir()
        (lyrics / f"{ctx.song_path.stem}.lrc").write_text(self.FETCHED_LRC, encoding="utf-8")

        slice_start = {}

        def ffmpeg(cmd, _ctx, _phase):
            slice_start["t0"] = float(cmd[cmd.index("-ss") + 1])

        def align(*, lyrics_text, **_kwargs):
            sung = TestBackingVocalsWiring.SUNG
            return [
                {"word": tok, "start": s - slice_start["t0"], "end": e - slice_start["t0"]}
                for line in lyrics_text.split("\n")
                for tok, (s, e) in zip(line.split(), sung.get(line, ()))
            ]

        worker.align_refine.side_effect = align
        worker.transcribe_words.return_value = self.HEARD
        monkeypatch.setattr(la_mod, "run_ffmpeg", ffmpeg)
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: 30.0)
        monkeypatch.setattr(la_mod, "decode_stem", lambda *_a, **_k: Stem(None, None))
        check = MagicMock(return_value=self.result(outcome))
        monkeypatch.setattr(la_mod.lrc_auto_timing, "check", check)
        return stage, ctx, worker, check

    @staticmethod
    def _lyrics(ctx) -> Path:
        return ctx.song_path.parent / "lyrics"

    def test_a_pick_times_the_song_on_the_cue_route_from_the_records_own_sheet(
        self, tmp_path, monkeypatch
    ):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker, check = self._make(tmp_path, monkeypatch)
        joint = MagicMock()
        monkeypatch.setattr(la_mod, "match_words_to_lines_joint_with_stats", joint)

        stage.run(ctx)

        joint.assert_not_called()
        worker.transcribe_words.assert_called_once()  # the gate's one call, shared by the check
        check.assert_called_once_with(self.GENIUS, self.HEARD, 30.0)
        assert ctx.artifacts["lyrics_origin"] == "lrclib_auto_srt"
        assert ctx.artifacts["lyric_method"] == "lrclib_auto_srt+cue_align"
        stem = ctx.song_path.stem
        assert (self._lyrics(ctx) / f"{stem}.lrclib-auto.srt").read_text(encoding="utf-8") == (
            self.SHEET
        )
        lrc = (self._lyrics(ctx) / f"{stem}.lrc").read_text(encoding="utf-8")
        assert "[lrclib_id:4]" in lrc and self.RECORD["syncedLyrics"] in lrc
        assert not list(ctx.tmp_dir.glob("*.srt"))  # moved, not copied

    def test_the_bundle_records_the_pick_the_genius_song_and_the_sheet(self, tmp_path, monkeypatch):
        stage, ctx, _worker, _check = self._make(tmp_path, monkeypatch)

        stage.run(ctx)

        bundle = _read_bundle(ctx)
        decisions = bundle["pipeline_decisions"]
        assert decisions["method_used"] == "cue_align"
        assert decisions["lrclib_auto"]["outcome"] == "picked"
        assert decisions["lrclib_auto"]["pick"]["id"] == 4
        assert bundle["lyrics"]["origin"] == "lrclib_auto_srt"
        assert bundle["lyrics"]["genius"] == self.GENIUS
        assert bundle["lyrics"]["source_path"] == f"lyrics/{ctx.song_path.stem}.lrclib-auto.srt"
        assert bundle["transcribe_words"] == self.HEARD

    def test_a_pick_drops_the_auto_caption_the_joint_matcher_would_have_read(
        self, tmp_path, monkeypatch
    ):
        stage, ctx, _worker, _check = self._make(tmp_path, monkeypatch)
        ctx.artifacts["ytasr"] = {"asr_file": "subtitles/song.en.asr.json3", "n_words": 40}

        stage.run(ctx)

        assert "ytasr" not in ctx.artifacts
        assert "ytasr" not in _read_bundle(ctx)["lyrics"]

    def test_a_pick_shows_the_backing_vocals_the_transcriber_heard_as_a_caption_does(
        self, tmp_path, monkeypatch
    ):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, _worker, _check = self._make(tmp_path, monkeypatch)
        align = MagicMock(wraps=la_mod.align_song)
        monkeypatch.setattr(la_mod, "align_song", align)

        stage.run(ctx)

        assert len(align.call_args.kwargs["parens"]) == 2
        assert align.call_args.kwargs["heard_words"] == self.HEARD
        bundle = _read_bundle(ctx)
        assert bundle["lyrics"]["lines"] == ["glowing river (hey)", "(oh, oh)", "phantom parade"]
        assert bundle["lyrics"]["align_lines"] == ["glowing river hey", "oh, oh", "phantom parade"]
        backing = bundle["joint_stats"]["backing"]
        assert backing["old_line_ids"] == [0, None, 1]
        assert [(g["verdict"], g["line_id"]) for g in backing["groups"]] == [
            ("heard", 0),
            ("heard", 1),
        ]
        ass = (ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass").read_text(
            encoding="utf-8"
        )
        assert ass.count("Dialogue:") == 3
        assert "(hey)" in ass and "(oh," in ass and "oh)" in ass
        # The sheet kept for the song is still the record as picked, groups and all.
        sheet = self._lyrics(ctx) / f"{ctx.song_path.stem}.lrclib-auto.srt"
        assert sheet.read_text(encoding="utf-8") == self.SHEET

    @pytest.mark.parametrize("outcome", [NO_PICK, NO_RECORDS, SEARCH_FAILED, ERROR])
    def test_any_other_outcome_leaves_the_song_on_joint_with_nothing_written(
        self, tmp_path, monkeypatch, outcome
    ):
        stage, ctx, worker, _check = self._make(tmp_path, monkeypatch, outcome)
        # The joint route reads the Genius text and the worker's words, not the sheet's.
        worker.align_refine.side_effect = None
        worker.align_refine.return_value = worker.transcribe_words.return_value = [
            {"word": "hello", "start": 1.0, "end": 1.4},
            {"word": "world", "start": 1.5, "end": 1.9},
        ]

        stage.run(ctx)

        worker.align_refine.assert_called_once()
        worker.transcribe_words.assert_called_once()
        assert ctx.artifacts["lyrics_origin"] == "genius"
        assert ctx.artifacts["lyric_method"] == "genius+joint"
        assert sorted(p.name for p in self._lyrics(ctx).iterdir()) == [f"{ctx.song_path.stem}.lrc"]
        lrc = self._lyrics(ctx) / f"{ctx.song_path.stem}.lrc"
        assert lrc.read_text(encoding="utf-8") == self.FETCHED_LRC
        bundle = _read_bundle(ctx)
        assert bundle["pipeline_decisions"]["method_used"] == "joint"
        assert bundle["pipeline_decisions"]["lrclib_auto"]["outcome"] == outcome
        assert bundle["lyrics"]["origin"] == "genius"

    def test_a_check_with_no_pick_leaves_the_karaoke_as_an_unarmed_run_makes_it(
        self, tmp_path, monkeypatch
    ):
        runs = []
        for armed in (True, False):
            run_dir = tmp_path / str(armed)
            run_dir.mkdir()
            stage, ctx, worker, _check = self._make(run_dir, monkeypatch, NO_PICK, armed=armed)
            worker.align_refine.side_effect = None
            worker.align_refine.return_value = worker.transcribe_words.return_value = [
                {"word": "hello", "start": 1.0, "end": 1.4},
                {"word": "world", "start": 1.5, "end": 1.9},
            ]

            stage.run(ctx)

            bundle = _read_bundle(ctx)
            bundle["pipeline_decisions"].pop("lrclib_auto", None)
            del bundle["captured_at"]  # wall clock, to the second
            ass = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
            runs.append((ass.read_text(encoding="utf-8"), bundle))

        assert runs[0] == runs[1]

    @pytest.mark.parametrize(
        "options",
        [
            {"armed": False},
            {"origin": "override"},
            {"genius": False},
            {"lrclib_fill": False},
        ],
        ids=["not armed", "not a genius pick", "no genius song", "lrclib off"],
    )
    def test_the_check_is_never_made_unless_every_condition_holds(
        self, tmp_path, monkeypatch, options
    ):
        stage, ctx, _worker, check = self._make(tmp_path, monkeypatch, **options)

        stage.run(ctx)

        check.assert_not_called()
        assert "lrclib_auto" not in _read_bundle(ctx)["pipeline_decisions"]
        assert not [p for p in self._lyrics(ctx).iterdir() if p.suffix == ".srt"]

    def test_a_caption_song_is_not_checked(self, tmp_path, monkeypatch):
        stage, ctx, _worker, check = self._make(tmp_path, monkeypatch, origin="srt")
        subs = ctx.song_path.parent / "subtitles"
        subs.mkdir()
        caption = subs / f"{ctx.song_path.stem}.en.srt"
        caption.write_text(self.SHEET, encoding="utf-8")
        ctx.artifacts["lyrics_path"] = caption

        stage.run(ctx)

        check.assert_not_called()
        assert ctx.artifacts["lyric_method"] == "srt+cue_align"

    def test_a_video_with_no_length_goes_joint_and_the_bundle_says_the_check_failed(
        self, tmp_path, monkeypatch
    ):
        stage, ctx, worker, check = self._make(tmp_path, monkeypatch, duration=None)
        worker.align_refine.side_effect = None
        worker.align_refine.return_value = worker.transcribe_words.return_value = [
            {"word": "hello", "start": 1.0, "end": 1.4},
            {"word": "world", "start": 1.5, "end": 1.9},
        ]

        stage.run(ctx)

        check.assert_not_called()
        assert ctx.artifacts["lyric_method"] == "genius+joint"
        assert _read_bundle(ctx)["pipeline_decisions"]["lrclib_auto"]["outcome"] == "error"

    def test_a_cue_align_failure_after_a_pick_leaves_lyrics_as_it_was(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, _worker, _check = self._make(tmp_path, monkeypatch)
        monkeypatch.setattr(la_mod, "align_song", MagicMock(side_effect=RuntimeError("boom")))

        with pytest.raises(RuntimeError, match="boom"):
            stage.run(ctx)

        assert sorted(p.name for p in self._lyrics(ctx).iterdir()) == [f"{ctx.song_path.stem}.lrc"]
        lrc = self._lyrics(ctx) / f"{ctx.song_path.stem}.lrc"
        assert lrc.read_text(encoding="utf-8") == self.FETCHED_LRC
        assert not (ctx.song_path.parent / "karaoke").exists()


class TestEdgeSnapHeardWords:
    """The edge snap gets the transcriber's words on every route that has them."""

    def test_the_joint_route_passes_its_words_and_the_source_timed_from_them(
        self, tmp_path, monkeypatch
    ):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        snap = _pass_through_snap()
        samples = np.zeros(16000, dtype=np.float32)
        stem = Stem(samples, np.full(100, -30.0))
        monkeypatch.setattr(la_mod, "decode_stem", MagicMock(return_value=stem))
        monkeypatch.setattr(la_mod, "snap_line_edges", snap)

        stage.run(ctx)

        assert snap.call_args.kwargs["heard_words"] == worker.transcribe_words.return_value
        assert snap.call_args.kwargs["heard_timed_sources"] == frozenset({"transcribe"})
        assert snap.call_args.kwargs["samples"] is samples


class TestKeptStem:
    """The envelope and samples come from the saved ``.m4a``, which a later run can read
    again; whisper stays on the WAV."""

    @staticmethod
    def _save(ctx, folder):
        path = ctx.song_path.parent / folder / f"{ctx.song_path.stem}---{folder}.m4a"
        path.parent.mkdir()
        path.write_bytes(b"")
        return path

    @staticmethod
    def _spy(monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        decode = MagicMock(return_value=Stem(None, None))
        snap = _pass_through_snap()
        monkeypatch.setattr(la_mod, "decode_stem", decode)
        monkeypatch.setattr(la_mod, "snap_line_edges", snap)
        return decode, snap

    def test_the_joint_route_decodes_the_saved_stem(self, tmp_path, monkeypatch):
        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        saved = self._save(ctx, "vocal")
        decode, snap = self._spy(monkeypatch)

        stage.run(ctx)

        assert decode.call_args.args[0] == saved
        assert snap.call_args.args[1] == saved
        wav = ctx.artifacts["vocal_wav"]
        assert worker.transcribe_words.call_args.kwargs["vocal_path"] == wav
        assert worker.align_refine.call_args.kwargs["vocal_path"] == wav

    def test_the_cue_route_decodes_the_saved_stem(self, tmp_path, monkeypatch):
        stage, ctx, _worker, _ = TestCueAlignRoute()._make_srt(tmp_path, monkeypatch)
        saved = self._save(ctx, "vocal")
        decode, snap = self._spy(monkeypatch)

        stage.run(ctx)

        decode.assert_called_once()
        assert decode.call_args.args[0] == saved
        assert snap.call_args.args[1] == saved

    def test_without_a_saved_stem_the_wav_is_decoded(self, tmp_path, monkeypatch):
        stage, ctx, _worker = _make_stage_and_ctx(tmp_path)
        decode, _snap = self._spy(monkeypatch)

        stage.run(ctx)

        assert decode.call_args.args[0] == ctx.artifacts["vocal_wav"]

    @pytest.mark.parametrize("saves_dry_stem", [True, False])
    def test_an_adopted_dry_stem(self, tmp_path, monkeypatch, saves_dry_stem):
        """A run that does not save the dry stem must not read an older run's file."""
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, _worker = _make_stage_and_ctx(tmp_path, dereverb_yield_wpm=30.0)
        stage._config.cache_dereverb_stem = saves_dry_stem
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: 60.0)
        # The cache hit's decode to WAV.
        monkeypatch.setattr(
            la_mod, "run_ffmpeg", lambda cmd, _ctx, _phase: Path(cmd[-1]).write_bytes(b"")
        )
        dry_wav = ctx.tmp_dir / "dry.wav"
        stage._stem_worker.separate.return_value = (dry_wav, ctx.tmp_dir / "tail.wav")
        self._save(ctx, "vocal")
        saved_dry = self._save(ctx, "dereverb")
        decode, _snap = self._spy(monkeypatch)

        stage.run(ctx)

        assert decode.call_args.args[0] == (saved_dry if saves_dry_stem else dry_wav)


class TestEvidenceVetoWiring:
    """The vocal-energy veto runs only on the joint route and shares the edge
    snap's single envelope decode."""

    def test_joint_route_vetoes_with_shared_env(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        env = np.array([-30.0, -30.0], dtype=np.float32)
        decode = MagicMock(return_value=Stem(np.zeros(16, dtype=np.float32), env))
        veto = MagicMock(side_effect=lambda objs, _env: (objs, {"n_vetoed": 0}))
        snap = _pass_through_snap()
        monkeypatch.setattr(la_mod, "decode_stem", decode)
        monkeypatch.setattr(la_mod, "veto_uncorroborated_lines", veto)
        monkeypatch.setattr(la_mod, "snap_line_edges", snap)

        stage.run(ctx)

        # One decode, shared by the veto (positional) and the snap (keyword).
        decode.assert_called_once()
        veto.assert_called_once()
        assert veto.call_args.args[1] is env
        assert snap.call_args.kwargs["env"] is env
        assert _read_bundle(ctx)["joint_stats"]["evidence_veto"] == {"n_vetoed": 0}

    def test_the_joint_route_has_no_cue_inputs(self, tmp_path):
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)

        stage.run(ctx)

        assert _read_bundle(ctx)["cue_inputs"] is None

    def test_joint_route_records_bail_when_decode_fails(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        monkeypatch.setattr(la_mod, "decode_stem", MagicMock(return_value=Stem(None, None)))
        veto = MagicMock()
        monkeypatch.setattr(la_mod, "veto_uncorroborated_lines", veto)

        stage.run(ctx)

        # No envelope -> veto skipped, but the bail is recorded for the GATE.
        veto.assert_not_called()
        assert _read_bundle(ctx)["joint_stats"]["evidence_veto"] == {"bailed": "decode_failed"}

    def test_cue_route_never_vetoes(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        subs = ctx.song_path.parent / "subtitles"
        subs.mkdir()
        srt_path = subs / f"{ctx.song_path.stem}.en.srt"
        srt_path.write_text(
            "1\n00:00:10,000 --> 00:00:12,000\nglowing river\n"
            "\n2\n00:00:13,000 --> 00:00:15,000\nphantom parade\n",
            encoding="utf-8",
        )
        ctx.artifacts["lyrics_path"] = srt_path
        worker.align_refine.return_value = [
            {"word": "glowing", "start": 0.75, "end": 1.15},
            {"word": "river", "start": 1.75, "end": 2.15},
            {"word": "phantom", "start": 3.75, "end": 4.15},
            {"word": "parade", "start": 4.75, "end": 5.15},
        ]
        monkeypatch.setattr(la_mod, "run_ffmpeg", lambda cmd, _ctx, _phase: None)
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: 30.0)
        veto = MagicMock()
        monkeypatch.setattr(la_mod, "veto_uncorroborated_lines", veto)

        stage.run(ctx)

        veto.assert_not_called()


# ---------------------------------------------------------------------------
# LRCLIB gated fill (E1) wiring
# ---------------------------------------------------------------------------


def _lrc_text(stamps_and_texts: list[tuple[float, str]]) -> str:
    lines = []
    for t, text in stamps_and_texts:
        m, s = divmod(t, 60.0)
        lines.append(f"[{int(m):02d}:{s:05.2f}]{text}")
    return "\n".join(lines)


class TestLrclibFillWiring:
    """Wiring for the E1 gated-fill hook: planned on pre-veto/pre-snap
    objects, spliced post-snap. The gate/construction logic itself (arm A/B,
    collision, energy, apply_fills) is unit-tested in
    tests/unit/test_lrclib_fill.py -- this class covers the stage's own
    plumbing (knob, route gating, .lrc discovery, capture)."""

    LINES = [
        "alpha bravo charlie delta",
        "echo foxtrot golf hotel",
        "india juliet kilo lima",
        "mike november oscar papa",
        "quebec romeo sierra tango",
        "uniform victor whiskey xray",
    ]
    ANCHOR_CUES = [10.0, 20.0, 30.0, 40.0, 50.0]
    OFFSET = -1.0
    CANDIDATE_CUE = 60.0

    def _make(self, tmp_path, monkeypatch, *, with_lrc=True, perturb=None):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        # Windowed re-align is a separate feature with its own tests; the
        # fixture below deliberately leaves line 5 unplaced (a suspect),
        # which would otherwise trigger a second align pass this class
        # doesn't need or mock for.
        stage._config.joint_windowed_realign = False
        ctx.artifacts["lyrics_path"].write_text("\n".join(self.LINES) + "\n", encoding="utf-8")

        perturb = perturb or {}
        words = []
        for i, cue in enumerate(self.ANCHOR_CUES):
            start = cue + self.OFFSET + perturb.get(i, 0.0)
            toks = self.LINES[i].split()
            words.extend(
                {"word": w, "start": start + j * 0.3, "end": start + j * 0.3 + 0.25}
                for j, w in enumerate(toks)
            )
        worker.align_refine.return_value = list(words)
        worker.transcribe_words.return_value = list(words)

        if with_lrc:
            lrc_stamps = [(cue, self.LINES[i]) for i, cue in enumerate(self.ANCHOR_CUES)]
            lrc_stamps.append((self.CANDIDATE_CUE, self.LINES[5]))
            lyrics_dir = ctx.song_path.parent / "lyrics"
            lyrics_dir.mkdir(parents=True, exist_ok=True)
            (lyrics_dir / f"{ctx.song_path.stem}.lrc").write_text(
                _lrc_text(lrc_stamps), encoding="utf-8"
            )

        env = np.full(3000, -20.0, dtype=np.float32)  # constant sung level throughout
        stem = Stem(np.zeros(16, dtype=np.float32), env)
        monkeypatch.setattr(la_mod, "decode_stem", lambda *_a, **_k: stem)
        return stage, ctx, worker

    @staticmethod
    def _bundle(ctx) -> dict:
        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        return json.loads(debug.read_text(encoding="utf-8"))

    def test_eligible_song_fills_unplaced_line_after_snap(self, tmp_path, monkeypatch):
        stage, ctx, worker = self._make(tmp_path, monkeypatch)
        stage.run(ctx)

        bundle = self._bundle(ctx)
        fill_stats = bundle["joint_stats"]["lrclib_fill"]
        assert fill_stats["eligible"] is True
        assert fill_stats["filled_lids"] == [5]
        assert bundle["lyrics"]["lrclib"]["lrc_file"] == f"lyrics/{ctx.song_path.stem}.lrc"
        assert bundle["config"]["lrclib_fill"] is True
        assert bundle["schema_version"] == SCHEMA_VERSION

        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        dialogues = [
            line
            for line in ass_path.read_text(encoding="utf-8").splitlines()
            if line.startswith("Dialogue:")
        ]
        assert len(dialogues) == 6  # all 6 lines rendered, including the filled one

    def test_gate_blocked_song_records_reason_and_fills_nothing(self, tmp_path, monkeypatch):
        # Theil-Sen resists a minority outlier (a single perturbed point
        # among 5 still medians to the clean slope -- 6 of the 10 pairwise
        # slopes are untouched); perturbing 2 of the 5 breaks it (measured
        # slope 1.1375, ~13.75% dev, well past FILL_MAX_SLOPE_DEV of 1%).
        # Arm A's median-based offset/MAD stays unaffected by the same
        # minority-outlier margin, so this isolates the slope_dev path
        # from an arm_a_bail.
        stage, ctx, worker = self._make(tmp_path, monkeypatch, perturb={3: 3.0, 4: 5.0})
        stage.run(ctx)

        bundle = self._bundle(ctx)
        fill_stats = bundle["joint_stats"]["lrclib_fill"]
        assert fill_stats["eligible"] is False
        assert fill_stats["filled_lids"] == []

        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        dialogues = [
            line
            for line in ass_path.read_text(encoding="utf-8").splitlines()
            if line.startswith("Dialogue:")
        ]
        assert len(dialogues) == 5  # line 5 stays unplaced

    def test_no_lrc_on_disk_is_a_no_op(self, tmp_path, monkeypatch):
        stage, ctx, worker = self._make(tmp_path, monkeypatch, with_lrc=False)
        stage.run(ctx)

        bundle = self._bundle(ctx)
        assert "lrclib_fill" not in bundle["joint_stats"]
        assert "lrclib" not in bundle["lyrics"]

    def test_knob_off_skips_the_hook_even_with_lrc_present(self, tmp_path, monkeypatch):
        stage, ctx, worker = self._make(tmp_path, monkeypatch, with_lrc=True)
        stage._config.lrclib_fill = False
        stage.run(ctx)

        bundle = self._bundle(ctx)
        assert "lrclib_fill" not in bundle["joint_stats"]
        assert "lrclib" not in bundle["lyrics"]
        assert bundle["config"]["lrclib_fill"] is False

    def test_a_skip_marker_is_recorded_as_a_skip(self, tmp_path, monkeypatch):
        stage, ctx, worker = self._make(tmp_path, monkeypatch)
        lrclib.write_skip_marker(ctx.song_path.parent / "lyrics" / f"{ctx.song_path.stem}.lrc")

        stage.run(ctx)

        bundle = self._bundle(ctx)
        assert bundle["joint_stats"]["lrclib_fill"] == {"eligible": False, "reason": "skipped"}
        assert bundle["lyrics"]["lrclib"] == {"lrc_file": f"lyrics/{ctx.song_path.stem}.lrc"}

    def test_an_unreadable_lrc_records_why_and_fills_nothing(self, tmp_path, monkeypatch, caplog):
        # A corrupt .lrc (e.g. an interrupted copy leaving invalid UTF-8)
        # must not fail the align stage: the song ships without fills.
        stage, ctx, worker = self._make(tmp_path, monkeypatch)
        lrc = ctx.song_path.parent / "lyrics" / f"{ctx.song_path.stem}.lrc"
        lrc.write_bytes(b"[00:10.00]alpha\xff\xfe")

        with caplog.at_level("WARNING", logger="pikaraoke.pipeline.stages.lyric_align"):
            stage.run(ctx)

        assert any(lrc.name in r.getMessage() for r in caplog.records if r.levelname == "WARNING")

        bundle = self._bundle(ctx)
        assert bundle["joint_stats"]["lrclib_fill"] == {
            "eligible": False,
            "reason": "unreadable_lrc",
        }
        assert "lrclib" not in bundle["lyrics"]
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        dialogues = [
            line
            for line in ass_path.read_text(encoding="utf-8").splitlines()
            if line.startswith("Dialogue:")
        ]
        assert len(dialogues) == 5  # line 5 stays unplaced; nothing crashed

    def test_srt_route_never_runs_the_fill_hook(self, tmp_path, monkeypatch):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path)
        subs = ctx.song_path.parent / "subtitles"
        subs.mkdir()
        srt_path = subs / f"{ctx.song_path.stem}.en.srt"
        srt_path.write_text(
            "1\n00:00:10,000 --> 00:00:12,000\nglowing river\n"
            "\n2\n00:00:13,000 --> 00:00:15,000\nphantom parade\n",
            encoding="utf-8",
        )
        ctx.artifacts["lyrics_path"] = srt_path
        worker.align_refine.return_value = [
            {"word": "glowing", "start": 0.75, "end": 1.15},
            {"word": "river", "start": 1.75, "end": 2.15},
            {"word": "phantom", "start": 3.75, "end": 4.15},
            {"word": "parade", "start": 4.75, "end": 5.15},
        ]
        monkeypatch.setattr(la_mod, "run_ffmpeg", lambda cmd, _ctx, _phase: None)
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: 30.0)
        plan_fills = MagicMock()
        monkeypatch.setattr(la_mod.lrclib_fill, "plan_fills", plan_fills)

        stage.run(ctx)

        plan_fills.assert_not_called()


# ---------------------------------------------------------------------------
# Genius identity capture
# ---------------------------------------------------------------------------


class TestCaptureGeniusIdentity:
    """The debug bundle records the Genius id/title/artist when present."""

    def test_genius_artifact_lands_in_bundle(self, tmp_path):
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["lyrics_origin"] = "genius"
        ctx.artifacts["genius"] = {"id": 42, "title": "Hello", "artist": "World"}

        stage.run(ctx)

        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        bundle = json.loads(debug.read_text(encoding="utf-8"))
        assert bundle["lyrics"]["genius"] == {"id": 42, "title": "Hello", "artist": "World"}

    def test_absent_when_no_genius_artifact(self, tmp_path):
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        stage.run(ctx)

        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        bundle = json.loads(debug.read_text(encoding="utf-8"))
        assert "genius" not in bundle["lyrics"]


class TestCaptureLyricsLrclib:
    """The bundle records the LRCLIB record a custom sheet's text came from."""

    def test_the_artifact_lands_in_the_bundle_apart_from_the_timing_match(self, tmp_path):
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["lrclib_lyrics"] = {"id": 812, "edited": False}

        stage.run(ctx)

        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        lyrics = json.loads(debug.read_text(encoding="utf-8"))["lyrics"]
        assert lyrics["lrclib_lyrics"] == {"id": 812, "edited": False}
        assert "lrclib" not in lyrics

    def test_absent_when_the_lyrics_were_not_taken_from_a_record(self, tmp_path):
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        stage.run(ctx)

        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        assert "lrclib_lyrics" not in json.loads(debug.read_text(encoding="utf-8"))["lyrics"]


class TestCaptureMediaDuration:
    """Every route's bundle records the video's length, probed here when no
    earlier stage (the Genius route's LRCLIB or YTASR step) already did."""

    def _bundle(self, ctx) -> dict:
        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        return json.loads(debug.read_text(encoding="utf-8"))

    def test_probed_when_no_stage_recorded_it(self, tmp_path, monkeypatch):
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["lyrics_origin"] = "custom"
        probed = []
        monkeypatch.setattr(
            "pikaraoke.pipeline.stages.lyric_align.probe_duration",
            lambda path: probed.append(path) or 212.5,
        )

        stage.run(ctx)

        assert self._bundle(ctx)["media_duration_s"] == 212.5
        assert probed == [ctx.song_path]

    def test_an_earlier_probe_is_reused(self, tmp_path, monkeypatch):
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["media_duration_s"] = 190.0
        monkeypatch.setattr(
            "pikaraoke.pipeline.stages.lyric_align.probe_duration",
            MagicMock(side_effect=AssertionError("probed twice")),
        )

        stage.run(ctx)

        assert self._bundle(ctx)["media_duration_s"] == 190.0


class TestYoutubeSrtProvenance:
    """``youtube_srt_present`` reflects a *real* caption, never the stage's own
    generated SRT (which lands at the same ``subtitles/<stem>.srt`` path)."""

    def _gt(self, ctx) -> dict:
        debug = ctx.song_path.parent / "alignment_debug" / f"{ctx.song_path.stem}.json"
        return json.loads(debug.read_text(encoding="utf-8"))["ground_truth_refs"]

    def test_generated_srt_not_counted_as_caption(self, tmp_path):
        # No caption on disk -> the stage generates subtitles/song.srt itself.
        # That file must NOT be reported back as a YouTube caption, and the
        # write site leaves a provenance marker next to it.
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        stage.run(ctx)

        generated = ctx.song_path.parent / "subtitles" / f"{ctx.song_path.stem}.srt"
        assert generated.is_file()  # the stage did write its own SRT
        assert is_generated(generated)
        gt = self._gt(ctx)
        assert gt["youtube_srt_present"] is False
        assert gt["youtube_srt_path"] is None

    def test_stale_marked_srt_on_second_run_not_counted_as_caption(self, tmp_path):
        # Second-run regression: a marked SRT from a prior run is already on
        # disk. The probe must still record no real caption, and the stale
        # sidecar must be refreshed (rewritten + re-marked), not adopted.
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        subs = ctx.song_path.parent / "subtitles"
        subs.mkdir()
        stale_srt = subs / f"{ctx.song_path.stem}.srt"
        stale_srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nstale\n", encoding="utf-8")
        mark_generated(stale_srt)

        stage.run(ctx)

        gt = self._gt(ctx)
        assert gt["youtube_srt_present"] is False
        assert gt["youtube_srt_path"] is None
        assert is_generated(stale_srt)
        assert "stale" not in stale_srt.read_text(encoding="utf-8")

    def test_real_caption_counted(self, tmp_path):
        # A caption already on disk -> the stage skips generation and records
        # the real caption as present (but not the lyric source — it's a .txt).
        stage, ctx, _ = _make_stage_and_ctx(tmp_path)
        subs = ctx.song_path.parent / "subtitles"
        subs.mkdir()
        (subs / f"{ctx.song_path.stem}.srt").write_text(
            "1\n00:00:01,000 --> 00:00:02,000\nreal\n", encoding="utf-8"
        )

        stage.run(ctx)

        gt = self._gt(ctx)
        assert gt["youtube_srt_present"] is True
        assert gt["youtube_srt_is_lyric_source"] is False


# ---------------------------------------------------------------------------
# De-reverb retry gate (joint route)
# ---------------------------------------------------------------------------


class TestDereverbRetry:
    """Low transcribe yield → de-reverb the stem via the stem worker and
    re-transcribe on the dry stem, then align once on it; any retry failure
    keeps the wet-stem result."""

    def _make(self, tmp_path, monkeypatch, *, duration_s=60.0):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        # Fixture transcribe returns 2 words; over 60 s that is 2 wpm
        # (gate trips at 30), over 1 s it is 120 wpm (gate passes).
        stage, ctx, worker = _make_stage_and_ctx(tmp_path, dereverb_yield_wpm=30.0)
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: duration_s)
        return stage, ctx, worker, stage._stem_worker

    def test_low_yield_reruns_whisper_legs_on_dry_stem(self, tmp_path, monkeypatch):
        stage, ctx, worker, stem_worker = self._make(tmp_path, monkeypatch)
        dry = ctx.tmp_dir / "vocal_(Noreverb)_dereverb.wav"
        tail = ctx.tmp_dir / "vocal_(Reverb)_dereverb.wav"
        stem_worker.separate.return_value = (dry, tail)

        stage.run(ctx)

        stem_worker.separate.assert_called_once()
        sep_kwargs = stem_worker.separate.call_args.kwargs
        assert sep_kwargs["model_name"] == stage._config.dereverb_model_name
        assert sep_kwargs["wav_path"] == ctx.artifacts["vocal_wav"]
        # Transcribe ran twice (wet gate pass, then dry retry); align ran once,
        # on the adopted dry stem.
        assert worker.transcribe_words.call_count == 2
        assert worker.transcribe_words.call_args_list[1].kwargs["vocal_path"] == dry
        assert worker.align_refine.call_count == 1
        assert worker.align_refine.call_args.kwargs["vocal_path"] == dry
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        assert ass_path.exists()

    def test_dereverb_telemetry_lands_in_capture_bundle(self, tmp_path, monkeypatch):
        stage, ctx, worker, stem_worker = self._make(tmp_path, monkeypatch)
        stem_worker.separate.return_value = (
            ctx.tmp_dir / "v_(Noreverb).wav",
            ctx.tmp_dir / "v_(Reverb).wav",
        )
        stage.run(ctx)
        debug_dir = ctx.song_path.parent / "alignment_debug"
        bundles = list(debug_dir.glob("*.json"))
        assert len(bundles) == 1
        assert '"dereverb"' in bundles[0].read_text(encoding="utf-8")

    def test_high_yield_skips_retry(self, tmp_path, monkeypatch):
        stage, ctx, worker, stem_worker = self._make(tmp_path, monkeypatch, duration_s=1.0)
        stage.run(ctx)
        stem_worker.separate.assert_not_called()
        worker.align_refine.assert_called_once()
        worker.transcribe_words.assert_called_once()

    def test_retry_failure_keeps_wet_results(self, tmp_path, monkeypatch):
        stage, ctx, worker, stem_worker = self._make(tmp_path, monkeypatch)
        stem_worker.separate.side_effect = RuntimeError("stem worker died")
        stage.run(ctx)  # must not raise
        worker.align_refine.assert_called_once()
        worker.transcribe_words.assert_called_once()
        ass_path = ctx.song_path.parent / "karaoke" / f"{ctx.song_path.stem}.ass"
        assert ass_path.exists()

    def test_cancellation_propagates_not_degraded(self, tmp_path, monkeypatch):
        import threading

        from pikaraoke.pipeline.context import CancelToken, PipelineCancelled
        from pikaraoke.pipeline.workers.stem_worker import WorkerCancelledError

        stage, ctx, worker, stem_worker = self._make(tmp_path, monkeypatch)
        ctx.cancel = CancelToken(event=threading.Event())
        stem_worker.separate.side_effect = WorkerCancelledError("cancelled between chunks")
        with pytest.raises(PipelineCancelled):
            stage.run(ctx)

    def test_no_stem_worker_disables_gate(self, tmp_path, monkeypatch):
        stage, ctx, worker, _ = self._make(tmp_path, monkeypatch)
        stage._stem_worker = None
        stage.run(ctx)  # gate silently off — single wet pass
        worker.align_refine.assert_called_once()
        worker.transcribe_words.assert_called_once()


class TestDereverbCache:
    """``cache_dereverb_stem``: persist the dry stem on a miss, reuse it on a
    hit so the de-reverb separation runs only once per song."""

    def _make(self, tmp_path, monkeypatch, *, duration_s=60.0):
        import pikaraoke.pipeline.stages.lyric_align as la_mod

        stage, ctx, worker = _make_stage_and_ctx(tmp_path, dereverb_yield_wpm=30.0)
        stage._config.cache_dereverb_stem = True
        monkeypatch.setattr(la_mod, "_wav_duration", lambda _p: duration_s)
        # Fake ffmpeg: create whatever output path the command declares (last
        # arg) so the decode/transcode and the tmp->cache move succeed.
        monkeypatch.setattr(
            la_mod,
            "run_ffmpeg",
            lambda cmd, _ctx, _phase: Path(cmd[-1]).write_bytes(b""),
        )
        return stage, ctx, worker, stage._stem_worker

    @staticmethod
    def _cache_path(ctx):
        return ctx.song_path.parent / "dereverb" / f"{ctx.song_path.stem}---dereverb.m4a"

    def test_miss_separates_and_persists(self, tmp_path, monkeypatch):
        stage, ctx, worker, stem_worker = self._make(tmp_path, monkeypatch)
        dry = ctx.tmp_dir / "dry.wav"
        dry.write_bytes(b"")
        stem_worker.separate.return_value = (dry, ctx.tmp_dir / "tail.wav")

        stage.run(ctx)

        stem_worker.separate.assert_called_once()
        assert self._cache_path(ctx).is_file()

    def test_hit_reuses_cache_and_skips_separation(self, tmp_path, monkeypatch):
        stage, ctx, worker, stem_worker = self._make(tmp_path, monkeypatch)
        cache = self._cache_path(ctx)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"")  # pre-existing cached dry stem

        stage.run(ctx)

        stem_worker.separate.assert_not_called()
        # Transcribe ran twice (wet gate pass + dry retry); align ran once, on
        # the adopted dry stem.
        assert worker.transcribe_words.call_count == 2
        assert worker.align_refine.call_count == 1
        # The align's dry stem is the decoded cache, not a separation output.
        assert worker.align_refine.call_args.kwargs["vocal_path"] == (
            ctx.tmp_dir / f"{ctx.song_path.stem}_dereverb.wav"
        )


# ---------------------------------------------------------------------------
# The Chinese route: the CTC model times the lyric lines character by character
# ---------------------------------------------------------------------------

CHINESE_LINES = ["你好嗎", "我很好,謝謝 you"]  # 6 timed units: 你 好 嗎 我 很 好 謝 謝 you -> 9


def _chinese_stage_and_ctx(tmp_path, language="zh", lines=CHINESE_LINES, spans=None):
    stage, ctx, whisper = _make_stage_and_ctx(tmp_path)
    ctx.artifacts["language"] = language
    ctx.artifacts["lyrics_origin"] = "genius"
    ctx.artifacts["lyrics_path"].write_text("\n".join(lines) + "\n", encoding="utf-8")
    ctc = MagicMock()
    n_units = 9
    spans = spans if spans is not None else [(i * 1.0, i * 1.0 + 0.02) for i in range(n_units)]
    # Tests write a span as (start, end); the worker also returns the unit's score.
    ctc.align.return_value = [None if s is None else (*s, 0.9) for s in spans]
    room = MagicMock()
    room.for_chinese.return_value = ctc
    stage._gpu_room = room
    return stage, ctx, whisper, room, ctc


@pytest.fixture
def pass_through_onset_snap(monkeypatch):
    stats = {"onset": {"n_snapped": 0, "snaps": []}, "end": {"n_extended": 0, "extends": []}}
    snap = MagicMock(side_effect=lambda objs, _path, **kw: (objs, stats))
    monkeypatch.setattr("pikaraoke.pipeline.stages.lyric_align.snap_line_edges", snap)
    return snap


@pytest.fixture(autouse=True)
def _models_on_disk(monkeypatch):
    monkeypatch.setattr(chinese_models, "status", lambda language: (chinese_models.READY, None))
    monkeypatch.setattr(chinese_models, "is_downloading", lambda language: False)


class TestChineseRoute:
    def test_the_ctc_model_times_the_units_and_whisper_is_not_called(
        self, tmp_path, pass_through_onset_snap
    ):
        stage, ctx, whisper, room, ctc = _chinese_stage_and_ctx(tmp_path)

        stage.run(ctx)

        room.for_chinese.assert_called_once_with("zh")
        room.for_whisper.assert_not_called()
        [call] = ctc.align.call_args_list
        assert call.args[0] == ctx.artifacts["vocal_wav"]
        assert call.args[1] == ["你", "好", "嗎", "我", "很", "好", "謝", "謝", "you"]
        whisper.align_refine.assert_not_called()
        whisper.transcribe_words.assert_not_called()
        assert ctx.artifacts["lyric_method"] == "genius+ctc"
        ass = (ctx.song_path.parent / "karaoke" / "song.ass").read_text(encoding="utf-8")
        assert len([x for x in ass.splitlines() if x.startswith("Dialogue:")]) == 2
        for character in "你好嗎我很謝":
            assert character in ass

    def test_the_edge_snap_runs_on_the_lines_with_the_stem(self, tmp_path, pass_through_onset_snap):
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path)

        stage.run(ctx)

        [call] = pass_through_onset_snap.call_args_list
        assert [o["source"] for o in call.args[0]] == ["ctc", "ctc"]
        assert call.args[1] == ctx.artifacts["vocal_wav"]
        assert "samples" not in call.kwargs  # the held-note rule was never heard on Chinese

    def test_the_bundle_records_both_snaps(self, tmp_path, pass_through_onset_snap):
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path)

        stage.run(ctx)

        ctc = _read_bundle(ctx)["ctc"]
        assert ctc["onset_snap"] == {"n_snapped": 0, "snaps": []}
        assert ctc["end_snap"] == {"n_extended": 0, "extends": []}

    def test_a_held_last_character_is_lengthened_on_one_envelope_decode(
        self, tmp_path, monkeypatch
    ):
        # The voice sings 1.0-4.0 s; the model clipped the last character of line 1 to 0.02 s.
        spans = [(1.0, 1.3), (1.5, 1.8), (2.0, 2.02)] + [(6.0 + i, 6.3 + i) for i in range(6)]
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path, spans=spans)
        env = np.full(int(10.0 / HOP_S), -60.0)
        env[int(1.0 / HOP_S) : int(4.0 / HOP_S)] = -28.0
        decode = MagicMock(return_value=env)
        monkeypatch.setattr("pikaraoke.lib.onset_snap.rms_envelope_db", decode)

        stage.run(ctx)

        decode.assert_called_once()
        ctc = _read_bundle(ctx)["ctc"]
        assert ctc["end_snap"]["n_extended"] == 1
        [extend] = ctc["end_snap"]["extends"]
        assert extend["extend_s"] > 1.5
        ass = (ctx.song_path.parent / "karaoke" / "song.ass").read_text(encoding="utf-8")
        first = next(x for x in ass.splitlines() if x.startswith("Dialogue:"))
        durations = [int(m) for m in re.findall(r"\\kf?(\d+)", first)]
        assert durations[-1] > 150  # centiseconds: the held character now sweeps its full note

    def test_units_the_model_gave_no_timing_are_placed_between_their_neighbours(
        self, tmp_path, pass_through_onset_snap
    ):
        spans = [(1.0, 1.02), None, None, (4.0, 4.02)] + [(5.0 + i, 5.02 + i) for i in range(5)]
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path, spans=spans)

        stage.run(ctx)

        bundle = _read_bundle(ctx)
        assert bundle["ctc"]["untimed_count"] == 2
        assert bundle["ctc"]["units"][1] is None
        assert bundle["ctc"]["units"][0] == [1.0, 1.02, 0.9]
        [first, _second] = pass_through_onset_snap.call_args.args[0]
        starts = [w["start"] for w in first["words"]]
        assert starts == pytest.approx([1.0, 2.0, 3.0])

    def test_the_bundle_records_the_model_and_the_long_sweeps(
        self, tmp_path, pass_through_onset_snap
    ):
        spans = [(0.0, 0.02), (9.0, 9.02), (9.5, 9.52)] + [(10.0 + i, 10.02 + i) for i in range(6)]
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path, language="yue", spans=spans)

        stage.run(ctx)

        bundle = _read_bundle(ctx)
        ctc = bundle["ctc"]
        model = chinese_models.MODELS["yue"]
        assert (ctc["language"], ctc["repo"], ctc["revision"]) == (
            "yue",
            model.repo,
            model.revision,
        )
        assert ctc["unit_count"] == 9
        assert ctc["long_sweeps"] == [{"line": 0, "unit": 0, "gap": 9.0}]
        assert bundle["pipeline_decisions"]["method_used"] == "ctc"
        assert bundle["schema_version"] == SCHEMA_VERSION

    def test_a_long_sweep_is_warned_about(self, tmp_path, pass_through_onset_snap, caplog):
        spans = [(0.0, 0.02), (9.0, 9.02), (9.5, 9.52)] + [(10.0 + i, 10.02 + i) for i in range(6)]
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path, spans=spans)

        with caplog.at_level("WARNING"):
            stage.run(ctx)

        assert "held for over 5 s" in caplog.text and "line 1" in caplog.text

    def test_a_line_the_model_is_unsure_of_is_warned_about(
        self, tmp_path, pass_through_onset_snap, caplog
    ):
        stage, ctx, _whisper, _room, ctc = _chinese_stage_and_ctx(tmp_path)
        spans = ctc.align.return_value
        # Line 2 holds units 3-8; they score 0.0005, line 1 stays at 0.9.
        ctc.align.return_value = [
            (*span[:2], 0.0005) if i >= 3 else span for i, span in enumerate(spans)
        ]

        with caplog.at_level("WARNING"):
            stage.run(ctx)

        assert "unsure of" in caplog.text and "first: line 2" in caplog.text
        # Kept unrounded: 3 places would make it 0.0 or 0.001.
        assert _read_bundle(ctx)["ctc"]["units"][3][2] == 0.0005

    def test_a_line_with_nothing_to_time_is_recorded_and_warned_about(
        self, tmp_path, pass_through_onset_snap, caplog
    ):
        lines = ["你好嗎", "사랑해", "我很好,謝謝 you"]
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path, lines=lines)

        with caplog.at_level("WARNING"):
            stage.run(ctx)

        assert _read_bundle(ctx)["ctc"]["unshown_lines"] == [1]
        assert "not shown (first: line 2)" in caplog.text

    def test_the_youtube_caption_is_not_recorded_as_used(self, tmp_path, pass_through_onset_snap):
        stage, ctx, *_ = _chinese_stage_and_ctx(tmp_path)
        ctx.artifacts["ytasr"] = {"asr_file": "subtitles/song.en.asr.json3", "n_words": 40}

        stage.run(ctx)

        assert "ytasr" not in _read_bundle(ctx)["lyrics"]

    def test_a_cancel_before_the_model_swap_skips_it(self, tmp_path):
        stage, ctx, _whisper, room, _ctc = _chinese_stage_and_ctx(tmp_path)
        ctx.cancel = CancelToken(event=threading.Event())
        ctx.cancel.cancel()

        with pytest.raises(PipelineCancelled):
            stage.run(ctx)

        room.for_chinese.assert_not_called()

    def test_a_cancel_during_the_align_stops_the_job(self, tmp_path, pass_through_onset_snap):
        stage, ctx, _whisper, _room, ctc = _chinese_stage_and_ctx(tmp_path)
        ctx.cancel = CancelToken(event=threading.Event())
        ctc.align.side_effect = AlignmentCancelledError("cancelled")

        with pytest.raises(PipelineCancelled):
            stage.run(ctx)

        assert not (ctx.song_path.parent / "karaoke").exists()

    def test_the_cancel_event_goes_to_the_worker(self, tmp_path, pass_through_onset_snap):
        stage, ctx, _whisper, _room, ctc = _chinese_stage_and_ctx(tmp_path)
        ctx.cancel = CancelToken(event=threading.Event())

        stage.run(ctx)

        assert ctc.align.call_args.args[2] is ctx.cancel.event

    def test_a_srt_sheet_is_timed_from_its_text_and_not_its_cue_times(
        self, tmp_path, pass_through_onset_snap
    ):
        stage, ctx, whisper, room, ctc = _chinese_stage_and_ctx(tmp_path)
        srt = tmp_path / "song.zh.srt"
        srt.write_text(
            "1\n00:00:01,000 --> 00:00:03,000\n你好嗎\n\n2\n00:00:05,000 --> 00:00:07,000\n我很好\n",
            encoding="utf-8",
        )
        ctx.artifacts["lyrics_path"] = srt
        ctc.align.return_value = [(i * 1.0, i * 1.0 + 0.02, 0.9) for i in range(6)]

        stage.run(ctx)

        assert ctc.align.call_args.args[1] == ["你", "好", "嗎", "我", "很", "好"]
        whisper.align_refine.assert_not_called()


class TestChineseModelWait:
    def test_a_running_download_is_waited_for(self, tmp_path, pass_through_onset_snap, monkeypatch):
        stage, ctx, _whisper, room, _ctc = _chinese_stage_and_ctx(tmp_path)
        answers = iter([True, True, False])
        monkeypatch.setattr(chinese_models, "is_downloading", lambda language: next(answers))
        ctx.cancel = CancelToken(event=threading.Event())
        waits = []
        monkeypatch.setattr(ctx.cancel.event, "wait", waits.append)

        stage.run(ctx)

        assert waits == [1.0, 1.0]
        room.for_chinese.assert_called_once()

    def test_a_cancel_while_waiting_stops_the_job(self, tmp_path, monkeypatch):
        stage, ctx, _whisper, room, _ctc = _chinese_stage_and_ctx(tmp_path)
        monkeypatch.setattr(chinese_models, "is_downloading", lambda language: True)
        ctx.cancel = CancelToken(event=threading.Event())
        ctx.cancel.cancel()

        with pytest.raises(PipelineCancelled):
            stage.run(ctx)

        room.for_chinese.assert_not_called()

    @pytest.mark.parametrize("state", ["failed", "missing"])
    def test_a_model_that_is_not_there_puts_the_song_on_the_pick_list(
        self, tmp_path, monkeypatch, state
    ):
        stage, ctx, _whisper, room, _ctc = _chinese_stage_and_ctx(tmp_path)
        monkeypatch.setattr(chinese_models, "status", lambda language: (state, "no space left"))

        with pytest.raises(PickNeeded, match="not downloaded"):
            stage.run(ctx)

        room.for_chinese.assert_not_called()


class TestWhisperRoomCalls:
    def test_a_song_that_is_not_chinese_asks_for_whisper_before_its_first_call(self, tmp_path):
        stage, ctx, whisper = _make_stage_and_ctx(tmp_path)
        order = []
        stage._gpu_room = MagicMock()
        stage._gpu_room.for_whisper.side_effect = lambda: order.append("room")
        whisper.transcribe_words.side_effect = lambda *a, **k: order.append("whisper") or []

        stage.run(ctx)

        assert order[0] == "room"
        stage._gpu_room.for_chinese.assert_not_called()

    def test_a_language_with_lyrics_that_are_not_chinese_text_takes_the_whisper_route(
        self, tmp_path
    ):
        stage, ctx, whisper = _make_stage_and_ctx(tmp_path)
        ctx.artifacts["language"] = "zh"  # hello world: an English song with a needless pick
        stage._gpu_room = MagicMock()

        stage.run(ctx)

        stage._gpu_room.for_whisper.assert_called_once()
        stage._gpu_room.for_chinese.assert_not_called()
        whisper.align_refine.assert_called_once()

    def test_a_cancel_before_whisper_comes_back_skips_the_swap(self, tmp_path):
        stage, ctx, _whisper = _make_stage_and_ctx(tmp_path)
        stage._gpu_room = MagicMock()
        ctx.cancel = CancelToken(event=threading.Event())
        ctx.cancel.cancel()

        with pytest.raises(PipelineCancelled):
            stage.run(ctx)

        stage._gpu_room.for_whisper.assert_not_called()

    def test_with_no_room_a_chinese_song_takes_the_normal_route(self, tmp_path):
        stage, ctx, whisper, _room, _ctc = _chinese_stage_and_ctx(tmp_path)
        stage._gpu_room = None

        stage.run(ctx)

        whisper.align_refine.assert_called_once()
