# Open issues: Library tools, files, renames and downloads

Part of `plans/open-issues.md`; the rules for entries are there.

## Library tools: small, unruled

- **A service outage reads as "no results."** `/lyrics_search` returns `[]` on
  any Genius failure or a missing token ("No Genius results."), and
  `lrclib.search` returns `[]` on a 503 or timeout. `routes/search.py` is shared
  with the search page. Record: web plan, 6.1e and the Phase 6 row. Since
  `genius_search_accuracy` it also costs time: a failed call reads as "found
  nothing", so the title search asks its next query, and a Genius that times
  out holds a lookup for up to three 15 s calls on the search page (two on the
  pick pass, Repair and the prompt), each holding `GeniusClient`'s lock. Fix
  shape: `search` tells a failure from an empty answer and the ladder stops on
  a failure. Record: `/code-review` of `eb8d4be0..3743f4f2`, finding 2,
  logged in `plans/genius-search-spec.md` on tag `archive/genius_search_accuracy`,
  Results row 14.
- **An empty LRCLIB title makes Search do nothing**; a hint would be new
  wording. Record: web plan, 6.1e.
- **An open bulk run keeps a renamed or deleted song under its old path**;
  queuing the run then fails that song's job. Pre-existing. Record:
  `plans/song-files-rename-delete.md` on tag `archive/song_files`, Not covered.
- **A rename only a library scan sees drops the song from the needs-a-pick
  list.** The list (`~/.pikaraoke/library_tools/state.json`) is keyed by path;
  app renames and deletes update it (`song_renamed`, `song_deleted`), but a
  rename done outside the app is caught only by the scan, which moves the DB
  row while the list drops the entry on its next load. As a `songs` column it
  would follow every rename; not moved because the file also holds the bulk
  run state. Not ruled. Record: `plans/auto-crop-black-bars.md` on
  `archive/auto_crop_bars`, 2026-12-13 conversation.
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
- **A Reset removes a captioned song's `subtitles/<song>.en.vtt` and writes no
  new one.** The run uses the `.srt`, which stays; nothing found in the app
  reads the `.vtt` later. Not ruled. Record: web plan, Phase 7 checks row.
- **A link pasted into the direct box in another form** (`youtu.be/...`,
  `&t=...`) is not matched as already downloading by the playlist check or add,
  which compare the exact `watch?v=` string. Record: web plan, 8.1f and the
  `8b0f9ac` row.
- **Retry on a failed needs-a-pick song runs without its pick** (the lyrics
  stage deletes the choice file when it reads it). Retry is the admin's choice;
  the pick page offers the pick beside it. Record: web plan, 8.1f.
- **A failed regen restores the old `.lrc` even after a successful run** when
  the error comes after it (the `ready` state write or an event handler). Record: web plan, Phase 3.1 row.
- **Custom-sheet review leftovers**: `_custom_repair_plan`
  normalizes the sheet text twice. Record: `plans/custom-lyrics-sheet.md`, Code review rows 7-8.
  A custom pick on the pick page parses it a third time: `pick_lyrics` runs
  `custom_sheet_lines` for its Chinese test before `repair` re-checks the sheet, so the refusal
  rules sit on two paths. Fix shape: one check whose lines `pick_lyrics` hands on. Record:
  `/code-review` of `68f277b4`, finding 5, in `plans/bilibili-download.md` on tag `archive/bilibili_download`.
- **`add_songs --folder` defaults to `~\pikaraoke-songs`** (`get_default_dl_dir`)
  instead of `config.ini`'s `download_path`; `regen_alignment_bundles.py` on
  `dev` has the same default. The status report has no title column. Record:
  `library-tools.md`.
- **CLI paths never run on real data:** `regen --song --reset` and backfill's
  queued path. Record: `library-tools.md`.
- **Simplicity leftovers:** `prepare_regen_job` accepts plan kinds no caller builds;
  `_Entry.genius_id` checks `isinstance(..., int)` and lets `true` through. Record: web plan,
  3.1i and 8.1f.
- **A movie song can be labelled two ways at once.** Song Info's Lyrics tile
  names the source from the bundle's origin; the Repair page's "current" tag and
  the run lists ("Now: movie subtitles") go by the sheet on disk. After a movie
  Repair writes its `.custom.srt` and the run fails or is still queued, Song Info
  still says Genius or No lyrics while the others say movie subtitles, and the
  admin can't tell which the next Regenerate uses. Not ruled (Ken's call).
  Record: same review, finding 10.

## Library tools: rare races and timing windows (recorded, not fixed)

Each needs two requests in the same instant or a thread switch inside a short
window; none was seen live. Record: web plan, the section named.

- A fast failure can show as "complete", and a row can show Done for an instant
  between `song_downloaded` and `processing_queued` (3.1i, 5.1f).
- The download and regen lanes don't check each other for duplicates (3.1i).
- The tracker's cancel acts on the last status read; a row cancelled right
  after its job was taken drops the row and the job runs on (3.1i, pre-existing).
  For a `download` row it also deletes the song file under the running job
  (`PipelineTracker.cancel`'s pending branch; `cancel_pending` skips an active
  path). Seen in code 2026-10-27, not live.
- A cancel that lands just as the loop takes a job: the job runs, and the
  recorded skip swallows that song's next queue (8.2e, pre-existing on `dev`).
- Two Regenerate or Repair requests at once both make a backup folder; two
  Retry requests at once can both queue (5.1f, Phase 5 and 6 rows).
- Two playlist adds from two tabs can both queue the same song (8.1f).
- A stale request after an SPA revisit can draw once into the new page (5.1f).
- A run doesn't see a Repair made while it is open; its older pick wins at
  queue time (7.1f).
- A library folder given with a different spelling between starts keeps old
  paths on the needs-a-pick list; starting on another library drops the first
  library's list (8.1f).
- A failed or cancelled playlist download leaves its id remembered for the
  session, so a later plain download of it is labelled "Playlist" (8.1f).
- A song renamed while a library sync walks the disk can lose its DB row:
  `SongManager.rename` moves the files before `update_path`, so the walk sees
  the old path gone and the new one new. With a YouTube ID the ID pass pairs
  them as a move; without one, the old row (pipeline state, loudness) is
  deleted and the new path inserted with defaults. A real fix needs rename and
  sync to share a lock. Record: `plans/batch-rename.md` on `archive/batch_rename`,
  review row 3r3, finding 3.

## Song rename (pre-existing on `dev`)

- **A live song can claim a deleted song's backups.** Who owns a
  `regen_backups/` file is worked out from the songs that exist now, so with
  `Song.live` deleted and `Song` live, renaming `Song` carries `Song.live.srt`
  into the new name's history. Needs one name to be another plus `.something`;
  a YouTube ID ending every name rules it out. Not ruled. Record: review of
  `e755108..d80402b`, 2026-11-08 (no plan file; this entry is the record).
- **A backup file that can't move blocks the rename.** A rename moves the song's
  `regen_backups/` copies too and rolls everything back if one fails, so a
  read-only snapshot folder, or on Windows a backup open in an editor, leaves
  the song unrenamable until cleared. Not ruled. Record: same review.

## Batch renamer suggestions (on `dev`; plan on `archive/batch_rename`)

- **A film song can be given the other version's year.** When the library
  names exactly one year for a film, `song_naming` gives that year to any
  song from that film whose name carries none (naming rule 1, ratified). So
  with only `Aladdin (2019) - ...` in the library, a 1992 `A Whole New World
  (From "Aladdin")` is suggested as `Aladdin (2019) - ...`, and a 2020 Mulan
  song as `Mulan (1998) - ...`. All 8 library songs that take a year this way
  get the right one today; it needs a future download of the other version,
  and every suggestion passes Ken before Accept. Dropping hinted years would
  lose those 8. Not ruled. Record: review of `b394de0b`, 2026-12-03, finding 4
  (`plans/batch-rename.md` log row 6r).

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

## Display tidy (on `dev`)

- **A bracket with one junk word goes whole.** `(Official Live Video)`,
  `(Acoustic Video)` and `(Instrumental Version)` drop entirely, losing the
  live, acoustic or instrumental marker, so different versions tidy to the same
  name. The tidy did the same before `d80402b`. Not ruled. Record: review of
  `e755108..d80402b`, 2026-11-08 (this entry is the record).
- **CJK-style junk isn't recognised.** Full-width `（Official Video）`, `【MV】`
  brackets and a bare trailing `Official MV` stay in the tidied name. Before
  `d80402b` those titles came out mangled instead (`- LemonOfficial Video`). No
  song in the library starts with CJK today, so the A–Z bar is unaffected. Not
  ruled. Record: same review.
- **Thousands of stacked junk brackets are slow.** Each stripped bracket rescans
  the name: 8 KB of `(4k)(4k)…` costs 0.15 s, 32 KB 2.5 s. Filenames cap at
  255 bytes, so only the `/metadata/tidy-name` route takes such input. Linear
  needs a loop that finds the last opener itself and copes with nesting. Not
  ruled. Record: same review, and `a4b56ba`.
- **Joined emoji leave invisible joiners.** U+200D survives the emoji strip, so
  `Song (Official MV) 👨‍👩‍👧` keeps two invisible characters and, behind them,
  its junk bracket. Older than `d80402b`. Not ruled. Record: same review.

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
- **Config patterns and titles aren't checked.** `source` and `subtitles` are globs in the
  folder the clips are written to, so `source = "*.mp4"` also matches the clips on a second
  run. `[1080p]` in a pattern is a glob character class, a `{` breaks the `{episode}` fill,
  and a title with `/` writes into a missing folder. All of these fail loudly. The silent
  one, two songs with the same title in different episodes overwriting each other's clip,
  is ruled out by the no-reprise rule.
- **`srt` re-derives the edges** instead of reusing the spans the mp4 was cut with. After a
  config or constant change, or a re-run separation, the rewritten SRT can be timed to other
  spans than the video, with no warning. Until then: run `srt` before deleting `split_cache/`
  and without touching the edge fields.
- **Music-tag words match inside other words.** "beat", "playing" and "music" match anywhere,
  so "[ heartbeat ]", "[ kids playing ]" or "[ music box clicks ]" before a song can be read
  as its music start and pull in a silent stretch. The plan line's long lead shows it.
- **The 1080p originals of the 720p re-encode are still on D:.** The 30 movie clips were
  re-encoded to 720p on 2026-11-09 and swapped into the library; the 1080p originals (30 mp4
  + 14 stems) sit in `D:\Shared\pikaraoke-1080p-originals\` and the encode tools in
  `D:\Shared\pikaraoke-720p-staging\`. Delete both when Ken says. Only the originals
  allow a redo of How It's Done's skipped 1.3 s start move (it needs a reprocess).
- **`plan` spends about a minute of pure Python on a 20-song show.** The spoken-caption test
  runs a regex per cue for every candidate moment, and the quiet threshold is recomputed for
  every moment.

## Random well-known songs (on `dev`)

- **A held download that lands on a hidden random pick tells every phone, by title.**
  `QueueHold._on_song_downloaded` (`queue_hold.py:150`) drops the held slot and emits the
  refusal as a `notification`, which every phone and the TV's notification bar get. The text
  "Can't add this song right now: <title>" is only sent for a hidden pick, so the room learns
  the pick. It takes a guest pasting the URL of exactly that song (a library match found on
  the search page goes through `/enqueue` and gets the neutral answer), and the download's own
  "Download starting" and "Downloaded" notices already show the title to everyone. Fix shape:
  a refusal only the asking guest sees; there are no per-guest notifications today. Item 14 of
  "Phone pages: one look" (owner `queue_phone`) replaces this notice with a "failed" row on
  that guest's Queue page; the hidden-pick case should get that row too, with the neutral
  wording. Record: `/code-review` of `7d491fb7..71c6eeda`, finding 2.

## Bilibili downloads (on `dev`)

Landed on `dev` 2026-12-14 (`eb34c149`..`1a3c3d51`, with the Phase 4 pick-page work); retired as
`archive/bilibili_download`. Record: `plans/bilibili-download.md` on that tag, S11, S12 and
ruling 3.

- **A song renamed outside the app loses its row and language.** The library scanner pairs a
  renamed file with its row by YouTube ID only, so a Bilibili (BV) song renamed by hand, not
  through the app's rename, is not matched. Not ruled.
- **Bilibili songs have no thumbnail or view count**, so random "well-known" picks never choose
  them. Song Repair and the needs-a-pick page say "no YouTube ID" for them, which is true and is
  why only Genius or custom lyrics are offered. Not ruled.
- **Quality varies per upload, logged out.** One example served 432p and 132 kbps audio, another
  1080p and 192 kbps, to the same logged-out yt-dlp. Login cookies are undecided (ruling 7).
- **A link to an instrumental part is processed as linked.** The part is not swapped for the
  main one, and it is not used as the backing track (rulings 2 and 3).
- **Titles keep the part label.** Download titles are not cleaned (not in scope).

## Downloads: extra YouTube calls

- **Every YouTube download makes a second yt-dlp call for the auto-caption.**
  `DownloadManager._fetch_asr_caption` runs `download_auto_en_subs` after the download, so
  YouTube serves the video page twice, and `song_downloaded` (so processing) waits for it.
  Folding it into the download call is not clean: the download's `--convert-subs srt` would
  flatten the json3 per-word timing, and its `en.*` would also match the `en-<src>`
  translations YouTube answers with 429. Doing it means fetching both tracks raw and
  converting the manual one ourselves, which changes the alignment's inputs (Large). A
  cheaper partial fix: skip the call when the dialog picked caption mode, which never reads
  the auto-caption; regen never fetches it, so a later Genius regen of that song would align
  without it. Leave unless YouTube rate limits bite. Not ruled. Record: 2026-12-15
  conversation (popularity folded into the download in the same review).
