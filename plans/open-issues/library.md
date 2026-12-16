# Open issues: Library tools, files, renames and downloads

Part of `plans/open-issues.md`; the rules for entries are there.

## Library tools: small, unruled

- **The search page's lyrics dialog shows a Genius outage as no list.** `/lyrics_search` now
  answers 503 when Genius fails with nothing found (the ladder stops at the first failure); the
  Repair and needs-a-pick pages say the search failed, but `search.html`'s `error:` handlers
  still hold an empty list, so a guest sees captions only, with no "Genius is not answering".
  Triage 2026-12-16: Small, low.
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
- **`add_songs` status report has no title column.** Record: `library-tools.md`.
  Triage 2026-12-15: Small, wave 2.
- **A movie song can be labelled two ways at once.** Song Info's Lyrics tile
  names the source from the bundle's origin; the Repair page's "current" tag and
  the run lists ("Now: movie subtitles") go by the sheet on disk. After a movie
  Repair writes its `.custom.srt` and the run fails or is still queued, Song Info
  still says Genius or No lyrics while the others say movie subtitles, and the
  admin can't tell which the next Regenerate uses. Not ruled (Ken's call).
  Record: same review, finding 10.
  Ruled (Ken 2026-12-16): every label goes by the sheet on disk, which the next Regenerate uses.
  Triage 2026-12-16: Small, wave 3.

## Library tools: rare races and timing windows (recorded, not fixed)

Triage 2026-12-15 dropped the rest of this section: each needed two requests in the same
instant, outside the production profile, or was a harmless label. Record: web plan, the
section named.

- A song renamed while a library sync walks the disk can lose its DB row:
  `SongManager.rename` moves the files before `update_path`, so the walk sees
  the old path gone and the new one new. With a YouTube ID the ID pass pairs
  them as a move; without one, the old row (pipeline state, loudness) is
  deleted and the new path inserted with defaults. A real fix needs rename and
  sync to share a lock. Record: `plans/batch-rename.md` on `archive/batch_rename`,
  review row 3r3, finding 3.
  Triage 2026-12-15: Large, later (rename and sync share a lock: concurrency). One admin can
  cause it alone (a rename during the startup sync), and it loses the row's pipeline state.

## Movie splits (on `dev`)

Found in the `scripts/split_songs.py` code review, 2026-11-08 (`c6be664` on `dev`; the
fixes Ken took landed as `5cbc495`..`c350c40`). Ken left these for now. No plan file: the
script's rules and workflow are in `scripts/movie_split.md`, and this entry is the record.

- **`srt` re-derives the edges** instead of reusing the spans the mp4 was cut with. After a
  config or constant change, or a re-run separation, the rewritten SRT can be timed to other
  spans than the video, with no warning. Until then: run `srt` before deleting `split_cache/`
  and without touching the edge fields.
  Triage 2026-12-15: parked (the workaround above holds).
- **A music tag that names no music still counts.** "[ kids playing ]" and "[ music box
  clicks ]" are whole words, so the tag match (`MUSIC_TAG_RE`) reads them as the music start
  and pulls in a silent stretch. Words inside other words ("heartbeat") no longer match.
  Record: this entry. Not ruled.

## Bilibili downloads (on `dev`)

Landed on `dev` 2026-12-14 (`eb34c149`..`1a3c3d51`, with the Phase 4 pick-page work); retired as
`archive/bilibili_download`. Record: `plans/bilibili-download.md` on that tag, S11, S12 and
ruling 3.

- **Bilibili songs have no thumbnail or view count**, so random "well-known" picks never choose
  them. Song Repair and the needs-a-pick page say "no YouTube ID" for them, which is true and is
  why only Genius or custom lyrics are offered. Not ruled.
  Triage 2026-12-15: parked (feature).
- **Quality varies per upload, logged out.** One example served 432p and 132 kbps audio, another
  1080p and 192 kbps, to the same logged-out yt-dlp. Login cookies are undecided (ruling 7).
  Triage 2026-12-16: parked (Ken: maybe; it depends on how many users end up using Bilibili).

## Downloads: extra YouTube calls

- **The auto-caption fetch is still a second yt-dlp process per YouTube download.** It no
  longer asks YouTube for the video page again: the download saves its info JSON and the
  fetch reads it (`--load-info-json`; the file is deleted after). Folding the two into one
  call is still not clean: the download's `--convert-subs srt` would flatten the json3
  per-word timing, and its `en.*` would also match the `en-<src>` translations YouTube
  answers with 429. A failed non-cancelled download leaves its `.info.json` in the library
  folder, as it leaves its `.part`. Leave. Not ruled. Record: 2026-12-15 conversation.
  Triage 2026-12-15: parked (kept for its reasons not to fold the calls).
