"""Phase 1 fit reading: do the Chinese CTC models fit beside the app's resident models?

Answers, on the production box's RTX 2060 6 GB, the questions behind GATE F in
``plans/chinese-timing-build.md``: with the stem model resident, whisper stopped and a video
playing in mpv, do the Mandarin (H) and Cantonese (Hal) CTC models load and align at fp16, can Hal
stay resident through the next song's stem separation, does whisper come back to the memory it
had, and what do the stop, load, align and restart cost.

Self-contained on purpose: it imports nothing from ``scripts/zh_probe/`` and nothing this branch
adds. The windowed emission, the ``forced_align`` call and the model loading (on the CPU, cast to
fp16, then moved to the card) are reimplemented from ``scripts/zh_probe/arms.py`` (``HfArm``,
``chunked_emission``, ``ctc_unit_spans``); the device monitor and step wrapper from
``scripts/zh_probe/phase1b_half.py`` (``DeviceMonitor``, ``attempt``). The parent process never
calls into CUDA, so every reading holds only the workers, the CTC child and mpv.

Run it with PiKaraoke closed and nothing else on the card:
  python scripts/zh_build/fit_reading.py --library DIR --out DIR
Add ``--clip-s 30`` for a smoke run (the numbers from one are not data).

Saved under ``<out>/<YYYYmmdd-HHMMSS>/``: ``fit_reading.json`` (rows plus the environment) and
``fit_reading.txt`` (a TSV of the rows, then the environment lines). Raw output only.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from pikaraoke.lib.ffmpeg import probe_duration
from pikaraoke.pipeline.config import PipelineConfig
from pikaraoke.pipeline.workers._ipc import WorkerDiedError
from pikaraoke.pipeline.workers.stem_worker import StemWorker
from pikaraoke.pipeline.workers.whisper_worker import WhisperWorker

logger = logging.getLogger("fit_reading")

SAMPLE_RATE = 16000
WINDOW_S = 30.0  # audio per model call
CONTEXT_S = 2.0  # neighbouring audio shown to each call and then dropped
CHARS_PER_SECOND = 1.6  # what the sixteen probe songs averaged
VIDEO_SUFFIXES = (".mp4", ".webm", ".mkv")
DURATION_RANGE_S = (200, 300)
MPV_SETTLE_S = 5
STOP_SETTLE_S = 2
CHILD_TIMEOUT_S = 900
HAN_RE = re.compile(r"[一-鿿]")
DEVICE_SMI = ["nvidia-smi", "--id=0", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"]  # fmt: skip
APPS_SMI = ["nvidia-smi", "--id=0", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"]  # fmt: skip

# lang -> (user sees, repo, pinned revision, weights file, frame seconds, folder under zh-align/)
MODELS = {
    "zh": (
        "Mandarin",
        "jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn",
        "99ccb2737be22b8bb50dcfcc39ad4d567fb90cfd",
        "pytorch_model.bin",
        0.02,
        "mandarin",
    ),
    "yue": (
        "Cantonese",
        "alvanlii/wav2vec2-BERT-cantonese",
        "5644c5d64120b3110af5b4f761d3ffa5c02dd1f0",
        "model.safetensors",
        0.04,
        "cantonese",
    ),
}
SMALL_FILES = ("config.json", "preprocessor_config.json", "special_tokens_map.json", "vocab.json")

COLUMNS = (
    "step", "status", "seconds",
    "device_used_mb", "device_peak_mb", "device_samples",
    "stem_mb", "whisper_mb", "ctc_mb", "parent_mb", "other_mb",
    "torch_alloc_mb", "torch_reserved_mb", "frames", "nonfinite", "message",
)  # fmt: skip

# Failures a step can survive: the workers raise these, torch's OutOfMemoryError is a RuntimeError.
SURVIVABLE = (
    RuntimeError,
    ValueError,
    TimeoutError,
    OSError,
    WorkerDiedError,
    subprocess.SubprocessError,
)


class DeviceMonitor:
    """Device-wide used memory (MB) from nvidia-smi, polled back to back on a thread.

    The rate is whatever one nvidia-smi call takes, so every peak is reported with its sample
    count. Torch's caching allocator keeps what it took until emptied, which is what lets a poll
    this coarse see a peak.
    """

    def __init__(self) -> None:
        self.samples: list[int] = []
        self.total_mb = 0
        self.failure: Exception | None = None
        self._sample()  # raises at once without a card, so the run does not start
        threading.Thread(target=self._poll, daemon=True).start()

    def _sample(self) -> None:
        out = subprocess.run(DEVICE_SMI, check=True, capture_output=True, text=True).stdout
        used, total = (int(field) for field in out.split(","))
        self.total_mb = total
        self.samples.append(used)

    def _poll(self) -> None:
        while self.failure is None:
            try:
                self._sample()
            except (OSError, subprocess.CalledProcessError, ValueError) as exc:
                self.failure = exc

    def _wait_for_new_reading(self, count: int) -> None:
        deadline = time.monotonic() + 5
        while len(self.samples) <= count and self.failure is None and time.monotonic() < deadline:
            time.sleep(0.02)

    def reading(self) -> int:
        """A reading taken after this call, not the last one polled."""
        self._wait_for_new_reading(len(self.samples))
        return self.samples[-1]

    @contextlib.contextmanager
    def watch(self):
        """Yield a dict that holds the peak and sample count seen while the block ran."""
        seen: dict[str, int | None] = {"device_peak_mb": None, "device_samples": 0}
        first = len(self.samples) - 1  # the reading from just before the block opens it
        try:
            yield seen
        finally:
            self._wait_for_new_reading(len(self.samples))  # one more, taken after the work
            window = self.samples[first:]
            seen["device_peak_mb"], seen["device_samples"] = max(window), len(window)


def first_line(exc: BaseException) -> str:
    return (str(exc).splitlines() or [type(exc).__name__])[0][:200]


def failure_status(text: str) -> str:
    return "oom" if "out of memory" in text.lower() or "ALLOC_FAILED" in text else "error"


def process_memory(roles: dict[int, str]) -> dict[str, int]:
    """Per-process MB on the card (nvidia-smi), keyed by role; unknown pids are ``other_mb``."""
    out = subprocess.run(APPS_SMI, check=True, capture_output=True, text=True).stdout
    mb = {"stem_mb": 0, "whisper_mb": 0, "ctc_mb": 0, "parent_mb": 0, "other_mb": 0}
    for line in out.strip().splitlines():
        pid, used = (int(field) for field in line.split(","))
        mb[roles.get(pid, "other") + "_mb"] += used
    return mb


class Reading:
    """The run's rows, and what is needed to add one: the monitor and the live process roles."""

    def __init__(self, monitor: DeviceMonitor, out_dir: Path, environment: dict) -> None:
        self.monitor = monitor
        self.out_dir = out_dir
        self.environment = environment
        self.rows: list[dict] = []
        self.roles: dict[int, str] = {os.getpid(): "parent"}

    def step(self, name: str, fn, *, settle_s: float = 0, measure: bool = True) -> dict | None:
        """Run ``fn`` (returns the row's extra fields or None), record a row, return its extras.

        A survivable failure becomes an ``oom`` or ``error`` row and the run goes on. The device
        reading comes ``settle_s`` after the work, and per-process memory right after it.
        """
        started = time.monotonic()
        extras: dict = {}
        row = {"step": name, "status": "ok", "message": ""}
        with self.monitor.watch() as device:
            try:
                extras = fn() or {}
            except SURVIVABLE as exc:
                row.update(status=failure_status(str(exc)), message=first_line(exc))
                logger.error("step %s failed: %s", name, exc)
        row["seconds"] = round(time.monotonic() - started, 2)
        time.sleep(settle_s)
        if measure:
            row["device_used_mb"] = self.monitor.reading()
            row.update(process_memory(self.roles))
        row.update(device_peak_mb=device["device_peak_mb"], device_samples=device["device_samples"])
        row.update({k: v for k, v in extras.items() if k != "message" or not row["message"]})
        self.rows.append(row)
        self.save()
        print(json.dumps(row), flush=True)
        return None if row["status"] != "ok" else extras

    def skip(self, name: str, why: str) -> None:
        self.rows.append({"step": name, "status": "skipped", "message": why})
        self.save()
        print(json.dumps(self.rows[-1]), flush=True)

    def save(self) -> None:
        (self.out_dir / "fit_reading.json").write_text(
            json.dumps({"rows": self.rows, "environment": self.environment}, indent=1),
            encoding="utf-8",
        )
        lines = ["\t".join(COLUMNS)]
        lines += [
            "\t".join("" if r.get(c) is None else str(r[c]) for c in COLUMNS) for r in self.rows
        ]
        lines.append("")
        lines += [f"# {key}: {value}" for key, value in self.environment.items()]
        (self.out_dir / "fit_reading.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- the CTC child ----------------------------------------------------------------------------


def _han_token_ids(vocab: dict[str, int], n: int) -> list[int]:
    """``n`` token ids cycling through the model's single-Han-character entries in id order."""
    han = [i for token, i in sorted(vocab.items(), key=lambda kv: kv[1]) if HAN_RE.fullmatch(token)]
    return [han[i % len(han)] for i in range(n)]


def _chunked_emission(model, processor, audio: np.ndarray, frame_s: float, half: bool):
    """Log-probabilities (frames, classes) for the whole clip from fixed windows with context.

    Each window of WINDOW_S is shown CONTEXT_S of its neighbours, whose frames are dropped, so
    memory stays flat for a 5-minute song (probe ``chunked_emission``).
    """
    import torch

    dtype = torch.float16 if half else torch.float32
    window, context = round(WINDOW_S * SAMPLE_RATE), round(CONTEXT_S * SAMPLE_RATE)
    per_window = round(WINDOW_S / frame_s)
    pieces = []
    for a in range(0, len(audio), window):
        lo, hi = max(0, a - context), min(len(audio), a + window + context)
        skip = round((a - lo) / SAMPLE_RATE / frame_s)
        features = processor(audio[lo:hi], sampling_rate=SAMPLE_RATE, return_tensors="pt")
        key = "input_values" if "input_values" in features else "input_features"
        with torch.inference_mode():
            logits = model(features[key].to("cuda", dtype)).logits[0]
        pieces.append(torch.log_softmax(logits.float(), dim=-1).cpu()[skip : skip + per_window])
    return torch.cat(pieces)


def ctc_child(conn, folder: str, frame_s: float) -> None:
    """Child process: load the model at fp16 on command, align on command, exit on command.

    Commands arrive as tuples on ``conn``: ``("load",)``, ``("align", npy_path, n_chars)``,
    ``("exit",)``. Every answer is a dict: ``ok`` plus fields, or the failure's first line.
    """
    import torch
    import torchaudio.functional as taf
    from transformers import AutoModelForCTC, AutoProcessor

    state: dict = {}

    def peaks() -> dict:
        return {
            "torch_alloc_mb": round(torch.cuda.max_memory_allocated() / 2**20),
            "torch_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20),
        }

    def load() -> dict:
        processor = AutoProcessor.from_pretrained(folder)
        # converted on the CPU so that fp32 weights never reach the card
        model = AutoModelForCTC.from_pretrained(folder).to(torch.float16)
        state["model"] = model.to("cuda").eval()
        state["processor"] = processor
        state["vocab"] = processor.tokenizer.get_vocab()
        state["blank"] = model.config.pad_token_id
        return {"message": f"vocab {len(state['vocab'])} blank {state['blank']}"}

    def align(npy_path: str, n_chars: int) -> dict:
        audio = np.load(npy_path)
        emission = _chunked_emission(state["model"], state["processor"], audio, frame_s, half=True)
        targets = torch.tensor([_han_token_ids(state["vocab"], n_chars)], dtype=torch.int32)
        taf.forced_align(emission[None], targets, blank=state["blank"])  # on the CPU
        return {
            "frames": len(emission),
            "nonfinite": int((~torch.isfinite(emission)).sum()),
            "message": f"synthetic text {n_chars} characters",
        }

    while True:
        command = conn.recv()
        if command[0] == "exit":
            return
        try:
            torch.cuda.reset_peak_memory_stats()
            result = {"ok": True, **(load() if command[0] == "load" else align(*command[1:]))}
            result.update(peaks())
        except (RuntimeError, ValueError, OSError) as exc:
            result = {"ok": False, "message": first_line(exc)}
        conn.send(result)


class CtcChild:
    """The parent's handle on one ``ctc_child`` process."""

    def __init__(self, folder: Path, frame_s: float, roles: dict[int, str]) -> None:
        context = multiprocessing.get_context("spawn")
        self._conn, child_conn = context.Pipe()
        self._process = context.Process(
            target=ctc_child, args=(child_conn, str(folder), frame_s), daemon=True
        )
        self._process.start()
        roles[self._process.pid] = "ctc"
        self._roles = roles

    def ask(self, *command) -> dict:
        """Send a command, wait for the answer; a failed command raises its first line."""
        self._conn.send(command)
        deadline = time.monotonic() + CHILD_TIMEOUT_S
        while not self._conn.poll(0.5):
            if not self._process.is_alive():
                raise WorkerDiedError(f"CTC child died (exit {self._process.exitcode})")
            if time.monotonic() > deadline:
                raise TimeoutError("CTC child did not answer in time")
        answer = self._conn.recv()
        if not answer.pop("ok"):
            raise RuntimeError(answer["message"])
        return answer

    def exit(self) -> None:
        if self._process.is_alive():
            with contextlib.suppress(OSError):
                self._conn.send(("exit",))
            self._process.join(timeout=15)
        if self._process.is_alive():
            self._process.kill()
            self._process.join(timeout=5)
        self._roles.pop(self._process.pid, None)


# --- audio and files --------------------------------------------------------------------------


def run_ffmpeg(args: list[str]) -> bytes:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    return subprocess.run(cmd, check=True, capture_output=True).stdout


def extract_wav(song: Path, wav: Path, clip_s: float | None) -> None:
    """44.1 kHz stereo s16 WAV as ``FFmpegExtractStage`` writes it; ``clip_s`` cuts it short."""
    clip = ["-t", str(clip_s)] if clip_s else []
    run_ffmpeg(["-i", str(song), "-vn", *clip, "-ac", "2", "-ar", "44100", "-sample_fmt", "s16", str(wav)])  # fmt: skip


def mono_16k(stem: Path, npy: Path) -> None:
    raw = run_ffmpeg(["-i", str(stem), "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"])
    np.save(npy, np.frombuffer(raw, dtype=np.float32))


def pick_song(library: Path) -> Path:
    """The first top-level video by sorted file name whose duration is 200-300 s."""
    for path in sorted(library.iterdir()):
        if path.suffix.lower() in VIDEO_SUFFIXES and path.is_file():
            duration = probe_duration(path)
            if duration is not None and DURATION_RANGE_S[0] <= duration <= DURATION_RANGE_S[1]:
                return path
    raise SystemExit(f"no video of {DURATION_RANGE_S[0]}-{DURATION_RANGE_S[1]} s in {library}")


def model_folder(models_dir: Path, lang: str) -> Path:
    return models_dir / "zh-align" / MODELS[lang][5]


def download_models(models_dir: Path) -> dict:
    """Fetch any model file missing under ``<models-dir>/zh-align/``, pinned to its revision."""
    from huggingface_hub import hf_hub_download

    fetched = 0
    for lang, (_, repo, revision, weights, _, _) in MODELS.items():
        folder = model_folder(models_dir, lang)
        for name in (*SMALL_FILES, weights):
            if not (folder / name).exists():
                hf_hub_download(repo, name, revision=revision, local_dir=folder)
                fetched += (folder / name).stat().st_size
    return {"message": f"fetched {fetched} bytes"}


def folder_mb(folder: Path) -> float:
    return round(sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 2**20, 1)


# --- environment ------------------------------------------------------------------------------


def smi_field(field: str) -> str:
    out = subprocess.run(
        ["nvidia-smi", "--id=0", f"--query-gpu={field}", "--format=csv,noheader,nounits"],
        check=True, capture_output=True, text=True,
    ).stdout  # fmt: skip
    return out.strip()


def git_line(directory: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(directory), *args], capture_output=True, text=True
        ).stdout.strip()

    return f"{git('rev-parse', '--abbrev-ref', 'HEAD')} @ {git('rev-parse', '--short', 'HEAD')}"


def describe_environment(args, models_dir: Path, song: Path, duration: float) -> dict:
    import huggingface_hub
    import torch
    import transformers

    import pikaraoke

    fonts = subprocess.run(["fc-list"], capture_output=True, text=True).stdout
    noto = [line for line in fonts.splitlines() if "Noto Sans CJK" in line]
    return {
        "gpu": f"{smi_field('name')}, driver {smi_field('driver_version')}, "
        f"{smi_field('memory.total')} MB",
        "python": sys.version.split()[0],
        "torch": f"{torch.__version__} (CUDA {torch.version.cuda})",
        "transformers": transformers.__version__,
        "huggingface_hub": huggingface_hub.__version__,
        "PYTORCH_CUDA_ALLOC_CONF": os.environ.get("PYTORCH_CUDA_ALLOC_CONF"),
        "pikaraoke": f"{pikaraoke.__file__}, {git_line(Path(pikaraoke.__file__).parent)}",
        "models_dir": str(models_dir),
        "models": "; ".join(
            f"{lang} {repo}@{revision[:8]} {folder_mb(model_folder(models_dir, lang))} MB"
            f" ({weights}, {frame_s} s frames)"
            for lang, (_, repo, revision, weights, frame_s, _) in MODELS.items()
        ),
        "song": f"{song} ({duration:.1f} s audio)",
        "clip_s": args.clip_s,
        "mpv": "off" if args.no_mpv else "on",
        "noto_sans_cjk": noto or "none",
    }


# --- the run ----------------------------------------------------------------------------------


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--library", type=Path, help="library folder; picks the first 200-300 s video"
    )
    source.add_argument("--song", type=Path, help="the video to use")
    parser.add_argument("--out", type=Path, required=True, help="results go to <out>/<timestamp>/")
    parser.add_argument(
        "--models-dir", type=Path, default=Path(PipelineConfig().separator_model_dir)
    )
    parser.add_argument("--clip-s", type=float, help="cut the audio to N seconds (smoke runs only)")
    parser.add_argument("--no-mpv", action="store_true", help="skip the mpv step")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    config = PipelineConfig(separator_model_dir=str(args.models_dir))
    config.whisper.load_model.model_path = str(
        args.models_dir / Path(config.whisper.load_model.model_path).name
    )
    for needed in (Path(config.separator_model_dir) / config.separator_model_name,
                   Path(config.whisper.load_model.model_path)):  # fmt: skip
        if not needed.exists():
            raise SystemExit(f"missing checkpoint: {needed}")

    # As ProcessingManager.start does, before anything is spawned.
    os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    song = args.song or pick_song(args.library)
    out_dir = args.out / datetime.now().strftime("%Y%m%d-%H%M%S")
    work = out_dir / "work"
    work.mkdir(parents=True)

    extract_wav(song, work / "input.wav", args.clip_s)
    duration = probe_duration(work / "input.wav") or 0.0
    reading = Reading(DeviceMonitor(), out_dir, {})

    stem = StemWorker(
        model_dir=config.separator_model_dir,
        model_name=config.separator_model_name,
        pty_slave_path=None,
    )
    whisper = WhisperWorker(config.whisper)
    children: dict[str, CtcChild] = {}
    vocals: list[Path] = []

    def separate(into: str) -> dict:
        vocal, _ = stem.separate(work / "input.wav", work / into)
        vocals.append(vocal)
        return {}

    def worker_pid(worker) -> int:
        return worker._process.pid  # the pid nvidia-smi reports; the workers expose no accessor

    def start_whisper() -> dict:
        whisper.start()
        reading.roles[worker_pid(whisper)] = "whisper"
        return {}

    def stop_whisper() -> dict:
        reading.roles.pop(worker_pid(whisper), None)
        whisper.stop()
        return {}

    def ctc_step(lang: str, command: tuple) -> dict:
        return children[lang].ask(*command)

    with contextlib.ExitStack() as cleanup:
        cleanup.callback(shutil.rmtree, work, ignore_errors=True)
        cleanup.callback(lambda: [c.exit() for c in children.values()])
        cleanup.callback(whisper.stop)
        cleanup.callback(stem.stop)

        reading.step("download", lambda: download_models(args.models_dir), measure=False)
        reading.environment = describe_environment(args, args.models_dir, song, duration)
        reading.step("baseline", lambda: None)

        if args.no_mpv:
            reading.skip("mpv", "--no-mpv")
        else:
            import mpv

            def start_mpv() -> dict:
                player = mpv.MPV(loop_file="inf", mute=True, terminal=False, force_window=True)
                cleanup.callback(player.terminate)
                player.play(str(song))
                time.sleep(MPV_SETTLE_S)
                return {"message": f"vo {player.current_vo}, time-pos {player.time_pos}"}

            reading.step("mpv", start_mpv)

        def start_stem() -> dict:
            stem.start()
            reading.roles[worker_pid(stem)] = "stem"
            return separate("stems1")

        reading.step("stem_job", start_stem)
        reading.step("whisper_start", start_whisper)

        def transcribe() -> dict:
            whisper.transcribe_words(vocals[0], refine=False)
            return {}

        if vocals:
            reading.step("whisper_job", transcribe)
        else:
            reading.skip("whisper_job", "no vocal stem")
        reading.step("whisper_stop", stop_whisper, settle_s=STOP_SETTLE_S)

        if vocals:
            mono_16k(vocals[0], work / "vocals16k.npy")
        n_chars = round(CHARS_PER_SECOND * duration)
        for lang in MODELS:

            def spawn(lang=lang) -> dict:
                children[lang] = CtcChild(
                    model_folder(args.models_dir, lang), MODELS[lang][4], reading.roles
                )
                return ctc_step(lang, ("load",))

            loaded = reading.step(f"ctc_load {lang}", spawn)
            if loaded is not None and vocals:
                reading.step(
                    f"ctc_align {lang}",
                    lambda lang=lang: ctc_step(
                        lang, ("align", str(work / "vocals16k.npy"), n_chars)
                    ),
                )
            else:
                reading.skip(f"ctc_align {lang}", "model not loaded or no vocal stem")
            if lang == "yue" and loaded is not None:
                reading.step("stem_beside yue", lambda: separate("stems2"))
            if lang in children:
                reading.step(f"ctc_exit {lang}", children[lang].exit, settle_s=STOP_SETTLE_S)

        reading.step("whisper_restart", start_whisper)

    if reading.monitor.failure:
        print(f"WARNING: nvidia-smi polling stopped early: {reading.monitor.failure!r}")
    print(f"wrote fit_reading.json and fit_reading.txt in {out_dir}")


if __name__ == "__main__":
    main()
