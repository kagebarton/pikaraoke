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

## Working through the list

Agreed with Ken 2026-12-15.

1. **Clear the open branches first** (below): land or retire them before fixing entries,
   so fixes don't collide with them.
2. **Triage one area file at a time (Opus).** Mark every entry: drop (its scenario is
   outside the production profile in `CLAUDE.md`, or it is ruled, accepted, or only a
   note), its kind (a bug Ken hits, a latent bug, cleanup, research, feature) and its
   size (Small, Medium, Large). Ken approves the cuts before any entry changes. Kept
   entries get a `Triage:` line with their size and wave.
3. **Fix by area, not across the whole list.** One Sonnet session takes one area file's
   Small entries, a few commits on `dev`; each commit deletes the entries it fixes.
4. **Order:** data loss first, whatever the area; then Small bugs Ken hits, by area;
   then cleanup a third copy has earned; then the research clusters, each as one themed
   Large plan (cue align, cue rescue, stacked lines, backing vocals, search ranking,
   Chinese timing),
   never entry by entry; `future.md`, ruled items and the Windows test notes stay parked.
5. **Entries waiting on Ken's decision** (marked "Ken waits on ...") are batched and put
   to him together, not built around.
6. **Sequence (Ken 2026-12-15):** triage every area file first; each triage ends with a
   ready Sonnet prompt for that area's Small entries. Then run all the Small prompts, wave 1
   before wave 2 within an area. Then the entries tagged "Ken's decision", put to him
   together. Medium and Large entries come after, each through `feature-process`.

### Small runs (triage done 2026-12-15)

Each run is one Sonnet session on `dev`, one commit per fix (entries tagged "one fix with" or
"folded into" share a commit), each commit deleting the entries it fixes. Run them in order;
tick a run here when it is done. Not in any run: entries tagged Medium, Large, a cluster,
parked, "Ken's decision", "Ken's chore", or "Small only if Ken waives the pipeline rule".

1. **Done 2026-12-15** (the `admin=` entry stayed: no fix touched `home.py`'s route).
   phone-ui.md: every `Small, wave 1` entry (BRB and timed-out Pause are one fix: the pause
   route sets paused or playing). The `admin=` entry rides along if `home.py` is touched.
2. **Done 2026-12-15.** search.md: "A video asked for again" with "A lyric choice can be left", then the m:ss clock.
3. **Done 2026-12-16.** library.md wave 1, failed-regen `.lrc` first; the `youtu.be` entry reuses run 2's check.
4. **Done 2026-12-16.** library.md wave 2.
5. **Done 2026-12-16.** tv.md: the AFTER THAT list (wave 1), then the overlay send retry (wave 2).
6. **Done 2026-12-16.** Small, wave 2 in pipeline.md, alignment.md and future.md: Song Info's download-check note,
   History's version names, Song Info's added-line count, Repair's step 2 LRCLIB order.
7. **Done 2026-12-16.** Small, wave 3 (Ken's rulings of 2026-12-16): library.md's movie label (the sheet on disk wins);
   alignment.md's empty Movie subtitles box (the edited sheet fills it); the failed-vs-refused
   re-align with pipeline.md's `stable_whisper.align` traceback (one fix); the LRCLIB origin
   names module.
8. **Done 2026-12-18.** search.md: the bare-page retry recheck with yt-dlp 2026.12.12 saw no bare page in 48 fetches,
   so the retry stays and the entry is parked until a bare page shows in the log or the next bump.
9. **Done 2026-12-18.** library.md's `add_songs` title column and the search page's Genius-outage message;
   phone-ui.md's `admin=` on the `home.py` route. No entry was moot.

## Area files

Entries live in one file per area under `plans/open-issues/`. Read only the files for the code you touch; add a new entry under its area's heading, or a new heading in the area file that fits.

- [`library.md`](open-issues/library.md) — Library tools, files, renames and downloads: Library tools: small, unruled; Library tools: rare races and timing windows; Movie splits; Bilibili downloads; Downloads: extra YouTube calls
- [`search.md`](open-issues/search.md) — Search: Search results
- [`pipeline.md`](open-issues/pipeline.md) — Pipeline and lyric sources: Pipeline and Chinese lyrics; Chinese timing; LRCLIB timing picked at download
- [`alignment.md`](open-issues/alignment.md) — Lyric alignment and timing: Edit words; Cue align windows; Cue rescue by the heard words; Backing vocal lines
- [`phone-ui.md`](open-issues/phone-ui.md) — Phone and admin web pages: Web pages; Now Playing remote: review findings
- [`tv.md`](open-issues/tv.md) — TV screens: TV screens
- [`future.md`](open-issues/future.md) — Future features: Future features

## Ruled: own branch or plan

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

- `worker_lifecycle`: the pipeline.md entry "Three copies of the model-worker lifecycle";
  spec and three Phase 1 build commits as of 2026-12-18 (`plans/worker-lifecycle.md`).

## Test suite (Windows box)

Checked 2026-12-01 on the Linux box: all four tests below pass here (10 passed), so the failures, if still there, are Windows-only.

- Three known failures: `test_pipeline_stem_worker.py` (two
  `TestStemWorkerSeparate` tests) and `test_whisper_worker.py::TestStart::test_start_raises_worker_died_on_pipe_close`.
- One-off on 2026-10-26: `test_library_regen.py::TestApplyLrclibChoice::test_skip_writes_the_marker`
  failed once in a full run and passed alone, with its neighbours and in the
  next full run. Cause not found.
