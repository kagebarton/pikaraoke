# Regen versions: flag, compare, restore

Model: none yet. Status: **sketch, 2026-12-16 (Opus 5.5). Ken has not been questioned;
nothing below is ruled.** Size: Large (regen pipeline, bulk run).

## Why

From `archive/whisper_input_fresh_vs_regen` (read with `git show
archive/whisper_input_fresh_vs_regen:plans/whisper-input-fresh-vs-regen.md`):

- A regen can newly stack lines (several lines on one instant) or newly interpolate them,
  and which songs it breaks cannot be known before it runs: the Linux and Windows boxes
  stack different songs from the same stem bytes.
- Idea 6 there was a regen guard that keeps the old bundle when a regen newly stacks or
  interpolates. Ken's box listen (2026-11-23) showed that only he can judge: on Rent the
  old bundle was better, on Jack Sparrow the new one, though by the numbers it was worse.
- So a regen should flag the song, and Ken should be able to compare versions and put
  back the one he prefers.

## What exists

- Every regen backs up the song's text outputs first: `backup_text_folders`
  (`library_regen.py`) copies `subtitles/`, `karaoke/`, `lyrics/` and `alignment_debug/`
  into `regen_backups/<UTC>/` (per song for a single regen, the whole library for a
  bulk run). Stems are not backed up and are not needed to restore captions.
- Song Info's History tab lists each distinct past version from those backups
  (`song_history` in `library_status.py`), with origin, picks, line counts. Renames
  carry the History versions along.
- Bundles carry `interpolated_line_ids` and pass-1 line starts (`joint_match.py`), which
  is enough to count stacked and interpolated lines per version.
- "Restoring from a backup" is listed as out of scope by design (web plan D9,
  `plans/open-issues.md`).
- The bulk run picks a song when its bundle is missing or `schema_version <
  SCHEMA_VERSION` (`scan_folder`). A restored older bundle would be picked up and
  overwritten by the next default bulk run.

## Sketch of phases

1. **Stack/interp check.** One function that reads a bundle and reports stacked lines
   (pass-1 starts shared with a neighbour, as the whisper plan's step 7 counted them) and
   interpolated lines; a second that compares two bundles and reports what is new.
   Replay it over the library's current bundles and backups as a probe, before any UI.
2. **Flag on regen.** After a regen writes a new bundle, compare it with the one it
   replaced. If lines newly stack or interpolate, keep the new version live and flag the
   song (where the flag shows: Song Info, the library list, the bulk run's summary).
3. **History shows the signals.** Each History row gets its stacked/interpolated counts,
   and what is new against the next older version.
4. **Restore.** A Restore action on a History row: back up the current version, then copy
   that version's files back. The restored version is pinned so a default bulk run skips
   it; a selected or forced regen still regenerates it, and clears the pin.
5. **(Maybe) Preview.** Play the song on the TV with an older version's captions without
   restoring it. Until then: restore, listen, restore back.

Gate (guess): Ken restores a known-better older version on one song (Rent or Jack
Sparrow), it plays as he remembers, and a default bulk run leaves it alone.

## Questions for the grilling

- Reopen D9: is restore in scope now?
- Pinning: where the pin lives (bundle field, a marker file like the LRCLIB skip marker,
  a DB column), what clears it, and how the library list shows a pinned song behind the
  current schema.
- Flag: where it shows, and what clears it (a listen, a restore, a dismiss).
- Is "newly stacked or interpolated" the right trigger? Jack Sparrow: two new interpolated
  ad-libs, yet the better version. Maybe flag on new stacks only, or show both and flag
  neither.
- Does a restored version restore its lyric choice too (`lyrics/`, the DB's picks row),
  or only the timing? A version made from different lyrics changes what Song Info and
  Repair show.
- Preview: in scope, later, or out.
- Backups: keep forever or prune (now 127 folders, 112 MB)? A pinned version's backup
  must not be pruned.
- First fact to check: do `hvvjiE4AdUI`, `1YiAzyCzZzw`, `pXNd2V88d60` still stack? The
  whisper plan's `regen_backups/20261116T160237Z/` no longer exists; backups from
  2026-11-19 and later hold them.
- Smaller alternative to weigh: idea 5 (spread interpolated lines across their gap) plus
  restore only, no flag.

## Commits

None yet.
