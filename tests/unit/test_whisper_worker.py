"""Unit tests for WhisperWorker: its job messages and its word extraction.

The subprocess lifecycle (start, stop, restart, cancel forwarding) is ModelWorker's, tested in
test_worker_ipc.py; here a thread stands in for the subprocess to check what whisper sends.
"""

import logging
from unittest.mock import MagicMock, patch

import pytest
from stable_whisper.alignment import set_result_language

from pikaraoke.pipeline.config import WhisperModelConfig
from pikaraoke.pipeline.workers import _ipc, whisper_worker
from pikaraoke.pipeline.workers.whisper_worker import (
    WHISPER_LOAD_TIMEOUT_SEC,
    AlignmentCancelledError,
    WhisperWorker,
    _AlignmentFailed,
    _do_align_refine,
    _extract_words,
)
from tests.unit.worker_fakes import FakeContext

# ---------------------------------------------------------------------------
# Conversion helpers (characterization — re-test from new module location)
# ---------------------------------------------------------------------------


class TestExtractWords:
    """Tests for _extract_words — mirrors test_lyric_conversion.py."""

    @pytest.fixture
    def mock_result(self):
        """Build a mock WhisperResult with segments and words."""
        result = MagicMock()

        word1 = MagicMock(word=" Hello", start=0.0, end=0.5, probability=0.9)
        word2 = MagicMock(word=" world", start=0.5, end=1.0, probability=0.9)
        word3 = MagicMock(word=" foo", start=1.0, end=1.5, probability=0.9)

        seg1 = MagicMock()
        seg1.words = [word1, word2]
        seg2 = MagicMock()
        seg2.words = [word3]

        result.segments = [seg1, seg2]
        return result

    def test_extracts_all_words(self, mock_result):
        words = _extract_words(mock_result, min_word_probability=0.0001)
        assert len(words) == 3

    def test_strips_whitespace(self, mock_result):
        words = _extract_words(mock_result, min_word_probability=0.0001)
        assert words[0]["word"] == "Hello"
        assert words[1]["word"] == "world"

    def test_drops_low_probability(self):
        """Silent-region hallucinations (prob < threshold) get filtered."""
        good = MagicMock(word=" real", start=0.0, end=0.5, probability=0.85)
        phantom = MagicMock(word=" ghost", start=0.5, end=0.5, probability=0.00005)
        seg = MagicMock()
        seg.words = [good, phantom]
        result = MagicMock()
        result.segments = [seg]
        words = _extract_words(result, min_word_probability=0.0001)
        assert [w["word"] for w in words] == ["real"]


# ---------------------------------------------------------------------------
# Parent side: the jobs it sends, with a thread for the subprocess
# ---------------------------------------------------------------------------


@pytest.fixture
def worker_with():
    """A started WhisperWorker whose subprocess answers each job with ``reply``.

    ``seen`` collects the jobs the subprocess received.
    """
    workers = []

    def make(reply):
        seen: list = []

        def main(job_recv, result_send, cancel_recv, config_dict, log_level, pty_slave_path):
            result_send.send(("ready",))
            while (item := job_recv.recv()) is not None:
                seen.append(item)
                result_send.send(reply)

        worker = WhisperWorker(WhisperModelConfig())
        with (
            patch.object(_ipc, "WORKER_CONTEXT", FakeContext()),
            patch.object(whisper_worker, "_worker_main", main),
        ):
            worker.start()
        workers.append(worker)
        return worker, seen

    yield make
    for w in workers:
        w.stop()


class TestJobs:
    def test_align_refine_returns_words(self, worker_with):
        words = [{"word": "hi", "start": 0.0, "end": 0.5}]
        worker, _ = worker_with(("ok", words))

        assert worker.align_refine("/tmp/vocal.wav", "lyrics") == words

    @pytest.mark.parametrize("quiet", [False, True])
    def test_align_refine_sends_the_lyrics_and_the_quiet_flag(self, worker_with, quiet):
        worker, seen = worker_with(("ok", []))

        worker.align_refine("/tmp/vocal.wav", "the lyrics", quiet=quiet)

        assert seen == [("align_refine", "/tmp/vocal.wav", "the lyrics", quiet)]

    def test_transcribe_words_returns_words(self, worker_with):
        words = [{"word": "tile", "start": 0.0, "end": 0.5}]
        worker, _ = worker_with(("ok", words))

        assert worker.transcribe_words("/tmp/vocal.wav") == words

    @pytest.mark.parametrize("kwargs, refine", [({}, True), ({"refine": False}, False)])
    def test_transcribe_words_sends_the_refine_flag(self, worker_with, kwargs, refine):
        worker, seen = worker_with(("ok", []))

        worker.transcribe_words("/tmp/vocal.wav", **kwargs)

        assert seen == [("transcribe_words", "/tmp/vocal.wav", refine)]

    def test_a_cancelled_job_raises_alignment_cancelled(self, worker_with):
        worker, _ = worker_with(("cancelled",))

        with pytest.raises(AlignmentCancelledError):
            worker.align_refine("/tmp/vocal.wav", "lyrics")

    def test_the_subprocess_gets_the_config_log_level_and_pty(self):
        worker = WhisperWorker(WhisperModelConfig(), pty_slave_path="/dev/pts/7")

        config_dict, log_level, pty = worker.entry_args()

        assert config_dict == whisper_worker.asdict(WhisperModelConfig())
        assert log_level == whisper_worker.logger.getEffectiveLevel()
        assert pty == "/dev/pts/7"
        assert worker.entry_point() is whisper_worker._worker_main
        assert worker.load_timeout == WHISPER_LOAD_TIMEOUT_SEC


class TestFailedAlignment:
    @staticmethod
    def _align_refine(model):
        return _do_align_refine(
            model,
            MagicMock(),
            "/tmp/vocal.wav",
            "lyrics",
            MagicMock(),
            WhisperModelConfig(),
            logging.getLogger("test"),
            quiet=True,
        )

    def test_a_failed_align_stops_before_refine_with_a_plain_error(self):
        """stable-ts hands a slice it can't align to set_result_language, which raises."""
        model = MagicMock()
        model.align.side_effect = lambda *args, **kwargs: set_result_language(
            None, MagicMock(), "en", None
        )

        with patch("pikaraoke.pipeline.workers.whisper_worker._refine_pass") as refine:
            with pytest.raises(_AlignmentFailed, match="could not align"):
                self._align_refine(model)

        refine.assert_not_called()

    def test_any_other_attribute_error_is_not_reported_as_a_failed_align(self):
        model = MagicMock()
        model.align.side_effect = AttributeError("'NoneType' object has no attribute 'language'")

        with pytest.raises(AttributeError):
            self._align_refine(model)
