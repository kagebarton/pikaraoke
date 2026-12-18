# Worker lifecycle: Results log

Append-only. Raw tables and provenance, no verdicts. Each phase entry ends with a **Guessed** line.
Spec: `plans/worker-lifecycle.md`.

## 2026-12-17: spec written (Opus)

Rulings 1-6 from two question rounds with Ken. Baseline on `dev` d8fad277: worker tests
(`test_whisper_worker.py`, `test_pipeline_stem_worker.py`, `test_ctc_align_worker.py`) 76 passed
on the Linux box. No build yet.

## 2026-12-18: Phase 1 commit 1, shared handle and CTC (Sonnet)

Branch `worker_lifecycle`, built on spec commit 77474ca0 (dev 5afa2d6b). Commit
`refactor(workers): shared ModelWorker handle; CTC worker moves onto it`.

- `_ipc.py`: `ModelWorker` with `start`, `stop`, `kill`, `is_alive`, `_run_job` (restart if dead,
  fast-fail on a set cancel after the restart, pre-job drain only, forwarder, answer wait),
  `_await_message` (shared by the start-up wait and the job wait). Subclass hooks: `name`,
  `load_timeout`, `cancelled_error`, `entry_point()`, `entry_args()`, `_answer(msg)`.
- `ctc_align_worker.py`: `CtcAlignWorker(ModelWorker)`; `align()` is one `_run_job` call. The file went from 484 to 351 lines. Subprocess code untouched.
- Tests: new `tests/unit/test_worker_ipc.py` (20 tests: start, job, restart, cancel, stop and
  kill). `test_ctc_align_worker.py` parent-side section cut to 4 tests (job carries stem and
  units, spans returned, cancel maps to `AlignmentCancelledError`, entry point and args); deleted
  as covered by the new file: boot death, "died between jobs is not restarted" (now it restarts,
  ruling 5), stop sentinel, never-started, align-without-start, error reply.
- Test runs: worker tests `-x` 36 passed. Full `pytest -q`: 6534 passed, 11 failed, the known 9 in
  `test_search_routes.py` and 2 in `test_library_routes.py` (`TestLrclibLyricsRoute`). Pre-commit
  clean on the four changed files.

**Guessed:** (1) Subclass hooks are two methods (`entry_point`, `entry_args`) plus `_answer`, not
class attributes, because the entry points are defined below the class in each module. (2) The
display name is an instance attribute for CTC (`"CTC worker (zh)"`), so its messages now carry the
language. (3) Messages unified: cancelled is `"<name> job cancelled (model still loaded)"`,
error is `"<name> error: <text>"`; no caller matches on the old texts (grep'd `pikaraoke/`). (4)
"Not running" means `_process is None`, so after `kill()` (handle cleared, ruling's unified
detail) a job raises `WorkerDiedError` instead of restarting; only a handle whose process died
restarts. (5) `stop()` on a dead process closes the pipes but keeps the handle (as the spec says),
so a job after `stop()` restarts it for all three; CTC raised before. (6) A load timeout kills
the process, then raises `TimeoutError` (as before). (7) The fast-fail on a cancel set after a
restart now applies to all three workers, not only whisper.

## 2026-12-18: Phase 1 commit 2, whisper worker on ModelWorker (Sonnet)

Commit `refactor(workers): whisper worker on ModelWorker`.

- `whisper_worker.py`: `WhisperWorker(ModelWorker)` keeps `align_refine` and `transcribe_words`
  (each one `_run_job` call), the config and pty arguments, and `AlignmentCancelledError`
  (still exported here; CTC imports it). Its own `start`, `stop`, `kill`, `is_alive`, `_run_job`
  and `_close_all_connections` are gone. 1055 -> 820 lines. The subprocess code is untouched.
- `test_whisper_worker.py` 679 -> 204 lines. Deleted: `TestStart`, `TestRunJob`, `TestAutoRestart`,
  `TestIsAlive`, `TestStopKill` (the first three re-implemented the code under test inline; the
  rest are covered by `test_worker_ipc.py`) and `TestCancelForwarding` (tests `_ipc.forward_cancel`,
  already covered in `test_pipeline_stem_worker.py::TestIpcPrimitives`). The job-message tests
  moved onto a real `start()` with a thread for the subprocess (parametrized, same cases) plus one
  test that the entry args carry the config, log level and pty.
- Test runs: worker tests `-x` 12 passed in the whisper file. Full `pytest -q`: 6520 passed, 11
  failed, the same known 9 + 2. Pre-commit clean. (The full run overlapped uncommitted stem edits
  made after it started; commit 3 gets its own full run.) Also folded in here: a line-count fix
  to the commit 1 entry above.

**Guessed:** (1) The log level handed to the subprocess is still read at each `start()`
(`logger.getEffectiveLevel()`), so a restart picks up the current level, as before. (2) Whisper's
`stop()` on a live process now ends with `kill()`, which clears the process handle (before it
kept it); a job after `stop()` therefore raises "not running" instead of restarting. (3)
`TestCancelForwarding` deleted rather than moved: `forward_cancel` stays covered by the stem test
file's primitives class.

## 2026-12-18: Phase 1 commit 3, stem worker on ModelWorker, waits for its model (Sonnet)

Commit `refactor(workers): stem worker on ModelWorker, waits for its model at start`.

- `stem_worker.py`: `StemWorker(ModelWorker)`; `separate()` is one `_run_job` call and `_answer`
  maps `("ok", vocal, instrumental)` to two `Path`s. The subprocess sends `("ready",)` right after
  `load_model` and the GPU-cache clear, before its job loop. New `STEM_LOAD_TIMEOUT_SEC = 120`.
  665 -> 523 lines. `WorkerDiedError` stays in `__all__` (the stage imports it from here).
- `orchestrator.py`: `start()` docstring says each worker blocks until its model is loaded.
- `test_pipeline_stem_worker.py` 400 -> 426 lines: the mock-based `TestStemWorkerSeparate` (and
  its helper) replaced by real-`start()` tests with a thread for the subprocess: job tuple and
  model override, ok to two paths, cancelled to `WorkerCancelledError`, a load that dies raises
  `WorkerDiedError`, entry args match the subprocess signature. The deleted restart, mid-wait
  death and cancel-event cases are covered in `test_worker_ipc.py`. `TestIpcPrimitives` kept.
- Not unit-tested: the subprocess sending `("ready",)` (needs torch and audio-separator); GATE A
  row 1 covers it. Stem cold-load time is measured there.
- Test runs: worker tests `-x` 74 passed (stem, ipc, whisper, ctc files). Full `pytest -q`: 6517
  passed, 11 failed, the known 9 + 2. Pre-commit clean on the changed files.
- Worker test counts: 76 on the spec baseline (whisper, stem, ctc files) -> 74 now across those
  three files plus `test_worker_ipc.py` (20 of the 74).

**Guessed:** (1) The ready message goes after `_clear_gpu_cache()`, so "ready" means the model is
loaded and the card tidy. (2) A stem model that fails to load makes the subprocess exit, which the
parent reports as `WorkerDiedError` from `start()`; no new error text. (3) The stem load timeout
is the CTC figure (120 s) per the spec, and the 60 s whisper wait now starts after stem is ready,
so total start-up is the sum of the two. (4) The stage's `except WorkerDiedError` and the
cancelled mapping are unchanged; `WorkerCancelledError` is the base's `cancelled_error`.
