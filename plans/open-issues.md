# Open issues

Model: Claude Opus 5.5 (2026-10-26)

What is still open across the branches. Each entry says where its
full record is; the record stays there (raw detail, provenance), these files only
point. Delete an entry when it is fixed or ruled closed; the commit is in git and the
full record is on its tag. Plans live on their own branches, so a
"record" path names the branch.

Sources gathered on 2026-10-26:

- `plans/web-library-tools.md` on tag `archive/web_library_tools` (its "Not fixed" sections
  3.1i, 5.1f, 6.1e, 7.1f, 8.1f, 8.2e, the "Seen, not changed" notes in the
  Results log, D9, and the Phase 7 / Phase 8 check rows).
- `plans/library-tools.md` on tag `archive/web_library_tools` (the 2026-10-20 real-world run).

## Area files

Entries live in one file per area under `plans/open-issues/`. Read only the files for the code you touch; add a new entry under its area's heading, or a new heading in the area file that fits.

- [`library.md`](open-issues/library.md) — Library tools, files, renames and downloads: Library tools: small, unruled; Library tools: rare races and timing windows; Song rename; Batch renamer suggestions; Batch rename: review findings; Display tidy; Movie splits; Random well-known songs; Bilibili downloads
- [`search.md`](open-issues/search.md) — Search: Search results
- [`pipeline.md`](open-issues/pipeline.md) — Pipeline, lyric sources and loudness: Pipeline and Chinese lyrics; Chinese timing; LRCLIB timing picked at download; Backing loudness
- [`alignment.md`](open-issues/alignment.md) — Lyric alignment and timing: Edit words; Cue align windows; Cue rescue by the heard words; Backing vocal lines
- [`phone-ui.md`](open-issues/phone-ui.md) — Phone and admin web pages: Web pages; Processing page: review findings; Queue page: review findings; Now Playing remote: review findings
- [`tv.md`](open-issues/tv.md) — TV screens: TV screens
- [`future.md`](open-issues/future.md) — Future features: Future features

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
- **LRCLIB as a lyric pick when Genius has nothing** (Ken
  2026-12-14). 陳小春 - 獻世 (`BV1Jj411c7zG`, Cantonese) has no Genius page; LRCLIB has
  about 30 records, Traditional, phrase lines, no credits, found by searching the Chinese
  title. NetEase has it too (Simplified, half-lines, credit lines; new unofficial client),
  so not that. The two differ at 力歇/力竭 and 俗/浊. List LRCLIB hits in the pick list
  through the existing `lib/lrclib.py`; the user picks, since the LRCLIB auto-pick fits
  whisper's words and Chinese songs skip whisper. This is ruling 17's way back
  (`plans/chinese-character-timing.md` on `archive/chinese_karaoke`). Open for its plan:
  only when Genius is empty or always beside it; Chinese only or every song (with transcribe
  closed, a captionless English song with no Genius page has only custom lyrics); the pick
  page only or the search dialog too; one row per distinct text. Ruling 3 of `regen_language`
  (Ken 2026-12-14): Song Repair for a Chinese song then offers Genius, LRCLIB, custom lyrics
  and the language toggle; `regen_language` only removed its transcribe option. Until then:
  paste the LRCLIB text as custom lyrics.

## Out of scope by design (web plan D9)

Restoring from a backup; regenerating non-video songs (`.mp3`, CDG `.zip`);
regenerating the translation catalogue for the new strings; keeping the
processing queue across a restart (queued regen jobs are lost, and the bulk run
that queued them is already closed; 7.1f).

## Open branches (on origin)

- `defer_timing` (`9e7f6da`): plan only, parked behind `lrclib_fit_pick`, which has landed.
- `whisper_input_fresh_vs_regen`: an experiment; its code commits are onset-loud-start's,
  already on `dev`. Nothing to land; retire when done.

## Test suite (Windows box)

Checked 2026-12-01 on the Linux box: all four tests below pass here (10 passed), so the failures, if still there, are Windows-only.

- Three known failures: `test_pipeline_stem_worker.py` (two
  `TestStemWorkerSeparate` tests) and `test_whisper_worker.py::TestStart::test_start_raises_worker_died_on_pipe_close`.
- One-off on 2026-10-26: `test_library_regen.py::TestApplyLrclibChoice::test_skip_writes_the_marker`
  failed once in a full run and passed alone, with its neighbours and in the
  next full run. Cause not found.
