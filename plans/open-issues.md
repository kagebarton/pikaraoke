# Open issues

Model: Claude Opus 5.5 (2026-10-26)

What is still open across the branches, in one list. Each entry says where its
full record is; the record stays there (raw detail, provenance), this file only
points. Delete an entry when it is fixed or ruled closed; the commit is in git and the
full record is on its tag. Plans live on their own branches, so a
"record" path names the branch.

Sources gathered on 2026-10-26:

- `plans/web-library-tools.md` on tag `archive/web_library_tools` (its "Not fixed" sections
  3.1i, 5.1f, 6.1e, 7.1f, 8.1f, 8.2e, the "Seen, not changed" notes in the
  Results log, D9, and the Phase 7 / Phase 8 check rows).
- `plans/library-tools.md` on tag `archive/web_library_tools` (the 2026-10-20 real-world run).

## Ruled: own branch or plan

- **Heard words only live in the alignment bundle.** Whisper hears every
  song's words, but only the lyric routes keep them (the bundle's
  `transcribe_words`), and only while `capture_alignment_debug` is on. A
  transcribe run deletes the bundle, since the bundle is also the record of the
  lyric source. So movie subtitles can never be checked on a song that was only
  ever transcribed: the check has nothing to compare them with, and a
  Regenerate transcribes again. Ken, 2026-10-29: move the heard words into a
  file of their own that every route writes, every song, separate from the
  bundle; its own feature after Phase 4 of `movie_subtitles`. Record:
  `plans/movie-subtitle-slice.md` on tag `archive/movie_subtitles`, decision 7 and
  row 27.
- **Close transcribe everywhere** (next, now that `bilibili_download` has landed). The pick page's
  Transcribe button went with it (Phase 4); Song Repair's "No lyrics
  (transcribe)", the pipeline's own fall-back, and a bulk regenerate re-transcribing go on a
  small branch of their own. Transcribed library songs join the pick pass instead (Ken expects
  none). Record: `plans/bilibili-download.md` on tag `archive/bilibili_download`, rulings 9-11.
- **LRCLIB as a lyric pick when Genius has nothing** (after the transcribe closing above, Ken
  2026-12-14). 陳小春 - 獻世 (`BV1Jj411c7zG`, Cantonese) has no Genius page; LRCLIB has
  about 30 records, Traditional, phrase lines, no credits, found by searching the Chinese
  title. NetEase has it too (Simplified, half-lines, credit lines; new unofficial client),
  so not that. The two differ at 力歇/力竭 and 俗/浊. List LRCLIB hits in the pick list
  through the existing `lib/lrclib.py`; the user picks, since the LRCLIB auto-pick fits
  whisper's words and Chinese songs skip whisper. This is ruling 17's way back
  (`plans/chinese-character-timing.md` on `archive/chinese_karaoke`). Open for its plan:
  only when Genius is empty or always beside it; Chinese only or every song (with transcribe
  closed, a captionless English song with no Genius page has only custom lyrics); the pick
  page only or the search dialog too; one row per distinct text. Until then: paste the
  LRCLIB text as custom lyrics.

## Out of scope by design (web plan D9)

Restoring from a backup; regenerating non-video songs (`.mp3`, CDG `.zip`);
regenerating the translation catalogue for the new strings; keeping the
processing queue across a restart (queued regen jobs are lost, and the bulk run
that queued them is already closed; 7.1f).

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

## Pipeline and Chinese lyrics (pre-existing on `dev`)

From the `library_tools` real-world run, 2026-10-20. Record: `library-tools.md`.

- **Library songs may lack their word-timed caption because of the bug above.**
  2026-10-26 count in `d:/shared/pikaraoke-songs`: 34 of 48 video songs have no
  `subtitles/<stem>.en.asr.json3`. The cause per song is not known: no ASR on
  YouTube, downloaded before the fetch existed (`0c5de67`, 2026-07-03), or lost
  to the 429. `dev` has no tool to re-fetch it; a fetched caption only takes
  effect at the song's next regen. Not ruled.
  Probed 2026-10-26 with the fixed request (`en,en-orig`, json3, 5 s apart; output in
  the session scratchpad, not the library), plus `--list-subs` on the empty ones:
  - 2 have a word-timed ASR track now: `TZ0pXUb5jVU` (#OutOfOz For Good, file
    date 2026-06-23, before the fetch existed; 280 words, frac 0.773) and
    `6q0JnftlH-I` (Standing Next to You, 2026-09-28; 223 words, 0.805). Only the
    second one could have been lost to the bug. Both bundles are `origin: srt`
    (caption route), and `_resolve_ytasr` runs on the Genius route only, so a
    regen with the track on disk would not use it; not copied in, not regenerated.
    The bug has cost the library nothing that the pipeline uses today.
  - 17 have no `en`/`en-orig` auto track (several list only machine
    translations of the manual caption into other languages).
  - 13 list an `en` auto track that is vtt-only and is the manual caption
    mirrored back (line-level, `♪` marks; checked on `WVe80iZtlYU`), so nothing
    json3 arrives: `WVe80iZtlYU 1OwfYjemrYw iWZmdoY1aTE 450p7goxZqg FQ3slUz7Jo8
    uuZE_IRwLNI TSVHoHyErBQ je0roKRn3nY zABLecsR5UE Eo-KmOd3i7s fJ9rUzIMcZQ
    3JWTaaS7LdU RPWDeLqsN0g`.
  - `8NJVNkzhJM4` (Eason Chan): YouTube's only original auto track is `th-orig`
    (Thai, misdetected); its `en` is a translation of that and drew HTTP 429.
  - `NSYNC - Paradise` has no video id in its name.
- **The auto-caption fetch leaves a stray `<stem>.en.vtt` in `subtitles/`** when
  the `en` auto entry is vtt-only (yt-dlp falls back from json3 to vtt;
  `_select_asr_track` only looks at `.json3`). Reproduced with the fixed
  request on `WVe80iZtlYU`. All five `.en.vtt` files in
  `d:/shared/pikaraoke-songs/subtitles` belong to songs in the 13 above, so this
  is likely where they come from (the Reset `.vtt` entry above may be the same
  file). Not ruled.
- A manual English caption that is a translation (Jay Chou, 龍捲風) passes the
  caption gate: no language check, and no way to send it to Genius instead.
- Mandarin on the joint route breaks (晴天: 24 of 42 lines absent, transcribe
  adds nothing, the LRCLIB fill finds no mapping). GATE L (`archive/edge_snap_refine`) closed
  2026-12-09; fixed by the Chinese character timing build (`archive/chinese_build`,
  `plans/chinese-timing-build.md`, landed on `dev` 2026-12-12): a song with a picked
  Chinese language is timed character by character by CTC, not by whisper. See "Chinese
  timing" below.
- The default Genius query strips all CJK characters (`EMOJI_PATTERN`'s range
  `U+24C2-U+1F251`).
- `stable_whisper.align` raises on its own failed-alignment `None`; the stage
  recovers but logs a traceback.
- **The end snap can stretch a song's last line into the outro.** NSYNC -
  Paradise on its LRCLIB sheet (2026-10-30): a one-word last line with a 1.77 s
  cue is extended 18.59 s, to 1 s before the video ends (Ken: "slow crawl on
  the last line"). Nothing after the last line bounds the extension. Likely
  the end-side blind spot (extension onto another voice) recorded on
  `archive/edge_snap_refine`. Record: `lyric-source-lists.md` Results row 21.
- **Whisper's refine pass may not earn its cost.** Settled; nothing to change.
  Refine is about 80% of every align+refine call: 78-157 s per cue song and
  36-59 s per joint song in a 14-song probe (2026-11-11). On the joint route it
  barely moves the output
  (most lines take transcribe timings, and edge snap owns line starts). On the
  cue route it moves many words about 0.4 s later, the direction of whisper's
  early-onset bias, but no reference on hand can say whether that is right.
  Ruled (Ken): cue refine stays on after the blind listen (2026-11-14, on
  tighter on 3 of 4 songs); joint refine-off closed no-go, untested
  (2026-11-16). A coarser `precision` was tested on 14 songs (2026-11-28) and
  closed no-go by the rule Ken set: 0.2 and 0.4 cut refine time 23% and 40%, but
  the median word keeps none of refine's correction, because the search stops
  before it reaches a move of about 0.4 s. Record: `plans/refine-ablation.md` on
  `archive/refine_ablation` (probe, report script and raw results under
  `scripts/`).
- **A caption that can't be read is still handed on as lyrics.** If
  `subtitles/<stem>.srt` isn't UTF-8 or has a broken timestamp, `lyrics_fetch`'s
  caption branch logs "Cannot read SRT", the length gate passes it as unmeasurable,
  and the job fails later in align (`read_text(encoding="utf-8")`), after
  extraction and stem separation. This happens on the plain caption path and on the
  Genius-down fallback (`d2579d75`, review 2026-12-14). The fix belongs in the
  branch, for both paths: reject an unreadable caption up front. Still open: what
  the admin is told. Only a hand-placed caption can hit this, since yt-dlp writes
  UTF-8. Not ruled.

## Chinese timing (on `dev`; plan on `archive/chinese_build`)

Review findings from `27a30ccd..5ca58bec` (2026-12-09) first, then what the build left
unbuilt on purpose. Record: `plans/chinese-timing-build.md` on `archive/chinese_build`.

- **Three copies of the model-worker lifecycle.** `CtcAlignWorker`'s start,
  stop, kill, job loop and pipe handling repeat `WhisperWorker`'s and
  `StemWorker`'s almost line for line; only the PTY redirect is shared
  (`_ipc`). CLAUDE.md asks for one at the third copy; the plan left it. Fix: a
  base worker handle in `_ipc`, each worker keeping only its job messages.
  Touches the whisper and stem workers, whose tests have three known failures
  on the Windows box (Test suite, below); its own commit.
- **A late cancel can hang the queue (CTC and whisper workers).** After a job
  the parent (the `finally` of `CtcAlignWorker.align` and
  `WhisperWorker._run_job`) and the child (its `_serve` loop's `finally`) both
  drain the same cancel pipe. When both `poll(0)` see the one pending byte, one
  `recv()` takes it and the other blocks forever, so the job thread never
  returns. Needs a cancel landing after the child's last window check. Fix:
  drop the parent's post-job drain (its pre-job drain is safe: the child is
  idle then). With the lifecycle refactor above, or alone in both workers.
- **The English-caption hole.** A Chinese song the language trigger misses that has a
  manual English caption is timed as English, with the translation as its lyrics (龍捲風
  was the case; the probe's GATE ZS read). The caption gate has no language check (the
  Jay Chou bullet under "Pipeline and Chinese lyrics" is the same hole). Ruling 25.
- **No "Other" or Hokkien choice.** The language pick is Mandarin or Cantonese, two
  choices; a song in another Chinese language, Hokkien for one, has no honest answer.
  Ruling 14.
- **Lyric-fit routing as the Chinese set grows.** Ken: revisit the miss rate (Chinese
  songs the trigger misses, which then wait for a pick) once the Chinese library is
  larger. Nothing built. Ruling 11.
- **Share of song time in long sweeps, as a failure flag.** The flag today is a held line
  (a long sweep) plus the CTC confidence score. The share of a song's time spent in long
  sweeps is not built; revisit it when more failures appear. Ruling 29.
- **The end snap can run a short shout over a held backing voice on to the next line.**
  The snap reads the held voice as a held note and extends the end to the next line's
  bound. 22 of 24 calls were better with it on; the two worse are #3 (Jay Chou) lines
  53-54. Not a per-character problem (哼 is only the case heard), so no character list.
  Revisit with more Chinese songs. Ruling 36.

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

## Search results (on `dev`)

Found in the `search_official_first` review and its live checks, 2026-11-08. Ken left the
review's other findings for now. Record: `plans/search-official-first.md` on tag
`archive/search_official_first`, "Review follow-ups" and the Results log.

The ranking was rewritten on branch `search_official_captions` (now tag
`archive/search_official_captions`; 2026-11-17, `37ba443`..`a97f945` there) and landed
on `dev` 2026-11-24 with the rest of its Parts 1-2b (`64d7d657`..`4c260de3`,
as copies); the entries below that say "the rewrite" describe it. Rules, "Not doing" and the
measurements: `plans/search-official-captions.md` on the tag.

- **A blocked-word title plays as soon as it downloads, with no vocals slider.** A download
  whose title contains a word in `blocked_processing_words` is marked skipped, and the queue
  hold releases a skipped song at once (by design since `12e5c153`). Ken's list is
  `karaoke,instrumental`, so a full mix titled "KARAOKE" is never processed and gets no stems,
  no timed lyrics, no vocals slider. Bilibili's official KTV uploads say KARAOKE, and the
  Bilibili download takes the full mix (原唱). An "instrumental" upload has no vocals, so no
  processing could give it the slider. Proposed, no code: drop "karaoke" from the list and keep
  "instrumental". On a KTV video with burned-in lyrics, the timed lyrics would then show on top
  of them; there is no "stems, no lyrics" mode. Found testing `bilibili_download` (now `archive/bilibili_download`)
  (`「官方港版KARAOKE」陈小春 - 献世`), 2026-12-14. Ken waits on a group session.
- **The Advanced link queues by default.** Ken, 2026-12-14: the Advanced link box will mostly
  take Bilibili songs, which likely need a lyrics pick first, so its "Add to queue after
  download" should start unticked. That box is also the search dialog's Queue tick (one box
  since `0ad2e13d`), so unticking it by default turns every guest's Queue into "Add to
  library". Options: give the link its own box, unticked (recommended); one box, unticked;
  the link never queues. Ken waits on a group session.
- **Find official can't judge a title outside ASCII.** The ranking refuses a query with
  CJK, Cyrillic or Greek letters, so Find official on such a playlist video always says
  "No official upload found." Found landing `playlist_find_official`, 2026-12-07. Not ruled.
- **A restored search page shows the library as it was at that render.** After Show more, the
  page saves the cards so coming back to Search restores them. A song downloaded from the page
  since still offers Queue… (the download dialog) on its card, not the in-library Queue, and no
  "In library" badge shows it, until the next search. Harmless since 2026-11-27: that Queue…
  now queues the library copy instead of downloading it again (K4 in `plans/search-phone.md`
  on tag `archive/search_phone`, "Not doing": redrawing restored cards was not chosen). The stuck
  loading button this entry used to name is fixed: the dialog's half by
  `archive/download_modal_speed` (O11), the cards' half by `8d95c0e7`, which makes the saved
  copy once at load and never reads the live page again. Found in the `/code-review` of
  `search_official_captions` commits 5-9, 2026-11-19. Not ruled.
- **A "Song - Artist" title is read the wrong way round** when the query also names the
  artist: for "queen bohemian rhapsody", "Bohemian Rhapsody - Queen" credits the song name as
  the artist. Official uploads are nearly always "Artist - Song". Left by Ken 2026-11-08.
  An artist-only search ("queen") now reads every title as "Act - Song"
  (`archive/artist_search`); song searches still have this.
- **The ranking repeats work.** Each row re-normalises the query, and the lift is worked out
  for every row twice (whether the page lifts a video, then the order) and a third time for
  the art tracks (the record's own words), after the vote's own pass. Thirty rows a page, so
  nothing visible. Left by Ken 2026-11-08; the rewrite did not change it.
- **YouTube sometimes drops the channel fields.** About 1 in 12 live searches came back with
  no channel, uploader, verified flag or description on any row (3 of 40 captures on
  2026-11-16: `toxic`, `what is this feeling wicked`, `周杰倫 晴天`, all fine on a second fetch
  the same day). No row is trusted then, so such a page gets no badges and no lifts, and the
  channel line is missing, as before the rewrite. YouTube-side; recorded, not chased. A fourth
  case on 2026-11-27: the first fetch of `the_beatles` had no channel fields, and the fixture
  is its second fetch. Chased on `archive/artist_search` 2026-11-28: see the next entry.
- **A search can still end on a page with no verified flags or descriptions**
  (`archive/artist_search`, `73cbbeaa`, 2026-11-28). About 1 search in 4 comes back in a newer
  YouTube layout that yt-dlp parses with no verified flag and no description on any row, and a
  channel on about 1 row in 30, so the ranker lifts and badges nothing. yt-dlp 2026.11.23 is the
  latest release and its master parser reads the layout the same way, so upgrading does not
  help. `get_search_results` now fetches a page again when it has video rows and no video has a
  description: at most 2 more fetches, a warning each time, and a page still bare after the
  third is returned as it is. The trigger is the description, not the channel or the verified
  flag, because new-layout pages keep a channel on 1 row and a real song page can have no
  verified row. Left over: about 1 search in 80 ends bare, if each fetch is independent, which
  is unproven (two back-to-back fetches both came back in the new layout). The retry can go once
  yt-dlp's new-layout parser (upstream PR #16965) reads the badge and the description. Ruled
  out: trusting a channel named like the query (those pages carry no channel names) and parsing
  the raw page ourselves. Not ruled further.
- **The ranking misses a few searches and leaves YouTube's order.** Found on the 44 fixtures
  and 40 held-out searches (2026-11-16): "for good wicked" and "popular wicked" (the vote
  picks the song's name, or nothing), "colors of the wind" (the vote picks the film's name
  from karaoke channels), "soda pop kpop demon hunters", and "toxic" (the vote picks
  BoyWithUke, whose song of that name fills the page). Each costs only YouTube's order. Not
  ruled; the rewrite's "Not doing" lists them as left alone.
- **The ranking lifts two kinds of wrong video it cannot tell apart.** A foreign-language cast
  that shares a credited singer with the original lifts as the original's (DisneyMusicAsiaVEVO's
  Thai "Into the Unknown" credits AURORA). A duet re-recording on the other singer's channel
  lifts ("Calum Scott, Whitney Houston - I Wanna Dance With Somebody", uncaptioned); barring it
  also bars Reba McEntire's and Lindsey Stirling's duets, both captioned. Left as they are
  (the plan's "Not doing"). Not ruled further.
- **A label channel's other cast can be a different song of the same name.** The rewrite
  lifts another act's video from a label channel (a film song's second cast), and four rows
  in the 84 searches are wrong: Spinnin' Records' "Martin Solveig & Dragonette - Hello" for
  "hello", DisneyMusicVEVO's `Stronger (From "Under the Sea: A Descendants Short Story"/Official
  Video)` for "stronger", and two concert or signed versions titled as from the film
  (`(From "Encanto at the Hollywood Bowl")`, `(From "The Little Mermaid"/British Sign Language
  Version)`). Requiring the channel to carry the original too would remove the first two and
  also the badge from four right rows, so it was not taken. Not ruled further.
- **A different song of the same name can still lift in two more ways.** Neither happens in
  the 84 captured searches.
  - A title that names no act is credited to its channel's name as spelled, and whether that
    counts as the act's own channel depends on the spelling. So an act's VEVO channel can pass
    as a label: a "LionelRichieVEVO" upload titled just "Hello (Official Music Video)" would
    lift as another cast for "hello". The same spelling accident lifts DisneyMusicVEVO's `We
    Don't Talk About Bruno (From "Encanto")`, and two of the residue rows above. Making the
    names agree loses the Bruno lift, and "Walt Disney Records" (spaced) already fails to lift
    such a title. Keeping Bruno while blocking the act's own channel needs a new signal, such
    as whether the channel's name is credited elsewhere on the page, and a re-measure.
  - Rule 2 makes every act tied for the most credits an original (for duets and film casts),
    so two acts with different songs of one name, tied exactly, both lift: Adele's and Lionel
    Richie's "Hello", two credits each.

  Not ruled. Record: `/code-review` of `23ad51e..25a3f81` on `archive/search_official_captions`,
  findings 1, 2 and 7.
- **A "from" or "with" bracket hides a live upload from the "say what it is" check.** Guests
  and the film are dropped before the check, and "from …" or "with …" is dropped to the
  bracket's end, so "(From Wembley Stadium)", "(from The Tonight Show)" and "(With The Royal
  Philharmonic Orchestra)" pass on the act's own channel while "(Wembley Stadium)" fails.
  Dropping only a quoted film would stop `Speechless (from Aladdin)` lifting. Not seen in the
  84 searches. Two of the 20 artist-only captures of 2026-11-27 go wrong through it (`blackpink`
  28, `celine_dion` 20); an act search counts the song a title names as explained, so the
  bracket alone decides, and the two are pinned as known wrong lifts in
  `test_official_rank.py`. Not ruled. Record: as above, finding 4.
- **Real official videos the ranking gives up.** Only a channel's name makes it the act's or a
  label's (decision 6), so Ed Sheeran's "Perfect Symphony" on "Ed Sheeran and Andrea Bocelli",
  RHINO's Vitamin C video and Netflix Philippines' "Golden" are not lifted. None has captions,
  so the miss costs nothing on those searches. Accepted, with the plan's decision 6.
- **An act plus a browsing word is not an artist search** ("adele songs", "queen greatest
  hits", "taylor swift karaoke"). Ken's decision 4 of 2026-11-27: only the exact act name
  counts, so these stay as they were before `archive/artist_search`. The vote still finds
  the act on each, but no row is badged, because the extra word reads as a song word that
  no official title carries. Fix, if wanted: strip a short list of browsing words (songs,
  greatest hits, best of, karaoke, lyrics) from the query before the act-search test; that
  touches song searches too, so the 50-search gate has to be re-run. Not ruled.
- **An artist search lifts a plain-titled compilation from the act's own channel**
  (`archive/artist_search`). In an act search the song a title names counts as explained (that
  plan's decision 2), and only brackets and the existing marks still have to say what the upload
  is. So "Queen - Greatest Hits Full Album" or "Alpha - Song Dance Practice" on the act's own
  channel is badged and lifted as a video. None of the 20 artist captures has one; the bracketed
  compilations there ("Queen - Greatest Hits (1) [1 hour long]") fail as they should. Fix: marks
  such as "full album", "greatest hits", "dance practice" and "interview". They would apply to
  song searches too, so the 50-search gate has to be re-run. Not ruled. Record: `/code-review`
  of `b628c438..dad6b236` on `archive/artist_search`, finding 1.
- **A song named like an act reads as an artist search** (`archive/artist_search`). Two
  trusted rows from a channel named exactly as the query make an act search, so for "kiss"
  (wanting Prince) KISS's verified channel takes the page: KISS's videos lift, and Prince's
  "Kiss" can lift only if Prince ties KISS in the vote. On a made-up page with three KISS rows and
  two Prince rows, only KISS lifts. "chicago" can go the same way. A guard needs a signal the
  page does not carry yet. None of the 50 song captures is read as an act search. Not ruled.
  Record: as above, finding 3.
- **An act whose name holds a channel noise word is never on its own channel.** The
  own-channel test strips "music", "tv", "official", "records" and the like from the channel
  but not from the name a title credits, so Roxy Music's channel reads "roxy" and never
  equals "roxymusic". Its own videos do not lift for "roxy music avalon" (checked on made-up
  rows). On `archive/artist_search`, "roxy music" alone is never read as an artist search and
  keeps YouTube's order. The same applies to TV on the Radio, Music Soulchild and Official HIGE
  DANdism. Cleaning the query the same way fixes only the act-search test, not the lift.
  Not ruled. Record: as above, finding 4.
- **A Genius hit is preselected when it does not account for the whole video title.**
  GATE G found two in 63 preselects, both film or stage: a hit titled `You Will Be
  Found (Reprise)` for a video of the full song, and `Mamma Mia — Meryl Streep` for
  `Mamma Mia! - The Winner Takes It All - Meryl Streep`, whose middle part the parse
  dropped. Both are pinned in `test_genius_query.py`. A guard that withholds the
  preselect when the hit's title carries a bracket the video's lacks, or a dash part
  went unread, can only withhold; its cost (right preselects withheld) is countable on
  the 500 frozen titles with no network. Not ruled, including whether it needs a new
  gate. Record: `plans/genius-search-spec.md` on tag `archive/genius_search_accuracy`,
  "Ruling on the failed gate" and `plans/genius-search-accuracy/gate_g/verdicts.md`.
- **For a film or stage video the first Genius hit is wrong about 4 times in 10.**
  GATE G: 18 of 47 on fresh titles, against 6 of 43 on the library titles the order
  was shaped on. Seven are another recording of the song (a later film, a stage cast,
  a live cast), eleven another song (the film's name read as the title, a page by an
  act named like the show). Apart from the two above none was preselected: the page
  asks the person to choose, with the year and artist shown. Shipped as it is (Ken,
  2026-11-16): no order tried fixes one film title without breaking another. Record:
  as above.
- **The dialog's caption check reads the preview link's client** (landed from
  `archive/download_modal_speed`). One lookup asks `tv_simply,default` for both the link and the
  caption, while a download asks yt-dlp's default clients. If they list different manual
  English tracks, the dialog offers YouTube captions from one track and the download saves
  another, or none (then it transcribes). Five videos agreed when it was built; nothing
  enforces it. Closing it costs the second call the landing removed. Found in the
  `/code-review` of `9110167..def8493`, 2026-11-19 (Results log in
  `plans/download-modal-speed.md` on tag `archive/download_modal_speed`). Not ruled.
- **Nothing tests what the search dialog's script does** (landed from `archive/download_modal_speed`).
  The render tests check the markup only. Late answers dropped after a close or an SPA
  move, the list held after Queue, a refused play, and the Queue label following the box
  are covered only by the plan's ui-check runs (Playwright scripts kept in session
  scratchpads, not the repo), so a regression in any of them passes the suite. Closing it
  needs a JavaScript test setup in the repo, its own plan. Found in the same review
  (finding 13). The playlist page's Find official script (swap, Undo, Skip, the dropped late
  answer) has the same gap. Not ruled. Now Playing's script has the same gap (see "Now Playing remote:
  review findings"); one setup would close both.
- **Leaving Search mid-preview keeps the clip loaded** (from `search_official_captions`, now
  `archive/search_official_captions`, Part 2b commits 10-12). An SPA move swaps the page
  out and the browser pauses the removed
  video, but the page's document handlers and frame watcher hold it, link and buffer
  included, until the next Search visit re-binds them. Nothing plays or misbehaves: the old
  handlers find the preview paused and do nothing (checked with `ui-check` in commit 12's
  run, check 6). Closing it needs a "page leaving" signal from `spa-navigation.js` (none
  exists) that Search answers by ending the preview. Found in the `/code-review high` of
  `570a0ad6^..b1e262b7`, 2026-11-23 (finding 3). Not ruled. Weighed 2026-11-24 (`browse_phone`
  review): every other page's leftover handlers already do nothing once their page is gone (they
  check for their own element), so the signal earns its place only when a second thing must be
  actively stopped on leave (a timer polling the server, a playing preview). Build it then, after
  the phone branches land, with the JavaScript test setup above; it touches every page's script.
- **The m:ss clock is on its third copy.** `home.html` (`fmtTime`), `playlist.html`
  (`clock`, with hours) and Search's card bar (`clock`, `search_official_captions` commit
  11) each format a time. One shared formatter (the one with hours) needs a script all
  three load; `home.html` loads none of the shared ones. It was mid-change on
  `now_playing_remote`, which landed 2026-11-23, and `search_official_captions` landed
  2026-11-24, so all three copies are on `dev` and nothing blocks it. Part 2b's "Not doing"
  already left it out. Found in the same review (finding 6). Not ruled.
- **A video asked for again while it waits or downloads.** `/download`'s library check sees
  only files already in the library. A second tap on the same video inside the download window
  (a stale page, two phones, a pasted link) still queues a second download, and its lyric
  choice overwrites the first one's. Closing it needs `DownloadManager.queue_download` to
  check and add under one lock; it is also called from `library_tools.py`. Left out of
  `search_phone` (Part 3) on purpose. Found in the Phase 2 `/code-review` (finding 5), Results
  log and "Not doing" in `plans/search-phone.md` on tag `archive/search_phone`. Not ruled.
- **A lyric choice can be left for a song the library has.** `/lyrics_select` and `/download`
  each check the library; a download of the same video that lands between the two calls lets
  the first write the choice and the second answer `in_library`, so that song's next lyrics
  run reads it. Fix: `/download` deletes the choice when it answers `in_library`, or one route
  checks once. Narrow window; not ruled. Found in the Phase 2 `/code-review` (finding 3),
  Results log in `plans/search-phone.md` on tag `archive/search_phone`.
- **Similar-song flag: titles it still cannot match** (on `dev`, measured 2026-11-30; branch
  retired as `archive/similar_song_cleanup`). The flag now cleans titles the way Genius matching
  does; six kinds stay out of its reach. None blocks anything, since the flag only adds a note.
  - **CJK song names.** The comparison folds to ASCII, so `Beyond - 海闊天空 (Boundless Oceans,
    Vast Skies)` keeps only `beyond`: the CJK title vanishes and the English one sits in a
    dropped bracket. Such songs never match by song name.
  - **The `•` separator** (`Eminem - Lose Yourself • LIVE • The 92nd Academy Awards`) is not
    split on. Genius does not split on it either.
  - **Hashtags and handles stay as parts** (`@disneykids`). Harmless: they become common parts
    and are ignored. `test_yt_dlp_underscore_separator` pins it.
  - **The partner-set threshold on a small or raw library.** A part is common once it sits
    beside three different sets of other parts. So a film with only two songs in the library
    stays distinctive and matches its other songs (`Wicked` and `Lion King` in the raw-library
    leg gave 7 wrong matches), and a song with three versions by different singers goes common
    and stops matching (`Remember Me` from Coco; the same leg lost 12 pairs, 3 of them
    real matches). The cleanup only exposes both by parsing more titles correctly.
  - **A colon turns a film or show name into a part of its own.** `John Williams - Star Wars:
    Main Title` and `... Star Wars: Imperial March` both get the part `star wars`, and with only
    the two in the library it is not common, so each flags the other; `Mission: Impossible
    Theme` gives `mission`. The partner-set threshold above, reached by more titles since the
    colon split.
  - **A song name that really ends in a year or junk word is cut short.** The tail rules cannot
    tell `Pulp - Disco 2000` or `Make a Scene` from noise, so they give `disco` and `make`, and
    `Happy Anniversary` gives `happy`, which matches Pharrell's `Happy`. A minimum length for
    what is left would narrow it.

  Record: "Out of scope" and "Raw-library leg" in `plans/similar-song-cleanup.md` on tag
  `archive/similar_song_cleanup`; the last two from its `/code-review` (Results log). Not ruled.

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

## Web pages (pre-existing on `dev`)

Found 2026-10-27 during the `queue_hold` manual checks on the Windows box.
Record: `plans/queue-hold.md` on tag `archive/queue_hold`, the manual checks row.

- **Server messages never reach a screen.** `Karaoke.send_notification` emits
  the socket event `notification`, and its only listener was the browser splash
  (`static/js/splash.js`), removed by `367375cc` (2026-06-03). Every
  `events.emit("notification", ...)` since then shows only in the console log:
  added to the queue, download starting or failed, couldn't be processed,
  already in the queue, the per-user limit, library updated. Toasts the pages
  do show come from their own request's answer. Also: nothing emits
  `clear_notification` any more, so `now_playing_notification` stays set after
  the first message and later ones are not even sent. `queue_hold` relies on
  these messages for every case where it drops a held slot. Recommended: own
  small branch off `dev` after `queue_hold` lands (pages listen and toast); not
  ruled.
- **One route still passes `admin=` that the context processor now supplies.**
  `inject_admin` (`routes/admin.py`, on `dev` as `5079f020`) gives
  every page `admin`. `home.py` still passes the same value. Nothing is wrong today: both
  are `is_admin()` in the same request. Drop it when a branch next edits that route. Its
  tests then need `admin_bp` registered and `admin.is_admin` patched; without that,
  `{{ admin | tojson }}` in `home.html` is a 500. Found
  2026-11-23 closing `queue_phone` Phase 3 (an Opus read of the call); record:
  `plans/queue-phone.md` Results log on tag `archive/queue_phone`. Not ruled. `files.py`,
  `info.py` and `queue.py` dropped theirs, with their tests, on `dev` 2026-11-24 (`df3febaf`,
  `81df2907`; from `archive/browse_phone`), and `processing.py` on `dev` 2026-11-28
  (`b29f83e2`, with `test_processing_page.py`'s `get()` changed to match; from
  `archive/processing_phone`).

- **On an SPA move the new page shows before its own styles arrive.** `navigateTo`
  (`static/spa-navigation.js`) swaps in the new page's markup first, then waits for
  `loadExternalResources` (which can fetch a stylesheet such as `phone-rows.css`), and only
  then injects the page's inline styles. Until then the new markup wears the old page's
  styles, so on a slow phone's first tap the page jumps once the styles land. Moving the
  style steps ahead of the swap is not two lines: `loadExternalResources` also loads the
  page's scripts, which must not run before the new markup is in. Found 2026-11-30 in the
  `ui_tweaks` review (`1507d29f..474a80d4`, on tag `archive/ui_tweaks`); pre-existing. Not ruled.

- **A failed song stays "needs fix" while its retry runs.** Its state stays `failed` until the
  retry ends, and `_do_enqueue` (`routes/queue.py`) refuses a failed song whatever is running,
  so for the whole retry Queue refuses it and Browse shows the admin "needs
  fix" and hides it from guests; the old Browse showed "processing". Taking a failed song whose
  retry is running as processing (`library_tools.is_busy`) would change both, through
  `QueueHold.add_outcome`. Found by Opus speccing `browse_phone` Phase 1 and again in its
  `/code-review` (finding 4), 2026-11-24; record: `plans/browse-phone.md` "Checked against the
  code" on tag `archive/browse_phone`. Not ruled.

## Open branches (on origin)

- `defer_timing` (`9e7f6da`): plan only, parked behind `lrclib_fit_pick`, which has landed.
- `whisper_input_fresh_vs_regen`: an experiment; its code commits are onset-loud-start's,
  already on `dev`. Nothing to land; retire when done.

## Processing page: review findings (on `dev`)

From `/code-review high 1da370a9..46469ee9` (2026-11-28); the rest were fixed in `526d37f0`
(on `dev` as `beb4898f`). The range and the Results log are in `plans/processing-phone.md` on
tag `archive/processing_phone`.

- **Opening a job row by keyboard drops focus to the top of the page.** The open flag is part
  of a row's state key, so `syncList` replaces the whole row element, chevron included, and the
  Now card's `$now.html(...)` does the same. A keyboard or screen-reader user who presses Enter
  on a chevron lands on the document body, and the next Tab starts from the top. Fix shape:
  toggle `is-open`, `aria-expanded` and the detail in place, or put focus back on the new
  row's chevron after the rebuild. It touches how the list redraws, so not done in the review
  fixes. Not ruled.
- **Song Info and Delete for a file name that isn't UTF-8 reach a path no file has.**
  `_page_rows` (`routes/processing.py`) builds `info_url` and `delete_url` from the path's
  bytes, so the page no longer throws in `encodeURIComponent` and the list no longer freezes.
  But Flask's query decoding hands the route a byte that isn't valid UTF-8 as a literal `%E9`
  (checked 2026-11-28 with the test client), not the byte, so Song Info gets a path that is not
  in the library and sends the admin to Browse with "Song file not found" (a notice since
  `song_info_fold`), and `/files/delete` refuses it with "Song file
  not found" (since `song_info_fold`; before, it flashed "Song deleted" and deleted nothing).
  Since `song_info_fold` Browse's gear opens Song Info, so such a song can't be renamed or
  deleted from the phone at all. `TestSongLinks` only
  checks the link is built, not that a route reads it back. The Library tools lists
  (`songs` in `routes/library.py`) build their Song Info links the same way. Fix shape:
  one helper that turns the query's `%XX` back into bytes with `surrogateescape`, used by
  `library_song` and `delete_file`. It changes how three routes read `song`, and such names
  only come from files put in the library by hand, so not done. Found 2026-11-28 reading
  `beb4898f` after the landing, not by the `/code-review`. Not ruled.

## Queue page: review findings (on `dev`)

From `/code-review high 08556079^..de80acd9` (2026-11-21); the rest were fixed in `c00a2821`
(landed on `dev` 2026-11-23 as `d3903850`).

- **"Up next · N songs" has two plural forms only.** The page picks the singular or plural
  string with `place === 1`, because it counts the rows itself. Languages with more forms
  (Polish, Russian) get the wrong one. Matters only once such a catalog ships; the fix is a
  plural rule on the page (or the count from the server through `ngettext`).
- **BRB ignores a tap until its own refresh is on screen.** Since `c00a2821` the button stays
  locked until a queue fetched after the tap has drawn, so the label is always true; a tap in
  that gap (about one round trip after the colour changes) does nothing. A route that sets
  paused or unpaused, rather than toggling, would need no lock at all: two taps on the same
  label would ask for the same state. Changes the pause route's ruling, so not done.

## Now Playing remote: review findings (on `dev`)

Landed 2026-11-23 as `997e3dfb`..`c9c3b010`. Found by the `/code-review` of the first five of
those (`997e3dfb`..`26192b06`), 2026-11-21 (findings 3 and 8). Their fixes and the other six
findings are in `9f1ce8d3`; these two were left open. Record: `plans/now-playing-remote.md` on
tag `archive/now_playing_remote`, "Review 1"; its "Landing" section maps the branch's hashes to
`dev`'s.

- **Nothing tests Now Playing's script.** The render tests (`test_home_page.py`) check the
  markup only. The steppers' ends, the held-or-sending rule that keeps a push from moving a
  knob under a finger, the transport, the Paused tag and Resume's colour are covered only by
  Playwright scripts outside the repo, so a regression in any of them passes the suite. The
  Phase 1 script (89 assertions, `np_check.py`) and Review 2's (21 assertions,
  `np_review2.py`: the reload after a dropped Key change, the timeout, the seek bar's lock, the
  page hiding mid-drag, Pause held) and Review 3's (22 assertions, `np_review3.py`: a second
  finger lifting mid-drag, the volume knob let go after its request settled, two seeks inside
  the grace, the Paused tag while Pause is out) and Review 4's (19 assertions, `np_review4.py`:
  a second finger on the held control itself, a fresh tap taking over a stranded hold, the
  Paused tag and bars at the tap, no reload while hidden or off-page) are kept untracked at
  `.claude/ui-check/now_playing_remote/` in the main checkout, with `np_app.py`, whose fake now
  drops a Key change between songs and can make a route slow (`delays`, seek included). Review 1's extension (102 assertions at `9f1ce8d3`) was
  lost with its session scratchpad, and Ken let it go. Same gap as the search dialog's entry
  under "Search results (on `dev`)"; closing it needs a JavaScript test setup in the repo, its
  own plan. Not ruled.

Found by the `/code-review high` of `26192b06..c9c3b010` (Review 2), 2026-11-23. Findings 1, 4, 5
and 7 are fixed in `335d19d1`; finding 3 was dropped (below); these two were left open.

- **An early pointer cancel may let go of a control mid-drag (iPhone, not checked).** Was "A
  release anywhere lets go of every stepper". Its second-finger half is fixed in `5c9888bd` (Review 3, below):
  a control is held by the pointer that pressed it, and only that pointer's `pointerup` or
  `pointercancel` lets go. Left: if iPhone Safari cancels the pointer early in every slider
  drag, Key, Subtitle delay, Original vocals and (since `335d19d1`) the seek bar are let go at
  that cancel and unprotected for the rest of every iPhone drag. The first three send only on
  `change`, so the held mark is all that protects them; the seek bar used to lock on `input`,
  which a cancel did not undo. Not checked (no iPhone on hand); the first step is logging the
  pointer events of one Key drag on an iPhone. Marking the controls busy from their first
  `input` covers it, but needs another way to let go when a drag ends where it began, since no
  `change` fires then (the seek bar's old bug). Dropped with it (Review 2 finding 3): a push
  landing between letting go and `change`. Browsers fire both from the same input event, so no
  push fits between them; recheck if the iPhone log shows otherwise. The same log answers the
  opposite case (Review 4 finding 6): a touch that ends with no `pointerup` or `pointercancel`
  leaves its control held, ignoring pushes, until a fresh tap on that same control (which takes
  over the hold since `9ccdc8b5`) or the page hiding. No browser is known to do this. Not ruled.
- **A Key tap just before a song ends can shift the next song.** The tap goes out after a
  300 ms debounce, and `transpose_current` applies to whatever is playing when the request
  arrives, so a tap in a song's last moments transposes the next singer's song. The knob then
  agrees, because the reload shows the server's new value. Fix: the request names its song
  (`/transpose/<semitones>?song=...`) and the server drops it when that song is no longer
  playing, plus route and `Karaoke.transpose_current` tests. Whether Original vocals carries
  to the next song the same way was not checked. Not ruled.

Found by the `/code-review high` of `4d23ac25..335d19d1` (Review 3), 2026-11-23. Findings 1, 3,
4, 5, 7 and 8 are fixed in `5c9888bd`, checked in Chromium by `np_review3.py` (all
22 pass; 13 fail on `335d19d1`); these two were left open.

- **A reload's answer can land after a newer state.** The page reloads the state when a
  control's request settles or a held control is let go, and applies the answer whenever it
  arrives, even if a newer push or reload got there first. Reloads and pushes travel on separate
  connections, so their order is not guaranteed. Example: two Pause taps, and the first tap's
  reload answers after the second's: the button sticks on Resume while the song plays, until
  the next push, and a tap then pauses it. Rare on a LAN (the older reload must outlast a whole
  later request and its reload). A page-only guard (number the reloads, drop an answer older
  than one already applied) covers reload against reload, not push against reload; that needs
  the server to number each state it sends, reload and push alike, so the page drops anything
  older than what it shows. Not ruled.
- **A timed-out Pause can be tapped twice.** `/pause` toggles. When its request times out
  (5 s), the page lets go and reloads, but the server may still be handling it, so the button
  shows the old state until the late push. A second tap in that window toggles again, leaving
  playback where it started. Needs a server too slow to handle a pause in 5 s. The route that
  sets paused or playing rather than toggling, raised under "Queue page: review findings"
  (BRB), closes this too. Not ruled.

Found by the `/code-review high` of `442269f6..5c9888bd` (Review 4), 2026-11-23. Findings 2, 3
and 7 are fixed in `9ccdc8b5`, checked in Chromium by `np_review4.py` (all 19 pass; 8 fail on
`5c9888bd`; Reviews 2-3 and Phase 1's scripts still pass). Finding 6 is noted under the iPhone
entry above. Dropped: 1 (the seek's reload snapping the bar back: real mpv reports the new
position within a few ms of the seek, measured on a library song), 4 (a spare reload on most
releases, its answer discarded) and 5 (a zero-delay timer on every send).

## Edit words (on `dev`)

Landed 2026-11-03 as `90c37f2`..`03dff3a`. Record: `plans/edit-words.md` on tag
`archive/edit_words`, its "Later (not scheduled)" list. GATE R ruled stop (row
18): no automatic Romanize suggestion; the probe `scripts/romanize_probe.py` and
its pick, `koroman`, are there if the question comes back.

- **The Repair page's Movie subtitles box is empty after a word edit.** The box
  is filled from the song's saved movie sheet (`custom_start`), and saving an
  edit removes that sheet, so a song with an edited movie sheet opens Repair with
  the box empty while its card says "current (edited)". Found by the Phase 4
  review (finding 5), not taken for 4.1. Needs a ruling on which sheet fills the
  box.
- **"Play this line" on the Edit words page**: a button per line that plays the
  song from the line's start. Ken, 2026-11-02: a later phase, not scheduled. No
  admin page plays audio today, so it needs a route that serves the song's audio.

## Cue align windows (on `dev`)

Landed 2026-11-05 as `f47f879`..`2e5d389`. Record: `plans/cue-align-windows.md`
on tag `archive/cue_align_windows` (Decisions 12-18, Results log). A line the
section align left short of its words, or with zero-length words, gets a
one-line re-align whose window ends where the singing stops; words still
missing are guessed and shown, never dropped. "Row" and "finding" below point
into that plan's Results log.

Library state:

- **Library regenerated at `7bb144d`** (Windows GPU, backup
  `regen_backups/20261105T201224Z`): the 10 test songs and the 15 others that
  showed "Missing from the screen". No song shows it now. Row 64's
  ten edges reproduce exactly on All of Me, Someone Like You and Baby One More
  Time; Miss Independent was regenerated from Ken's `caption-edited.srt`, where
  line 2 is no longer re-aligned, so its pair sits at its pre-branch times
  (1 ends 8.92, 2 starts 9.02). Ken listened 2026-11-06: most moves are too
  short to hear; the longer ones (Baby One More Time, All of Me) are good.
- **The other 65 caption-timed songs regenerated 2026-11-06** (Windows GPU,
  backup `regen_backups/20261106T170716Z`, checked by Ken). The first regen
  missed them because zero-length words don't show as "Missing from the
  screen" (they show only as runs of `\kf10` in the `.ass`). The library was
  mass-renamed afterwards, so stems in older lists may not match; select by
  YouTube ID.
- **Guessed words, library-wide on 2026-11-09** (`library_status._cue_fields`
  over all 114 cue bundles; none in the old format, none with missing words;
  words shown, timing guessed, lines in brackets where more than one): Rent
  Will I 12 (4), Rent What You Own 8 (3), Miss Independent 4 (3), Stronger 3,
  Climbing Uphill 3, Rent I Should Tell You 3, Inconsolable 2, One In A
  Million 2, Tornado 2, Best Part Of Me 2, Tribute 2, You Don't Love Me (Like
  You Used To Do) 2 (2), A Little More Time On You 1, Never Had A Dream Come
  True 1.

Heard at GATE B, not fixed:

- **The second of a repeated word lands 0.4-0.5 s late.** Baby One More Time
  "Oh baby, baby" at 0:28, 0:38, 2:22 (0:38 also before this branch); Ken: the
  two should be about equal. The aligner's own timing (Decision 18, row 63).
- **Miss Independent's captions do not match the video.** "God damn" is not
  sung (likely censored); "Ooh yeah" lines are sung "yeah yeah", and the
  transcriber finds no words on most of them. The fix is the song's caption
  text via Edit words (Decisions 12, 18; rows 33, 63).
- **Pocahontas "wind" is placed before the singer's pause.** The window holds
  the whole note, but both aligns put "wind" before the 1.2 s pause; the line
  has every word, so nothing flags it (Decision 12, rows 14, 57).
Onset snap:

- **The repeated-first-word guard needs both copies heard** (Results row 13).
  A line that starts with an echo of its own next word keeps its start only when
  the transcriber heard both copies; with only the second heard it still moves
  to a sliver before word 2. The two lines of that shape in the replay are among
  the four held, so none of the 589 moves is one. Said in `snap_line_onsets`'s
  docstring.
- **A joint song's lines can stack on one instant, zero length, when the heard
  words shift** (Results row 14). Already in pass 1, so not the onset snap's:
  `hvvjiE4AdUI` lines 41-43 all at 230.62, `1YiAzyCzZzw` lines 57-60 at 175.14,
  `pXNd2V88d60` lines 56-62 at 296.08, each on a song whose v11 bundle was a
  Windows capture. Heard in Ken's listen of the 13 songs, 2026-11-16.
- **Windows and Linux whisper give different words for the same song** (Results
  row 14). 11 of the 13 regenerated songs had Windows v11 bundles; their heard
  words differ from this box's by 5 to 88 of 340 to 777, with the config equal
  but the model path, and a second run here repeats the first exactly. So a regen
  on one box moves lines on songs last captured on the other, apart from any rule
  change. Ken, 2026-11-16: does not gate the onset snap. The cause is not settled
  in this file.

The rescue (review findings and decisions kept as built):

- **Repeated tokens get two assignment rules** (row 44, findings 3-4). The
  in-order match puts a word on the earliest repeat of its token, the time match
  on a later one. Fix: carry each word's token index on the line object from
  `_match_words_to_tokens`, which also removes `_assign_in_order`. Same
  prerequisite as Decision 12's unruled splice (keep the section's words, take
  only the missing ones from the re-align). `backing_vocal_lines`: an echo line
  repeats its lead's words within one line ("Baby (baby)"), so the in-order
  guess can put an echo's timing on the lead's token, now a common case, not a
  rare one; watched at that plan's GATE B (B3, B4).
- **Duet ending** (row 44, finding 6): the song's last line is the last by
  index, not the latest-ending one, so an earlier line held past the last cue
  gets no tail window and the last line's tail runs over the other singer.
  `backing_vocal_lines`: a paren-only line after the last caption becomes the
  song's last line and takes the uncapped tail window.
- **The last line's window has no hold cap** (row 44, finding 5). Uncapped on
  purpose (the final note is often the longest), but outro ad-libs widen the
  window and the span the re-align is checked against. A cap needs the length
  of real final holds across the library first (Decision 16).
- **The guard does not see the previous line's held note** (row 44, finding 7).
  A re-aligned line may not start before the previous line's last word ends,
  but it can still start on that word's note past its timed end. How often is
  not measured (Decision 16).
- **The guard looks only backward** (row 51, finding 6): a rescued line's last
  word is never checked against the next line's first. The heard-aimed retry
  (rule B of `cue_heard_rescue`) moves a line's window 1.5 s or more, so it has
  the same gap, and a next line placed with every word is then kept as it is
  (`plans/cue-heard-rescue.md` on tag `archive/cue_heard_rescue`, Results log
  row 15, review finding 3). Measured on the 24-song copy: none of the 10 kept
  rule B lines ends after the next line's first word starts (row 17). Rule D,
  which had three such lines (Smokin Out The Window 45, Closer 45, Takedown 49),
  was left out. A bound would let a neighbour placed by its cue overrule a line
  the transcriber confirmed.
- **A re-paced line can start before the previous line's end** (row 51,
  finding 3). Not built: the 3 cases on the test songs (Miss Independent 5, 7,
  37) are fills placed right, with the previous line overrunning into them;
  starting them later would put line 7's six words in 0.62 s (row 65).
- **One zero-length word makes a line crammed** (Decision 15, kept as built).
  Costs 75 more one-line aligns on the 10 test songs (209 against 134, row 45);
  every partial line takes its own slice align too (row 24, finding 10).
  Options (b) two or more words, (c) a bound on how far timed words may move.
- **`align_song` deep-copies sections and re-align words with debug capture
  off** (row 51, finding 10).

Older than this branch:

- **The `\kf10` floor's added time is never taken back.** `generate_ass` gives
  every word at least 0.1 s, so a run of floored words pushes the rest of the
  line late until its next gap: overrun of 0.3 s or more on 34 lines in 23 cue
  songs (Decision 14, row 43).

## Cue rescue by the heard words (on `dev`)

Branch `cue_heard_rescue`, ruled by Ken 2026-11-15: the rescue keeps a line the
transcriber confirms (A1), a re-align it confirms is not cut to the previous
line (the guard lift), a line heard 1.5 s or more from its cue is first looked
for there (B), and a kept line's zero-length words get guessed timing. Left
out by Ken's ear: A2 (hold a confirmed line against a re-align), D (whole lines
far from where heard) and C (retry between neighbours). Record:
`plans/cue-heard-rescue.md` on tag `archive/cue_heard_rescue`, with the probe
and compare scripts (`scripts/cue_heard_probe.py`, `scripts/cue_heard_compare.py`),
which read the stats of the three cut rules and stay on the tag.

- **Library songs change only when regenerated.** They wait for one full regen
  from `dev` now that `onset_loud_start` has landed (2026-11-16, after this
  branch and `backing_vocal_lines`); its schema bump makes every bundle stale
  anyway. Ken, 2026-11-15: no `--song` batch for this branch alone.
- **Reflection line 36 (3:11) is still about 5 s early.** The transcriber
  hears nothing there, and the line's cue-aimed retry timed three of five words
  before its window ended. Lines 35 to 37 are word for word the same in the old
  and new `.ass`.
- **Quit Playing Games line 1 is still 4 s late.** The first pass was right;
  one of its words is 1.72 s from where the transcriber heard it, so the line is
  not confirmed (A1 needs every paired word within 1.0 s) and a one-line
  re-align moves it.
- **Rule B aims at a stretched first word after a pause.** When the first heard
  word runs on from the line before ("lone first": it starts 2 s or more before
  the second), the heard start is not the line's start. Before You Go 27 now
  shows its first word about 2.5 s early (Ken: a little early).
- **Tangled line 30 stays late.** It is heard 1.47 s before its cue, 0.03 s
  under rule B's 1.5 s threshold.
- **A failed re-align cannot be told from a refused one.** The 24-song regen
  logged 18 aligner failures in 6 songs (`'NoneType' object has no attribute
  'language'` from `stable_whisper`'s `align`; 15 one-line re-aligns, 3 section
  aligns, all of those in Will I). The stats record a re-align that was not
  kept the same whether the aligner failed or a check refused it; only the log
  tells (Results log row 16).
- **If rule D or C is ever revisited.** D's three wrong moves were two lines moved
  before the previous line's start (Takedown 33, Bring It All Back 52) and one
  twin's audio in a run the transcriber only seemed to hear in full (Closer 45).
  C gave no audible gain in eight listens, and for 22 of its 96 tries on the
  library the stretch ended at a twin the cue test rejects (row 15, finding 4).
- **Rule B measures the singing end against the next line's unmoved cue.** A
  line heard early can have its window and aimed span stretch back over its own
  cue position; one heard late past the next cue's start gets no singing end at
  all. Confirmation still refuses a result on the cue position, so the cost is a
  rule B miss, not a wrong line. Fixing it reopens the ruled "the next line's
  cue stays where it is" (review of the landed set, Results log row 22,
  finding 5).
- **The heard match splits duet lines by order, not by voice.** `heard_lines`
  matches the whole song in line order, so where two cues overlap and share
  words, one line can take the other singer's words, and rule B could then move
  a right line. Needs a match that knows lines overlap; wait for a duet that
  shows it (row 22, finding 9).

## Backing vocal lines (on `dev`)

Landed 2026-11-16 from branch `backing_vocal_lines`: a parenthetical group in a
caption or LRCLIB sheet ("(oh, oh)") is shown when the transcriber heard it in
its cue's window. An inline group joins its line, and a cue of only a group
becomes a line of its own, timed by the rescue's one-line retry. Genius and
custom songs show their parentheses too. Record: `plans/backing-vocal-lines.md`
on tag `archive/backing_vocal_lines` (the Phase 2 run logs and the GATE B
listening sheets are in its `plans/backing-vocal-lines/probes/`).

- **Edit words drops a song's backing lines on save.** The page opens the
  sheet's cleaned lines, which hold no parenthetical group, and saves them as
  typed, so a song that shows backing lines loses them the next time its words
  are edited. Keeping them needs the page to show the bundle's kept groups and
  an edited sheet that keeps them as typed: a step of its own (plan, Design
  choice 3).
- **Song Info counts an added line like any other.** `library_status._cue_fields`
  counts it among the re-aligned or paced lines, and a paced one toward the 15%
  guessed-lines share (`POOR_GUESSED_SHARE`), so a song can read as poor from
  new lines alone.
- **Re-aligning a section for an echo can cost another line its held last
  word.** A section goes back to the aligner when one of its lines gains a kept
  group, and its other lines are re-made with it. Where the aligner returns a
  line's last word shorter or later than before, the end snap that used to
  stretch it to the note's release may not fire, so the word ends seconds early
  with no echo near it. 4 old lines in 34 songs at that plan's GATE B (NSYNC -
  Thinking Of You 3:54, 5.7 s; three of about 1.1 s). Accepted (Ken,
  2026-11-15): the same re-align fixed two lines that were 6 s off. The fix, if
  wanted, is to keep every non-gaining line's first-pass words when its section
  is re-aligned, which gives those two back.
- **A group kept only because it repeats elsewhere can lead a line it was not
  sung in.** Leave the Door Open 3:46: `(Tell me that you're coming through)
  for you`, kept on a repeat elsewhere (nothing heard in its own cue), is placed
  first and "for you" lands 1.6 s later than before. Ken (2026-11-15): "for
  you" is roughly right, but he would rather the group were not in that line.
  Not ruled as a change. The candidate: do not keep a group on consistency
  alone when it leads its line (13 inline groups are kept on consistency; this
  is the one found worse).
- **An echo the aligner cannot find can cost its line a good retry.** Takedown
  2:46, `I'ma take it down (oh, da-da-da, down, ooh)`: the first pass puts the
  line 4.3 s before its cue, on `dev` as well, where the words come back clean
  and a clean line is trusted outside its cue (the transcript hears it on the
  cue, so rule B has nothing to look for). With the echo joined the line is
  squeezed and gets a retry, which finds the lead on its cue with high
  confidence and parks the echo's last word 0.2 s past the end bound, so the
  whole retry is refused and the line stays early. Ken (2026-11-16): it starts
  at 2:46 and is shown quite early; logged, nothing built. 28 retries on lines
  with a kept group ran past the end bound at that plan's GATE B; this is the
  one where the lead it found was seconds from what shipped. Two candidates,
  each a change to what the rescue keeps and needing its own replay: judge
  such a retry on the lead's words when only the echo overruns; or give a
  clean line a retry when it sits seconds off its cue and the transcript hears
  it on the cue, which fixes the line on `dev` too.
- **An echo on its cue can show over the next line's early first word.** The
  first pass can start a line's first word at the previous line's end, well
  before its own cue, and the end snap holds it to the second word. Where an
  added line now fills that time, both are lit at once. Can't Stop The Feeling
  3:29 and 3:34: `(I can't stop the feeling)` over "Got" and over "Wanna", each
  placed about 1.5 s before its cue (on `dev` as well) and held 1.9 and 2.3 s;
  overlaps of 1.34 and 1.44 s. 5 added-line pairs overlap by over 1 s in 47
  songs at that plan's GATE B (these two; the other three not read for
  cause). No old word moves for it. Not heard by Ken as of 2026-11-16. The
  candidate: the line after an added line starts no earlier than the echo's
  end, or is a doubted start for the onset snap; either moves an old line's
  first word and needs a replay.
- **A group after a dialogue dash or song star is dropped as unplaced.**
  `srt_cues._group_at` gives up on a group when the text before it has no
  letter, which also catches a mark the cleaner removes ("- (hey) go",
  "* (oh) go"), where the group's place is the line's start. A group glued to
  the word before it ("Hello(oh), there") is dropped the same way, and a glued
  label is misread: in "OK:(oh)go", "OK:" cut off at the group reads as a
  speaker label, so the group lands before it. The letter check is a second,
  looser copy of the cleaner's own rule. None of the library's 261 kept groups
  is unplaced, and a dropped group leaves its line as it is today. Fix: place
  the group from the cleaner's own output, not a check before it (stage 2
  review, findings 4 and 9).
- **The stage reads the sheet twice.** `srt_cues.sheet_parens` parses and
  cleans the sheet again after `cue_spans_from_srt` has, and works out again
  which cues are lines. Both use the same cleaning helpers, so their line ids
  agree today; a change to which cues count as lines in one and not the other
  would put inline groups into the wrong line with no error. Fix: one function
  that returns the lines, spans and groups from a single parse (stage 2
  review, finding 8).
- **The LRCLIB origin names are spelled twice.** `backing_vocals.ORIGINS` writes
  out `"lrclib_srt"` and, since `lrclib_fit_pick` (4d2), `"lrclib_auto_srt"`,
  because the align stage cannot import `library_regen`, where `LRC_ORIGIN` and
  `LRC_AUTO_ORIGIN` live with the other origin names; a test keeps them equal.
  Moving only these to `lrclib` would split the list, so the fix is a small
  module the stage can import that holds every origin name (stage 2 review,
  finding 11; the second name from the review of `2fd9c4f9~1..313384ea`).

## LRCLIB timing picked at download

- **A pick does not look at what is already in `lyrics/`.** The align stage
  moves the picked sheet in and writes the record's `.lrc` without checking for
  another sheet or for the admin's choice. A download over a song already in the
  library (same file name) would leave the auto sheet beside an older custom,
  movie or LRCLIB sheet, and the next regen replays the older one, which comes
  first in `SHEETS`; a skip marker or a hand-placed `.lrc`, which the joint fill
  treats as the admin's choice, is overwritten. Needs a re-download over a
  library song; not seen. Record: review of `2fd9c4f9~1..313384ea`, finding 5.
- **Song Info's download-check note can sit under an LRCLIB match the joint fill
  used.** The note goes by the download's check alone (`_download_check_note`): a
  Genius song whose check returned no pick, while the joint fill used the `.lrc`
  on disk, shows the match on its LRCLIB row and "Checked at download: no LRCLIB
  record passed the timing check." right under it. A wording question; not ruled.
  Record: review of `bac42182~1..0bde9554`, finding 7.
- **History names a version by its Genius identity before its origin.**
  `song_info._versions` tests `entry.genius` ahead of the custom, movie and
  caption origins (both LRCLIB origins now come first, `17c0a6bc`). A later origin
  whose bundle also keeps `lyrics.genius` would read "Genius · <artist>". Going by
  origin first changes what a custom version that keeps a Genius identity reads,
  so not done blind. Record: review of `bac42182~1..0bde9554`, finding 10.
- **SexyBack's repeated lines come out early and overlapping in three places.** Ken
  listened (2026-11-18): at 1:25, 2:31 and 3:20 "all the lines are there, just overlapping
  and early", the same repeated lines each time; he ruled "ship and log". The bundle marks
  lines 19-25, 45-51 and 65, 69-71, 74-75 as re-paced (timed from their cue spans, not from
  heard words; 21 of its 79 lines are re-paced), and the line before each block ends 1.05-3.18 s
  after the block's first line starts. Not the pick order (a video-matching record's fit puts
  every line at the same clip time to within about a second) and not the aligner's `NoneType`
  failure (see "A failed re-align cannot be told from a refused one"): SexyBack's one failure
  was line 78. Why these blocks were re-paced instead of placed from the singing is not shown;
  same family as "A re-paced line can start before the previous line's end". Not ruled beyond
  shipping. Record: `plans/lrclib-fit-pick.md` on tag `archive/lrclib_fit_pick`, Results rows 21-24.
- **A line the record stamps late stays late (Who You Are 1:49, Here We Go 0:03).** Ken (2026-11-18): "1:48
  late line, otherwise good". Line 21 ("'Cause everything inside me screams") is shown at
  109.6 s, the record's own stamp (01:49.54); the transcriber hears its first word at 106.1 s
  and its last at 109.7 s. The pick passes: the fit calls a line mistimed only past 5 s, and
  this is one line, under the shift run's limit of two. Cue align tried to aim the line from the
  heard words (`heard_aimed_line_ids` holds 21) and did not keep the move
  (`heard_aimed_kept_line_ids` is empty); why is not read. One of the song's two re-paced
  lines (21 and 38). Not ruled. Record: Results row 24.
  Second case, NSYNC - Here We Go (`zqVejtQ2qCk`, record 19116608), moved onto the pick by
  `--lrclib-auto` on 2026-11-26. Ken: "opening line is late, otherwise good". The record stamps
  the opening line at 3.2 s (clip time, after the fit's shift), after the transcriber hears its
  three words (1.6-2.9 s), and the karaoke shows it later still, at 5.4 s, on top of the second
  line, so both are lit at once. No rescue step touched it (it is in none of the bundle's repace
  id lists). Record: `plans/regen-lrclib-auto.md` on tag `archive/regen_lrclib_auto`, Results rows
  7 and 9.
- **Echo lines beside the lead overlap it on screen (Rolling in the Deep).** Ken
  (2026-11-18): the echoes overlap the main lines and are "more or less correct"; he asks
  whether the aligner handles overlapping lines badly. Its bundle: 45 backing groups, 32 kept,
  of those 20 by consistency alone (timed from where the same text was heard earlier), 9 heard
  and 3 vocable. An echo sung over the lead is mostly not among the transcriber's words, so its
  time is inferred, not heard; that is the likely reason, not measured. It is the keep rule as
  ruled (Decision 36 shows an automatic pick's backing vocals like a manual pick's), not new to
  the automatic pick. A pair that overlaps on screen is also listed under "Backing vocal lines"
  ("An echo on its cue can show over the next line's early first word"). Not ruled; no echo
  seen placed wrong. Record: Results row 24 and row 23's disk read.

## TV screens (on `dev`)

Landed on `dev` 2026-11-29 (`a53ca6b3`..`be0af289`, sixteen code commits as copies, then the
six open-issues commits as `17af9173`..`5fe32977`; 5243 passed). Retired as
`archive/tv_screens`: the plan, its Results log and the design canvases are on the tag, and its
"Landing" section maps the branch's hashes, which the entries below still cite, to `dev`'s.

- **A failed overlay send is never retried.** `OverlayManager.render_frame` and `_apply_qr`
  record the text and the QR placement as sent whether or not the mpv call worked:
  `osd_overlay` and `send_qr_bitmap` go through `_safe`, which logs and returns None, and
  `send_qr_bitmap` also returns early, silently, when `qrcode_mpv.png` is missing. One failed
  send leaves the TV blank until the text next changes (up to a minute while idle, when only
  the clock moves), or with no QR until a resize. Already so before the branch (the old
  `_last_sent = desired`). Fix shape: the mpv calls return success and the manager records a
  send only when it worked. Not seen. Record: `/code-review` of `5cbd22d8..e25398ee`,
  finding 2.
- **Every overlay frame re-reads `config.ini` six times.** `build_overlay_state` calls
  `get_or_default` / `get_number` for `hide_url`, `hide_now_playing_overlay`, `hide_clock`,
  `overlay_scale`, `overlay_margin` and `song_countdown`, and since `96e1dec0` each read holds
  the preference lock. At the 50 ms cadence (a countdown, the settings row, and Phase 5's
  fades) that is about 120 file reads a second, and a `set()` from a request thread waits
  behind them. Fix shape: `PreferenceManager` caches the parsed file, reloaded on `set()` or a
  changed mtime; it touches every preference read in the app, so on its own branch now that
  `tv_screens` has landed. Bring it forward if a save from the phone lags at the TV (Ken saw
  none in Phase 6). Not seen. Record: `/code-review` of `96e1dec0^..976ee290`, finding 6 (its cadence half was fixed
  in `68315644`).
  Random well-known songs add two more read sites: `Karaoke._count_down` reads `random_hide` on
  every 0.1 s poll, and `QueueManager.already_queued_message` reads it with the queue lock held
  (from `enqueue`, once per song a deal adds, and `QueueHold._on_song_downloaded`), the stall
  `toggle_pause_user`'s comment says to avoid. The same cache fixes both. Also: `get` catches
  only `NoOptionError` and `ValueError`, so a hand edit that breaks the file's syntax
  (`DuplicateOptionError`, `MissingSectionHeaderError`) raises from every read, and from
  `_count_down` that ends the run loop (`run()` catches only `KeyboardInterrupt`). The cache
  would keep the last good parse. Record: `/code-review` of `7d491fb7..71c6eeda`, findings 5
  and 6.
- **The full card's time can run into the setting tags on videos of 100 minutes or more.**
  `mmss` writes minutes with no hours, so a 2 h movie shows `1:23 / 120:00`, two digits wider
  than the `59:59` the settings row's fit was checked at. With `Key -12` and `Original Vocals
  100%` that passes the 624 px the row has, and the right-aligned time, which has no clip,
  draws over the vocal tag. Only full movies with an extreme key and a vocal level reach it.
  Fix shape: fit or shrink the tags against the time's real width (`_settings_row` in
  `during_song.py`). Not seen. Record: `/code-review` of `96e1dec0^..976ee290`, finding 10.
- **The AFTER THAT list stops at five rows and leaves the panel part empty; it should fill
  the screen by itself.** `queue_view.ROWS_SHOWN = 5` fixes the row count, but the panel is
  drawn full height (from the top margin down to y 930) however many rows it holds. At the
  default 16 px margin the first row starts at about y 108, five rows end at about y 664, and
  the "+ N more in the queue" line sits at about y 864: roughly 200 px of empty panel, room
  for a sixth row, and seven rows fit when no "+ N more" line is needed. The panel ignores
  `overlay_scale` (`inter_song.py` docstring), so those numbers hold at any scale; only
  `overlay_margin` moves them (a bigger margin shortens the panel), which is why the count
  has to be worked out from the panel's height, not raised to 6. Fix shape: `_panel_layer`
  works out how many rows fit (rows start at `first_row` and each takes `_ROW_H` plus
  `_PANEL_GAP`; the "+ N more" line needs one line's room unless every song fits), and
  `queue_view` hands it the whole list instead of the first five, with "+ N more" counting
  the rest. It reverses the plan's "up to 5 rows" (build spec, The screens, and Decisions
  2026-11-25 on the inter-song screen), its tests, and the canvas boards, which draw five.
  Asked for by Ken 2026-11-29 at the start of Phase 6. Not ruled; not seen on the TV.

## Backing loudness (on `dev`)

Landed on `dev` 2026-11-30 (`37b6ce8f`..`88cf0176`); retired as `archive/backing_loudness`.

- **A loudness-target change as a song starts can leave the old level playing.**
  `PlaybackController.refresh_normalization` reads the playing song and calls
  `set_normalization` outside `_playback_lock`, while `play_file` works out the gain before
  taking the lock and `mpv.play` stores it later. A change that lands in between is
  overwritten by the old gain until the setting is touched again; one that lands before
  `now_playing_filename` moves applies the previous song's gain. Fix shape: compute and
  apply under `_playback_lock`, or have `play_file` read the target under it. Found in the
  `/code-review` of `e5bbe368^..66ffb706`, 2026-11-30 (finding 7); record: Results log in
  `plans/backing-loudness.md` on the branch. Not ruled.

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

## Test suite (Windows box)

Checked 2026-12-01 on the Linux box: all four tests below pass here (10 passed), so the failures, if still there, are Windows-only.

- Three known failures: `test_pipeline_stem_worker.py` (two
  `TestStemWorkerSeparate` tests) and `test_whisper_worker.py::TestStart::test_start_raises_worker_died_on_pipe_close`.
- One-off on 2026-10-26: `test_library_regen.py::TestApplyLrclibChoice::test_skip_writes_the_marker`
  failed once in a full run and passed alone, with its neighbours and in the
  next full run. Cause not found.

## Future features

- **Genius-backed name refinement.** The rename suggester (`song_naming`) could
  fill in what a video title leaves out from the song's Genius pick: the
  featured artists (Genius's artist line usually names them; not checked
  across the library) and the release year. Today the bundle keeps only the
  pick's id, title and artist (`library_regen`), so the year Genius search
  returns (`GeniusHit.year`) is dropped, and the suggester reads the pick's
  artist only when the title names no artist at all. Open: a year on an
  ordinary song changes the naming convention (today only film songs carry
  one, `Movie (Year) - Title`), so Ken rules the form first. Last.fm was
  weighed and ruled out (Ken, 2026-12-04): its track search returns no year,
  lists features inconsistently, and cannot strip junk words, which the
  suggester already does. Raised 2026-12-04 scoping `song_info_fold`; not ruled.
- **Flag finished-karaoke lines that are shifted, for an eyeball and a repair.**
  Raised by Ken 2026-11-12 after the Decision 30 listen (record:
  `plans/lrclib-shift-check.md` Results row 9 on tag `archive/lrclib_fit_pick`): on
  three LRCLIB-timed songs, lines that "come in early but end on time" and one late
  stretch. Tried once, scratch only, on those three songs' bundles: the finished
  lines (`output_line_timings` + `lyrics.lines`, as an SRT) put through
  `srt_slice_fit.fit_slice` against the bundle's `transcribe_words`, then each
  line's `offsets` at the bar's 1.5 s. It caught three of the five spots Ken heard:
  Crazy 1:51 (+4.6 s early), Quit Playing Games 2:32 (+3.2 s) and the first two lines
  of its late stretch (rest unheard by whisper). It missed Reflection 3:11 (line unheard)
  and Quit Playing Games 0:52 (0.7 s). It also flags lines nobody listened to
  (7 / 2 / 4); the false-alarm rate is unknown. A long first `\k` word is no signal: nearly
  every line has one. Possible shape: computed at the end of each run, a Tools-tab
  list beside "poor" and the flagged lines with time and direction on Song Info. Open:
  no tool fixes one line's time today (Edit words keeps times, Repair swaps the whole
  source), so the flag needs a nudge tool or an automatic fix; `onset_loud_start`
  (landed 2026-11-16, tag `archive/onset_loud_start`) fixes the early-start kind
  where the transcriber hears the first word at the rise, once a song is regenerated. Cheap
  next step: run the check over the whole library (VM, read-only) and have Ken
  listen to a sample of flagged lines.
  `cue_heard_rescue` (record: `plans/cue-heard-rescue.md` on tag
  `archive/cue_heard_rescue`) sized the kinds on the library's 177 cue-route
  bundles, 2026-11-13. Most far-off whole lines have only their first word early
  and the rest of the line agrees with the transcriber (about 250 caption lines
  and 40 LRCLIB lines); that large group is `onset_loud_start`'s. Whole lines
  displaced as a whole number about 27. Rule D re-aligned them where heard, and
  by ear 3 of its 6 kept lines went onto the wrong audio, so it was left out.
  Of Ken's five spots, Quit Playing Games 1:57 and Crazy 1:51 are fixed (rules
  A1 and B); Quit Playing Games 0:52 and 2:32 and Reflection 3:11 are not. The
  flag itself is still unbuilt. Not ruled; ask the CLAUDE.md design questions
  before any plan.
- **Repair's LRCLIB list in the bar's order (step 2 only).** Step 2's list still marks its
  `best` by the old text rule (`lrclib.select_candidate`, used in
  `LibraryTools.lrclib_candidates`), which Ken says lands on compilation records;
  `lrc_auto_pick.evaluate` gives the order the download uses. Step 1's list, the length
  gap and the backing-line count were fixed on `repair_lrc_fit_list` (landed on `dev`
  2026-11-26). Raised 2026-11-12. Record: `plans/lrclib-fit-pick.md` on tag
  `archive/lrclib_fit_pick`, "How the open points were settled".
- **Repair's LRCLIB timing: the match on disk gets no verdict when the search doesn't list
  it.** Belle's disk match is refused (`unclaimed`) and sits first with no label above
  row 1's `best fit`; only the card the page loads for a `?source=lrclib` link says so.
  Fitting it with the rest raises whether the disk record joins the pick order and can take
  `best`. Not a regression. Raised 2026-11-26 (R4, `plans/repair-lrc-fit-list.md` on the branch).
- **Prefer the record with fewer shifted lines in the pick order.** Raised by
  I'm A Slave 4 U at GATE Q of `plans/lrclib-shift-check.md`. Sized 2026-11-12 on the
  saved tables of both shift-check runs: it swaps 23 of 133 picks, and judged by the
  uploader captions it helps about as often as it hurts (of the 23: 5 better, 7 the
  same, 4 worse, 7 with no caption). The replacement records were not heard. Not
  done: Ken kept the measured order (Decision 32). Record: `plans/lrclib-fit-pick.md`
  on tag `archive/lrclib_fit_pick`, "Sizing for Decision 32".
- **Rename PiKaraoke to gpukaraoke.** Ken, 2026-11-23, "to better reflect what the
  project is now". Not decided, and the scope (package, repo, UI strings) not
  discussed. Moved out of `tv_screens` 2026-11-25: that branch only puts the new
  `gpukaraoke` wordmark logo on the inter-song screen. Record: `plans/tv-screens.md`
  on tag `archive/tv_screens`, Decisions 2026-11-23 item 1.
- **Translate the TV screens.** The phone pages go through gettext; the TV overlays
  (`overlay_manager.py`) never have, so their text is English whatever the language
  setting. Ken, 2026-11-25: the new inter-song and during-song screens stay English
  for now. Record: `plans/tv-screens.md` on branch `tv_screens`, Decisions 2026-11-25
  (inter-song screen).
