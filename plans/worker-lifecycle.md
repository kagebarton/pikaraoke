# Worker lifecycle: one shared subprocess handle

Model: Claude Sonnet 5.5 (build); Claude Opus 5.5 (spec, gate read, review).
Size: Large (concurrency). Branch `worker_lifecycle`, worktree
`.claude/worktrees/worker_lifecycle`. Results log: `plans/worker-lifecycle-log.md`.

## Goal

`StemWorker`, `WhisperWorker` and `CtcAlignWorker` (`pikaraoke/pipeline/workers/`) each carry
their own copy of the main-app side of a model subprocess: start with fresh pipes, wait for the
model, stop, kill, is-alive, send a job, forward the cancel, wait for the answer. The copies have
drifted apart (stem never waits for its model; CTC never restarts a dead subprocess; stem's
answer wait misses a closed pipe; CTC's `kill` keeps the process handle). Move that code into one
handle in `_ipc.py` and have each worker keep only its own job messages. Nothing Ken sees or hears
changes, except that a stem model that fails to load now shows at app start.

Source: `plans/open-issues/pipeline.md`, "Three copies of the model-worker lifecycle".

## Prerequisite: the late-cancel hang fix lands first

The hang ("A late cancel can hang the queue", same file) is a separate Small change, ruled below.
It must be on `dev` before Phase 1: rebase this branch onto `dev` first (it holds only plan
commits until then). The shared handle inherits the fixed cancel handling: the main app drains
the cancel pipe only **before** sending a job, never after the answer.

## Rulings (Ken, 2026-12-17)

1. **Order.** Fix the hang first as its own Small change; this refactor follows as a Large spec.
2. **Hang fix waived to Small.** Sonnet on a short branch, Self-Review only, no plan or gate.
3. **Hang fix shape.** The entry's fix in all three workers: drop the main app's post-job drain
   of the cancel pipe in `CtcAlignWorker.align`, `WhisperWorker._run_job` and
   `StemWorker.separate` (the stem worker has the same double read; the entry named only two).
   The pre-job drain stays. Not job-numbered cancels: the window it leaves opens only when a job
   on the same worker starts within milliseconds of the last one ending.
4. **Stem waits for its model.** The stem subprocess sends `("ready",)` after loading, and its
   `start()` blocks until then, like the other two. Startup grows by about one stem-model load,
   since whisper no longer loads beside it.
5. **Restart before a job, all three.** The shared job call restarts a dead subprocess before
   sending (today whisper and stem do, CTC doesn't). Whisper is called several times within one
   song (de-reverb retry, windowed re-align), and this restart is what lets the song recover after
   one call runs out of memory. Keep whisper's fast-fail: a cancel already set after the restart
   raises the worker's cancelled error without sending.
6. **Gate is the builder's GPU smoke** (GATE A), read by Opus and Ken from the log. No listening.

## Assumptions (Ken may overrule)

- **A base class, not a held object.** `ModelWorker` in `_ipc.py`; each worker subclasses it and
  supplies its subprocess target and arguments, a display name, a load timeout, its cancelled
  error type, and the mapping of its `"ok"` answer. Callers (`orchestrator.py`, `gpu_room.py`,
  `processing_manager.py`, the stages) see the same public methods as today.
- **Main-app side only.** The subprocess job loops (`_serve` in CTC, `_whisper_worker_main_inner`,
  stem's `_worker_main`) stay per worker: stem swaps and restores models around a job, whisper
  has two job kinds and its own out-of-memory diagnostics, so a shared loop would need a callback
  for most of its body. Only the ready message is added to stem's.
- **Unified details**, each the safer of today's variants: `kill()` clears the process handle
  (CTC doesn't today); `stop()` on a dead process closes the pipes (only CTC does today); a closed
  result pipe during load or a job raises `WorkerDiedError` (stem's job wait doesn't catch it
  today); the main app keeps holding the child's pipe ends until stop, as now.
- **Stem load timeout** 120 s, the CTC figure; the builder measures a cold load in GATE A and
  logs it.
- `whisper_worker.py` keeps exporting `AlignmentCancelledError` (CTC imports it from there).

## Phases and commits

### Phase 1: the shared handle (commits 1-3)

1. `refactor(workers): shared ModelWorker handle; CTC worker moves onto it`. New class in
   `_ipc.py`: start (pipes, spawn, ready wait with timeout, death check), stop, kill, is_alive,
   and the job call (restart if dead, pre-job drain, send, cancel forwarder, answer wait, map
   `"ok"`/`"cancelled"`/`"error"`). `CtcAlignWorker` keeps `align()` as a thin call and its
   subprocess code. Tests: the handle's lifecycle and job call in a new
   `tests/unit/test_worker_ipc.py` with a fake target; CTC's lifecycle tests that the new file now
   covers are deleted from `test_ctc_align_worker.py`.
2. `refactor(workers): whisper worker on ModelWorker`. `_run_job` and the lifecycle methods go;
   `align_refine` and `transcribe_words` call the shared job call. Duplicate tests deleted from
   `test_whisper_worker.py`.
3. `refactor(workers): stem worker on ModelWorker, waits for its model at start`. Subprocess
   sends `("ready",)` after `load_model`; `separate()` becomes a thin call. Update the
   orchestrator's `start()` docstring (stem load failures now surface there). Duplicate tests
   deleted from `test_pipeline_stem_worker.py`.

Each commit: worker tests with `-x`, then full `pytest -q` tail; pre-commit on changed files.
Log entry per commit ends with a **Guessed** line.

### GATE A: GPU smoke (builder runs, Opus and Ken read)

On this box, from the worktree (link `models/` first; one app instance at a time; 15 min GPU
cooldown between runs). Log, per row: what ran, outcome, wall time, and the worker log lines.

| # | Run | Pass when |
|---|-----|-----------|
| 1 | App start | Stem then whisper report ready; stem cold-load time logged |
| 2 | An English song, end to end | Finishes; its `.ass` matches one made from `dev` for the same song (if not byte-identical, log the diff) |
| 3 | A Chinese song, end to end | CTC loads after whisper stops; finishes; `.ass` compared as in 2 |
| 4 | Cancel during stems, then queue a song | Cancelled cleanly; next song finishes |
| 5 | Cancel during whisper, then queue a song | Same |
| 6 | Cancel during CTC, then queue a song | Same |
| 7 | Kill the whisper subprocess between two whisper calls in one song (`kill -9` its PID while the song is in its de-reverb retry or re-align) | Next call restarts it; the song finishes |

Songs: pick from the library (one English with lyrics, one Mandarin); name them in the log.
Stop after the log entry; Opus reads it with Ken.

### Review

After GATE A: `/code-review high <base>..<head>` over commits 1-3, files
`pikaraoke/pipeline/workers/{_ipc,stem_worker,whisper_worker,ctc_align_worker}.py` and their
tests. Name this spec's Phase 1, the log's Guessed lines, and three finder angles:
correctness (cancel, death and timeout paths match today's per worker, rulings 4 and 5),
simplicity (no per-worker switches left in the base, no dead code from the old copies), and
robustness (pipe close on every exit path, no second reader of the cancel pipe). Production
profile: one admin (Ken); songs on a local disk on the Linux box, in one library folder that is
not a drive root.

## Done

Review findings fixed or logged; the `pipeline.md` lifecycle entry deleted on landing; branch
landed on `dev` and retired as `archive/worker_lifecycle`.
