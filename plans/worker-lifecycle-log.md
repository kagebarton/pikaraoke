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
- `ctc_align_worker.py`: `CtcAlignWorker(ModelWorker)`; `align()` is one `_run_job` call. Parent-side
  code 484 -> about 330 lines in the file. Subprocess code untouched.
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
