# Regen versions: History stats, restore, pin

Model: Claude Sonnet 5.5 builds; Opus 5.5 specs, reads the gate, reviews. Size: Large
(file operations on a song's outputs under the processing hold, and the bulk run's pick
rule). Questioned 2026-12-18; rulings below. Results log: `plans/regen-versions-log.md`.

## Goal

A regen can make a song worse, and only Ken can judge which version is better (the
Rent / Jack Sparrow box listen, 2026-11-23, in `archive/whisper_input_fresh_vs_regen`). So:
show each past version's alignment stats in History, mark a bulk run's songs that came
out worse, and let Ken put an older version back and keep it.

## Rulings (Ken, 2026-12-18)

1. **No new stack/interp stat.** History shows the stats Song Info already computes:
   lines guessed (with Song Info's per-method meaning: guessed, spaced from caption,
   unsure) and words guessed or missing. Why: the stack check covers only the 10
   joint-method songs (log entry 1).
2. **Restore is in scope** (reopens web plan D9). A Restore action on a History row that
   is not Current.
3. **Restore is exact.** The song's files in `subtitles/`, `karaoke/`, `lyrics/` and
   `alignment_debug/` end up exactly as in that version's backup. Files the song has now
   that the version lacked are removed (e.g. Kickapoo's `.lrclib-auto.srt`). The current
   version is backed up first, so nothing is lost and restoring back is a second restore.
4. **Pin until regen.** A restored song is pinned: the default bulk run skips it. A
   selected or forced regen (bulk selection, Song Info Regenerate, Repair) still runs and
   clears the pin.
5. **Own "Restored" state.** Song Info shows a Restored tag with the version's date. The
   library overview counts restored songs on their own, not as behind. The bulk run says
   how many it skipped as restored.
6. **Worse mark: History + bulk summary, nothing persistent.** Each History row shows the
   change from the next older version. A bulk run's results mark each song that came out
   with more guessed lines than the version it replaced. Nothing to store or clear.
7. **Backups kept forever.** No pruning.
8. **Preview out.** Restore, listen, restore back. Logged in open issues at landing.
9. **Gate song: Kickapoo** (see Gate A).

## Rulings after Gate A (Ken, 2026-12-19)

Gate A steps 1-3 passed; step 3 showed the stats ranked Kickapoo's 11-12 version best
(98%, 1 guessed) while by ear it has the worst misses (0:36, 2:59 about 3-4 s early):
lines timed confidently but wrong, which guessed-line stats can't see.

10. **The need is undoing a bad regen, and it is rare.** Restore + pin stay as a safety
    net; comparing versions by stats is not a goal.
11. **Keep stats, drop verdicts.** History rows keep the plain per-version stats (same
    numbers as Song Info's tile). Remove the "+N guessed" change line (Phase 1) and the
    "More guessed lines than before" worse mark on finished rows (Phase 3), with their
    helpers, strings and tests. This supersedes rulings 6 and the change-line part of
    Phase 1.
12. **Empty stale run says why.** When no songs are behind but pinned songs on older code
    are left out, still refuse, with "No songs are behind; N restored songs are left out."
    (singular for 1). A unit test covers the left-out count on a run that opens (a second,
    unpinned behind song).
13. **Step 5 by Ken, with an A/B.** Ken restores the 26 Nov version from History and
    listens at 0:36 and 2:59. No re-gate for the cuts: Self-Review covers them.

## Assumptions (Ken can overrule)

- Restore is refused exactly when rename is, and runs under the same hold:
  `song_held_for_change` (`routes/files.py`): playing, queued, processing, waiting for a
  lyric pick, or files in use.
- The browser confirms before restoring ("The current version is backed up first").
- Edit words on a restored song keeps the pin: it is still the version Ken chose.
- The DB `language` column is left alone; a restored Chinese version keeps whatever
  language the DB says for the next regen.
- A version with no bundle in its backup is not listed (as today) and so not restorable.
- The worse mark compares lines only, not words, as ruled.

## What exists (read before building)

- `backup_text_folders(folder, stems)` (`library_regen.py`): copies the song's owned
  entries of `BACKUP_DIRS` into `regen_backups/<UTC>/`. `_owned_in` decides ownership
  (longest stem match). A bulk run copies whole folders, so every backup holds a complete
  set for each song it covers.
- `song_history` (`library_status.py`): one `HistoryEntry` per distinct `captured_at`,
  under the newest backup folder holding it. Restore reads from that folder.
- History panel: `templates/song_info.html` `#tab-history`; rows built near
  `routes/song_info.py:543`. Its "Timed" today is `lines_with_words` of `line_count`,
  which disagrees with Song Info's Timed tile on cue-align and Chinese songs.
- `SongStatus.guessed` and `_timed_tile`: the Song Info numbers. `guessed` needs only
  bundle fields (`output_summary`, `_cue_fields`, `ctc` unsure lines).
- `scan_folder`: default picks a song when its bundle is missing or behind
  `SCHEMA_VERSION` (12).
- Bulk run rows carry `guessed` (`library_tools.py:1852`); `library_run.html` shows
  "Looks poor".
- Playback reads `karaoke/<stem>.ass` as it is on disk, so a restored `.ass` plays as it
  did.
- The LRCLIB skip marker is a header-only `.lrc` in `lyrics/`, so it rides with a version.

## Phases

### Phase 1: version stats in History

- Factor the bundle-only part of `song_status` that `guessed`, `words_guessed` and
  `words_missing` need into one function both Song Info and History call (one source of
  truth). `HistoryEntry` carries the result.
- History rows show Timed as the Song Info tile does (percent, "N guessed" / "N unsure",
  words), replacing today's `lines_timed of n`. Each row but the oldest shows the change
  against the next older version (guessed lines and words, e.g. "+3 guessed").
- Tests: stats from a joint, a cue-align and a ctc bundle equal what `song_status` gives
  for the same bundle live; the change line across two versions.

### Phase 2: restore with pin

- `restore_version(folder, stem, backup)` in the library code (new module if
  `library_regen.py` is the wrong home; it is past 1000 lines):
  1. back up the current version (`backup_text_folders(folder, [stem])`);
  2. remove the song's owned entries from the four folders;
  3. copy the song's owned entries from the backup folder back;
  4. write the pin.
  If a step fails, put back the backup made in step 1 and report the failure; log it.
- Pin: a marker file `alignment_debug/<stem>.restored` holding the restored version's
  `captured_at` and backup folder name. Being `<stem>.`-prefixed it is owned: rename
  moves it and backups carry it. `read_bundle` and History ignore it.
- `scan_folder`'s default skips a pinned song. A selected or forced regen runs; the pin
  is removed when that regen writes its new bundle (a failed regen leaves it).
- Route: POST from Song Info under `song_held_for_change`; JSON success or refusal.
  History rows other than Current get a Restore button with a confirm; on success the
  page reloads.
- Tests: exact restore (extra file removed, missing file returned, other songs' files
  untouched, including a `Song` / `Song.live` pair); the current version lands in a new
  backup; rollback when a copy fails; refusal when held; scan_folder skips pinned and a
  forced or selected regen clears the pin; rename carries the pin.
- Review: `/code-review high` over this phase's commits (see Review lines).

### Phase 3: Restored state and the bulk summary

- `SongStatus` gets the pin (date of the restored version). `category` is `"restored"`
  when pinned, ahead of `behind`; `SONG_LISTS` gets `restored` and `behind` drops
  pinned songs. Overview shows the restored count.
- Song Info: a Restored tag with the version's date near the status tiles.
- Bulk run: the skipped-as-restored count in its summary.
- Worse mark: when a bulk run finishes a song, compare its new `guessed` with that of the
  bundle it replaced (from the run's backup folder); the row shows "More guessed lines
  than before: X → Y". Shown beside "Looks poor" when both apply.
- Tests: categories and counts; the worse mark from a run with a backup; no mark when
  equal or fewer, or when there was no older bundle.

## Gate A (Ken, after Phase 3, app run from the worktree)

On Kickapoo (`Tenacious D - Kickapoo---hvvjiE4AdUI`):

1. History shows each version's stats and changes; the 11-20 joint version shows more
   guessed lines than the 11-12 one (its 41-43 stack).
2. Restore the 11-12 Genius version (v11, joint). Song Info shows Restored with that date;
   the LRCLIB auto-SRT is gone from `lyrics/`.
3. It plays as that version did.
4. A default bulk run (dry run is enough) skips it, counted as restored.
5. Restore the version that was current before step 2; Song Info matches today's
   (LRCLIB cue-align), and the Restored tag stays (it is a restore too) until a regen.

## Phase 4: cuts after Gate A (rulings 11, 12)

- One commit: remove the History change line and the worse mark; the empty-stale-run
  message and its test. Delete what they superseded (no dead helpers). Self-Review.
- Then land per `feature-process` and retire the branch.

## Review lines

Production profile (write into every prompt): one admin (Ken); songs on a local disk on
the Linux box, in one library folder that is not a drive root.

- Phase 2: `/code-review high <phase-2 range>` naming the restore module, the route,
  `scan_folder`, the spec's Phase 2, and the log's Guessed lines. Finder angles:
  correctness (exactness, ownership, rollback), simplicity (reuse of backup/ownership
  helpers, one pin reader), robustness (hold, partial failure, metachar stems).
- Phases 1 and 3: Self-Review, unless a commit grows past simple display and counting.

## Landing

Per `feature-process`. On `dev`: drop "Restoring from a backup" from "Out of scope by
design (web plan D9)" in `plans/open-issues.md`; add a Preview entry to the relevant area
file.

## Commits

- 951a645e Phase 1: version stats in History
- 0d811397 Phase 2: restore_version, the pin, scan_folder skip, edit-words keep
- 2fab6508 Phase 2: Restore route and History button
- 1a97a0b3 Phase 3: Restored state, restored count in the stale run, worse mark
