# Backing loudness normalization

Model: Claude Sonnet 5.5

Branch / worktree: `backing_loudness` at `.claude/worktrees/backing_loudness`, cut from `dev` `1507d29f`.

## Problem

Songs play at very different volumes with `normalize_audio = True`. Two causes, measured
2026-11-29 on all 249 songs (raw data and scripts in `plans/backing-loudness/`):

1. **The stored gain is the wrong number.** `LoudnormAnalyzeStage` stores ffmpeg loudnorm's
   `target_offset`, which is `target_i - output_i` of loudnorm's own *dynamic* first pass (the
   residual after compression), not `target_i - input_i`. Stored values run -2.39..+0.05 dB; a
   -8.5 LUFS master needs about -16 dB. Verified on Frozen - Let It Go: input_i -22.37,
   output_i -21.61, target_offset -2.39 = -24 - (-21.61).
2. **Only 54/249 songs have a value.** The stage runs only on a fresh-stem pipeline; imports,
   `backfill_artifacts.py`, and regens that reuse stems never write one.
3. **Secondary: vocal dominance.** All songs play as a stem remix (vocal at the singer's level +
   backing at 1.0). At 50% vocal, the remix is 0.6..7.0 dB quieter than the full mix, and how
   much tracks vocal-minus-backing loudness (r = -0.66). A correct full-mix gain still leaves a
   3.1 dB p10-p90 spread.

Spread of played loudness at 50% vocal, target -24 (from `analyze.py`):

| Method | min | p10 | median | p90 | max | p10-p90 | sd |
|---|---|---|---|---|---|---|---|
| raw full mix | -24.9 | -20.6 | -14.2 | -8.5 | -5.9 | 12.1 | 4.4 |
| today (remix + stored offset) | -30.9 | -23.3 | -16.9 | -12.5 | -9.2 | 10.8 | 4.2 |
| A: correct full-mix gain | -31.0 | -28.5 | -26.4 | -25.4 | -24.6 | 3.1 | 1.2 |
| B: gain from predicted remix | -25.1 | -24.4 | -24.1 | -23.8 | -23.4 | 0.6 | 0.2 |
| C: gain from backing stem only | -24.2 | -23.6 | -23.0 | -22.2 | -18.9 | 1.4 | 0.7 |

Songs short of target under the -1 dBTP limit (worst case vocal 100%, backing-only gain,
`peak100.tsv`):

| Target | songs short | median short | worst |
|---|---|---|---|
| -24 | 12 | 1.8 | 2.8 |
| -21 | 36 | 2.5 | 5.8 |
| -18 | 96 | 2.3 | 8.8 |
| -16 | 157 | 2.4 | 10.8 |
| -14 | 222 | 3.4 | 12.8 |

## Decisions (Ken, 2026-11-29)

- **Backing only.** The gain puts the backing stem at the target; the guide vocal sits on top at
  the singer's level. The gain does not depend on the vocal slider.
- **Ballad cap.** The gain may not push the whole mix at 50% vocal more than 2 dB over target.
  Affects the sparse-backing songs (Wicked For Good - The Girl in the Bubble +5.1, Rent - Will I
  +4.5, several Last Five Years +3..3.7).
- **Plain limit, no limiter.** The gain may not push the remix at 100% vocal over -1 dBTP. No
  `alimiter` in the graph.
- **Target is an info-page setting**, default -24 LUFS, range -30..-20 (above -20 the plain limit
  leaves too many songs short), step 1. A change applies to the playing song too.
- **Measurements live in the backing stem file**, as tags, not in the DB. Store measurements, not
  gain: a target change never re-measures. Own tag names, not ReplayGain fields (our peak is the
  pair's, not the file's).
- **Old path deleted**: `LoudnormAnalyzeStage`, `loudnorm_target_*` config, `loudnorm_offset_db`
  column and its forwarders, the offset persistence in `processing_manager`.
- `normalize_audio` keeps its default (off) and stays the master switch.

Change from what was said in chat: songs **without stems play un-normalized** (the chat said a
full-mix fallback). The fallback would need a second storage place for a case the queue hold
already makes rare. Tell Ken at the first checkpoint.

## Design

### Tag contents

Three freeform MP4 atoms on `nonvocal/<stem>---nonvocal.m4a`, values as decimal strings:

| atom | meaning |
|---|---|
| `----:com.pikaraoke:backing_lufs` | integrated loudness of the backing stem |
| `----:com.pikaraoke:mix50_lufs` | integrated loudness of vocal x0.5 + backing, `amix normalize=0` |
| `----:com.pikaraoke:mix_peak_dbtp` | true peak of vocal x1.0 + backing |

The tag describes the stem *pair*. Stems are always regenerated together, so a fresh pair has
no tag. A missing atom = unmeasured. The 0.5 reference is a module constant baked into the
measurement; changing it means re-measuring (document beside the constant).

### Gain

```
gain_db = min(target - backing_lufs,          # backing at target
              target + 2.0 - mix50_lufs,      # ballad cap
              -1.0 - mix_peak_dbtp)           # plain limit
```

Constants `BALLAD_HEADROOM_DB = 2.0`, `PEAK_CEILING_DBTP = -1.0`, `MIX_REFERENCE_VOCAL = 0.5`. A
silent backing (ebur128 reports -70.0) is fine: the other two terms bound it. Test it.

### New module `pikaraoke/lib/stem_loudness.py`

- `StemLoudness` frozen dataclass (the three numbers).
- `measure(vocal: Path, nonvocal: Path) -> StemLoudness`: ffmpeg `ebur128` (`peak=true` for the
  peak). One decode with `asplit` and three `ebur128` instances is preferred; parse each summary by
  its `Parsed_ebur128_N` prefix. If that parse gets fragile, three runs are acceptable (baseline
  scripts `measure.sh` / `peak.sh` show the exact filter graphs). Raise a specific error on a
  missing summary; never return a guess.
- `read_tag(nonvocal: Path) -> StemLoudness | None`: mutagen `MP4`; None on any missing atom or
  unparsable value (log the latter).
- `write_tag(nonvocal: Path, values: StemLoudness) -> None`: copy to a sibling temp in the same
  folder (e.g. `.<name>.tagging`, a name `song_files()` does not match), tag the copy, `os.replace`
  onto the original; unlink the temp on failure. Sibling, not `get_temp_directory()`, because
  `os.replace` cannot cross filesystems (library copy on `/media/ken/Data`); say so in a comment.
  Atomic: a crash leaves the old stem intact, never a half-rewritten `moov` (stems have `moov`
  after `mdat`).
- `gain_db(values: StemLoudness, target: float) -> float`.
- Add `mutagen` to `pyproject.toml` dependencies (installed today only as a yt-dlp extra).

### Where measuring happens

1. **Pipeline**: new `StemLoudnessStage` after `FFmpegTranscodeStage` in
   `processing_manager.py`'s stage list and in `library_regen.py`'s builder, in *both* branches
   (fresh stems and `LoadVocalFromM4aStage` reuse). No-op when the tag is present. Covered by the
   existing busy guard (rename/delete refused while the job runs).
2. **Sweep**: after each library sync (startup and admin Sync Now, `karaoke.py`
   `_background_sync`), a background thread tags every song with both stems and no tag,
   sequentially, `-threads 1`, one song at a time. Skip songs `LibraryTools.is_busy()` reports.
   While it works on a song, `is_busy()` must report that song too, so rename/delete are refused
   for that window (same check-then-act tolerance as pipeline jobs). One sweep at a time; a sync
   during a sweep does not start a second. Log a count at the end. On Windows `os.replace` onto a
   stem mpv has open raises `PermissionError`: catch, log, leave for the next sweep.

Keep the sweep its own small class (in `stem_loudness.py` or beside it); `ProcessingManager`'s
queue is wrong for it (it would show 249 jobs on the processing pages and hold regens behind
them).

### Playback

- `PlaybackController.play()`: when `normalize_audio` is on and both stems exist, read the tag and
  compute `gain_db` with the `loudness_target` preference; None otherwise (no tag yet, no stems,
  switch off). Replaces the `get_loudnorm_offset` call and constructor argument.
- `MPVController.build_filter`: drop `normalization_db` from the single-stem branch (nothing sets
  it any more). Dual-stem keeps `[mixed]volume=<gain>dB`.
- Live change: `MPVController.set_normalization(db: float | None)` stores and calls
  `_rebuild_lavfi_complex()`, like `set_vocal_volume`. `PlaybackController` gets a method that
  recomputes the current song's gain and calls it; `routes/preferences.py` calls that when
  `loudness_target` or `normalize_audio` changes (the `audio_delay` pattern there).

### Setting

- `PreferenceManager.DEFAULTS["loudness_target"] = -24.0`.
- `info.html`: number input after the normalize checkbox, `min=-30 max=-20 step=1`,
  `data-pref="loudness_target"`, with a `MSG:` comment. Label along the lines of "Normalized
  loudness in LUFS (higher = louder; raise for quiet TVs, max -20)". Pass the value from
  `routes/info.py`. Server-side, clamp to the range (the route accepts any string).
- Regenerate the babel catalogs the way recent UI branches did (see `archive/tv_screens`'s
  catalog commit).

### Deletions

`pipeline/stages/loudnorm_analyze.py` + its tests; `loudnorm_target_i/tp/lra` in
`pipeline/config.py`; `LoudnormAnalyzeStage` in `processing_manager.py`, `library_regen.py`,
`scripts/backfill_artifacts.py`; `set/get_loudnorm_offset` in `karaoke_database.py` and
`song_manager.py`; the offset persistence block in `processing_manager.py`; `Phase.LOUDNORM` if
nothing else uses it (check the processing page's phase labels); `loudnorm_offset_db` from
`_SCHEMA`, plus a migration that drops it when present (SQLite 3.51 here; `DROP COLUMN` needs
3.35+). Grep `loudnorm` afterwards: only the migration should remain.

## Commits

1. `stem_loudness` module + `mutagen` dependency + tests: gain math (each of the three terms
   winning, silent backing), ebur128 summary parsing from captured stderr samples, tag round trip
   on a small real `.m4a` fixture (generate once with ffmpeg, commit it; mutagen is a library, not
   external I/O), `write_tag` leaves the original intact when tagging the copy fails.
2. Pipeline stage + sweep + `is_busy` hook + tests (mocked `measure`).
3. Playback reads tags; old offset path, stage, config, DB column deleted; migration + tests.
4. `loudness_target` setting, info page, live apply, catalogs + tests.

Self-review per CLAUDE.md after each. Commits 2 and 3 are multi-file core-pipeline changes:
track for the checkpoint review.

## GATE L (Ken)

After commit 4, run the app from the worktree (see memory: symlink `models/`), let the sweep tag
the library, then:

1. Script check: read every tag, compute played loudness at 50% vocal at -24. Expect backing
   within ~0.5 dB of target except songs held by the cap or the limit, and no song over target +
   2. Record a table in Results.
2. Ken listens to a set across the extremes at default settings: Ed Sheeran - Shape of You,
   Ne-Yo - Because Of You, The Lion King (1994) - Can You Feel The Love Tonight, Wicked For Good
   (2025) - The Girl in the Bubble, Lewis Capaldi - Someone You Loved, Frozen (2013) - Let It
   Go. Then moves the target to -20 mid-song and confirms the change is heard.

Stop at the GATE; Ken rules.

## Results log

| date | step | result |
|---|---|---|
| 2026-11-29 | baseline measurement | tables above; `plans/backing-loudness/*.tsv` |
| 2026-11-30 | commit 1 `231f2f63`: `stem_loudness` module + `mutagen` dep + tests (26 pass) | Real-song check of the one-decode graph matched the baseline TSV (Adele - Someone Like You: backing -18.0, mix50 -15.6, peak -1.4). Differs from the plan text: summaries are parsed by *named* ebur128 instances (`ebur128@backing`, `@mix50`, `@mix100`), not `Parsed_ebur128_N` (the numbers follow graph position and ffmpeg prints the summaries in its own order); `measure` is split into `measure_command` + `parse_summaries` + `measure` so the pipeline stage can run the command under `run_ffmpeg`'s cancel support. Silence: ebur128 floors loudness at -70.0 (finite), so the gain is never infinite; a both-silent pair gives a peak of `-inf`, which round-trips. `uv.lock` edited by hand (no `uv` on the VM): run `uv lock --check` on Windows. Self-review covers it (pure functions plus one atomic file write). |
| 2026-11-30 | commit 2 `e5bbe368`: `StemLoudnessStage` + `LoudnessSweep` + `is_busy` hook (full suite 5293 passed) | The stage sits right after `FFmpegTranscodeStage` in the download lane and, in `build_stages`, after the stems exist in both branches (ahead of the lyric stage); it reuses `Phase.LOUDNORM`. **Failure policy (not in the plan): a failed reading is logged and the job goes on**, because the sweep retries it and a song must not fail after the GPU work over a loudness number; a cancel still propagates. The sweep is `lib/loudness_sweep.py`, owned by `LibraryTools` (so no new constructor argument, no circular wiring); `is_busy` = job running/waiting or sweep measuring. Race handling: the sweep claims the song *before* it asks whether a job has it, so a regen that starts later sees the claim in `is_busy` and refuses; only the instant between a regen's own check and its enqueue stays open. New `stem_paths(song)` helper (the vocal/nonvocal path pair had five hand-written copies; `library_regen._stems_present` now uses it, the others are left for commit 3 where `playback_controller` is touched). The sweep runs whether or not `normalize_audio` is on (plan). **Pending for the checkpoint review: this commit is multi-file, core pipeline and concurrency** (sweep thread, claim ordering, `is_busy` side effects on regen/repair/edit refusals during the few seconds a song is measured). |
| 2026-11-30 | commit 3 `fbab2f81`: playback reads the tags; old offset path deleted (full suite 5288 passed) | `PlaybackController._normalization_db` reads the backing stem's tag and calls `gain_db` with `loudness_target`, held to -30..-20 by the existing `PreferenceManager.get_number` (so a blank or out-of-range saved value cannot reach the filter; commit 4 needs no extra server-side clamp). `loudness_target` default (-24.0) landed here, not in commit 4, because play() needs it. Single-stem graph lost its volume stage: **songs without stems now play un-normalized (the change from chat; tell Ken at the checkpoint)**. Deleted: `LoudnormAnalyzeStage` + tests, `loudnorm_target_*`, `loudnorm_offset_db` (v3 migration drops it; fresh DBs never have it; v2 migration no longer adds it), both DB methods and the two `SongManager` forwarders, the persistence block. `Phase.LOUDNORM` renamed `Phase.LOUDNESS` (new stage uses it; processing page key and label "analyzing" kept) so the only `loudnorm` left in code is the migration. `scripts/backfill_artifacts.py` measures the stems it makes (new `StemLoudnessStage` after transcode); a lyrics-only run leaves reused stems to the sweep. **One-way for the DB:** the first run of this branch drops the column; `dev` code run against that DB logs a warning on play (its offset lookup is wrapped) and carries on. **Pending for the checkpoint review: multi-file, touches the DB schema and the playback path.** |
| 2026-11-30 | commit 4 `7f6b5102`: `loudness_target` box on the info page + live apply (full suite 5299 passed); catalogs `4cc888c6` | Number box under the Normalize checkbox, range from `LOUDNESS_TARGET_RANGE` (the route passes it to the template, so the box and the player's hold share one source). **No separate server-side clamp was added**: the player holds a saved value to -30..-20 through `PreferenceManager.get_number`, which also covers a blank saved value. `MpvController.set_normalization` rebuilds the dual-stem graph like `set_vocal_volume`; single-stem songs are left alone. `routes/preferences.py` re-applies the gain on a `loudness_target` or `normalize_audio` change, **and on "reset preferences"** (one line, not in the plan: a reset flips the switch back off while a song may be playing). Catalog commit: one new msgid, untranslated everywhere (reads in English); the regen also brought in two strings dev's catalog lagged on and dropped one nothing uses. Self-review covers it (few lines, no new concurrency). |
| 2026-11-30 | GATE L prep | **Predicted from the baseline TSVs (no tags exist yet; this is the design's arithmetic, not the GATE result):** at target -24 over all 249 songs, backing lands at -24.0 for every song except 25 held by a term (16 by the ballad cap, 9 by the peak limit); the 50%-vocal mix spans -25.5..-22.0; no song over target +2; the 100%-vocal peak tops out at exactly -1.00. Largest gains: Wicked For Good - The Girl in the Bubble +8.3 (cap), Lion King - Can You Feel The Love +5.6 (limit), The Outsiders - Stay Gold +4.8; most negative: Ed Sheeran - The A Team -13.9, Ne-Yo - Because Of You -13.5, Shape of You -13.2. The limit is measured before the pitch shifter, so a transposed song can peak a little higher than the stored number (ruled "plain limit"; noted for the judge). **GATE L script check is ready: `PYTHONPATH=. python plans/backing-loudness/check_tags.py <library> [--target -24]`** prints raw tags, gain and played levels per song (read-only, no verdicts). Library on the VM today: 249 songs with both stems, 0 tagged. The sweep rewrites all 249 backing stems (copy + replace) on first start, ~10 s of ffmpeg each, one at a time. |
| 2026-11-30 | GATE L launch on the VM: fix `4545235c` (full suite 5302 passed) | **Bug in commit 2's wiring, found by the first GATE L launch.** The sweep was started only by `_background_sync`, so a start with no database (a throwaway `HOME`, a first install) did its blocking cold scan and never tagged anything until Sync Now or a restart: no ffmpeg, no sweep thread, 249 untagged after 100 s. Fixed by starting the sweep at the end of `_apply_scan_result`, which both scan paths run (a tripped circuit breaker still returns before it; `_background_sync` lost its call). Checked end to end on a fresh home with a one-song local library: `Loudness sweep: 1 tagged` five seconds after the scan. **Rename over the xrdp-mounted D: drive tested first** (`write_tag` on a copy of one stem in a scratch folder next to the library, twice, the second over an already tagged file): both succeeded, tags read back, duration unchanged, no `.tagging` left; about 3.5 s per write over the redirect, so the sweep of 249 should take roughly an hour. The sweep logs only a final count (plus a warning per skipped song); progress is read from outside with `check_tags.py` or `pgrep -x ffmpeg`. Self-review covers the fix (one call moved, tests rewritten around `_apply_scan_result`). |
| 2026-11-30 | GATE L step 1: script check, Opus judge read (read-only) of `plans/backing-loudness/gate_l_tags.tsv` (`check_tags.py`, target -24, VM sweep "249 tagged, 0 failed, 0 busy") | 249 rows; script summary: 0 without stems, 0 untagged. Two artifact quirks, data unaffected: `#OutofOz - 'Defying Gravity'...` starts with `#` (a comment filter drops it); the script's stderr summary landed in the `held_by` column of `Rent (2005) - One Song Glory` (stdout and stderr to one file; that song is not held). Recomputed `min(target - backing, target + 2 - mix50, -1 - peak)` from the raw tags: matches `gain_db` on every row, and every `held_by` label names the winning term. (a) 224 songs not held: backing played -24.0 on every one (spread 0.0). (b) mix50 played max -22.0, reached only by cap songs; backing played never above -24.0. (c) 25 held: 16 cap (all mix50 played -22.0), 9 limit (all peak100 played -1.0). Gain extremes as predicted: +8.3 The Girl in the Bubble (cap), +5.6 Can You Feel The Love Tonight (limit), +4.8 Stay Gold (cap); -13.9 The A Team, -13.5 Because Of You, -13.2 Shape of You. (d) mix50 played -25.5 (Hakuna Matata, limit) .. -22.0; peak100 played max -1.0. (e) No -70 floors or silent stems: backing_lufs -35.4 (The Girl in the Bubble) .. -10.1 (The A Team). About 30 loud pop songs store a 100%-vocal peak above 0 dBTP (max +7.0, Suit & Tie), stems summing before gain; all take -6..-14 dB and play well under -1. mix50 - backing ranges -0.2..+5.1; the two negatives (Hiphopopotamus vs. Rhymenoceros -0.1, RENT Over The Moon -0.2) are speech/rap vocals, measurement noise, gain unaffected. `Wicked _ What Is This Feeling` is unheld at peak100 -1.0: backing and limit terms tie at -0.1. Held songs play backing below target by design, down to -27.1 (The Girl in the Bubble). Transposed-song peak not flagged (ruled "plain limit"). **Step 1 criteria (a)-(d) met; nothing odd under (e).** Step 2 (Ken's listen, target to -20 mid-song) and the GATE ruling are Ken's. |
| 2026-11-30 | GATE L step 2: Ken's listen on Windows (isolated profile, Normalize ticked) and the GATE ruling | Ken listened to the six listed songs at default settings and moved the target to -20 mid-song: the change for each song was as predicted (about +4 dB on the unheld songs, about +3 dB on Let It Go, little or none on Can You Feel The Love Tonight and The Girl in the Bubble). **Ken ruled GATE L passed.** Run notes: a first Windows start on the old isolated profile (`C:\\temp\\p8\\appdata`) asked for pre-rename song names and played nothing (stale database; a fresh profile `C:\\temp\\p9\\appdata` fixed it), and a fresh profile starts with Normalize off, so the target box does nothing until it is ticked; neither is a code fault. `uv.lock` left as it is (Ken: yt-dlp moves often; the `mutagen` entry was hand-edited, `uv lock` on Windows was not committed back). `/code-review` of `e5bbe368^..HEAD` is running in another session. |
| 2026-11-30 | `/code-review high e5bbe368^..66ffb706` fixes: `0f068cdf`, `49d011bd`, `3b950825`, `c50507f3` (full suite 5310 passed) | 9 findings; Ken ruled busy = pipeline jobs only, fix 1-8 plus the claim-under-lock change, log finding 7. **DB:** `loudnorm_offset_db` stays, unused (schema back at v2, v3 step deleted): every worktree shares `get_data_directory()`, and older branches never re-add a dropped column. The VM's database was still v2 with the column; Ken's Windows runs used isolated profiles, so no database needs repair. Also removes `DROP COLUMN` (needs SQLite >= 3.35). **Failure paths:** `MutagenError` from `write_tag` caught in the stage and the sweep; `measure` has a 300 s limit (`MEASURE_TIMEOUT_S`, `TimeoutExpired` -> `MeasureError`); `write_tag`'s copy is a `mkstemp` name beside the stem. **Hold:** `ProcessingManager.hold(song)` (context manager, yields bool) reserves a song under `_state_lock`, refusing one active, pending or already held; `_run_job` waits on a `Condition` over that lock until the song is not held, so a job queued during a hold starts after it. The sweep, `files.delete_file`, `files.rename_file` and the batch renamer take it (`routes/files.song_held_for_change`); the edit page's GET keeps the plain `song_busy_message` check. `LoudnessSweep.is_measuring` and `LibraryTools._in_pipeline` deleted; `is_busy` is pipeline-only again (it held `QueueHold` adds forever and hid processing-page failed rows). A regen or retry queued during a rename waits, then runs on the old path and fails, as it would have run before; not new. **Re-run:** `start()` during a sweep sets a flag and the running thread sweeps again, re-checking after it releases the lock. **Playback:** `_find_companions` uses `stem_paths` (`load_vocal` and `ffmpeg_transcode` still hand-build; not in this review's files). **Logged, not fixed:** finding 7 (`refresh_normalization` outside `_playback_lock` against `play_file`'s precomputed gain), `plans/open-issues.md` on `dev`. **Pending for the checkpoint review: `3b950825` is multi-file concurrency (hold, job wait, sweep re-run).** |
| 2026-11-30 | Checkpoint `/code-review high 0f068cdf^..c50507f3` fixes: `c1c7d577`, `e7d20613`, `4f244403` (full suite 5318 passed) | 9 findings, Ken: fix all. **1 DB:** the missing-column check (`_add_missing_columns`, was `_migrate_v2_pipeline_columns`) runs on every start, whatever `user_version` says, so a database the v3 step reached gets `loudnorm_offset_db` back; test opens a v3 database without it. **2-5, 7 Hold:** the job wait is gone (no `Condition`); `enqueue` and `enqueue_regen` refuse a held song under `_state_lock`, so a job and a hold never share a song (cancel-while-waiting leak, regen on a deleted/renamed path, loop stall with stale playing check, shutdown blocked: all gone with the wait). `enqueue` now returns bool; a refused one emits `processing_error` (`HELD_ERROR`) so the row fails and can be retried; `PipelineTracker.retry` and `/processing/song/retry` report it. `_check_download` and `pick_lyrics` ignore the return (their row fails through the event; neither song can be held in practice). One locked helper `_is_taken` (active, pending or held) serves `hold` and `enqueue_regen`; `enqueue` checks only held (it never refused duplicates). Supersedes the previous row's "a job queued during a hold starts after it". **6 Sweep:** `Exception` from `sweep()` is logged inside the re-run loop, so an asked-for re-run still happens. **8 Temp copies:** `write_tag` first removes `.{stem}.*.tagging` siblings older than `STALE_COPY_S` (3600 s, by ctime: `copy2` keeps the old mtime). Not carried by rename/delete; the next write of that stem clears them. **9 Message:** `song_held_for_change` checks only `is_waiting_for_pick` before the hold; a refused hold reads "processing" when `is_busy`, else the new "files are in use" text. **Catalog gap:** that msgid ("This song's files are in use right now. Try again in a moment.") is not in the catalogs yet; it reads in English until the next catalog regen. Self-review covers it: the change removes concurrency rather than adding it. |
