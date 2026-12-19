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

## 2026-12-18: GATE A, GPU smoke on branch 6bad7d8b (Sonnet)

Run from the worktree with `models/` linked; one app instance at a time; 15 min idle between GPU
runs, except the last two `dev` cross-checks (below). No code changed. Songs, both from
`~/pikaraoke-songs`: English `Adele - Someone Like You---hLQl3WQQoQ0`; Mandarin
`周杰倫 Jay Chou - 晴天 (Sunny Day)---DYptgVvkVLQ`. Both are real library songs: their stems were
moved aside so the pipeline ran stems, whisper (and CTC), and each was regenerated through
`POST /song_info/regenerate` (the app's own regen backup ran first). Their pre-run files are
copied in the scratchpad `orig/`.

**Baseline.** The library's `.ass` files predate the current pipeline (English 11-19, Mandarin
12-13), so the "made from `dev`" baseline was made first: app from the main checkout at `dev`
35cb9ed6, stems moved aside, regen. English 16:28:22 to 16:32:46 (4 min 24 s); Mandarin 16:48:02 to
16:49:41 (1 min 40 s).

**Capturing worker lines.** The app's stdout does not carry pipeline-thread log records (they go
to the processing terminal). The branch was run through a wrapper that adds a file handler on the
`pikaraoke` logger (`scratchpad/run_app.py`; it needs an `if __name__ == "__main__"` guard, or the
spawned workers re-run it and die; the first two start attempts were discarded for that).

| # | Run | Result | Evidence (branch app log, 2026-12-18) |
|---|-----|--------|-----|
| 1 | App start | Pass | Stem subprocess started 17:11:31.188, ready 17:11:38.078 (6.9 s); whisper started 17:11:38.079, ready 17:11:46.460 (8.4 s); 15.3 s in all. Not a cold-disk load: the models had been read earlier the same hour, so the 120 s stem timeout is untested by this figure. |
| 2 | English, stems away | Pass | 17:13:17 to 17:17:41 (4 min 24 s, equal to `dev`); stem_separation 62.3 s. `.ass` and vocal m4a byte-identical to the `dev` baseline; the debug bundle differs only in `captured_at` and `model_path`. Two `line 17 / line 44 slice-align failed ... 'NoneType' object has no attribute 'language'` warnings; the identical output means `dev` hits them too. |
| 3 | Mandarin, stems away | Pass | 17:32:43 to 17:34:21 (1 min 38 s; `dev` 1 min 40 s). CTC started 17:34:08.968, ready 17:34:17.825 (8.9 s); whisper restarted 17:34:22.879 after it. `.ass` and vocal m4a byte-identical to `dev`; bundle differs in `captured_at`, `model_path` and a random regen temp-folder name. |
| 4 | Cancel during stems, then queue | Pass | stem_separation began 17:49:03; cancel POSTed 17:49:11; the row was gone 2 s later; no worker restart logged. Re-queued 17:49:13: finished 17:53:37, `.ass` identical to the `dev` baseline. |
| 5 | Cancel during whisper, then queue | Pass | Cancel 18:08:45, five seconds into lyric_align (whisper's no-refine transcribe); row `cancelling` at 18:08:47, regen refused until 18:08:50, no whisper restart logged. Re-run 18:08:51 to 18:11:46, cached stems. |
| 6 | Cancel during CTC, then queue | Pass | Cancel 18:26:57, the second CTC `ready` was logged; whisper restarted 18:26:59 (ready 18:27:11). Re-run 18:27:12: CTC started 18:27:13, ready 18:27:18, `.ass` written 18:27:22, cached stems. |
| 7 | `kill -9` whisper mid-song | Pass | PID 75420 killed 18:42:36, 34 s into lyric_align: `section lines 7-16 slice-align failed, degrading: Whisper worker died during job (exit=-9)`, then `Whisper worker subprocess (PID 75420) is not alive; restarting before next job`, new PID 80946 ready 18:42:44.868 (8.5 s); song finished 18:45:44 (3 min 42 s). |

**Cached-stem comparison (rows 5, 6, 7).** These re-runs read the vocal stem back from its m4a
(`load_vocal`), not a fresh separation, so they differ from the fresh-stem `dev` baseline: row 5
by 41 lines (timing offsets of a few centiseconds). To check the workers, not the input, `dev`
was run on the same cached stems at 19:02: English `.ass` byte-identical to branch row 5;
Mandarin byte-identical to branch row 6. Branch row 7 differs from the `dev` cached English
in 22 lines, the section that the kill degraded. A script early-return in row 6 printed
"identical" against the pre-run file; the table is from the explicit check after it finished.

**Not exercised:** a graceful `stop()` (the app was ended with SIGTERM, which leaves no
subprocess: GPU back to 6 MiB, no stray process); a stem model that fails to load (needs a
broken model file); a load past the timeout.

**Observed, not this branch's:** the `'NoneType' object has no attribute 'language'` warning, from
whisper subprocess code this branch does not touch, degrades a line to a coarser timing on this
song with `dev` too.

**Library state left:** both songs regenerated by current `dev` code on cached stems (their
`.ass`, bundle and stems), with the app's regen backups under `regen_backups/` and the originals
in the scratchpad `orig/`.

**Guessed:** (1) Songs: the two named above, picked for having cached lyric sources. (2) The
baseline came from an extra `dev` run on the real library rather than the existing `.ass` files,
since those were made by older code. (3) Rows 5 to 7 ran on cached stems to keep each GPU run
short; rows 2 and 3 cover the full path. (4) The 15 min idle was kept between rows and before
the branch session, but not before the two `dev` cross-checks (a 3 min and a 20 s run, GPU 36 to
53 C).

## 2026-12-18: review, /code-review high 77474ca0..6bad7d8b (Opus)

GATE A read with Ken: rows 1-7 pass as logged. Review over `_ipc`, the three workers,
`orchestrator.start()` docstring and their tests; three finder angles per the spec's Review
section; production profile as in CLAUDE.md.

Findings, as triaged (fix list for the Sonnet fix commit):

| # | Where | Finding | Triage |
|---|-------|---------|--------|
| 1 | `_ipc.py` `_run_job` (~199) | A load that times out calls `kill()`, which clears `_process`; the next job then raises "not running" instead of restarting. New for stem (its `start()` used to return at once). Also a restart timing out inside a song fails every later call in it. | Easy: restart when the handle is None but the worker has started before; keep "not running" for a never-started worker |
| 2 | `_ipc.py` start | Subprocess dying during load leaves the pipes open; an unexpected boot message does not kill the subprocess | Easy |
| 3 | `_ipc.py` stop | `stop()` on a dead process closes the pipes but keeps the handle | Easy: clear the handle there too |
| 4 | tests | A duplicate test; `TestIpcPrimitives` sits in `test_pipeline_stem_worker.py`, belongs in `test_worker_ipc.py` | Easy |
| 5 | tests | Stop-sentinel test never checks the fake received the sentinel | Easy: fake records it |
| 6 | code comment | Stale "both workers" comment | Easy |
| 7 | tests | Fake targets and fixture repeated across four test files | Worthwhile, test-only: move to a shared helper in the fix commit |
| 8 | `_run_job` + subprocess job loops | Lost cancel at job start: a cancel already set when the job is sent is forwarded at once, then the subprocess's own pre-job drain (whisper line ~392, CTC and stem alike) eats it, so the job runs to the end. Present on `dev` too. | Worthwhile: main-app fast-fail now (cancel set before send raises the cancelled error, nothing sent); subprocess drain change is outside "main-app side only", log in `plans/open-issues/pipeline.md` naming the subprocess drain as its cause |

From open issues: none; the "Three copies of the model-worker lifecycle" entry is deleted on
landing.

Seen at GATE A, not this branch's: `'NoneType' object has no attribute 'language'` in whisper
slice-align degrades lines on the Adele song on `dev` too. Add a `pipeline.md` entry on landing.

## 2026-12-18: fix commit for review findings 1-8 (Sonnet)

Commit 206087a3. Tests: worker files 77 passed with `-x`; full `pytest -q` 6531 passed (121 s);
pre-commit clean (pycln dropped one unused import in `test_whisper_worker.py`, the four worker
test files re-run after).

| # | Done |
|---|------|
| 1 | `ModelWorker._started` set when a start reaches ready, cleared by `stop()`. `_run_job` restarts when the handle is None or dead and `_started` is set; a never-started or stopped worker still raises "not running". Tests: a restart that times out, then the next job restarts and answers; a stopped worker raises. |
| 2 | `start()` kills on any failure while waiting (death, timeout, unexpected boot message), so pipes close and the handle clears. Test: a bad boot message leaves no process and closed pipes. |
| 3 | `stop()` now always ends in `kill()`, so a dead process's handle clears too. |
| 4 | `TestIpcPrimitives` moved to `test_worker_ipc.py`; stem's duplicate load-dies test deleted. |
| 5 | Stop test's fake records what it receives; asserts the `None` sentinel. |
| 6 | "both workers" comment now "all three workers". |
| 7 | `FakeProcess` and `FakeContext` live in `tests/unit/worker_fakes.py`; the four test files import them. The per-file `serve` and `worker_with` fixtures stay: their entry-point signatures differ. |
| 8 | Main-app fast-fail: a cancel event already set after any restart check raises the worker's cancelled error, nothing sent (was only after a restart). Message is now "<name> job cancelled before it was sent". Tests: set before the job, set after a restart. Subprocess-side drain not touched; goes to `open-issues/pipeline.md`. |

**Guessed:** (a) `stop()` means stopped: a later job raises instead of restarting, so the GPU room's
deliberate stops are not undone by a stray call; the spec was silent. (b) `_started` is set only
once a start reaches ready, so a first start that fails at boot still raises "not running" on a
job, not a surprise load. (c) `start()` catches `Exception`, kills, re-raises, rather than
listing the three failure types. (d) The fast-fail check moved out of the restart branch to cover
every job; the restart-specific message is gone.
