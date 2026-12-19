# Regen versions: Results log

Append-only. Raw tables and provenance, no verdicts. A cold resume reads the last entry.

## 1. 2026-12-18: stack probe over the library (Opus 5.5)

Read-only, scratch Python over `~/pikaraoke-songs/`. Stacked = adjacent lines sharing a
start (pass 1: exact equality on `joint_stats.pass1_line_timings`; output: within 0.05 s
on `output_line_timings`). Worktree `.claude/worktrees/regen_versions` at 7f1042ea.

**The three songs** (path, schema, captured_at, method, lyrics origin, pass-1 stacked,
output stacked, `interpolated_line_ids`):

| song | where | v | captured_at | method | origin | p1 stack | out stack | interp |
|---|---|---|---|---|---|---|---|---|
| Kickapoo `hvvjiE4AdUI` | `regen_backups/20261119T204255Z` | 11 | 11-12 15:25 | joint | genius | none | none | none |
| | `regen_backups/20261126T144615Z` | 12 | 11-20 06:36 | joint | genius | 41-43 | 41-43 | 41-43 |
| | live | 12 | 11-26 16:34 | cue_align | lrclib_auto_srt | no p1 | none | no field |
| Savages `1YiAzyCzZzw` | `20261119T204255Z` | 11 | 11-12 15:11 | joint | genius | 36,37 | 36,37 | 2,32,34,36,37,40,43,54,56,60,66,68,70,72 |
| | `20261126T192829Z` | 12 | 11-20 05:01 | joint | genius | 36,37,56-60,62,63 | same | v11's + 57-59,62,63 |
| | live | 12 | 11-26 19:45 | cue_align | movie_srt | no p1 | none | no field |
| Rent `pXNd2V88d60` | `20261119T204255Z` | 11 | 11-12 15:21 | joint | genius | 14-22,27,28,30,31,68-70 | p1's + 64,65 | 9,12,14-22,27,28,30,31,66,68-70 |
| | `20261208T175738Z` | 12 | 11-20 05:54 | joint | genius | same as v11 | same | same |
| | live | 12 | 11-20 05:54 | joint | genius | same as v11 | same | same |

The 11-16 Linux v12 Rent bundle (56-62 stacked, the one in the 11-23 listen) is in no
backup; `regen_backups/20261116T160237Z/` is gone.

**Live bundles by method:** cue_align 228, ctc 25, joint 10 (263). `cue_align` and `ctc`
bundles carry neither `pass1_line_timings` nor `interpolated_line_ids`.

**Live bundles with output-stacked lines:** 15 (cue_align 11, joint 4). Top: Defying
Gravity (Rachel Tucker & Aaron Tveit) 36 joint; Rent Over The Moon 18 joint; Can't Stop
the Feeling 4 cue_align; Camp Rock 3 Play My Music 4 cue_align; Rent Take Me Or Leave Me
3 joint; Soda Pop 3 joint; nine more cue_align with 2. Three read: Jack Sparrow L20 "Rollin'
up!" 43.13 / L21 "Blow through the doors..." 43.10; This I Promise You L25 "Close your
eyes" 141.755 / L26 "Each loving day" 141.785; Can't Stop the Feeling L0 "Ah" 0.86 / L1
"yeah," 0.85 and L71 "Oh" 173.981 / L72 "Yeah" 173.971.

**Across History** (live + every `regen_backups/*/alignment_debug/` bundle, distinct by
captured_at, method, stacked set and line count; consecutive pairs by captured_at): 273
songs, 628 pairs, 17 where the newer version stacks output lines the older did not at the
same line count:

| song | older | newer | new stacked lines |
|---|---|---|---|
| Jay Chou - 龍捲風 | 10-20 cue_align | 10-29 cue_align | 46,47 |
| Jay Chou - 晴天 | 10-20 joint | 10-29 joint | 22-24 |
| Wicked (2024) - Dancing Through Life | 11-12 joint | 11-20 joint | 1,2,18 |
| Wicked (2003) - Defying Gravity | 07-06 joint | 07-16 joint | 45,46 |
| ZAYN & Zhavia Ward - A Whole New World | 10-29 cue_align | 11-05 cue_align | 45,46 |
| NSYNC - Paradise | 07-06 joint | 07-16 joint | 63,64 |
| The Next Ten Minutes | 07-06 joint | 07-16 joint | 63 |
| Frozen 2 - Some Things Never Change | 11-12 joint | 11-20 joint | 45,46 |
| Pocahontas - Savages | 11-12 joint | 11-20 joint | 56-60,62,63 |
| Can't Stop the Feeling | 11-20 cue_align | 12-17 cue_align | 91,92 |
| Tenacious D - Kickapoo | 11-12 joint | 11-20 joint | 41-43 |
| Backstreet Boys - Get Down | 11-06 cue_align | 11-19 cue_align | 71,72 |
| Wicked (2003) - What Is This Feeling | 11-12 joint | 11-20 joint | 16,17 |
| S Club 7 - Natural | 11-12 joint | 11-20 joint | 39,40,46,47 |
| KPop Demon Hunters - Soda Pop | 10-29 joint | 11-20 joint | 44 |
| A-Lin - 幸福在歌唱 | 11-08 joint | 11-19 joint | 27,28 |
| Bruno Mars - Locked Out Of Heaven | 11-10 joint | 11-19 joint | 55 |

**Other facts read:** lyric choice lives only in files (`lyrics/`, bundle `lyrics`, the
LRCLIB skip marker `.lrc`); the DB `songs` table holds `language` and nothing else about
lyrics. `SCHEMA_VERSION` = 12 (`alignment_capture.py`). Backups: 145 folders, 115 MB.
Kickapoo's 11-12 backup holds `.json`, `.ass`, `.lrc`, `.srt`, `.srt.generated`; live has
those plus `lyrics/...lrclib-auto.srt`.

## 2. 2026-12-19: Phase 1, version stats in History (Sonnet 5.5)

Commit 951a645e. `library_status.alignment_fields(bundle)` is the one bundle reader for
method, line_count, lines_timed, unsure_lines and the cue-align fields; `song_status` and
`song_history` both call it, and `_guessed(...)` holds the formula `SongStatus.guessed` uses.
`HistoryEntry` lost `lines_timed` and gained `method`, `guessed`, `words`. History rows show
`_timed_text` (the tile's percent and note) plus `_timed_change` against the next older
version. Tests: 710 pass in `test_library_status.py` + `test_library_routes.py`; joint,
cue-align and ctc bundles give the same method/line_count/guessed/words in `song_history` as
in `song_status`.

**Guessed:** the change line shows only guessed lines and words, "+9 guessed, −2 words", and
nothing when both are equal or either version has no line count. A ctc song's noun is
"unsure", as on the tile. Words are compared as the sum of missing and guessed words across
schema versions, though the two measures differ (older bundles can only count missing words).
The new strings are not yet in `messages.pot` or the translations (no extraction run).

## 3. 2026-12-19: Phase 2, restore with pin (Sonnet 5.5)

Commits 0d811397 (library: pin, restore, scan, edit-words keep) and 2fab6508 (route, History
button). Full suite 6448 pass.

New: `pikaraoke/lib/version_pin.py` (`Pin`, `read_pin`, `write_pin`, `clear_pin`; the pin is
`alignment_debug/<stem>.restored`, JSON `{captured_at, backup}`; it has no dependencies, so
`alignment_capture` can import it). `pikaraoke/lib/library_restore.py` (`restore_version`,
`RestoreError`). `library_regen.song_text_files(folder, stem, base)` (public wrapper over
`_text_files` + `_owned_in`), `scan_folder` default skips a pinned song, `RegenJob.keeps_pin`.
`alignment_capture.write_bundle` clears the pin after writing. `POST /song_info/restore`
`{song, backup}` under `song_held_for_change`: 403 guest, 400 bad song/backup, 409 held.

Restore order: validate `backup` (a direct child of `regen_backups/` holding this song's
bundle) -> `backup_text_folders(folder, [stem])` -> delete the song's owned files in the four
folders -> copy the backup's owned files -> write the pin. A failed delete/copy puts the song
back from the step-1 backup (a failure while putting back is logged, files stay in that
backup) and raises `RestoreError`.

**Guessed:**
- The pin ends in `write_bundle`, so every run that writes a bundle ends it (CLI included),
  and a failed or cancelled run leaves it. Edit words re-writes the pin after a successful
  run (`RegenJob.keeps_pin`, `processing_manager._process_regen`), per the spec's assumption.
- The web bulk run's default ("stale" = `songs_in_list("behind")`) does not look at the pin
  yet; only `scan_folder` (the CLI) does. Phase 3 changes `behind`. Until then a restored v11
  song is still offered by the web default run.
- Refusal text is rename's ("...can't be renamed or deleted") because the hold's messages are
  shared; a restore of a playing song says that.
- Two restores in the same UTC second share a backup folder and the second overwrites the
  first's files (`backup_text_folders` names folders to the second). Not guarded; the
  production profile has one admin.
- The restore keeps the DB `language`, and the backup's own `.restored` marker is copied back
  then overwritten by the new pin.
- Confirm text is a native `window.confirm`; the Restore button is disabled under the same
  condition as Rename (busy or a rename refusal). New strings are not in `messages.pot`.
- A restore needs a bundle in the backup folder; a version listed without one cannot exist
  (History lists by bundle), so no extra case.


## 4. 2026-12-19: Phase 2 review fixes (Sonnet 5.5)

From the Phase 2 `/code-review high` (e2269206..2fab6508).

- **Critical, fixed:** the restore route did not drop the song from the open web run, so
  `queue_run` could regenerate a just-pinned song. `LibraryTools.song_restored(song)` (a public
  wrapper over `_leave_run`, as `song_renamed` is for rename) is called by the route after a
  successful restore only.
- **Easy, fixed:** `restore_version` refuses backup `""`, `"."` and `".."` (`".."` named the
  library folder itself, which holds the current bundle). The refusal test is parametrized with
  `"."` and `".."`.
- **Folded in:** `_process_regen` reports the run before it writes the pin back, in a `try/finally`,
  so a pin that can't be written does not skip the report and a failed report does not lose the
  pin. `song_change_refusal`, `busy_text` and `song_held_for_change` take `restoring`; a refused
  restore says "a version can't be restored" (playing, in the queue, processing). `song_files`
  and `backup_files` call `song_text_files`.
- **Logged in `plans/open-issues/library.md`:** backup ownership judged by the current library
  (a since-deleted sibling's files); the pin cleared when a run writes its bundle and then
  fails.

Tests: 1668 pass across the touched files with `-x`. New: `song_restored` drops the song from
the run and `queue_run` skips it; the route calls it on success only; a playing song's refusal
says "restored"; a failed report keeps the pin; an unwritable pin does not skip the report.

**Guessed:**
- The second open-issues entry is worded from the code, not the review's text: the run clears
  the pin when it writes its bundle, and an Edit-words run that fails afterwards does not
  re-write it. If the review meant a different failure, correct the entry.
- `backup_files` now rebuilds the ownership test per backup folder (one directory scan each)
  instead of once; rename is the only caller.
- The Song file row's refusal text (shown by the page beside Rename) is still rename's;
  Restore's button shares the disabled condition, not the message. New strings are not in
  `messages.pot`.

## 5. 2026-12-19: Phase 3, Restored state and the bulk summary (Sonnet 5.5)

Commit 1a97a0b3. Full suite 6477 pass.

`SongStatus.restored` (the pin's `captured_at`) and `older_code` (schema behind, pinned or not);
`category` is `"restored"` for any pinned song, ahead of `behind`, so the `behind` list and count
drop it. `SONG_LISTS["restored"]`; the Processing library tab has a Restored row (subline
"Restored version of <date>"). Song Info shows a Restored tag with the version's date above the
tiles; the Lyrics tile still says behind/up to date from `older_code`. `_Run.restored` counts the
pinned songs on older code that a stale run left out, saved with the run; the run page shows
"N songs are left out: you restored a version of each". The finished Processing row shows
"More guessed lines than before: X → Y" (`row["worse"]`) beside "Looks poor", from
`library_status.guessed_before_and_after`.

**Guessed:**
- The worse mark is on every finished row with an older backed-up version, not only a bulk run's
  (a single Regenerate, Repair or Edit words gets it too); the tracker reads it at completion, with
  no run bookkeeping to carry a backup name.
- "The bundle it replaced" is the version in the newest `regen_backups/` folder holding one, not
  the next older by date: after a restore the replaced version is older than ones the run skipped.
  Same folder the spec names for a bulk run, since every regen backs up before it writes.
- The restored count is only for a stale run, and counts pinned songs on older code (the ones the
  run would have taken). Reprocess all and Reset include pinned songs and clear their pin, as
  forced runs; the spec's "default bulk run" is read as the stale one. The CLI default already
  skips pins (Phase 2).
- The count is taken when the run opens, not re-read, so a song restored afterwards is left out of
  the run by `song_restored` but not added to the count.
- The worse mark is on the Processing page row only, not the run page (a run page is the preview
  before anything runs). New strings are not in `messages.pot`.

## 6. 2026-12-19: Gate A step 5 and Phase 4, cuts (Sonnet 5.5)

**Gate A step 5 (Ken):** restored Kickapoo's 26 Nov version from History and A/B'd 0:36 and 2:59.
Result: passed.

Commit 707af5ff. Full suite 6468 pass (was 6477; the cut tests are gone, three stale-run tests added).

Removed: the History change line (`_timed_change`, `timed_change`, its template span and test) and the
worse mark (`guessed_before_and_after`, `PipelineItem.worse`, the row's `worse` key, the Processing
string and its tests). `open_run` now computes the restored count first; with no songs behind and
restored songs left out it refuses with "No songs are behind; N restored song(s) is/are left out."
Tests: singular and plural refusal, the plain "no songs" refusal, and the left-out count (2) on a run
that opens with a third, unpinned behind song. The existing 1-count test already covered a run with a
second behind song.

**Guessed:**
- The refusal text is plain English in `RegenError`, like its neighbours, not gettext.
- History keeps `HistoryEntry.words` and `guessed`: the plain per-version stats still use them.
