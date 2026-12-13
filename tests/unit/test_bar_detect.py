"""Unit tests for black-bar detection (``pikaraoke.lib.bar_detect``)."""

import json
import subprocess
from pathlib import Path

import pytest

from pikaraoke.lib import bar_detect
from pikaraoke.lib.bar_detect import BarDetectError, Box, Detection

DATA = Path(__file__).parent / "data" / "bar_detect"

# The 15 window readings of a real song, each file saved from a real ffmpeg run.
LETTERBOX = Detection(656, 480, Box(8, 102, 632, 274))  # 8NJVNkzhJM4
WINDOWBOX = Detection(1280, 720, Box(160, 88, 964, 552))  # CvKvXNiXQZc
PILLARBOX = Detection(1280, 720, Box(130, 0, 1018, 720))  # UmTB6E5mU5w


def _fixture(name: str) -> str:
    return (DATA / f"{name}.txt").read_text()


def _fixture_windows(name: str) -> list[str]:
    return _fixture(name).splitlines()


class TestParseCropdetect:
    @pytest.mark.parametrize(
        "name, box",
        [
            ("letterbox", Box(8, 102, 632, 275)),
            ("pillarbox", Box(130, 0, 1019, 720)),
            ("windowbox", Box(160, 88, 964, 553)),
            ("full_frame", Box(0, 0, 774, 720)),
        ],
    )
    def test_fixture_gives_the_union_with_inclusive_edges(self, name, box):
        assert bar_detect.parse_cropdetect(_fixture(name)) == box

    def test_all_dark_and_empty_give_none(self):
        assert bar_detect.parse_cropdetect(_fixture("all_dark")) is None
        assert bar_detect.parse_cropdetect("") is None

    def test_a_crossed_reading_among_good_ones_is_skipped(self):
        text = (
            "x1:639 x2:0 y1:479 y2:0 w:-638\n"
            "x1:10 x2:99 y1:20 y2:79 w:90\n"
            "x1:5 x2:50 y1:30 y2:60 w:46\n"
        )
        assert bar_detect.parse_cropdetect(text) == Box(5, 20, 95, 60)

    def test_a_reading_glued_to_a_progress_line_is_found(self):
        # The all_dark fixture holds one as ffmpeg wrote it; this one carries a usable box.
        text = "frame=    0 fps=0.0 q=-0.0 size=       0kB    [Parsed_cropdetect_0 @ 0x1] x1:4 x2:9 y1:2 y2:7 w:6"
        assert bar_detect.parse_cropdetect(text) == Box(4, 2, 6, 6)


class TestEvenInside:
    def test_odd_edges_move_inward_only(self):
        # left 7 -> 8, top 3 -> 4, right edge 100 -> 100, bottom edge 51 -> 50
        assert bar_detect.even_inside(Box(7, 3, 93, 48)) == Box(8, 4, 92, 46)

    def test_even_box_is_unchanged(self):
        assert bar_detect.even_inside(Box(8, 102, 632, 274)) == Box(8, 102, 632, 274)


def test_window_starts_run_from_8_to_92_percent():
    starts = bar_detect.window_starts(100.0)
    assert len(starts) == 15
    assert starts[0] == 8.0 and starts[-1] == 92.0
    assert starts == sorted(starts)


class TestDbForm:
    def test_round_trip(self):
        assert LETTERBOX.to_db() == "656x480:632x274+8+102"
        assert Detection.from_db(LETTERBOX.to_db()) == LETTERBOX

    @pytest.mark.parametrize("value", [None, "", "garbage", "656x480:632x274+8"])
    def test_no_or_malformed_value_is_none(self, value):
        assert Detection.from_db(value) is None


class TestGainAndCrop:
    def test_letterbox_on_a_16_9_window(self):
        assert bar_detect.gain(LETTERBOX, 1920, 1080) == pytest.approx(1.35, abs=0.005)
        assert bar_detect.video_crop(LETTERBOX, 1920, 1080) == "632x274+8+102"

    def test_windowbox_on_a_16_9_window(self):
        assert bar_detect.gain(WINDOWBOX, 1920, 1080) == pytest.approx(1.30, abs=0.005)
        assert bar_detect.video_crop(WINDOWBOX, 1920, 1080) == "964x552+160+88"

    def test_pillarbox_gains_nothing(self):
        assert bar_detect.gain(PILLARBOX, 1920, 1080) == pytest.approx(1.0)
        assert bar_detect.video_crop(PILLARBOX, 1920, 1080) is None

    def test_the_same_letterbox_on_a_4_3_window_is_not_worth_it(self):
        assert bar_detect.gain(LETTERBOX, 1440, 1080) == pytest.approx(1.04, abs=0.005)
        assert bar_detect.video_crop(LETTERBOX, 1440, 1080) is None

    def test_a_thin_fringe_is_left_alone(self):
        fringe = Detection(656, 480, Box(0, 0, 640, 480))
        assert bar_detect.video_crop(fringe, 1920, 1080) is None

    def test_min_gain_is_the_caller_s_to_set(self):
        assert bar_detect.video_crop(LETTERBOX, 1920, 1080, min_gain=0.5) is None


class TestSymmetricBars:
    def test_the_short_side_takes_the_larger_bar(self):
        # top 106, bottom 66 of 480 (ocDo3ySyHSI-like): both become 106
        d = Detection(640, 480, Box(0, 106, 640, 480 - 106 - 66))
        assert bar_detect.symmetric_bars(d) == Detection(640, 480, Box(0, 106, 640, 268))

    def test_bars_too_unequal_are_unchanged(self):
        d = Detection(640, 480, Box(0, 100, 640, 480 - 100 - 30))
        assert bar_detect.symmetric_bars(d) == d

    def test_a_missing_bar_is_not_invented(self):
        d = Detection(640, 480, Box(0, 100, 640, 380))
        assert bar_detect.symmetric_bars(d) == d


def _fake_run(responses):
    """A ``subprocess.run`` stand-in answering from ``responses`` in order, recording calls."""
    calls = []
    queue = list(responses)

    def run(cmd, **kwargs):
        calls.append(cmd)
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    run.calls = calls
    return run


def _probe(width=656, height=480, duration="205.008980"):
    payload = {"streams": [{"width": width, "height": height}], "format": {"duration": duration}}
    return subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr="")


def _window(stderr, returncode=0):
    return subprocess.CompletedProcess([], returncode, stdout="", stderr=stderr)


class TestDetect:
    def _patch(self, monkeypatch, responses):
        run = _fake_run(responses)
        monkeypatch.setattr(bar_detect.subprocess, "run", run)
        return run

    def test_letterbox_gives_the_worked_detection(self, monkeypatch):
        run = self._patch(
            monkeypatch, [_probe()] + [_window(line) for line in _fixture_windows("letterbox")]
        )
        assert bar_detect.detect(Path("song.mp4")) == LETTERBOX
        assert len(run.calls) == 1 + bar_detect.WINDOWS
        assert run.calls[1][run.calls[1].index("-vf") + 1] == bar_detect.CROPDETECT

    def test_a_box_under_half_the_frame_is_none(self, monkeypatch):
        small = "x1:100 x2:199 y1:100 y2:199 w:100"
        self._patch(monkeypatch, [_probe()] + [_window(small)] * bar_detect.WINDOWS)
        assert bar_detect.detect(Path("song.mp4")) is None

    def test_a_song_dark_throughout_is_none(self, monkeypatch):
        self._patch(
            monkeypatch, [_probe(640, 480)] + [_window(_fixture("all_dark"))] * bar_detect.WINDOWS
        )
        assert bar_detect.detect(Path("song.mp4")) is None

    def test_ffprobe_failure_raises(self, monkeypatch):
        self._patch(monkeypatch, [subprocess.CompletedProcess([], 1, stdout="", stderr="bad")])
        with pytest.raises(BarDetectError):
            bar_detect.detect(Path("song.mp4"))

    def test_ffprobe_missing_duration_raises(self, monkeypatch):
        payload = {"streams": [{"width": 656, "height": 480}], "format": {}}
        self._patch(
            monkeypatch, [subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr="")]
        )
        with pytest.raises(BarDetectError):
            bar_detect.detect(Path("song.mp4"))

    def test_no_video_stream_raises(self, monkeypatch):
        payload = {"streams": [], "format": {"duration": "10.0"}}
        self._patch(
            monkeypatch, [subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr="")]
        )
        with pytest.raises(BarDetectError):
            bar_detect.detect(Path("song.mp4"))

    def test_one_window_failing_fails_the_song(self, monkeypatch):
        windows = [_window(line) for line in _fixture_windows("letterbox")]
        windows[7] = _window("Invalid data found when processing input", returncode=1)
        self._patch(monkeypatch, [_probe()] + windows)
        with pytest.raises(BarDetectError, match="Invalid data"):
            bar_detect.detect(Path("song.mp4"))

    def test_a_timeout_or_missing_ffmpeg_is_a_read_failure(self, monkeypatch):
        self._patch(monkeypatch, [_probe(), subprocess.TimeoutExpired("ffmpeg", 60)])
        with pytest.raises(BarDetectError):
            bar_detect.detect(Path("song.mp4"))
        self._patch(monkeypatch, [FileNotFoundError("ffprobe")])
        with pytest.raises(BarDetectError):
            bar_detect.detect(Path("song.mp4"))
