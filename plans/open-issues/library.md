# Open issues: Library tools, files, renames and downloads

Part of `plans/open-issues.md`; the rules for entries are there.

## Library tools: small, unruled

- **A service outage reads as "no results."** `/lyrics_search` returns `[]` on
  any Genius failure or a missing token ("No Genius results."). `routes/search.py` is shared
  with the search page. Record: web plan, 6.1e and the Phase 6 row. Since
  `genius_search_accuracy` it also costs time: a failed call reads as "found
  nothing", so the title search asks its next query, and a Genius that times
  out holds a lookup for up to three 15 s calls on the search page (two on the
  pick pass, Repair and the prompt), each holding `GeniusClient`'s lock. Fix
  shape: `search` tells a failure from an empty answer and the ladder stops on
  a failure. Record: `/code-review` of `eb8d4be0..3743f4f2`, finding 2,
  logged in `plans/genius-search-spec.md` on tag `archive/genius_search_accuracy`,
  Results row 14.
  Triage 2026-12-15: Small, wave 1 (a Genius outage stalls search for up to 45 s).
- **An empty LRCLIB title makes Search do nothing**; a hint would be new
  wording. Record: web plan, 6.1e.
  Triage 2026-12-15: Small, wave 1 (low).
- **An open bulk run keeps a renamed or deleted song under its old path**;
  queuing the run then fails that song's job. Pre-existing. Record:
  `plans/song-files-rename-delete.md` on tag `archive/song_files`, Not covered.
  Triage 2026-12-15: Small, wave 2, with "A run doesn't see a Repair" under the races heading: both are a bulk run's stale state at queue time.
- **A rename only a library scan sees drops the song from the needs-a-pick
  list.** The list (`~/.pikaraoke/library_tools/state.json`) is keyed by path;
  app renames and deletes update it (`song_renamed`, `song_deleted`), but a
  rename done outside the app is caught only by the scan, which moves the DB
  row while the list drops the entry on its next load. As a `songs` column it
  would follow every rename; not moved because the file also holds the bulk
  run state. Not ruled. Record: `plans/auto-crop-black-bars.md` on
  `archive/auto_crop_bars`, 2026-12-13 conversation.
  Triage 2026-12-15: parked (Medium: the list moves into the DB); fold in if renames outside the app become common.
- **The background library scans use one core.** `BarSweep` (landed, tag `archive/auto_crop_bars`)
  scans one song at a time and runs its 15 ffmpeg windows one after another with
  `-threads 1`, so the first whole-library pass took about 15 minutes on a 16-core box.
  The windows do not depend on each other: a pool of 4 to 6 workers inside `detect()`
  would cut that to a few minutes with identical results (needs a test that the windows
  still come back in order). `LoudnessSweep` is the same shape (one song at a time, one
  ffmpeg per song) and likely gains the same; not measured. `PopularityFiller` is
  network-bound, so more threads would risk YouTube rate limits, not help. The one core
  was chosen so a sweep does not slow a song playing; keep the worker count small. Not
  ruled. Record: `archive/auto_crop_bars` conversation, 2026-12-13.
  Triage 2026-12-15: parked (the first whole-library pass is done; new downloads are scanned one at a time).
- **A link pasted into the direct box in another form** (`youtu.be/...`,
  `&t=...`) is not matched as already downloading by the playlist check or add,
  which compare the exact `watch?v=` string. Record: web plan, 8.1f and the
  `8b0f9ac` row.
  Triage 2026-12-15: Small, wave 1; build beside `search.md`'s "A video asked for again" (same already-downloading check).
- **Retry on a failed needs-a-pick song runs without its pick** (the lyrics
  stage deletes the choice file when it reads it). Retry is the admin's choice;
  the pick page offers the pick beside it. Record: web plan, 8.1f.
  Triage 2026-12-15: Small, wave 1.
- **A failed regen restores the old `.lrc` even after a successful run** when
  the error comes after it (the `ready` state write or an event handler). Record: web plan, Phase 3.1 row.
  Triage 2026-12-15: Small, wave 1, first: it throws away a successful result.
- **Custom-sheet review leftovers**: `_custom_repair_plan`
  normalizes the sheet text twice. Record: `plans/custom-lyrics-sheet.md`, Code review rows 7-8.
  A custom pick on the pick page parses it a third time: `pick_lyrics` runs
  `custom_sheet_lines` for its Chinese test before `repair` re-checks the sheet, so the refusal
  rules sit on two paths. Fix shape: one check whose lines `pick_lyrics` hands on. Record:
  `/code-review` of `68f277b4`, finding 5, in `plans/bilibili-download.md` on tag `archive/bilibili_download`.
  Triage 2026-12-15: Small, wave 2 (cleanup, third parse).
- **`add_songs --folder` defaults to `~\pikaraoke-songs`** (`get_default_dl_dir`)
  instead of `config.ini`'s `download_path`; `regen_alignment_bundles.py` on
  `dev` has the same default. The status report has no title column. Record:
  `library-tools.md`.
  Triage 2026-12-15: Small, wave 2.
- **Simplicity leftovers:** `prepare_regen_job` accepts plan kinds no caller builds;
  `_Entry.genius_id` checks `isinstance(..., int)` and lets `true` through. Record: web plan,
  3.1i and 8.1f.
  Triage 2026-12-15: Small, wave 2 (cleanup).
- **A movie song can be labelled two ways at once.** Song Info's Lyrics tile
  names the source from the bundle's origin; the Repair page's "current" tag and
  the run lists ("Now: movie subtitles") go by the sheet on disk. After a movie
  Repair writes its `.custom.srt` and the run fails or is still queued, Song Info
  still says Genius or No lyrics while the others say movie subtitles, and the
  admin can't tell which the next Regenerate uses. Not ruled (Ken's call).
  Record: same review, finding 10.
  Triage 2026-12-15: Ken's decision (which label wins); then Small.

## Library tools: rare races and timing windows (recorded, not fixed)

Triage 2026-12-15 dropped the rest of this section: each needed two requests in the same
instant, outside the production profile, or was a harmless label. Record: web plan, the
section named.

- A run doesn't see a Repair made while it is open; its older pick wins at
  queue time (7.1f).
  Triage 2026-12-15: Small, wave 2, with "An open bulk run keeps a renamed or deleted song".
- A song renamed while a library sync walks the disk can lose its DB row:
  `SongManager.rename` moves the files before `update_path`, so the walk sees
  the old path gone and the new one new. With a YouTube ID the ID pass pairs
  them as a move; without one, the old row (pipeline state, loudness) is
  deleted and the new path inserted with defaults. A real fix needs rename and
  sync to share a lock. Record: `plans/batch-rename.md` on `archive/batch_rename`,
  review row 3r3, finding 3.
  Triage 2026-12-15: Large, later (rename and sync share a lock: concurrency). One admin can
  cause it alone (a rename during the startup sync), and it loses the row's pipeline state.

## Batch rename: review findings (on `dev`; plan on `archive/batch_rename`)

- **Processing opened during a sync shows Sync and Force sync ready.** The
  page learns of a sync only from `sync_started`, and never asks on load
  whether one is running, so right after the app starts (the warm sync) the
  buttons are enabled with no "Syncing..." line. Sync then answers
  `already_syncing`; Force sync shows its question, then "already running".
  Nothing is removed twice. Pre-existing: Info behaved the same before the
  sync moved. Fix shape: pass whether a sync is running with the page or the
  overview, and lock the buttons on load. Not ruled. Record: review of
  `f04a4cf1^..3f082011`, 2026-12-04 (`plans/batch-rename.md` log row 13r).
  Triage 2026-12-15: Small, wave 2.

## Display tidy (on `dev`)

- **A bracket with one junk word goes whole.** `(Official Live Video)`,
  `(Acoustic Video)` and `(Instrumental Version)` drop entirely, losing the
  live, acoustic or instrumental marker, so different versions tidy to the same
  name. The tidy did the same before `d80402b`. Not ruled. Record: review of
  `e755108..d80402b`, 2026-11-08 (this entry is the record).
  Triage 2026-12-15: Small, wave 2.
- **CJK-style junk isn't recognised.** Full-width `（Official Video）`, `【MV】`
  brackets and a bare trailing `Official MV` stay in the tidied name. Before
  `d80402b` those titles came out mangled instead (`- LemonOfficial Video`). No
  song in the library starts with CJK today, so the A–Z bar is unaffected. Not
  ruled. Record: same review.
  Triage 2026-12-15: Small, wave 1: Bilibili downloads now bring such titles.
- **Joined emoji leave invisible joiners.** U+200D survives the emoji strip, so
  `Song (Official MV) 👨‍👩‍👧` keeps two invisible characters and, behind them,
  its junk bracket. Older than `d80402b`. Not ruled. Record: same review.
  Triage 2026-12-15: Small, wave 2.

## Movie splits (on `dev`)

Found in the `scripts/split_songs.py` code review, 2026-11-08 (`c6be664` on `dev`; the
fixes Ken took landed as `5cbc495`..`c350c40`). Ken left these for now. No plan file: the
script's rules and workflow are in `scripts/movie_split.md`, and this entry is the record.

- **A camera cut in the gap between two back-to-back captions counts as nobody talking.** A
  moment with no spoken caption up is clean however loud the voice track is, and subtitlers
  leave a gap of a frame or two between captions, often right at a camera cut. Requiring a
  quiet voice within 0.15 s of any spoken caption closes it, but on FOTC that moves Carol
  Brown's start 32 s earlier and pulls about 15 dialogue lines in. Its start sits in a 0.1 s
  gap between two lines, at the hand-set music start, so the loud voice track there may be
  the music. A rule question for Ken: does a gap between back-to-back lines count as a
  pause? Not ruled.
  Triage 2026-12-15: Ken's decision (does a gap between back-to-back lines count as a pause?).
- **`srt` re-derives the edges** instead of reusing the spans the mp4 was cut with. After a
  config or constant change, or a re-run separation, the rewritten SRT can be timed to other
  spans than the video, with no warning. Until then: run `srt` before deleting `split_cache/`
  and without touching the edge fields.
  Triage 2026-12-15: parked (the workaround above holds).
- **Music-tag words match inside other words.** "beat", "playing" and "music" match anywhere,
  so "[ heartbeat ]", "[ kids playing ]" or "[ music box clicks ]" before a song can be read
  as its music start and pull in a silent stretch. The plan line's long lead shows it.
  Triage 2026-12-15: Small, wave 2.
- **The 1080p originals of the 720p re-encode are still on D:.** The 30 movie clips were
  re-encoded to 720p on 2026-11-09 and swapped into the library; the 1080p originals (30 mp4
  + 14 stems) sit in `D:\Shared\pikaraoke-1080p-originals\` and the encode tools in
  `D:\Shared\pikaraoke-720p-staging\`. Delete both when Ken says. Only the originals
  allow a redo of How It's Done's skipped 1.3 s start move (it needs a reprocess).
  Triage 2026-12-15: Ken's decision (delete them or not); Ken's chore on Windows.

## Bilibili downloads (on `dev`)

Landed on `dev` 2026-12-14 (`eb34c149`..`1a3c3d51`, with the Phase 4 pick-page work); retired as
`archive/bilibili_download`. Record: `plans/bilibili-download.md` on that tag, S11, S12 and
ruling 3.

- **A song renamed outside the app loses its row and language.** The library scanner pairs a
  renamed file with its row by YouTube ID only, so a Bilibili (BV) song renamed by hand, not
  through the app's rename, is not matched. Not ruled.
  Triage 2026-12-15: Small, wave 1: pair by the BV ID too.
- **Bilibili songs have no thumbnail or view count**, so random "well-known" picks never choose
  them. Song Repair and the needs-a-pick page say "no YouTube ID" for them, which is true and is
  why only Genius or custom lyrics are offered. Not ruled.
  Triage 2026-12-15: parked (feature).
- **Quality varies per upload, logged out.** One example served 432p and 132 kbps audio, another
  1080p and 192 kbps, to the same logged-out yt-dlp. Login cookies are undecided (ruling 7).
  Triage 2026-12-15: Ken's decision (login cookies, ruling 7).

## Downloads: extra YouTube calls

- **The auto-caption fetch is still a second yt-dlp process per YouTube download.** It no
  longer asks YouTube for the video page again: the download saves its info JSON and the
  fetch reads it (`--load-info-json`; the file is deleted after). Folding the two into one
  call is still not clean: the download's `--convert-subs srt` would flatten the json3
  per-word timing, and its `en.*` would also match the `en-<src>` translations YouTube
  answers with 429. A failed non-cancelled download leaves its `.info.json` in the library
  folder, as it leaves its `.part`. Leave. Not ruled. Record: 2026-12-15 conversation.
  Triage 2026-12-15: parked (kept for its reasons not to fold the calls).
