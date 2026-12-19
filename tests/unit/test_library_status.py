"""Unit tests for pikaraoke/lib/library_status.py -- status, overview counts, history.

Bundles are written to ``tmp_path``; nothing here touches the network.
"""

import json
from pathlib import Path

import pytest

from pikaraoke.lib import library_status, lrclib
from pikaraoke.lib.alignment_capture import SCHEMA_VERSION
from pikaraoke.lib.version_pin import Pin, write_pin

VID = "dQw4w9WgXcQ"


def make_video(folder: Path, stem: str = f"Song---{VID}") -> Path:
    video = folder / f"{stem}.mp4"
    video.write_bytes(b"")
    return video


def write_bundle(root: Path, stem: str, **fields) -> None:
    bundle = {"schema_version": SCHEMA_VERSION, "captured_at": "2026-10-01T00:00:00Z"}
    bundle.update(fields)
    path = root / "alignment_debug" / f"{stem}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle), encoding="utf-8")


def summary(line_count: int, lines_timed: int) -> dict:
    return {"output_summary": {"line_count": line_count, "lines_with_words": lines_timed}}


class TestCategory:
    def test_current_bundle(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem)
        status = library_status.song_status(video)
        assert status.category == "current"
        assert status.youtube_id == VID

    def test_older_schema_is_behind(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, schema_version=SCHEMA_VERSION - 1)
        assert library_status.song_status(video).category == "behind"

    def test_bundle_without_a_version_is_behind(self, tmp_path):
        video = make_video(tmp_path)
        path = tmp_path / "alignment_debug" / f"{video.stem}.json"
        path.parent.mkdir()
        path.write_text("{}", encoding="utf-8")
        assert library_status.song_status(video).category == "behind"

    @pytest.mark.parametrize("version", [SCHEMA_VERSION, SCHEMA_VERSION - 1])
    def test_a_pinned_song_is_restored_whatever_its_version(self, tmp_path, version):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, schema_version=version)
        write_pin(tmp_path, video.stem, Pin("2026-11-12T00:00:00Z", "20261201T000000Z"))

        status = library_status.song_status(video)

        assert status.category == "restored"
        assert status.restored == "2026-11-12T00:00:00Z"
        assert status.older_code == (version < SCHEMA_VERSION)

    def test_a_song_with_no_pin_is_not_restored(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, schema_version=SCHEMA_VERSION - 1)

        status = library_status.song_status(video)

        assert (status.category, status.restored, status.older_code) == ("behind", None, True)

    def test_karaoke_file_without_a_bundle_is_no_lyrics(self, tmp_path):
        video = make_video(tmp_path)
        (tmp_path / "karaoke").mkdir()
        (tmp_path / "karaoke" / f"{video.stem}.ass").write_text("", encoding="utf-8")
        assert library_status.song_status(video).category == "no_lyrics"

    def test_nothing_made_yet_is_not_processed(self, tmp_path):
        video = make_video(tmp_path)
        status = library_status.song_status(video)
        assert status.category == "not_processed"
        assert status.lrclib_state == "n/a"
        assert status.guessed is None
        assert not status.poor

    def test_unreadable_bundle_counts_as_no_bundle(self, tmp_path):
        video = make_video(tmp_path)
        path = tmp_path / "alignment_debug" / f"{video.stem}.json"
        path.parent.mkdir()
        path.write_text("{not json", encoding="utf-8")
        assert library_status.song_status(video).category == "not_processed"


class TestChineseLyrics:
    @pytest.mark.parametrize(
        "lines, expected",
        [
            (["故事的小黃花", "從出生那年就飄著"], True),
            (["夢を見ていた", "君の声が聞こえる"], False),
            (["Hello", "world", "again", "晴天"], False),
            ([], False),
        ],
    )
    def test_the_bundles_lyric_lines_say_whether_the_song_is_chinese(
        self, tmp_path, lines, expected
    ):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "genius", "lines": lines})
        assert library_status.song_status(video).chinese_lyrics is expected

    def test_a_song_with_no_bundle_is_not(self, tmp_path):
        assert library_status.song_status(make_video(tmp_path)).chinese_lyrics is False


class TestLongSweeps:
    def test_a_ctc_bundle_counts_the_characters_swept_for_over_five_seconds(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path, video.stem, ctc={"long_sweeps": [{"line": 3, "unit": 1, "gap": 6.2}]}
        )
        assert library_status.song_status(video).long_sweeps == 1

    def test_other_bundles_have_none(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem)
        assert library_status.song_status(video).long_sweeps == 0


class TestUnsureLines:
    """A Chinese line with a long sweep is timed, but counts as not timed (ruling 29)."""

    def status(self, tmp_path, sweeps, line_count=26):
        video = make_video(tmp_path)
        ctc = None if sweeps is None else {"long_sweeps": sweeps}
        write_bundle(
            tmp_path,
            video.stem,
            ctc=ctc,
            **summary(line_count=line_count, lines_timed=line_count),
        )
        return library_status.song_status(video)

    @staticmethod
    def sweeps(*lines):
        return [{"line": line, "unit": 0, "gap": 6.0} for line in lines]

    def test_a_song_with_sweeps_in_four_of_its_lines_is_poor(self, tmp_path):
        # Two sweeps in line 20 count it once: #2 on its Genius text.
        status = self.status(tmp_path, self.sweeps(17, 18, 19, 20, 20))
        assert (status.long_sweeps, status.unsure_lines, status.guessed) == (5, 4, 4)
        assert status.poor

    def test_three_lines_of_twenty_six_are_not_poor(self, tmp_path):
        status = self.status(tmp_path, self.sweeps(3, 9, 12))
        assert (status.guessed, status.poor) == (3, False)

    def test_a_bundle_with_no_ctc_section_is_unchanged(self, tmp_path):
        status = self.status(tmp_path, None)
        assert (status.unsure_lines, status.guessed, status.poor) == (0, 0, False)


class TestLowConfidenceLines:
    """A Chinese line whose mean unit score is under 0.002 counts as unsure (ruling 34)."""

    LINES = ["你好嗎", "再見", "天涯", "之外"]

    def status(self, tmp_path, units, sweeps=()):
        video = make_video(tmp_path)
        ctc = {"long_sweeps": list(sweeps)}
        if units is not None:
            ctc["units"] = units
        write_bundle(
            tmp_path,
            video.stem,
            lyrics={"origin": "genius", "lines": self.LINES},
            ctc=ctc,
            **summary(line_count=4, lines_timed=4),
        )
        return library_status.song_status(video)

    @staticmethod
    def units(*scores):
        return [None if s is None else [0.0, 0.1, s] for s in scores]

    def test_a_low_mean_line_is_unsure(self, tmp_path):
        # Line 1 (再見) averages 0.001; the others are well above.
        status = self.status(tmp_path, self.units(0.5, 0.5, 0.5, 0.0, 0.002, 0.4, 0.4, 0.4, 0.4))
        assert (status.unsure_lines, status.guessed) == (1, 1)

    def test_a_line_with_a_sweep_and_a_low_mean_counts_once(self, tmp_path):
        sweeps = [{"line": 1, "unit": 0, "gap": 6.0}, {"line": 2, "unit": 0, "gap": 6.0}]
        status = self.status(
            tmp_path, self.units(0.5, 0.5, 0.5, 0.0, 0.0, 0.4, 0.4, 0.4, 0.4), sweeps
        )
        assert status.unsure_lines == 2

    def test_the_cutoff_boundary(self, tmp_path):
        rest = [0.5, 0.5, 0.5, 0.4, 0.4, 0.4, 0.4]
        under = self.status(tmp_path, self.units(*rest[:3], 0.001, 0.002, *rest[3:]))
        assert under.unsure_lines == 1
        (tmp_path / "b").mkdir()
        on = self.status(tmp_path / "b", self.units(*rest[:3], 0.002, 0.002, *rest[3:]))
        assert on.unsure_lines == 0

    def test_a_bundle_with_no_scores_counts_sweeps_only(self, tmp_path):
        sweeps = [{"line": 0, "unit": 0, "gap": 6.0}]
        assert self.status(tmp_path, None, sweeps).unsure_lines == 1

    def test_a_unit_count_that_differs_is_logged_and_counts_sweeps_only(self, tmp_path, caplog):
        caplog.set_level("DEBUG", logger="pikaraoke.lib.library_status")
        status = self.status(tmp_path, self.units(0.0, 0.0))
        assert status.unsure_lines == 0
        assert "scores ignored" in caplog.text

    def test_a_bundle_from_before_scores_counts_sweeps_only(self, tmp_path):
        # Units written as [start, end]: no line reads as untimed or unsure.
        sweeps = [{"line": 0, "unit": 0, "gap": 6.0}]
        units = [[0.0, 0.1]] * 9
        assert self.status(tmp_path, units, sweeps).unsure_lines == 1

    def test_a_line_the_model_timed_none_of_is_unsure(self, tmp_path):
        # Line 1 (再見): both units untimed, filled in between their neighbours.
        status = self.status(tmp_path, self.units(0.5, 0.5, 0.5, None, None, 0.4, 0.4, 0.4, 0.4))
        assert (status.unsure_lines, status.guessed) == (1, 1)

    def test_four_low_lines_of_a_26_line_song_make_it_poor(self, tmp_path):
        # #2's shape on a 4-line sheet is too small; check the share on 26 lines instead.
        lines = [f"字{n}" for n in range(26)]
        video = make_video(tmp_path)
        units = [[0.0, 0.1, 0.0 if n < 4 else 0.5] for n in range(26)]
        write_bundle(
            tmp_path,
            video.stem,
            lyrics={"origin": "genius", "lines": lines},
            ctc={"units": units},
            **summary(line_count=26, lines_timed=26),
        )
        status = library_status.song_status(video)
        assert (status.unsure_lines, status.poor) == (4, True)


class TestPoor:
    def test_exactly_the_threshold_is_poor(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, **summary(line_count=20, lines_timed=17))
        status = library_status.song_status(video)
        assert status.guessed == 3
        assert status.poor

    def test_just_under_the_threshold_is_not_poor(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, **summary(line_count=21, lines_timed=18))
        status = library_status.song_status(video)
        assert status.guessed == 3
        assert not status.poor

    def test_fully_timed_is_not_poor(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, **summary(line_count=10, lines_timed=10))
        assert not library_status.song_status(video).poor

    def test_a_summary_missing_the_timed_count_is_not_poor(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, output_summary={"line_count": 10})
        status = library_status.song_status(video)
        assert status.guessed is None
        assert not status.poor

    def test_a_bundle_with_no_lines_is_not_poor(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, **summary(line_count=0, lines_timed=0))
        assert not library_status.song_status(video).poor


class TestTimedBy:
    def test_joint_song_reports_who_won_each_line(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            pipeline_decisions={"method_used": "joint"},
            joint_stats={"align_won": 30, "transcribe_won": 5, "ytasr_won": 2},
        )
        status = library_status.song_status(video)
        assert status.method == "joint"
        assert status.timed_by == {"aligner": 30, "transcription": 5, "captions": 2}

    def test_lines_the_evidence_veto_dropped_are_not_the_aligners(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            pipeline_decisions={"method_used": "joint"},
            joint_stats={
                "align_won": 22,
                "transcribe_won": 0,
                "ytasr_won": 0,
                "evidence_veto": {"n_vetoed": 4},
            },
            **summary(line_count=42, lines_timed=18),
        )
        assert library_status.song_status(video).timed_by["aligner"] == 18

    def test_the_veto_cannot_take_the_aligner_below_zero(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            pipeline_decisions={"method_used": "joint"},
            joint_stats={"align_won": 1, "evidence_veto": {"n_vetoed": 3}},
        )
        assert library_status.song_status(video).timed_by["aligner"] == 0

    def test_cue_align_song_has_no_split(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, pipeline_decisions={"method_used": "cue_align"})
        status = library_status.song_status(video)
        assert status.method == "cue_align"
        assert status.timed_by is None


def cue_bundle(
    video: Path,
    tmp_path: Path,
    repace: dict,
    line_count: int = 20,
    backing: dict | None = None,
    **fields,
) -> None:
    write_bundle(
        tmp_path,
        video.stem,
        pipeline_decisions={"method_used": "cue_align"},
        joint_stats={"repace": repace, **({"backing": backing} if backing else {})},
        **summary(line_count=line_count, lines_timed=line_count),
        **fields,
    )


class TestCueLines:
    def test_lines_are_split_by_how_they_were_timed(self, tmp_path):
        video = make_video(tmp_path)
        cue_bundle(video, tmp_path, {"n_realigned": 3, "n_repaced": 2})
        status = library_status.song_status(video)
        assert status.cue_lines == {"aligned": 15, "realigned": 3, "paced": 2, "added": 0}

    def test_paced_lines_count_as_guessed(self, tmp_path):
        video = make_video(tmp_path)
        cue_bundle(video, tmp_path, {"n_repaced": 2})
        assert library_status.song_status(video).guessed == 2

    def test_paced_lines_add_to_the_lines_with_no_words(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            pipeline_decisions={"method_used": "cue_align"},
            joint_stats={"repace": {"n_repaced": 2}},
            **summary(line_count=20, lines_timed=19),
        )
        status = library_status.song_status(video)
        assert status.cue_lines["aligned"] == 17
        assert status.guessed == 3

    def test_the_poor_share_counts_paced_lines(self, tmp_path):
        poor, fine = make_video(tmp_path, "A---aaaaaaaaaaa"), make_video(
            tmp_path, "B---bbbbbbbbbbb"
        )
        cue_bundle(poor, tmp_path, {"n_repaced": 3})
        cue_bundle(fine, tmp_path, {"n_repaced": 2})
        assert library_status.song_status(poor).poor
        assert not library_status.song_status(fine).poor

    def test_an_added_line_is_counted_apart_from_the_lines_it_was_paced_or_realigned_with(
        self, tmp_path
    ):
        video = make_video(tmp_path)
        repace = {
            "n_realigned": 3,
            "realigned_line_ids": [1, 2, 6],
            "n_repaced": 3,
            "repaced_line_ids": [4, 5, 9],
        }
        # Lines 5 and 6 were added; the caption's own lines are 0-4 and 7+.
        old_line_ids = [0, 1, 2, 3, 4, None, None] + list(range(5, 18))
        cue_bundle(video, tmp_path, repace, backing={"old_line_ids": old_line_ids})
        status = library_status.song_status(video)
        assert status.cue_lines == {"aligned": 14, "realigned": 2, "paced": 2, "added": 2}
        assert status.guessed == 2

    def test_added_lines_alone_do_not_make_a_song_poor(self, tmp_path):
        video = make_video(tmp_path)
        repace = {"n_repaced": 4, "repaced_line_ids": [16, 17, 18, 19]}
        cue_bundle(video, tmp_path, repace, backing={"old_line_ids": [0] * 16 + [None] * 4})
        status = library_status.song_status(video)
        assert status.guessed == 0
        assert not status.poor

    def test_a_bundle_without_repace_stats_has_every_line_aligned(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            pipeline_decisions={"method_used": "cue_align"},
            **summary(line_count=20, lines_timed=20),
        )
        status = library_status.song_status(video)
        assert status.cue_lines == {"aligned": 20, "realigned": 0, "paced": 0, "added": 0}
        assert status.guessed == 0

    def test_a_joint_song_has_no_cue_fields(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            pipeline_decisions={"method_used": "joint"},
            joint_stats={"repace": {"n_repaced": 5}},
            **summary(line_count=20, lines_timed=18),
        )
        status = library_status.song_status(video)
        assert status.cue_lines is None
        assert status.words_missing is None and status.words_guessed is None
        assert status.guessed == 2


class TestCueWords:
    ALIGN_LINES = ["one two three", "four five", "six seven", "(ooh)"]

    def test_an_older_bundle_counts_the_words_its_lines_lack(self, tmp_path):
        video = make_video(tmp_path)
        cue_bundle(
            video,
            tmp_path,
            {},
            lyrics={"align_lines": self.ALIGN_LINES},
            output_line_timings=[
                {"line_id": 0, "n_words": 1},
                {"line_id": 1, "n_words": 2},
                {"line_id": 2, "n_words": 1},
            ],
        )
        status = library_status.song_status(video)
        assert (status.words_missing, status.words_missing_lines) == (3, 2)
        assert status.words_guessed is None

    def test_a_line_with_no_words_is_not_counted_as_missing_words(self, tmp_path):
        video = make_video(tmp_path)
        cue_bundle(
            video,
            tmp_path,
            {},
            lyrics={"align_lines": self.ALIGN_LINES},
            output_line_timings=[{"line_id": 0, "n_words": 0}, {"line_id": 1, "n_words": 2}],
        )
        status = library_status.song_status(video)
        assert (status.words_missing, status.words_missing_lines) == (0, 0)

    def test_a_bundle_without_line_timings_misses_no_words(self, tmp_path):
        video = make_video(tmp_path)
        cue_bundle(video, tmp_path, {})
        status = library_status.song_status(video)
        assert (status.words_missing, status.words_missing_lines) == (0, 0)

    def test_a_newer_bundle_reports_the_words_it_guessed(self, tmp_path):
        video = make_video(tmp_path)
        cue_bundle(
            video,
            tmp_path,
            {"n_guessed_words": 5, "guessed_word_line_ids": [3, 7]},
            lyrics={"align_lines": self.ALIGN_LINES},
            output_line_timings=[{"line_id": 0, "n_words": 1}],
        )
        status = library_status.song_status(video)
        assert (status.words_guessed, status.words_guessed_lines) == (5, 2)
        assert status.words_missing is None


class TestLrclibState:
    def genius_bundle(self, tmp_path, *, lrclib_meta=None, fill=None) -> Path:
        video = make_video(tmp_path)
        lyrics = {"origin": "genius", "genius": {"id": 7, "title": "T", "artist": "A"}}
        if lrclib_meta is not None:
            lyrics["lrclib"] = lrclib_meta
        write_bundle(tmp_path, video.stem, lyrics=lyrics, joint_stats={"lrclib_fill": fill or {}})
        return video

    def test_used_when_the_fill_was_eligible(self, tmp_path):
        video = self.genius_bundle(
            tmp_path,
            lrclib_meta={"lrc_file": "x.lrc", "trackName": "T", "id": 5},
            fill={"eligible": True, "filled_lids": [3, 4]},
        )
        status = library_status.song_status(video)
        assert status.lrclib_state == "used"
        assert status.lrclib_filled == 2
        assert status.lrclib_reason is None
        assert status.lrclib["trackName"] == "T"

    def test_rejected_carries_the_reason(self, tmp_path):
        video = self.genius_bundle(
            tmp_path,
            lrclib_meta={"lrc_file": "x.lrc", "id": 5},
            fill={"eligible": False, "reason": "duration_mismatch"},
        )
        status = library_status.song_status(video)
        assert status.lrclib_state == "rejected"
        assert status.lrclib_reason == "duration_mismatch"
        assert status.lrclib_filled == 0

    def test_none_when_there_was_no_match(self, tmp_path):
        video = self.genius_bundle(tmp_path)
        assert library_status.song_status(video).lrclib_state == "none"

    def test_skipped_when_the_disk_holds_a_skip_marker(self, tmp_path):
        video = self.genius_bundle(tmp_path, lrclib_meta={"lrc_file": "x.lrc"})
        lrclib.write_skip_marker(tmp_path / "lyrics" / f"{video.stem}.lrc")
        assert library_status.song_status(video).lrclib_state == "skipped"

    def test_a_real_lrc_on_disk_is_not_a_skip(self, tmp_path):
        video = self.genius_bundle(tmp_path, lrclib_meta={"lrc_file": "x.lrc", "id": 5})
        lrc = tmp_path / "lyrics" / f"{video.stem}.lrc"
        lrc.parent.mkdir()
        lrc.write_text("[00:01.00]hello\n", encoding="utf-8")
        assert library_status.song_status(video).lrclib_state == "rejected"

    def test_an_lrc_that_is_not_utf8_is_unreadable_whatever_the_bundle_recorded(self, tmp_path):
        # It blocks every later search (ensure_lrc keeps it), so the disk wins over the bundle.
        video = self.genius_bundle(tmp_path, lrclib_meta={"lrc_file": "x.lrc", "id": 5})
        lrc = tmp_path / "lyrics" / f"{video.stem}.lrc"
        lrc.parent.mkdir()
        lrc.write_bytes("[ti:Caf\xe9]\n[00:01.00]hello\n".encode("cp1252"))

        assert library_status.song_status(video).lrclib_state == "unreadable"

    def test_a_marker_reference_is_not_a_match(self, tmp_path):
        # The pipeline records a skip marker as {"lrc_file": ...} with no id.
        video = self.genius_bundle(tmp_path, lrclib_meta={"lrc_file": "lyrics/x.lrc"})

        status = library_status.song_status(video)

        assert status.lrclib is None
        assert status.lrclib_state == "none"  # not "rejected": nothing was rejected

    def test_a_marker_reference_with_the_marker_on_disk_is_skipped_with_no_match(self, tmp_path):
        video = self.genius_bundle(tmp_path, lrclib_meta={"lrc_file": "lyrics/x.lrc"})
        lrclib.write_skip_marker(tmp_path / "lyrics" / f"{video.stem}.lrc")

        status = library_status.song_status(video)

        assert status.lrclib is None
        assert status.lrclib_state == "skipped"

    def test_not_applicable_to_a_caption_song(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "srt"})
        assert library_status.song_status(video).lrclib_state == "n/a"

    def test_not_applicable_to_a_movie_subtitles_song_whatever_is_on_disk(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "movie_srt", "lrclib": {"id": 5}})
        lrclib.write_skip_marker(tmp_path / "lyrics" / f"{video.stem}.lrc")

        assert library_status.song_status(video).lrclib_state == "n/a"

    def custom_bundle(self, tmp_path, *, lrclib_meta=None, fill=None) -> Path:
        video = make_video(tmp_path)
        lyrics = {"origin": "custom", "lines": ["one", "two"]}
        if lrclib_meta is not None:
            lyrics["lrclib"] = lrclib_meta
        write_bundle(tmp_path, video.stem, lyrics=lyrics, joint_stats={"lrclib_fill": fill or {}})
        return video

    def test_a_custom_song_has_the_same_states_as_a_genius_one(self, tmp_path):
        for name in ("used", "rejected", "none"):
            (tmp_path / name).mkdir()
        used = self.custom_bundle(
            tmp_path / "used",
            lrclib_meta={"lrc_file": "x.lrc", "id": 5},
            fill={"eligible": True, "filled_lids": [3]},
        )
        rejected = self.custom_bundle(
            tmp_path / "rejected",
            lrclib_meta={"lrc_file": "x.lrc", "id": 5},
            fill={"eligible": False, "reason": "no_mapping"},
        )
        none = self.custom_bundle(tmp_path / "none")

        states = [library_status.song_status(v) for v in (used, rejected, none)]

        assert [s.origin for s in states] == ["custom"] * 3
        assert [s.lrclib_state for s in states] == ["used", "rejected", "none"]
        assert (states[0].lrclib_filled, states[1].lrclib_reason) == (1, "no_mapping")

    def test_a_custom_song_can_have_its_lrclib_match_skipped(self, tmp_path):
        video = self.custom_bundle(tmp_path, lrclib_meta={"lrc_file": "x.lrc"})
        lrclib.write_skip_marker(tmp_path / "lyrics" / f"{video.stem}.lrc")

        assert library_status.song_status(video).lrclib_state == "skipped"


class TestCustomSheet:
    """The sheet on disk, not the bundle's origin, says a song's pick is custom."""

    def test_only_a_sheet_on_disk_counts(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "custom", "lines": ["one"]})
        assert library_status.song_status(video).sheet_kind is None

        sheet = tmp_path / "lyrics" / f"{video.stem}.custom.txt"
        sheet.parent.mkdir()
        sheet.write_text("one\n", encoding="utf-8")
        status = library_status.song_status(video)
        assert (status.origin, status.sheet_kind) == ("custom", "custom")

    def test_a_sheet_counts_with_no_bundle_too(self, tmp_path):
        video = make_video(tmp_path)
        (tmp_path / "lyrics").mkdir()
        (tmp_path / "lyrics" / f"{video.stem}.custom.txt").write_text("one\n", encoding="utf-8")

        assert library_status.song_status(video).sheet_kind == "custom"

    def test_a_movie_subtitles_sheet_counts_too(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "movie_srt", "lines": ["one"]})
        assert library_status.song_status(video).sheet_kind is None

        (tmp_path / "lyrics").mkdir()
        (tmp_path / "lyrics" / f"{video.stem}.custom.srt").write_text("x\n", encoding="utf-8")
        status = library_status.song_status(video)

        assert (status.origin, status.sheet_kind) == ("movie_srt", "movie")

    def test_a_movie_subtitles_sheet_counts_with_no_bundle_too(self, tmp_path):
        video = make_video(tmp_path)
        (tmp_path / "lyrics").mkdir()
        (tmp_path / "lyrics" / f"{video.stem}.custom.srt").write_text("x\n", encoding="utf-8")

        status = library_status.song_status(video)

        assert status.sheet_kind == "movie"

    def test_a_movie_bundle_with_no_sheet_on_disk_has_no_kind(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "movie_srt", "lines": ["one"]})

        assert library_status.song_status(video).sheet_kind is None

    def test_the_sheet_the_next_run_uses_names_the_kind_when_both_are_on_disk(self, tmp_path):
        """A failed put-back can leave both kinds; the typed one comes first, as the plan does."""
        video = make_video(tmp_path)
        (tmp_path / "lyrics").mkdir()
        for suffix in (".custom.txt", ".custom.srt"):
            (tmp_path / "lyrics" / f"{video.stem}{suffix}").write_text("x\n", encoding="utf-8")

        status = library_status.song_status(video)

        assert status.sheet_kind == "custom"


class TestLrcOnDisk:
    """A usable LRC is read from disk: the bundle of a song from before schema 9 never recorded it."""

    def lrc(self, tmp_path, video) -> Path:
        path = tmp_path / "lyrics" / f"{video.stem}.lrc"
        path.parent.mkdir(exist_ok=True)
        return path

    def test_no_file_is_not_usable(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem)

        assert library_status.song_status(video).lrc_match is None

    def test_a_skip_marker_is_not_usable(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem)
        lrclib.write_skip_marker(self.lrc(tmp_path, video))

        assert library_status.song_status(video).lrc_match is None

    def test_an_lrc_that_cannot_be_read_is_not_usable(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem)
        self.lrc(tmp_path, video).write_bytes("[00:01.00]caf\xe9\n".encode("latin-1"))

        assert library_status.song_status(video).lrc_match is None

    def test_a_real_lrc_is_usable_whatever_the_bundle_recorded(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, schema_version=8, lyrics={"origin": "genius"})
        self.lrc(tmp_path, video).write_text("[00:01.00]one\n", encoding="utf-8")

        status = library_status.song_status(video)

        assert status.lrc_match is not None
        assert status.lrclib_state == "none"  # the bundle says no match; the disk says otherwise

    def test_a_real_lrc_is_usable_with_no_bundle_too(self, tmp_path):
        video = make_video(tmp_path)
        self.lrc(tmp_path, video).write_text("[00:01.00]one\n", encoding="utf-8")

        assert library_status.song_status(video).lrc_match is not None

    def test_the_match_is_its_record_without_the_lyrics(self, tmp_path):
        """What the repair page lists first for LRCLIB timing."""
        video = make_video(tmp_path)
        record = {"id": 11, "trackName": "Invented Song", "artistName": "Invented Artist"}
        lrclib.write_lrc(self.lrc(tmp_path, video), {**record, "syncedLyrics": "[00:01.00]one\n"})

        assert library_status.song_status(video).lrc_match == {
            **record,
            "albumName": None,
            "duration": None,
        }


class TestSourceLists:
    """The by-source lists go by what the last run used, so a song may be on several."""

    def lists_of(self, video: Path) -> set[str]:
        status = library_status.song_status(video)
        return {name for name, in_list in library_status.SONG_LISTS.items() if in_list(status)}

    def song(self, tmp_path, origin: str, method: str, *, lrc: bool | str = False) -> Path:
        """A processed song; ``lrc`` puts a real LRC (True) or a skip marker ("skip") beside it."""
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            lyrics={"origin": origin},
            pipeline_decisions={"method_used": method},
        )
        path = tmp_path / "lyrics" / f"{video.stem}.lrc"
        if lrc == "skip":
            lrclib.write_skip_marker(path)
        elif lrc:
            path.parent.mkdir(exist_ok=True)
            path.write_text("[00:01.00]one\n", encoding="utf-8")
        return video

    def test_a_caption_song(self, tmp_path):
        assert self.lists_of(self.song(tmp_path, "srt", "cue_align")) == {"caption", "all"}

    def test_a_movie_subtitles_song(self, tmp_path):
        assert self.lists_of(self.song(tmp_path, "movie_srt", "cue_align")) == {"movie", "all"}

    def test_an_lrclib_timed_song(self, tmp_path):
        assert self.lists_of(self.song(tmp_path, "lrclib_srt", "cue_align")) == {"lrc", "all"}

    def test_a_song_the_download_timed_from_lrclib_is_on_its_own_list_not_the_hand_picked_one(
        self, tmp_path
    ):
        video = self.song(tmp_path, "lrclib_auto_srt", "cue_align")

        assert self.lists_of(video) == {"lrc_auto", "all"}

    def test_a_genius_song_with_an_lrc_has_a_timed_source(self, tmp_path):
        video = self.song(tmp_path, "genius", "joint", lrc=True)

        assert self.lists_of(video) == {"genius", "all"}

    def test_a_custom_song_with_only_a_skip_marker_has_no_timed_source(self, tmp_path):
        video = self.song(tmp_path, "custom", "joint", lrc="skip")

        assert self.lists_of(video) == {"custom", "no_timed_source", "all"}

    def test_a_genius_song_with_no_lrc_has_no_timed_source(self, tmp_path):
        video = self.song(tmp_path, "genius", "joint")

        assert self.lists_of(video) == {"genius", "no_timed_source", "all"}

    def test_only_a_joint_song_can_lack_a_timed_source(self, tmp_path):
        """A song already on the cue route needs no LRC, so it is not asking for one."""
        video = self.song(tmp_path, "genius", "cue_align")

        assert "no_timed_source" not in self.lists_of(video)

    def test_a_song_with_no_bundle_is_on_no_source_list(self, tmp_path):
        assert self.lists_of(make_video(tmp_path)) == {"all"}

    def test_a_transcribed_song_is_on_no_source_list(self, tmp_path):
        video = make_video(tmp_path)
        (tmp_path / "karaoke").mkdir()
        (tmp_path / "karaoke" / f"{video.stem}.ass").write_text("", encoding="utf-8")

        assert self.lists_of(video) == {"no_lyrics", "all"}


class TestLrclibTimedMatch:
    """A cue-route bundle records no LRCLIB match, so an LRCLIB-timed song's is read off its .lrc."""

    RECORD = {
        "id": 11,
        "trackName": "Invented Song",
        "artistName": "Invented Artist",
        "duration": 200.0,
    }

    def song(self, tmp_path, origin: str) -> Path:
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": origin})
        path = tmp_path / "lyrics" / f"{video.stem}.lrc"
        path.parent.mkdir(exist_ok=True)
        lrclib.write_lrc(path, {**self.RECORD, "syncedLyrics": "[00:01.00]one\n"})
        return video

    @pytest.mark.parametrize("origin", ["lrclib_srt", "lrclib_auto_srt"])
    def test_the_match_is_the_lrcs_header(self, tmp_path, origin):
        status = library_status.song_status(self.song(tmp_path, origin))

        assert status.lrclib == {
            "id": 11,
            "trackName": "Invented Song",
            "artistName": "Invented Artist",
            "duration": 200.0,
        }
        assert status.lrclib_state == "n/a"  # the fill is a joint-route matter

    def test_a_song_timed_another_way_records_only_what_its_bundle_says(self, tmp_path):
        assert library_status.song_status(self.song(tmp_path, "genius")).lrclib is None

    def test_an_lrc_that_cannot_be_read_is_no_match(self, tmp_path):
        video = self.song(tmp_path, "lrclib_srt")
        lrclib.lrc_path(video).write_bytes("caf\xe9".encode("latin-1"))

        assert library_status.song_status(video).lrclib is None

    def test_a_skip_marker_is_no_match(self, tmp_path):
        video = self.song(tmp_path, "lrclib_srt")
        lrclib.write_skip_marker(lrclib.lrc_path(video))

        assert library_status.song_status(video).lrclib is None

    @pytest.mark.parametrize(
        ("suffix", "kind"), [(".lrclib.srt", "lrclib"), (".lrclib-auto.srt", "lrclib_auto")]
    )
    def test_an_lrclib_sheet_is_the_sheet_kind_and_needs_no_bundle(self, tmp_path, suffix, kind):
        video = make_video(tmp_path)
        sheet = tmp_path / "lyrics" / f"{video.stem}{suffix}"
        sheet.parent.mkdir()
        sheet.write_text("1\n00:00:01,000 --> 00:00:02,000\none\n", encoding="utf-8")

        assert library_status.song_status(video).sheet_kind == kind


class TestLrclibAuto:
    """The download's LRCLIB check, as the bundle recorded it."""

    CHECK = {"outcome": "no_pick", "query": "invented song", "records": 4, "passing": 0}

    def status(self, tmp_path, **decisions):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            lyrics={"origin": "genius"},
            pipeline_decisions={"method_used": "joint", **decisions},
        )
        return library_status.song_status(video)

    def test_the_check_is_what_the_bundle_recorded(self, tmp_path):
        assert self.status(tmp_path, lrclib_auto=self.CHECK).lrclib_auto == self.CHECK

    def test_a_bundle_from_before_the_check_has_none(self, tmp_path):
        assert self.status(tmp_path).lrclib_auto is None

    def test_a_song_with_no_bundle_has_none(self, tmp_path):
        assert library_status.song_status(make_video(tmp_path)).lrclib_auto is None


class TestAsrAndDuration:
    def test_ytasr_and_duration_come_from_the_bundle(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            media_duration_s=212.5,
            lyrics={"origin": "srt", "ytasr": {"asr_file": "x.json3", "n_words": 9}},
        )
        status = library_status.song_status(video)
        assert status.ytasr_used
        assert status.media_duration_s == 212.5

    def test_no_ytasr_block_means_unused(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "srt"})
        assert not library_status.song_status(video).ytasr_used


class TestLengthGap:
    def test_a_longer_match_is_positive_and_a_shorter_one_negative(self):
        assert library_status.length_gap_s(354.0, 257.23) == 97
        assert library_status.length_gap_s(227, 257.23) == -30

    def test_a_missing_or_non_numeric_length_has_no_gap(self):
        assert library_status.length_gap_s(None, 257.23) is None
        assert library_status.length_gap_s(354.0, None) is None
        assert library_status.length_gap_s("354", 257.23) is None


class TestOverview:
    def test_counts_cover_the_whole_folder(self, tmp_path):
        current = make_video(tmp_path, f"A---{VID}")
        write_bundle(tmp_path, current.stem, **summary(line_count=10, lines_timed=10))
        poor = make_video(tmp_path, "B---abcdefghijk")
        write_bundle(tmp_path, poor.stem, **summary(line_count=10, lines_timed=5))
        behind = make_video(tmp_path, "C---bbbbbbbbbbb")
        write_bundle(tmp_path, behind.stem, schema_version=SCHEMA_VERSION - 1)
        no_lyrics = make_video(tmp_path, "D---ccccccccccc")
        (tmp_path / "karaoke").mkdir()
        (tmp_path / "karaoke" / f"{no_lyrics.stem}.ass").write_text("", encoding="utf-8")
        make_video(tmp_path, "E---ddddddddddd")

        statuses = library_status.library_statuses(tmp_path)

        assert [s.path.name for s in statuses] == sorted(s.path.name for s in statuses)
        assert library_status.overview_counts(statuses) == {
            "behind": 1,
            "restored": 0,
            "poor": 1,
            "no_lyrics": 1,
            "caption": 0,
            "movie": 0,
            "lrc": 0,
            "lrc_auto": 0,
            "genius": 0,
            "custom": 0,
            "no_timed_source": 0,
            "all": 5,
        }

    def test_a_restored_song_is_counted_as_restored_and_not_as_behind(self, tmp_path):
        pinned = make_video(tmp_path, f"A---{VID}")
        write_bundle(tmp_path, pinned.stem, schema_version=SCHEMA_VERSION - 1)
        write_pin(tmp_path, pinned.stem, Pin("2026-11-12T00:00:00Z", "20261201T000000Z"))
        behind = make_video(tmp_path, "B---abcdefghijk")
        write_bundle(tmp_path, behind.stem, schema_version=SCHEMA_VERSION - 1)

        counts = library_status.overview_counts(library_status.library_statuses(tmp_path))

        assert (counts["restored"], counts["behind"], counts["all"]) == (1, 1, 2)

    def test_counts_by_lyric_source(self, tmp_path):
        for stem, origin, method in (
            ("A---aaaaaaaaaaa", "srt", "cue_align"),
            ("B---bbbbbbbbbbb", "srt", "cue_align"),
            ("C---ccccccccccc", "movie_srt", "cue_align"),
            ("D---ddddddddddd", "genius", "joint"),
            ("E---eeeeeeeeeee", "custom", "joint"),
            ("F---fffffffffff", "lrclib_srt", "cue_align"),
            ("G---ggggggggggg", "lrclib_auto_srt", "cue_align"),
        ):
            video = make_video(tmp_path, stem)
            write_bundle(
                tmp_path,
                video.stem,
                lyrics={"origin": origin},
                pipeline_decisions={"method_used": method},
            )

        counts = library_status.overview_counts(library_status.library_statuses(tmp_path))

        assert counts == {
            "behind": 0,
            "restored": 0,
            "poor": 0,
            "no_lyrics": 0,
            "caption": 2,
            "movie": 1,
            "lrc": 1,
            "lrc_auto": 1,
            "genius": 1,
            "custom": 1,
            "no_timed_source": 2,  # neither joint song has an LRC beside it
            "all": 7,
        }

    def test_empty_folder(self, tmp_path):
        assert library_status.overview_counts(
            library_status.library_statuses(tmp_path)
        ) == dict.fromkeys(library_status.SONG_LISTS, 0)


class TestHistory:
    def test_current_bundle_alone(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            captured_at="2026-10-03T00:00:00Z",
            lyrics={"genius": {"id": 7}, "lrclib": {"id": 9}},
            **summary(line_count=10, lines_timed=8),
        )
        [entry] = library_status.song_history(video)
        assert entry.backup is None
        assert entry.captured_at == "2026-10-03T00:00:00Z"
        assert entry.origin is None  # this bundle names none
        assert entry.genius == {"id": 7}
        assert entry.lrclib == {"id": 9}
        assert (entry.line_count, entry.guessed) == (10, 2)

    def test_each_version_carries_the_origin_of_its_lyrics(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path, video.stem, captured_at="2026-10-03T00:00:00Z", lyrics={"origin": "custom"}
        )
        write_bundle(
            tmp_path / "regen_backups" / "20261001T000000Z",
            video.stem,
            captured_at="2026-09-01T00:00:00Z",
            lyrics={"origin": "srt"},
        )

        assert [e.origin for e in library_status.song_history(video)] == ["custom", "srt"]

    def test_a_marker_reference_is_not_listed_as_a_match(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            captured_at="2026-10-03T00:00:00Z",
            lyrics={"genius": {"id": 7}, "lrclib": {"lrc_file": "lyrics/x.lrc"}},
        )

        [entry] = library_status.song_history(video)

        assert entry.lrclib is None

    def test_newest_first_with_the_current_bundle_on_top(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, captured_at="2026-10-03T00:00:00Z")
        write_bundle(
            tmp_path / "regen_backups" / "20261001T000000Z",
            video.stem,
            captured_at="2026-09-01T00:00:00Z",
        )
        write_bundle(
            tmp_path / "regen_backups" / "20261002T000000Z",
            video.stem,
            captured_at="2026-09-20T00:00:00Z",
        )

        entries = library_status.song_history(video)

        assert [e.captured_at for e in entries] == [
            "2026-10-03T00:00:00Z",
            "2026-09-20T00:00:00Z",
            "2026-09-01T00:00:00Z",
        ]
        assert [e.backup for e in entries] == [
            None,
            "20261002T000000Z",
            "20261001T000000Z",
        ]

    def test_a_version_copied_into_two_backups_is_listed_once_under_the_newer(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, captured_at="2026-10-03T00:00:00Z")
        for name in ("20261001T000000Z", "20261002T000000Z"):
            write_bundle(
                tmp_path / "regen_backups" / name, video.stem, captured_at="2026-09-01T00:00:00Z"
            )

        entries = library_status.song_history(video)

        assert [e.captured_at for e in entries] == ["2026-10-03T00:00:00Z", "2026-09-01T00:00:00Z"]
        assert entries[1].backup == "20261002T000000Z"

    def test_the_current_bundle_unchanged_since_a_backup_is_listed_once(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, captured_at="2026-10-03T00:00:00Z")
        write_bundle(
            tmp_path / "regen_backups" / "20261002T000000Z",
            video.stem,
            captured_at="2026-10-03T00:00:00Z",
        )

        [entry] = library_status.song_history(video)

        assert entry.backup is None

    def test_backups_without_this_song_or_a_timestamp_are_skipped(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, captured_at="2026-10-03T00:00:00Z")
        write_bundle(tmp_path / "regen_backups" / "20261001T000000Z", "Other---aaaaaaaaaaa")
        old = tmp_path / "regen_backups" / "20261002T000000Z" / "alignment_debug"
        old.mkdir(parents=True)
        (old / f"{video.stem}.json").write_text('{"schema_version": 5}', encoding="utf-8")

        entries = library_status.song_history(video)

        assert [e.backup for e in entries] == [None]

    def test_no_bundle_anywhere_gives_no_history(self, tmp_path):
        assert library_status.song_history(make_video(tmp_path)) == []

    @pytest.mark.parametrize(
        "fields",
        [
            pytest.param(
                {
                    "pipeline_decisions": {"method_used": "joint"},
                    **summary(line_count=20, lines_timed=17),
                },
                id="joint",
            ),
            pytest.param(
                {
                    "pipeline_decisions": {"method_used": "cue_align"},
                    "joint_stats": {"repace": {"n_repaced": 2, "n_guessed_words": 5}},
                    **summary(line_count=20, lines_timed=19),
                },
                id="cue_align",
            ),
            pytest.param(
                {
                    "pipeline_decisions": {"method_used": "ctc"},
                    "lyrics": {"lines": ["你好", "世界"]},
                    "ctc": {"long_sweeps": [{"line": 1, "unit": 0, "gap": 6.0}]},
                    **summary(line_count=2, lines_timed=2),
                },
                id="ctc",
            ),
        ],
    )
    def test_a_version_has_the_numbers_song_status_gives_for_the_same_bundle(
        self, tmp_path, fields
    ):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, **fields)

        status = library_status.song_status(video)
        [entry] = library_status.song_history(video)

        assert (entry.method, entry.line_count, entry.guessed) == (
            status.method,
            status.line_count,
            status.guessed,
        )
        assert entry.words == (status.words_missing or 0) + (status.words_guessed or 0)

    def test_a_backup_carries_its_own_numbers(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, **summary(line_count=20, lines_timed=17))
        write_bundle(
            tmp_path / "regen_backups" / "20261001T000000Z",
            video.stem,
            captured_at="2026-09-01T00:00:00Z",
            **summary(line_count=20, lines_timed=19),
        )

        assert [e.guessed for e in library_status.song_history(video)] == [3, 1]


EDITED_SHEETS = [
    "lyrics/Song.caption-edited.srt",
    "lyrics/Song.movie-edited.srt",
    "lyrics/Song.lrclib-edited.srt",
    "lyrics\\Song.lrclib-edited.srt",
]
PLAIN_SOURCES = [
    "subtitles/Song.en.srt",
    "lyrics/Song.custom.srt",
    "lyrics/Song.lrclib.srt",
    "lyrics/Song.custom.txt",
]


class TestGuessedBeforeAndAfter:
    """The worse mark: a run that left more guessed lines than the version it replaced."""

    @staticmethod
    def version(root, video, captured_at, guessed):
        write_bundle(
            root,
            video.stem,
            captured_at=captured_at,
            **summary(line_count=20, lines_timed=20 - guessed),
        )

    def test_more_guessed_lines_than_the_replaced_version(self, tmp_path):
        video = make_video(tmp_path)
        self.version(
            tmp_path / "regen_backups" / "20261201T000000Z", video, "2026-11-01T00:00:00Z", 2
        )
        self.version(tmp_path, video, "2026-12-01T00:00:00Z", 5)

        assert library_status.guessed_before_and_after(video) == (2, 5)

    @pytest.mark.parametrize("now", [2, 1])
    def test_equal_or_fewer_is_no_mark(self, tmp_path, now):
        video = make_video(tmp_path)
        self.version(
            tmp_path / "regen_backups" / "20261201T000000Z", video, "2026-11-01T00:00:00Z", 2
        )
        self.version(tmp_path, video, "2026-12-01T00:00:00Z", now)

        assert library_status.guessed_before_and_after(video) is None

    def test_no_older_version_is_no_mark(self, tmp_path):
        video = make_video(tmp_path)
        self.version(tmp_path, video, "2026-12-01T00:00:00Z", 5)

        assert library_status.guessed_before_and_after(video) is None

    def test_no_bundle_is_no_mark(self, tmp_path):
        assert library_status.guessed_before_and_after(make_video(tmp_path)) is None

    def test_the_replaced_version_is_the_newest_backup_not_the_next_by_date(self, tmp_path):
        """A restored version is older than versions the run skipped: it is what the run replaced."""
        video = make_video(tmp_path)
        backups = tmp_path / "regen_backups"
        self.version(
            backups / "20261201T000000Z", video, "2026-12-01T00:00:00Z", 9
        )  # before the restore
        self.version(
            backups / "20261215T000000Z", video, "2026-11-01T00:00:00Z", 1
        )  # restored, then regen
        self.version(tmp_path, video, "2026-12-16T00:00:00Z", 3)

        assert library_status.guessed_before_and_after(video) == (1, 3)

    def test_a_version_without_a_line_count_is_no_mark(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path / "regen_backups" / "20261201T000000Z", video.stem)
        self.version(tmp_path, video, "2026-12-01T00:00:00Z", 5)

        assert library_status.guessed_before_and_after(video) is None


class TestEditedSheet:
    """A song's lyrics are an edited sheet when the sheet its run read says so by its suffix."""

    @pytest.mark.parametrize("source_path", EDITED_SHEETS)
    def test_a_run_that_read_an_edited_sheet_is_edited(self, tmp_path, source_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "srt", "source_path": source_path})

        assert library_status.song_status(video).edited is True

    @pytest.mark.parametrize("source_path", PLAIN_SOURCES)
    def test_a_run_that_read_any_other_source_is_not(self, tmp_path, source_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "srt", "source_path": source_path})

        assert library_status.song_status(video).edited is False

    def test_a_bundle_that_names_no_source_is_not(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(tmp_path, video.stem, lyrics={"origin": "genius"})

        assert library_status.song_status(video).edited is False

    def test_a_song_with_no_bundle_is_not_even_with_an_edited_sheet_on_disk(self, tmp_path):
        video = make_video(tmp_path)
        (tmp_path / "lyrics").mkdir()
        (tmp_path / "lyrics" / f"{video.stem}.lrclib-edited.srt").write_text("x", encoding="utf-8")

        status = library_status.song_status(video)

        assert (status.edited, status.sheet_kind) == (False, "lrclib_edited")

    @pytest.mark.parametrize(
        "origin, source_path, lists",
        [
            ("srt", "lyrics/Song.caption-edited.srt", {"caption", "all"}),
            ("movie_srt", "lyrics/Song.movie-edited.srt", {"movie", "all"}),
            ("lrclib_srt", "lyrics/Song.lrclib-edited.srt", {"lrc", "all"}),
        ],
        ids=["caption", "movie", "lrclib"],
    )
    def test_an_edited_song_stays_on_its_sources_list(self, tmp_path, origin, source_path, lists):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            lyrics={"origin": origin, "source_path": source_path},
            pipeline_decisions={"method_used": "cue_align"},
        )
        status = library_status.song_status(video)

        assert {n for n, in_list in library_status.SONG_LISTS.items() if in_list(status)} == lists
        assert library_status.overview_counts([status])[next(iter(lists - {"all"}))] == 1

    def test_each_version_in_history_says_whether_it_is_edited(self, tmp_path):
        video = make_video(tmp_path)
        write_bundle(
            tmp_path,
            video.stem,
            captured_at="2026-10-03T00:00:00Z",
            lyrics={"origin": "lrclib_srt", "source_path": "lyrics/Song.lrclib-edited.srt"},
        )
        write_bundle(
            tmp_path / "regen_backups" / "20261001T000000Z",
            video.stem,
            captured_at="2026-09-01T00:00:00Z",
            lyrics={"origin": "lrclib_srt", "source_path": "lyrics/Song.lrclib.srt"},
        )

        assert [e.edited for e in library_status.song_history(video)] == [True, False]
